# -*- coding: utf-8 -*-
"""ops/symmetry.py —— 权重左右镜像（把两侧权重对齐到平均值）。

为什么需要：
    MPFB 的自动权重是**整网格一次算出来的**，同一侧的对称顶点拿到的权重并不完全相等；
    合并/裁剪到 4 个影响后，左右会出现"标签不一致"：
        实测 Foot.L 517 顶点 / Foot.R 453 顶点（质量总和只差 0.16%，但顶部影响不同）
    表现就是"右脚看着还是不对"。

做法：
    1. 用坐标散列找镜像顶点对（x ↔ -x，y/z 相同）
    2. 把 `.L` / `left*` 与 `.R` / `right*` 互换成对比较
    3. 每对顶点取两侧的**平均权重**，再写回两侧（中线顶点把左右对称骨合并取平均）
"""

import bpy

from .base import store


def _swap(name):
    if name.endswith(".L"):
        return name[:-2] + ".R"
    if name.endswith(".R"):
        return name[:-2] + ".L"
    if name.startswith("left"):
        return "right" + name[4:]
    if name.startswith("right"):
        return "left" + name[5:]
    return None


def symmetrize_weights(mesh_name=None, tolerance=1e-4, max_influences=4):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    me = mesh.data
    if not mesh.vertex_groups:
        return {"ok": False, "error": "网格没有顶点组"}

    gname = {g.index: g.name for g in mesh.vertex_groups}
    weights = []
    for v in me.vertices:
        weights.append({gname[g.group]: g.weight for g in v.groups if g.weight > 0})

    # 坐标散列：key 用"镜像后的坐标"，便于 +X 顶点找到 -X 对偶
    def key(co):
        return (round(-co.x, 4), round(co.y, 4), round(co.z, 4))

    bucket = {}
    for v in me.vertices:
        bucket.setdefault(key(v.co), []).append(v.index)

    pairs, lone, centered = [], [], []
    for v in me.vertices:
        if abs(v.co.x) <= tolerance:
            centered.append(v.index)
            continue
        if v.co.x < 0:
            continue                                  # 只在 +X 侧发起配对
        cand = bucket.get((round(v.co.x, 4), round(v.co.y, 4), round(v.co.z, 4)))
        if cand:
            pairs.append((v.index, cand[0]))
        else:
            lone.append(v.index)

    # 1) 对称对：左右骨权重取平均（注意：只能写到各自那一侧，不能把对方的骨名也塞进来）
    for a, b in pairs:
        wa, wb = weights[a], weights[b]
        merged = {}
        for name, w in wa.items():                 # a 是 +X 侧（.L），b 是镜像（.R）
            sw = _swap(name)
            if sw and sw in wb:
                merged[name] = (w + wb[sw]) * 0.5  # 同侧平均
            else:
                merged[name] = w
        for name, w in wb.items():                 # 只在对面有、本侧没有的对称骨，补到本侧
            sw = _swap(name)
            if sw and sw not in merged:
                merged[sw] = w
        weights[a] = merged
        weights[b] = {(_swap(n) or n): w for n, w in merged.items()}

    # 2) 中线顶点：左右对称骨取平均
    for i in centered:
        w = weights[i]
        fixed = {}
        for name, val in w.items():
            sw = _swap(name)
            if sw and sw in w:
                fixed[name] = (val + w[sw]) * 0.5
            else:
                fixed[name] = val
        weights[i] = fixed

    # 3) 写回（归一化 + 截断到 4 个影响）
    for name in list(gname.values()):
        vg = mesh.vertex_groups.get(name)
        if vg:
            mesh.vertex_groups.remove(vg)
    groups = {n: mesh.vertex_groups.new(name=n) for n in sorted(set(gname.values()))}

    for vi, w in enumerate(weights):
        if not w:
            groups.get("Hips") or None
            continue
        top = sorted(w.items(), key=lambda kv: (-round(kv[1], 4), kv[0]))[:max_influences]
        total = sum(x for _, x in top) or 1.0
        for name, val in top:
            if name in groups:
                groups[name].add([vi], val / total, 'REPLACE')

    return {"ok": True, "mesh": mesh.name, "pairs": len(pairs), "centered": len(centered),
            "unpaired": len(lone), "max_influences": max_influences}


CLASSES = ()
