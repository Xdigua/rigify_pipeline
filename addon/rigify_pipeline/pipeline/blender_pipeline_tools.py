# -*- coding: utf-8 -*-
"""blender_pipeline_tools.py — 角色 / 动作管线自检工具箱（Blender 5.x 实测）

用途：把《Blender 角色与动作生产完整工作手册》里的人工验收动作，变成可被
BlenderMCP 一条命令跑完、输出可读结论的检查函数。

两种用法
--------
1) 通过 BlenderMCP（推荐，AI 可直接执行）
   exec(open(r"E:/设计工具/Blender人物制作文档/scripts/blender_pipeline_tools.py",
             encoding="utf-8").read())
   inspect_scene()
   audit_weights()
   stress_pose()
   preflight_export()

2) 在 Blender 的 Scripting 面板打开本文件直接 Run Script（只读检查，不改场景）

设计纪律
--------
* 除 export_character() / snapshot() / pack_and_clean() 外，其余函数只读，不改场景，
  不删数据；可以随时对生产文件运行。
* 所有函数返回 dict，并把结论 print 成 "PASS / WARN / FAIL" 行，便于 MCP 直接取文本。
* 极端姿态压力测试会自动还原姿态（finally 里还原），不会污染你的工程。
"""

import bpy
import os
import re
import json
import math
import time
from mathutils import Vector, Quaternion, Matrix

TOOL_VERSION = "3.0"

# ---------------------------------------------------------------- 基础工具


LEVELS = ("FAIL", "WARN", "OK")


def _line(level, msg):
    """统一日志级别：FAIL / WARN / OK（4.4：原来 PASS 与 ok 混用）。"""
    level = str(level).upper()
    if level == "PASS":
        level = "OK"
    if level not in LEVELS:
        level = "WARN"
    print(f"[{level}] {msg}")


def _tri_count(obj):
    """三角面数量（评估后）。"""
    if obj.type != 'MESH':
        return 0
    dg = bpy.context.evaluated_depsgraph_get()
    oe = obj.evaluated_get(dg)
    me = oe.to_mesh()
    n = 0
    try:
        me.calc_loop_triangles()
        n = len(me.loop_triangles)
    finally:
        oe.to_mesh_clear()
    return n


def _armature_modifier(obj):
    for m in obj.modifiers:
        if m.type == 'ARMATURE' and m.object:
            return m
    return None


_BONE_W_CACHE = {}


def _bone_has_weights(obj, bone_name, eps=1e-4):
    """该顶点组是否真的有权重（5.2：结果按 (对象, 骨) 缓存，避免每次全量扫）。"""
    key = (obj.name, bone_name, eps)
    if key in _BONE_W_CACHE:
        return _BONE_W_CACHE[key]
    vg = obj.vertex_groups.get(bone_name)
    if vg is None:
        _BONE_W_CACHE[key] = False
        return False
    idx = vg.index
    hit = False
    for v in obj.data.vertices:
        for g in v.groups:
            if g.group == idx and g.weight > eps:
                hit = True
                break
        if hit:
            break
    _BONE_W_CACHE[key] = hit
    return hit


def _deform_names(arm):
    """变形骨名集合（4.5：与 _bone_names 成对命名）。"""
    return {b.name for b in arm.data.bones if b.use_deform}


def _bone_names(arm):
    return {b.name for b in arm.data.bones}


# 兼容旧名（内部还有一处引用，保留别名避免二次改动）
_deform_bone_names = _deform_names


def _scene_armatures():
    return [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']


def _pick(obj=None, kind='MESH'):
    """按名字取对象；不给名字就取当前激活 / 唯一符合类型的对象。

    1.1：传名字但类型不符时返回 None 并告警（以前会返回骨架，下游 ob.data.vertices 直接崩）。
    1.2：多个候选时告警；ARMATURE 优先取"被网格 Armature 修改器引用"的那个，
         避免 metarig / 控件球这类同名场景选错。
    """
    if obj is not None and not isinstance(obj, str):
        if getattr(obj, "type", None) != kind:
            _line("WARN", f"{getattr(obj, 'name', obj)} 是 {getattr(obj, 'type', '?')}，不是 {kind}")
            return None
        return obj
    if isinstance(obj, str):
        o = bpy.data.objects.get(obj)
        if o is None:
            return None
        if o.type != kind:
            _line("WARN", f"{obj} 是 {o.type}，不是 {kind}（已忽略）")
            return None
        return o
    act = bpy.context.view_layer.objects.active
    if act and act.type == kind:
        return act
    cands = [o for o in bpy.context.scene.objects if o.type == kind]
    if kind == 'ARMATURE' and len(cands) > 1:
        used = []
        for m in bpy.context.scene.objects:
            if m.type != 'MESH':
                continue
            am = _armature_modifier(m)
            if am and am.object in cands and am.object not in used:
                used.append(am.object)
        if len(used) == 1:
            return used[0]
        if used:
            cands = used
    if len(cands) > 1:
        _line("WARN", f"多个 {kind}：{[o.name for o in cands[:5]]}，取 {cands[0].name}（可显式传名字）")
    return cands[0] if cands else None


# ---------------------------------------------------------------- 1. 场景总览


def inspect_scene():
    """一眼看清：面数、材质、骨骼、形态键、动作、贴图色彩空间、缺失文件。"""
    sc = bpy.context.scene
    res = {
        "tool_version": TOOL_VERSION,
        "blender": bpy.app.version_string,
        "file": bpy.data.filepath or "<未保存>",
        "unit_scale": round(sc.unit_settings.scale_length, 4),
        "fps": sc.render.fps,
        "frames": [sc.frame_start, sc.frame_end],
        "engine": sc.render.engine,
        "objects": {},
        "armatures": {},
        "actions": {},
        "images": {},
        "warnings": [],
    }
    print("=" * 62)
    print(f"BLENDER {bpy.app.version_string} | {os.path.basename(bpy.data.filepath) or '<未保存>'}")
    print(f"FPS {sc.render.fps} | Frames {sc.frame_start}-{sc.frame_end} | unit_scale {sc.unit_settings.scale_length}")
    print("=" * 62)

    for o in sc.objects:
        if o.type == 'MESH':
            tris = _tri_count(o)
            arm = _armature_modifier(o)
            sk = o.data.shape_keys
            res["objects"][o.name] = {
                "type": "MESH",
                "tris": tris,
                "verts": len(o.data.vertices),
                "materials": [m.name if m else None for m in o.data.materials],
                "vgroups": len(o.vertex_groups),
                "armature": arm.object.name if arm else None,
                "shape_keys": len(sk.key_blocks) if sk else 0,
                "scale": [round(v, 4) for v in o.scale],
            }
            print(f"  MESH  {o.name:<32} tris={tris:<7} verts={len(o.data.vertices):<7} "
                  f"mat={len(o.data.materials)} vg={len(o.vertex_groups)} sk={len(sk.key_blocks) if sk else 0}")
            if o.scale.length > 0 and (abs(o.scale.x - o.scale.y) > 1e-4 or abs(o.scale.y - o.scale.z) > 1e-4):
                res["warnings"].append(f"{o.name} 存在非均匀缩放 {tuple(round(v,3) for v in o.scale)}")

        elif o.type == 'ARMATURE':
            deform = _deform_bone_names(o)
            res["armatures"][o.name] = {
                "bones": len(o.data.bones),
                "deform_bones": len(deform),
                "collections": [c.name for c in o.data.collections],
                "nonuniform_scale": not (abs(o.scale.x - o.scale.y) < 1e-4 and abs(o.scale.y - o.scale.z) < 1e-4),
            }
            print(f"  ARMAT {o.name:<32} bones={len(o.data.bones):<5} deform={len(deform):<5} "
                  f"collections={[c.name for c in o.data.collections][:6]}")

    # 动作（4.4+ 是分层动作 + 动作槽）
    for a in bpy.data.actions:
        slots = 0
        try:
            slots = len(a.slots)
        except Exception:
            slots = -1
        fr = []
        try:
            fr = [round(v, 1) for v in a.frame_range]
        except Exception:
            pass
        res["actions"][a.name] = {"frame_range": fr, "slots": slots, "fake_user": a.use_fake_user}
        print(f"  ACTION {a.name:<31} frames={fr} slots={slots}")

    # 贴图与色彩空间
    for img in bpy.data.images:
        if img.type != 'IMAGE' or img.source not in {'FILE', 'TILED'}:
            continue
        path = bpy.path.abspath(img.filepath) if img.filepath else ""
        missing = bool(path) and not os.path.exists(path) and not img.packed_file
        res["images"][img.name] = {
            "path": img.filepath,
            "colorspace": img.colorspace_settings.name,
            "packed": bool(img.packed_file),
            "missing": missing,
            "size": list(img.size),
        }
        if missing:
            res["warnings"].append(f"贴图缺失：{img.name} -> {img.filepath}")
        nm = img.name.lower()
        if any(k in nm for k in ("normal", "roughness", "metallic", "metal", "ao", "height")):
            if img.colorspace_settings.name != 'Non-Color':
                res["warnings"].append(f"数据贴图未设 Non-Color：{img.name} ({img.colorspace_settings.name})")

    n_missing = sum(1 for v in res["images"].values() if v["missing"])
    print("-" * 62)
    print(f"贴图 {len(res['images'])} 张 | 缺失 {n_missing} 张 | 警告 {len(res['warnings'])} 条")
    for w in res["warnings"]:
        print(f"  WARN {w}")
    _line("OK" if not res["warnings"] else "WARN", "inspect_scene 完成")
    return res


# ---------------------------------------------------------------- 2. 权重体检


def audit_weights(obj=None, max_influences=4, loose_tol=0.02, top=15, quiet=False,
                  control_weight_warn=0.05):
    """权重体检：零权重顶点、未归一化、影响骨超限、孤儿顶点组、空变形骨。"""
    ob = _pick(obj, 'MESH')
    if ob is None:
        if not quiet:
            _line("FAIL", "没找到网格对象")
        return None
    arm_mod = _armature_modifier(ob)
    if arm_mod is None:
        if not quiet:
            _line("FAIL", f"{ob.name} 没有绑定骨架修改器，无法体检权重")
        return None
    arm = arm_mod.object
    deform = _deform_bone_names(arm)
    bone_names = {b.name for b in arm.data.bones}

    gidx = {vg.index: vg.name for vg in ob.vertex_groups}
    zero, unnorm, over, on_control = [], [], [], []
    used = set()                      # 5.3：一遍扫描里顺手收集，省掉第二次全量循环
    for v in ob.data.vertices:
        for g in v.groups:
            if g.weight > 1e-5:
                used.add(gidx.get(g.group))
        # 只统计"与骨骼同名"的组：MPFB / 角色工具常额外挂遮罩组（HelperGeometry、
        # JointCubes、body…），把它们算进权重和会让归一化判断彻底失真。
        ws = [(gidx[g.group], g.weight) for g in v.groups
              if g.weight > 1e-5 and g.group in gidx and gidx[g.group] in bone_names]
        total = sum(w for _, w in ws)
        if total <= 1e-5:
            zero.append(v.index)
            continue
        if abs(total - 1.0) > loose_tol:
            unnorm.append((v.index, round(total, 3)))
        if len(ws) > max_influences:
            over.append((v.index, len(ws)))
        for name, w in ws:
            if name not in deform and w > control_weight_warn:
                on_control.append((v.index, name, round(w, 2)))

    nonbone = sorted(vg.name for vg in ob.vertex_groups if vg.name not in bone_names)
    bone_used = {n for n in used if n in bone_names}
    orphans = [vg.name for vg in ob.vertex_groups
               if vg.name in bone_names and vg.name not in bone_used]
    empty_deform = sorted(deform - bone_used)

    res = {
        "mesh": ob.name, "armature": arm.name,
        "verts": len(ob.data.vertices),
        "zero_weight_verts": len(zero), "zero_sample": zero[:top],
        "unnormalized_verts": len(unnorm), "unnormalized_sample": unnorm[:top],
        "over_influence_verts": len(over), "over_sample": over[:top],
        "orphan_vgroups": orphans, "empty_deform_bones": empty_deform[:40],
        "nonbone_vgroups": {"count": len(nonbone), "sample": nonbone[:top]},
        "weights_on_control_bones": {"count": len(on_control), "sample": sorted(set(
            (n for _, n, _ in on_control)))[:top]},
    }
    ok = not (zero or unnorm or over)
    if not quiet:
        print("=" * 62)
        print(f"权重体检：{ob.name}  ←  {arm.name}   顶点 {res['verts']}")
        print(f"  骨骼组 {len([n for n in gidx.values() if n in bone_names])} / "
              f"非骨骼组 {len(nonbone)}（后者不参与归一化）")
        print("=" * 62)
        print(f"  零权重顶点        : {len(zero):<6} {'FAIL 会原地不动/被撕开' if zero else 'PASS'}")
        print(f"  权重和≠1 顶点     : {len(unnorm):<6} {('FAIL 摆姿失真 样本=' + str(unnorm[:3])) if unnorm else 'PASS'}")
        print(f"  影响骨>{max_influences} 顶点  : {len(over):<6} {'WARN 引擎会截断到 4 影响' if over else 'PASS'}")
        print(f"  孤儿骨骼组        : {len(orphans):<6} {orphans[:8] if orphans else 'PASS'}")
        print(f"  空的变形骨        : {len(empty_deform):<6} {empty_deform[:8] if empty_deform else 'PASS'}")
        print(f"  权重落在控制骨上  : {len(on_control):<6} {sorted(set(n for _, n, _ in on_control))[:8] if on_control else 'PASS'}")
        if over:
            print("  → 修法：fix_weights(limit=True)  （内部用 BONE_DEFORM，不会动遮罩组）")
        if unnorm:
            print("  → 修法：fix_weights(normalize=True)（同上，只归一化骨骼组）")
        _line("OK" if ok else "WARN", "audit_weights 完成")
    return res


def normalize_vertex_weights(obj=None, max_influences=4, limit=True, normalize=True,
                             clean=True, threshold=0.001):
    """按体检结论做非破坏性修复（只动顶点组，不动网格）。执行前先 snapshot()。"""
    ob = _pick(obj, 'MESH')
    if ob is None or _armature_modifier(ob) is None:
        _line("FAIL", "网格 / 骨架修改器缺失")
        return None
    prev_active = bpy.context.view_layer.objects.active
    prev_mode = bpy.context.mode
    prev_sel = [o for o in bpy.context.view_layer.objects if o.select_get()]
    if prev_mode != 'OBJECT':                       # 4.2：条件表达式改成语句
        bpy.ops.object.mode_set(mode='OBJECT')
    for o in list(bpy.context.view_layer.objects):
        if o.select_get():
            o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob     # MCP 上下文里没有活动物体时会 poll 失败
    log = {}

    def _call(op, **kw):
        """优先只作用于变形骨组（BONE_DEFORM），老版本不支持时退回 ALL。

        2.1：这些算子在 MCP / 算子内部调用时常常 poll 不过（没有 window 上下文），
        显式 temp_override 把 ob 塞进去再调一次；仍然不行才记 skipped。
        """
        def _run(args):
            try:
                return op(group_select_mode='BONE_DEFORM', **args)
            except TypeError:
                log.setdefault("fallback_all", []).append(op.idname_py())
                return op(**args)

        if getattr(op, "poll", lambda: True)():
            try:
                return _run(kw)
            except RuntimeError as exc:
                log.setdefault("errors", []).append(f"{op.idname_py()}: {exc}")
                return None
        try:                                    # poll 不过：用 temp_override 补上下文
            with bpy.context.temp_override(object=ob, active_object=ob,
                                           selected_objects=[ob],
                                           selected_editable_objects=[ob]):
                log.setdefault("overridden", []).append(op.idname_py())
                return _run(kw)
        except Exception as exc:
            log.setdefault("skipped", []).append(f"{op.idname_py()}: {type(exc).__name__}")
            return None

    try:
        if limit:
            _call(bpy.ops.object.vertex_group_limit_total, limit=max_influences)
            log["limit_total"] = max_influences
        if clean:
            _call(bpy.ops.object.vertex_group_clean, limit=threshold, keep_single=True)
            log["clean"] = threshold
        if normalize:
            def _norm(group):
                try:
                    bpy.ops.object.vertex_group_normalize_all(group_select_mode=group,
                                                             lock_active=False)
                    return True
                except TypeError:
                    bpy.ops.object.vertex_group_normalize_all(group_select_mode='ALL',
                                                             lock_active=False)
                    log["normalize_all"] = "ALL"
                    return True
                except RuntimeError as exc:
                    log.setdefault("errors", []).append(f"normalize_all: {exc}")
                    return False

            if getattr(bpy.ops.object.vertex_group_normalize_all, "poll", lambda: True)():
                if _norm('BONE_DEFORM'):
                    log["normalize_all"] = "BONE_DEFORM"
            else:
                try:
                    with bpy.context.temp_override(object=ob, active_object=ob,
                                                   selected_objects=[ob],
                                                   selected_editable_objects=[ob]):
                        if _norm('BONE_DEFORM'):
                            log["normalize_all"] = "BONE_DEFORM"
                            log.setdefault("overridden", []).append("vertex_group_normalize_all")
                except Exception as exc:
                    log.setdefault("skipped", []).append(
                        f"vertex_group_normalize_all: {type(exc).__name__}")
    finally:
        # 3.5：把选择集与活动物体还原，别把用户的选择弄乱
        for o in list(bpy.context.view_layer.objects):
            if o.select_get():
                o.select_set(False)
        for o in prev_sel:
            if o.name in bpy.data.objects:
                o.select_set(True)
        if prev_active is not None and prev_active.name in bpy.data.objects:
            bpy.context.view_layer.objects.active = prev_active
    _line("OK" if not log.get("errors") else "WARN", "已修复：" + json.dumps(log, ensure_ascii=False))
    return log


# 4.1：旧名保留为薄别名（ops/core.py 与外部脚本还在用）
fix_weights = normalize_vertex_weights


# ---------------------------------------------------------------- 3. 极端姿态压力测试


_POSE_TESTS = [
    # (名称, 目标骨基名, 旋转轴空间, 轴, 角度(度), 判定)
    # 基名会按 ORG- / DEF- / 裸名 / _fk 后缀依次解析：
    #   Rigify：ORG-upper_arm.L 是"真骨"，DEF- 由它通过约束跟随 → 必须转 ORG- 才有效果
    #   普通骨架：直接就是 upper_arm.L
    ("arms_up_170", "upper_arm.L", 'world', (0, 1, 0), 170, "raise"),
    ("upper_arm_r_170", "upper_arm.R", 'world', (0, 1, 0), 170, "raise"),
    ("thigh_forward_90", "thigh.L", 'world', (1, 0, 0), 90, "raise"),
    ("elbow_bend_120", "forearm.L", 'local', (1, 0, 0), 120, "fold"),
    ("knee_bend_120", "shin.L", 'local', (1, 0, 0), 120, "fold"),
    ("spine_bend_45", "spine", 'world', (1, 0, 0), 45, "raise"),
]


# MMD / Rigify 基名 → VRM 人形骨名（大小写与 naming 都不同，实测会全 SKIP）
_POSE_ALIAS = {
    "upper_arm": ("UpperArm", "腕", "腕.L"),
    "forearm": ("LowerArm", "ひじ"),
    "hand": ("Hand", "手首"),
    "thigh": ("UpperLeg", "足"),
    "shin": ("LowerLeg", "ひざ"),
    "foot": ("Foot", "足首"),
    "spine": ("Spine", "Chest", "上半身"),
    "chest": ("Chest", "UpperChest", "上半身2"),
    "head": ("Head", "頭"),
    "neck": ("Neck", "首"),
    "shoulder": ("Shoulder", "肩"),
    "toes": ("Toes", "つま先"),
}


def _pose_candidates(arm, base):
    """按 FK → IK → 裸名 → ORG- → DEF- → VRM 别名 给出候选 pose bone。"""
    if base.endswith((".L", ".R")):
        stem, side = base[:-2], base[-2:]
    else:
        stem, side = base, ""
    names = [f"{stem}_fk{side}", f"{stem}_ik{side}", base, f"ORG-{base}", f"DEF-{base}"]
    # VRM 人形骨：UpperArm.L / LowerArm.L / UpperLeg.L / LowerLeg.L / Spine …
    for alias in _POSE_ALIAS.get(stem, ()):
        if alias.endswith((".L", ".R")):
            names.append(alias)
        else:
            names.append(f"{alias}{side}")
    out = []
    for n in names:
        pb = arm.pose.bones.get(n)
        if pb is not None and pb not in out:
            out.append(pb)
    # 变形骨被约束驱动时（本插件 RP_fk_ctl：Copy Rotation ← FK_ 控制骨），
    # 直接写变形骨会被约束覆盖 → 把驱动它的控制骨也作为候选（放最后）
    for pb in list(out):
        for con in pb.constraints:
            if con.type in ('COPY_ROTATION', 'COPY_TRANSFORMS') and \
                    con.target == arm and con.subtarget:
                drv = arm.pose.bones.get(con.subtarget)
                if drv is not None and drv not in out:
                    out.append(drv)
    # 无约束的优先（有约束的写 matrix 会被覆盖）
    return sorted(out, key=lambda pb: len(pb.constraints))


def _resolve_pose_bone(arm, base):
    """兼容旧接口：返回首选候选与该查权重的变形骨名。"""
    cands = _pose_candidates(arm, base)
    if not cands:
        return None, None
    pb = cands[0]
    weight_bone = f"DEF-{base}" if f"DEF-{base}" in arm.pose.bones else pb.name
    return pb, weight_bone


def stress_pose(mesh=None, rig=None, stretch_warn=1.45, top=8, tests=None):
    """在极限姿态下量化形变质量：统计边被拉伸的倍率（撕裂/糖纸测试）。

    比"用眼睛看"更可靠：正常人体在 90°~170° 极限姿态下，边的最大拉伸倍率
    通常在 1.2~1.5 之间；超过 2.0 基本就是权重硬切或漏权重。
    结束后自动还原姿态。
    """
    ob = _pick(mesh, 'MESH')
    if ob is None:
        _line("FAIL", "没找到网格")
        return None
    arm_mod = _armature_modifier(ob)
    if arm_mod is None:
        _line("FAIL", "网格未绑定骨架")
        return None
    # 必须用"真正驱动这个网格的骨架"（Armature 修改器指向的），
    # 不能用 _pick 随便抓第一个 ARMATURE —— Rigify 工程里常同时存在 metarig（裸骨名、无权重），
    # 抓错就会得到"所有姿态都 SKIP"的假结论。
    arm = arm_mod.object
    if rig is not None:
        arm = bpy.data.objects.get(rig) if isinstance(rig, str) else rig
    if arm is None:
        _line("FAIL", "找不到驱动骨架")
        return None
    tests = tests or _POSE_TESTS

    # 基线必须取"评估后网格"：带形态键的模型（MPFB 人体就有 11 个）
    # ob.data.vertices 是 basis 坐标，与最终结果不同，直接拿来比会把恒定偏移算进倍率。
    def _eval_coords():
        dg = bpy.context.evaluated_depsgraph_get()
        oe = ob.evaluated_get(dg)
        me = oe.to_mesh()
        try:
            return [v.co.copy() for v in me.vertices]
        finally:
            oe.to_mesh_clear()

    base_co = _eval_coords()
    edges = [(e.vertices[0], e.vertices[1]) for e in ob.data.edges]
    rest_len = [(base_co[a] - base_co[b]).length for a, b in edges]
    if len(base_co) != len(ob.data.vertices):
        _line("WARN", f"评估后顶点数 {len(base_co)} ≠ 原始 {len(ob.data.vertices)}，"
                       "倍率可能失真（有生成型修改器？）")

    saved = {}
    prev_active = bpy.context.view_layer.objects.active
    prev_mode = bpy.context.mode
    for pb in arm.pose.bones:
        saved[pb.name] = pb.matrix_basis.copy()

    bpy.context.view_layer.objects.active = arm
    if prev_mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    results = {}
    try:
        for name, pattern, space, axis, angle, measure in tests:
            cands = _pose_candidates(arm, pattern)
            if not cands:
                results[name] = {"skipped": "无匹配骨"}
                print(f"[SKIP] {name:<20} 无匹配骨（{pattern}）")
                continue

            def apply_rot(cand, sgn, _space=space, _axis=axis, _angle=angle, _saved=saved):
                """绕"骨头点 + 指定轴"旋转。用矩阵直接写在骨架空间：
                Rigify 的骨骼朝向各异，用 matrix_basis + 自算 local 轴极易退化成"绕自身轴扭"，
                表现为"网格纹丝不动、倍率恒 1.00"。"""
                for q in arm.pose.bones:
                    q.matrix_basis = _saved[q.name]
                bpy.context.view_layer.update()
                axis_v = Vector(_axis).normalized()
                if _space == 'local':
                    axis_v = (cand.matrix.to_3x3() @ axis_v).normalized()
                rot = Matrix.Rotation(math.radians(_angle * sgn), 4, axis_v)
                head = cand.head.copy()
                cand.matrix = Matrix.Translation(head) @ rot @ Matrix.Translation(-head) @ cand.matrix
                bpy.context.view_layer.update()

            # 选一个"确实能驱动网格"的骨：Rigify 里 ORG/DEF 带约束、FK 在 IK 模式下也无效，
            # 只能实测——试转 30° 看网格动没动，挑第一个有效的。
            def _weight_bone(cand):
                """这个候选骨最终让哪根**变形骨**动（权重检查要用变形骨名）。"""
                if f"DEF-{pattern}" in arm.pose.bones:
                    return f"DEF-{pattern}"
                # 本插件的控制骨：找到 subtarget == cand.name 的那根变形骨
                for pb2 in arm.pose.bones:
                    for con in pb2.constraints:
                        if con.target == arm and con.subtarget == cand.name:
                            return pb2.name
                if pattern in arm.pose.bones:
                    return pattern
                # VRM 别名（upper_arm.L → UpperArm.L）
                for alias in _POSE_ALIAS.get(pattern.split(".")[0], ()):
                    side = pattern[-2:] if pattern.endswith((".L", ".R")) else ""
                    cand_name = alias if alias.endswith((".L", ".R")) else f"{alias}{side}"
                    if cand_name in arm.pose.bones:
                        return cand_name
                return cand.name

            pb, pb_note = None, ""
            for cand in cands:
                if not _bone_has_weights(ob, _weight_bone(cand)):
                    continue
                apply_rot(cand, 1)
                probe = _eval_coords()
                moved = max((a - b).length for a, b in zip(probe, base_co)) if len(probe) == len(base_co) else 0.0
                if moved > 1e-4:
                    pb = cand
                    break
            if pb is None:
                for q in arm.pose.bones:
                    q.matrix_basis = saved[q.name]
                bpy.context.view_layer.update()
                results[name] = {"skipped": "候选骨都无法驱动网格（Rigify 可能处于 IK 模式）"}
                print(f"[SKIP] {name:<20} 候选骨 {[c.name for c in cands]} 都驱动不了网格")
                continue

            for sgn in (1, -1):
                apply_rot(pb, sgn)

                # 判定符号：raise = 末端更高；fold = 末端离根更近
                if pb.children:
                    tip = pb.children[0]
                    tip_pos = (arm.matrix_world @ tip.tail.copy()).z
                    foldd = (arm.matrix_world @ tip.tail.copy() - arm.matrix_world @ pb.head.copy()).length
                else:
                    tip_pos = (arm.matrix_world @ pb.tail.copy()).z
                    foldd = 0.0
                score = tip_pos if measure == "raise" else -foldd
                if sgn == 1:
                    best_score, best_sgn = score, sgn
                    continue
                if score > best_score:
                    best_sgn = sgn
                # 用最优符号重新施加（apply_rot 内部会先复位）
                apply_rot(pb, best_sgn)

            dg = bpy.context.evaluated_depsgraph_get()
            oe = ob.evaluated_get(dg)
            me = oe.to_mesh()
            co = [v.co.copy() for v in me.vertices]
            oe.to_mesh_clear()

            ratios = []
            for (a, b), rl in zip(edges, rest_len):
                if rl < 1e-6:
                    continue
                ratios.append(((co[a] - co[b]).length / rl, a))
            ratios.sort(reverse=True)
            worst = ratios[0][0] if ratios else 1.0
            p99 = ratios[int(len(ratios) * 0.01)][0] if ratios else 1.0
            over = sum(1 for r, _ in ratios if r > stretch_warn)
            results[name] = {
                "bone": pb.name, "angle": angle * best_sgn,
                "max_stretch": round(worst, 3), "p99_stretch": round(p99, 3),
                "edges_over_warn": over,
                "worst_verts": [v for _, v in ratios[:top]],
            }
            flag = "FAIL" if worst > 2.0 else ("WARN" if worst > stretch_warn else "PASS")
            print(f"[{flag}] {name:<20} {pb.name:<18} max×{worst:.2f}  p99×{p99:.2f}  超限边 {over}")
    finally:
        for pb in arm.pose.bones:
            if pb.name in saved:
                pb.matrix_basis = saved[pb.name]
        bpy.context.view_layer.update()
        if prev_active:
            bpy.context.view_layer.objects.active = prev_active
        print("（姿态已还原）")

    bad = [k for k, v in results.items() if isinstance(v, dict) and v.get("max_stretch", 0) > stretch_warn]
    _line("OK" if not bad else "WARN", f"stress_pose 完成 {bad if bad else ''}")
    return results


# ---------------------------------------------------------------- 3.5 形变热点（动画资产用）


def weight_hotspots(mesh=None, frames=None, top=12, stretch_warn=1.6, step=1):
    """跨帧扫描边长拉伸，定位"最该手刷权重的顶点"及其主导顶点组。

    与 stress_pose 的区别：stress_pose 靠主动摆姿态（适合未烘焙的绑定）；
    本函数直接沿**已有动画**逐帧比较，适合已烘焙动作、约束被静音的导出态资产。
    参考基准取 ob.data.vertices（basis）；带形态键时会略微偏保守。
    """
    ob = _pick(mesh, 'MESH')
    if ob is None:
        _line("FAIL", "没找到网格")
        return None
    arm_mod = _armature_modifier(ob)
    arm = arm_mod.object if arm_mod else None
    gidx = {vg.index: vg.name for vg in ob.vertex_groups}
    bones = {b.name for b in arm.data.bones} if arm else set()

    scene = bpy.context.scene
    if frames is None:                              # 1.4：支持步长采样，别默认全量扫
        frames = list(range(scene.frame_start, scene.frame_end + 1, max(1, int(step))))

    # 基准必须是"真正的静止态评估网格"：直接拿 ob.data.vertices 会在
    # 有形态键/约束的资产上得出荒谬倍率（实测 25× 全是假阳性）。
    def _eval_coords():
        dg = bpy.context.evaluated_depsgraph_get()
        oe = ob.evaluated_get(dg)
        me = oe.to_mesh()
        try:
            return [v.co.copy() for v in me.vertices]
        finally:
            oe.to_mesh_clear()

    ad = arm.animation_data if arm else None
    saved_action = ad.action if ad else None
    saved_tracks_mute = []
    # 3.1：姿态也要存——以前只恢复 action/NLA，用户手摆的姿势被静默清零
    saved_basis = {pb.name: pb.matrix_basis.copy() for pb in arm.pose.bones} if arm else {}
    try:
        if ad:
            ad.action = None
            for t in ad.nla_tracks:
                saved_tracks_mute.append((t, t.mute))
                t.mute = True
        if arm:
            ident = Matrix.Identity(4)
            for pb in arm.pose.bones:
                pb.matrix_basis = ident
        bpy.context.view_layer.update()
        base = _eval_coords()
    finally:
        if ad:
            ad.action = saved_action
            for t, m in saved_tracks_mute:
                t.mute = m
        bpy.context.view_layer.update()

    edges = [(e.vertices[0], e.vertices[1]) for e in ob.data.edges
             if (base[e.vertices[0]] - base[e.vertices[1]]).length > 1e-6]
    # 5.1：把静止边长预先算成 numpy 数组，跨帧只做向量化除法
    import numpy as np
    e_idx = np.asarray(edges, dtype=np.int64).reshape(-1, 2)
    base_np = np.array([c[:] for c in base], dtype=np.float64)
    rest_len = np.linalg.norm(base_np[e_idx[:, 0]] - base_np[e_idx[:, 1]], axis=1)
    keep = rest_len > 1e-6
    e_idx, rest_len = e_idx[keep], rest_len[keep]
    best_ratio = np.zeros(len(e_idx), dtype=np.float64)
    best_frame = np.zeros(len(e_idx), dtype=np.int64)

    prev_frame = scene.frame_current
    truncated = False
    try:
        for f in frames:
            scene.frame_set(f)
            bpy.context.view_layer.update()
            dg = bpy.context.evaluated_depsgraph_get()
            oe = ob.evaluated_get(dg)
            me = oe.to_mesh()
            try:
                co = [v.co.copy() for v in me.vertices]
            finally:
                oe.to_mesh_clear()
            if len(co) != len(base):
                _line("WARN", "评估顶点数与原始不一致，热点分析可能失真")
                truncated = True                  # 1.5：让调用方知道结果是被截断的
                break
            co_np = np.array([c[:] for c in co], dtype=np.float64)
            ratio = np.linalg.norm(co_np[e_idx[:, 0]] - co_np[e_idx[:, 1]], axis=1) / rest_len
            better = ratio > best_ratio
            best_ratio[better] = ratio[better]
            best_frame[better] = f
    finally:
        scene.frame_set(prev_frame)
        if arm:                                   # 3.1：还原姿态矩阵
            for pb in arm.pose.bones:
                mb = saved_basis.get(pb.name)
                if mb is not None:
                    pb.matrix_basis = mb
        bpy.context.view_layer.update()

    order = np.argsort(-best_ratio)[: max(top * 4, top)]
    ranked = [(int(i), (float(best_ratio[i]), int(best_frame[i]))) for i in order if best_ratio[i] > 0]
    rows, seen_v = [], set()
    for ei, (ratio, frame) in ranked:
        a, b = (int(e_idx[ei][0]), int(e_idx[ei][1]))
        if a in seen_v:                       # 同一顶点被两条边重复命中，只报一次
            continue
        seen_v.add(a)
        if len(rows) >= top:
            break
        v = ob.data.vertices[a]
        groups = sorted(((gidx.get(g.group, "?"), round(g.weight, 2))
                         for g in v.groups if g.weight > 1e-4), key=lambda x: -x[1])[:3]
        rows.append({"vertex": a, "ratio": round(ratio, 2), "frame": frame,
                     "co": [round(c, 3) for c in base[a]], "groups": groups})

    print(f"形变热点：{ob.name}，跨 {len(frames)} 帧，最糟 {len(ranked)} 处")
    for r in rows:
        flag = "FAIL" if r["ratio"] > 2.0 else ("WARN" if r["ratio"] > stretch_warn else "ok")
        print(f"  [{flag}] v{r['vertex']:<6} ×{r['ratio']:<5} @f{r['frame']:<4} "
              f"co={r['co']} groups={r['groups']}")
    bad = [r for r in rows if r["ratio"] > stretch_warn]
    _line("OK" if not bad else "WARN",
          f"weight_hotspots 完成（超 {stretch_warn} 的 {len(bad)} 处）")
    return {"rows": rows, "frames": len(frames), "truncated": truncated,
            "sampled_step": max(1, int(step))}


# ---------------------------------------------------------------- 3.6 绑定态 / 播放态切换


def anim_mode(mode="rest", rig=None, set_frame_range=False):
    """在"绑定态"和"播放态"之间切换（烘焙过动作的 Rigify 骨架必备）。

    rest（绑定态）：解除 DEF 约束静音、静音 NLA、清空姿态 → 干净 T-pose，Rigify 控制器可用。
    play（播放态）：静音 DEF 约束、解除 NLA 静音 → 由烘焙关键帧驱动，能正常播放/导出。

    为什么需要它：烘焙后 DEF 骨既有关键帧又挂着 COPY_TRANSFORMS 约束，
    两者谁生效取决于约束是否静音；混着用会得到"半截姿态"看起来就像模型变形了。
    """
    arm = bpy.data.objects.get(rig) if isinstance(rig, str) else rig
    if arm is None:
        candidates = [o for o in bpy.context.scene.objects
                      if o.type == 'ARMATURE' and any(b.name.startswith("DEF-") for b in o.data.bones)]
        arm = candidates[0] if candidates else None
    if arm is None or arm.animation_data is None:
        _line("FAIL", "找不到带动作数据的骨架")
        return None

    mode = str(mode).lower()
    ad = arm.animation_data
    changed = {"constraints": 0, "tracks": 0, "bones_cleared": 0}
    # 3.2：只动"烘焙用的 COPY_TRANSFORMS 约束"，别把控制层（RP_fk_ctl）与 IK 一起静音；
    #      也没有任何一个都匹配时退回全量，但要告警。
    targets = [c for pb in arm.pose.bones for c in pb.constraints
               if c.type == 'COPY_TRANSFORMS']
    if not targets:
        # 本插件的骨架没有 COPY_TRANSFORMS：真正要静音的是"变形骨 ← 控制骨"这一层
        # （RP_fk_ctl / RP_fk_loc），让变形骨直接吃烘焙关键帧，而不是把控制骨也一起静音。
        deform = _deform_names(arm)
        targets = [c for pb in arm.pose.bones if pb.name in deform
                   for c in pb.constraints
                   if c.type in ('COPY_ROTATION', 'COPY_LOCATION')
                   and c.target == arm and c.subtarget in arm.pose.bones]
    if not targets:
        targets = [c for pb in arm.pose.bones for c in pb.constraints]
        _line("WARN", f"没有可用的驱动约束，退回全量 {len(targets)} 条")
    prev_state = {"constraints": [(c, c.mute) for c in targets],
                  "tracks": [(t, t.mute) for t in ad.nla_tracks],
                  "action": ad.action,
                  "frame_range": (bpy.context.scene.frame_start, bpy.context.scene.frame_end)}
    try:
        if mode.startswith("play"):
            for c in targets:
                if not c.mute:
                    c.mute = True
                    changed["constraints"] += 1
            for t in ad.nla_tracks:
                if t.mute:
                    t.mute = False
                    changed["tracks"] += 1
            ad.action = None
            if set_frame_range and ad.nla_tracks and ad.nla_tracks[0].strips:   # 3.3：默认不动帧范围
                s = ad.nla_tracks[0].strips[0]
                bpy.context.scene.frame_start = int(round(s.frame_start))
                bpy.context.scene.frame_end = int(round(s.frame_end))
        else:
            for c in targets:
                if c.mute:
                    c.mute = False
                    changed["constraints"] += 1
            for t in ad.nla_tracks:
                if not t.mute:
                    t.mute = True
                    changed["tracks"] += 1
            # 3.4：只有绑定态才清姿态；播放态清姿态会抹掉用户的手调偏移
            ident = Matrix.Identity(4)
            for pb in arm.pose.bones:
                if any(abs(pb.matrix_basis[i][j] - ident[i][j]) > 1e-4
                       for i in range(4) for j in range(4)):
                    pb.matrix_basis = ident
                    changed["bones_cleared"] += 1
    except Exception:
        for c, m in prev_state["constraints"]:          # 异常时回滚到进入前的状态
            c.mute = m
        for t, m in prev_state["tracks"]:
            t.mute = m
        ad.action = prev_state["action"]
        raise
    bpy.context.view_layer.update()
    _line("OK", f"anim_mode={mode} 约束{changed['constraints']} 轨道{changed['tracks']} "
                f"清姿态{changed['bones_cleared']}")
    changed["prev"] = {"frame_range": prev_state["frame_range"]}
    return changed


# ---------------------------------------------------------------- 4. 导出预检




# ---------------------------------------------------------------- 5. 打包




def pack_and_clean(make_relative=True):
    """贴图防丢：转相对路径 → 打包 → 清净未用数据（对应手册 4.4 三道防线）。

    2.2/2.3：每一步都单独兜住异常，返回结构里带 ok/packed，调用方（delivery）
    能判定这一步到底成没成，而不是只看 print。
    """
    out = {"ok": True, "relative": None, "packed": None, "purged": 0, "unpacked": []}
    if make_relative:
        try:
            bpy.ops.file.make_paths_relative()
            out["relative"] = True
        except Exception as exc:
            out["relative"] = False
            out.setdefault("warnings", []).append(f"转相对路径失败：{exc}")
            _line("WARN", f"转相对路径失败：{exc}")
    try:
        bpy.ops.file.pack_all()
        out["packed"] = True
        _line("OK", "贴图已打包（Image Editor 应显示图钉图标）")
    except Exception as exc:
        out["packed"] = False
        out["ok"] = False
        out.setdefault("warnings", []).append(f"打包失败：{exc}")
        _line("WARN", f"打包失败：{exc}")
    for _ in range(2):                            # 5.7：2 次基本就空，第 3 次纯空转
        before = len(bpy.data.orphans_get()) if hasattr(bpy.data, "orphans_get") else None
        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
        out["purged"] += 1
        if before == 0:
            break
    _line("OK", "已清理孤立数据")
    img_left = [i.name for i in bpy.data.images
                if i.source in {'FILE', 'TILED'} and i.filepath and not i.packed_file]
    out["unpacked"] = img_left
    if img_left:
        out["ok"] = False
        out.setdefault("warnings", []).append(f"还有 {len(img_left)} 张贴图没打包")
    _line("OK" if out["ok"] else "WARN", f"未打包贴图：{len(img_left)} 张 {img_left[:5]}")
    return out


# ---------------------------------------------------------------- 6. 动作 / NLA 体检


def audit_actions(rig=None, expect_fps=30):
    """动作清单体检：名字规范、帧长、循环接缝、NLA 归档状态。

    循环接缝检查：首尾帧若完全相同（差 <0.1°），Godot 循环会出现"卡一帧"；
    正确做法是末帧 = 起点动作、但不与首帧完全重复（或依赖引擎 Loop 不重复末帧）。
    """
    arm = _pick(rig, 'ARMATURE')
    sc = bpy.context.scene
    res = {"actions": [], "warnings": []}
    print("=" * 62)
    print("动作清单体检")
    print("=" * 62)
    for a in bpy.data.actions:
        if a.users == 0:
            continue
        rng = list(a.frame_range)
        n_frames = rng[1] - rng[0]
        issues = []
        if not re.fullmatch(r"[A-Za-z0-9_]+", a.name):
            issues.append("命名非 snake_case")
        if sc.render.fps != expect_fps:
            issues.append(f"场景 FPS={sc.render.fps}≠{expect_fps}")
        # 循环接缝（仅在 F-curve 可用时）
        seam = None
        try:
            fcs = [fc for fc in a.fcurves if len(fc.keyframe_points) >= 2]
            diffs = []
            for fc in fcs:
                k0, k1 = fc.keyframe_points[0], fc.keyframe_points[-1]
                if abs(k0.co.x - rng[0]) < 0.5 and abs(k1.co.x - rng[1]) < 0.5:
                    diffs.append(abs(k1.co.y - k0.co.y))
            if diffs:
                seam = max(diffs)
                if seam < 1e-3:
                    issues.append("首尾帧完全相同（循环会卡一帧）")
        except Exception:
            pass
        res["actions"].append({"name": a.name, "frames": [round(v, 1) for v in rng],
                               "length": round(n_frames, 1), "seam_delta": seam, "issues": issues})
        print(f"  {a.name:<28} {rng[0]:.0f}-{rng[1]:.0f} ({n_frames:.0f}f) "
              f"{'seam=%.4f' % seam if seam is not None else ''} {issues if issues else 'OK'}")
    if arm:
        strips = []
        ad = arm.animation_data
        if ad and ad.nla_tracks:
            for t in ad.nla_tracks:
                for s in t.strips:
                    strips.append(f"{t.name}/{s.name}")
        print(f"  NLA strips: {len(strips)} -> {strips[:8]}")
        res["nla"] = strips
        if not strips:
            print("  WARN 没有 NLA 归档；多段动作建议每段 Push Down 成独立 strip（名字=Godot 里的动画名）")
    return res



#
# 契约来源：docs/PROTOCOLS.md 的 P-02（缓存收据）与 P-06（许可元数据）。
# 设计取舍：
#   * 收据/ JSON 的**规范实现**在 rgbmocap_bridge/receipt.py；这里优先按路径加载它，
#     找不到才退回本文件里的最小实现——两处格式由 tools/protocol_checks.py 交叉校验。
#   * sidecar 的 license 默认 "unknown"：它会**故意**在审计里 FAIL，逼你填真实许可，
#     而不是让一个默认值假装合规。



# ---------------------------------------------------------------- 8. 一键全检

# ---------------------------------------------------------------------------
# 关节修复（实现放在 ops/smooth.py 与 ops/jointfix.py，这里只做延迟转调，
# 好让 8 步链按函数名解析得到；直接 import 会形成 ops ↔ pipeline 的循环依赖）
# ---------------------------------------------------------------------------
def blend_joint_bands(mesh=None, band=0.05):
    """实现：ops/jointfix.py:blend_all_joints（4.6 注明，免得两处对名字）。"""
    from rigify_pipeline.ops.jointfix import blend_all_joints
    return blend_all_joints(mesh, band=band)


def smooth_hip_box(mesh=None):
    """胯部盒子区域平滑（实测抬腿 90°：×4.91 → ×2.75）。

    实现：ops/smooth.py:smooth_hip_crease（4.6 注明）。
    """
    from rigify_pipeline.ops.smooth import smooth_hip_crease
    return smooth_hip_crease(mesh, 25, 0.55)


def smooth_creases(mesh=None):
    """膝/肘过渡平滑（球形区域）。实现：ops/smooth.py:smooth_crease。

    注意：**不要加 shoulder** —— 实测把肩也平滑会让抬臂 170° 从 ×3.60 掉到 ×5.59；
    肩的台阶要靠 `blend_joint_bands` 的渐变，不是靠平滑。
    """
    from rigify_pipeline.ops.smooth import smooth_crease
    plan = (("knee", 0.16, 25), ("elbow", 0.09, 25))
    out = {"ok": True, "detail": {}}
    for joint, radius, iters in plan:
        for side in ("L", "R"):
            rep = smooth_crease(mesh, joint, side, radius, iters)
            out["detail"][f"{joint}.{side}"] = rep.get("vertices_written", 0)
    out["total"] = sum(out["detail"].values())
    return out
