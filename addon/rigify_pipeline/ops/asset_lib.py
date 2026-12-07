# -*- coding: utf-8 -*-
"""本机资产库：能列全部对象、能下拉选、能「全部导入」。

问题：
    原来只有一个「对象名」文本框 + 自动取第 1 个网格（最多试 25 个对象）。
    资产包（如 human_base_meshes_bundle.blend）里前面多是非网格 → 常常导入失败，
    而且没法把整包内容都导进来。

做法：
    1. rp.asset_objects 读 .blend，把对象名清单存到场景属性
    2. 面板用下拉（rp_asset_pick）选，不再手打名字
    3. 新增 rp.asset_import_all：把该 .blend 里**所有网格**导入到新集合
"""
import json
import os

import bpy

from .base import store


def _scene():
    return bpy.context.scene


def refresh_list(blend_path):
    """读 .blend 的对象名 → 存到场景（供下拉使用）。"""
    path = bpy.path.abspath(blend_path)
    if not os.path.isfile(path):
        return {"ok": False, "error": f"文件不存在：{path}"}
    with bpy.data.libraries.load(path, link=False, relative=False) as (src, _dst):
        names = list(src.objects)
    sc = _scene()
    sc["rp_asset_names"] = json.dumps(names, ensure_ascii=False)
    sc["rp_asset_file"] = os.path.basename(path)
    return {"ok": True, "file": os.path.basename(path), "count": len(names),
            "preview": names[:12],
            "summary": f"{os.path.basename(path)}：{len(names)} 个对象，可在下拉里选"}


def _pick_items(self, context):
    sc = context.scene
    raw = sc.get("rp_asset_names") or "[]"
    try:
        names = json.loads(raw)
    except Exception:
        names = []
    items = [(n, n, "") for n in names[:400]]
    return items or [("", "（先点「列出对象」）", "")]


def import_picked(blend_path=None, name=None, link=False):
    """只导入下拉里选中的那一个对象。"""
    from .model_sources import import_asset_mesh
    path = blend_path or _scene().rp_asset_path
    name = name or _scene().rp_asset_pick
    if not name:
        return {"ok": False, "error": "还没选对象",
                "hint": "先点「列出对象」，再在下拉里选"}
    rep = import_asset_mesh(path, name, link=link)
    if rep.get("ok"):
        rep["summary"] = f"已导入 {rep['object']}（{rep['verts']} 顶点）"
    return rep


def import_all(blend_path=None, as_collection=True):
    """把 .blend 里所有网格导入到新集合。"""
    path = bpy.path.abspath(blend_path or _scene().rp_asset_path)
    if not os.path.isfile(path):
        return {"ok": False, "error": f"文件不存在：{path}"}
    if "rp_asset_names" not in _scene():
        refresh_list(path)
    before = {o.name for o in bpy.data.objects}
    with bpy.data.libraries.load(path, link=False, relative=False) as (src, dst):
        dst.objects = list(src.objects)
    new_objs = [o for o in bpy.data.objects if o.name not in before]
    meshes = [o for o in new_objs if o.type == 'MESH']
    col = None
    if as_collection and meshes:
        col = bpy.data.collections.new("资产导入")
        bpy.context.scene.collection.children.link(col)
        for o in meshes:
            if o.name not in col.objects:
                col.objects.link(o)
        for layer in bpy.context.view_layer.layer_collection.children:
            if layer.name == col.name:
                bpy.context.view_layer.active_layer_collection = layer
                break
    for o in meshes:
        if o.name not in bpy.context.scene.collection.objects and (col is None or o.name not in col.objects):
            bpy.context.scene.collection.objects.link(o)
    return {"ok": True, "imported": len(meshes), "objects_total": len(new_objs),
            "collection": col.name if col else None,
            "preview": [o.name for o in meshes[:8]],
            "summary": f"已导入 {len(meshes)} 个网格"
                       + (f"到集合「{col.name}」" if col else "")}


class RP_OT_asset_list(bpy.types.Operator):
    bl_idname = "rp.asset_list"
    bl_label = "列出对象"
    bl_description = "读取所选 .blend，把所有对象名装进下拉（之后可直接选着导入）"
    bl_options = {'REGISTER'}

    blend_path: bpy.props.StringProperty(name="资产 .blend", subtype='FILE_PATH', default="")

    def execute(self, context):
        rep = refresh_list(self.blend_path or context.scene.rp_asset_path)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


class RP_OT_asset_import(bpy.types.Operator):
    bl_idname = "rp.asset_import"
    bl_label = "导入选中对象"
    bl_description = "导入下拉里选中的对象（只加载它一个）"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        rep = import_picked()
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


class RP_OT_asset_import_all(bpy.types.Operator):
    bl_idname = "rp.asset_import_all"
    bl_label = "全部导入"
    bl_description = "把所选 .blend 里的所有网格导入到新集合（资产包一次带走）"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        rep = import_all()
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


def register_props():
    bpy.types.Scene.rp_asset_pick = bpy.props.EnumProperty(
        name="对象", items=_pick_items, description="从「列出对象」的结果里选一个")


def unregister_props():
    if hasattr(bpy.types.Scene, "rp_asset_pick"):
        delattr(bpy.types.Scene, "rp_asset_pick")


CLASSES = (RP_OT_asset_list, RP_OT_asset_import, RP_OT_asset_import_all)
