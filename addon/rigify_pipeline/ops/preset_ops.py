# -*- coding: utf-8 -*-
"""ops/preset_ops.py —— 体型 / 捏脸整套预设的存、读、删。

预设存成 JSON，放在 Blender 的用户配置目录：

    %APPDATA%\\Blender Foundation\\Blender\\5.2\\config\\rigify_pipeline_presets\\<名字>.json

内容 = 全部滑条（身体 51 + 面部 47）+ 表型宏参数（性别/肌肉/体重/身高/年龄/人种/胸部），
所以读一次就能把整个角色外形还原。
"""

import json
import pathlib

import bpy

from .base import store
from . import phenotype_catalog as CAT

MACRO = ("gender", "muscle", "weight", "height", "age", "race", "cupsize")


def preset_dir():
    d = pathlib.Path(bpy.utils.user_resource('CONFIG', path='rigify_pipeline_presets', create=True))
    return d


def list_presets():
    return sorted(p.stem for p in preset_dir().glob("*.json"))


def snapshot(scene):
    data = {"_format": "rigify_pipeline/preset", "_version": 1}
    for key in MACRO:
        prop = "rp_model_" + key
        if hasattr(scene, prop):
            data[key] = getattr(scene, prop)
    for e in CAT.all_entries():
        prop = "rp_model_" + e["key"]
        if hasattr(scene, prop):
            data[e["key"]] = round(getattr(scene, prop), 4)
    return data


def save_preset(name, scene=None):
    scene = scene or bpy.context.scene
    name = (name or "").strip()
    if not name:
        return {"ok": False, "error": "预设名不能为空"}
    data = snapshot(scene)
    path = preset_dir() / f"{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "name": name, "path": str(path), "keys": len(data) - 2}


def load_preset(name, scene=None):
    scene = scene or bpy.context.scene
    path = preset_dir() / f"{name}.json"
    if not path.exists():
        return {"ok": False, "error": f"找不到预设 {name}"}
    data = json.loads(path.read_text(encoding="utf-8"))
    applied, skipped = 0, []
    for key, value in data.items():
        if key.startswith("_"):
            continue
        prop = "rp_model_" + key
        if not hasattr(scene, prop):
            skipped.append(key)
            continue
        try:
            if isinstance(value, str):          # 性别 / 人种是枚举
                setattr(scene, prop, value)
            else:
                setattr(scene, prop, max(0.0, min(1.0, float(value))))
            applied += 1
        except Exception:
            skipped.append(key)
    return {"ok": True, "name": name, "applied": applied, "skipped": skipped[:8],
            "keys": len(data) - 2}


def delete_preset(name):
    path = preset_dir() / f"{name}.json"
    if not path.exists():
        return {"ok": False, "error": f"找不到预设 {name}"}
    path.unlink()
    return {"ok": True, "name": name}


def _items(self, context):
    """枚举标识必须是 ASCII（中文标识会被 Blender 吃掉），所以用 __p0/__p1 指代。"""
    names = list_presets()
    if not names:
        return [("__none__", "（还没有预设）", "")]
    return [(f"__p{i}", n, "") for i, n in enumerate(names)]


def _resolve(identifier):
    """__p3 → 第 4 个预设的真实名字。"""
    if not identifier or identifier == "__none__":
        return None
    if identifier.startswith("__p"):
        try:
            idx = int(identifier[3:])
        except ValueError:
            return None
        names = list_presets()
        return names[idx] if 0 <= idx < len(names) else None
    return identifier


class RP_OT_preset_save(bpy.types.Operator):
    bl_idname = "rp.preset_save"
    bl_label = "保存体型预设"
    bl_description = "把当前所有体型 / 捏脸滑条存成一个 JSON 预设"
    bl_options = {'REGISTER'}

    name: bpy.props.StringProperty(name="预设名", default="")

    def execute(self, context):
        name = self.name or getattr(context.scene, "rp_preset_name", "")
        rep = save_preset(name, context.scene)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "保存失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"已保存预设 {rep['name']}（{rep['keys']} 项）")
        return {'FINISHED'}


class RP_OT_preset_load(bpy.types.Operator):
    bl_idname = "rp.preset_load"
    bl_label = "载入体型预设"
    bl_description = "把预设里的所有滑条写回当前场景"
    bl_options = {'REGISTER', 'UNDO'}

    name: bpy.props.EnumProperty(name="预设", items=_items)

    def execute(self, context):
        name = _resolve(self.name)
        if not name:
            self.report({'ERROR'}, "还没有任何预设")
            return {'CANCELLED'}
        rep = load_preset(name, context.scene)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "载入失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"已载入 {rep['name']}（{rep['applied']} 项）")
        return {'FINISHED'}


class RP_OT_preset_delete(bpy.types.Operator):
    bl_idname = "rp.preset_delete"
    bl_label = "删除体型预设"
    bl_description = "删掉磁盘上的这个预设文件"
    bl_options = {'REGISTER'}

    name: bpy.props.EnumProperty(name="预设", items=_items)

    def execute(self, context):
        name = _resolve(self.name)
        if not name:
            return {'CANCELLED'}
        rep = delete_preset(name)
        store(rep)
        self.report({'INFO'} if rep.get("ok") else {'ERROR'},
                    rep.get("error") or f"已删除 {rep['name']}")
        return {'FINISHED'} if rep.get("ok") else {'CANCELLED'}


def register_props():
    bpy.types.Scene.rp_preset_name = bpy.props.StringProperty(
        name="预设名", default="", description="保存时用的名字")


def unregister_props():
    if hasattr(bpy.types.Scene, "rp_preset_name"):
        del bpy.types.Scene.rp_preset_name


CLASSES = (RP_OT_preset_save, RP_OT_preset_load, RP_OT_preset_delete)
