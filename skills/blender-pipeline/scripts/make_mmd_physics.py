"""make_mmd_physics.py —— 给 MMD 模型加「裙子 + 头发」并配刚体/关节（PMX 物理）。

MMD 的物理不是 SpringBone，而是 刚体(Rigid Body) + 关节(Joint)：
    裙子：每条链一个骨列，每段骨挂一个刚体，相邻刚体用一个关节（6DOF 弹簧）连起来
    头发：同上，但质量更小、弹性更强

本脚本用 MMD 标准骨做锚点：裙子挂 下半身，头发挂 頭。
"""

from __future__ import annotations

import math

import bpy
from mathutils import Vector

SKIRT_CHAINS = 4
SKIRT_SEGMENTS = 3
HAIR_CHAINS = 2
HAIR_SEGMENTS = 3


def _obj_mode():
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')


def _add_bone(arm, name, head, tail, parent=None):
    _obj_mode()
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones
    if name in eb:
        bpy.ops.object.mode_set(mode='OBJECT')
        return name
    b = eb.new(name)
    b.head = Vector(head)
    b.tail = Vector(tail)
    b.parent = eb.get(parent) if parent in eb else None
    bpy.ops.object.mode_set(mode='OBJECT')
    return name


def make_skirt(arm, mesh_name="Skirt"):
    """锥台裙 + 每链 3 段骨，权重按高度段/扇区硬分配（演示够用）。"""
    lower = arm.data.bones.get("下半身")
    top_z = (lower.head.z if lower else 0.9) - 0.02
    bottom_z = top_z - 0.42
    r_top, r_bot = 0.19, 0.30
    import bmesh
    bm = bmesh.new()
    rings, seg = 7, 24
    verts = []
    for i in range(rings):
        t = i / (rings - 1)
        z = top_z - (top_z - bottom_z) * t
        r = r_top + (r_bot - r_top) * t
        verts.append([bm.verts.new((math.cos(2 * math.pi * s / seg) * r,
                                    math.sin(2 * math.pi * s / seg) * r, z)) for s in range(seg)])
    for i in range(rings - 1):
        for s in range(seg):
            bm.faces.new((verts[i][s], verts[i][(s + 1) % seg],
                          verts[i + 1][(s + 1) % seg], verts[i + 1][s]))
    me = bpy.data.meshes.new(mesh_name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(mesh_name, me)
    bpy.context.scene.collection.objects.link(ob)

    bones = []
    for ci in range(SKIRT_CHAINS):
        a = 2 * math.pi * ci / SKIRT_CHAINS + math.pi / SKIRT_CHAINS
        parent = "下半身"
        for si in range(SKIRT_SEGMENTS):
            ra = r_top + (r_bot - r_top) * (si / SKIRT_SEGMENTS)
            rb = r_top + (r_bot - r_top) * ((si + 1) / SKIRT_SEGMENTS)
            za = top_z - (top_z - bottom_z) * (si / SKIRT_SEGMENTS)
            zb = top_z - (top_z - bottom_z) * ((si + 1) / SKIRT_SEGMENTS)
            name = f"skirt_{ci}_{si + 1}"
            _add_bone(arm, name, (math.cos(a) * ra, math.sin(a) * ra, za),
                      (math.cos(a) * rb, math.sin(a) * rb, zb), parent)
            bones.append(name)
            parent = name

    groups = {n: ob.vertex_groups.new(name=n) for n in bones}
    for i in range(rings):
        seg_idx = min(SKIRT_SEGMENTS - 1, int(i / (rings - 1) * SKIRT_SEGMENTS))
        for s in range(seg):
            a = 2 * math.pi * s / seg
            f = (a - math.pi / SKIRT_CHAINS) % (2 * math.pi) / (2 * math.pi) * SKIRT_CHAINS
            c0, c1 = int(f) % SKIRT_CHAINS, (int(f) + 1) % SKIRT_CHAINS
            w1 = f - int(f)
            vi = i * seg + s
            groups[f"skirt_{c0}_{seg_idx + 1}"].add([vi], 1 - w1, 'REPLACE')
            if w1 > 0.001:
                groups[f"skirt_{c1}_{seg_idx + 1}"].add([vi], w1, 'REPLACE')
    ob.parent = arm
    mod = ob.modifiers.new("Armature", 'ARMATURE')
    mod.object = arm
    return ob, bones


def make_hair(arm, mesh_name="Hair"):
    head = arm.data.bones.get("頭")
    top = head.tail.copy() if head else Vector((0, 0, 1.6))
    bones = []
    import bmesh
    bm = bmesh.new()
    cols = []
    for ci in range(HAIR_CHAINS):
        a = math.radians(-35 + ci * 70)
        parent = "頭"
        prev = top.copy()
        pts = [prev.copy()]
        for si in range(HAIR_SEGMENTS):
            nxt = prev + Vector((math.sin(a) * 0.03, 0.02, -0.09))
            name = f"hair_{ci}_{si + 1}"
            _add_bone(arm, name, prev, nxt, parent)
            bones.append(name)
            parent = name
            prev = nxt
            pts.append(nxt.copy())
        col = []
        for p in pts:
            dx = math.cos(a) * 0.02
            col.append((bm.verts.new((p.x - dx, p.y, p.z)),
                        bm.verts.new((p.x + dx, p.y, p.z))))
        cols.append(col)
    for col in cols:
        for si in range(HAIR_SEGMENTS):
            a1, b1 = col[si]
            a2, b2 = col[si + 1]
            bm.faces.new((a1, a2, b2, b1))
    me = bpy.data.meshes.new(mesh_name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(mesh_name, me)
    bpy.context.scene.collection.objects.link(ob)
    groups = {n: ob.vertex_groups.new(name=n) for n in bones}
    for ci in range(HAIR_CHAINS):
        for si in range(HAIR_SEGMENTS + 1):
            seg_idx = min(HAIR_SEGMENTS - 1, max(0, si - 1)) if si > 0 else 0
            idx = (ci * (HAIR_SEGMENTS + 1) + si) * 2
            for vi in (idx, idx + 1):
                groups[f"hair_{ci}_{seg_idx + 1}"].add([vi], 1.0, 'REPLACE')
    ob.parent = arm
    mod = ob.modifiers.new("Armature", 'ARMATURE')
    mod.object = arm
    return ob, bones


def add_rigid_bodies(arm, bones, mass=0.3, shape='CAPSULE', size=0.04):
    """给指定骨加刚体（MMD 刚体挂在骨上，物理模式 = 受重力）。"""
    _obj_mode()
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.select_all(action='DESELECT')
    for n in bones:
        pb = arm.pose.bones.get(n)
        if pb:
            pb.select = True
    try:
        bpy.ops.mmd_tools.rigid_body_add(
            name_j="", name_e="", collision_group_number=1,
            rigid_type='1', rigid_shape=shape, size=size,
            mass=mass, friction=50, bounce=0, linear_damping=0.5, angular_damping=0.5)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    bpy.ops.object.mode_set(mode='OBJECT')
    return {"ok": True, "count": len([o for o in bpy.data.objects if getattr(o, "mmd_type", None) == 'RIGID_BODY'])}


def add_joints(arm, chains):
    """相邻刚体之间加 6DOF 弹簧关节。"""
    bodies = {o.name: o for o in bpy.data.objects if getattr(o, "mmd_type", None) == 'RIGID_BODY'}
    made = 0
    for chain in chains:
        for a, b in zip(chain, chain[1:]):
            objs = [bodies.get(n) for n in chain]
            pair = [o for o in bpy.data.objects
                    if getattr(o, "mmd_type", None) == 'RIGID_BODY'
                    and (a in o.name or b in o.name or (o.parent and o.parent.name in (a, b)))]
            if len(pair) < 2:
                continue
            bpy.ops.object.select_all(action='DESELECT')
            for o in pair[:2]:
                o.select_set(True)
            bpy.context.view_layer.objects.active = pair[0]
            try:
                bpy.ops.mmd_tools.joint_add()
                made += 1
            except Exception:
                pass
    return made



def _ensure_standalone():
    """Cats 内嵌的旧版 mmd_tools 会抢注 mmd_tools.*，导出前必须切回独立版。"""
    import sys
    import addon_utils
    if not any(k.startswith("cats-") for k in sys.modules):
        return False
    addon_utils.disable("cats-blender-plugin-master", default_set=False)
    addon_utils.disable("bl_ext.blender_org.mmd_tools", default_set=False)
    for k in [k for k in list(sys.modules) if "mmd_tools" in k]:
        del sys.modules[k]
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=True)
    return True

def run(armature_name="VRM_Rig", pmx_path=None):
    arm = bpy.data.objects[armature_name]
    rep = {}
    skirt, skirt_bones = make_skirt(arm)
    hair, hair_bones = make_hair(arm)
    rep["skirt"] = {"verts": len(skirt.data.vertices), "bones": len(skirt_bones)}
    rep["hair"] = {"verts": len(hair.data.vertices), "bones": len(hair_bones)}

    rb = add_rigid_bodies(arm, skirt_bones + hair_bones)
    rep["rigid_bodies"] = rb
    chains = [[f"skirt_{ci}_{si + 1}" for si in range(SKIRT_SEGMENTS)] for ci in range(SKIRT_CHAINS)]
    chains += [[f"hair_{ci}_{si + 1}" for si in range(HAIR_SEGMENTS)] for ci in range(HAIR_CHAINS)]
    rep["joints"] = add_joints(arm, chains)
    rep["objects"] = [(o.name, getattr(o, "mmd_type", None)) for o in bpy.data.objects
                      if getattr(o, "mmd_type", "NONE") in ('RIGID_BODY', 'JOINT')][:8]

    if pmx_path:
        _obj_mode()
        _ensure_standalone()
        import os
        root = next((o for o in bpy.data.objects if getattr(o, "mmd_type", "NONE") == 'ROOT'), None)
        bpy.ops.object.select_all(action='DESELECT')
        (root or arm).select_set(True)
        bpy.context.view_layer.objects.active = root or arm
        try:
            bpy.ops.mmd_tools.export_pmx(
                filepath=pmx_path, scale=12.5, sort_materials=True, sort_vertices='NONE',
                fix_bone_order=True, ik_angle_limits='EXPORT_ALL',
                normal_handling='PRESERVE_ALL_NORMALS',
                copy_textures_mode='SKIP_EXISTING', log_level='INFO')
            rep["export"] = os.path.exists(pmx_path)
            rep["size_kb"] = round(os.path.getsize(pmx_path) / 1024, 1) if rep["export"] else 0
        except Exception as exc:
            rep["export"] = f"{type(exc).__name__}: {exc}"
    return rep


if __name__ == "__main__":
    import json
    print("MMD_PHYSICS " + json.dumps(run(pmx_path=r"_build/out/mmd/hero_phys.pmx"), ensure_ascii=False)[:1500])
