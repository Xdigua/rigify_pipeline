# -*- coding: utf-8 -*-
"""ops/env_check.py —— 环境体检：MPFB / MMD Tools / VRM 是否可用，缺哪个给哪条指引。"""
import addon_utils
import bpy

from .base import store

# (模块名, 显示名, 关键算子, 可能的扩展 id, 未安装时的指引, 是否必需)
DEPS = [
    ("mpfb", "MPFB2（人体生成 / 标准骨架）", ("create_human", "add_standard_rig"),
     ("bl_ext.user_default.mpfb", "bl_ext.blender_org.mpfb", "mpfb"),
     "偏好设置 ▸ 文件路径 ▸ 脚本 加 `D:\\Blender Plugin\\my_scripts`；"
     "或 偏好设置 ▸ 获取扩展 ▸ 从磁盘安装 ▸ 选 mpfb-2.0.18.zip", True),
    ("mmd_tools", "MMD Tools（PMX / MMD 刚体）", ("import_model", "export_model"),
     ("bl_ext.blender_org.mmd_tools", "mmd_tools"),
     "偏好设置 ▸ 获取扩展 ▸ 搜「MMD」安装", False),
    ("vrm", "VRM Add-on（VRM 导出 / 人形骨）", ("export_scene", "model_validate"),
     ("bl_ext.blender_org.vrm", "vrm"),
     "偏好设置 ▸ 获取扩展 ▸ 搜「VRM」安装", False),
]


def _registered_ops(mod):
    """真实注册过的算子 idname（扫描 bpy.types，避免 bpy.ops 的 lazy 假阳性）。"""
    prefix = f"{mod}."
    out = []
    for cls_name in dir(bpy.types):
        cls = getattr(bpy.types, cls_name, None)
        idname = getattr(cls, "bl_idname", None)
        if isinstance(idname, str) and idname.startswith(prefix):
            out.append(idname)
    return out


def _enabled_ids():
    try:
        return set(bpy.context.preferences.addons.keys())
    except Exception:
        return set()


def _installed_any(ids):
    for i in ids:
        try:
            if addon_utils.check(i)[1]:
                return True
        except Exception:
            pass
        try:
            if addon_utils.check(i)[0]:
                return True
        except Exception:
            pass
    return False


def env_check():
    enabled = _enabled_ids()
    rows = []
    for mod, label, ops, ids, hint, required in DEPS:
        found = _registered_ops(mod)
        available = bool(found) and (not ops or any(f.split(".", 1)[1] in ops for f in found))
        is_enabled = available or any(i in enabled for i in ids)
        installed = available or _installed_any(ids)
        if available:
            status, need = "ok", ""
        elif installed:
            status = "disabled"
            need = f"已安装但未启用：偏好设置 ▸ 扩展（或插件）▸ 勾选 {label.split('（')[0]}"
        else:
            status, need = "missing", hint
        rows.append({"module": mod, "label": label, "available": available,
                     "enabled": is_enabled, "installed": installed, "status": status,
                     "ops_found": len(found), "required": required, "hint": need})

    missing = [r for r in rows if r["status"] != "ok"]
    required_bad = [r for r in missing if r["required"]]
    if not missing:
        summary = "环境齐全"
    elif required_bad:
        summary = "缺少必需依赖：" + "、".join(r["label"].split("（")[0] for r in required_bad)
    else:
        summary = "缺少可选依赖：" + "、".join(r["label"].split("（")[0] for r in missing)
    return {"ok": True, "blender": tuple(bpy.app.version), "deps": rows,
            "missing": [r["label"] for r in missing],
            "required_missing": [r["label"] for r in required_bad],
            "summary": summary,
            "hint": missing[0]["hint"] if missing else ""}


class RP_OT_env_check(bpy.types.Operator):
    bl_idname = "rp.env_check"
    bl_label = "环境体检"
    bl_description = "检查 MPFB2 / MMD Tools / VRM 是否可用（区分未安装与未启用）"
    bl_options = {'REGISTER'}

    def execute(self, context):
        rep = env_check()
        store(rep)
        if rep.get("required_missing"):
            self.report({'ERROR'}, rep["summary"] + " —— " + rep.get("hint", ""))
        elif rep.get("missing"):
            self.report({'WARNING'}, rep["summary"] + " —— " + rep.get("hint", ""))
        else:
            self.report({'INFO'}, f"环境齐全（Blender {'.'.join(map(str, rep['blender']))}）")
        return {'FINISHED'}


CLASSES = (RP_OT_env_check,)
