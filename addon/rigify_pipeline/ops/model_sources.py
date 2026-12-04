# -*- coding: utf-8 -*-
"""ops/model_sources.py —— 模型来源：MPFB 人体 / 场景里已有网格 / 本机资产库。

用户诉求：「建模只创建模型，可选择」——所以建模入口先选**来源**，再选**模式**：

    来源 mpfb   → MPFB 现场生成人体（默认）
    来源 scene  → 用场景里选中的网格（自己雕的、外部导入的）
    来源 asset  → 从 Blender 资产库（Preferences > File Paths > Asset Libraries）里的 .blend 取一个网格

MCP 侧的 Poly Haven / Sketchfab / Poly Pizza 走 search_assets + import_asset，
导进来之后用「来源 = 场景选中网格」继续。这里只负责本机资产库与来源清点。
"""

import os

import bpy
from mathutils import Vector

from .base import store

SOURCE_ITEMS = [
    ("mpfb", "MPFB 现场生成", "用 MPFB2 现场生成一个人体"),
    ("scene", "场景里的网格", "用当前选中的网格（自己雕的 / 外部导入的）"),
    ("asset", "本机资产库", "从 Preferences 里的资产库 .blend 取一个网格"),
]


def _asset_libraries():
    """列出 Blender 资产库（路径 + 里面的 .blend）。"""
    prefs = bpy.context.preferences
    libs = []
    try:
        for lib in prefs.filepaths.asset_libraries:
            path = bpy.path.abspath(lib.path)
            blends = []
            if os.path.isdir(path):
                for root, _dirs, files in os.walk(path):
                    for f in files:
                        if f.lower().endswith(".blend"):
                            blends.append(os.path.join(root, f))
                    if len(blends) > 200:
                        break
            libs.append({"name": lib.name, "path": path,
                         "exists": os.path.isdir(path), "blends": blends[:200],
                         "blend_count": len(blends)})
    except Exception as exc:
        libs.append({"name": "<读取失败>", "error": f"{type(exc).__name__}: {exc}"})
    return libs


def list_sources():
    """清点可用来源：MPFB 是否可用、场景网格、资产库。"""
    try:
        import addon_utils
        mpfb_ok = addon_utils.check("bl_ext.blender_org.mpfb")[1] or \
            addon_utils.check("mpfb")[1]
    except Exception:
        mpfb_ok = bool(bpy.ops.__getattribute__("mpfb"))
    meshes = [{"name": o.name, "verts": len(o.data.vertices),
               "parent": getattr(getattr(o, "parent", None), "name", None)}
              for o in bpy.context.scene.objects if o.type == 'MESH']
    libs = _asset_libraries()
    return {
        "ok": True,
        "mpfb": {"available": bool(mpfb_ok)},
        "scene_meshes": meshes,
        "asset_libraries": libs,
        "asset_blend_total": sum(l.get("blend_count", 0) for l in libs),
        "hint": ("MPFB 不可用时用「场景里的网格」；MCP 的 Poly Haven / Sketchfab / "
                 "Poly Pizza 先用 search_assets + import_asset 导入，再用「场景里的网格」"),
    }


def list_blend_objects(blend_path, limit=400):
    """只列出 .blend 里的对象名（不加载数据）。"""
    path = bpy.path.abspath(blend_path)
    if not os.path.isfile(path):
        return {"ok": False, "error": f"文件不存在：{path}"}
    with bpy.data.libraries.load(path, link=False, relative=False) as (src, _dst):
        names = list(src.objects)
    return {"ok": True, "file": os.path.basename(path), "path": path,
            "count": len(names), "objects": names[:limit],
            "hint": "把想要的对象名填进「对象名」，只加载那一个"}


def _load_one(path, name):
    with bpy.data.libraries.load(path, link=False, relative=False) as (src, dst):
        dst.objects = [name]
    return [o for o in dst.objects if o is not None]


def import_asset_mesh(blend_path, object_name=None, link=False, max_try=25):
    """从 .blend 只取**一个**网格对象。

    实测坑：有的资产库里 ""stylized_jaw"" 这类是父级空物体，单独载入它会连带
    一串网格；所以载入后按**差集**取第一个 MESH，而不是只看被点名的那个。
    """
    path = bpy.path.abspath(blend_path)
    if not os.path.isfile(path):
        return {"ok": False, "error": f"文件不存在：{path}"}

    names = [object_name] if object_name else (list_blend_objects(path).get("objects") or [])
    if not names:
        return {"ok": False, "error": "这个 .blend 里没有对象"}

    picked, extras = None, []
    for name in names[:max_try]:
        before = {o.name for o in bpy.data.objects}
        try:
            with bpy.data.libraries.load(path, link=link, relative=False) as (src, dst):
                dst.objects = [name]
        except Exception:
            continue
        new_objs = [o for o in bpy.data.objects if o.name not in before]
        meshes = [o for o in new_objs if o.type == 'MESH']
        if meshes:
            picked = meshes[0]
            extras = [o.name for o in new_objs if o is not picked]
            break
        for o in new_objs:              # 不是网格就清掉，继续试
            bpy.data.objects.remove(o, do_unlink=True)

    if picked is None:
        return {"ok": False,
                "error": f"前 {max_try} 个对象都没带出网格；用「列出资产对象」挑一个填进对象名"}

    if picked.name not in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.link(picked)
    bpy.ops.object.select_all(action='DESELECT')
    picked.select_set(True)
    bpy.context.view_layer.objects.active = picked
    return {"ok": True, "object": picked.name, "verts": len(picked.data.vertices),
            "dims": [round(v, 3) for v in picked.dimensions],
            "from": os.path.basename(path), "extra_objects": extras}


class RP_OT_asset_objects(bpy.types.Operator):
    bl_idname = "rp.asset_objects"
    bl_label = "列出资产对象"
    bl_description = "只读：列出一个 .blend 资产文件里的对象名（挑好再填进「对象名」）"
    bl_options = {'REGISTER'}

    blend_path: bpy.props.StringProperty(name="资产 .blend", subtype='FILE_PATH', default="")

    def execute(self, context):
        rep = list_blend_objects(self.blend_path)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "读取失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{rep['file']}：{rep['count']} 个对象")
        return {'FINISHED'}


class RP_OT_model_sources(bpy.types.Operator):
    bl_idname = "rp.model_sources"
    bl_label = "列出模型来源"
    bl_description = "只读：MPFB 是否可用 / 场景里的网格 / 本机资产库里的 .blend 清单"
    bl_options = {'REGISTER'}

    def execute(self, context):
        rep = list_sources()
        store(rep)
        self.report({'INFO'}, f"场景网格 {len(rep['scene_meshes'])} 个 / "
                              f"资产库 {len(rep['asset_libraries'])} 个"
                              f"（{rep['asset_blend_total']} 个 .blend）")
        return {'FINISHED'}


CLASSES = (RP_OT_model_sources, RP_OT_asset_objects)
