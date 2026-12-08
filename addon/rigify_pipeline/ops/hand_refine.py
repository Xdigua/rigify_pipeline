# -*- coding: utf-8 -*-
"""ops/hand_refine.py —— 手部精修：手指区域平滑细分 + 按距离重算手指权重。

为什么需要：MPFB 这套安装只有 base.obj（标准人体），**没有单独的高精度手部网格**，
手指每节环线很少、权重又是"一根骨 100%"，抓握时关节会塌成细杆。
这里用两步补救：
    1) 手指面片做**平滑**细分（不是线性切分），补出关节环线
    2) 用"点到骨骼线段距离"重算手指权重，关节处自然混合 → 弯曲不再折角
"""
import bmesh
import bpy
from mathutils import Vector

from .base import pick_armature, store

FINGER_KEYS = ("index", "middle", "ring", "little", "thumb")
SEG_KEYS = ("proximal", "intermediate", "distal", "metacarpal",
            "人指１", "人指２", "人指３", "中指１", "中指２", "中指３",
            "薬指１", "薬指２", "薬指３", "小指１", "小指２", "小指３",
            "親指０", "親指１", "親指２")


def _is_finger_group(name):
    low = name.lower()
    return any(k in low for k in FINGER_KEYS)


def _finger_verts(mesh, thresh=0.05):
    gi = {g.index for g in mesh.vertex_groups if _is_finger_group(g.name)}
    if not gi:
        return [], gi
    out = []
    for v in mesh.data.vertices:
        if any(g.group in gi and g.weight > thresh for g in v.groups):
            out.append(v.index)
    return out, gi


def _seg_dist(p, a, b):
    ab = b - a
    t = 0.0 if ab.length_squared < 1e-12 else max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (p - (a + ab * t)).length


def refine_hand(mesh_name=None, armature_name=None, cuts=2, smooth=0.6, weight_blend=0.55):
    """平滑细分手指 + 重算手指权重。"""
    arm = pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else None
    if mesh is None:
        mesh = next((o for o in bpy.data.objects if o.type == 'MESH'
                     and any(m.type == 'ARMATURE' for m in o.modifiers)), None)
    if mesh is None:
        return {"ok": False, "error": "没找到绑定网格"}

    verts, gi = _finger_verts(mesh)
    if not verts:
        return {"ok": False, "error": "网格里没有手指权重顶点",
                "hint": "先「给模型建骨架」绑定权重"}

    before = len(mesh.data.vertices)

    # ---- 1) 平滑细分手指面片 ----
    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    bm.verts.ensure_lookup_table()
    vset = set(verts)
    faces = [f for f in bm.faces if all(v.index in vset for v in f.verts)]
    if faces and cuts > 0:
        edges = list({e for f in faces for e in f.edges})
        bmesh.ops.subdivide_edges(bm, edges=edges, cuts=cuts, use_grid_fill=True,
                                  smooth=smooth, smooth_falloff='LINEAR')
    bm.to_mesh(mesh.data)
    bm.free()
    mesh.data.update()
    for md in mesh.modifiers:
        if md.type == 'ARMATURE':
            md.use_deform_preserve_volume = True

    # ---- 2) 按距离重算手指权重 ----
    # 收集手指骨段（世界坐标）
    segs = {}      # group_index -> (a, b) 世界线段
    for g in mesh.vertex_groups:
        if not _is_finger_group(g.name):
            continue
        bn = arm.data.bones.get(g.name)
        if bn is None:
            continue
        a = arm.matrix_world @ bn.head_local
        b = arm.matrix_world @ bn.tail_local
        segs[g.index] = (a, b)
    if not segs:
        return {"ok": False, "error": "骨架里没有对应的手指骨"}

    mw = mesh.matrix_world
    co = [mw @ v.co for v in mesh.data.vertices]
    radius = {}
    for gi_, (a, b) in segs.items():
        radius[gi_] = max(0.004, (b - a).length * 0.55)   # 影响半径 ≈ 指节长的一半

    touched = 0
    for vi in verts + [v.index for v in mesh.data.vertices if v.index >= before]:
        p = co[vi]
        # 只用该手这一侧的手指骨
        side_ok = {}
        for gi_, (a, b) in segs.items():
            name = mesh.vertex_groups[gi_].name
            if (p.x >= 0) != ("left" in name.lower() or name.endswith(".L")):
                continue
            side_ok[gi_] = _seg_dist(p, a, b)
        if not side_ok:
            continue
        dmin = min(side_ok.values())
        weights = {}
        for gi_, d in side_ok.items():
            r = radius[gi_] * (1.0 + weight_blend)
            if d <= r:
                w = (1.0 - d / r) ** 1.5
                if w > 1e-4:
                    weights[gi_] = w
        if not weights:
            nearest = min(side_ok, key=side_ok.get)
            weights = {nearest: 1.0}
        tot = sum(weights.values())
        # 清掉该顶点原有的手指权重，再写新的
        for gi_ in segs:
            g = mesh.vertex_groups[gi_]
            try:
                g.remove([vi])
            except Exception:
                pass
        for gi_, w in weights.items():
            mesh.vertex_groups[gi_].add([vi], w / tot, 'REPLACE')
        touched += 1

    # 归一化（手指骨之外的身体权重保持不变，这里只处理有手指权重的顶点）
    prev = bpy.context.view_layer.objects.active
    bpy.context.view_layer.objects.active = mesh
    try:
        bpy.ops.object.vertex_group_normalize_all(group_select_mode='ALL', lock_active=False)
    except Exception:
        pass
    if prev is not None:
        bpy.context.view_layer.objects.active = prev

    return {"ok": True, "mesh": mesh.name, "before": before, "after": len(mesh.data.vertices),
            "faces": len(faces), "vertices": touched, "bones": len(segs),
            "summary": f"{mesh.name}：手指细分 {before}→{len(mesh.data.vertices)} 顶点，"
                       f"重算 {touched} 个顶点权重（{len(segs)} 根手指骨）"}


class RP_OT_hand_refine(bpy.types.Operator):
    bl_idname = "rp.hand_refine"
    bl_label = "手部精修"
    bl_description = "手指区域平滑细分 + 按骨距重算权重（修抓握时指尖塌陷）"
    bl_options = {'REGISTER', 'UNDO'}

    cuts: bpy.props.IntProperty(name="细分次数", default=2, min=0, max=3)
    smooth: bpy.props.FloatProperty(name="平滑度", default=0.6, min=0.0, max=1.0)
    weight_blend: bpy.props.FloatProperty(name="权重混合", default=0.55, min=0.0, max=1.5)
    mesh_name: bpy.props.StringProperty(name="网格", default="")

    def execute(self, context):
        rep = refine_hand(self.mesh_name or None, None, self.cuts, self.smooth, self.weight_blend)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败") + " ｜ " + (rep.get("hint") or ""))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_hand_refine,)
