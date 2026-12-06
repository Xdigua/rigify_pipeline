# -*- coding: utf-8 -*-
"""ops/retarget.py —— 动作重定向体检。

用户现象："绑定动作后做不出参考动作"。
最常见三类原因，这里逐项量化：
1. **只烘焙了部分骨**：上一次烘焙只覆盖了部分骨 → 动作只动了一部分骨；
2. **源/目标静止姿态不同**（Mixamo T-pose vs 本骨架 A-pose）→ 手臂整体偏一个角度；
3. **源骨架单位是厘米**（scale 0.01）而目标是一米 → 髋部位移差 100 倍。
"""

import bpy

from .base import store
from .ik_controls import _pick_armature


def _action_bones(arm):
    act = arm.animation_data.action if arm.animation_data else None
    if act is None:
        return None, set()
    bones = set()
    for fc in act.fcurves:
        if '"' in fc.data_path:
            bones.add(fc.data_path.split('"')[1])
    return act, bones


def _arm_elevation(arm, frame=None):
    """骨架**静止**手臂抬升角（A-pose 时 ≈40°，T-pose ≈0°）。"""
    import math
    from mathutils import Vector
    from .ik_controls import find_role
    out = {}
    for side in ("L", "R"):
        name = find_role(arm, "upperarm", side)
        b = arm.data.bones.get(name) if name else None
        if b is None:
            continue
        d = Vector(b.tail_local) - Vector(b.head_local)
        if d.length < 1e-6:
            continue
        out[side] = round(abs(math.degrees(math.atan2(d.z, abs(d.x)))), 1)
    return out


def check(armature_name=None, frame=1):
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    act, animated = _action_bones(arm)
    if act is None:
        return {"ok": False, "error": "骨架没有动作（先做一次重定向 / 导入动作）"}

    bone_names = {b.name for b in arm.data.bones}
    deform = [b.name for b in arm.data.bones if b.use_deform]
    sc = bpy.context.scene

    # 可用配对（按角色自动匹配，不依赖任何外部插件）
    from .retarget_bake import _pairs
    src_obj = bpy.data.objects.get(getattr(sc, "source_rig", "") or "") or next(
        (o for o in bpy.data.objects if o.type == 'ARMATURE' and o is not arm
         and o.animation_data and o.animation_data.action), None)
    pairs = _pairs(arm, src_obj) if src_obj else []
    paired = {t for _s, t in pairs}
    mapped_missing = sorted(n for n in paired if n not in animated)
    deform_missing = sorted(n for n in deform if n not in animated)
    unmapped_rows = []

    src = bpy.data.objects.get(getattr(sc, "source_rig", "") or "")
    src_scale = round(src.scale[0], 4) if src else None
    elev = _arm_elevation(arm, frame)

    problems = []
    if deform_missing:
        problems.append({
            "name": "动作只驱动了部分骨",
            "detail": f"{len(animated)}/{len(deform)} 根变形骨有关键帧，"
                      f"{len(deform_missing)} 根没动（例：{', '.join(deform_missing[:4])}）",
            "fix": "用「世界空间烘焙」重新生成动作；它会按角色自动配对，不依赖任何外部映射表"})
    live = [(pb.name, c.type) for pb in arm.pose.bones for c in pb.constraints if not c.mute]
    if live:
        problems.append({
            "name": "有约束在覆盖动作",
            "detail": f"{len(live)} 个约束处于启用状态（例：{live[0][0]} {live[0][1]}）",
            "fix": "IK/扭转约束会盖掉烘焙的旋转；烘焙时保持它们静音，或烘焙后不要恢复"})
    if src_scale is not None and abs(src_scale - 1.0) > 0.002:
        problems.append({
            "name": "源骨架单位不是米",
            "detail": f"源 scale = {src_scale}（Mixamo 常见 0.01，即厘米）",
            "fix": "烘焙前把源骨架 Object ▸ Apply ▸ Scale 归到 1，否则髋部位移会差 100 倍"})
    high = {k: v for k, v in elev.items() if v > 12}
    if high:
        detail = "、".join(f"{k} {v}°" for k, v in high.items())
        problems.append({
            "name": "手臂静止角度与源不同",
            "detail": f"本骨架手臂 {detail}（A-pose），Mixamo 参考通常是 T-pose（0°）",
            "fix": "先把本骨架切到 T-pose 再烘焙（进阶 ▸ 姿态）"})

    return {"ok": True, "armature": arm.name, "action": act.name,
            "frames": [round(v, 1) for v in act.frame_range],
            "bones_animated": len(animated), "bones_deform": len(deform),
            "pairs": len(pairs), "mapped_but_silent": len(mapped_missing),
            "unmapped_rows": len(unmapped_rows), "source_scale": src_scale,
            "arm_elevation_deg": elev, "problems": problems,
            "verdict": "看起来正常" if not problems else
                       f"发现 {len(problems)} 个问题，按 fix 逐条处理"}


class RP_OT_retarget_check(bpy.types.Operator):
    bl_idname = "rp.retarget_check"
    bl_label = "重定向体检"
    bl_description = ("动作和参考不一致时先看这里：统计有多少骨没关键帧、"
                      "源骨架单位、手臂静止角差异，并给出逐条修法")
    bl_options = {'REGISTER'}

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = check(act.name if act and act.type == 'ARMATURE' else None)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        for p in rep.get("problems", []):
            self.report({'WARNING'}, f"{p['name']}：{p['detail']}")
        if not rep.get("problems"):
            self.report({'INFO'}, f"{rep['action']}：{rep['bones_animated']} 根骨有帧，正常")
        return {'FINISHED'}


CLASSES = (RP_OT_retarget_check,)
