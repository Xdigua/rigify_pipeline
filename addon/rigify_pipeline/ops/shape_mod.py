# -*- coding: utf-8 -*-
"""ops/shape_mod.py —— 参数化膨胀 / 紧缩（修改器版，不动 target 链）。

* 部位：腿 / 臂 / 躯干 / 腿+臂
* 焦点：整体 / 上段 / 下段（决定作用高度与膨胀中心）
* 强度：-1.0 ~ 1.0（负值 = 紧缩）

做法：按「高度 + 横向位置」建渐变顶点组 → Simple Deform·STRETCH（锁 Z 轴横向缩放）
→ 可选 Cast 球化 + 轻量 Smooth。只改几何，shape key 一根不动，随时可移除。
"""

import bpy
from mathutils import Vector

from .base import store

PREFIX = "RP_Bulge"
CENTER_NAME = "RP_Bulge_center"
REGION_ITEMS = [("legs", "腿", ""), ("arms", "臂", ""),
                ("torso", "躯干", ""), ("both", "腿+臂", "")]
FOCUS_ITEMS = [("full", "整体", ""), ("upper", "上段", ""), ("lower", "下段", "")]

# (region, focus) → 高度窗口 (lo, hi)、横向窗口 (ax_lo, ax_hi)、渐变边宽、膨胀中心高度
SPEC = {
    ("legs", "full"):  dict(lo=0.10, hi=0.50, ax=0.00, fade=0.08, origin=0.30),
    ("legs", "upper"): dict(lo=0.22, hi=0.50, ax=0.00, fade=0.07, origin=0.36),
    ("legs", "lower"): dict(lo=0.10, hi=0.32, ax=0.00, fade=0.06, origin=0.19),
    ("arms", "full"):  dict(lo=0.44, hi=0.96, ax=0.56, fade=0.06, origin=0.70),
    ("arms", "upper"): dict(lo=0.64, hi=0.96, ax=0.56, fade=0.05, origin=0.78),
    ("arms", "lower"): dict(lo=0.42, hi=0.66, ax=0.56, fade=0.05, origin=0.54),
    ("torso", "full"): dict(lo=0.52, hi=0.88, ax=0.00, axmax=0.30, fade=0.10, origin=0.70),
    ("torso", "upper"): dict(lo=0.68, hi=0.88, ax=0.00, axmax=0.30, fade=0.09, origin=0.78),
    ("torso", "lower"): dict(lo=0.52, hi=0.68, ax=0.00, axmax=0.30, fade=0.09, origin=0.58),
}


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


def _weight(region, focus, h, ax):
    """按部位/焦点算这一点的权重（0~1，带渐变边）。"""
    if region == "both":
        return max(_weight("legs", focus, h, ax), _weight("arms", focus, h, ax))
    spec = SPEC.get((region, focus)) or SPEC[(region, "full")]
    lo, hi, fade = spec["lo"], spec["hi"], spec["fade"]
    if h < lo - fade or h > hi + fade:
        return 0.0
    if spec["ax"] > 0 and ax < spec["ax"] - 0.16:
        return 0.0
    # 高度方向：窗口内 1，边缘线性淡出
    if lo <= h <= hi:
        w = 1.0
    elif h < lo:
        w = max(0.0, (h - (lo - fade)) / fade)
    else:
        w = max(0.0, ((hi + fade) - h) / fade)
    # 横向方向（手臂）：靠身体太近的淡出，避免黏到躯干
    if spec["ax"] > 0:
        if ax < spec["ax"]:
            w *= max(0.0, (ax - (spec["ax"] - 0.16)) / 0.16)
    # 横向上限（躯干）：太靠外的是手臂，淡出，别把手臂一起缩
    axmax = spec.get("axmax", 0.0)
    if axmax > 0 and ax > axmax - 0.08:
        w *= max(0.0, min(1.0, (axmax - ax) / 0.08))
    return min(1.0, w)


def _build_group(mesh, region, focus):
    name = f"{PREFIX}_{region}_{focus}"
    vg = mesh.vertex_groups.get(name)
    if vg is None:
        vg = mesh.vertex_groups.new(name=name)
    else:
        vg.remove([v.index for v in mesh.data.vertices])
    x0, x1, y0, y1, z0, z1 = _bounds(mesh)
    H = (z1 - z0) or 1.0
    span = max(abs(x0), abs(x1)) or 1.0
    n = 0
    for v in mesh.data.vertices:
        p = mesh.matrix_world @ v.co
        h = (p.z - z0) / H
        ax = abs(p.x) / span
        w = _weight(region, focus, h, ax)
        if w > 1e-3:
            vg.add([v.index], w, 'REPLACE')
            n += 1
    return vg, n, (x0, x1, y0, y1, z0, z1)


def _origin(mesh, region, focus, bounds):
    x0, x1, y0, y1, z0, z1 = bounds
    H = z1 - z0
    name = f"{PREFIX}_origin"
    empty = bpy.data.objects.get(name)
    if empty is None:
        empty = bpy.data.objects.new(name, None)
        bpy.context.scene.collection.objects.link(empty)
    empty.empty_display_type = 'SPHERE'
    empty.empty_display_size = 0.05
    spec = SPEC.get((region if region != "both" else "legs", focus)) or SPEC[(region, "full")]
    z = z0 + spec["origin"] * H
    # 世界坐标，不能再乘 matrix_world
    empty.location = Vector(((x0 + x1) / 2.0, (y0 + y1) / 2.0, z))
    return empty


def center_object(mesh, create=True, at=None):
    """膨胀中心手柄（空物体）。at=None 时放在网格 0.30H 处。"""
    ob = bpy.data.objects.get(CENTER_NAME)
    if ob is None and create:
        ob = bpy.data.objects.new(CENTER_NAME, None)
        ob.empty_display_type = 'SPHERE'
        ob.empty_display_size = 0.06
        bpy.context.scene.collection.objects.link(ob)
    if ob is None:
        return None
    if at is not None:
        ob.location = at
        return ob
    if ob.get("rp_init") != mesh.name:
        x0, x1, y0, y1, z0, z1 = _bounds(mesh)
        H = (z1 - z0) or 1.0
        ob.location = Vector(((x0 + x1) / 2.0, (y0 + y1) / 2.0, z0 + 0.30 * H))
        ob["rp_init"] = mesh.name
    return ob


def _center_h(mesh):
    ob = bpy.data.objects.get(CENTER_NAME)
    if ob is None:
        return None
    x0, x1, y0, y1, z0, z1 = _bounds(mesh)
    H = (z1 - z0) or 1.0
    return (ob.location.z - z0) / H


def _band_weight(region, h, ax, center_h, band):
    """以 center_h 为中心、±band 的余弦衰减。"""
    d = abs(h - center_h) / max(1e-4, band)
    if d >= 1.0:
        return 0.0
    import math
    w = 0.5 * (1.0 + math.cos(d * math.pi))          # 1 → 0，平滑
    spec = SPEC.get((region, "full")) or {}
    axmax = spec.get("axmax", 0.0)
    if axmax > 0 and ax > axmax - 0.08:
        w *= max(0.0, min(1.0, (axmax - ax) / 0.08))
    if region == "arms" and ax < 0.56:
        w *= max(0.0, min(1.0, (ax - 0.40) / 0.16))
    return w


def _build_band_group(mesh, region, center_h, band):
    name = f"{PREFIX}_{region}_band"
    vg = mesh.vertex_groups.get(name)
    if vg is None:
        vg = mesh.vertex_groups.new(name=name)
    else:
        vg.remove([v.index for v in mesh.data.vertices])
    x0, x1, y0, y1, z0, z1 = _bounds(mesh)
    H = (z1 - z0) or 1.0
    span = max(abs(x0), abs(x1)) or 1.0
    n = 0
    for v in mesh.data.vertices:
        p = mesh.matrix_world @ v.co
        h = (p.z - z0) / H
        ax = abs(p.x) / span
        w = _band_weight(region, h, ax, center_h, band)
        if w > 1e-3:
            vg.add([v.index], w, 'REPLACE')
            n += 1
    return vg, n


def refresh_from_center(mesh_name=None, region="legs", band=None):
    """按中心手柄当前位置重建权重（并保持强度不变）。"""
    mesh = _pick_mesh(mesh_name)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    mod = next((m for m in mesh.modifiers
                if m.name.startswith(f"{PREFIX}_bulge_{region}_band")), None)
    strength = float(getattr(mod, "strength", 0.0)) if mod else None
    if strength is None:
        return {"ok": False, "error": "先「应用」一次（用中心模式），再来刷新"}
    ch = _center_h(mesh)
    if ch is None:
        return {"ok": False, "error": "没有中心手柄（先点「⊕ 定中心」）"}
    band = float(band if band else bpy.context.scene.rp_bulge_band)
    vg, n = _build_band_group(mesh, region, ch, band)
    mod.vertex_group = vg.name
    mod.strength = strength
    return {"ok": True, "mesh": mesh.name, "region": region, "center_h": round(ch, 3),
            "band": band, "verts_weighted": n, "strength": round(strength, 4)}


def _cleanup(mesh, region=None, focus=None):
    """安全移除本插件加的修改器/顶点组/空物体（顺序错会崩 Blender）。"""
    gone = []

    def match(name):
        # 修改器叫 RP_Bulge_{bulge|cast|smooth}_{region}_{focus}，
        # 顶点组叫 RP_Bulge_{region}_{focus} —— 下标不同，用包含匹配最稳
        if region and f"_{region}_" not in name and not name.endswith(f"_{region}"):
            return False
        if focus and not name.endswith(f"_{focus}"):
            return False
        return True

    # 1) 删修改器
    for mod in list(mesh.modifiers):
        if not mod.name.startswith(PREFIX) or not match(mod.name):
            continue
        gone.append(mod.name)
        try:
            if getattr(mod, "vertex_group", ""):
                mod.vertex_group = ""        # 先断开对顶点组的引用
        except Exception:
            pass
        try:
            if getattr(mod, "origin", None) is not None:
                mod.origin = None            # 断开对空物体的引用
        except Exception:
            pass
        mesh.modifiers.remove(mod)

    # 2) 还有别的修改器引用本插件的组/空物体？一并断开
    for mod in list(mesh.modifiers):
        try:
            if getattr(mod, "vertex_group", "").startswith(PREFIX):
                mod.vertex_group = ""
        except Exception:
            pass
        try:
            ob = getattr(mod, "origin", None)
            if ob is not None and ob.name.startswith(f"{PREFIX}_origin"):
                mod.origin = None
        except Exception:
            pass

    # 3) 删顶点组（此时已无引用）
    for vg in list(mesh.vertex_groups):
        if vg.name.startswith(PREFIX) and match(vg.name):
            mesh.vertex_groups.remove(vg)

    # 4) 删没人引用的 origin 空物体
    alive = set()
    for ob in bpy.data.objects:
        for mod in getattr(ob, "modifiers", []):
            try:
                ref = getattr(mod, "origin", None)
                if ref is not None:
                    alive.add(ref.name)
            except Exception:
                pass
    for ob in list(bpy.data.objects):
        if ob.name.startswith(f"{PREFIX}_origin") and ob.name not in alive:
            bpy.data.objects.remove(ob, do_unlink=True)

    return gone


def add_bulge(mesh_name=None, region="legs", focus="full", amount=0.25,
              roundness=0.0, smooth_iter=0, smooth_factor=0.5,
              use_center=False, band=0.15):
    mesh = _pick_mesh(mesh_name)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    amount = max(-1.0, min(1.0, float(amount)))
    if abs(amount) < 1e-3:
        return {"ok": False, "error": "强度是 0，没有效果"}

    if use_center:
        # 中心模式：权重由空物体位置决定，用「离中心的余弦衰减」建组
        _cleanup(mesh, region, None)
        center_object(mesh)
        ch = _center_h(mesh)
        vg, n = _build_band_group(mesh, region, ch, max(0.03, float(band)))
        if n == 0:
            return {"ok": False, "error": "中心附近没有顶点（把中心拖到身体上）"}
        b = mesh.modifiers.new(f"{PREFIX}_bulge_{region}_band", 'DISPLACE')
        b.direction = 'NORMAL'
        b.mid_level = 0.0
        b.texture = None
        b.strength = amount * 0.05
        b.vertex_group = vg.name
        b.space = 'LOCAL'
        return {"ok": True, "mesh": mesh.name, "region": region, "mode": "中心模式",
                "amount": amount, "center_h": round(ch, 3), "band": band,
                "verts_weighted": n, "modifiers": [b.name],
                "note": "拖 RP_Bulge_center 再点「按中心刷新」，或勾「跟随中心」自动跟"}

    if region == "both":
        # 腿和臂各挂一套，方便分别调
        reps = []
        for r in ("legs", "arms"):
            rep = add_bulge(mesh.name, r, focus, amount, roundness, smooth_iter, smooth_factor)
            if rep.get("ok"):
                reps.append(rep)
        if not reps:
            return {"ok": False, "error": "腿/臂都没选中顶点"}
        return {"ok": True, "mesh": mesh.name, "region": "both", "focus": focus,
                "amount": amount, "parts": reps,
                "verts_weighted": sum(r["verts_weighted"] for r in reps),
                "modifiers": [m for r in reps for m in r["modifiers"]],
                "note": "腿、臂各一套修改器"}

    # 先清旧的（_cleanup 会删同名顶点组），再建新组
    _cleanup(mesh, region, focus)

    vg, n, bounds = _build_group(mesh, region, focus)
    if n == 0:
        hint = "换「整体」或别的部位试试"
        return {"ok": False, "error": f"{region}/{focus} 范围里没有顶点（{hint}）"}
    empty = _origin(mesh, region, focus, bounds)   # 仅作视觉标记，不参与形变

    # Displace + NORMAL：沿法线均匀外扩（负值内缩），不吃 Z 轴
    b = mesh.modifiers.new(f"{PREFIX}_bulge_{region}_{focus}", 'DISPLACE')
    b.direction = 'NORMAL'
    b.mid_level = 0.0
    b.texture = None
    b.strength = amount * 0.05        # 0.05 m/单位：amount 0.35 ≈ 1.75 cm
    b.vertex_group = vg.name
    b.space = 'LOCAL'
    try:
        b.use_global_coords = False
    except Exception:
        pass

    made = [b.name]
    if roundness > 0 and amount > 0:
        c = mesh.modifiers.new(f"{PREFIX}_cast_{region}_{focus}", 'CAST')
        c.cast_type = 'SPHERE'
        c.factor = max(0.0, min(1.0, float(roundness)))
        c.vertex_group = vg.name
        made.append(c.name)
    if smooth_iter > 0:
        s = mesh.modifiers.new(f"{PREFIX}_smooth_{region}_{focus}", 'SMOOTH')
        s.iterations = int(smooth_iter)
        s.factor = max(0.0, min(1.0, float(smooth_factor)))
        s.vertex_group = vg.name
        made.append(s.name)

    return {"ok": True, "mesh": mesh.name, "region": region, "focus": focus,
            "amount": amount, "mode": "膨胀" if amount > 0 else "紧缩",
            "roundness": roundness, "smooth_iter": smooth_iter,
            "verts_weighted": n, "modifiers": made, "origin": empty.name,
            "note": "修改器不写 shape key，随时可移除"}


class RP_OT_limb_bulge(bpy.types.Operator):
    bl_idname = "rp.limb_bulge"
    bl_label = "膨胀/紧缩修改器"
    bl_description = "腿/臂/躯干 参数化膨胀或紧缩（修改器），不动 target 链，可随时移除"
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格", default="")
    region: bpy.props.EnumProperty(name="部位", items=REGION_ITEMS, default="legs")
    focus: bpy.props.EnumProperty(name="焦点", items=FOCUS_ITEMS, default="full")
    amount: bpy.props.FloatProperty(name="强度", default=0.25, min=-1.0, max=1.0,
                                    description="正值膨胀，负值紧缩")
    roundness: bpy.props.FloatProperty(name="球化", default=0.0, min=0.0, max=1.0)
    smooth_iter: bpy.props.IntProperty(name="平滑次数", default=0, min=0, max=10,
                                       description="窄带范围建议 0；>0 可能在接缝处撕开")
    smooth_factor: bpy.props.FloatProperty(name="平滑强度", default=0.5, min=0.0, max=1.0)
    use_center: bpy.props.BoolProperty(name="按中心", default=False,
                                       description="用可拖拽的空物体当中心")
    band: bpy.props.FloatProperty(name="带宽", default=0.15, min=0.03, max=0.6)
    mode: bpy.props.EnumProperty(name="动作",
                                 items=[("add", "应用", ""), ("remove", "移除", "")],
                                 default="add")

    def execute(self, context):
        mesh = _pick_mesh(self.mesh_name or None)
        if mesh is None:
            self.report({'ERROR'}, "没找到网格")
            return {'CANCELLED'}
        if self.mode == "remove":
            gone = _cleanup(mesh, self.region if self.region != "both" else None)
            rep = {"ok": True, "mesh": mesh.name, "removed": gone, "n": len(gone)}
            store(rep)
            self.report({'INFO'}, f"已移除 {len(gone)} 个修改器")
            return {'FINISHED'}
        rep = add_bulge(mesh.name, self.region, self.focus, self.amount,
                        self.roundness, self.smooth_iter, self.smooth_factor,
                        self.use_center, self.band)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        where = f"{rep.get('region', '')}/{rep.get('focus') or rep.get('mode', '')}"
        self.report({'INFO'}, f"{rep['mesh']}：{where} {rep.get('amount', 0):+.2f}"
                              f"（{rep.get('verts_weighted', 0)} 顶点）")
        return {'FINISHED'}


class RP_OT_bulge_center(bpy.types.Operator):
    bl_idname = "rp.bulge_center"
    bl_label = "定中心"
    bl_description = "创建/重置膨胀中心手柄（在视口里拖动它来定位置）"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        mesh = _pick_mesh(None)
        if mesh is None:
            self.report({'ERROR'}, "没找到网格")
            return {'CANCELLED'}
        ob = center_object(mesh, create=True, at=None)
        rep = {"ok": True, "mesh": mesh.name, "center": ob.name,
               "location": tuple(round(v, 3) for v in ob.location)}
        store(rep)
        self.report({'INFO'}, f"中心手柄 {ob.name} 已就位，可拖动")
        return {'FINISHED'}


class RP_OT_bulge_refresh(bpy.types.Operator):
    bl_idname = "rp.bulge_refresh"
    bl_label = "按中心刷新"
    bl_description = "按中心手柄当前位置重建权重"
    bl_options = {'REGISTER', 'UNDO'}

    region: bpy.props.EnumProperty(name="部位", items=REGION_ITEMS, default="legs")

    def execute(self, context):
        rep = refresh_from_center(None, self.region,
                                  getattr(context.scene, "rp_bulge_band", 0.15))
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "刷新失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"中心 {rep['center_h']} · {rep['verts_weighted']} 顶点")
        return {'FINISHED'}


_FOLLOW_BUSY = [False]
_FOLLOW_LAST = [0.0]


def _follow_handler(scene, depsgraph=None):
    """中心手柄被拖动 → 自动重建权重（节流 0.15 m）。"""
    if _FOLLOW_BUSY[0] or not getattr(scene, "rp_bulge_follow", False):
        return
    ob = bpy.data.objects.get(CENTER_NAME)
    if ob is None:
        return
    if abs(ob.location.z - _FOLLOW_LAST[0]) < 0.008:
        return
    meshes = [o for o in scene.objects
              if o.type == 'MESH' and any(m.name.startswith(f"{PREFIX}_bulge_") and
                                          m.name.endswith("_band") for m in o.modifiers)]
    if not meshes:
        return
    _FOLLOW_BUSY[0] = True
    try:
        _FOLLOW_LAST[0] = ob.location.z
        for mesh in meshes:
            mod = next((m for m in mesh.modifiers
                        if m.name.startswith(f"{PREFIX}_bulge_") and m.name.endswith("_band")), None)
            region = mod.name.split("_")[-2] if mod else "legs"
            refresh_from_center(mesh.name, region, getattr(scene, "rp_bulge_band", 0.15))
    except Exception:
        pass
    finally:
        _FOLLOW_BUSY[0] = False


def register_handler():
    if _follow_handler not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_follow_handler)


def unregister_handler():
    while _follow_handler in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_follow_handler)


def register_props():
    S = bpy.types.Scene
    S.rp_bulge_region = bpy.props.EnumProperty(name="部位", items=REGION_ITEMS, default="legs")
    S.rp_bulge_focus = bpy.props.EnumProperty(name="焦点", items=FOCUS_ITEMS, default="full")
    S.rp_bulge_amount = bpy.props.FloatProperty(name="强度", default=0.25, min=-1.0, max=1.0)
    S.rp_bulge_round = bpy.props.FloatProperty(name="球化", default=0.0, min=0.0, max=1.0)
    S.rp_bulge_smooth = bpy.props.IntProperty(name="平滑", default=0, min=0, max=10)
    S.rp_bulge_use_center = bpy.props.BoolProperty(name="用中心手柄", default=True)
    S.rp_bulge_band = bpy.props.FloatProperty(name="带宽", default=0.15, min=0.03, max=0.6)
    S.rp_bulge_follow = bpy.props.BoolProperty(name="跟随中心", default=True)
    register_handler()


def unregister_props():
    unregister_handler()
    for n in ("region", "focus", "amount", "round", "smooth",
              "use_center", "band", "follow"):
        if hasattr(bpy.types.Scene, "rp_bulge_" + n):
            delattr(bpy.types.Scene, "rp_bulge_" + n)


CLASSES = (RP_OT_limb_bulge, RP_OT_bulge_center, RP_OT_bulge_refresh)
