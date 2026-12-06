# -*- coding: utf-8 -*-
"""ops/rig_twist.py —— 加扭转骨（上臂 / 大腿各一根，非标准导出骨）。

作用：肘、膝极端弯曲或前臂旋前时，中间段不再"拧成麻花"，体积不塌。

做法：
1. 在上臂/大腿上各建一根同轴的 `TWIST_upperarm.L/R`、`TWIST_thigh.L/R`（deform=True）；
2. 约束：Copy Rotation ← 子骨（前臂/小腿），影响 0.5，局部空间 → 子骨转多少，扭转骨跟一半；
3. 权重：把父骨在"肢体下段"的权重对半分给扭转骨（和仍是 1.0），上段保持不动；
4. 名字带 `TWIST_` 前缀，**不计入 65 骨标准审计**（辅助骨）。
"""

import bpy
from mathutils import Vector

from .base import store
from .ik_controls import find_role

TWIST = "TWIST_"
PAIRS = (("upperarm", "forearm", "upperarm"),
         ("upleg", "leg", "thigh"))


def _pick_armature(armature_name=None):
    """优先用当前激活骨架，其次场景里第一根。"""
    if armature_name:
        return bpy.data.objects.get(armature_name)
    act = bpy.context.view_layer.objects.active
    if act is not None and act.type == 'ARMATURE':
        return act
    sel = [o for o in bpy.context.selected_objects if o.type == 'ARMATURE']
    if sel:
        return sel[0]
    return next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)


def _skinned(arm):
    return [o for o in bpy.data.objects
            if o.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == arm
                                        for m in o.modifiers)]


def add_twist(armature_name=None, split=0.5, influence=0.5, clear=True):
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    meshes = _skinned(arm)
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    made, bound = [], []
    # 1) 建骨
    for parent_role, child_role, label in PAIRS:
        for side in ("L", "R"):
            parent = find_role(arm, parent_role, side)
            child = find_role(arm, child_role, side)
            if not parent or not child:
                continue
            name = f"{TWIST}{label}.{side}"
            if clear and name in arm.data.bones:
                # 先把旧扭转骨的权重并回父骨（否则反复执行会把权重越切越碎）
                for mo in meshes:
                    vg_tw = mo.vertex_groups.get(name)
                    vg_pa = mo.vertex_groups.get(parent)
                    if vg_tw is not None and vg_pa is not None:
                        moved = [(v.index, g.weight) for v in mo.data.vertices
                                 for g in v.groups if g.group == vg_tw.index]
                        for i, w in moved:
                            cur = 0.0
                            for g in mo.data.vertices[i].groups:
                                if g.group == vg_pa.index:
                                    cur = g.weight
                                    break
                            vg_pa.add([i], min(1.0, cur + w), 'REPLACE')
                    if vg_tw is not None:
                        mo.vertex_groups.remove(vg_tw)
                pb_old = arm.pose.bones.get(name)
                if pb_old:
                    for c in list(pb_old.constraints):
                        pb_old.constraints.remove(c)
                with bpy.context.temp_override(**_ctx(arm)):
                    bpy.ops.object.mode_set(mode='EDIT')
                    arm.data.edit_bones.remove(arm.data.edit_bones[name])
                    bpy.ops.object.mode_set(mode='OBJECT')
            for o in bpy.context.view_layer.objects:
                o.select_set(False)
            arm.select_set(True)
            bpy.context.view_layer.objects.active = arm
            bpy.ops.object.mode_set(mode='EDIT')
            eb = arm.data.edit_bones
            src = eb[parent]
            b = eb.get(name) or eb.new(name)
            # 与父骨**完全重合**（同 head/tail/roll）→ 静止时形变为 0，权重对半分也不走形
            b.head = Vector(src.head)
            b.tail = Vector(src.tail)
            b.roll = src.roll
            b.use_deform = True
            b.use_connect = False
            b.parent = src
            bpy.ops.object.mode_set(mode='OBJECT')
            made.append(name)
            # 3) 分解权重
            if split > 0:
                for mo in meshes:
                    vg_src = mo.vertex_groups.get(parent)
                    if vg_src is None:
                        continue
                    vg_tw = mo.vertex_groups.get(name) or mo.vertex_groups.new(name=name)
                    head = Vector(arm.data.bones[parent].head_local)
                    tail = Vector(arm.data.bones[parent].tail_local)
                    axis = (tail - head)
                    L = axis.length or 1.0
                    d = axis.normalized()
                    picked = []
                    for v in mo.data.vertices:
                        t = (v.co - head).dot(d) / L
                        if t < 0.45:
                            continue
                        w = 0.0
                        for g in v.groups:
                            if g.group == vg_src.index:
                                w = g.weight
                                break
                        if w > 0.001:
                            picked.append((v.index, w, t))
                    if not picked:
                        continue
                    for idx, w, t in picked:
                        # 越靠末端，分给扭转骨越多
                        k = min(1.0, (t - 0.45) / 0.55) * split
                        vg_tw.add([idx], w * k, 'REPLACE')
                        vg_src.add([idx], w * (1.0 - k), 'REPLACE')
            # 2) 约束
            pb = arm.pose.bones.get(name)
            if pb is not None:
                for c in list(pb.constraints):
                    pb.constraints.remove(c)
                con = pb.constraints.new('COPY_ROTATION')
                con.name = "RP_twist"
                con.target = arm
                con.subtarget = child
                con.influence = influence
                con.target_space = 'LOCAL'
                con.owner_space = 'LOCAL'
                bound.append(f"{name} ← {child} ×{influence}")
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    return {"ok": True, "armature": arm.name, "bones": made, "constraints": bound}


class _ctx:
    def __init__(self, arm):
        self.arm = arm

    def __enter__(self):
        return {}

    def __exit__(self, *a):
        return False


def _ctx(arm):
    return {"active_object": arm, "selected_objects": [arm],
            "object": arm, "selected_editable_objects": [arm]}


class RP_OT_rig_twist(bpy.types.Operator):
    bl_idname = "rp.rig_twist"
    bl_label = "加扭转骨"
    bl_description = "为上臂与大腿各加一根扭转骨（对半承接父骨权重，随前臂/小腿转一半），防止极端姿势体积塌陷"
    bl_options = {'REGISTER', 'UNDO'}

    influence: bpy.props.FloatProperty(name="跟随比例", default=0.5, min=0.0, max=1.0)
    split: bpy.props.FloatProperty(name="权重占比", default=0.5, min=0.0, max=1.0)

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = add_twist(act.name if act and act.type == 'ARMATURE' else None,
                        self.split, self.influence)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"扭转骨 {len(rep['bones'])} 根，约束 {len(rep['constraints'])} 条")
        return {'FINISHED'}


CLASSES = (RP_OT_rig_twist,)
