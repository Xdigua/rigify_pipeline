# -*- coding: utf-8 -*-
"""ops/mmd.py —— MMD 版管线：VRM 骨架 → MMD 标准骨 → PMX。

为什么单独做一条：MMD 生态认的是日文标准骨（全ての親 / センター / 上半身 / 左腕 / 足ＩＫ），
VRM 的英文骨名在 MMD 里不是"标准骨"，动作库和 IK 都不认。

关键坑（实测）：
    1. MMD Tools 的 convert_to_mmd_model 在 Blender 5.2 会崩（用了已移除的 pose.bone_groups），
       所以这里自己搭层级：ROOT 空物体 ← 骨架 ← 网格。
    2. Cats 插件内嵌的 mmd_tools_local 会抢注 mmd_tools.* 算子，那份是旧版，
       导出时用 `bone.layers`（5.x 已移除）必然报错 —— 导出前要临时禁用 Cats。
    3. 导出的 PMX 会把**所有**骨都写进去（控制器骨也是骨），所以导出前必须删掉 CTRL_/IK_。
"""

import sys

import bpy

from ..pipeline import make_mmd_model as mk
from .base import store, clean_error


def _cats_loaded():
    return any(k.startswith("cats-") for k in sys.modules)


def _with_standalone_mmd_tools(fn):
    """确保用的是独立版 MMD Tools（而不是 Cats 内嵌的旧副本）。"""
    import addon_utils
    cats = "cats-blender-plugin-master"
    had_cats = _cats_loaded()
    if had_cats:
        addon_utils.disable(cats, default_set=False)
        addon_utils.disable("bl_ext.blender_org.mmd_tools", default_set=False)
        for k in [k for k in list(sys.modules) if "mmd_tools" in k]:
            del sys.modules[k]
        addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=True)
    try:
        return fn()
    finally:
        if had_cats:
            addon_utils.enable(cats, default_set=True, persistent=True)


class RP_OT_make_mmd_model(bpy.types.Operator):
    bl_idname = "rp.make_mmd_model"
    bl_label = "转 MMD 标准骨"
    bl_description = ("把 VRM 骨架改名成 MMD 标准骨（日文）、补 全ての親/センター 与腿部 IK、"
                      "删掉控制器骨（只转骨，不导出；导出请用 Blender 自带 File > Export）")
    bl_options = {'REGISTER', 'UNDO'}

    armature_name: bpy.props.StringProperty(name="骨架名", default="VRM_Rig")

    def execute(self, context):
        path = ""
        try:
            rep = _with_standalone_mmd_tools(
                lambda: mk.run(path, self.armature_name or "VRM_Rig"))
        except Exception as exc:
            self.report({'ERROR'}, f"转 MMD 骨失败：{clean_error(exc)}")
            return {'CANCELLED'}
        ok = bool(rep.get("bones") or rep.get("bones_after_strip"))
        store(dict(rep, ok=ok))
        self.report({'INFO'} if ok else {'WARNING'},
                    f"已转 MMD 骨：{rep.get('bones_after_strip') or rep.get('bones')} 骨（未导出）")
        return {'FINISHED'} if ok else {'CANCELLED'}


CLASSES = (RP_OT_make_mmd_model,)
