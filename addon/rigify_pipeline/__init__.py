# -*- coding: utf-8 -*-
"""rigify_pipeline —— Blender 角色动作管线工具箱（Skill → 插件 → MCP 三层结构的第 2 层）

设计原则（与《Skill → 插件 → MCP 三层工具链完整制作流程》一致）：
    * **插件是唯一真相源**：所有 bpy 操作都在这里，Skill 只写"怎么用"，MCP 只负责调；
    * 面板与 MCP 共用同一套检查函数（checks/preflight.py），不重复实现；
    * 每个算子都返回结构化 JSON（控制台 `RP_RESULT {...}` + Scene['rp_last_json']），
      AI 无需解析人类可读日志；
    * MCP 走 `rp.call(tool=..., args_json=...)` 白名单分发，不新造 socket，也不改 GPL 组件。

算子一览（详见 reference/operators.md）：
    rp.inspect_scene / rp.audit_weights / rp.check_deform / rp.normalize_weights
    rp.preflight（终检，只读）
    rp.make_vrm_human / rp.build_rig / rp.make_mmd_model / rp.split_materials
    rp.quick_fix_weights / rp.clean_white_model / rp.init_project / rp.pack_and_clean
    rp.call（MCP 白名单分发）

    注：导出 / 交付（FBX·GLB·VRM·PMX、收据、许可 sidecar）已从插件移除，
    需要时用 Blender 自带的 File > Export。
"""

bl_info = {
    "name": "Rigify Pipeline Toolkit（管线工具箱）",
    "author": "DH_Plugin",
    "version": (1, 11, 0),
    "blender": (4, 0, 0),
    "location": "3D 视图 > 侧栏 > 管线",
    "description": "建模→绑定→体检→终检→交付 五段式管线：VRM 人形骨 / MMD 标准骨 / 控制器 / 权重迁移 / 导出防呆 / 许可 sidecar",
    "category": "Pipeline",
}

import bpy

from . import checks, ops, ui
from . import pipeline  # noqa: F401   vendored 工具库

MODULES = (ops, checks, ui)


def register():
    for m in MODULES:
        m.register()


def unregister():
    for m in reversed(MODULES):
        m.unregister()


if __name__ == "__main__":
    register()
