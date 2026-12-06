# -*- coding: utf-8 -*-
"""ops/jointfix.py —— A：关节带权重渐变（把环切出来的权重台阶改成 0→1 渐变）。

诊断（2026-12-04 实测）：
    抬腿 90° 时最糟的边是
        v12994 (Hips 0.666 / UpperLeg.L 0.334) — v12995 (UpperLeg.L 1.000)
    一条边跨过 0.67 的权重台阶 → 边长 ×7.46（157mm）。
    `add_joint_loops` 新插的环切顶点权重近乎单骨，`balance_hip_weights` 又强行 0.5/0.5，
    两者都会在关节处留下台阶。

做法：
    以关节（子骨 head）为中心，沿子骨轴取 ±band 的"关节带"，
    带内每个顶点的"父骨/子骨"权重按到关节的有符号距离做 smoothstep 渐变，
    其它骨（肩、脊柱、扭骨…）的份额原样保留，最后整体归一化。
"""

import bpy
from mathutils import Vector

from .base import store
from .smooth import _resolve_pair, CREASE_JOINTS


def _smoothstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def blend_joint_band(mesh_name=None, joint="elbow", side="L", band=0.05,
                     radius_scale=2.6, max_influences=4):
    """把关节带内的父/子骨权重改成沿轴向的 0→1 渐变。"""
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if mesh is None or arm is None:
        return {"ok": False, "error": "需要网格 + 骨架"}

    found = _resolve_pair(arm, joint, side)
    if found is None:
        return {"ok": False, "error": f"关节 {joint} 找不到对应骨（{side}）"}
    p_name, c_name, head = found
    cb = arm.data.bones[c_name]
    axis = (cb.tail_local - cb.head_local).normalized()

    vg = {g.name: g for g in mesh.vertex_groups}
    gp, gc = vg.get(p_name), vg.get(c_name)
    if gp is None or gc is None:
        return {"ok": False, "error": f"缺顶点组：{p_name} / {c_name}"}

    r_region = band * radius_scale
    touched = 0
    for v in mesh.data.vertices:
        d = v.co - head
        if d.length > r_region:
            continue
        s = d.dot(axis)                    # 沿子骨轴向的有符号距离
        t = _smoothstep(0.5 + s / (2.0 * band))
        # 关键：带边缘必须"不改"，否则会造出新的台阶（实测直接硬写会让抬腿 ×2.84 → ×28）
        taper = _smoothstep(1.0 - min(1.0, abs(s) / band))
        cur = {}
        for g in v.groups:
            name = mesh.vertex_groups[g.group].name
            if g.weight > 0:
                cur[name] = g.weight
        others = sum(w for n, w in cur.items() if n not in (p_name, c_name))
        rest = max(0.0, 1.0 - others)
        w_p0, w_c0 = cur.get(p_name, 0.0), cur.get(c_name, 0.0)
        want = {p_name: (w_p0 * (1.0 - taper) + rest * (1.0 - t) * taper),
                c_name: (w_c0 * (1.0 - taper) + rest * t * taper)}
        # 其它骨保持，父/子骨按渐变重写
        for name in (p_name, c_name):
            cur.pop(name, None)
        cur.update({k: w for k, w in want.items() if w > 1e-4})
        top = sorted(cur.items(), key=lambda kv: -kv[1])[:max_influences]
        tot = sum(w for _, w in top) or 1.0
        for name in {mesh.vertex_groups[g.group].name for g in v.groups} | set(want):
            g = vg.get(name)
            if g:
                try:
                    g.remove([v.index])
                except RuntimeError:
                    pass
        for name, w in top:
            g = vg.get(name)
            if g:
                g.add([v.index], w / tot, 'REPLACE')
        touched += 1

    return {"ok": True, "mesh": mesh.name, "joint": joint, "side": side,
            "parent": p_name, "child": c_name, "band_mm": round(band * 1000, 1),
            "region_radius_mm": round(r_region * 1000, 1), "vertices_written": touched}


def blend_all_joints(mesh_name=None, joints=("shoulder", "elbow", "knee", "hip"),
                     band=0.05, bands=None):
    """一次处理左右两侧；bands 可按关节覆盖带宽（米）。"""
    bands = bands or {}
    out = {"ok": True, "joints": {}, "total": 0}
    for joint in joints:
        if joint not in CREASE_JOINTS:
            continue
        b = float(bands.get(joint, band))
        for side in ("L", "R"):
            rep = blend_joint_band(mesh_name, joint, side, b)
            if not rep.get("ok"):
                out.setdefault("errors", []).append(f"{joint}.{side}: {rep.get('error')}")
                continue
            out["joints"][f"{joint}.{side}"] = rep["vertices_written"]
            out["total"] += rep["vertices_written"]
    return out


CLASSES = ()
