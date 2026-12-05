# -*- coding: utf-8 -*-
"""ops/chain.py —— 从选中骨长出骨链（头发 / 裙摆 / 衣服下摆 / 尾巴），并可选一键挂物理。

用法：
    姿态模式选中一根（或多根）骨头 → 运行 → 每根骨头尾部向外长出 N 节新骨
    → 可选：给新骨挂刚体 + 关节（预设 chain）

方向：
    * ``inherit``  沿原骨方向继续（头发、尾巴）
    * ``down``     竖直向下（裙摆、衣摆）
    * ``custom``   自定义向量（用 方向向量 三个数值，骨架局部坐标）
"""

import bpy
from mathutils import Vector

from .base import store
from . import physics as PH


def _find_arm(name=None):
    if name:
        o = bpy.data.objects.get(name)
        return o if o and o.type == 'ARMATURE' else None
    o = bpy.context.view_layer.objects.active
    if o and o.type == 'ARMATURE':
        return o
    return next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)


def make_bone_chains(armature_name=None, segments=4, length_factor=0.9,
                     direction="inherit", custom_vec=(0.0, 0.0, -1.0),
                     prefix="", add_physics=True, mass=1.0, angular_damping=0.5,
                     size=0.6, group=0, clear_physics=False,
                     joint_stiffness=0.5, joint_taper=0.4):
    arm = _find_arm(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    if segments < 1:
        return {"ok": False, "error": "段数至少 1"}

    # 收集源骨：优先姿态模式选中的，其次活动骨
    picked = [pb.name for pb in arm.pose.bones if pb.select]
    if not picked:
        active = arm.data.bones.active
        if active is not None:
            picked = [active.name]
    if not picked:
        return {"ok": False, "error": "先选中至少一根骨（姿态模式）"}

    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones

    created, info = [], []
    for src_name in picked:
        src = eb.get(src_name)
        if src is None:
            continue
        if direction == "down":
            dirv = Vector((0.0, 0.0, -1.0))
        elif direction == "custom":
            dirv = Vector(tuple(custom_vec))
        else:
            dirv = (src.tail - src.head)
        if dirv.length < 1e-6:
            dirv = Vector((0.0, 0.0, -1.0))
        dirv.normalize()

        seg_len = src.length * max(0.05, length_factor)
        parent = src
        chain_names = []
        for i in range(int(segments)):
            name = f"{prefix or src_name}_{i + 1:02d}"
            new = eb.new(name)
            new.head = parent.tail.copy()
            new.tail = new.head + dirv * seg_len
            new.roll = src.roll
            new.parent = parent
            new.use_connect = True
            parent = new
            chain_names.append(name)
            created.append(name)
        info.append({"source": src_name, "segments": chain_names})

    bpy.ops.object.mode_set(mode='OBJECT')

    rep = {"ok": True, "armature": arm.name, "sources": picked,
           "bone_segments": int(segments), "bones_created": len(created),
           "chains": info[:8], "direction": direction,
           "length_factor": length_factor}

    if add_physics and created:
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode='POSE')
        bpy.ops.pose.select_all(action='DESELECT')
        for n in created:
            pb = arm.pose.bones.get(n)
            if pb is not None:
                pb.select = True
        phys = PH.add_rigid_bodies(armature_name=arm.name, preset="chain",
                                   rigid_type=PH.TYPE_DYNAMIC, shape='CAPSULE',
                                   size=size, mass=mass, friction=0.5, bounce=0.0,
                                   linear_damping=0.04, angular_damping=angular_damping,
                                   group=group, add_joints=True,
                                   clear_existing=clear_physics, anchor_root=True,
                                   joint_stiffness=joint_stiffness,
                                   joint_taper=joint_taper)
        bpy.ops.object.mode_set(mode='OBJECT')
        rep["physics"] = phys
        if not phys.get("ok"):
            rep["physics_error"] = phys.get("error")

    return rep


class RP_OT_make_bone_chain(bpy.types.Operator):
    bl_idname = "rp.make_bone_chain"
    bl_label = "建骨链（头发/裙摆）"
    bl_description = ("从选中骨尾部继续长出新骨（可多节），可选一键挂刚体+关节；"
                      "方向可选沿原骨 / 竖直向下 / 自定义")
    bl_options = {'REGISTER', 'UNDO'}

    segments: bpy.props.IntProperty(name="段数", default=4, min=1, max=20)
    length_factor: bpy.props.FloatProperty(name="每段长度系数", default=0.9, min=0.1, max=2.0,
                                           description="相对于源骨长度的比例")
    direction: bpy.props.EnumProperty(
        name="方向",
        items=[("inherit", "沿原骨方向", "头发 / 尾巴"),
               ("down", "竖直向下", "裙摆 / 衣摆"),
               ("custom", "自定义向量", "用下面的 XYZ")],
        default="inherit")
    custom_vec: bpy.props.FloatVectorProperty(name="方向向量", default=(0.0, 0.0, -1.0),
                                              size=3, subtype='XYZ')
    prefix: bpy.props.StringProperty(name="名字前缀", default="")
    add_physics: bpy.props.BoolProperty(name="同时挂刚体+关节", default=True)
    mass: bpy.props.FloatProperty(name="刚体质量", default=1.0, min=0.001, max=100.0)
    angular_damping: bpy.props.FloatProperty(name="角阻尼", default=0.5, min=0.0, max=1.0)
    size: bpy.props.FloatProperty(name="刚体尺寸（骨长倍数）", default=0.6, min=0.05, max=5.0)
    group: bpy.props.IntProperty(name="碰撞组", default=0, min=0, max=15)
    clear_physics: bpy.props.BoolProperty(name="先清空整具骨架的旧刚体", default=False)
    armature_name: bpy.props.StringProperty(name="骨架名", default="")

    def execute(self, context):
        rep = make_bone_chains(
            self.armature_name or None, self.segments, self.length_factor, self.direction,
            tuple(self.custom_vec), self.prefix, self.add_physics, self.mass,
            self.angular_damping, self.size, self.group, self.clear_physics)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "建骨链失败"))
            return {'CANCELLED'}
        msg = f"新建 {rep['bones_created']} 节骨"
        phys = rep.get("physics") or {}
        if phys.get("ok"):
            msg += f"，刚体 {phys.get('rigid_bodies', 0)} / 关节 {phys.get('joints', 0)}"
        self.report({'INFO'}, msg)
        return {'FINISHED'}


CLASSES = (RP_OT_make_bone_chain,)
