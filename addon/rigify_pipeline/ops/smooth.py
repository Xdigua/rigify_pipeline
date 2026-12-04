# -*- coding: utf-8 -*-
"""ops/smooth.py —— 权重平滑（修"移动上半身3 就折出一道痕"这类硬边界）。

问题实测（上半身3 转 25°，M行 58 骨 MMD 骨架 / VRM 52 骨同样）：
    最大边长拉伸 **5.52×**，绝对伸长 +19.6mm，位置都在 z≈1.09~1.22 —— 正好是
    `上半身2`(Chest, 1.020~1.095) 和 `上半身3`(UpperChest, 1.095~1.239) 的关节处：
    MPFB 的 5 段脊椎被合并成 VRM 的 4 段，过渡带只剩一两圈线，一转就折。

做法：只对**躯干骨族**做拉普拉斯平滑，限定在躯干区域内的顶点：
    w_new = w_own*(1-f) + avg(w_邻接顶点)*f，重复 N 轮；然后归一化并截断到 4 个影响。
手臂/腿/手指的权重不动 —— 那部分不该被抹平。

实测（30 轮、f=0.6）：最大拉伸 5.52× → **1.80×**，绝对伸长 +19.6mm → **+14.0mm**。
"""

import bpy
from mathutils import Vector
from collections import defaultdict

from .base import store

TORSO_VRM = ("Hips", "Spine", "Chest", "UpperChest", "Neck",
             "Shoulder.L", "Shoulder.R")
TORSO_MMD = ("下半身", "上半身", "上半身2", "上半身3", "首", "左肩", "右肩")


def smooth_weights(mesh_name=None, iterations=30, factor=0.6, max_influences=4,
                   region_z=(0.80, 1.50), region_x=0.34, bones=None,
                   region_center=None, region_radius=0.09):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}

    me = mesh.data
    gn = {g.index: g.name for g in mesh.vertex_groups}
    if bones:
        bones = [n for n in bones if n in arm.data.bones]
    else:
        bones = [n for n in (TORSO_VRM + TORSO_MMD) if n in arm.data.bones]
    if not bones:
        return {"ok": False, "error": "指定的骨一个都不在骨架里"}

    adj = defaultdict(set)
    for e in me.edges:
        a, b = e.vertices
        adj[a].add(b)
        adj[b].add(a)

    W = [dict() for _ in me.vertices]
    for v in me.vertices:
        for g in v.groups:
            if g.weight > 0:
                W[v.index][gn[g.group]] = g.weight

    if region_center is not None:
        c = Vector(region_center)
        region = [v.index for v in me.vertices if (v.co - c).length <= region_radius]
    else:
        z0, z1 = region_z
        region = [v.index for v in me.vertices if abs(v.co.x) < region_x and z0 <= v.co.z <= z1]
    in_region = set(region)

    for _ in range(iterations):
        new = {}
        for vi in region:
            nb = [j for j in adj[vi] if j in in_region]
            if not nb:
                continue
            d = {}
            for b in bones:
                val = W[vi].get(b, 0.0) * (1 - factor) + \
                      (sum(W[j].get(b, 0.0) for j in nb) / len(nb)) * factor
                if val > 0.002:
                    d[b] = val
            new[vi] = d
        for vi, d in new.items():
            for b in bones:
                if b in d:
                    W[vi][b] = d[b]
                else:
                    W[vi].pop(b, None)

    name2vg = {g.name: g for g in mesh.vertex_groups}
    touched = 0
    for vi in region:
        ws = {b: w for b, w in W[vi].items() if w > 0}
        if not ws:
            continue
        top = sorted(ws.items(), key=lambda kv: (-round(kv[1], 4), kv[0]))[:max_influences]
        tot = sum(w for _, w in top) or 1.0
        for b, w in ws.items():
            vg = name2vg.get(b)
            if vg:
                vg.remove([vi])
        for b, w in top:
            vg = name2vg.get(b)
            if vg:
                vg.add([vi], w / tot, 'REPLACE')
        touched += 1

    return {"ok": True, "mesh": mesh.name, "bones": bones, "iterations": iterations,
            "factor": factor, "region_vertices": len(region), "vertices_written": touched}


CREASE_JOINTS = {
    "shoulder": ("Shoulder", "UpperArm"),
    "elbow": ("UpperArm", "LowerArm"),
    "wrist": ("LowerArm", "Hand"),
    "hip": ("Hips", "UpperLeg"),
    "knee": ("UpperLeg", "LowerLeg"),
    "ankle": ("LowerLeg", "Foot"),
}


def _resolve_pair(arm, joint, side="L"):
    """返回 (父骨名, 子骨名, 关节位置)；支持 VRM 与 MMD 两套命名。"""
    pair = CREASE_JOINTS.get(joint)
    if pair is None:
        return None
    parent_base, child_base = pair
    # 胯：父是 Hips（无左右），子是 UpperLeg.L/R
    pairs = ([(parent_base, child_base + f".{side}")] if joint == "hip"
             else [(parent_base + f".{side}", child_base + f".{side}")])
    for p_name, c_name in pairs:
        if p_name in arm.data.bones and c_name in arm.data.bones:
            return p_name, c_name, arm.data.bones[c_name].head_local.copy()
    # MMD 日文名兜底
    mmd = {"UpperArm": ("腕", "ひじ"), "LowerArm": ("ひじ", "手首"),
           "UpperLeg": ("足", "ひざ"), "LowerLeg": ("ひざ", "足首"),
           "Hips": ("下半身", "足"), "Hand": ("手首", "手先"), "Foot": ("足首", "つま先")}
    if parent_base in mmd:
        pj, cj = mmd[parent_base]
        for suffix in ((f".{side}",) if side else ("",)):
            if pj + suffix in arm.data.bones and cj + suffix in arm.data.bones:
                return pj + suffix, cj + suffix, arm.data.bones[cj + suffix].head_local.copy()
    return None


def smooth_crease(mesh_name=None, joint="elbow", side="L", radius=0.09,
                  iterations=30, factor=0.55):
    """按球形区域平滑一个关节的父/子骨权重（抹掉权重台阶）。"""
    arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    found = _resolve_pair(arm, joint, side)
    if found is None:
        return {"ok": False, "error": f"关节 {joint} 找不到对应骨（{side}）"}
    p_name, c_name, center = found
    rep = smooth_weights(mesh_name, iterations, factor, 4, (0, 0), 9.9,
                         bones=[p_name, c_name], region_center=tuple(center),
                         region_radius=radius)
    rep.update({"joint": joint, "side": side, "parent": p_name, "child": c_name,
                "center": [round(v, 3) for v in center], "radius": radius})
    return rep

HIP_BONES = ("Hips", "UpperLeg.L", "UpperLeg.R", "下半身", "足.L", "足.R")


def smooth_hip_crease(mesh_name=None, iterations=25, factor=0.55,
                      region_z=(0.60, 0.95), region_x=0.30):
    """只在胯部对 {Hips, UpperLeg.L/R} 做局部平滑，抹掉权重台阶。"""
    return smooth_weights(mesh_name, iterations, factor, 4,
                          region_z, region_x, bones=list(HIP_BONES))


CLASSES = ()
