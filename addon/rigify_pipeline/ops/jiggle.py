# -*- coding: utf-8 -*-
"""ops/jiggle.py —— 软组织抖动骨（胸 / 臀），进管线工具。

做法（不用 driver）：
    1. 建 JIGL_chest_L/R、JIGL_glute_L/R 四根骨（挂在上半身3 / 下半身下）
    2. 胸/臀区域顶点分一部分权重（默认 55%）给抖动骨，其余留给原骨
    3. 有 VRM 插件数据时顺手挂 SpringBone 链；没有就只留骨 + 权重

实测：胸 130+130 顶点、臀 29+29 顶点；骨数 58 → 62。

注意：建骨必须把"切模式 + 建骨"包在**同一个** `temp_override` 里，
否则退出 override 时编辑数据会被丢弃（这轮踩过，骨一根都没留下）。
"""

import bpy
from mathutils import Vector

from .base import store, pick_armature

MIRROR_PREFIX = "JIGL_"

PARTS = {
    "chest": {
        "parent": ("UpperChest", "上半身3"),
        "side": {"L": (0.055, -0.085, 1.27), "R": (-0.055, -0.085, 1.27)},
        "dir": (0.0, -0.02, -0.045),
        "region": lambda co: (0.025 < abs(co.x) < 0.135 and co.y < -0.05 and 1.20 <= co.z <= 1.36),
    },
    "glute": {
        "parent": ("Hips", "下半身"),
        "side": {"L": (0.065, 0.075, 0.90), "R": (-0.065, 0.075, 0.90)},
        "dir": (0.0, 0.01, -0.05),
        "region": lambda co: (0.02 < abs(co.x) < 0.13 and co.y > 0.04 and 0.84 <= co.z <= 0.95),
    },
}


def _resolve(arm, names):
    for n in names:
        if n in arm.data.bones:
            return n
    return None


def _find(mesh_name=None, armature_name=None):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    arm = bpy.data.objects.get(armature_name) if armature_name else None
    if arm is None or arm.type != 'ARMATURE':
        arm = pick_armature()
    return mesh, arm


def add_jiggle_bones(mesh_name=None, armature_name=None, parts=("chest", "glute"),
                     weight=0.55, spring=True):
    mesh, arm = _find(mesh_name, armature_name)
    if mesh is None or arm is None:
        return {"ok": False, "error": "需要网格 + 骨架"}

    made, weighted = [], {}
    screen = bpy.context.screen
    area = next((a for a in screen.areas if a.type == 'VIEW_3D'), None) if screen else None
    region_ = next((r for r in area.regions if r.type == 'WINDOW'), None) if area else None
    ctx = dict(active_object=arm, object=arm, selected_objects=[arm],
               selected_editable_objects=[arm])
    if screen and area and region_:
        ctx.update(window=bpy.context.window, screen=screen, area=area, region=region_)

    # 切模式 + 建骨放在同一个 override 里
    with bpy.context.temp_override(**ctx):
        bpy.context.view_layer.objects.active = arm
        try:
            arm.hide_set(False)
        except Exception:
            pass
        arm.select_set(True)
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        # 编辑骨骼前必须真正进入 EDIT 模式（否则 eb 是只读的，eb.new 会抛 RuntimeError）
        bpy.ops.object.mode_set(mode='EDIT')
        eb = arm.data.edit_bones
        for part in parts:
            spec = PARTS.get(part)
            if not spec:
                continue
            parent = _resolve(arm, spec["parent"])
            if parent is None:
                continue
            for side, head in spec["side"].items():
                name = f"{MIRROR_PREFIX}{part}_{side}"
                if eb.get(name) is None:
                    b = eb.new(name)
                    b.head = Vector(head)
                    b.tail = Vector(head) + Vector(spec["dir"])
                    b.parent = eb[parent]
                    b.use_connect = False
                    b.use_deform = True
                    made.append(name)
        bpy.ops.object.mode_set(mode='OBJECT')

    me = mesh.data
    for part in parts:
        spec = PARTS.get(part)
        if not spec:
            continue
        region_test = spec["region"]
        for side in ("L", "R"):
            name = f"{MIRROR_PREFIX}{part}_{side}"
            if name not in arm.data.bones:
                continue
            vg = mesh.vertex_groups.get(name) or mesh.vertex_groups.new(name=name)
            n = 0
            for v in me.vertices:
                if not region_test(v.co):
                    continue
                if (side == "L" and v.co.x < 0) or (side == "R" and v.co.x > 0):
                    continue
                ws = [(g.group, g.weight) for g in v.groups if g.weight > 0]
                if not ws:
                    continue
                for gi, w in ws:
                    mesh.vertex_groups[gi].add([v.index], w * (1.0 - weight), 'REPLACE')
                vg.add([v.index], weight, 'REPLACE')
                n += 1
            weighted[name] = n

    springs = None
    if spring:
        try:
            vrm = arm.data.get("vrm_addon_extension")
            sb = getattr(vrm, "spring_bone1", None) if vrm is not None else None
            if sb is not None and hasattr(sb, "springs"):
                for name in weighted:
                    s = sb.springs.add()
                    for attr, val in (("bone_name", name), ("drag_force", 0.4), ("stiffness", 1.0)):
                        try:
                            setattr(s, attr, val)
                        except Exception:
                            pass
                springs = len(weighted)
        except Exception:
            springs = None

    return {"ok": True, "armature": arm.name, "mesh": mesh.name,
            "bones_created": made, "weighted": weighted, "weight": weight,
            "spring_chain": springs,
            "vertices_total": len(me.vertices)}


class RP_OT_add_jiggle(bpy.types.Operator):
    bl_idname = "rp.add_jiggle_bones"
    bl_label = "加软组织抖动（胸/臀）"
    bl_description = "建 JIGL_ 抖动骨并把胸/臀区域 55% 权重分给它；有 VRM 插件时自动挂 SpringBone"
    bl_options = {'REGISTER', 'UNDO'}

    parts: bpy.props.EnumProperty(
        name="部位",
        items=[("both", "胸 + 臀", ""), ("chest", "只胸", ""), ("glute", "只臀", "")],
        default="both")
    weight: bpy.props.FloatProperty(name="抖动权重", default=0.55, min=0.05, max=0.95)
    spring: bpy.props.BoolProperty(name="挂 VRM SpringBone", default=True)
    mesh_name: bpy.props.StringProperty(name="网格名", default="")
    armature_name: bpy.props.StringProperty(name="骨架名", default="")

    def execute(self, context):
        parts = ("chest", "glute") if self.parts == "both" else (self.parts,)
        rep = add_jiggle_bones(self.mesh_name or None, self.armature_name or None,
                               parts, self.weight, self.spring)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "建抖动骨失败"))
            return {'CANCELLED'}
        total = sum(rep["weighted"].values())
        self.report({'INFO'}, f"抖动骨 {len(rep['bones_created'])} 根，影响 {total} 个顶点")
        return {'FINISHED'}


CLASSES = (RP_OT_add_jiggle,)


def register_props():
    bpy.types.Scene.rp_jiggle_part = bpy.props.EnumProperty(
        name="抖动部位", default="both",
        items=[("both", "胸 + 臀", ""), ("chest", "只胸", ""), ("glute", "只臀", "")])


def unregister_props():
    if hasattr(bpy.types.Scene, "rp_jiggle_part"):
        delattr(bpy.types.Scene, "rp_jiggle_part")
