# -*- coding: utf-8 -*-
"""ops/viewtools.py —— 视口辅助：分层显示骨 / 热点球标记。

为什么需要：
    一具骨架里有两层骨（58 变形 + 16 控制），叠在一起看着像"两副骨架"；
    摆姿势时想只看控制杆，刷权重时想只看变形骨。手动去 Bone Collections 翻很烦。

两个算子：
    rp.focus_bones(show="controls"|"deform"|"both")   一键切显隐 + 前置显示
    rp.mark_hotspots(action="create"|"clear")         把 weights_hotspots.csv 的顶点标成红球
"""

import csv
import os

import bpy

from .base import store

CTRL_PREFIX = ("MCTRL_", "JIGL_", "CTRL_", "IK_", "FK_")
HOTSPOT_PREFIX = "HOTSPOT_"
DEFAULT_CSV = r"E:\DH_Plugin\docs\checks\weights_hotspots.csv"


def _arm(armature_name=None):
    arm = bpy.data.objects.get(armature_name) if armature_name else bpy.context.view_layer.objects.active
    if arm is None or arm.type != 'ARMATURE':
        arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    return arm


def _coll(arm, name):
    for c in arm.data.collections:
        if c.name == name:
            return c
    return arm.data.collections.new(name)


def focus_bones(armature_name=None, show="controls"):
    """show=controls 只显示控制骨；deform 只显示变形骨；both 全显。"""
    arm = _arm(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}

    ctrl = _coll(arm, "控制骨")
    deform = _coll(arm, "变形骨")
    for b in arm.data.bones:
        for c in arm.data.collections:
            if b.name in c.bones:
                try:
                    c.unassign(b)
                except Exception:
                    pass
        (ctrl if b.name.startswith(CTRL_PREFIX) else deform).assign(b)

    hidden_ctrl = hidden_deform = 0
    for b in arm.data.bones:
        is_ctrl = b.name.startswith(CTRL_PREFIX)
        if show == "controls":
            b.hide = not is_ctrl
        elif show == "deform":
            b.hide = is_ctrl
        else:
            b.hide = False
        if b.hide:
            if is_ctrl:
                hidden_ctrl += 1
            else:
                hidden_deform += 1

    try:
        arm.show_in_front = True
    except Exception:
        pass

    return {"ok": True, "armature": arm.name, "show": show,
            "controls": len(ctrl.bones), "deform": len(deform.bones),
            "hidden_controls": hidden_ctrl, "hidden_deform": hidden_deform}


def mark_hotspots(action="create", csv_path=None, radius=0.006, mesh_name=None):
    """create：按 CSV 建红球（名字带顶点号）；clear：删掉所有 HOTSPOT_*。"""
    if action == "clear":
        n = 0
        for o in list(bpy.data.objects):
            if o.name.startswith(HOTSPOT_PREFIX):
                bpy.data.objects.remove(o, do_unlink=True)
                n += 1
        return {"ok": True, "removed": n}

    path = csv_path or DEFAULT_CSV
    if not os.path.exists(path):
        return {"ok": False, "error": f"找不到热点表：{path}"}

    mesh = bpy.data.objects.get(mesh_name) if mesh_name else next(
        (o for o in bpy.context.scene.objects if o.type == 'MESH' and o.name != "HOTSPOT"), None)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    if mesh.name.startswith(HOTSPOT_PREFIX):
        mesh = next((o for o in bpy.context.scene.objects
                     if o.type == 'MESH' and not o.name.startswith(HOTSPOT_PREFIX)), None)

    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    mat = bpy.data.materials.get("hotspot_mat")
    if mat is None:
        mat = bpy.data.materials.new("hotspot_mat")
        mat.use_nodes = True
        bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (1.0, 0.05, 0.05, 1.0)
            if "Emission Color" in bsdf.inputs:
                bsdf.inputs["Emission Color"].default_value = (1.0, 0.1, 0.1, 1.0)
                bsdf.inputs["Emission Strength"].default_value = 2.5

    made, seen = [], set()
    for r in rows:
        try:
            vi = int(r["vertex"])
        except Exception:
            continue
        if vi in seen or vi >= len(mesh.data.vertices):
            continue
        seen.add(vi)
        co = mesh.matrix_world @ mesh.data.vertices[vi].co
        bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, location=co)
        ob = bpy.context.view_layer.objects.active   # dispatch 里没有 context.active_object
        ob.name = f"{HOTSPOT_PREFIX}{r.get('bone', '?')}_{vi}"
        ob.data.materials.append(mat)
        made.append(ob.name)

    return {"ok": True, "created": len(made), "objects": made, "csv": path}


class RP_OT_focus_bones(bpy.types.Operator):
    bl_idname = "rp.focus_bones"
    bl_label = "只显示控制骨 / 变形骨"
    bl_description = "一键切换显示层：摆姿势看控制杆、刷权重看变形骨；顺手开启骨架前置显示"
    bl_options = {'REGISTER', 'UNDO'}

    show: bpy.props.EnumProperty(
        name="显示",
        items=[("controls", "只看控制骨", ""), ("deform", "只看变形骨", ""), ("both", "全显示", "")],
        default="controls")
    armature_name: bpy.props.StringProperty(name="骨架名", default="")

    def execute(self, context):
        rep = focus_bones(self.armature_name or None, self.show)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "切换失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"显示={self.show}（控制 {rep['controls']} / 变形 {rep['deform']}）")
        return {'FINISHED'}


class RP_OT_mark_hotspots(bpy.types.Operator):
    bl_idname = "rp.mark_hotspots"
    bl_label = "标出权重热点"
    bl_description = "按 docs/checks/weights_hotspots.csv 在对应顶点建红球（名字带顶点号），便于手刷"
    bl_options = {'REGISTER', 'UNDO'}

    action: bpy.props.EnumProperty(name="操作", items=[("create", "建红球", ""), ("clear", "清除红球", "")],
                                   default="create")
    csv_path: bpy.props.StringProperty(name="热点表", default="")
    mesh_name: bpy.props.StringProperty(name="网格名", default="")

    def execute(self, context):
        rep = mark_hotspots(self.action, self.csv_path or None, mesh_name=self.mesh_name or None)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "标记失败"))
            return {'CANCELLED'}
        n = rep.get("created", rep.get("removed", 0))
        self.report({'INFO'}, f"热点球 {n} 个（{self.action}）")
        return {'FINISHED'}


CLASSES = (RP_OT_focus_bones, RP_OT_mark_hotspots)


# ---------------------------------------------------------------------------
# 面板「显示」改成下拉选项（不再用两个按钮）
# ---------------------------------------------------------------------------
VIEW_ITEMS = [("controls", "只看控制骨", "只显示 FK_/CTRL_/IK_ 等控制骨"),
              ("deform", "只看变形骨", "只显示驱动网格的变形骨"),
              ("both", "全部显示", "控制骨和变形骨都显示")]


def _update_view(self, context):
    try:
        focus_bones(None, self.rp_bone_view)
    except Exception:
        pass


def register_props():
    bpy.types.Scene.rp_bone_view = bpy.props.EnumProperty(
        name="显示", items=VIEW_ITEMS, default="controls",
        description="控制骨 / 变形骨显示切换（选完立即生效）", update=_update_view)


def unregister_props():
    if hasattr(bpy.types.Scene, "rp_bone_view"):
        del bpy.types.Scene.rp_bone_view
