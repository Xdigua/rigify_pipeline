# -*- coding: utf-8 -*-
"""pipeline/hand_weights.py —— 绑定后按骨距重算手指权重。

为什么要这一步：`bind_by_name` 给的是"一根骨 100%"的硬权重，
手指一弯关节就塌成细杆/扁片。这里按"点到骨骼线段距离"在关节处混合两根骨，
只动手指区域，身体不变。
"""
import bpy

FINGER_KEYS = ("index", "middle", "ring", "little", "thumb")


def _bone_meta(name):
    low = name.lower()
    finger = next((k for k in FINGER_KEYS if k in low), "?")
    side = "L" if (low.endswith(".l") or "left" in low) else "R"
    return finger, side


def reweight_fingers(mesh, arm, blend=0.55, max_dist=0.02):
    if mesh is None or arm is None:
        return {"ok": False, "error": "缺网格或骨架"}
    groups = {g.index: g for g in mesh.vertex_groups if any(k in g.name.lower() for k in FINGER_KEYS)}
    if not groups:
        return {"ok": False, "error": "没有手指权重组"}

    segs, meta = {}, {}
    for gi, g in groups.items():
        bn = arm.data.bones.get(g.name)
        if bn is None:
            continue
        segs[gi] = (arm.matrix_world @ bn.head_local, arm.matrix_world @ bn.tail_local)
        meta[gi] = _bone_meta(g.name)
    if not segs:
        return {"ok": False, "error": "骨架里没有手指骨"}

    radius = {k: max(0.004, (b - a).length * 0.55) for k, (a, b) in segs.items()}
    mw = mesh.matrix_world
    co = [mw @ v.co for v in mesh.data.vertices]

    def seg_dist(pt, a, b):
        ab = b - a
        t = 0.0 if ab.length_squared < 1e-12 else max(0.0, min(1.0, (pt - a).dot(ab) / ab.length_squared))
        return (pt - (a + ab * t)).length

    touched = 0
    for vi, pt in enumerate(co):
        nearest, nd = None, 1e9
        for k, (a, b) in segs.items():
            d = seg_dist(pt, a, b)
            if d < nd:
                nearest, nd = k, d
        if nearest is None or nd > max_dist:
            continue
        my = meta[nearest]
        allowed = {k: seg_dist(pt, *segs[k]) for k in segs if meta[k] == my}
        ws = {}
        for k, d in allowed.items():
            r = radius[k] * (1.0 + blend)
            if d <= r:
                w = (1.0 - d / r) ** 1.5
                if w > 1e-4:
                    ws[k] = w
        if not ws:
            ws = {nearest: 1.0}
        tot = sum(ws.values())
        for k in segs:
            if k in ws:
                continue
            try:
                mesh.vertex_groups[k].remove([vi])
            except Exception:
                pass
        for k, w in ws.items():
            mesh.vertex_groups[k].add([vi], w / tot, 'REPLACE')
        touched += 1

    for md in mesh.modifiers:
        if md.type == 'ARMATURE':
            md.use_deform_preserve_volume = True
    return {"ok": True, "mesh": mesh.name, "vertices": touched, "bones": len(segs),
            "summary": f"{mesh.name}：重算 {touched} 个手指顶点权重（{len(segs)} 根骨）"}
