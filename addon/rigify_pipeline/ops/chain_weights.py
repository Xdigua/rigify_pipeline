# -*- coding: utf-8 -*-
"""ops/chain_weights.py —— 给骨链（头发 / 裙摆 / 衣摆）自动刷网格权重。

做法：按"顶点到骨线段的距离"给权重，越近越大，归一化后写进顶点组。

* ``radius``   —— 影响半径（米），离骨链超过这个距离的顶点不动
* ``falloff``  —— 衰减指数，2 = 平滑，4 = 更"硬"（靠骨越近权重越集中）
* ``replace``  —— 是否先清空同名的旧顶点组（默认清）
* 每条链还会把最靠根的一节匀一点权重给父骨，避免根部被拉断

只处理"骨链骨"（默认自动识别名字形如 ``xxx_01/02/03`` 的新骨，
也可以显式传 bones 列表）。
"""

import re

import bpy
from mathutils import Vector

from .base import store

CHAIN_RE = re.compile(r"^(?P<base>.+?)_(?P<idx>\d{2})$")


def _pick_mesh(mesh_name=None):
    if mesh_name:
        o = bpy.data.objects.get(mesh_name)
        return o if o and o.type == 'MESH' else None
    o = bpy.context.view_layer.objects.active
    if o and o.type == 'MESH':
        return o
    arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    for m in bpy.context.scene.objects:
        if m.type != 'MESH':
            continue
        if any(mod.type == 'ARMATURE' and mod.object == arm for mod in m.modifiers):
            return m
    return next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)


def _armature_of(mesh, armature_name=None):
    if armature_name:
        o = bpy.data.objects.get(armature_name)
        return o if o and o.type == 'ARMATURE' else None
    for mod in mesh.modifiers:
        if mod.type == 'ARMATURE' and mod.object:
            return mod.object
    return next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)


def _seg_dist(p, a, b):
    ab = b - a
    la2 = ab.length_squared
    if la2 < 1e-12:
        return (p - a).length
    t = max(0.0, min(1.0, (p - a).dot(ab) / la2))
    return (p - (a + ab * t)).length


def detect_chain_bones(arm, prefix=""):
    """找出形如 base_01 / base_02 的骨链骨，按 base 分组。"""
    groups = {}
    for b in arm.data.bones:
        if prefix and not b.name.startswith(prefix):
            continue
        m = CHAIN_RE.match(b.name)
        if m:
            groups.setdefault(m.group("base"), []).append(b.name)
    for k in groups:
        groups[k].sort()
    return groups


def auto_weight_chain(mesh_name=None, armature_name=None, bones=None, prefix="",
                      radius=0.15, falloff=2.0, replace=True, max_influences=4,
                      parent_share=0.25):
    mesh = _pick_mesh(mesh_name)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    arm = _armature_of(mesh, armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架（网格没有 Armature 修改器？）"}

    # 目标骨
    if bones:
        chain_bones = list(bones)
    else:
        groups = detect_chain_bones(arm, prefix)
        if not groups:
            return {"ok": False, "error": "没找到形如 xxx_01/02 的骨链骨（先建骨链，或显式给 bones）"}
        chain_bones = [n for names in groups.values() for n in names]

    aw = arm.matrix_world
    segs = []
    for name in chain_bones:
        b = arm.data.bones.get(name)
        if b is None:
            continue
        segs.append((name, aw @ b.head_local, aw @ b.tail_local, b))
    if not segs:
        return {"ok": False, "error": "骨链骨在骨架里不存在"}

    # 根骨（每节链的父骨，通常是基础骨）
    parents = {}
    for name, _h, _t, b in segs:
        p = b.parent.name if b.parent else None
        if p and p not in chain_bones:
            parents[name] = p

    mw = mesh.matrix_world
    nverts = len(mesh.data.vertices)
    touched = 0
    per_bone = {name: 0 for name, *_ in segs}

    # 收集：先算所有权重到内存
    want = {name: [] for name, *_ in segs}
    parent_verts = {}
    for v in mesh.data.vertices:
        p = mw @ v.co
        scored = []
        for name, h, t, _b in segs:
            d = _seg_dist(p, h, t)
            if d > radius:
                continue
            w = (1.0 - d / radius) ** max(0.5, falloff)
            if w > 1e-4:
                scored.append((name, w, d))
        if not scored:
            continue
        scored.sort(key=lambda x: (-x[1], x[2]))
        scored = scored[:max_influences]
        total = sum(w for _, w, _ in scored) or 1.0
        for name, w, _ in scored:
            want[name].append((v.index, w / total))
            per_bone[name] += 1
        touched += 1
        # 根骨那一节额外分一点给父骨
        if parent_share > 0 and scored:
            first = scored[0][0]
            par = parents.get(first)
            if par:
                parent_verts.setdefault(par, []).append((v.index, parent_share))

    if touched == 0:
        return {"ok": False, "error": f"半径 {radius} m 内没有任何顶点（把半径调大，或确认网格位置）"}

    # 写顶点组
    def _group(name):
        vg = mesh.vertex_groups.get(name)
        if vg is None:
            vg = mesh.vertex_groups.new(name=name)
        return vg

    if replace:
        for name in list(want) + list(parent_verts):
            vg = mesh.vertex_groups.get(name)
            if vg is not None:
                mesh.vertex_groups.remove(vg)

    for name, pairs in want.items():
        if not pairs:
            continue
        vg = _group(name)
        for idx, w in pairs:
            vg.add([idx], w, 'REPLACE')
    for name, pairs in parent_verts.items():
        if not pairs:
            continue
        vg = _group(name)
        for idx, w in pairs:
            vg.add([idx], w, 'ADD')          # 叠加在已有权重上，不抢别的骨

    # 保证有 Armature 修改器
    has_mod = any(m.type == 'ARMATURE' and m.object == arm for m in mesh.modifiers)
    if not has_mod:
        mod = mesh.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm

    return {"ok": True, "mesh": mesh.name, "armature": arm.name,
            "chain_bones": len(segs), "bones": chain_bones[:12],
            "verts_touched": touched, "verts_total": nverts,
            "radius": radius, "falloff": falloff, "replace": replace,
            "parent_bones": sorted(parent_verts),
            "per_bone": dict(sorted(per_bone.items())[:12]),
            "armature_modifier_added": not has_mod}


class RP_OT_chain_weights(bpy.types.Operator):
    bl_idname = "rp.chain_weights"
    bl_label = "刷骨链权重"
    bl_description = ("按顶点到骨链线段的距离自动刷权重：半径内越近权重越大，"
                      "归一化后写入顶点组（默认先清掉同名旧组）")
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格", default="")
    armature_name: bpy.props.StringProperty(name="骨架", default="")
    prefix: bpy.props.StringProperty(name="骨名前缀", default="",
                                     description="只处理以此开头的骨链骨；留空=全部 xxx_01 形式")
    radius: bpy.props.FloatProperty(name="影响半径 (m)", default=0.15, min=0.01, max=2.0)
    falloff: bpy.props.FloatProperty(name="衰减", default=2.0, min=0.5, max=8.0)
    replace: bpy.props.BoolProperty(name="替换旧权重", default=True)
    max_influences: bpy.props.IntProperty(name="每顶点最多骨数", default=4, min=1, max=8)
    parent_share: bpy.props.FloatProperty(name="根部给父骨的权重", default=0.25, min=0.0, max=1.0)

    def execute(self, context):
        rep = auto_weight_chain(
            self.mesh_name or None, self.armature_name or None, None, self.prefix,
            self.radius, self.falloff, self.replace, self.max_influences, self.parent_share)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "刷权重失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{rep['mesh']}：{rep['verts_touched']} 顶点 / {rep['chain_bones']} 节骨链")
        return {'FINISHED'}


CLASSES = (RP_OT_chain_weights,)
