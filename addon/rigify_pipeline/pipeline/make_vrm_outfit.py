"""make_vrm_outfit.py —— 给已绑好的 VRM 人体加「裙子 + 头发」并生成 SpringBone。

为什么要这一步：裸人体没有可挂弹簧的骨链，`assign_spring_bone1_automatically` 跑了也不会有
`VRMC_springBone` 扩展。加两条下垂的骨链（裙摆 4 链、头发 3 链）+ 对应网格，才能验证弹簧骨。

做法：
    1. 在 VRM_Rig 里加骨链：skirt_{i}_{1..3}（父级 Hips）、hair_{i}_{1..3}（父级 Head）
    2. 用 bmesh 造裙摆（锥台）与发片（细长条），按环/链硬分配权重（demo 够用）
    3. 跑 VRM 自动弹簧骨 → 校验 springs 数量 → 导出 .vrm
"""

from __future__ import annotations

import argparse
import json
import math
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

SKIRT_CHAINS = 8           # 8 条裙摆骨链（4 条太少，相邻链独立模拟会把裙面撕开）
SKIRT_SEGMENTS = 3         # 每条 3 段
HAIR_CHAINS = 3
HAIR_SEGMENTS = 3


def _ensure_object_mode():
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')


def add_bone(arm, name, head, tail, parent=None, connect=False):
    _ensure_object_mode()
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones.new(name)
    eb.head = Vector(head)
    eb.tail = Vector(tail)
    # 一律 use_connect=False：连接会把 head 强制吸附到父骨 tail，脚本算好的坐标就白算了
    eb.use_connect = False
    if parent and parent in arm.data.edit_bones:
        eb.parent = arm.data.edit_bones[parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    return name


def make_skirt(arm, mesh_name="Skirt"):
    """锥台裙摆 + 4×3 骨链，按角度扇区与高度分配权重。"""
    hips = arm.data.bones["Hips"]
    top_z = hips.head.z - 0.02
    bottom_z = top_z - 0.45
    r_top, r_bot = 0.19, 0.30

    # --- 网格
    bm = bmesh.new()
    rings, seg = 9, 24
    verts = []
    for i in range(rings):
        t = i / (rings - 1)
        z = top_z - (top_z - bottom_z) * t
        r = r_top + (r_bot - r_top) * t
        ring = []
        for s in range(seg):
            a = 2 * math.pi * s / seg
            ring.append(bm.verts.new((math.cos(a) * r, math.sin(a) * r, z)))
        verts.append(ring)
    for i in range(rings - 1):
        for s in range(seg):
            a, b = verts[i][s], verts[i][(s + 1) % seg]
            c, d = verts[i + 1][(s + 1) % seg], verts[i + 1][s]
            bm.faces.new((a, b, c, d))
    me = bpy.data.meshes.new(mesh_name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(mesh_name, me)
    bpy.context.scene.collection.objects.link(ob)

    # --- 骨链（从裙腰往下）
    bones = []
    for ci in range(SKIRT_CHAINS):
        a = 2 * math.pi * ci / SKIRT_CHAINS + math.pi / SKIRT_CHAINS
        x0, y0 = math.cos(a) * r_top, math.sin(a) * r_top
        seg_len = (top_z - bottom_z) / SKIRT_SEGMENTS
        parent = "Hips"
        for si in range(SKIRT_SEGMENTS):
            name = f"skirt_{ci}_{si + 1}"
            r_a = r_top + (r_bot - r_top) * (si / SKIRT_SEGMENTS)
            r_b = r_top + (r_bot - r_top) * ((si + 1) / SKIRT_SEGMENTS)
            z_a = top_z - seg_len * si
            z_b = top_z - seg_len * (si + 1)
            add_bone(arm, name,
                     Vector((math.cos(a) * r_a, math.sin(a) * r_a, z_a)),
                     Vector((math.cos(a) * r_b, math.sin(a) * r_b, z_b)),
                     parent=parent, connect=(si > 0))
            bones.append(name)
            parent = name

    # --- 权重：按高度段 + 角度**双链线性混合**（单链硬分配会让裙面在模拟时被撕开）
    groups = {n: ob.vertex_groups.new(name=n) for n in bones}
    for i in range(rings):
        t = i / (rings - 1)
        seg_idx = min(SKIRT_SEGMENTS - 1, int(t * SKIRT_SEGMENTS))
        for s in range(seg):
            a = 2 * math.pi * s / seg
            # 链 c 位于角度 2πc/N + π/N，取最近的两条按距离混合
            f = (a - math.pi / SKIRT_CHAINS) % (2 * math.pi)
            x = f / (2 * math.pi) * SKIRT_CHAINS
            c0 = int(x) % SKIRT_CHAINS
            c1 = (c0 + 1) % SKIRT_CHAINS
            w1 = x - int(x)
            w0 = 1.0 - w1
            vi = i * seg + s
            groups[f"skirt_{c0}_{seg_idx + 1}"].add([vi], w0, 'REPLACE')
            if w1 > 0.001:
                groups[f"skirt_{c1}_{seg_idx + 1}"].add([vi], w1, 'REPLACE')
    _bind(ob, arm)
    return ob, bones


def make_hair(arm, mesh_name="Hair"):
    """头顶 3 条发片 + 3×3 骨链。"""
    _ensure_object_mode()
    # 关键：坐标必须在 OBJECT 模式下、动手改骨之前取好
    head_bone = arm.data.bones["Head"]
    top = (arm.matrix_world @ head_bone.tail_local).copy()
    bones = []
    chain_points = []
    for ci in range(HAIR_CHAINS):
        a = math.radians(-40 + ci * 40)
        parent = "Head"
        prev = top.copy()
        pts = [prev.copy()]
        for si in range(HAIR_SEGMENTS):
            nxt = prev + Vector((math.sin(a) * 0.035, 0.02, -0.09))
            name = f"hair_{ci}_{si + 1}"
            add_bone(arm, name, prev, nxt, parent=parent)
            bones.append(name)
            parent = name
            prev = nxt
            pts.append(nxt.copy())
        chain_points.append(pts)

    # 发片网格：每条链一条细长条，两列顶点（坐标取自同一条链的节点）
    bm = bmesh.new()
    cols = []
    for ci, pts in enumerate(chain_points):
        a = math.radians(-40 + ci * 40)
        col = []
        for p in pts:
            dx = math.cos(a) * 0.02
            v1 = bm.verts.new((p.x - dx, p.y, p.z))
            v2 = bm.verts.new((p.x + dx, p.y, p.z))
            col.append((v1, v2))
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
    _bind(ob, arm)
    return ob, bones


def create_springs(arm, chains, stiffness=1.0, gravity=0.2, drag=0.4, hit_radius=0.02):
    """手动建 SpringBone：自动分配算子对"非标准命名"的链不可靠（实测 springs 仍为 0）。"""
    ext = arm.data.vrm_addon_extension
    sb = ext.spring_bone1
    made = []
    for name, bones in chains:
        spring = sb.springs.add()
        spring.vrm_name = name
        for bone in bones:
            if bone not in arm.data.bones:
                continue
            j = spring.joints.add()
            j.node.bone_name = bone
            j.stiffness = stiffness
            j.gravity_power = gravity
            j.gravity_dir = (0.0, -1.0, 0.0)
            j.drag_force = drag
            j.hit_radius = hit_radius
        made.append({"spring": name, "joints": len(spring.joints)})
    return {"count": len(sb.springs), "made": made}


def _bind(ob, arm):
    mod = ob.modifiers.new("Armature", 'ARMATURE')
    mod.object = arm
    ob.parent = arm


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", default=None)
    ap.add_argument("--record", default=None)
    args = ap.parse_args(argv)

    report = {"steps": []}
    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE' and o.name.startswith("VRM_Rig"))
    report["armature"] = arm.name
    report["bones_before"] = len(arm.data.bones)

    skirt, skirt_bones = make_skirt(arm)
    hair, hair_bones = make_hair(arm)
    report["steps"] += ["skirt", "hair"]

    # 新网格要并进"人物"集合（骨架在"骨骼"集合，人/骨分开放）
    col = bpy.data.collections.get("人物")
    if col:
        for ob in (skirt, hair):
            if ob.name not in col.objects:
                col.objects.link(ob)
            for uc in list(ob.users_collection):
                if uc is not col:
                    uc.objects.unlink(ob)
        report["collections"] = {"mesh_collection": col.name,
                                 "meshes": [o.name for o in col.objects]}
    report["skirt"] = {"verts": len(skirt.data.vertices), "chains": SKIRT_CHAINS * SKIRT_SEGMENTS}
    report["hair"] = {"verts": len(hair.data.vertices), "chains": HAIR_CHAINS * HAIR_SEGMENTS}
    report["bones_after"] = len(arm.data.bones)

    # 自动弹簧骨
    bpy.ops.object.select_all(action='DESELECT')
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    try:
        fn = bpy.ops.vrm.assign_spring_bone1_automatically
        report["spring_return"] = list(fn(armature_object_name=arm.name))
    except Exception as exc:
        report["spring_return"] = f"{type(exc).__name__}: {exc}"

    ext = arm.data.vrm_addon_extension
    springs = getattr(getattr(ext, "spring_bone1", None), "springs", None)
    report["springs_auto"] = len(springs) if springs is not None else None

    # 自动分配对非标准命名的链不可靠 → 手动建（每条链一个 spring）
    chains = []
    for ci in range(SKIRT_CHAINS):
        chains.append((f"skirt_{ci}", [f"skirt_{ci}_{si + 1}" for si in range(SKIRT_SEGMENTS)]))
    for ci in range(HAIR_CHAINS):
        chains.append((f"hair_{ci}", [f"hair_{ci}_{si + 1}" for si in range(HAIR_SEGMENTS)]))
    report["springs_manual"] = create_springs(arm, chains)
    report["springs"] = len(ext.spring_bone1.springs)
    report["spring_sample"] = [
        {"name": s.vrm_name, "joints": len(s.joints),
         "stiffness": round(s.joints[0].stiffness, 2) if len(s.joints) else None}
        for s in list(ext.spring_bone1.springs)[:6]]

    # 导出前再校验一次
    try:
        report["validate"] = list(bpy.ops.vrm.model_validate())
    except Exception as exc:
        report["validate"] = f"{type(exc).__name__}: {exc}"

    if args.export:
        bpy.ops.object.select_all(action='DESELECT')
        for o in (arm, *[x for x in bpy.data.objects if x.type == 'MESH']):
            o.select_set(True)
        bpy.context.view_layer.objects.active = arm
        try:
            bpy.ops.export_scene.vrm(filepath=args.export)
            report["export"] = args.export
        except Exception as exc:
            report["export_error"] = f"{type(exc).__name__}: {exc}"

    print("VRM_OUTFIT " + json.dumps(report, ensure_ascii=False)[:3000])
    if args.record:
        with open(args.record, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
