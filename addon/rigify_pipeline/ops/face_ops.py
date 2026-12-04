# -*- coding: utf-8 -*-
"""ops/face_ops.py —— ⑤ 捏脸面板的两个批量操作。

* rp.face_reset  ：面部所有滑条回到 0.5（= 中性，不加载任何 target）
* rp.face_mirror ：把每个「左」值抄到对应「右」，做对称脸
"""

import bpy

from .base import store
from . import phenotype_catalog as CAT


class RP_OT_face_reset(bpy.types.Operator):
    bl_idname = "rp.face_reset"
    bl_label = "面部全部回到 0.5"
    bl_description = "把⑤ 捏脸里所有滑条重置成中性（0.5），不加载任何面部 target"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        n = 0
        for e in CAT.FACE_CATALOG:
            prop = "rp_model_" + e["key"]
            if hasattr(scene, prop):
                setattr(scene, prop, 0.5)
                n += 1
        store({"ok": True, "reset": n})
        self.report({'INFO'}, f"面部 {n} 个滑条已回到 0.5")
        return {'FINISHED'}


class RP_OT_face_mirror(bpy.types.Operator):
    bl_idname = "rp.face_mirror"
    bl_label = "左 → 右 同步"
    bl_description = "把每个左侧滑条的值复制到右侧，做左右对称的脸"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        pairs = 0
        for e in CAT.FACE_CATALOG:
            key = e["key"]
            if not key.endswith("_L"):
                continue
            left = "rp_model_" + key
            right = "rp_model_" + key[:-2] + "_R"
            if hasattr(scene, left) and hasattr(scene, right):
                setattr(scene, right, getattr(scene, left))
                pairs += 1
        store({"ok": True, "pairs": pairs})
        self.report({'INFO'}, f"{pairs} 对左右滑条已同步")
        return {'FINISHED'}


CLASSES = (RP_OT_face_reset, RP_OT_face_mirror)
