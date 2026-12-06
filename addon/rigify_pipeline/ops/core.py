# -*- coding: utf-8 -*-
"""ops/core.py —— 只读体检 / 权重 / 姿态 / 快照类算子。"""

import os

import bpy

from ..pipeline import blender_pipeline_tools as t
from .base import execute, store


def _fix_preview(obj=None, max_influences=4, threshold=0.001):
    """fix_weights 的只读预览：只统计"会被改动多少"，不动任何数据。"""
    ob = t._pick(obj, 'MESH')
    if ob is None:
        return {"ok": False, "error": "没找到网格"}
    arm = t._pick(None, 'ARMATURE')
    bones = {b.name for b in arm.data.bones if b.use_deform} if arm else set()
    over = unnorm = tiny = 0
    for v in ob.data.vertices:
        ws = [g.weight for g in v.groups
              if ob.vertex_groups[g.group].name in bones and g.weight > 0]
        if len(ws) > max_influences:
            over += 1
        if ws and abs(sum(ws) - 1.0) > 1e-3:
            unnorm += 1
        if any(w < threshold for w in ws):
            tiny += 1
    return {"ok": True, "dry_run": True, "mesh": ob.name,
            "verts": len(ob.data.vertices),
            "would_limit": over, "would_normalize": unnorm, "would_clean": tiny,
            "note": "预览：实际修复请用 dry_run=False（会用 BONE_DEFORM，不动 MPFB 遮罩组）"}


class RP_OT_inspect_scene(bpy.types.Operator):
    bl_idname = "rp.inspect_scene"
    bl_label = "场景体检"
    bl_description = "只读：统计场景里的网格/骨架/三角面/贴图缺失/骨骼与权重概况"
    bl_options = {'REGISTER'}

    def execute(self, context):
        return execute(self, t.inspect_scene, "场景体检")


class RP_OT_audit_weights(bpy.types.Operator):
    bl_idname = "rp.audit_weights"
    bl_label = "权重体检"
    bl_description = "只读：零权重顶点、权重和≠1、影响骨>4、非骨骼组、空变形骨"
    bl_options = {'REGISTER'}

    def execute(self, context):
        return execute(self, t.audit_weights, "权重体检")


class RP_OT_check_deform(bpy.types.Operator):
    bl_idname = "rp.check_deform"
    bl_label = "形变体检（一个入口）"
    bl_description = ("三合一只读：static=零权重/和≠1/影响骨>4；"
                      "pose=六组极限姿态边长拉伸；anim=沿动画跨帧扫热点")
    bl_options = {'REGISTER'}

    mode: bpy.props.EnumProperty(
        name="检查方式",
        items=[('static', "静态权重", "零权重顶点、权重和≠1、影响骨>4、非骨骼组"),
               ('pose', "极限姿态", "六组极限姿态下的边长拉伸（>1.45 判失败）"),
               ('anim', "动画扫帧", "沿现有动画跨帧扫边长拉伸，定位热点顶点")],
        default='static')
    step: bpy.props.IntProperty(name="采样步长（帧）", default=2, min=1, max=10)
    top: bpy.props.IntProperty(name="列出前 N 个", default=8, min=1, max=30)

    def execute(self, context):
        if self.mode == 'pose':
            return execute(self, t.stress_pose, "压力测试")
        if self.mode == 'anim':
            scene = context.scene
            frames = list(range(scene.frame_start, scene.frame_end + 1, self.step)) or [1]
            return execute(self, t.weight_hotspots, "形变热点", frames=frames, top=self.top)
        return execute(self, t.audit_weights, "权重体检")


class RP_OT_weight_hotspots(bpy.types.Operator):
    bl_idname = "rp.weight_hotspots"
    bl_label = "形变热点定位"
    bl_description = "只读：沿现有动画跨帧扫边长拉伸，列出最糟顶点坐标 + 主导顶点组（给手刷权重定位）"
    bl_options = {'REGISTER'}

    step: bpy.props.IntProperty(name="采样步长（帧）", default=2, min=1, max=10)
    top: bpy.props.IntProperty(name="列出前 N 个", default=8, min=1, max=30)

    def execute(self, context):
        scene = context.scene
        frames = list(range(scene.frame_start, scene.frame_end + 1, self.step)) or [1]
        return execute(self, t.weight_hotspots, "形变热点", frames=frames, top=self.top)


class RP_OT_stress_pose(bpy.types.Operator):
    bl_idname = "rp.stress_pose"
    bl_label = "极限姿态压力测试"
    bl_description = "只读（会临时摆姿并还原）：六组极限姿态下的边长拉伸上限，>1.45 判失败"
    bl_options = {'REGISTER'}

    def execute(self, context):
        return execute(self, t.stress_pose, "压力测试")


class RP_OT_pack_and_clean(bpy.types.Operator):
    bl_idname = "rp.pack_and_clean"
    bl_label = "打包贴图并清理"
    bl_description = "pack_all + 孤立数据清理；导出前跑一次，避免丢图"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        return execute(self, t.pack_and_clean, "打包清理")


class RP_OT_audit_actions(bpy.types.Operator):
    bl_idname = "rp.audit_actions"
    bl_label = "动作清单体检"
    bl_description = "只读：动作命名、帧范围、循环接缝、NLA 归档情况"
    bl_options = {'REGISTER'}

    def execute(self, context):
        return execute(self, t.audit_actions, "动作体检")


CLASSES = (RP_OT_inspect_scene, RP_OT_audit_weights, RP_OT_check_deform,
           RP_OT_weight_hotspots, RP_OT_stress_pose, RP_OT_pack_and_clean,
           RP_OT_audit_actions)


# ---------------------------------------------------------------------------
# 面板「形变体检」的模式选项
# ---------------------------------------------------------------------------
CHECK_ITEMS = [("static", "静态权重", "零权重 / 权重和≠1 / 影响骨>4"),
               ("pose", "极限姿态", "六组极限姿态边长拉伸（>1.45 失败）"),
               ("anim", "动画扫帧", "沿现有动画跨帧扫热点")]


def register_props():
    bpy.types.Scene.rp_check_mode = bpy.props.EnumProperty(
        name="检查方式", items=CHECK_ITEMS, default="static")


def unregister_props():
    if hasattr(bpy.types.Scene, "rp_check_mode"):
        del bpy.types.Scene.rp_check_mode
