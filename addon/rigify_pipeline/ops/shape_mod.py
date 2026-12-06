# -*- coding: utf-8 -*-
"""ops/shape_mod.py —— 膨胀 / 紧缩修改器（1.12.0）。

三种模式：
1. **焦点模式**：部位 + 上/下段，按写死的高度窗口建权重（快，适合"就是想粗一圈"）
2. **中心模式**：由可拖拽空物体 `RP_Bulge_center[_L/_R]` 决定作用位置（带宽可调）
3. **吸附**：把中心手柄吸到最近的骨（骨段中点）

关键实现细节（都是踩过的坑）：
* Blender 5.x 的 Simple Deform 没有 BULGE，且用 STRETCH 会连带缩放 Z → 用 Displace + NORMAL
* 给修改器设 `origin` 空物体会把网格在 Z 上顶起来 → 不设 origin
* Smooth 用在窄带上会把组边界撕开 → 默认 0
* 删被修改器引用的顶点组会硬崩 → 先断开引用再删
* 先建组后清理会把新组删掉（没组 = 对全身生效）→ 先清理再建组
* Modifier RNA 不支持 IDProperties → 参数存在场景注册表 rp_bulge_reg
"""

import math

import bpy
from mathutils import Vector

from .base import store

PREFIX = "RP_Bulge"
CENTER_NAME = "RP_Bulge_center"
REG_KEY = "rp_bulge_reg"

REGION_ITEMS = [("legs", "腿", ""), ("arms", "臂", ""),
                ("torso", "躯干", ""), ("both", "腿+臂", "")]
FOCUS_ITEMS = [("full", "整体", ""), ("upper", "上段", ""), ("lower", "下段", "")]
SIDE_ITEMS = [("both", "两侧", ""), ("L", "+X 侧", ""), ("R", "-X 侧", "")]
SIDE_SUFFIX = {"both": "", "L": "_L", "R": "_R"}

# (region, focus) → 高度窗口 lo/hi、渐变 fade、横向下限 ax、横向上限 axmax
SPEC = {
    ("legs", "full"):  dict(lo=0.10, hi=0.50, ax=0.00, fade=0.08),
    ("legs", "upper"): dict(lo=0.22, hi=0.50, ax=0.00, fade=0.07),
    ("legs", "lower"): dict(lo=0.10, hi=0.32, ax=0.00, fade=0.06),
    ("arms", "full"):  dict(lo=0.44, hi=0.96, ax=0.56, fade=0.06),
    ("arms", "upper"): dict(lo=0.64, hi=0.96, ax=0.56, fade=0.05),
    ("arms", "lower"): dict(lo=0.42, hi=0.66, ax=0.56, fade=0.05),
    ("torso", "full"): dict(lo=0.52, hi=0.88, ax=0.00, axmax=0.30, fade=0.10),
    ("torso", "upper"): dict(lo=0.68, hi=0.88, ax=0.00, axmax=0.30, fade=0.09),
    ("torso", "lower"): dict(lo=0.52, hi=0.68, ax=0.00, axmax=0.30, fade=0.09),
}


# ---------------------------------------------------------------- 注册表
def _registry(scene=None):
    scene = scene or bpy.context.scene
    reg = scene.get(REG_KEY)
    return dict(reg) if reg else {}


def set_meta(name, **kw):
    scene = bpy.context.scene
    reg = _registry(scene)
    item = dict(reg.get(name) or {})
    item.update(kw)
    reg[name] = item
    scene[REG_KEY] = reg


def get_meta(name, key, default=None):
    return _registry().get(name, {}).get(key, default)


def drop_meta(name):
    scene = bpy.context.scene
    reg = _registry(scene)
    if name in reg:
        reg.pop(name)
        scene[REG_KEY] = reg


# ---------------------------------------------------------------- 基础工具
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


def handle_name(side="both"):
    return CENTER_NAME + SIDE_SUFFIX.get(side, "")


def _side_factor(p, span, side):
    """按 X 侧软遮罩；中缝附近线性淡出，避免撕开。"""
    if side == "both":
        return 1.0
    edge = 0.04 * span
    if side == "L":
        return 1.0 if p.x >= edge else max(0.0, p.x / edge)
    return 1.0 if -p.x >= edge else max(0.0, -p.x / edge)


# ---------------------------------------------------------------- 肢体轴线
_AXES_CACHE = {}


def _limb_axes(mesh):
    """从网格量出 腿/臂/躯干 的轴线（缓存，按包围盒变化失效）。"""
    key = (mesh.name, len(mesh.data.vertices))
    cached = _AXES_CACHE.get(key)
    if cached is not None:
        return cached
    pts = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    if not pts:
        return None
    x0, x1 = min(p.x for p in pts), max(p.x for p in pts)
    z0, z1 = min(p.z for p in pts), max(p.z for p in pts)
    H = (z1 - z0) or 1.0
    W = max(abs(x0), abs(x1)) or 0.5

    # 腿：膝盖高度那一带的 |x| 中位数 = 单腿中心；腿轴 = 竖直线
    knee = [abs(p.x) for p in pts if 0.12 * H < (p.z - z0) / H < 0.30 * H and abs(p.x) > 0.01]
    leg_cx = sorted(knee)[len(knee) // 2] if knee else 0.18 * W

    # 臂：|x| 明显偏外的那批点，取它们的 (|x|, z) 拟合一条斜线
    outer = [p for p in pts if abs(p.x) > 0.62 * W]
    if outer:
        side = [p for p in outer if p.x > 0]
        if not side:
            side = outer
        xs = [abs(p.x) for p in side]
        zs = [p.z for p in side]
        arm_x0, arm_x1 = min(xs), max(xs)
        arm_z_at_x0 = sum(z for x, z in zip(xs, zs) if abs(x - arm_x0) < 0.02 * W) / max(
            1, sum(1 for x in xs if abs(x - arm_x0) < 0.02 * W))
        arm_z_at_x1 = sum(z for x, z in zip(xs, zs) if abs(x - arm_x1) < 0.02 * W) / max(
            1, sum(1 for x in xs if abs(x - arm_x1) < 0.02 * W))
        arm_r = max(0.02, 0.09 * W)
    else:
        arm_x0, arm_x1 = 0.66 * W, W
        arm_z_at_x0, arm_z_at_x1 = z0 + 0.78 * H, z0 + 0.45 * H
        arm_r = 0.06 * W

    leg_r = max(0.02, 0.11 * W)
    axes = dict(z0=z0, z1=z1, H=H, W=W, leg_cx=leg_cx, leg_r=leg_r,
                arm_x0=arm_x0, arm_x1=arm_x1,
                arm_z0=arm_z_at_x0, arm_z1=arm_z_at_x1, arm_r=arm_r)
    _AXES_CACHE[key] = axes
    return axes


def _dist_to_seg(px, pz, x0, z0, x1, z1):
    dx, dz = x1 - x0, z1 - z0
    l2 = dx * dx + dz * dz
    if l2 < 1e-9:
        return ((px - x0) ** 2 + (pz - z0) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - x0) * dx + (pz - z0) * dz) / l2))
    cx, cz = x0 + dx * t, z0 + dz * t
    return ((px - cx) ** 2 + (pz - cz) ** 2) ** 0.5


def part_of(p, axes, margin=0.85):
    """这个点属于 腿 / 臂 / 躯干 哪一块（按到轴线距离取最近）。"""
    if axes is None:
        return "torso"
    ax = abs(p.x)
    d_leg = abs(ax - axes["leg_cx"])
    d_arm = _dist_to_seg(ax, p.z, axes["arm_x0"], axes["arm_z0"],
                         axes["arm_x1"], axes["arm_z1"])
    d_torso = ax
    # 腿只在低于胯部的地方算
    if p.z > axes["z0"] + 0.52 * axes["H"]:
        d_leg = 1e9
    best = min(("legs", d_leg), ("arms", d_arm), ("torso", d_torso), key=lambda kv: kv[1])
    return best[0]


def part_mask(p, axes, region):
    """软过渡：离哪条轴最近就归哪块，交界 0.85 倍内渐变。"""
    if axes is None:
        return 1.0
    ax = abs(p.x)
    d_leg = abs(ax - axes["leg_cx"]) if p.z <= axes["z0"] + 0.52 * axes["H"] else 1e9
    d_arm = _dist_to_seg(ax, p.z, axes["arm_x0"], axes["arm_z0"],
                         axes["arm_x1"], axes["arm_z1"])
    d_torso = ax
    d = {"legs": d_leg, "arms": d_arm, "torso": d_torso}
    mine = d.get(region, 1e9)
    others = [v for k, v in d.items() if k != region]
    if mine >= 1e8:
        return 0.0
    nearest_other = min(others)
    if mine <= nearest_other * 0.85:
        return 1.0
    if mine >= nearest_other * 1.15:
        return 0.0
    # 交界处线性过渡
    span = max(1e-6, nearest_other * 1.15 - nearest_other * 0.85)
    return max(0.0, min(1.0, (nearest_other * 1.15 - mine) / span))


# ---------------------------------------------------------------- 权重
def _weight(region, focus, h, ax, p=None, axes=None):
    if region == "both":
        return max(_weight("legs", focus, h, ax, p, axes),
                   _weight("arms", focus, h, ax, p, axes))
    spec = SPEC.get((region, focus)) or SPEC[(region, "full")]
    lo, hi, fade = spec["lo"], spec["hi"], spec["fade"]
    if h < lo - fade or h > hi + fade:
        return 0.0
    if lo <= h <= hi:
        w = 1.0
    elif h < lo:
        w = max(0.0, (h - (lo - fade)) / fade)
    else:
        w = max(0.0, ((hi + fade) - h) / fade)
    # 部位判定：按到肢体轴线的距离（不再用横向阈值）
    if p is not None and axes is not None:
        w *= part_mask(p, axes, region)
    return min(1.0, w)


def _band_weight(region, h, ax, center_h, band, p=None, axes=None):
    d = abs(h - center_h) / max(1e-4, band)
    if d >= 1.0:
        return 0.0
    w = 0.5 * (1.0 + math.cos(d * math.pi))
    if p is not None and axes is not None and region != "both":
        w *= part_mask(p, axes, region)
    elif p is not None and axes is not None:
        w *= max(part_mask(p, axes, "legs"), part_mask(p, axes, "arms"))
    return w


def _fill_group(mesh, name, weight_fn):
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
        ax = abs(p.x) / span
        w = weight_fn(p, h, ax)
        if w > 1e-3:
            vg.add([v.index], min(1.0, w), 'REPLACE')
            n += 1
    return vg, n


def _build_focus_group(mesh, region, focus, side="both"):
    x0, x1, _y0, _y1, _z0, _z1 = _bounds(mesh)
    span = max(abs(x0), abs(x1)) or 1.0
    axes = _limb_axes(mesh)
    name = f"{PREFIX}_{region}_{focus}{SIDE_SUFFIX.get(side, '')}"
    return _fill_group(mesh, name,
                       lambda p, h, ax: _weight(region, focus, h, ax, p, axes)
                       * _side_factor(p, span, side))


def _build_band_group(mesh, region, center_h, band, side="both"):
    x0, x1, _y0, _y1, _z0, _z1 = _bounds(mesh)
    span = max(abs(x0), abs(x1)) or 1.0
    axes = _limb_axes(mesh)
    name = f"{PREFIX}_{region}_band{SIDE_SUFFIX.get(side, '')}"
    return _fill_group(mesh, name,
                       lambda p, h, ax: _band_weight(region, h, ax, center_h, band, p, axes)
                       * _side_factor(p, span, side))


# ---------------------------------------------------------------- 手柄
def center_object(mesh, create=True, at=None, side="both"):
    name = handle_name(side)
    ob = bpy.data.objects.get(name)
    if ob is None and create:
        ob = bpy.data.objects.new(name, None)
        ob.empty_display_type = 'SPHERE'
        ob.empty_display_size = 0.06
        bpy.context.scene.collection.objects.link(ob)
    if ob is None:
        return None
    if at is not None:
        ob.location = at
        return ob
    tag = f"{mesh.name}:{side}"
    if ob.get("rp_init") != tag:
        x0, x1, y0, y1, z0, z1 = _bounds(mesh)
        H = (z1 - z0) or 1.0
        W = max(abs(x0), abs(x1)) or 0.4
        cx = 0.0 if side == "both" else (0.45 * W if side == "L" else -0.45 * W)
        ob.location = Vector((cx, (y0 + y1) / 2.0, z0 + 0.30 * H))
        ob["rp_init"] = tag
    return ob


def _center_h(mesh, side="both"):
    ob = bpy.data.objects.get(handle_name(side))
    if ob is None:
        return None
    _x0, _x1, _y0, _y1, z0, z1 = _bounds(mesh)
    H = (z1 - z0) or 1.0
    return (ob.location.z - z0) / H


def _nearest_bone(arm, point):
    best, best_d = None, 1e18
    for b in arm.data.bones:
        if not b.use_deform:
            continue
        h = arm.matrix_world @ b.head_local
        t = arm.matrix_world @ b.tail_local
        ab = t - h
        la2 = ab.length_squared
        if la2 < 1e-9:
            mid, d = h, (point - h).length
        else:
            u = max(0.0, min(1.0, (point - h).dot(ab) / la2))
            mid = h + ab * u
            d = (point - mid).length
        if d < best_d:
            best_d, best = d, (b.name, mid)
    return best, best_d


def snap_to_bone(mesh_name=None, side="both"):
    mesh = _pick_mesh(mesh_name)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    arm = next((m.object for m in mesh.modifiers if m.type == 'ARMATURE' and m.object), None)
    if arm is None:
        return {"ok": False, "error": "这个网格没有绑骨架（先绑定）"}
    ob = bpy.data.objects.get(handle_name(side)) or center_object(mesh, side=side)
    found, dist = _nearest_bone(arm, ob.location)
    if not found:
        return {"ok": False, "error": "骨架里没有形变骨"}
    bone, mid = found
    ob.location = mid
    return {"ok": True, "handle": ob.name, "bone": bone, "distance": round(dist, 4),
            "location": tuple(round(v, 3) for v in mid)}


# ---------------------------------------------------------------- 清理
def _cleanup(mesh, region=None, focus=None):
    """安全移除（先断引用再删，顺序错会崩）。"""
    gone = []

    def match(name):
        if region and f"_{region}_" not in name and not name.endswith(f"_{region}"):
            return False
        if focus and not name.endswith(f"_{focus}"):
            return False
        return True

    for mod in list(mesh.modifiers):
        if not mod.name.startswith(PREFIX) or not match(mod.name):
            continue
        gone.append(mod.name)
        drop_meta(mod.name)
        try:
            if getattr(mod, "vertex_group", ""):
                mod.vertex_group = ""
            if getattr(mod, "origin", None) is not None:
                mod.origin = None
        except Exception:
            pass
        mesh.modifiers.remove(mod)

    for vg in list(mesh.vertex_groups):
        if vg.name.startswith(PREFIX) and match(vg.name):
            mesh.vertex_groups.remove(vg)

    for ob in list(bpy.data.objects):
        if ob.name.startswith(f"{PREFIX}_origin") or ob.name.startswith(CENTER_NAME):
            if not any(m.name.startswith(PREFIX) for o in bpy.data.objects
                       if o.type == 'MESH' for m in o.modifiers):
                if ob.name.startswith(f"{PREFIX}_origin"):
                    bpy.data.objects.remove(ob, do_unlink=True)
    return gone


# ---------------------------------------------------------------- 主函数
def add_bulge(mesh_name=None, region="legs", focus="full", amount=0.25,
              roundness=0.0, smooth_iter=0, smooth_factor=0.5,
              use_center=False, band=0.15, side="both"):
    mesh = _pick_mesh(mesh_name)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    amount = max(-1.0, min(1.0, float(amount)))
    if abs(amount) < 1e-3:
        return {"ok": False, "error": "强度是 0，没有效果"}

    if region == "both" and not use_center:
        reps = []
        for r in ("legs", "arms"):
            rep = add_bulge(mesh.name, r, focus, amount, roundness,
                            smooth_iter, smooth_factor, False, band, side)
            if rep.get("ok"):
                reps.append(rep)
        if not reps:
            return {"ok": False, "error": "腿/臂都没选中顶点"}
        return {"ok": True, "mesh": mesh.name, "region": "both", "side": side,
                "amount": amount, "parts": reps,
                "verts_weighted": sum(r["verts_weighted"] for r in reps),
                "modifiers": [m for r in reps for m in r["modifiers"]]}

    if use_center:
        mname = f"{PREFIX}_bulge_{region}_band{SIDE_SUFFIX.get(side, '')}"
        vname = f"{PREFIX}_{region}_band{SIDE_SUFFIX.get(side, '')}"
        # 先清同名旧件，再建新组（顺序反了会把自己的组删掉）
        old = mesh.modifiers.get(mname)
        if old is not None:
            try:
                old.vertex_group = ""
            except Exception:
                pass
            mesh.modifiers.remove(old)
            drop_meta(mname)
        vg_old = mesh.vertex_groups.get(vname)
        if vg_old is not None:
            mesh.vertex_groups.remove(vg_old)

        center_object(mesh, side=side)
        ch = _center_h(mesh, side)
        if ch is None:
            return {"ok": False, "error": "没有中心手柄（先点「定中心」）"}
        vg, n = _build_band_group(mesh, region, ch, max(0.03, float(band)), side)
        if n == 0:
            return {"ok": False, "error": "中心附近没有顶点（把手柄拖到身体上）"}
        b = mesh.modifiers.new(mname, 'DISPLACE')
        b.direction = 'NORMAL'
        b.mid_level = 0.0
        b.texture = None
        b.strength = amount * 0.05
        b.vertex_group = vg.name
        b.space = 'LOCAL'
        set_meta(b.name, region=region, side=side, band=float(band), amount=amount,
                 center_h=round(ch, 4))
        return {"ok": True, "mesh": mesh.name, "region": region, "side": side,
                "mode": "中心模式", "amount": amount, "center_h": round(ch, 3),
                "band": band, "verts_weighted": n, "modifiers": [b.name],
                "note": "拖手柄再刷新，或勾「跟随」自动跟；左右手柄可并存"}

    # 焦点模式
    gname = f"{PREFIX}_{region}_{focus}{SIDE_SUFFIX.get(side, '')}"
    old = mesh.modifiers.get(f"{PREFIX}_bulge_{region}_{focus}{SIDE_SUFFIX.get(side, '')}")
    if old is not None:
        try:
            old.vertex_group = ""
        except Exception:
            pass
        mesh.modifiers.remove(old)
        drop_meta(old.name)
    vg_old = mesh.vertex_groups.get(gname)
    if vg_old is not None:
        mesh.vertex_groups.remove(vg_old)

    vg, n = _build_focus_group(mesh, region, focus, side)
    if n == 0:
        return {"ok": False, "error": f"{region}/{focus} 范围里没有顶点（换个部位或焦点试试）"}

    b = mesh.modifiers.new(f"{PREFIX}_bulge_{region}_{focus}{SIDE_SUFFIX.get(side, '')}",
                           'DISPLACE')
    b.direction = 'NORMAL'
    b.mid_level = 0.0
    b.texture = None
    b.strength = amount * 0.05
    b.vertex_group = vg.name
    b.space = 'LOCAL'
    made = [b.name]
    if smooth_iter > 0:
        s = mesh.modifiers.new(f"{PREFIX}_smooth_{region}_{focus}{SIDE_SUFFIX.get(side, '')}",
                               'SMOOTH')
        s.iterations = int(smooth_iter)
        s.factor = max(0.0, min(1.0, float(smooth_factor)))
        s.vertex_group = vg.name
        made.append(s.name)
    set_meta(b.name, region=region, side=side, band=None, amount=amount, focus=focus)
    return {"ok": True, "mesh": mesh.name, "region": region, "focus": focus, "side": side,
            "mode": "膨胀" if amount > 0 else "紧缩", "amount": amount,
            "verts_weighted": n, "modifiers": made,
            "note": "修改器不写 shape key，随时可移除"}


def refresh_from_center(mesh_name=None, region="legs", band=None, side=None):
    mesh = _pick_mesh(mesh_name)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    mods = [m for m in mesh.modifiers
            if m.name.startswith(f"{PREFIX}_bulge_{region}_band")]
    if side in ("L", "R"):
        mods = [m for m in mods if m.name.endswith(f"_{side}")]
    if not mods:
        return {"ok": False, "error": "先「应用」一次（中心模式），再来刷新"}
    band = float(band if band else bpy.context.scene.rp_bulge_band)
    done = []
    for mod in mods:
        sd = str(get_meta(mod.name, "side", "both"))
        ch = _center_h(mesh, sd)
        if ch is None:
            continue
        # 先断开引用再重建组，避免改到同名组时出问题
        mod.vertex_group = ""
        vg_old = mesh.vertex_groups.get(f"{PREFIX}_{region}_band{SIDE_SUFFIX.get(sd, '')}")
        if vg_old is not None:
            mesh.vertex_groups.remove(vg_old)
        vg, n = _build_band_group(mesh, region, ch, band, sd)
        mod.vertex_group = vg.name
        set_meta(mod.name, band=band, center_h=round(ch, 4))
        done.append({"side": sd, "center_h": round(ch, 3), "verts_weighted": n})
    if not done:
        return {"ok": False, "error": "没有中心手柄（先点「定中心」）"}
    return {"ok": True, "mesh": mesh.name, "region": region, "band": band,
            "parts": done, "center_h": done[0]["center_h"],
            "verts_weighted": sum(d["verts_weighted"] for d in done)}


# ---------------------------------------------------------------- 算子
class RP_OT_limb_bulge(bpy.types.Operator):
    bl_idname = "rp.limb_bulge"
    bl_label = "膨胀/紧缩修改器"
    bl_description = "腿/臂/躯干 参数化膨胀或紧缩（修改器），不动 target 链，可随时移除"
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格", default="")
    region: bpy.props.EnumProperty(name="部位", items=REGION_ITEMS, default="legs")
    focus: bpy.props.EnumProperty(name="焦点", items=FOCUS_ITEMS, default="full")
    side: bpy.props.EnumProperty(name="侧", items=SIDE_ITEMS, default="both")
    amount: bpy.props.FloatProperty(name="强度", default=0.25, min=-1.0, max=1.0,
                                    description="正值膨胀，负值紧缩")
    roundness: bpy.props.FloatProperty(name="球化", default=0.0, min=0.0, max=1.0)
    smooth_iter: bpy.props.IntProperty(name="平滑次数", default=0, min=0, max=10,
                                       description="窄带范围建议 0；>0 可能在接缝处撕开")
    smooth_factor: bpy.props.FloatProperty(name="平滑强度", default=0.5, min=0.0, max=1.0)
    use_center: bpy.props.BoolProperty(name="按中心", default=False,
                                       description="用可拖拽空物体当中心")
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
            gone = _cleanup(mesh, None if self.side else self.region)
            rep = {"ok": True, "mesh": mesh.name, "removed": gone, "n": len(gone)}
            store(rep)
            self.report({'INFO'}, f"已移除 {len(gone)} 个修改器")
            return {'FINISHED'}
        rep = add_bulge(mesh.name, self.region, self.focus, self.amount,
                        self.roundness, self.smooth_iter, self.smooth_factor,
                        self.use_center, self.band, self.side)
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

    side: bpy.props.EnumProperty(name="侧", items=SIDE_ITEMS, default="both")

    def execute(self, context):
        mesh = _pick_mesh(None)
        if mesh is None:
            self.report({'ERROR'}, "没找到网格")
            return {'CANCELLED'}
        ob = center_object(mesh, create=True, side=self.side)
        rep = {"ok": True, "mesh": mesh.name, "center": ob.name,
               "location": tuple(round(v, 3) for v in ob.location)}
        store(rep)
        self.report({'INFO'}, f"中心手柄 {ob.name} 已就位")
        return {'FINISHED'}


class RP_OT_bulge_snap(bpy.types.Operator):
    bl_idname = "rp.bulge_snap"
    bl_label = "吸附到骨"
    bl_description = "把中心手柄吸附到最近的骨（骨段中点）"

    side: bpy.props.EnumProperty(name="侧", items=SIDE_ITEMS, default="both")

    def execute(self, context):
        rep = snap_to_bone(None, self.side)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "吸附失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"吸附到 {rep['bone']}（距离 {rep['distance']} m）")
        return {'FINISHED'}


class RP_OT_bulge_refresh(bpy.types.Operator):
    bl_idname = "rp.bulge_refresh"
    bl_label = "按中心刷新"
    bl_description = "按中心手柄当前位置重建权重"
    bl_options = {'REGISTER', 'UNDO'}

    region: bpy.props.EnumProperty(name="部位", items=REGION_ITEMS, default="legs")
    side: bpy.props.EnumProperty(name="侧", items=SIDE_ITEMS, default="both")

    def execute(self, context):
        rep = refresh_from_center(None, self.region,
                                  getattr(context.scene, "rp_bulge_band", 0.15),
                                  None if self.side == "both" else self.side)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "刷新失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"中心 {rep['center_h']} · {rep['verts_weighted']} 顶点")
        return {'FINISHED'}


# ---------------------------------------------------------------- 自动跟随
_FOLLOW_BUSY = [False]
_FOLLOW_LAST = [0.0]
_FOLLOW_PENDING = [False]


def _do_follow():
    """真正干活（在 timer 里跑，避开 depsgraph 求值期改数据）。"""
    _FOLLOW_PENDING[0] = False
    if _FOLLOW_BUSY[0]:
        return None
    _FOLLOW_BUSY[0] = True
    try:
        scene = bpy.context.scene
        handles = [o for o in bpy.data.objects if o.name.startswith(CENTER_NAME)]
        if handles:
            _FOLLOW_LAST[0] = max(o.location.z for o in handles)
        meshes = [o for o in scene.objects
                  if o.type == 'MESH' and any(m.name.startswith(f"{PREFIX}_bulge_") and
                                              "_band" in m.name for m in o.modifiers)]
        for mesh in meshes:
            # 对象可能在 timer 排队期间被删掉 / 改名 → 先确认还活着
            if mesh.name not in bpy.data.objects:
                continue
            mod = next((m for m in mesh.modifiers
                        if m.name.startswith(f"{PREFIX}_bulge_") and "_band" in m.name), None)
            if mod is None:
                continue
            region = str(get_meta(mod.name, "region", "legs"))
            try:
                refresh_from_center(mesh.name, region,
                                    getattr(scene, "rp_bulge_band", 0.15))
            except Exception:
                continue
    except Exception:
        pass
    finally:
        _FOLLOW_BUSY[0] = False
    return None          # 只跑一次


def _follow_handler(scene, depsgraph=None):
    """depsgraph 里只做判断，不改任何数据。"""
    if _FOLLOW_PENDING[0] or _FOLLOW_BUSY[0]:
        return
    if not getattr(scene, "rp_bulge_follow", False):
        return
    handles = [o for o in bpy.data.objects if o.name.startswith(CENTER_NAME)]
    if not handles:
        return
    z = max(o.location.z for o in handles)
    if abs(z - _FOLLOW_LAST[0]) < 0.008:
        return
    if not any(o.type == 'MESH' and any(m.name.startswith(f"{PREFIX}_bulge_") and
                                        "_band" in m.name for m in o.modifiers)
               for o in scene.objects):
        return
    _FOLLOW_PENDING[0] = True
    try:
        bpy.app.timers.register(_do_follow, first_interval=0.15)
    except Exception:
        _FOLLOW_PENDING[0] = False


def register_handler():
    # 先清掉所有同名旧处理器（重载插件时旧闭包会残留 → 崩）
    for h in list(bpy.app.handlers.depsgraph_update_post):
        if getattr(h, "__name__", "") == "_follow_handler":
            bpy.app.handlers.depsgraph_update_post.remove(h)
    bpy.app.handlers.depsgraph_update_post.append(_follow_handler)


def unregister_handler():
    for h in list(bpy.app.handlers.depsgraph_update_post):
        if getattr(h, "__name__", "") == "_follow_handler":
            bpy.app.handlers.depsgraph_update_post.remove(h)


# ---------------------------------------------------------------- 属性
def register_props():
    S = bpy.types.Scene
    S.rp_bulge_region = bpy.props.EnumProperty(name="部位", items=REGION_ITEMS, default="legs")
    S.rp_bulge_focus = bpy.props.EnumProperty(name="焦点", items=FOCUS_ITEMS, default="full")
    S.rp_bulge_side = bpy.props.EnumProperty(name="侧", items=SIDE_ITEMS, default="both")
    S.rp_bulge_amount = bpy.props.FloatProperty(name="强度", default=0.25, min=-1.0, max=1.0)
    S.rp_bulge_round = bpy.props.FloatProperty(name="球化", default=0.0, min=0.0, max=1.0)
    S.rp_bulge_smooth = bpy.props.IntProperty(name="平滑", default=0, min=0, max=10)
    S.rp_bulge_use_center = bpy.props.BoolProperty(name="用中心手柄", default=True)
    S.rp_bulge_band = bpy.props.FloatProperty(name="带宽", default=0.15, min=0.03, max=0.6)
    S.rp_bulge_follow = bpy.props.BoolProperty(name="跟随中心", default=True)
    register_handler()


def unregister_props():
    unregister_handler()
    for n in ("region", "focus", "side", "amount", "round", "smooth",
              "use_center", "band", "follow"):
        if hasattr(bpy.types.Scene, "rp_bulge_" + n):
            delattr(bpy.types.Scene, "rp_bulge_" + n)


CLASSES = (RP_OT_limb_bulge, RP_OT_bulge_center, RP_OT_bulge_snap, RP_OT_bulge_refresh)
