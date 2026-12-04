# -*- coding: utf-8 -*-
"""ops/preflight_op.py —— 导出前终检（只读）。

原来挂在 ops/export.py 里；「交付/导出」功能移除后，终检单独留在这里：
它是一组只读检查（骨架/缩放/材质/贴图/控制器连通性/IK 状态），跟导不导出无关。
"""

import bpy

from ..checks.preflight import summary
from .base import execute


class RP_OT_preflight(bpy.types.Operator):
    bl_idname = "rp.preflight"
    bl_label = "终检"
    bl_description = "只读：骨架/缩放/材质槽/数据贴图色彩空间/缺失贴图/控制器连通 + 工具箱预检（refresh=True 强制重算缓存）"
    bl_options = {'REGISTER'}

    refresh: bpy.props.BoolProperty(name="强制重算（忽略缓存）", default=False)

    def execute(self, context):
        if self.refresh:
            try:
                from ..checks import preflight as _pf
                if hasattr(_pf, "clear_cache"):
                    _pf.clear_cache()
            except Exception:
                pass
        return execute(self, summary, "终检")


CLASSES = (RP_OT_preflight,)
