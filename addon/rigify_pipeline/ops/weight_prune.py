# -*- coding: utf-8 -*-
"""ops/weight_prune.py —— 远距离权重清理。

问题实例：Human 上 x≈0.82 的顶点被 leftMiddleDistal / Middle4.L 各 0.5 影响，
手指一转它就被拉到 5.4× —— 这是"权重泄漏"，不是动作问题。

做法：对每个顶点，量它到每个影响骨（骨段）的距离；
      距离 > max(3×骨长, 0.06×模型高) 的影响直接删掉，然后归一化。
"""
import bpy
from mathutils import Vector

from .base import store


def _seg_dist(p, a, b):
    ab = b - a
    t = 0.0 if ab.length_squared < 1e-12 else max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (p - (a + ab * t)).length


def prune_far_weights(mesh_name=None, bone_ratio=3.0, height_ratio=0.06, dry_run=False):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        return {"ok": False, "error": "没选中网格"}
    arm = next((md.object for md in mesh.modifiers if md.type == 'ARMATURE' and md.object), None)
    if arm is None:
        return {"ok": False, "error": "网格没有绑定骨架"}

    co = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    zs = [c.z for c in co]
    H = max(zs) - min(zs)
    limit_h = H * height_ratio

    # 每根骨的世界骨段
    seg = {}
    for b in arm.data.bones:
        if not b.use_deform:
            continue
        h = arm.matrix_world @ b.head_local
        t = arm.matrix_world @ b.tail_local
        seg[b.name] = (h, t, max(b.length, 1e-4))

    idx_name = {vg.index: vg.name for vg in mesh.vertex_groups}
    removed = 0
    touched = 0
    per_bone = {}
    for v in mesh.data.vertices:
        p = mesh.matrix_world @ v.co
        bad = []
        for g in v.groups:
            name = idx_name.get(g.group)
            s = seg.get(name)
            if s is None or g.weight <= 0:
                continue
            h, t, blen = s
            d = _seg_dist(p, h, t)
            if d > max(blen * bone_ratio, limit_h):
                bad.append((name, round(d, 3), round(blen, 3)))
        if not bad:
            continue
        touched += 1
        removed += len(bad)
        for name, d, blen in bad:
            per_bone[name] = per_bone.get(name, 0) + 1
            if not dry_run:
                mesh.vertex_groups[name].remove([v.index])

    if not dry_run and touched:
        # 归一化
        for v in mesh.data.vertices:
            tot = sum(g.weight for g in v.groups)
            if tot > 1e-6 and abs(tot - 1.0) > 1e-4:
                for g in v.groups:
                    mesh.vertex_groups[idx_name[g.group]].add([v.index], g.weight / tot, 'REPLACE')

    return {"ok": True, "mesh": mesh.name, "armature": arm.name,
            "vertices_touched": touched, "weights_removed": removed,
            "per_bone": dict(sorted(per_bone.items(), key=lambda x: -x[1])[:8]),
            "dry_run": dry_run,
            "summary": f"{mesh.name}：{touched} 个顶点清掉 {removed} 条远距离权重"
                       + ("（预览）" if dry_run else "")}


class RP_OT_prune_weights(bpy.types.Operator):
    bl_idname = "rp.prune_weights"
    bl_label = "清远距离权重"
    bl_description = "删掉骨头离顶点太远的权重影响（权重泄漏 → 一转弯就飞）"
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格", default="")
    bone_ratio: bpy.props.FloatProperty(name="骨长倍数", default=3.0, min=1.0, max=10.0)
    height_ratio: bpy.props.FloatProperty(name="身高比例", default=0.06, min=0.01, max=0.3)
    dry_run: bpy.props.BoolProperty(name="只预览", default=False)

    def execute(self, context):
        rep = prune_far_weights(self.mesh_name or None, self.bone_ratio,
                                self.height_ratio, self.dry_run)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


def merge_pad_weights(mesh_name=None, dry_run=False):
    """把 Index4.L / Middle4.L 这类补位骨的权重并到父骨。"""
    import re
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        return {"ok": False, "error": "没选中网格"}
    arm = next((md.object for md in mesh.modifiers if md.type == 'ARMATURE' and md.object), None)
    if arm is None:
        return {"ok": False, "error": "网格没有绑定骨架"}

    pads = [b for b in arm.data.bones if re.match(r"^(Index|Middle|Ring|Pinky|Thumb)4\.", b.name)]
    if not pads:
        return {"ok": True, "merged": [], "vertices": 0, "summary": "没有需要合并的补位骨"}

    merged = []
    for b in pads:
        parent = b.parent
        if parent is None:
            continue
        src = mesh.vertex_groups.get(b.name)
        dst = mesh.vertex_groups.get(parent.name) or mesh.vertex_groups.new(name=parent.name)
        if src is None:
            merged.append(b.name)
            continue
        moved = 0
        for v in mesh.data.vertices:
            w = 0.0
            for g in v.groups:
                if g.group == src.index:
                    w = g.weight
                    break
            if w > 0:
                dst.add([v.index], w, 'ADD')
                moved += 1
        if not dry_run:
            mesh.vertex_groups.remove(src)
        merged.append(f"{b.name}→{parent.name}")
        print(f"  {b.name} → {parent.name}: {moved} 顶点")

    if not dry_run:
        idx_name = {vg.index: vg.name for vg in mesh.vertex_groups}
        for v in mesh.data.vertices:
            tot = sum(g.weight for g in v.groups)
            if tot > 1e-6 and abs(tot - 1.0) > 1e-4:
                for g in v.groups:
                    mesh.vertex_groups[idx_name[g.group]].add([v.index], g.weight / tot, 'REPLACE')

    return {"ok": True, "mesh": mesh.name, "merged": merged,
            "summary": f"已把 {len(merged)} 根补位骨的权重并到父骨"
                       + ("（预览）" if dry_run else "")}


class RP_OT_merge_pad_weights(bpy.types.Operator):
    bl_idname = "rp.merge_pad_weights"
    bl_label = "合并补位骨权重"
    bl_description = "把 Index4.L 这类无动画的补位骨权重并到父骨（修指尖被对拉变形）"
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格", default="")
    dry_run: bpy.props.BoolProperty(name="只预览", default=False)

    def execute(self, context):
        rep = merge_pad_weights(self.mesh_name or None, self.dry_run)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


def smooth_hand_weights(mesh_name=None, iterations=8, factor=0.5, reach=0.62, dry_run=False, bones=None):
    """手部（|x| > reach 或名字含 hand/finger 的区域）权重平滑。"""
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        return {"ok": False, "error": "没选中网格"}
    arm = next((md.object for md in mesh.modifiers if md.type == 'ARMATURE' and md.object), None)
    if arm is None:
        return {"ok": False, "error": "网格没有绑定骨架"}

    co = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    if bones:
        hand_bones = {b.name for b in arm.data.bones if b.name in set(bones)}
    else:
        hand_bones = {b.name for b in arm.data.bones
                      if any(k in b.name.lower() for k in ("hand", "index", "middle", "ring", "little", "pinky", "thumb"))}
    gi = {vg.index: vg.name for vg in mesh.vertex_groups}
    region = set()
    for i, c in enumerate(co):
        if bones:
            # 按骨影响筛：这些骨有权重的顶点
            for g in mesh.data.vertices[i].groups:
                if gi.get(g.group) in hand_bones and g.weight > 0.05:
                    region.add(i)
                    break
        elif abs(c.x) > reach:
            region.add(i)
    # 再把"权重里有手骨"的顶点也纳入
    for v in mesh.data.vertices:
        if v.index in region:
            continue
        for g in v.groups:
            if gi.get(g.group) in hand_bones and g.weight > 0.2:
                region.add(v.index)
                break
    if not region:
        return {"ok": False, "error": "没找到手部顶点",
                "hint": "确认手掌在 |x| > reach 的位置（T/A 形手臂伸开）"}

    # 构建邻接
    adj = {i: set() for i in region}
    for e in mesh.data.edges:
        a, b = e.vertices
        if a in region and b in region:
            adj[a].add(b); adj[b].add(a)

    # 权重表：{vidx: {bone_name: w}}
    weights = {}
    for i in region:
        weights[i] = {gi[g.group]: g.weight for g in mesh.data.vertices[i].groups
                      if gi.get(g.group) in hand_bones and g.weight > 0}

    for _ in range(max(1, int(iterations))):
        new = {}
        for i in region:
            acc = dict(weights[i])
            nbrs = adj[i]
            if nbrs:
                avg = {}
                for j in nbrs:
                    for k, w in weights[j].items():
                        avg[k] = avg.get(k, 0.0) + w / len(nbrs)
                for k, w in avg.items():
                    acc[k] = acc.get(k, 0.0) * (1 - factor) + w * factor
            tot = sum(acc.values())
            if tot > 1e-9:
                acc = {k: v / tot for k, v in acc.items() if v / tot > 0.01}
                t2 = sum(acc.values())
                acc = {k: v / t2 for k, v in acc.items()}
            new[i] = acc
        weights = new

    if not dry_run:
        for i, tbl in weights.items():
            for name in hand_bones:
                vg = mesh.vertex_groups.get(name)
                if vg is not None:
                    vg.remove([i])
            for name, w in tbl.items():
                vg = mesh.vertex_groups.get(name) or mesh.vertex_groups.new(name=name)
                vg.add([i], w, 'REPLACE')

    return {"ok": True, "mesh": mesh.name, "vertices": len(region),
            "iterations": int(iterations), "factor": factor, "dry_run": dry_run,
            "summary": f"{mesh.name}：手部 {len(region)} 顶点平滑 {int(iterations)} 次"
                       + ("（预览）" if dry_run else "")}


class RP_OT_smooth_hand_weights(bpy.types.Operator):
    bl_idname = "rp.smooth_hand_weights"
    bl_label = "手部权重平滑"
    bl_description = "手掌/手指权重按网格邻接平滑，修指蹼尖刺"
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格", default="")
    iterations: bpy.props.IntProperty(name="次数", default=8, min=1, max=30)
    factor: bpy.props.FloatProperty(name="强度", default=0.5, min=0.1, max=1.0)
    reach: bpy.props.FloatProperty(name="手部范围(m)", default=0.62, precision=3)
    bones: bpy.props.StringProperty(name="指定骨", default="",
                                    description="逗号分隔的骨名；留空=按手部骨自动判断")
    dry_run: bpy.props.BoolProperty(name="只预览", default=False)

    def execute(self, context):
        blist = [x.strip() for x in (self.bones or "").split(",") if x.strip()] or None
        rep = smooth_hand_weights(self.mesh_name or None, self.iterations, self.factor,
                                  self.reach, self.dry_run, blist)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_prune_weights, RP_OT_merge_pad_weights, RP_OT_smooth_hand_weights)
