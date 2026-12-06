"""rebuild_clean.py —— 一次性从零重建两种干净资产（VRM / MMD），互不污染。

为什么需要它：之前所有操作都作用在**同一具骨架**上（VRM 英文骨 → 加 47 个控制器 →
改名成 MMD 日文骨 → 拆材质 → 加/删物理），结果场景里的骨架是"叠了好几层"的混合体，
看起来就是"乱的"。正确做法是**一个目标一个文件**，各自从零建。

产出（默认写到 E:\\DH_Plugin\\_build\\out\\clean\\）：
    hero_vrm.blend + hero.vrm     52 骨 + 47 控制器（可摆姿势，humanBones 52）
    hero_mmd.blend + hero.pmx     58 骨（日文标准骨 + 4 条 IK）+ 3 个 MMD 材质

用法（在 Blender 里执行）：
    ns = {"__name__": "rebuild"}
    exec(compile(open(SCRIPT, encoding="utf-8").read(), SCRIPT, "exec"), ns)
    ns["rebuild_all"](r"E:\\DH_Plugin\\_build\\out\\clean")
"""

from __future__ import annotations

import os

import bpy


def _wipe():
    """把场景清空到"只有默认摄像机/灯光"的状态。"""
    if bpy.context.mode != 'OBJECT':
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for block_coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.actions,
                       bpy.data.materials, bpy.data.images):
        for b in list(block_coll):
            if b.users == 0:
                block_coll.remove(b)


def _load_module(name, path):
    ns = {"__name__": name, "__file__": path}
    exec(compile(open(path, encoding="utf-8").read(), path, "exec"), ns)
    return ns


def build_vrm(out_dir, scripts_dir, corrective=False):
    """VRM：52 骨 + 47 控制器（99 骨），导出 .vrm + 存 .blend。"""
    _wipe()
    mk = _load_module("rb_vrm_human", os.path.join(scripts_dir, "make_vrm_human.py"))
    ctrl = _load_module("rb_vrm_ctrl", os.path.join(scripts_dir, "make_vrm_controls.py"))
    os.makedirs(out_dir, exist_ok=True)
    vrm_path = os.path.join(out_dir, "hero.vrm")
    rep = mk["make_vrm_human"](["--export", vrm_path])
    for op in ("prune_limb_weights", "fix_nail_weights", "clean_thumb_tip", "balance_hip_weights", "cylindrical_spine_weights", "smooth_weights", "add_joint_loops", "symmetrize_weights"):   # 先镜像，再削越界
        try:
            getattr(bpy.ops.rp, op)()
        except Exception:
            pass
    crep = ctrl["main"]("VRM_Rig", True)
    blend = os.path.join(out_dir, "hero_vrm.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True)
    return {"vrm": vrm_path, "blend": blend,
            "bones": crep.get("bones"), "deform": crep.get("deform_bones"),
            "constraints": crep.get("constraints"),
            "human_bones": rep.get("vrm_assign_explicit", {}).get("assigned")}


def build_mmd(out_dir, scripts_dir, corrective=False):
    """MMD：58 骨（日文标准骨）+ 3 个材质，导出 .pmx + 存 .blend。"""
    _wipe()
    mk = _load_module("rb_vrm_human2", os.path.join(scripts_dir, "make_vrm_human.py"))
    mmd = _load_module("rb_mmd", os.path.join(scripts_dir, "make_mmd_model.py"))
    os.makedirs(out_dir, exist_ok=True)

    mk["make_vrm_human"]([])                      # 先出 VRM 骨架（52 骨）
    for op in ("prune_limb_weights", "fix_nail_weights", "clean_thumb_tip", "balance_hip_weights", "cylindrical_spine_weights", "smooth_weights", "add_joint_loops", "symmetrize_weights"):
        try:
            getattr(bpy.ops.rp, op)()
        except Exception:
            pass
    rep = mmd["run"](os.path.join(out_dir, "hero.pmx"))   # 改名 + 根链 + IK + 导出

    # 3 个分区材质（face / body / hand）
    mesh = bpy.data.objects["Human"]
    me = mesh.data
    specs = [("face", (0.98, 0.85, 0.78)), ("body", (0.95, 0.82, 0.75)), ("hand", (0.93, 0.80, 0.72))]
    me.materials.clear()
    for name, _c in specs:                      # 先删同名旧材质，避免出现 face.001
        old = bpy.data.materials.get(name)
        if old:
            bpy.data.materials.remove(old)
    for name, color in specs:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        bsdf = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        me.materials.append(m)
    for p in me.polygons:
        c = p.center
        p.material_index = 0 if c.z >= 1.50 else (2 if abs(c.x) >= 0.58 else 1)
    bpy.ops.object.select_all(action='DESELECT')
    mesh.select_set(True)
    bpy.context.view_layer.objects.active = mesh
    try:
        bpy.ops.mmd_tools.convert_materials(use_principled=True, clean_nodes=True)
    except Exception:
        pass
    for idx, m in enumerate(me.materials):
        mm = getattr(m, "mmd_material", None)
        if not mm:
            continue
        col = specs[idx][1]          # 按槽位取色（材质可能被重名成 face.001）
        mm.diffuse_color = col
        mm.ambient_color = tuple(c * 0.5 for c in col)
        mm.specular_color = (0.2, 0.2, 0.2)
        mm.edge_color = (0.1, 0.08, 0.08, 1.0)
        mm.alpha = 1.0
        mm.shininess = 8.0
        mm.enabled_toon_edge = True
        mm.sphere_texture_type = '1' if m.name == "body" else '0'

    # 重新导出一次，让材质进 PMX
    root = next((o for o in bpy.data.objects if getattr(o, "mmd_type", "NONE") == 'ROOT'), None)
    bpy.ops.object.select_all(action='DESELECT')
    (root or mesh).select_set(True)
    bpy.context.view_layer.objects.active = root or mesh
    pmx_path = os.path.join(out_dir, "hero.pmx")
    try:
        bpy.ops.mmd_tools.export_pmx(
            filepath=pmx_path, scale=12.5, sort_materials=True, sort_vertices='NONE',
            fix_bone_order=True, ik_angle_limits='EXPORT_ALL',
            normal_handling='PRESERVE_ALL_NORMALS',
            copy_textures_mode='SKIP_EXISTING', log_level='INFO')
    except Exception as exc:
        rep["reexport_error"] = f"{type(exc).__name__}: {exc}"
    blend = os.path.join(out_dir, "hero_mmd.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True)
    rep.update({"pmx": pmx_path, "blend": blend, "materials": [m.name for m in me.materials]})
    return rep


def rebuild_all(out_dir=r"E:\DH_Plugin\_build\out\clean", scripts_dir=None, corrective=False):
    """corrective=True 时给每个指/胯关节加"补肉"形态键（体积约 ×8.5，默认关）。"""
    scripts_dir = scripts_dir or r"E:\设计工具\Blender人物制作文档\scripts"
    a = build_vrm(out_dir, scripts_dir, corrective=corrective)
    b = build_mmd(out_dir, scripts_dir, corrective=corrective)
    return {"vrm": a, "mmd": b, "corrective": corrective}
