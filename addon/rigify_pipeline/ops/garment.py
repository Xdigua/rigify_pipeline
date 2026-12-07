# -*- coding: utf-8 -*-
"""ops/garment.py —— 服装 / 头发贴合（把身体的权重迁移到衣服上）。

做法（按可靠性排序）：
    1. Blender 自带 Data Transfer（POLYINTERP_NEAREST，按最近面插值）——质量最好
    2. 失败时退到 KDTree 最近顶点权重拷贝（手写，一定能跑）

选中顺序：先选衣服（可多个），最后选身体（激活）。
"""
import bpy
from mathutils import kdtree, Vector

from .base import store, pick_armature


def _body_of(mesh):
    for md in mesh.modifiers:
        if md.type == 'ARMATURE' and md.object is not None:
            return md.object
    return None


def _transfer_by_data_transfer(body, garment):
    for vg in body.vertex_groups:
        if vg.name not in garment.vertex_groups:
            garment.vertex_groups.new(name=vg.name)
    bpy.ops.object.select_all(action='DESELECT')
    garment.select_set(True)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    try:
        bpy.ops.object.data_transfer(
            use_reverse_transfer=True, data_type='VGROUP_WEIGHTS',
            vert_mapping='POLYINTERP_NEAREST', layers_select_src='ALL',
            layers_select_dst='NAME', mix_mode='REPLACE')
        return True
    except Exception:
        return False


def _transfer_by_kdtree(body, garment, max_dist=1e9):
    """手写兜底：每个衣服顶点取最近身体顶点的权重。"""
    bm = [body.matrix_world @ v.co for v in body.data.vertices]
    tree = kdtree.KDTree(len(bm))
    for i, co in enumerate(bm):
        tree.insert(co, i)
    tree.balance()
    for vg in body.vertex_groups:
        if vg.name not in garment.vertex_groups:
            garment.vertex_groups.new(name=vg.name)
    idx_to_group = {vg.index: vg.name for vg in body.vertex_groups}
    moved = 0
    for v in garment.data.vertices:
        co = garment.matrix_world @ v.co
        _co, i, dist = tree.find(co)
        if dist > max_dist:
            continue
        # 始终取最近顶点：衣服离身体再远也要有归属，否则那圈顶点不动 → 撕裂
        src = body.data.vertices[i]
        for g in src.groups:
            name = idx_to_group.get(g.group)
            if not name or g.weight <= 0:
                continue
            garment.vertex_groups[name].add([v.index], g.weight, 'REPLACE')
        moved += 1
    return moved


def fit_garment(garment_names=None, body_name=None, offset=0.0):
    """把身体权重迁移到衣服，并把衣服绑到同一骨架。"""
    objs = [o for o in bpy.context.selected_objects if o.type == 'MESH']
    body = bpy.data.objects.get(body_name) if body_name else None
    if body is None and objs:
        # 身体 = 选中的网格里顶点最多的那个（衣服/头发通常更少），且最好已有骨架
        with_arm = [o for o in objs if _body_of(o) is not None]
        pool = with_arm or objs
        body = max(pool, key=lambda o: len(o.data.vertices))
    if body is None:
        return {"ok": False, "error": "没找到身体",
                "hint": "先选衣服，再按住 Shift 最后选身体（身体要有骨架修改器）"}
    garments = [bpy.data.objects[n] for n in garment_names] if garment_names else \
        [o for o in objs if o is not body]
    if not garments:
        return {"ok": False, "error": "没选中衣服",
                "hint": "先选衣服（可多选），最后选身体"}
    arm = _body_of(body)
    if arm is None:
        return {"ok": False, "error": "身体没有绑定骨架", "hint": "先做 骨架 ▸ 绑定到模型"}

    done, detail = [], {}
    for g in garments:
        ok = _transfer_by_data_transfer(body, g)
        n = 0
        if not ok:
            n = _transfer_by_kdtree(body, g)
        # 绑到同一骨架
        mds = [m for m in g.modifiers if m.type == 'ARMATURE']
        if not mds:
            md = g.modifiers.new("Armature", 'ARMATURE')
            md.object = arm
        else:
            for m in mds:
                m.object = arm
        for layer in g.data.shape_keys.key_blocks[1:] if g.data.shape_keys else []:
            layer.value = layer.value
        done.append(g.name)
        detail[g.name] = {"via": "data_transfer" if ok else "kdtree", "verts": n,
                          "groups": len(g.vertex_groups)}

    if offset:
        for g in garments:
            sw = g.modifiers.new("贴合", 'SHRINKWRAP')
            sw.target = body
            sw.offset = offset
            sw.wrap_method = 'NEAREST_SURFACEPOINT'

    return {"ok": True, "body": body.name, "armature": arm.name,
            "garments": done, "detail": detail,
            "summary": f"{len(done)} 件贴合到 {body.name}（骨架 {arm.name}）"}


class RP_OT_fit_garment(bpy.types.Operator):
    bl_idname = "rp.fit_garment"
    bl_label = "服装/头发贴合"
    bl_description = "把身体的权重迁移到选中的衣服/头发上，并绑到同一骨架"
    bl_options = {'REGISTER', 'UNDO'}

    offset: bpy.props.FloatProperty(name="贴合偏移(m)", default=0.0, precision=4,
                                    description=">0 时给衣服加收缩包裹，贴住身体")

    def execute(self, context):
        rep = fit_garment(offset=self.offset)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_fit_garment,)

def register_props():
    bpy.types.Scene.rp_fit_offset = bpy.props.FloatProperty(
        name="贴合偏移", default=0.0, precision=4, min=0.0, max=0.05,
        description=">0 时给衣服加收缩包裹贴住身体")


def unregister_props():
    if hasattr(bpy.types.Scene, "rp_fit_offset"):
        delattr(bpy.types.Scene, "rp_fit_offset")
