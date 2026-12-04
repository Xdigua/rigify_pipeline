# -*- coding: utf-8 -*-
"""ops/physics.py —— MMD 刚体/关节（不建裙发，只给已有骨挂物理）。

用途：
    * ``preset="body_collision"`` → 给躯干/四肢挂**被动碰撞体**（MMD 里布料、头发要撞的就是它们）
    * ``preset="selected"``       → 给当前选中的骨挂刚体（想给哪块做物理就选哪些骨）
    * ``add_joints=True``         → 在"父骨→子骨"之间补关节，让骨链能摆动

MMD Tools 的 `rigid_body_add()` **不能传 kwargs**（friction/mass 会 TypeError），
所以这里先无参调用建出刚体，再改 `obj.mmd_rigid` 的字段。
`type` 是字符串枚举：'0' 静止 / '1' 物理 / '2' 物理+骨。
"""

import bpy

from .base import store

# 身体碰撞体的默认骨（MMD 标准骨名；VRM 骨名也兼容）
BODY_COLLISION_BONES = [
    "上半身", "上半身2", "下半身", "首", "頭",
    "左腕", "左ひじ", "右手首", "右腕", "右ひじ", "右足", "右ひざ", "右足首",
    "左足", "左ひざ", "左足首", "左手首",
    # VRM 命名兜底
    "Hips", "Spine", "Chest", "UpperChest", "Neck", "Head",
    "UpperArm.L", "LowerArm.L", "Hand.L", "UpperArm.R", "LowerArm.R", "Hand.R",
    "UpperLeg.L", "LowerLeg.L", "Foot.L", "UpperLeg.R", "LowerLeg.R", "Foot.R",
]


def _find_arm(name=None):
    if name:
        return bpy.data.objects.get(name)
    obj = bpy.context.view_layer.objects.active
    if obj and obj.type == 'ARMATURE':
        return obj
    return next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)


def add_rigid_bodies(armature_name=None, preset="body_collision", rigid_type='0',
                     shape='CAPSULE', size=0.05, group=0, add_joints=False):
    """给骨挂刚体；preset='selected' 时用当前选中的 pose 骨。"""
    arm = _find_arm(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}

    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.objects.active = arm

    if preset == "selected":
        picked = [pb.name for pb in arm.pose.bones if pb.select]
        if not picked:
            return {"ok": False, "error": "没有选中任何骨（先到姿态模式选骨）"}
    else:
        picked = [n for n in BODY_COLLISION_BONES if n in arm.data.bones]
        # 去重（VRM/MMD 两套名字可能同时存在）
        seen, uniq = set(), []
        for n in picked:
            if n not in seen:
                seen.add(n)
                uniq.append(n)
        picked = uniq
    if not picked:
        return {"ok": False, "error": "预设骨一个都不存在（骨架既不是 MMD 也不是 VRM 命名）"}

    bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.select_all(action='DESELECT')
    for n in picked:
        arm.pose.bones[n].select = True
    try:
        bpy.ops.mmd_tools.rigid_body_add()          # 关键：不传 kwargs
    except Exception as exc:
        bpy.ops.object.mode_set(mode='OBJECT')
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    bpy.ops.object.mode_set(mode='OBJECT')

    # 注意：这个版本的 mmd_rigid.bone 是**字符串**（骨名），不是 Bone 对象
    bodies = [o for o in bpy.data.objects
              if getattr(o, "mmd_type", None) == 'RIGID_BODY'
              and str(o.mmd_rigid.bone) in picked]
    for o in bodies:
        rb = o.mmd_rigid
        rb.type = rigid_type
        rb.shape = shape
        rb.size = (size, size, size)
        rb.collision_group_number = group

    joints = 0
    if add_joints:
        by_bone = {str(o.mmd_rigid.bone): o for o in bodies}
        for n in picked:
            pb = arm.pose.bones.get(n)
            parent = pb.parent.name if pb and pb.parent else None
            if parent and parent in by_bone and n in by_bone:
                bpy.ops.object.select_all(action='DESELECT')
                by_bone[parent].select_set(True)
                by_bone[n].select_set(True)
                bpy.context.view_layer.objects.active = by_bone[parent]
                try:
                    bpy.ops.mmd_tools.joint_add()
                    joints += 1
                except Exception:
                    pass

    return {"ok": True, "armature": arm.name, "preset": preset,
            "rigid_bodies": len(bodies), "joints": joints,
            "bones": picked[:12], "type": rigid_type, "shape": shape}


class RP_OT_add_physics(bpy.types.Operator):
    bl_idname = "rp.add_physics_mmd"
    bl_label = "加刚体（MMD 物理）"
    bl_description = ("给骨架挂 MMD 刚体：预设=身体碰撞体（躯干四肢被动碰撞）或只给选中骨；"
                      "可选在父骨→子骨之间补关节。不建裙发，只给已有骨挂物理")
    bl_options = {'REGISTER', 'UNDO'}

    preset: bpy.props.EnumProperty(
        name="预设",
        items=[("body_collision", "身体碰撞体（躯干+四肢）", "MMD 里布料/头发要撞的就是这些"),
               ("selected", "只给选中的骨", "先去姿态模式选骨")],
        default="body_collision")
    rigid_type: bpy.props.EnumProperty(
        name="刚体类型",
        items=[('0', "静止（碰撞用）", ""), ('1', "物理（受重力）", ""), ('2', "物理+骨", "")],
        default='0')
    shape: bpy.props.EnumProperty(
        name="形状", items=[("CAPSULE", "胶囊", ""), ("BOX", "方块", ""), ("SPHERE", "球", "")],
        default="CAPSULE")
    size: bpy.props.FloatProperty(name="尺寸 (m)", default=0.05, min=0.005, max=1.0)
    group: bpy.props.IntProperty(name="碰撞组", default=0, min=0, max=15)
    add_joints: bpy.props.BoolProperty(name="补关节（父骨→子骨）", default=False)
    armature_name: bpy.props.StringProperty(name="骨架名", default="")

    def execute(self, context):
        rep = add_rigid_bodies(self.armature_name or None, self.preset, self.rigid_type,
                               self.shape, self.size, self.group, self.add_joints)
        if not rep.get("ok"):
            store(rep)
            self.report({'ERROR'}, rep.get("error", "加刚体失败"))
            return {'CANCELLED'}
        store(rep)
        self.report({'INFO'}, f"刚体 {rep['rigid_bodies']} 个，关节 {rep['joints']} 个")
        return {'FINISHED'}


CLASSES = (RP_OT_add_physics,)
