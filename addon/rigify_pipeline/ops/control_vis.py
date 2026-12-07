# -*- coding: utf-8 -*-
"""ops/control_vis.py —— 控制层显隐（手柄骨 + X-Ray + widget 集合）。"""
import bpy

from .base import store, pick_armature

WGT_PREFIX = "WGT_"
CTRL_PREFIXES = ("CTRL_", "IK_", "POLE_", "FK_")


def widgets_collection(create=True):
    col = bpy.data.collections.get("RP_手柄模型")
    if col is None and create:
        col = bpy.data.collections.new("RP_手柄模型")
        bpy.context.scene.collection.children.link(col)
        col.hide_viewport = True
        col.hide_render = True
    return col


def gather_widgets():
    col = widgets_collection()
    moved = []
    for o in bpy.data.objects:
        if not o.name.startswith(WGT_PREFIX):
            continue
        if col not in o.users_collection:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            col.objects.link(o)
            moved.append(o.name)
        o.hide_viewport = False       # 集合隐藏即可，对象本身保持可用
        o.hide_render = True
    col.hide_viewport = True
    return moved


def set_controls_visible(mode="toggle", armature_name=None, xray=None):
    arm = pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    mode = (mode or "toggle").lower()
    bones = [b for b in arm.data.bones if b.name.startswith(CTRL_PREFIXES)]
    if not bones:
        return {"ok": False, "error": "这根骨架没有控制骨",
                "hint": "先 骨架 ▸ 建 IK 骨架 / 建 FK 骨架"}
    # 真正决定绘制的：骨骼集合可见性（4.0+ 起 bone.hide 不再管绘制）
    ctrl_names = {b.name for b in bones}
    cols = []
    try:
        for col in arm.data.collections_all:
            names = {b.name for b in col.bones}
            if names and len(names & ctrl_names) >= max(1, len(names) // 2):
                cols.append(col)
    except Exception:
        cols = []

    if mode == "show":
        show = True
    elif mode == "hide":
        show = False
    else:
        show = not (cols and all(not c.is_visible for c in cols))
    for c in cols:
        c.is_visible = show
    for b in bones:
        b.hide = not show
    if xray is not None:
        arm.show_in_front = bool(xray)
    moved = gather_widgets()
    return {"ok": True, "armature": arm.name, "visible": show, "bones": len(bones),
            "collections": [c.name for c in cols], "widgets_moved": moved,
            "xray": arm.show_in_front,
            "summary": ("已显示" if show else "已隐藏") + f" {len(bones)} 根控制骨手柄"
                       + ("，X-Ray 开" if arm.show_in_front else "")}


class RP_OT_control_visible(bpy.types.Operator):
    bl_idname = "rp.control_visible"
    bl_label = "显示/隐藏控制手柄"
    bl_description = "一键显隐 IK/FK 控制骨（含自定义形状手柄），并可开 X-Ray"
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(name="模式", items=[
        ("toggle", "切换", ""), ("show", "显示", ""), ("hide", "隐藏", "")], default="toggle")
    xray: bpy.props.BoolProperty(name="X-Ray", default=False)
    set_xray: bpy.props.BoolProperty(name="同时设置 X-Ray", default=False)

    def execute(self, context):
        rep = set_controls_visible(self.mode, None, self.xray if self.set_xray else None)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_control_visible,)
