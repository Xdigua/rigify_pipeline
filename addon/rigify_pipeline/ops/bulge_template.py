# -*- coding: utf-8 -*-
"""ops/bulge_template.py —— 塑形模板（把手柄位置 + 膨胀参数存成可复用的模板）。

和「体型预设」的区别：
* 体型预设存的是 105 个 MPFB 滑条（改的是参数化人体测量）
* 塑形模板存的是**手柄高度 + 部位/侧/强度/带宽**（改的是几何，和滑条无关）

模板按「相对身高」记录手柄位置（center_h = 0~1），所以换模型也能套。

存放：%APPDATA%/Blender Foundation/Blender/<ver>/config/rigify_pipeline_bulges/<名字>.json
"""

import json
from pathlib import Path

import bpy

from . import shape_mod as SM
from .base import store

FMT = "rigify_pipeline/bulge_template"


def template_dir():
    base = Path(bpy.utils.user_resource('CONFIG'))
    d = base / "rigify_pipeline_bulges"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_templates():
    return sorted(p.stem for p in template_dir().glob("*.json"))


# ---------------------------------------------------------------- 内置模板
BUILTIN = {
    "腿塑形·大腿粗": [
        dict(region="legs", side="L", amount=0.45, band=0.14, center_h=0.30),
        dict(region="legs", side="R", amount=0.45, band=0.14, center_h=0.30),
    ],
    "腿塑形·小腿粗": [
        dict(region="legs", side="L", amount=0.45, band=0.12, center_h=0.18),
        dict(region="legs", side="R", amount=0.45, band=0.12, center_h=0.18),
    ],
    "收腰": [
        dict(region="torso", side="both", amount=-0.30, band=0.12, center_h=0.60),
    ],
    "手臂塑形": [
        dict(region="arms", side="L", amount=0.35, band=0.12, center_h=0.66),
        dict(region="arms", side="R", amount=0.35, band=0.12, center_h=0.66),
    ],
}


def ensure_builtin():
    """第一次用时把内置模板写出来（已存在的不覆盖）。"""
    made = []
    for name, items in BUILTIN.items():
        p = template_dir() / f"{name}.json"
        if p.exists():
            continue
        p.write_text(json.dumps({"_format": FMT, "_version": 1, "items": items},
                                ensure_ascii=False, indent=2), encoding="utf-8")
        made.append(name)
    return made


# ---------------------------------------------------------------- 存 / 读 / 删
def snapshot(scene=None):
    scene = scene or bpy.context.scene
    items = []
    for ob in scene.objects:
        if ob.type != 'MESH':
            continue
        for m in ob.modifiers:
            if not (m.name.startswith("RP_Bulge_") and "_band" in m.name):
                continue
            items.append({"region": SM.get_meta(m.name, "region", "legs"),
                          "side": SM.get_meta(m.name, "side", "both"),
                          "amount": round(float(SM.get_meta(m.name, "amount", 0.0)), 4),
                          "band": round(float(SM.get_meta(m.name, "band", 0.15)), 4),
                          "center_h": round(float(SM.get_meta(m.name, "center_h", 0.3)), 4)})
    return items


def save_template(name, scene=None):
    name = (name or "").strip()
    if not name:
        return {"ok": False, "error": "模板名不能为空"}
    items = snapshot(scene)
    if not items:
        return {"ok": False, "error": "当前没有中心模式的膨胀修改器（先应用一次）"}
    path = template_dir() / f"{name}.json"
    path.write_text(json.dumps({"_format": FMT, "_version": 1, "items": items},
                               ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "name": name, "path": str(path), "items": len(items)}


def apply_template(name, mesh_name=None, clear=True, scale=1.0):
    path = template_dir() / f"{name}.json"
    if not path.exists():
        return {"ok": False, "error": f"找不到模板 {name}",
                "available": list_templates()}
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("items") or []
    mesh = SM._pick_mesh(mesh_name)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    if clear:
        for m in list(mesh.modifiers):
            if m.name.startswith("RP_Bulge_") and "_band" in m.name:
                mname = m.name          # 先记名字：remove 之后 m 就失效了
                try:
                    m.vertex_group = ""
                except Exception:
                    pass
                mesh.modifiers.remove(m)
                SM.drop_meta(mname)
        for g in list(mesh.vertex_groups):
            if g.name.startswith("RP_Bulge_") and "band" in g.name:
                mesh.vertex_groups.remove(g)

    _x0, _x1, _y0, _y1, z0, z1 = SM._bounds(mesh)
    H = (z1 - z0) or 1.0
    done, failed = [], []
    for it in items:
        side = it.get("side", "both")
        ob = SM.center_object(mesh, side=side)
        if ob is not None:
            loc = ob.location.copy()
            ob.location.z = z0 + float(it.get("center_h", 0.3)) * H
            ob["rp_init"] = f"{mesh.name}:{side}"
        rep = SM.add_bulge(mesh.name, it.get("region", "legs"), "full",
                           float(it.get("amount", 0.0)) * float(scale), 0.0, 0,
                           use_center=True, band=it.get("band", 0.15), side=side)
        (done if rep.get("ok") else failed).append(
            {"side": side, "region": it.get("region"),
             "error": rep.get("error")} if not rep.get("ok") else
            {"side": side, "region": it.get("region"), "verts": rep.get("verts_weighted")})
    return {"ok": bool(done), "name": name, "mesh": mesh.name, "scale": scale,
            "applied": done, "failed": failed}


def delete_template(name):
    path = template_dir() / f"{name}.json"
    if not path.exists():
        return {"ok": False, "error": f"找不到模板 {name}"}
    path.unlink()
    return {"ok": True, "name": name}


# ---------------------------------------------------------------- 算子
class RP_OT_bulge_template_save(bpy.types.Operator):
    bl_idname = "rp.bulge_template_save"
    bl_label = "存塑形模板"
    bl_description = "把当前膨胀修改器（部位/侧/强度/带宽/手柄高度）存成模板"

    name: bpy.props.StringProperty(name="模板名", default="")

    def execute(self, context):
        rep = save_template(self.name)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "保存失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"已存模板 {rep['name']}（{rep['items']} 项）")
        return {'FINISHED'}


class RP_OT_bulge_template_load(bpy.types.Operator):
    bl_idname = "rp.bulge_template_load"
    bl_label = "应用塑形模板"
    bl_description = "用模板重建手柄与膨胀修改器（会先清掉现有的中心模式修改器）"

    name: bpy.props.StringProperty(name="模板名", default="")
    scale: bpy.props.FloatProperty(name="强度倍率", default=1.0, min=0.0, max=2.5,
                                   description="套用模板时整体乘这个系数")

    def execute(self, context):
        rep = apply_template(self.name, None, True, self.scale)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "应用失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"已应用 {rep['name']} ×{rep.get('scale', 1):.2f}"
                              f"（{len(rep['applied'])} 处）")
        return {'FINISHED'}


class RP_OT_bulge_template_delete(bpy.types.Operator):
    bl_idname = "rp.bulge_template_delete"
    bl_label = "删除塑形模板"
    bl_description = "删掉一个塑形模板"

    name: bpy.props.StringProperty(name="模板名", default="")

    def execute(self, context):
        rep = delete_template(self.name)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "删除失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"已删除模板 {rep['name']}")
        return {'FINISHED'}


def register_props():
    bpy.types.Scene.rp_bulge_template = bpy.props.StringProperty(name="模板名", default="腿塑形·大腿粗")
    bpy.types.Scene.rp_bulge_scale = bpy.props.FloatProperty(
        name="模板强度", default=1.0, min=0.0, max=2.5,
        description="套用模板时整体乘这个系数（相当于第二根总强度滑条）")
    try:
        ensure_builtin()
    except Exception:
        pass


def unregister_props():
    for n in ("rp_bulge_template", "rp_bulge_scale"):
        if hasattr(bpy.types.Scene, n):
            delattr(bpy.types.Scene, n)


CLASSES = (RP_OT_bulge_template_save, RP_OT_bulge_template_load,
           RP_OT_bulge_template_delete)
