# -*- coding: utf-8 -*-
"""ops/material.py —— 按区域拆材质（VRM / PMX 都需要"不是白模"）。

MPFB 的人体网格**没有材质槽**，AM 导出时要么是白模，要么被导出器自动塞占位材质。
这里按坐标把网格拆成 3 个可预测的槽（T-pose 下判断很稳）：

    face  ← 面中心 z ≥ 1.50（头）
    hand  ← |x| ≥ 0.58（T-pose 时手在最外侧）
    body  ← 其余

MMD 材质字段分量数不统一（diffuse 3 个、edge_color 4 个），这里统一设好，
PMX 导出时 `mmd_tools.convert_materials` 也能直接用。
"""

import bpy

from .base import execute, store

DEFAULT_SPECS = [
    ("face", (0.98, 0.85, 0.78), 1.50, None),
    ("hand", (0.93, 0.80, 0.72), None, 0.58),
    ("body", (0.95, 0.82, 0.75), None, None),
]


def split_materials(mesh_name=None, head_z=1.50, hand_x=0.58):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    if mesh is None:
        return {"ok": False, "error": "没找到网格"}
    me = mesh.data

    specs = [("face", (0.98, 0.85, 0.78)), ("body", (0.95, 0.82, 0.75)),
             ("hand", (0.93, 0.80, 0.72))]
    me.materials.clear()
    for name, color in specs:
        old = bpy.data.materials.get(name)
        if old:
            bpy.data.materials.remove(old)
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        bsdf = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        me.materials.append(m)

    counts = [0, 0, 0]
    for p in me.polygons:
        c = p.center
        idx = 0 if c.z >= head_z else (2 if abs(c.x) >= hand_x else 1)
        p.material_index = idx
        counts[idx] += 1

    # 顺手把 MMD 材质字段填上（分量数不同，别写成同一个长度）
    for i, m in enumerate(me.materials):
        mm = getattr(m, "mmd_material", None)
        if not mm:
            continue
        col = specs[i][1]
        mm.diffuse_color = col
        mm.ambient_color = tuple(c * 0.5 for c in col)
        mm.specular_color = (0.2, 0.2, 0.2)
        mm.edge_color = (0.1, 0.08, 0.08, 1.0)
        mm.alpha = 1.0
        mm.shininess = 8.0
        mm.enabled_toon_edge = True
        mm.sphere_texture_type = '1' if m.name == "body" else '0'

    return {"ok": True, "mesh": mesh.name, "materials": [m.name for m in me.materials],
            "face_faces": counts[0], "body_faces": counts[1], "hand_faces": counts[2],
            "head_z": head_z, "hand_x": hand_x}


class RP_OT_split_materials(bpy.types.Operator):
    bl_idname = "rp.split_materials"
    bl_label = "按区域拆材质（face/body/hand）"
    bl_description = "把人体网格按坐标拆成三个材质槽并填 MMD 字段；VRM/PMX 都不再是白模"
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格名", default="",
                                        description="留空用当前选中/第一个网格")
    head_z: bpy.props.FloatProperty(name="头部分界 z", default=1.50, min=0.0, max=3.0)
    hand_x: bpy.props.FloatProperty(name="手部分界 |x|", default=0.58, min=0.0, max=3.0)

    def execute(self, context):
        return execute(self, split_materials, "拆材质",
                       mesh_name=self.mesh_name or None, head_z=self.head_z, hand_x=self.hand_x)


CLASSES = (RP_OT_split_materials,)
