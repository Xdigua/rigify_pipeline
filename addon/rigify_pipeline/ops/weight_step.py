# -*- coding: utf-8 -*-
"""ops/weight_step.py —— 权重单步（11 个已合并成 1 个算子）。

为什么合并：这 11 步全都在 `rp.quick_fix_weights` 的链里跑过一遍，
之前每步一个算子（prune / nail / thumb / hip_balance / spine_cyl / torso_smooth /
bands / hip_box / creases / mirror / normalize）只是给排查用，
面板上是 10 个按钮、dispatch 里是 11 个工具名，实际没人会单独点。

现在一个算子 + 一个枚举，实现仍然散在各模块（这里只做转调）。
"""

import bpy

from .base import execute, store

# step -> (中文名, 实现函数路径, 该步专属参数说明)
STEPS = (
    ("prune", "削肢体越界权重", "region:prune_limb_weights"),
    ("nail", "指甲/指尖改挂末节骨", "region:fix_nail_weights"),
    ("thumb", "拇指尖清手骨", "region:clean_thumb_tip"),
    ("hip_balance", "胯部权重平衡 0.5/0.5", "region:balance_hip_weights"),
    ("spine_cyl", "躯干权重圆柱化", "spine:cylindrical_spine_weights"),
    ("torso_smooth", "躯干权重平滑", "smooth:smooth_weights"),
    ("bands", "关节带权重渐变", "jointfix:blend_all_joints"),
    ("hip_box", "胯部盒子平滑", "smooth:smooth_hip_crease"),
    ("creases", "膝肘过渡平滑", "smooth:smooth_creases"),
    ("mirror", "权重左右镜像", "symmetry:symmetrize_weights"),
    ("normalize", "权重归一化", "core:normalize_vertex_weights"),
)


def _resolve(step):
    """按 step 取实现函数（延迟 import：避免 ops 包内循环）。"""
    for key, _label, path in STEPS:
        if key != step:
            continue
        mod, fn = path.split(":")
        if mod == "core":
            from ..pipeline import blender_pipeline_tools as t
            return getattr(t, "normalize_vertex_weights")
        if mod == "smooth" and fn == "smooth_creases":
            from ..pipeline import blender_pipeline_tools as t
            return t.smooth_creases
        import importlib
        m = importlib.import_module(f"rigify_pipeline.ops.{mod}")
        return getattr(m, fn)
    raise KeyError(f"未知 step: {step}")


def run_step(step, mesh_name=None, dry_run=False, **kw):
    """跑单步；normalize 支持 dry_run（预览），其余步骤干跑就是只统计。"""
    from ..pipeline import blender_pipeline_tools as t
    if step == "normalize":
        return t.normalize_vertex_weights(mesh_name, limit=not dry_run,
                                          normalize=not dry_run, clean=not dry_run)
    if dry_run:
        rep = t.audit_weights(mesh_name, quiet=True)
        return {"ok": True, "dry_run": True, "dry_run_hint": "该步没有独立的干跑，这里只回体检数字",
                "audit": rep}
    fn = _resolve(step)
    try:
        return fn(mesh_name, **kw)
    except TypeError:
        return fn(mesh_name)


class RP_OT_weight_step(bpy.types.Operator):
    bl_idname = "rp.weight_step"
    bl_label = "权重单步"
    bl_description = ("跑权重链里的任意一步（排查/微调用）：削越界、指甲、拇指、胯平衡、"
                      "圆柱化、躯干平滑、关节带、胯盒子、膝肘平滑、镜像、归一化")
    bl_options = {'REGISTER', 'UNDO'}

    step: bpy.props.EnumProperty(
        name="步骤",
        items=[(k, label, path) for k, label, path in STEPS],
        default="normalize")
    mesh_name: bpy.props.StringProperty(name="网格名（留空取当前）", default="")
    dry_run: bpy.props.BoolProperty(name="只预览（不写）", default=False)

    def execute(self, context):
        try:
            rep = run_step(self.step, self.mesh_name or None, self.dry_run)
        except Exception as exc:
            self.report({'ERROR'}, f"{self.step} 失败：{type(exc).__name__}: {exc}")
            return {'CANCELLED'}
        store(dict(rep if isinstance(rep, dict) else {"value": rep}, step=self.step))
        self.report({'INFO'}, f"权重单步 {self.step} 完成")
        return {'FINISHED'}


def register_props():
    bpy.types.Scene.rp_weight_step = bpy.props.EnumProperty(
        name="权重步骤",
        items=[(k, label, path) for k, label, path in STEPS],
        default="normalize")


CLASSES = (RP_OT_weight_step,)
