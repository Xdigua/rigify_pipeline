# -*- coding: utf-8 -*-
"""ops/shape_mod.py —— 参数化膨胀（修改器版，不动 target 链）。

滑条拉满、倍率加倍都会让 MPFB 的 target 外推到走形；
这条路改成**加修改器**：先按高度/横向位置建一个渐变的顶点组，
再挂 Simple Deform(BULGE) + 可选 Cast(球化) + 轻量 Smooth。

好处：
* 只改几何，target / shape key 一根不动，随时可以「移除」回到原样；
* 渐变态的顶点组保证腿部/手臂边界平滑，不会像外推那样出肿块；
* 和滑条可叠加：滑条管"基础体型"，修改器管"还想更粗"。
"""

import bpy
from mathutils import Vector

from .base import store

PREFIX = "RP_Bulge"
REGION_ITEMS = [("legs", "腿", ""), ("arms", "臂", ""), ("both", "腿+臂", "")]


def _pick_mesh(mesh_name=None):
    if mesh_name:
        o = bpy.data.objects.get(mesh_name)
        return o if o and o.type == 'MESH' else None
    o = bpy.context.view_layer.objects.active
    if o and o.type == 'MESH':
        return o
    return next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)


def _bounds(mesh):
    pts = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    if not pts:
        return 0, 0, 0, 0, 0, 0
    return (min(p.x for p in pts), max(p.x for p in pts),
            min(p.y for p in pts), max(p.y for p in pts),
            min(p.z for p in pts), max(p.z for p in pts))


def _build_group(mesh, region):
    """按「高度 + 横向位置」生成渐变权重，避免硬边。"""
    name = f"{PREFIX}_{region}"
    vg = mesh.vertex_groups.get(name)
    if vg is None:
        vg = mesh.vertex_groups.new(name=name)
    else:
        vg.remove([v.index for v in mesh.data.vertices])
    x0, x1, _y0, _y1, z0, z1 = _bounds(mesh)
    H = (z1 - z0) or 1.0
    span = max(abs(x0), abs(x1)) or 1.0
    n = 0
    for v in mesh.data.vertices:
        p = mesh.matrix_world @ v.co
        h = (p.z - z0) / H
        w = 0.0
        if region in ("legs", "both"):
            if h < 0.40:
                w = 1.0
            elif h < 0.52:                      # 胯部以上渐渐消失
                w = (0.52 - h) / 0.12
        if region in ("arms", "both"):
            ax = abs(p.x) / span
            if 0.44 < h < 0.96:
                if ax > 0.72:
                    w = max(w, 1.0)
                elif ax > 0.56:
                    w = max(w, (ax - 0.56) / 0.16)
        if w > 1e-3:
            vg.add([v.index], min(1.0, w), 'REPLACE')
            n += 1
    return vg, n, (x0, x1, _y0, _y1, z0, z1)


def _origin(mesh, region, bounds):
    """膨胀中心：腿部放在膝上一点，手臂放在肩部中点。"""
    x0, x1, y0, y1, z0, z1 = bounds
    H = z1 - z0
    name = f"{PREFIX}_origin_{region}"
    empty = bpy.data.objects.get(name)
    if empty is None:
        empty = bpy.data.objects.new(name, None)
        bpy.context.scene.collection.objects.link(empty)
    empty.empty_display_type = 'SPHERE'
    empty.empty_display_size = 0.05
    z = z0 + (0.30 if region == "legs" else 0.72) * H
    # 已经是世界坐标，不能再乘 matrix_world（乘了会把中心推到别处，膨胀就乱）
    empty.location = Vector(((x0 + x1) / 2.0, (y0 + y1) / 2.0, z))
    empty.parent = None
    return empty


def _cleanup(mesh, region=None):
    gone = []
    for mod in list(mesh.modifiers):
        if not mod.name.startswith(PREFIX):
            continue
        suffix = mod.name.rsplit("_", 1)[-1]
        if region and suffix != region:
            continue
        gone.append(mod.name)
        mesh.modifiers.remove(mod)
    for ob in list(bpy.data.objects):
        if ob.name.startswith(f"{PREFIX}_origin"):
            suffix = ob.name.rsplit("_", 1)[-1]
            if region and suffix != region:
                continue
            bpy.data.objects.remove(ob, do_unlink=True)
    vg_name = f"{PREFIX}_{region}" if region else None
    if vg_name and mesh.vertex_groups.get(vg_name):
        mesh.vertex_groups.remove(mesh.vertex_groups[vg_name])
    elif not region:
        for vg in list(mesh.vertex_groups):
            if vg.name.startswith(PREFIX):
                mesh.vertex_groups.remove(vg)
    return gone


def add_bulge(mesh_name=None, region="legs", amount=0.25, roundness=0.0,
              smooth_iter=2, smooth_factor=0.5):
    mesh = _pick_mesh(mesh_name)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    amount = max(0.0, min(1.0, float(amount)))
    # 先清旧的（_cleanup 会删同名顶点组），再建新组 —— 顺序反了的话
    # 刚建好的组会被删掉，修改器的 vertex_group 变空，等于对全身生效
    _cleanup(mesh, region)

    vg, n, bounds = _build_group(mesh, region)
    if n == 0:
        return {"ok": False, "error": f"按该范围没选中任何顶点（{region}）"}

    empty = _origin(mesh, region, bounds)

    # Blender 5.x 的 Simple Deform 没有 BULGE：用 STRETCH + 锁住 Z 轴，
    # 就是在 X/Y 平面横向膨胀（正是"腿变粗"要的效果）
    b = mesh.modifiers.new(f"{PREFIX}_bulge_{region}", 'SIMPLE_DEFORM')
    b.deform_method = 'STRETCH'
    b.deform_axis = 'Z'
    for axis in ("x", "y", "z"):
        if hasattr(b, f"lock_{axis}"):
            setattr(b, f"lock_{axis}", axis == "z")
    b.factor = -amount   # STRETCH 正数会收缩，取负才是外扩
    b.vertex_group = vg.name
    try:
        b.origin = empty
    except Exception:
        pass

    made = [b.name]
    if roundness > 0:
        c = mesh.modifiers.new(f"{PREFIX}_cast_{region}", 'CAST')
        c.cast_type = 'SPHERE'
        c.factor = max(0.0, min(1.0, float(roundness)))
        c.vertex_group = vg.name
        c.control_ob = empty
        made.append(c.name)
    if smooth_iter > 0:
        s = mesh.modifiers.new(f"{PREFIX}_smooth_{region}", 'SMOOTH')
        s.iterations = int(smooth_iter)
        s.factor = max(0.0, min(1.0, float(smooth_factor)))
        s.vertex_group = vg.name
        made.append(s.name)

    return {"ok": True, "mesh": mesh.name, "region": region, "amount": amount,
            "roundness": roundness, "smooth_iter": smooth_iter,
            "verts_weighted": n, "modifiers": made, "origin": empty.name,
            "note": "修改器不写 shape key，随时可移除"}


class RP_OT_limb_bulge(bpy.types.Operator):
    bl_idname = "rp.limb_bulge"
    bl_label = "膨胀修改器"
    bl_description = "给腿/臂加参数化膨胀（修改器），不动 target 链；可随时移除"
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格", default="")
    region: bpy.props.EnumProperty(name="部位", items=REGION_ITEMS, default="legs")
    amount: bpy.props.FloatProperty(name="膨胀强度", default=0.25, min=0.0, max=1.0)
    roundness: bpy.props.FloatProperty(name="球化", default=0.0, min=0.0, max=1.0)
    smooth_iter: bpy.props.IntProperty(name="平滑次数", default=2, min=0, max=10)
    smooth_factor: bpy.props.FloatProperty(name="平滑强度", default=0.5, min=0.0, max=1.0)
    mode: bpy.props.EnumProperty(name="动作",
                                 items=[("add", "加膨胀", ""), ("remove", "移除", "")],
                                 default="add")

    def execute(self, context):
        mesh = _pick_mesh(self.mesh_name or None)
        if mesh is None:
            self.report({'ERROR'}, "没找到网格")
            return {'CANCELLED'}
        if self.mode == "remove":
            gone = _cleanup(mesh, self.region)
            rep = {"ok": True, "mesh": mesh.name, "region": self.region,
                   "removed": gone, "n": len(gone)}
            store(rep)
            self.report({'INFO'}, f"已移除 {len(gone)} 个膨胀修改器")
            return {'FINISHED'}
        rep = add_bulge(mesh.name, self.region, self.amount, self.roundness,
                        self.smooth_iter, self.smooth_factor)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "加膨胀失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{rep['mesh']}：{rep['region']} 膨胀 {rep['amount']:.2f} "
                              f"（{rep['verts_weighted']} 顶点，{len(rep['modifiers'])} 个修改器）")
        return {'FINISHED'}


def register_props():
    S = bpy.types.Scene
    S.rp_bulge_region = bpy.props.EnumProperty(name="部位", items=REGION_ITEMS, default="legs")
    S.rp_bulge_amount = bpy.props.FloatProperty(name="膨胀", default=0.25, min=0.0, max=1.0)
    S.rp_bulge_round = bpy.props.FloatProperty(name="球化", default=0.0, min=0.0, max=1.0)
    S.rp_bulge_smooth = bpy.props.IntProperty(name="平滑", default=2, min=0, max=10)


def unregister_props():
    for n in ("region", "amount", "round", "smooth"):
        if hasattr(bpy.types.Scene, "rp_bulge_" + n):
            delattr(bpy.types.Scene, "rp_bulge_" + n)


CLASSES = (RP_OT_limb_bulge,)
