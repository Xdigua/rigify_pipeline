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


CLASSES = (RP_OT_prune_weights, RP_OT_merge_pad_weights)
