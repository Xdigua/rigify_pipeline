# -*- coding: utf-8 -*-
"""ops/spine.py —— 躯干权重按"圆柱"分配（让胸腹截面整体转，而不是前折后跟）。

问题实测：旋转 `上半身3`(UpperChest) 25° 时，同一高度的权重差得离谱：

    z=1.20  上半身3 权重：前胸 0.39 / 侧 0.70 / 后背 0.86
    z=1.28  上半身3 权重：前胸 0.58 / 侧 0.41 / 后背 0.94

后背几乎完全跟随、前胸只跟一半 → 躯干像被"折"了一下，前/后位移比只有 0.4~0.5，
看起来就是"移动胸口骨，胸部变形"。

修法（经典脊椎绑定做法）：让躯干骨的权重**只跟高度 z 有关，与前后左右无关**：
    1. 取躯干顶点（|x|<0.22，z 0.85~1.45，手臂权重 <0.5）
    2. 按 1cm 高度带统计各躯干骨的**归一分权重**并做 ±3cm 移动平均
    3. 每个顶点保留原躯干总权重（腋下手臂份额不变），内部按高度带剖面重新分配
    4. 归一化 → 只留 4 个影响

实测（同一具骨架）：前/后位移比 **0.44 → 0.97**，最大伸长 4.4mm（25°）/ 8.9mm（45°）。
"""

import bpy
from collections import defaultdict

from .base import store

TORSO_NAMES = ("下半身", "上半身", "上半身2", "上半身3", "首",
               "Hips", "Spine", "Chest", "UpperChest", "Neck")
ARM_HINTS = ("腕", "Arm", "手首", "Hand")


def cylindrical_spine_weights(mesh_name=None, band_width=0.02, profile_smooth=0.031,
                             region_z=(0.85, 1.45), region_x=0.22, max_influences=4):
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
    TORSO = [n for n in TORSO_NAMES if n in arm.data.bones]
    if not TORSO:
        return {"ok": False, "error": "骨架里没有躯干骨"}
    tset = set(TORSO)

    z0, z1 = region_z
    picked = []
    for v in me.vertices:
        if abs(v.co.x) >= region_x or not (z0 <= v.co.z <= z1):
            continue
        w = {gn[g.group]: g.weight for g in v.groups if g.weight > 0}
        limb = sum(val for n, val in w.items()
                   if n not in tset and any(h in n for h in ARM_HINTS))
        if limb > 0.5:
            continue
        picked.append((v.index, v.co.z, w))
    if not picked:
        return {"ok": False, "error": "没有可处理的躯干顶点"}

    # 1) 高度带统计（先在各顶点内部把躯干权重归一化，避免腋下带偏平均）
    bands = defaultdict(lambda: defaultdict(float))
    for _vi, z, w in picked:
        key = round(z / band_width) * band_width
        tot = sum(v for n, v in w.items() if n in tset)
        if tot <= 0:
            continue
        for n in TORSO:
            if n in w:
                bands[key][n] += w[n] / tot
    for k in bands:
        s = sum(bands[k].values()) or 1.0
        for n in bands[k]:
            bands[k][n] /= s
    keys = sorted(bands)

    # 2) 跨带移动平均 → z 方向单调、无台阶
    prof = {}
    for k in keys:
        acc = defaultdict(float)
        cnt = 0
        for k2 in keys:
            if abs(k2 - k) <= profile_smooth:
                for n, val in bands[k2].items():
                    acc[n] += val
                cnt += 1
        prof[k] = {n: val / cnt for n, val in acc.items()}

    # 3) 按剖面重写
    name2vg = {g.name: g for g in mesh.vertex_groups}
    changed = 0
    for vi, z, w in picked:
        key = min(keys, key=lambda k: abs(k - z))
        torso_total = sum(v for n, v in w.items() if n in tset)
        if torso_total <= 0:
            continue
        new = {n: v for n, v in w.items() if n not in tset}
        for n, frac in prof[key].items():
            val = frac * torso_total
            if val > 0.005:
                new[n] = new.get(n, 0.0) + val
        top = sorted(new.items(), key=lambda kv: (-round(kv[1], 4), kv[0]))[:max_influences]
        total = sum(v for _, v in top) or 1.0
        for gi, _w in [(g.group, g.weight) for g in me.vertices[vi].groups]:
            mesh.vertex_groups[gi].remove([vi])
        for n, v in top:
            vg = name2vg.get(n)
            if vg:
                vg.add([vi], v / total, 'REPLACE')
        changed += 1

    return {"ok": True, "mesh": mesh.name, "torso_bones": TORSO,
            "bands": len(keys), "vertices_written": changed}


CLASSES = ()
