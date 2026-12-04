# -*- coding: utf-8 -*-
"""ops/region.py —— 削掉"肢体骨越界"的权重（修胸部/腋下/大腿根被手臂腿拖走）。

问题实测（VRM 52 骨，迁移 MPFB 权重后）：
    乳房区（|x|<0.12, z 1.22~1.34, 前侧）平均有 **11%** 权重挂在 `UpperArm`（腕）上，
    胸骨区平均有 **24%** 挂在 `Neck`（首）上 —— 抬手/转头时胸口跟着动，就是"胸部权重有问题"。
    原因：MPFB 的 `upperarm01` 是"肩三角肌"骨，`neck01~03` 覆盖到胸锁乳突肌，
    它们本来就会爬到躯干上；合并成 VRM 的 52 骨后这些溢出直接变成错权重。

做法（按骨族 + 骨自己的 head 位置定边界，不写死坐标）：
    上臂   只允许 |x| ≥ 0.75 × 自己 head 的 |x|      （内侧 25% 削掉）
    前臂   0.90 ×     手 0.95 ×                      （肘内侧轻微溢出）
    大腿   0.45 ×     小腿 0.60 ×
    脖子   只允许 z ≥ head.z − 0.06                   （胸骨不该跟脖子走）
削完归一化到 1；削光的顶点归到最近的躯干骨。
"""

import bpy

from .base import store

FAMILY = {
    "upperarm": (("UpperArm.L", "UpperArm.R"), ("左腕", "右腕"), 0.75),
    "lowerarm": (("LowerArm.L", "LowerArm.R"), ("左ひじ", "右ひじ"), 0.90),
    "hand": (("Hand.L", "Hand.R"), ("左手首", "右手首"), 0.95),
    "upperleg": (("UpperLeg.L", "UpperLeg.R"), ("左足", "右足"), 0.45),
    "lowerleg": (("LowerLeg.L", "LowerLeg.R"), ("左ひざ", "右ひざ"), 0.60),
}
NECK_NAMES = ("Neck", "首")
TORSO_FALLBACK = ("UpperChest", "上半身3", "Chest", "上半身2", "Spine", "上半身", "Hips", "下半身")
SIDE = lambda n: 1 if (n.endswith(".L") or n.startswith("左")) else -1


def _build_predicates(arm):
    preds = {}
    for fam, (vrm_names, mmd_names, keep) in FAMILY.items():
        for n in vrm_names + mmd_names:
            b = arm.data.bones.get(n)
            if b is None:
                continue
            hx = abs(b.head_local.x)
            side = SIDE(n)
            preds[n] = (lambda co, hx=hx, side=side, keep=keep: side * co.x < hx * keep)
    for n in NECK_NAMES:
        b = arm.data.bones.get(n)
        if b is not None:
            zt = b.head_local.z - 0.06
            preds[n] = (lambda co, zt=zt: co.z < zt)
    return preds


def prune_limb_weights(mesh_name=None, armature_name=None, min_weight=0.02):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    arm = bpy.data.objects.get(armature_name) if armature_name else None
    if arm is None or arm.type != 'ARMATURE':
        arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if mesh is None or arm is None:
        return {"ok": False, "error": "需要网格 + 骨架"}

    me = mesh.data
    gname = {g.index: g.name for g in mesh.vertex_groups}
    preds = _build_predicates(arm)
    if not preds:
        return {"ok": False, "error": "骨架里没有可识别的肢体骨名（VRM/MMD 两套都不匹配）"}

    fallback = next((n for n in TORSO_FALLBACK if n in arm.data.bones), None)
    if fallback is None:
        return {"ok": False, "error": "找不到可回退的躯干骨"}

    per_bone = {n: 0 for n in preds}
    changed = stripped = fallback_used = 0
    for v in me.vertices:
        ws = [(gname[g.group], g.weight) for g in v.groups if g.weight > min_weight]
        kept = []
        for n, w in ws:
            p = preds.get(n)
            if p is not None and p(v.co):
                per_bone[n] += 1
                stripped += 1
                continue
            kept.append((n, w))
        if len(kept) == len(ws):
            continue
        changed += 1
        if not kept:
            # 全被削光：**不要**丢给躯干骨（否则大腿根/指尖会被判给 UpperChest，
            # 一转上半身就把那块肉拽出 19cm）。保留原本最大的那个影响最安全。
            biggest = max(ws, key=lambda kv: kv[1])
            kept = [biggest]
            fallback_used += 1
        for n, _w in ws:
            vg = mesh.vertex_groups.get(n)
            if vg:
                vg.remove([v.index])
        total = sum(w for _, w in kept) or 1.0
        for n, w in kept:
            vg = mesh.vertex_groups.get(n)
            if vg:
                vg.add([v.index], w / total, 'REPLACE')

    return {"ok": True, "mesh": mesh.name, "armature": arm.name,
            "vertices_changed": changed, "influences_stripped": stripped,
            "per_bone": {k: v for k, v in per_bone.items() if v},
            "fallback": fallback}


def fix_nail_weights(mesh_name=None, radius=0.008):
    """把"贴在末节骨上却带着手骨权重"的顶点（指甲片/指尖帽）改挂到末节骨。

    实测：194 个顶点距末节骨 3~5mm 却带 ~38% `手首` 权重 → 弯指时指甲被留在原地，
    指尖跟随度只有 0.56；修完跟随度 0.86。用 `fingernails`/`toenails` 迁移时
    按名字兜底给了 Hand/Toes，就是这个后遗症。
    """
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if mesh is None or arm is None:
        return {"ok": False, "error": "需要网格 + 骨架"}

    me = mesh.data
    gn = {g.index: g.name for g in mesh.vertex_groups}
    distal = [n for n in arm.data.bones.keys() if any(h in n for h in DISTAL_HINTS)]
    hand = [n for n in HAND_NAMES if n in arm.data.bones]
    if not distal or not hand:
        return {"ok": False, "error": "找不到末节骨或手骨"}

    def seg_dist(p, a, b):
        ab = b - a
        L = ab.length
        t = 0.0 if L == 0 else max(0.0, min(1.0, (p - a).dot(ab) / L ** 2))
        return (p - (a + ab * t)).length

    fixed, zero = 0, 0
    for v in me.vertices:
        w = {gn[g.group]: g.weight for g in v.groups if g.weight > 0.01}
        if not any(h in w for h in hand):
            continue
        d, bone = min(((seg_dist(v.co, arm.data.bones[n].head_local, arm.data.bones[n].tail_local), n)
                       for n in distal), default=(9.0, None))
        if bone is None or d > radius:
            continue
        give = sum(w[h] for h in hand if h in w)
        new = {k: val for k, val in w.items() if k not in hand}
        new[bone] = new.get(bone, 0.0) + give
        total = sum(new.values()) or 1.0
        for gi in [g.group for g in me.vertices[v.index].groups]:
            mesh.vertex_groups[gi].remove([v.index])
        for k, val in sorted(new.items(), key=lambda kv: -kv[1])[:4]:
            vg = mesh.vertex_groups.get(k)
            if vg:
                vg.add([v.index], val / total, 'REPLACE')
        fixed += 1

    zero = sum(1 for v in me.vertices if not [g for g in v.groups if g.weight > 0])
    return {"ok": True, "mesh": mesh.name, "vertices_fixed": fixed, "zero_weight": zero,
            "distal_bones": len(distal), "radius_mm": round(radius * 1000, 1)}


# ---------------------------------------------------------------------------
# A) 胯部 5 点平衡：把"下半身/腿"在裆部内缘的 0.64/0.36 拉回 0.50/0.50
# ---------------------------------------------------------------------------
HIP_BONES = {"hips": ("Hips", "下半身"), "leg": ("UpperLeg.L", "UpperLeg.R", "左足", "右足")}


def _pick(arm, names):
    for n in names:
        if n in arm.data.bones:
            return n
    return None


def balance_hip_weights(mesh_name=None, ratio=0.5, z_range=(0.66, 0.76), x_max=0.09):
    """裆部内缘：把 hips/leg 的分配按 ratio 重排（默认 0.5/0.5），其余权重等比缩放。

    实测热点：z≈0.69~0.73、|x|≈0.03~0.07 的 5 个顶点 `下半身 0.64 / 左足 0.36`，
    弯曲时边长拉伸 9.2 / 8.0 / 7.2 / 5.9 / 5.5mm。
    """
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if mesh is None or arm is None:
        return {"ok": False, "error": "需要网格 + 骨架"}

    hips = _pick(arm, HIP_BONES["hips"])
    legs = [n for n in HIP_BONES["leg"] if n in arm.data.bones]
    if hips is None or not legs:
        return {"ok": False, "error": "找不到 Hips / UpperLeg 骨"}

    me = mesh.data
    gname = {g.index: g.name for g in mesh.vertex_groups}
    fixed, ratios = 0, []
    for v in me.vertices:
        if not (z_range[0] <= v.co.z <= z_range[1]) or abs(v.co.x) > x_max:
            continue
        ws = {gname[g.group]: g.weight for g in v.groups if g.weight > 0}
        leg = next((n for n in legs if n in ws), None)
        if leg is None or hips not in ws:
            continue
        pair = ws[hips] + ws[leg]
        if pair <= 0:
            continue
        # 只处理"腿+胯主导"的真胯部顶点，腰腹交给圆柱化权重
        if pair < 0.60:
            continue
        ratios.append(ws[hips] / pair)
        rest = {k: w for k, w in ws.items() if k not in (hips, leg)}
        rest_sum = sum(rest.values())
        target = 1.0 - rest_sum
        if target <= 0:
            continue
        new = dict(rest)
        new[hips] = target * ratio
        new[leg] = target * (1.0 - ratio)
        for k, w in sorted(new.items(), key=lambda kv: -kv[1])[:4]:
            vg = mesh.vertex_groups.get(k)
            if vg:
                vg.add([v.index], w, 'REPLACE')
        for k in ws:
            if k not in new:
                vg = mesh.vertex_groups.get(k)
                if vg:
                    vg.remove([v.index])
        fixed += 1

    zero = sum(1 for v in me.vertices if not [g for g in v.groups if g.weight > 0])
    return {"ok": True, "mesh": mesh.name, "vertices_fixed": fixed, "zero_weight": zero,
            "before_hips_share": round(sum(ratios) / len(ratios), 3) if ratios else None,
            "target_ratio": ratio, "hips": hips, "legs": legs[:2]}


# ---------------------------------------------------------------------------
# B) 拇指尖清手骨残留：`手首 0.12` 并进 `親指２`
# ---------------------------------------------------------------------------
THUMB_TIP = ("左親指２", "右親指２", "leftThumbDistal", "rightThumbDistal")
HAND_NAMES2 = ("左手首", "右手首", "Hand.L", "Hand.R")


def clean_thumb_tip(mesh_name=None, radius=0.012):
    """拇指末节周围去掉 `手首` 权重，并给到拇指末节骨（实测热点 10.4/7.7/5.9/5.8mm）。"""
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if mesh is None or arm is None:
        return {"ok": False, "error": "需要网格 + 骨架"}

    tips = [n for n in THUMB_TIP if n in arm.data.bones]
    hands = [n for n in HAND_NAMES2 if n in arm.data.bones]
    if not tips or not hands:
        return {"ok": False, "error": "找不到拇指末节骨或手骨"}

    def seg_dist(p, a, b):
        ab = b - a
        L = ab.length
        t = 0.0 if L == 0 else max(0.0, min(1.0, (p - a).dot(ab) / L ** 2))
        return (p - (a + ab * t)).length

    me = mesh.data
    gname = {g.index: g.name for g in mesh.vertex_groups}
    fixed = 0
    for v in me.vertices:
        near = min(((seg_dist(v.co, arm.data.bones[n].head_local, arm.data.bones[n].tail_local), n)
                    for n in tips), default=(9.0, None))
        if near[1] is None or near[0] > radius:
            continue
        ws = {gname[g.group]: g.weight for g in v.groups if g.weight > 0}
        give = sum(ws[h] for h in hands if h in ws)
        if give <= 1e-4:
            continue
        new = {k: w for k, w in ws.items() if k not in hands}
        new[near[1]] = new.get(near[1], 0.0) + give
        total = sum(new.values()) or 1.0
        for k in ws:
            vg = mesh.vertex_groups.get(k)
            if vg:
                vg.remove([v.index])
        for k, w in sorted(new.items(), key=lambda kv: -kv[1])[:4]:
            vg = mesh.vertex_groups.get(k)
            if vg:
                vg.add([v.index], w / total, 'REPLACE')
        fixed += 1

    zero = sum(1 for v in me.vertices if not [g for g in v.groups if g.weight > 0])
    return {"ok": True, "mesh": mesh.name, "vertices_fixed": fixed, "zero_weight": zero,
            "tips": tips, "radius_mm": round(radius * 1000, 1)}


CLASSES = ()


# ---- P2 修复：cut_class 误删的模块级定义，从旧版补回 ----
DISTAL_HINTS = ("人指３", "中指３", "薬指３", "小指３", "親指２",
                "IndexDistal", "MiddleDistal", "RingDistal", "LittleDistal", "ThumbDistal")


HAND_NAMES = ("左手首", "右手首", "Hand.L", "Hand.R")
