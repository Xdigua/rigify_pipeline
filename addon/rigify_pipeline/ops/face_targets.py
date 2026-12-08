# -*- coding: utf-8 -*-
"""ops/face_targets.py —— 用 MPFB 自带 target 生成表情形态键（替代几何推测）。

MPFB 数据目录里 `targets/expression/units/*.target.gz` 就是标准表情位移：
每行 `顶点索引 dx dy dz`。把它们直接做成形态键，眨眼/张嘴/微笑就是**真实面部变形**。

预设：
    basic   → 眨眼 L/R（eye-*-opened-up 反向）、张嘴（mouth-open）、微笑（mouth-corner-puller）
    all     → expression/units 下全部 target（每个一条形态键，名字加 rp_T_ 前缀）
    custom  → 指定单个 target 名
"""
import gzip
import pathlib

import bpy
from mathutils import Vector

from .base import store

MH_UNIT = 0.1   # MakeHuman target 位移单位（分米）→ 米

PRESETS = {
    "rp_blink_L": [("eye-left-closure", 1.0)],
    "rp_blink_R": [("eye-right-closure", 1.0)],
    "rp_mouth_open": [("mouth-open", 1.0)],
    "rp_smile": [("mouth-corner-puller", 1.0), ("mouth-elevation", 0.5)],
}


def _mpfb_dirs():
    """所有可能的 MPFB 安装根目录（扩展目录 / 脚本路径 / 历史安装）。"""
    out = []
    try:
        base = pathlib.Path(bpy.utils.user_resource("EXTENSIONS")) if bpy.utils.user_resource("EXTENSIONS") else None
        if base:
            out += list(base.glob("*/mpfb")) + list(base.glob("*/*/mpfb"))
    except Exception:
        pass
    out += [
        pathlib.Path(r"C:\Users\Administrator\AppData\Roaming\Blender Foundation\Blender\5.3"
                     r"\extensions\user_default\mpfb"),
        pathlib.Path(r"D:\Blender Plugin\my_scripts\mpfb"),
        pathlib.Path(r"D:\安装包与压缩包\Blender插件\mpfb"),
    ]
    uniq, seen = [], set()
    for p in out:
        if p and p.is_dir() and str(p).lower() not in seen:
            seen.add(str(p).lower())
            uniq.append(p)
    return uniq


def targets_dir():
    """挑"真的有表情 target 文件"的那个 MPFB/data/targets。"""
    best, best_n = None, 0
    for root in _mpfb_dirs():
        cand = root / "data" / "targets"
        if not cand.is_dir():
            continue
        n = len(list(cand.rglob("*.target.gz")))
        if n > best_n:
            best, best_n = cand, n
    return best


def list_targets(kind="expression"):
    d = targets_dir()
    if d is None:
        return []
    root = d / kind / "units" if (d / kind / "units").is_dir() else d / kind
    return sorted({p.name.replace(".target.gz", "") for p in root.rglob("*.target.gz")})


def _read_deltas(path):
    rows = []
    with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) < 4:
                continue
            try:
                idx = int(parts[0])
                dx, dy, dz = (float(parts[1]), float(parts[2]), float(parts[3]))
            except ValueError:
                continue
            rows.append((idx, dx, dy, dz))
    return rows


def _target_path(name):
    d = targets_dir()
    if d is None:
        return None
    hits = list(d.rglob(f"{name}.target.gz"))
    if not hits:
        return None
    # 优先亚裔/高加索基准（这套人体是 universal）
    for pref in ("caucasian", "asian", "african", ""):
        for h in hits:
            if pref == "" or pref in str(h):
                return h
    return hits[0]


def build_face_target_keys(mesh_name=None, preset="basic", scale=1.0):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        return {"ok": False, "error": "没选中网格"}
    if targets_dir() is None:
        return {"ok": False, "error": "没找到 MPFB 的 targets 目录",
                "hint": "确认 MPFB 已装且 data/targets/expression/units 存在"}

    if mesh.data.shape_keys is None:
        mesh.shape_key_add(name="Basis", from_mix=False)
    basis = mesh.data.shape_keys.key_blocks["Basis"]

    specs = {}
    if preset == "basic":
        specs = dict(PRESETS)
    elif preset == "all":
        for t in list_targets("expression"):
            specs[f"rp_T_{t[:40]}"] = [(t, 1.0)]
    else:
        p = _target_path(preset)
        if p is None:
            return {"ok": False, "error": f"没有这个 target：{preset}"}
        specs = {f"rp_T_{preset[:40]}": [(preset, 1.0)]}

    made, detail = [], {}
    for key_name, comps in specs.items():
        offsets = {}
        used = []
        for tname, sign in comps:
            path = _target_path(tname)
            if path is None:
                continue
            used.append(tname)
            for idx, dx, dy, dz in _read_deltas(path):
                if idx >= len(mesh.data.vertices):
                    continue
                old = offsets.get(idx, (0.0, 0.0, 0.0))
                offsets[idx] = (old[0] + dx * sign, old[1] + dy * sign, old[2] + dz * sign)
        if not offsets:
            continue
        kb = mesh.data.shape_keys.key_blocks.get(key_name) or \
            mesh.shape_key_add(name=key_name, from_mix=False)
        peak = 0.0
        k = scale * MH_UNIT
        for idx, d in offsets.items():
            kb.data[idx].co = basis.data[idx].co + Vector((d[0] * k, d[1] * k, d[2] * k))
            peak = max(peak, (d[0] ** 2 + d[1] ** 2 + d[2] ** 2) ** 0.5 * k)
        kb.slider_max = 1.0
        made.append(key_name)
        detail[key_name] = {"verts": len(offsets), "peak_mm": round(peak * 1000, 2),
                            "from": used}

    if not made:
        return {"ok": False, "error": "target 里没有可用位移",
                "hint": "检查 target 文件是否为空或索引超出网格顶点数"}
    return {"ok": True, "mesh": mesh.name, "keys": made, "preset": preset,
            "detail": detail, "targets_dir": str(targets_dir()),
            "summary": f"{mesh.name}：按 MPFB target 生成 {len(made)} 个表情键"}


class RP_OT_face_targets(bpy.types.Operator):
    bl_idname = "rp.face_targets"
    bl_label = "建表情键（MPFB target）"
    bl_description = "用 MPFB 自带 target 生成真实的眨眼/张嘴/微笑形态键"
    bl_options = {'REGISTER', 'UNDO'}

    preset: bpy.props.EnumProperty(
        name="预设", default="basic",
        items=[("basic", "常用四表情", "眨眼 L/R + 张嘴 + 微笑"),
               ("all", "全部表情 target", "expression/units 下全部"),
               ("__custom__", "指定 target", "用 target_name 指定")])
    target_name: bpy.props.StringProperty(name="target 名", default="")
    scale: bpy.props.FloatProperty(name="幅度", default=1.0, min=0.1, max=3.0)
    mesh_name: bpy.props.StringProperty(name="网格", default="")

    def execute(self, context):
        preset = self.preset
        if preset == "__custom__":
            preset = self.target_name.strip()
            if not preset:
                self.report({'ERROR'}, "没填 target 名")
                return {'CANCELLED'}
        rep = build_face_target_keys(self.mesh_name or None, preset, self.scale)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败") + " ｜ " + (rep.get("hint") or ""))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


class RP_OT_face_target_list(bpy.types.Operator):
    bl_idname = "rp.face_target_list"
    bl_label = "列出 MPFB 表情 target"
    bl_description = "只读：列出可用的 MPFB 表情 target 名"
    bl_options = {'REGISTER'}

    def execute(self, context):
        names = list_targets("expression")
        rep = {"ok": True, "count": len(names), "names": names[:80],
               "dir": str(targets_dir()),
               "summary": f"可用表情 target：{len(names)} 个"}
        store(rep)
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_face_targets, RP_OT_face_target_list)
