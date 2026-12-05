# -*- coding: utf-8 -*-
"""ops/chain_weights.py —— 骨链自动刷权重（带边界过滤）。

三个过滤维度，可以叠加：

* ``filter_mode``：``none`` 全部顶点 / ``group`` 只在某个顶点组里 / ``selected`` 只刷选中的顶点
* ``normal_mode``：``off`` 不管法线 / ``outward`` 只刷朝外的面 / ``inward`` 只刷朝内的面
  （裙摆内衬、头发内层用这个分开）
* ``radius`` / ``falloff``：影响半径与衰减

权重算法：顶点到每节骨线段的距离 → ``(1 - d/radius) ** falloff`` → 取前 N → 归一化。
第一节额外分一点权重给它的父骨（``parent_share``），避免根部被拉断。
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
        return (p - a).length, a
    t = max(0.0, min(1.0, (p - a).dot(ab) / la2))
    closest = a + ab * t
    return (p - closest).length, closest


def detect_chain_bones(arm, prefix=""):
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


def _group_mask(mesh, group_name):
    vg = mesh.vertex_groups.get(group_name)
    if vg is None:
        return None
    keep = set()
    gi = vg.index
    for v in mesh.data.vertices:
        for g in v.groups:
            if g.group == gi and g.weight > 0.001:
                keep.add(v.index)
                break
    return keep


def _smooth_weights(mesh, want, iterations=1, factor=0.5):
    """对每组权重做 N 次拉普拉斯平滑（只在有边相连的顶点间平均）。"""
    if iterations <= 0:
        return want
    n = len(mesh.data.vertices)
    adj = [[] for _ in range(n)]
    for e in mesh.data.edges:
        a, b = e.vertices
        adj[a].append(b)
        adj[b].append(a)
    cur = {g: dict(pairs) for g, pairs in want.items()}
    for _ in range(int(iterations)):
        for g in cur:
            wd = cur[g]
            new = {}
            for v, w in wd.items():
                nb = adj[v]
                if not nb:
                    new[v] = w
                    continue
                avg = sum(wd.get(x, 0.0) for x in nb) / len(nb)
                new[v] = (1.0 - factor) * w + factor * avg
            cur[g] = new
    # 重新归一化（每个顶点跨组求和 = 1）
    totals = {}
    for g, wd in cur.items():
        for v, w in wd.items():
            totals[v] = totals.get(v, 0.0) + w
    for g, wd in cur.items():
        for v in list(wd):
            t = totals.get(v, 0.0)
            wd[v] = (wd[v] / t) if t > 1e-9 else 0.0
    return {g: [(v, w) for v, w in wd.items() if w > 1e-5] for g, wd in cur.items()}


_PAIRS = [(".L", ".R"), ("_L", "_R"), ("-L", "-R"), ("l-", "r-"),
          ("left", "right"), ("Left", "Right"), ("左", "右")]


def mirror_name(name):
    for a, b in _PAIRS:
        if a in name:
            return name.replace(a, b, 1)
        if b in name:
            return name.replace(b, a, 1)
    return None


def _mirror_pairs(mesh, merged):
    """把「左侧骨 → 权重」镜像到右侧同名骨，顶点按 -x 位置配对。"""
    # 空间索引：把顶点按 (-x, y, z) 圆整成 key
    index = {}
    for v in mesh.data.vertices:
        p = mesh.matrix_world @ v.co
        key = (round(-p.x, 4), round(p.y, 4), round(p.z, 4))
        index.setdefault(key, v.index)

    added, pairs_done = {}, 0
    for g, pairs in merged.items():
        twin = mirror_name(g)
        if not twin or twin in merged:
            continue
        out = []
        for idx, w in pairs:
            p = mesh.matrix_world @ mesh.data.vertices[idx].co
            key = (round(-p.x, 4), round(p.y, 4), round(p.z, 4))
            j = index.get(key)
            if j is not None:
                out.append((j, w))
        if out:
            added[twin] = out
            pairs_done += 1
    return added, pairs_done


def auto_weight_chain(mesh_name=None, armature_name=None, bones=None, prefix="",
                      radius=0.15, falloff=2.0, replace=True, max_influences=4,
                      parent_share=0.25, filter_mode="none", group_name="",
                      normal_mode="off", normal_threshold=0.15,
                      smooth=1, smooth_factor=0.5, mirror=True):
    mesh = _pick_mesh(mesh_name)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    arm = _armature_of(mesh, armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架（网格没有 Armature 修改器？）"}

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

    parents = {}
    for name, _h, _t, b in segs:
        p = b.parent.name if b.parent else None
        if p and p not in chain_bones:
            parents[name] = p

    # 边界过滤
    allow = None
    if filter_mode == "group":
        if not group_name:
            return {"ok": False, "error": "选了「只在顶点组内」，但没填组名"}
        allow = _group_mask(mesh, group_name)
        if allow is None:
            return {"ok": False, "error": f"网格上没有顶点组 {group_name}"}
        if not allow:
            return {"ok": False, "error": f"顶点组 {group_name} 里没有带权重的顶点"}
    elif filter_mode == "selected":
        allow = {v.index for v in mesh.data.vertices if v.select}
        if not allow:
            return {"ok": False, "error": "没有选中的顶点（编辑模式里选，或换过滤方式）"}

    mw = mesh.matrix_world
    nrm = mw.to_3x3().inverted().transposed()
    nverts = len(mesh.data.vertices)
    touched = skipped = 0
    per_bone = {name: 0 for name, *_ in segs}
    want = {name: [] for name, *_ in segs}
    parent_verts = {}

    for v in mesh.data.vertices:
        if allow is not None and v.index not in allow:
            continue
        p = mw @ v.co
        scored = []
        nearest = None
        best = 1e9
        for name, h, t, _b in segs:
            d, cp = _seg_dist(p, h, t)
            if d > radius:
                continue
            if d < best:
                best, nearest = d, cp
            w = (1.0 - d / radius) ** max(0.5, falloff)
            if w > 1e-4:
                scored.append((name, w, d))
        if not scored:
            continue
        if normal_mode in ("outward", "inward") and nearest is not None:
            n = (nrm @ v.normal).normalized()
            to_bone = (nearest - p)
            if to_bone.length > 1e-9:
                dot = n.dot(to_bone.normalized())        # >0 表示法线朝向骨（内侧）
                if normal_mode == "inward" and dot > normal_threshold:
                    pass
                elif normal_mode == "outward" and dot < -normal_threshold:
                    pass
                else:
                    skipped += 1
                    continue
        scored.sort(key=lambda x: (-x[1], x[2]))
        scored = scored[:max_influences]
        total = sum(w for _, w, _ in scored) or 1.0
        for name, w, _ in scored:
            want[name].append((v.index, w / total))
            per_bone[name] += 1
        touched += 1
        if parent_share > 0 and scored:
            par = parents.get(scored[0][0])
            if par:
                parent_verts.setdefault(par, []).append((v.index, parent_share))

    if touched == 0:
        hint = "把半径调大"
        if filter_mode != "none":
            hint += "，或放宽边界过滤"
        if normal_mode != "off":
            hint += "，或把法线过滤改回「不管」"
        return {"ok": False, "error": f"半径 {radius} m 内没有可用顶点（{hint}）"}

    if smooth > 0:
        want = _smooth_weights(mesh, want, smooth, smooth_factor)

    def _group(name):
        vg = mesh.vertex_groups.get(name)
        return vg or mesh.vertex_groups.new(name=name)

    # 合并「链骨 + 根父骨」→ 每顶点归一化 → 一次写回
    merged = {g: list(pairs) for g, pairs in want.items()}
    for par, pairs in parent_verts.items():
        merged.setdefault(par, []).extend(pairs)
    totals = {}
    for _g, pairs in merged.items():
        for idx, w in pairs:
            totals[idx] = totals.get(idx, 0.0) + w
    merged = {g: [(i, w / totals[i]) for i, w in pairs if totals.get(i, 0.0) > 1e-9]
              for g, pairs in merged.items()}

    mirrored = {}
    if mirror:
        mirrored, _n = _mirror_pairs(mesh, merged)
        merged.update(mirrored)

    if replace:
        for name in list(merged):
            vg = mesh.vertex_groups.get(name)
            if vg is not None:
                mesh.vertex_groups.remove(vg)

    for name, pairs in merged.items():
        if not pairs:
            continue
        vg = _group(name)
        for idx, w in pairs:
            vg.add([idx], w, 'REPLACE')

    has_mod = any(m.type == 'ARMATURE' and m.object == arm for m in mesh.modifiers)
    if not has_mod:
        mod = mesh.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm

    return {"ok": True, "mesh": mesh.name, "armature": arm.name,
            "chain_bones": len(segs), "bones": chain_bones[:12],
            "verts_touched": touched, "verts_total": nverts, "verts_skipped": skipped,
            "radius": radius, "falloff": falloff, "replace": replace,
            "filter_mode": filter_mode, "group_name": group_name,
            "normal_mode": normal_mode, "smooth": smooth,
            "mirrored_groups": sorted(mirrored) if mirror else [],
            "parent_bones": sorted(parent_verts),
            "per_bone": dict(sorted(per_bone.items())[:12]),
            "armature_modifier_added": not has_mod}


class RP_OT_chain_weights(bpy.types.Operator):
    bl_idname = "rp.chain_weights"
    bl_label = "刷骨链权重"
    bl_description = ("按顶点到骨链线段的距离自动刷权重；可按顶点组 / 选中顶点 / 法线朝向限定范围")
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
    filter_mode: bpy.props.EnumProperty(
        name="范围",
        items=[("none", "全部顶点", ""),
               ("group", "只在顶点组内", "用下面的组名；适合裙摆内衬、头发内层"),
               ("selected", "只刷选中的顶点", "编辑模式里选好")],
        default="none")
    group_name: bpy.props.StringProperty(name="顶点组", default="")
    normal_mode: bpy.props.EnumProperty(
        name="法线",
        items=[("off", "不管法线", ""),
               ("outward", "只刷朝外的面", "外壳"),
               ("inward", "只刷朝内的面", "内衬")],
        default="off")
    normal_threshold: bpy.props.FloatProperty(name="法线阈值", default=0.15, min=0.0, max=1.0)
    smooth: bpy.props.IntProperty(name="权重平滑", default=2, min=0, max=10,
                                  description="刷完做几次拉普拉斯平滑，0=不平滑")
    smooth_factor: bpy.props.FloatProperty(name="平滑强度", default=0.5, min=0.0, max=1.0)
    mirror: bpy.props.BoolProperty(name="左右镜像权重", default=True,
                                  description="刷一侧自动把权重镜像到另一侧同名骨")

    def execute(self, context):
        rep = auto_weight_chain(
            self.mesh_name or None, self.armature_name or None, None, self.prefix,
            self.radius, self.falloff, self.replace, self.max_influences, self.parent_share,
            self.filter_mode, self.group_name, self.normal_mode, self.normal_threshold,
            self.smooth, self.smooth_factor, self.mirror)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "刷权重失败"))
            return {'CANCELLED'}
        extra = f"（跳过 {rep['verts_skipped']} 个被过滤的顶点）" if rep.get("verts_skipped") else ""
        self.report({'INFO'}, f"{rep['mesh']}：{rep['verts_touched']} 顶点 / "
                              f"{rep['chain_bones']} 节骨链{extra}")
        return {'FINISHED'}


def register_props():
    S = bpy.types.Scene
    S.rp_chainw_filter = bpy.props.EnumProperty(
        name="范围",
        items=[("none", "全部", ""), ("group", "顶点组内", ""), ("selected", "选中顶点", "")],
        default="none")
    S.rp_chainw_group = bpy.props.StringProperty(name="组名", default="")
    S.rp_chainw_smooth = bpy.props.IntProperty(name="权重平滑", default=2, min=0, max=10)
    S.rp_chainw_mirror = bpy.props.BoolProperty(name="镜像权重", default=True)
    S.rp_chainw_normal = bpy.props.EnumProperty(
        name="法线",
        items=[("off", "不看法线", ""), ("outward", "只刷外侧", ""), ("inward", "只刷内侧", "")],
        default="off")


def unregister_props():
    for n in ("filter", "group", "normal", "smooth", "mirror"):
        if hasattr(bpy.types.Scene, "rp_chainw_" + n):
            delattr(bpy.types.Scene, "rp_chainw_" + n)


CLASSES = (RP_OT_chain_weights,)
