# -*- coding: utf-8 -*-
"""ops/native_physics.py —— Blender 原生刚体摆动（不依赖 MMD 体系）。

做法：给选中的骨链（头发/裙摆/带子）每根骨生成一个小刚体方块 + 弹簧关节，
用 Child Of 约束把方块挂到骨上，再用 Copy Transforms 让骨跟随方块。
这样播放时间轴时，骨会像带阻尼的摆一样跟随父骨运动。
"""
import math

import bpy
from mathutils import Vector

from .base import store, pick_armature

PREFIX = "RP_RB_"


def _chain_bones(arm, names):
    out = []
    for n in names:
        b = arm.data.bones.get(n)
        if b is not None:
            out.append(b.name)
    return out


def build_native_physics(armature_name=None, bones=None, stiffness=0.6, damping=0.4,
                         mass=0.3, size=0.02):
    arm = pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    names = list(bones or [])
    if not names:
        # 默认：名字里带 hair / skirt / 裙 / 发 的骨
        names = [b.name for b in arm.data.bones
                 if any(k in b.name.lower() for k in ("hair", "skirt", "裙", "发", "ribbon", "tail"))]
    names = _chain_bones(arm, names)
    if not names:
        return {"ok": False, "error": "没找到可做物理的骨",
                "hint": "在 bones 里写骨名，或让骨名含 hair / skirt / 裙 / 发"}

    # 刚体世界
    sc = bpy.context.scene
    if sc.rigidbody_world is None:
        bpy.ops.rigidbody.world_add()
    rbw = sc.rigidbody_world

    col = bpy.data.collections.get("RP_物理")
    if col is None:
        col = bpy.data.collections.new("RP_物理")
        sc.collection.children.link(col)

    made = []
    cube_of = {}
    for bn in names:
        b = arm.data.bones[bn]
        head = arm.matrix_world @ b.head_local
        name = PREFIX + bn
        old = bpy.data.objects.get(name)
        if old:
            bpy.data.objects.remove(old, do_unlink=True)
        bpy.ops.mesh.primitive_cube_add(size=size, location=head)
        ob = bpy.context.active_object
        ob.name = name
        ob.scale = (1, 1, max(0.6, b.length / max(size, 1e-6) * 0.5))
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        col.objects.link(ob)
        bpy.ops.rigidbody.object_add(type='ACTIVE')
        ob.rigid_body.mass = mass
        ob.rigid_body.linear_damping = damping
        ob.rigid_body.angular_damping = damping
        cube_of[bn] = ob
        made.append(ob.name)

    # 关节：每根骨连到父骨（父骨没有方块就做被动锚点）
    joints = 0
    for bn in names:
        b = arm.data.bones[bn]
        parent = b.parent.name if b.parent else None
        anchor = cube_of.get(parent)
        if anchor is None:
            # 父骨做被动锚点
            head = arm.matrix_world @ b.head_local
            name = PREFIX + "anchor_" + (parent or bn)
            ob = bpy.data.objects.get(name)
            if ob is None:
                bpy.ops.mesh.primitive_cube_add(size=size, location=head)
                ob = bpy.context.active_object
                ob.name = name
                for c in list(ob.users_collection):
                    c.objects.unlink(ob)
                col.objects.link(ob)
                bpy.ops.rigidbody.object_add(type='PASSIVE')
            # 锚点跟随父骨（否则整条链被钉在静止位置，永远不会摆）
            con = ob.constraints.new('CHILD_OF')
            con.name = "RP_RBfollow"
            con.target = arm
            con.subtarget = parent or bn
            cube_of[parent or bn] = ob
            anchor = ob
        bpy.context.view_layer.objects.active = cube_of[bn]
        bpy.ops.rigidbody.constraint_add(type='GENERIC_SPRING')
        con = cube_of[bn].rigid_body_constraint
        con.object1 = anchor
        con.object2 = cube_of[bn]
        con.use_limit_ang_x = con.use_limit_ang_y = con.use_limit_ang_z = True
        lim = math.radians(60)
        con.limit_ang_x_lower, con.limit_ang_x_upper = -lim, lim
        con.limit_ang_y_lower, con.limit_ang_y_upper = -lim, lim
        con.limit_ang_z_lower, con.limit_ang_z_upper = -lim, lim
        try:
            con.stiffness_x = con.stiffness_y = con.stiffness_z = stiffness
            con.damping_x = con.damping_y = con.damping_z = damping
        except Exception:
            pass
        joints += 1

    # 骨跟随方块：Child Of 挂在父骨上，Copy Transforms 跟随方块
    for bn in names:
        pb = arm.pose.bones.get(bn)
        ob = cube_of.get(bn)
        if pb is None or ob is None:
            continue
        if not any(c.name.startswith("RP_RBchild") for c in pb.constraints):
            c = pb.constraints.new('COPY_TRANSFORMS')
            c.name = "RP_RBchild"
            c.target = ob
            c.target_space = 'WORLD'
            c.owner_space = 'WORLD'

    # 时间轴范围覆盖
    if rbw.point_cache.frame_end < sc.frame_end:
        rbw.point_cache.frame_end = sc.frame_end

    return {"ok": True, "armature": arm.name, "bones": names, "objects": made,
            "joints": joints, "body_objects": len(col.objects),
            "summary": f"{arm.name}：{len(names)} 根骨 → 原生刚体摆动（{joints} 个弹簧关节）"}


def clear_native_physics(armature_name=None):
    arm = pick_armature(armature_name)
    n = 0
    for o in [o for o in bpy.data.objects if o.name.startswith(PREFIX)]:
        bpy.data.objects.remove(o, do_unlink=True)
        n += 1
    if arm:
        for pb in arm.pose.bones:
            for c in [c for c in pb.constraints if c.name.startswith("RP_RBchild")]:
                pb.constraints.remove(c)
    col = bpy.data.collections.get("RP_物理")
    if col is not None and not col.objects:
        bpy.data.collections.remove(col)
    return {"ok": True, "removed": n, "summary": f"已清除 {n} 个物理辅助物"}


class RP_OT_physics_native(bpy.types.Operator):
    bl_idname = "rp.physics_native"
    bl_label = "原生刚体摆动"
    bl_description = "给头发/裙摆骨链加 Blender 原生刚体 + 弹簧关节（不依赖 MMD）"
    bl_options = {'REGISTER', 'UNDO'}

    stiffness: bpy.props.FloatProperty(name="弹簧刚度", default=0.6, min=0.0, max=5.0)
    damping: bpy.props.FloatProperty(name="阻尼", default=0.4, min=0.0, max=2.0)
    mass: bpy.props.FloatProperty(name="质量", default=0.3, min=0.01, max=5.0)
    size: bpy.props.FloatProperty(name="刚体尺寸(m)", default=0.02, min=0.002, max=0.2)
    clear_first: bpy.props.BoolProperty(name="先清除旧的", default=False)

    def execute(self, context):
        if self.clear_first:
            clear_native_physics()
        rep = build_native_physics(stiffness=self.stiffness, damping=self.damping,
                                   mass=self.mass, size=self.size)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


class RP_OT_physics_native_clear(bpy.types.Operator):
    bl_idname = "rp.physics_native_clear"
    bl_label = "清除原生刚体"
    bl_description = "删掉原生刚体辅助物与骨骼跟随约束"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        rep = clear_native_physics()
        store(rep)
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_physics_native, RP_OT_physics_native_clear)

def register_props():
    S = bpy.types.Scene
    S.rp_nat_stiffness = bpy.props.FloatProperty(name="刚度", default=0.6, min=0.0, max=5.0)
    S.rp_nat_damping = bpy.props.FloatProperty(name="阻尼", default=0.4, min=0.0, max=2.0)
    S.rp_nat_mass = bpy.props.FloatProperty(name="质量", default=0.3, min=0.01, max=5.0)


def unregister_props():
    for n in ("rp_nat_stiffness", "rp_nat_damping", "rp_nat_mass"):
        if hasattr(bpy.types.Scene, n):
            delattr(bpy.types.Scene, n)
