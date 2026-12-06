# -*- coding: utf-8 -*-
"""ops/corrective.py —— 手指关节校正形变（不用 driver，按姿势求解后写值）。

为什么需要：
    单关节弯到 60°~90° 时，线性混合蒙皮会把关节内侧压扁（"折出一道沟"），
    实测 90° 时最大边长伸长 +8~13mm；加环切/加平滑都只是摊薄，压不平。

做法（业界常规"补肉"形态键）：
    1. 每根手指的每个关节建一个 `CORR_<骨名>` 形态键
    2. 该键把关节附近的顶点**沿半径外推**（高斯掩码：关节处最强、向两端衰减）
    3. 不需要 driver：`rp.update_finger_corrective` 读当前姿势的关节角度，
       直接把每个键的值写成 angle/90 的钳制值（仍可用、可烘动作、导出也带得走）

用法：
    rp.call(tool="finger_corrective")                 # 建键（幂等）
    rp.call(tool="update_finger_corrective")          # 按当前姿势写值
"""

import math

import bpy
from mathutils import Vector

from .base import store

# 关节骨（MMD / VRM 两套）
JOINTS = {
    "mmd": ("左人指１", "左人指２", "左中指１", "左中指２", "左薬指１", "左薬指２",
            "左小指１", "左小指２", "左親指１", "左親指２",
            "右人指１", "右人指２", "右中指１", "右中指２", "右薬指１", "右薬指２",
            "右小指１", "右小指２", "右親指１", "右親指２"),
    "vrm": ("leftIndexProximal", "leftIndexIntermediate", "leftMiddleProximal",
            "leftMiddleIntermediate", "leftRingProximal", "leftRingIntermediate",
            "leftLittleProximal", "leftLittleIntermediate",
            "leftThumbProximal", "leftThumbDistal",
            "rightIndexProximal", "rightIndexIntermediate", "rightMiddleProximal",
            "rightMiddleIntermediate", "rightRingProximal", "rightRingIntermediate",
            "rightLittleProximal", "rightLittleIntermediate",
            "rightThumbProximal", "rightThumbDistal"),
}

# 关节族：除了手指，胯与拇指也需要"补肉"（实测 45° 时胯 9.2mm、拇指 10.4mm）
FAMILIES = {
    "fingers": {"mmd": JOINTS["mmd"], "vrm": JOINTS["vrm"], "inflate": 0.35},
    "thumb": {
        "mmd": ("左親指１", "右親指１", "左親指２", "右親指２"),
        "vrm": ("leftThumbProximal", "rightThumbProximal",
                "leftThumbDistal", "rightThumbDistal"),
        "inflate": 0.45,
    },
    "hip": {
        "mmd": ("左足", "右足"),
        "vrm": ("UpperLeg.L", "UpperLeg.R"),
        "inflate": 0.25,
    },
    # 肩：抬臂 170° 的爆点在肩部（实测 ×3.54），补肉治视觉塌陷
    "shoulder": {
        "mmd": ("左腕", "右腕"),
        "vrm": ("UpperArm.L", "UpperArm.R"),
        "inflate": 0.28,
    },
    # 肘 / 膝：弯 120° 时内侧压塌最明显（实测边长 ×2.98 / ×3.27）
    "elbow": {
        "mmd": ("左ひじ", "右ひじ"),
        "vrm": ("LowerArm.L", "LowerArm.R"),
        "inflate": 0.30,
    },
    "knee": {
        "mmd": ("左ひざ", "右ひざ"),
        "vrm": ("LowerLeg.L", "LowerLeg.R"),
        "inflate": 0.32,
    },
}
KEY_PREFIX = "CORR_"


def _seg_point(p, a, b):
    ab = b - a
    t = 0.0 if ab.length_squared == 0 else max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return a + ab * t, t


def build_corrective_keys(mesh_name=None, inflate=None, sigma=0.6, mask_radius=None,
                          families=("fingers",)):
    """给指定关节族建"向外补肉"的形态键（幂等，已存在则跳过）。

    families: fingers / thumb / hip / all
    """
    if isinstance(families, str):
        families = (families,)
    keys = [f for f in families if f in FAMILIES]
    if "all" in families:
        keys = list(FAMILIES)
    if not keys:
        return {"ok": False, "error": f"未知关节族：{families}（可选 {'/'.join(FAMILIES)}/all）"}

    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if mesh is None or arm is None:
        return {"ok": False, "error": "需要网格 + 骨架"}

    # 每根骨带上自己的 inflate（fam 级默认，外部传入则覆盖）
    targets = {}
    for fam in keys:
        spec = FAMILIES[fam]
        for n in spec["mmd"] + spec["vrm"]:
            if n in arm.data.bones:
                targets[n] = inflate if inflate is not None else spec["inflate"]
    if not targets:
        return {"ok": False, "error": "没有匹配的关节骨（VRM/MMD 两套都不匹配）"}

    if mesh.data.shape_keys is None:
        mesh.shape_key_add(name="Basis", from_mix=False)

    made, skipped = [], []
    for bone_name, infl in targets.items():
        key_name = KEY_PREFIX + bone_name
        if mesh.data.shape_keys.key_blocks.get(key_name):
            skipped.append(bone_name)
            continue
        b = arm.data.bones[bone_name]
        head, tail = b.head_local.copy(), b.tail_local.copy()
        axis = (tail - head).normalized()
        radius = (tail - head).length
        r_mask = mask_radius or max(radius * 1.2, 0.010)

        kb = mesh.shape_key_add(name=key_name, from_mix=False)
        kb.slider_min, kb.slider_max, kb.value = 0.0, 1.5, 0.0

        for v in mesh.data.vertices:
            foot, t = _seg_point(v.co, head, tail)
            d = (v.co - foot).length
            if d > r_mask * 3.0:
                continue
            # 沿骨轴向衰减 + 径向高斯，只推"关节附近一圈"
            along = math.exp(-((t - 0.5) ** 2) / (2 * sigma ** 2))
            if along < 0.02:
                continue
            dv = v.co - foot
            if dv.length < 1e-6:
                continue
            push = dv.normalized() * (d * infl * along)
            kb.data[v.index].co = v.co + push
        made.append(bone_name)

    return {"ok": True, "mesh": mesh.name, "created": len(made), "skipped": len(skipped),
            "families": list(keys), "bones": made[:8]}


def _finger_angle(arm, bone_name):
    """该关节当前弯曲角（度）：看自身 basis 的旋转量。

    变形骨被控制骨驱动时（本插件 RP_fk_ctl / RP_fk_finger），变形骨的 matrix_basis
    是恒等的，只有控制骨在动 —— 所以取不到角度时要顺着约束找驱动骨。
    """
    def _angle(pb):
        q = pb.matrix_basis.to_quaternion()
        return 2.0 * math.degrees(math.acos(max(-1.0, min(1.0, abs(q.w)))))

    pb = arm.pose.bones.get(bone_name)
    if pb is None:
        return 0.0
    ang = _angle(pb)
    if ang > 0.5:
        return ang
    for con in pb.constraints:                    # 顺着驱动约束找控制骨
        if con.target == arm and con.subtarget:
            drv = arm.pose.bones.get(con.subtarget)
            if drv is not None:
                ang = max(ang, _angle(drv))
    return ang


def update_corrective(mesh_name=None, max_angle=90.0, strength=1.0):
    """按当前姿势把每个 CORR_ 键的值写成 angle/max_angle（钳制 0~1.5）。"""
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if mesh is None or arm is None or mesh.data.shape_keys is None:
        return {"ok": False, "error": "需要网格 + 骨架 + 形态键"}

    keys = {kb.name: kb for kb in mesh.data.shape_keys.key_blocks}
    written = {}
    for key_name, kb in keys.items():
        if not key_name.startswith(KEY_PREFIX):
            continue
        bone_name = key_name[len(KEY_PREFIX):]
        ang = _finger_angle(arm, bone_name)
        val = max(0.0, min(1.5, (ang / max_angle) * strength))
        kb.value = val
        if val > 0:
            written[bone_name] = round(val, 2)

    return {"ok": True, "mesh": mesh.name, "keys": len(written),
            "values": dict(sorted(written.items(), key=lambda kv: -kv[1])[:8])}


class RP_OT_finger_corrective(bpy.types.Operator):
    bl_idname = "rp.finger_corrective"
    bl_label = "手指校正形变（建键）"
    bl_description = ("给每个指关节建一个\"补肉\"形态键，消掉 60°~90° 弯曲时的折痕；"
                      "不用 driver，摆好姿势后用「按姿势写值」一键求解")
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格名", default="")
    families: bpy.props.EnumProperty(
        name="关节族",
        items=[("fingers", "手指（20 个关节）", ""),
               ("thumb", "拇指（4 个）", ""),
               ("hip", "胯（2 个）", ""),
               ("all", "全部", "")],
        default="fingers")
    inflate: bpy.props.FloatProperty(name="补肉强度（写值时）", default=0.0, min=0.0, max=1.5,
                                     description="0 = 用各族默认强度")

    def execute(self, context):
        rep = build_corrective_keys(self.mesh_name or None,
                                      self.inflate if self.inflate > 0 else None,
                                      families=(self.families,))
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "建键失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"建了 {rep['created']} 个校正形态键（跳过 {rep['skipped']}）")
        return {'FINISHED'}


class RP_OT_update_corrective(bpy.types.Operator):
    bl_idname = "rp.update_finger_corrective"
    bl_label = "按姿势写校正值"
    bl_description = "读当前手指关节角度，把每个校正形态键的值写进去（可再烘进动作）"
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格名", default="")
    strength: bpy.props.FloatProperty(name="整体强度", default=1.0, min=0.0, max=2.0)
    max_angle: bpy.props.FloatProperty(name="满值角度", default=90.0, min=10.0, max=180.0,
                                       description="关节弯到多少度时校正键取 1.0（肘/膝建议 120）")

    def execute(self, context):
        rep = update_corrective(self.mesh_name or None, self.max_angle, self.strength)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "写值失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"写入 {rep['keys']} 个关节的校正值")
        return {'FINISHED'}


class RP_OT_limb_corrective(bpy.types.Operator):
    bl_idname = "rp.limb_corrective"
    bl_label = "肩/肘/膝校正形变（建键）"
    bl_description = ("给肘（LowerArm）与膝（LowerLeg）建「补肉」校正形态键，"
                      "消掉弯 120° 时内侧的压塌；用「按姿势写值」把当前角度写进去")
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格名", default="")
    inflate: bpy.props.FloatProperty(name="外推强度", default=0.0, min=0.0, max=2.0,
                                     description="0 = 用族默认值")

    def execute(self, context):
        rep = build_corrective_keys(self.mesh_name or None, self.inflate or None,
                                    families=("shoulder", "elbow", "knee"))
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "建键失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"建成 {len(rep.get('made') or [])} 个校正键"
                              f"（跳过 {len(rep.get('skipped') or [])}）")
        return {'FINISHED'}


CLASSES = (RP_OT_finger_corrective, RP_OT_limb_corrective, RP_OT_update_corrective)
