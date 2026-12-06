# -*- coding: utf-8 -*-
"""ops/white_model.py —— 一键白模清理（SOP 第 2 条红线）。

与文档版本的差异（都是踩过的坑）：
    * 文档按名字关键字删对象（hair/lash/eyeball…）会误删 MPFB 的面部部件，
      这里改为**只删 MPFB 的辅助几何体**（mpfb.delete_helpers）+ 明确命名的碎片；
    * MPFB 的形态键烘焙用 bake_shape_keys，但内置人体没有 helpers 时该算子会报错，
      因此用 try/except 保护，并把每一步的结果记进返回值，便于 AI 复述。
"""

import bpy

from ..pipeline import blender_pipeline_tools as t
from .base import store

WHITE = (0.933, 0.933, 0.933, 1.0)
FRAGMENT_KEYS = ("helper", "jointcube", "_cube", "proxymesh")


class RP_OT_clean_white_model(bpy.types.Operator):
    bl_idname = "rp.clean_white_model"
    bl_label = "一键白模清理"
    bl_description = "删辅助几何体 → 清材质槽 → 建哑光白材质(#EEEEEE/粗糙0.85/金属0) → 多次 Purge"
    bl_options = {'REGISTER', 'UNDO'}

    bake_shape_keys: bpy.props.BoolProperty(name="烘焙形态键", default=False,
                                            description="烘焙后不可回退，确认后再勾")
    keep_eye_parts: bpy.props.BoolProperty(name="保留眼睛部件", default=True)

    @classmethod
    def poll(cls, context):
        """只要有网格就能点（以前要求活动对象是网格，选着骨架时按钮等于失效）。"""
        if getattr(context, "active_object", None) is not None and \
                context.active_object.type == 'MESH':
            return True
        return any(o.type == 'MESH' for o in context.scene.objects)

    def execute(self, context):
        ob = getattr(context, "active_object", None)
        if ob is None or ob.type != 'MESH':
            ob = t._pick(None, 'MESH')          # 退回到"场景里的第一个网格"
        if ob is None:
            self.report({'ERROR'}, "场景里没有网格")
            return {'CANCELLED'}
        bpy.context.view_layer.objects.active = ob
        steps = {}

        # ① MPFB 辅助几何体
        try:
            bpy.ops.mpfb.delete_helpers()
            steps["mpfb_delete_helpers"] = "ok"
        except Exception as exc:
            steps["mpfb_delete_helpers"] = f"跳过（{type(exc).__name__}）"

        # ② 明确的碎片对象（保守关键字，避免误删眼球/耳朵）
        killed = []
        for o in list(bpy.data.objects):
            if o.type != 'MESH' or o == ob:
                continue
            name = o.name.lower()
            if any(k in name for k in FRAGMENT_KEYS):
                killed.append(o.name)
                bpy.data.objects.remove(o, do_unlink=True)
        steps["removed_fragments"] = killed

        # ③ 形态键（可选）
        if self.bake_shape_keys:
            try:
                bpy.ops.mpfb.bake_shape_keys()
                steps["bake_shape_keys"] = "ok"
            except Exception as exc:
                steps["bake_shape_keys"] = f"未执行（{type(exc).__name__}）"

        # ④ 材质：清空 → 新建唯一哑光白
        ob.data.materials.clear()
        mat = bpy.data.materials.get("mat_body_white") or bpy.data.materials.new("mat_body_white")
        mat.use_nodes = True
        bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf:
            bsdf.inputs["Base Color"].default_value = WHITE
            bsdf.inputs["Roughness"].default_value = 0.85
            bsdf.inputs["Metallic"].default_value = 0.0
        mat.diffuse_color = WHITE            # Solid 视图用的是这个
        mat.roughness = 0.85
        mat.metallic = 0.0
        ob.data.materials.append(mat)
        for slot in ob.material_slots:       # 多槽时全部指向白色
            slot.material = mat
        ob.color = WHITE                     # 对象色兜底
        steps["material_slots"] = len(ob.data.materials)

        # ⑤ 多次 Purge（单次清不净程序化皮肤节点）
        purged = 0
        for _ in range(3):
            try:
                bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True,
                                               do_recursive=True)
                purged += 1
            except Exception:
                break
        steps["purge_rounds"] = purged

        mats = [s.material.name if s.material else None for s in ob.material_slots]
        store({"ok": True, "object": ob.name, "verts": len(ob.data.vertices),
               "materials": mats, "diffuse": [round(c, 3) for c in mat.diffuse_color], **steps})
        self.report({'INFO'}, f"白模清理完成：{ob.name}")
        return {'FINISHED'}


CLASSES = (RP_OT_clean_white_model,)
