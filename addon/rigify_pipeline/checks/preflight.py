# -*- coding: utf-8 -*-
"""checks/preflight.py —— 导出前终检（面板与 MCP 共用的唯一实现）

设计要点：返回**结构化结果** list[dict] = {name, ok, tip, level}
    * 面板直接遍历渲染状态灯；
    * MCP/AI 直接 json.dumps 回读；
    * 判据本体是本文件里的 pipeline_checks()（原 pipeline.preflight_export，P0 合并），
      不要再在别处另写一套预检。
"""

import os

import bpy
from mathutils import Matrix, Vector

from ..pipeline import blender_pipeline_tools as _t

# 允许直连的节点类型（其余会被 Godot 忽略 → 粉红材质）
_NODE_WHITELIST = {
    'ShaderNodeBsdfPrincipled', 'ShaderNodeTexImage', 'ShaderNodeNormalMap',
    'ShaderNodeUVMap', 'ShaderNodeMapping', 'ShaderNodeTexCoord',
}

# SOP 规定的硬性上限
MAX_MATERIAL_SLOTS = 4
NG_MARKERS = ("normal", "rough", "metal", "ao", "height", "displace")


def _result(name, ok, tip="", level="fail"):
    return {"name": name, "ok": bool(ok), "tip": tip if not ok else "",
            "level": level if not ok else "ok"}


def run_preflight(mesh=None, rig=None):
    """返回 list[dict]，全部 ok 才能导出。"""
    out = []
    # 优先用**活动对象**：场景里常有 Cube/背景板，按"第一个网格"挑会挑错
    active = bpy.context.view_layer.objects.active
    ob = mesh or (active if getattr(active, "type", None) == 'MESH' else None) or _t._pick(None, 'MESH')
    if rig:
        arm = _t._pick(rig, 'ARMATURE')
    elif ob is not None:
        mod = _t._armature_modifier(ob)
        arm = mod.object if mod else None
    else:
        arm = _t._pick(None, 'ARMATURE')

    out.append(_result("存在骨架", arm is not None, "先给网格添加骨架（Ctrl+P 自动权重）"))
    out.append(_result("存在网格", ob is not None, "选中一个带骨架的网格"))

    if arm is not None:
        s = tuple(round(v, 4) for v in arm.scale)
        out.append(_result("骨架无非均匀缩放", abs(s[0] - 1) < 1e-4 and abs(s[1] - 1) < 1e-4
                           and abs(s[2] - 1) < 1e-4, f"当前 {s}，姿态模式 Alt+S 清零后 Apply"))
        out.append(_result("骨架在原点", arm.location.length < 1e-3,
                           f"当前 {tuple(round(v, 3) for v in arm.location)}，Alt+G 清零"))

    if ob is not None:
        n = len(ob.data.materials)
        out.append(_result(f"材质槽 ≤ {MAX_MATERIAL_SLOTS}（当前 {n}）", n <= MAX_MATERIAL_SLOTS,
                           "清理冗余材质槽，再 Purge"))

        bad_nc = []
        for m in ob.data.materials:
            if not (m and m.use_nodes):
                continue
            for n2 in m.node_tree.nodes:
                if n2.type != 'TEX_IMAGE' or not n2.image:
                    continue
                name = n2.image.name.lower()
                if any(k in name for k in NG_MARKERS) and \
                        n2.image.colorspace_settings.name != 'Non-Color':
                    bad_nc.append(n2.image.name)
        out.append(_result("数据贴图 Non-Color", not bad_nc, f"需改成 Non-Color：{bad_nc[:5]}"))

    missing = [i.name for i in bpy.data.images
               if i.users and not i.packed_file and i.filepath
               and not os.path.exists(bpy.path.abspath(i.filepath))]
    out.append(_result("无缺失贴图", not missing, f"File > External Data > Find Missing Files：{missing[:5]}"))

    # ⑪ 控制器连通性：建了控制骨却没挂约束 = "只能添加控制器，不能控制骨骼"
    if arm is not None:
        # 任何控制前缀都算（合并后主用 FK_，兼容旧的 CTRL_/IK_/MCTRL_/JIGL_）
        ctrl_bones = [b.name for b in arm.data.bones
                      if b.name.startswith(("FK_", "CTRL_", "IK_", "MCTRL_", "JIGL_"))]
        if ctrl_bones:
            driven_targets = set()
            dangling = []
            for pb in arm.pose.bones:
                for con in pb.constraints:
                    if con.name in ("RP_FROM_CTRL", "RP_FROM_CTRL_LOC", "RP_MIRROR",
                                    "RP_MIRROR_LOC", "RP_fk_rot", "RP_ctrl_rot",
                                    "RP_finger_rot", "RP_spread") or con.type == 'IK':
                        if con.subtarget:
                            if con.subtarget in arm.data.bones or con.target is not arm:
                                driven_targets.add(con.subtarget)
                            else:
                                dangling.append(f"{pb.name}→{con.subtarget}")
            # 开关类骨（IK/FK 切换、root、widget）本来就不需要被约束驱动
            SKIP = ("ik_fk", "switch", "root", "wgt")
            unused_ctrl = [n for n in ctrl_bones
                           if n not in driven_targets and n.startswith(("FK_", "CTRL_", "MCTRL_"))
                           and not arm.data.bones[n].children
                           and not any(s in n.lower() for s in SKIP)]
            # 悬空约束（指向不存在的骨）才算 fail；"没人驱动"只是提示
            out.append(_result(
                f"控制器已连通（{len(ctrl_bones)} 根）",
                not dangling,
                f"悬空约束（指向不存在的骨）：{dangling[:3]}" if dangling else "",
                level="fail" if dangling else "warn"))
            if unused_ctrl:
                out.append(_result(f"控制骨都有作用（{len(unused_ctrl)} 根闲置）", True,
                                   f"闲置：{unused_ctrl[:3]}（开关类 bone 可忽略）", level="warn"))
        else:
            out.append(_result("控制器已连通", True, "未建控制器（可选）", level="warn"))

        # ⑫ IK 状态：IK 约束存在但目标不是独立物体时会锁死 FK（实测手 0.0mm）
        ik_cons = [(pb, c) for pb in arm.pose.bones for c in pb.constraints if c.type == 'IK']
        if ik_cons:
            bone_targets = [f"{pb.name}→{c.subtarget}" for pb, c in ik_cons
                            if c.target is arm and c.subtarget]
            active = [f"{pb.name}" for pb, c in ik_cons if c.influence > 0]
            out.append(_result(
                f"IK 状态正常（{len(ik_cons)} 条，激活 {len(active)}）",
                not bone_targets,
                f"IK 目标是骨架骨（会锁死 FK，改用空物体）：{bone_targets[:3]}"
                if bone_targets else "",
                level="fail" if bone_targets else "warn"))

    # 复用主工具箱的完整预检（13 项），把 fail 一并纳入
    if ob is not None and arm is not None:
        try:
            pf = pipeline_checks(ob, arm)
            for msg in pf.get("fails", []):
                out.append(_result("工具箱预检", False, msg, level="fail"))
            for msg in pf.get("warns", []):
                out.append(_result("工具箱预检（提示）", True, "", level="warn"))
        except Exception as exc:  # 预检自身不能把流程搞挂
            out.append(_result("工具箱预检可运行", False, f"{type(exc).__name__}: {exc}"))
    return out


def summary(results=None):
    results = results if results is not None else run_preflight()
    fails = [r for r in results if not r["ok"] and r["level"] == "fail"]
    return {"ok": not fails, "fails": len(fails), "total": len(results),
            "rows": results}


CACHE_KEY = "rp_preflight_cache"
SIG_KEY = "rp_preflight_sig"


def _signature():
    """场景指纹：这些量变了，缓存就失效。"""
    ob = bpy.context.view_layer.objects.active
    mesh = ob if getattr(ob, "type", None) == 'MESH' else _t._pick(None, 'MESH')
    arm = _t._pick(None, 'ARMATURE')
    parts = [
        mesh.name if mesh else "-",
        len(mesh.data.vertices) if mesh else 0,
        len(mesh.data.materials) if mesh else 0,
        arm.name if arm else "-",
        tuple(round(v, 3) for v in arm.scale) if arm else (),
        len(bpy.data.images),
        len(bpy.data.actions),
        bpy.context.scene.render.fps,
    ]
    return repr(parts)


def cached_summary(force=False):
    """面板用：只在指纹变化或显式刷新时重算，避免每次重绘都跑整套预检。"""
    scene = bpy.context.scene
    sig = _signature()
    if not force and scene.get(SIG_KEY) == sig:
        raw = scene.get(CACHE_KEY)
        if raw:
            try:
                import json
                return json.loads(raw)
            except Exception:
                pass
    result = summary()
    try:
        import json
        scene[CACHE_KEY] = json.dumps(result, ensure_ascii=False)
        scene[SIG_KEY] = sig
    except Exception:
        pass
    return result



def cached_results():
    """④ 终检面板用：返回明细 list[dict]（没有缓存就先跑一次并缓存）。"""
    cached_summary()
    try:
        import json
        raw = bpy.context.scene.get(CACHE_KEY)
        if not raw:
            return []
        data = json.loads(raw) if isinstance(raw, str) else raw
        return data.get("rows") or data.get("results") or []
    except Exception:
        return []


def clear_cache():
    """清掉终检指纹缓存，强制下次重算（rp.preflight(refresh=True) 用）。"""
    if hasattr(bpy.context, "scene"):
        for key in [k for k in bpy.context.scene.keys() if k.startswith("rp_preflight")]:
            del bpy.context.scene[key]
    _CACHE.clear() if "_CACHE" in globals() else None


def pipeline_checks(ob=None, arm=None, max_influences=4, allowed_extra_nodes=()):
    """工具箱那套判据（原 pipeline.preflight_export，P0 合并到这里，只留一份实现）。"""
    ob = ob or _t._pick(None, 'MESH')
    if arm is None:
        mod = _t._t._armature_modifier(ob) if ob else None
        arm = mod.object if mod else _t._pick(None, 'ARMATURE')
    fails, warns = [], []
    print("=" * 62)
    print(f"导出预检：{ob.name if ob else '-'} / {arm.name if arm else '-'}")
    print("=" * 62)

    # 1 姿态归零（有动作的资产：姿态由关键帧驱动，不应判失败）
    has_action = bool(arm and arm.animation_data
                      and (arm.animation_data.action or len(arm.animation_data.nla_tracks)))
    if arm:
        ident = Matrix.Identity(4)
        moved = [pb.name for pb in arm.pose.bones
                 if any(abs(pb.matrix_basis[i][j] - ident[i][j]) > 1e-5 for i in range(4) for j in range(4))]
        if moved:
            msg = f"骨架未回 T-pose/A-pose，仍有变换的骨 {len(moved)} 根，例：{moved[:6]}"
            (warns if has_action else fails).append(
                msg + ("（有动作，属正常）" if has_action else ""))
        # 2 非均匀缩放
        s = arm.scale
        if abs(s.x - s.y) > 1e-4 or abs(s.y - s.z) > 1e-4:
            fails.append(f"骨架非均匀缩放 {tuple(round(v,3) for v in s)} → Godot 报 non-uniform scale")
        if (arm.location - Vector((0, 0, 0))).length > 1e-4:
            warns.append(f"骨架不在原点 {tuple(round(v,3) for v in arm.location)}")
        if arm.rotation_euler.to_matrix().to_quaternion().angle > 1e-4:
            warns.append("骨架有旋转，建议 Apply Rotation")

    # 3 网格变换
    if ob:
        if (ob.location - Vector((0, 0, 0))).length > 1e-4:
            warns.append(f"网格有位移 {tuple(round(v,3) for v in ob.location)}（导出前建议 Apply Transform）")
        if abs(ob.rotation_euler.to_quaternion().angle) > 1e-4:
            warns.append("网格有旋转（导出前建议 Apply Rotation）")
        if _t._armature_modifier(ob) is None:
            fails.append("网格没有骨架修改器 → 导出后是静态模型")
        # 4 权重
        w = _t.audit_weights(ob, max_influences=max_influences, top=5, quiet=True)
        if w:
            if w["zero_weight_verts"]:
                fails.append(f"零权重顶点 {w['zero_weight_verts']} 个")
            if w["over_influence_verts"]:
                warns.append(f"影响骨 >{max_influences} 的顶点 {w['over_influence_verts']} 个（引擎会截断）")
            if w["weights_on_control_bones"]["count"]:
                warns.append("有顶点权重落在控制骨上：" + ",".join(w["weights_on_control_bones"]["sample"][:5]))
        # 5 材质节点复杂度
        for slot in ob.material_slots:
            mat = slot.material
            if not mat or mat.node_tree is None:
                continue
            bad_nodes = [n.bl_idname for n in mat.node_tree.nodes
                         if n.bl_idname not in _NODE_WHITELIST and n.bl_idname not in allowed_extra_nodes
                         and n.bl_idname not in {'ShaderNodeOutputMaterial'}]
            if bad_nodes:
                warns.append(f"材质 {mat.name} 含非直连节点 {sorted(set(bad_nodes))}（Godot 可能粉红）")
        if len(ob.data.materials) > 4:
            warns.append(f"材质槽 {len(ob.data.materials)} 个（移动端建议 ≤ 3~4，合并图集）")

    # 6 贴图
    missing = [i.name for i in bpy.data.images
               if i.source in {'FILE', 'TILED'} and i.filepath
               and not i.packed_file and not os.path.exists(bpy.path.abspath(i.filepath))]
    if missing:
        fails.append(f"贴图缺失 {len(missing)} 张：{missing[:5]} → 先 Find Missing Files 或 Pack")
    bad_cs = [i.name for i in bpy.data.images
              if any(k in i.name.lower() for k in ("normal", "roughness", "metallic", "ao"))
              and i.colorspace_settings.name != 'Non-Color']
    if bad_cs:
        fails.append(f"数据贴图色彩空间错误（应为 Non-Color）：{bad_cs[:5]}")

    # 7 动作
    acts = [a for a in bpy.data.actions if a.users > 0]
    if arm:
        if not acts:
            warns.append("场景里没有可用动作 → 导出的将是静态 T-pose")
        for a in acts:
            rng = list(a.frame_range)
            if rng[1] - rng[0] < 1:
                warns.append(f"动作 {a.name} 长度异常 {rng}")
    if bpy.context.scene.render.fps != 30:
        warns.append(f"场景 FPS = {bpy.context.scene.render.fps}（MMD 动作为 30，Godot 建议统一 30）")

    # 8 孤立数据（导出体积）
    n_orphan_mesh = sum(1 for m in bpy.data.meshes if m.users == 0)
    if n_orphan_mesh:
        warns.append(f"孤立网格数据 {n_orphan_mesh} 个 → bpy.ops.outliner.orphans_purge(do_recursive=True)")

    for f in fails:
        print(f"FAIL {f}")
    for w in warns:
        print(f"WARN {w}")
    print("-" * 62)
    print(f"结论：{'FAIL' if fails else 'PASS'}  (fails={len(fails)}, warns={len(warns)})")
    return {"fails": fails, "warns": warns, "ok": not fails}


# ---------------------------------------------------------------- 5. 导出 / 打包 / 快照
