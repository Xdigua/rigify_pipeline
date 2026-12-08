# -*- coding: utf-8 -*-
"""ops/rig_from_mesh.py —— 只有模型时，现场建骨架并绑定。

「建 IK 骨架 / 建 FK 骨架」报"没找到骨架"就是这种情况：场景里只有网格。
这个算子补齐那一步：MPFB 加标准骨架 → 生成 VRM 骨架 → 迁权重 → 绑定 → 删原骨架。
"""

import bpy

from .base import activate, store, clean_error


def _bbox(mesh):
    from mathutils import Vector
    co = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    xs = [c.x for c in co]; ys = [c.y for c in co]; zs = [c.z for c in co]
    return (min(xs), max(xs)), (min(ys), max(ys)), (min(zs), max(zs))


def _procedural_rig(mesh, name="VRM_Rig"):
    """比例法：按包围盒估关节位置，建 21 骨身体骨架（头/脊柱/四肢），再自动权重。"""
    import bmesh  # noqa: F401
    from mathutils import Vector

    (x0, x1), (y0, y1), (z0, z1) = _bbox(mesh)
    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
    H = z1 - z0
    # 面向判定：脚（最低 8% 高度的点）往哪边伸，人就是朝哪边。Blender 里通常朝 -Y。
    co_all = [(mesh.matrix_world @ v.co) for v in mesh.data.vertices]
    feet = [c for c in co_all if c.z < z0 + 0.08 * H]
    if feet:
        toe_y = sum(c.y for c in feet) / len(feet)
        facing = 1.0 if toe_y > cy else -1.0      # +1: 朝 +Y；-1: 朝 -Y
    else:
        facing = -1.0
    # 人朝 -Y 时，其左手在 +X；朝 +Y 时左手在 -X
    left_sign = 1.0 if facing < 0 else -1.0
    half = max(abs(x1 - cx), abs(x0 - cx))
    # 手腕/指尖：取最外侧那一小撮点的实际位置
    co = [(mesh.matrix_world @ v.co) for v in mesh.data.vertices]
    z_sh = z0 + 0.80 * H
    band = [c for c in co if abs(c.z - z_sh) < 0.10 * H and abs(c.x - cx) > 0.12 * H]
    # 手的位置：整网格最外侧（T/A 形都是手最远），比按肩高取样稳
    mesh_hand = max((abs(c.x - cx) for c in co), default=half)
    hand_x = max(max((abs(c.x - cx) for c in band), default=0.0), mesh_hand * 0.95)
    sh_x = max(half * 0.13, 0.03)
    elb_x = sh_x + (hand_x - sh_x) * 0.48
    z_hip = z0 + 0.52 * H
    z_knee = z0 + 0.28 * H
    z_ankle = z0 + 0.045 * H
    hip_x = max(half * 0.08, 0.02)

    data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    for o in bpy.context.view_layer.objects:
        o.select_set(o is arm)
    bpy.ops.object.mode_set(mode='EDIT')
    eb = data.edit_bones

    def mk(n, head, tail, parent=None):
        b = eb.new(n)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if parent:
            b.parent = eb[parent]
        return b

    mk("Hips", (cx, cy, z_hip), (cx, cy, z_hip + 0.06 * H))
    mk("Spine", (cx, cy, z_hip + 0.06 * H), (cx, cy, z0 + 0.64 * H), "Hips")
    mk("Chest", (cx, cy, z0 + 0.64 * H), (cx, cy, z0 + 0.72 * H), "Spine")
    mk("UpperChest", (cx, cy, z0 + 0.72 * H), (cx, cy, z0 + 0.80 * H), "Chest")
    mk("Neck", (cx, cy, z0 + 0.80 * H), (cx, cy, z0 + 0.87 * H), "UpperChest")
    mk("Head", (cx, cy, z0 + 0.87 * H), (cx, cy, z0 + 0.99 * H), "Neck")
    mk("HeadTop_End", (cx, cy, z0 + 0.99 * H), (cx, cy, z1), "Head")
    for sgn, side in ((left_sign, "L"), (-left_sign, "R")):
        mk(f"Shoulder.{side}", (cx + sgn * sh_x * 0.4, cy, z_sh),
           (cx + sgn * sh_x, cy, z_sh), "UpperChest")
        mk(f"UpperArm.{side}", (cx + sgn * sh_x, cy, z_sh),
           (cx + sgn * elb_x, cy, z_sh * 0.99), f"Shoulder.{side}")
        mk(f"LowerArm.{side}", (cx + sgn * elb_x, cy, z_sh * 0.99),
           (cx + sgn * hand_x * 0.82, cy, z_sh * 0.97), f"UpperArm.{side}")
        mk(f"Hand.{side}", (cx + sgn * hand_x * 0.82, cy, z_sh * 0.97),
           (cx + sgn * hand_x, cy, z_sh * 0.95), f"LowerArm.{side}")
        mk(f"UpperLeg.{side}", (cx + sgn * hip_x, cy, z_hip),
           (cx + sgn * hip_x, cy, z_knee), "Hips")
        mk(f"LowerLeg.{side}", (cx + sgn * hip_x, cy, z_knee),
           (cx + sgn * hip_x, cy, z_ankle), f"UpperLeg.{side}")
        mk(f"Foot.{side}", (cx + sgn * hip_x, cy, z_ankle),
           (cx + sgn * hip_x, cy - facing * -0.06 * H, z0 + 0.012 * H), f"LowerLeg.{side}")
        mk(f"Toes.{side}", (cx + sgn * hip_x, cy - facing * -0.06 * H, z0 + 0.012 * H),
           (cx + sgn * hip_x, cy + 0.11 * H, z0 + 0.008 * H), f"Foot.{side}")

    bpy.ops.object.mode_set(mode='OBJECT')

    # 自动权重：先选中网格，再选中骨架，ARMATURE_AUTO
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    mesh.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    try:
        bpy.ops.object.parent_set(type='ARMATURE_AUTO')
    except Exception:
        pass
    return arm


def _mesh_pose(mesh):
    """按手臂方向判断模型是 T 还是 A：返回 ("t"|"a", 夹角°, 手臂方向)。"""
    import math
    from mathutils import Vector
    co = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    zs = [c.z for c in co]
    z0, z1 = min(zs), max(zs)
    H = z1 - z0
    if H <= 1e-6:
        return "a", 45.0, None
    hand = max(co, key=lambda c: abs(c.x))
    shoulder_z = z0 + 0.80 * H
    band = [c for c in co if abs(c.z - shoulder_z) < 0.035 * H and abs(c.x) > 0.05 * H]
    if not band:
        return "a", 45.0, None
    # 肩关节 ≈ 最靠近身体的那些点
    sh = min(band, key=lambda c: abs(c.x))
    d = (hand - sh)
    if d.length < 1e-6:
        return "a", 45.0, None
    d.normalize()
    ang = math.degrees(math.acos(max(-1.0, min(1.0, abs(d.x)))))
    return ("t" if ang < 18.0 else "a"), ang, d


def _template_rig(mesh, name="VRM_Rig", pose="a"):
    """临时生成一个标准人体，取它的 65 骨位置，按目标网格包围盒缩放后建骨。"""
    from ..pipeline import make_vrm_human as MK
    from mathutils import Matrix, Vector

    before = set(bpy.data.objects)
    rep = MK.make_vrm_human(["--pose", str(pose)])
    t_rig = bpy.data.objects.get(rep.get("vrm_rig") or "")
    t_mesh = None
    if t_rig is not None:
        t_mesh = next((o for o in bpy.data.objects if o.type == 'MESH' and any(
            md.type == 'ARMATURE' and md.object is t_rig for md in o.modifiers)), None)
    if t_rig is None or t_mesh is None:
        return None, "临时人体生成失败"

    # 模板骨（世界坐标，含父子关系）
    bones = []
    for b in t_rig.data.bones:
        head = t_rig.matrix_world @ Vector(b.head_local)
        tail = t_rig.matrix_world @ Vector(b.tail_local)
        zaxis = (b.matrix_local.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
        bones.append((b.name, head, tail, b.parent.name if b.parent else None,
                      b.use_deform, zaxis))

    tco = [t_mesh.matrix_world @ v.co for v in t_mesh.data.vertices]
    # 拓扑一致（顶点数相同）时，记下模板权重，稍后整体搬到目标网格
    t_weights = None
    if len(t_mesh.data.vertices) == len(mesh.data.vertices):
        gnames = [g.name for g in t_mesh.vertex_groups]
        t_weights = []
        for v in t_mesh.data.vertices:
            t_weights.append({gnames[g.group]: g.weight for g in v.groups if g.weight > 1e-4})
    tz0, tz1 = min(c.z for c in tco), max(c.z for c in tco)
    tx = (min(c.x for c in tco) + max(c.x for c in tco)) * 0.5
    ty = (min(c.y for c in tco) + max(c.y for c in tco)) * 0.5

    # 删掉临时人体
    for o in list(bpy.data.objects):
        if o not in before:
            bpy.data.objects.remove(o, do_unlink=True)

    # 目标网格包围盒
    uco = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    uz0, uz1 = min(c.z for c in uco), max(c.z for c in uco)
    ux = (min(c.x for c in uco) + max(c.x for c in uco)) * 0.5
    uy = (min(c.y for c in uco) + max(c.y for c in uco)) * 0.5
    sc = (uz1 - uz0) / max(tz1 - tz0, 1e-6)

    def fit_scale(p):
        return Vector((ux + (p.x - tx) * sc, uy + (p.y - ty) * sc, uz0 + (p.z - tz0) * sc))

    mesh_pt = None
    if t_weights is not None:
        from mathutils import kdtree
        kd = kdtree.KDTree(len(tco))
        for i, c in enumerate(tco):
            kd.insert(c, i)
        kd.balance()

        def mesh_pt(p):
            _co, idx, _d = kd.find(p)
            if idx is None or idx >= len(uco):
                return fit_scale(p)
            return uco[idx]

        def fit(p):
            return mesh_pt(p)
    else:
        def fit(p):
            return fit_scale(p)

    data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(arm)
    arm.matrix_world = Matrix.Identity(4)
    bpy.context.view_layer.objects.active = arm
    for o in bpy.context.view_layer.objects:
        o.select_set(o is arm)
    bpy.ops.object.mode_set(mode='EDIT')
    eb = data.edit_bones
    made = {}
    for bname, head, tail, _parent, use_deform, zaxis in bones:
        b = eb.new(bname)
        b.head = fit(head)
        b.tail = fit(tail)
        # 关键：沿用模板的本地 Z 朝向，手指本地 X 才是真正的弯曲轴
        try:
            b.align_roll(zaxis)
        except Exception:
            pass
        b.use_deform = use_deform
        made[bname] = b
    for bname, _h, _t, parent, _d, _roll in bones:
        if parent and parent in made:
            made[bname].parent = made[parent]
    bpy.ops.object.mode_set(mode='OBJECT')

    how = "模板缩放"
    if t_weights is not None:
        # 顶点一一对应 → 把模板权重搬过来，但**只搬新骨架里存在的骨**
        bone_names = {b.name for b in arm.data.bones}
        for gname in {n for d in t_weights for n in d if n in bone_names}:
            if gname not in mesh.vertex_groups:
                mesh.vertex_groups.new(name=gname)
        dropped = 0
        orphans = []
        for i, d in enumerate(t_weights):
            if i >= len(mesh.data.vertices):
                break
            keep = {n: w for n, w in d.items() if n in bone_names}
            if not keep:
                orphans.append(i)
                continue
            tot = sum(keep.values()) or 1.0
            dropped += len(d) - len(keep)
            for gname, w in keep.items():
                mesh.vertex_groups[gname].add([i], w / tot, 'REPLACE')

        # 没权重可搬的顶点：按最近骨补满权重（不能留空，否则会撕出碎片）
        if orphans:
            segs = []
            for b in arm.data.bones:
                if not b.use_deform:
                    continue
                segs.append((b.name,
                             arm.matrix_world @ b.head_local,
                             arm.matrix_world @ b.tail_local))
            for i in orphans:
                pt = mesh.matrix_world @ mesh.data.vertices[i].co
                best, bd = None, 1e9
                for name, a, c in segs:
                    ab = c - a
                    t = 0.0 if ab.length_squared < 1e-12 else \
                        max(0.0, min(1.0, (pt - a).dot(ab) / ab.length_squared))
                    d2 = (pt - (a + ab * t)).length
                    if d2 < bd:
                        best, bd = name, d2
                if best:
                    if best not in mesh.vertex_groups:
                        mesh.vertex_groups.new(name=best)
                    mesh.vertex_groups[best].add([i], 1.0, 'REPLACE')
        # 清掉没有对应骨的残留组（否则归一化会把它们算进去）
        for vg in list(mesh.vertex_groups):
            if vg.name not in bone_names:
                mesh.vertex_groups.remove(vg)
        # 指尖顶点带 Hand.* 权重会让抓握撕开裂口 → 清掉并归一化
        try:
            finger_keys = ("index", "middle", "ring", "little", "thumb")
            names = {g.index: g.name for g in mesh.vertex_groups}
            hand_gi = {g.index for g in mesh.vertex_groups if g.name in ("Hand.L", "Hand.R")}
            finger_gi = {g.index for g in mesh.vertex_groups
                         if any(k in g.name.lower() for k in finger_keys)}
            # 腕骨位置：离它超过"掌长"的顶点不该再受 Hand 影响
            wrist = {}
            for side in ("L", "R"):
                hb = arm.data.bones.get(f"Hand.{side}")
                if hb:
                    wrist[side] = arm.matrix_world @ hb.head_local
            for v in mesh.data.vertices:
                fw = sum(g.weight for g in v.groups if g.group in finger_gi)
                hw = sum(g.weight for g in v.groups if g.group in hand_gi)
                far = False
                if hw > 0.01 and wrist:
                    pv = mesh.matrix_world @ v.co
                    side = "L" if pv.x >= 0 else "R"
                    w = wrist.get(side)
                    if w is not None and (pv - w).length > 0.09:
                        far = True
                if hw > 0.01 and (fw > 0.05 or far):
                    for g in list(v.groups):
                        if g.group in hand_gi:
                            mesh.vertex_groups[names[g.group]].remove([v.index])
            prev = bpy.context.view_layer.objects.active
            bpy.context.view_layer.objects.active = mesh
            try:
                bpy.ops.object.vertex_group_normalize_all(group_select_mode='ALL',
                                                         lock_active=False)
            except Exception:
                pass
            if prev is not None:
                bpy.context.view_layer.objects.active = prev
        except Exception:
            pass

        md = mesh.modifiers.new("Armature", 'ARMATURE')
        md.object = arm
        md.use_vertex_groups = True
        md.use_deform_preserve_volume = True
        if mesh.parent != arm:
            mw = mesh.matrix_world.copy()
            mesh.parent = arm
            mesh.matrix_parent_inverse = arm.matrix_world.inverted()
            mesh.matrix_world = mw
        how = "模板顶点对应（含权重）"

    if t_weights is None:
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        mesh.select_set(True)
        arm.select_set(True)
        bpy.context.view_layer.objects.active = arm
        try:
            bpy.ops.object.parent_set(type='ARMATURE_AUTO')
        except Exception:
            pass
    return arm, how


def rig_from_mesh(mesh_name=None, bones65=True, pose="auto"):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        sel = [o for o in bpy.context.selected_objects if o.type == 'MESH']
        mesh = sel[0] if sel else None
    if mesh is None:
        return {"ok": False, "error": "没选中模型",
                "hint": "先选中要绑骨的模型，或在 mesh_name 里写名字"}

    # ===== 只支持 T 型站姿：先判姿态，不合格直接拒绝（连"复用已有骨架"也不放行）=====
    _co = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    if _co:
        _zs = [c.z for c in _co]
        _z0, _z1 = min(_zs), max(_zs)
        _H = max(_z1 - _z0, 1e-6)
        _hand = max(_co, key=lambda c: abs(c.x))
        _band = [c for c in _co
                 if abs(c.z - (_z0 + 0.82 * _H)) < 0.04 * _H and abs(c.x) > 0.04 * _H]
        _shoulder = min(_band, key=lambda c: abs(c.x)) if _band else None
        if _shoulder is not None:
            drop = (_shoulder.z - _hand.z) / _H
            if drop > 0.08:
                return {"ok": False,
                        "error": f"模型是 A 型站姿（手比肩低 {drop*100:.0f}% 身高），只支持 T 型",
                        "hint": "先用「建人体」重新生成 T 型，或把手臂抬平（手与肩等高）后再点",
                        "pose": "a", "drop": round(drop, 3), "mesh": mesh.name}

    from ..pipeline import make_vrm_human as MK
    from mathutils import Matrix

    activate(mesh)

    # 已经绑着骨架就别再造一根（否则网格会挂多个修改器，双重变形 → 看起来"反了"）
    bound = [md.object for md in mesh.modifiers
             if md.type == 'ARMATURE' and md.object is not None]
    good = [a for a in bound if sum(1 for b in a.data.bones if b.use_deform) >= 40]
    if good:
        keep = good[0]
        for md in list(mesh.modifiers):
            if md.type == 'ARMATURE' and md.object is not keep:
                mesh.modifiers.remove(md)
        return {"ok": True, "armature": keep.name, "mesh": mesh.name,
                "steps": ["已有骨架，直接复用"],
                "bones": len(keep.data.bones),
                "summary": f"{mesh.name} 已经绑在 {keep.name}（{len(keep.data.bones)} 骨），"
                           f"未重复建骨架；已清掉多余修改器"}

    # 清掉残缺/空的骨架修改器，避免残留
    for md in list(mesh.modifiers):
        if md.type == 'ARMATURE':
            mesh.modifiers.remove(md)

    steps = []
    arm = None

    # ---- A. 试 MPFB（原始 basemesh 才可用）----
    helper_idx = {vg.index for vg in mesh.vertex_groups
                  if vg.name.startswith(("help", "joint", "Helper", "Joint"))}
    has_helpers = bool(helper_idx) and any(
        g.group in helper_idx for v in mesh.data.vertices for g in v.groups)
    if has_helpers:
        try:
            before = set(bpy.data.objects)
            MK.safe_op(bpy.ops.mpfb.add_standard_rig)
            src_rig = next((o for o in bpy.data.objects
                            if o.type == 'ARMATURE' and o not in before), None)
            if src_rig is not None:
                steps.append("MPFB 标准骨架")
                arm, made = MK.build_vrm_rig(mesh, src_rig, name="VRM_Rig")
                arm.matrix_world = Matrix.Identity(4)
                mw = mesh.matrix_world.copy()
                if mesh.parent is not None:
                    mesh.parent = None
                mesh.matrix_world = mw
                MK.cleanup_modifiers(mesh)
                MK.bind_by_name(mesh, arm)
                if mesh.parent is not arm:
                    mw = mesh.matrix_world.copy()
                    mesh.parent = arm
                    mesh.matrix_parent_inverse = arm.matrix_world.inverted()
                    mesh.matrix_world = mw
                steps.append("VRM 骨架 %s（%d 骨）" % (arm.name, len(arm.data.bones)))
                if src_rig.name in bpy.data.objects:
                    bpy.data.objects.remove(src_rig, do_unlink=True)
                    steps.append("删原骨架")
        except Exception:
            arm = None

    # ---- B. MPFB 不可用 → 用同姿态的临时标准人体取骨位，按包围盒缩放 ----
    pose_det, arm_ang, arm_dir = _mesh_pose(mesh)
    # 只支持 T 型站姿：A 型的手臂/手部位置对不上，直接拒绝（不再生成 A 模板）
    # 更稳的判据：手比肩低超过身高 8% → 判为 A 型
    _co = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    _zs = [c.z for c in _co]
    _z0, _z1 = min(_zs), max(_zs)
    _H = max(_z1 - _z0, 1e-6)
    _hand = max(_co, key=lambda c: abs(c.x))
    _band = [c for c in _co if abs(c.z - (_z0 + 0.82 * _H)) < 0.04 * _H and abs(c.x) > 0.04 * _H]
    _shoulder = min(_band, key=lambda c: abs(c.x)) if _band else None
    if _shoulder is not None:
        drop = (_shoulder.z - _hand.z) / _H
        if drop > 0.08:
            return {"ok": False,
                    "error": f"模型是 A 型站姿（手比肩低 {drop*100:.0f}% 身高），只支持 T 型",
                    "hint": "先用「建人体」重新生成 T 型，或把手臂抬平（手与肩等高）后再点",
                    "drop": round(drop, 3), "mesh": mesh.name}

    if arm_ang is not None and arm_ang > 20.0:
        return {"ok": False,
                "error": f"模型是 A 型站姿（手臂与水平夹角 {arm_ang:.0f}°），只支持 T 型",
                "hint": "先把它摆成 T 型：用「建人体」重新生成 T 型，或在编辑/姿态里把手臂抬平后再点",
                "pose_deg": round(arm_ang, 1),
                "mesh": mesh.name}
    use_pose = pose_det if str(pose).lower() in ("auto", "", "none") else str(pose).lower()
    if arm is None:
        try:
            arm, how = _template_rig(mesh, name="VRM_Rig", pose=use_pose)
        except Exception as exc:
            return {"ok": False, "error": f"模板建骨失败：{type(exc).__name__}",
                    "hint": "请用「建模 ▸ 模式：模型 + 骨架」重新生成一次（自带 65 骨）",
                    "steps": steps}
        if arm is None:
            return {"ok": False, "error": "这个模型无法自动建骨",
                    "hint": "请用「建模 ▸ 模式：模型 + 骨架」重新生成一次",
                    "steps": steps}
        steps.append(f"模板骨架（{how}）")

    made65 = None
    if bones65:
        from . import rig_standard
        try:
            made65 = rig_standard.fix(arm.name)
        except Exception:
            made65 = None

    # 匹配度：目标骨上臂方向 vs 网格手臂方向
    match_deg = None
    try:
        import math
        from mathutils import Vector
        if arm_dir is not None:
            best = None
            for name in ("UpperArm.L", "UpperArm.R"):
                b = arm.data.bones.get(name)
                if b is None:
                    continue
                bd = ((arm.matrix_world @ b.tail_local)
                      - (arm.matrix_world @ b.head_local)).normalized()
                a = math.degrees(arm_dir.angle(bd))
                a = min(a, 180.0 - a)
                if best is None or a < best:
                    best = a
            match_deg = round(best, 1) if best is not None else None
    except Exception:
        match_deg = None

    return {"ok": True, "armature": arm.name, "mesh": mesh.name, "steps": steps,
            "bones": len(arm.data.bones),
            "pose_used": use_pose, "pose_detected": pose_det,
            "mesh_arm_deg": round(arm_ang, 1), "match_deg": match_deg,
            "bones65": ({"before": made65.get("before"), "after": made65.get("after")}
                        if made65 else None),
            "summary": "%s 已建骨架 %s（%d 骨）并绑定"
                       % (mesh.name, arm.name, len(arm.data.bones))}


class RP_OT_rig_from_mesh(bpy.types.Operator):
    bl_idname = "rp.rig_from_mesh"
    bl_label = "给模型建骨架"
    bl_description = ("模型还没有骨架时用：现场加 MPFB 标准骨架 → 生成 VRM 骨架 → 迁权重 → 绑定，"
                      "之后「建 IK / 建 FK」才有骨架可用")
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格名", default="")
    pose: bpy.props.EnumProperty(
        name="骨架姿态", default="auto",
        items=[("auto", "自动", "按模型手臂角度自动判断"),
               ("t", "T-Pose", "手臂水平"), ("a", "A-Pose", "手臂下垂")])
    bones65: bpy.props.BoolProperty(name="补齐 65 骨", default=True)

    def execute(self, context):
        rep = rig_from_mesh(self.mesh_name or None, self.bones65, self.pose)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_rig_from_mesh,)
