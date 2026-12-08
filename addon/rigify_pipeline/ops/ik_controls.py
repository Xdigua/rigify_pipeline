# -*- coding: utf-8 -*-
"""ops/ik_controls.py —— 参照 标准 骨架的 IK 控制层（带可视手柄）。

参考：标准 的 Y Bot（`Hips / Spine / Spine1 / Spine2 / Neck / Head /
Shoulder / Arm / ForeArm / Hand / UpLeg / Leg / Foot / ToeBase`，65 骨、armature 缩放 0.01）。

本模块做三件事：
1. **角色识别**：按名字把 MPFB / VRM / 标准 / Rigify 四种命名统一认成 12 个语义角色；
2. **控制骨**：Root / Hips / Spine / Chest / Neck / Head / FootIK / KneePole / HandIK / ElbowPole，
   全部非变形骨，并编入「控制」骨集合；
3. **约束**：腿 = IK(chain 2)+膝盖极向；手 = 可选 IK；躯干/头 = Copy Rotation；
   脚趾、脚掌旋转由 FootIK 骨驱动；极向角用**暴力搜索**算到与静止姿态一致（不靠猜 ±90°）。

手柄（custom shape）：圆环（脚）、方块（根）、菱形（极向）、球（头）、十字（手），
按角色身高比例生成，隐藏在自己的一组 WGTS 里。
"""

import math

import bpy
from mathutils import Vector

from .base import store, activate, pick_armature

CTRL_PREFIX = "CTRL_"
IK_PREFIX = "IK_"
POLE_PREFIX = "POLE_"
WGT_COLLECTION = "RP_Widgets"

# 名字 → 角色（小写匹配，覆盖  / MPFB / VRM / Rigify）
ROLE_PATTERNS = {
    "hips": ("hips", "hips", "pelvis", "hip"),
    "spine": ("spine", "spine", "spine.001", "abdomen"),
    "spine1": ("spine1", "spine1", "spine.002", "chest"),
    "spine2": ("spine2", "spine2", "spine.003", "upperchest"),
    "neck": ("neck", "neck"),
    "head": ("head", "head"),
    "shoulder": ("leftshoulder", "leftshoulder", "shoulder.l", "clavicle.l",
                 "shoulder"),
    "upperarm": ("leftarm", "leftarm", "upperarm.l", "upper_arm.l", "arm.l"),
    "forearm": ("leftforearm", "leftforearm", "lowerarm.l", "forearm.l",
                "lower_arm.l"),
    "hand": ("lefthand", "lefthand", "hand.l"),
    "upleg": ("leftupleg", "leftupleg", "thigh.l", "upperleg.l", "upper_leg.l",
              "upleg.l"),
    "leg": ("leftleg", "leftleg", "shin.l", "lowerleg.l", "lower_leg.l", "calf.l",
            "leg.l"),
    "foot": ("leftfoot", "leftfoot", "foot.l"),
    "toe": ("lefttoe", "lefttoebase", "toe.l", "toebase.l", "toes.l"),
}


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
    return pick_armature()


def _norm(name):
    return name.split(":")[-1].lower()


def _mirror(role_names, side):
    """把 Left 换成 Right（按已识别的左侧骨名做替换）。"""
    out = []
    for n in role_names:
        low = n.lower()
        if side == "R":
            out.append(low.replace("left", "right").replace(".l", ".r")
                       .replace("_l", "_r").replace("l-", "r-"))
        else:
            out.append(low)
    return out


def find_role(arm, role, side=""):
    """按角色取骨名（返回真实名字）。"""
    pats = ROLE_PATTERNS.get(role, ())
    if side:
        pats = tuple(_mirror(pats, side))
    bones = list(arm.data.bones)
    # 1) 精确匹配（去前缀、小写）
    for b in bones:
        low = _norm(b.name)
        if low in pats:
            # 左右过滤
            if side == "L" and "right" in low:
                continue
            if side == "R" and "left" in low:
                continue
            return b.name
    # 2) 包含匹配
    for b in bones:
        low = _norm(b.name)
        for p in pats:
            if p in low:
                if side == "L" and "right" in low:
                    continue
                if side == "R" and "left" in low:
                    continue
                return b.name
    return None


def _body_size(arm):
    """骨架局部单位下的身高与脚底高度（用于手柄尺寸）。"""
    zs = [v[2] for v in [b.head_local for b in arm.data.bones] +
          [b.tail_local for b in arm.data.bones]]
    lo, hi = (min(zs), max(zs)) if zs else (0.0, 1.0)
    return hi - lo, lo


# ---------------------------------------------------------------- 手柄
def _widget(kind, size, collection):
    """按类型生成手柄网格（局部单位）。size = 半径。"""
    import bmesh
    me = bpy.data.meshes.new(f"WGT_{kind}")
    bm = bmesh.new()
    if kind == "circle":
        segs = 24
        for i in range(segs):
            a0 = 2 * math.pi * i / segs
            a1 = 2 * math.pi * (i + 1) / segs
            v0 = bm.verts.new((math.cos(a0) * size, math.sin(a0) * size, 0))
            v1 = bm.verts.new((math.cos(a1) * size, math.sin(a1) * size, 0))
            if i == 0:
                first = v0
            bm.edges.new((v0, v1))
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    elif kind == "square":
        pts = [(-size, -size, 0), (size, -size, 0), (size, size, 0), (-size, size, 0)]
        vs = [bm.verts.new(p) for p in pts]
        for i in range(4):
            bm.edges.new((vs[i], vs[(i + 1) % 4]))
    elif kind == "diamond":
        vs = [bm.verts.new(p) for p in ((0, -size, 0), (size, 0, 0), (0, size, 0), (-size, 0, 0))]
        for i in range(4):
            bm.edges.new((vs[i], vs[(i + 1) % 4]))
    elif kind == "ring":
        # 环面落在 YZ 平面（垂直于骨骼本地 X = 滚动轴），带 4 根辐条看转角
        segs = 32
        for i in range(segs):
            a0 = 2 * math.pi * i / segs
            a1 = 2 * math.pi * (i + 1) / segs
            v0 = bm.verts.new((0.0, math.cos(a0) * size, math.sin(a0) * size))
            v1 = bm.verts.new((0.0, math.cos(a1) * size, math.sin(a1) * size))
            bm.edges.new((v0, v1))
        for a in (0, math.pi / 2, math.pi, 3 * math.pi / 2):
            v0 = bm.verts.new((0.0, 0.0, 0.0))
            v1 = bm.verts.new((0.0, math.cos(a) * size * 0.92, math.sin(a) * size * 0.92))
            bm.edges.new((v0, v1))
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    elif kind == "cross":
        v = [bm.verts.new(p) for p in ((-size, 0, 0), (size, 0, 0))]
        bm.edges.new(v)
        v = [bm.verts.new(p) for p in ((0, -size, 0), (0, size, 0))]
        bm.edges.new(v)
    else:  # sphere（用低模 icosphere）
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=size)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(f"WGT_{kind}", me)
    collection.objects.link(ob)
    # 不能 hide_viewport，否则骨骼的自定义形状不渲染（会退化成画大骨形）
    ob.hide_viewport = False
    ob.hide_render = True
    ob.hide_select = True
    ob.location = (0.0, 0.0, -100.0)
    return ob


def _wgt_collection():
    coll = bpy.data.collections.get(WGT_COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(WGT_COLLECTION)
        bpy.context.scene.collection.children.link(coll)
    coll.hide_viewport = False          # 同上：隐藏集合会导致手柄不显示
    for o in coll.objects:              # 老场景里的手柄也顺手规范一遍
        o.hide_viewport = False
        o.hide_select = True
        o.location = (0.0, 0.0, -100.0)
    return coll


def _ensure_widgets(arm):
    """建 5 种手柄并返回 {kind: object}。按当前骨架尺寸重建，避免单位不一致。"""
    H, _lo = _body_size(arm)
    base = max(1e-4, H)
    coll = _wgt_collection()
    cache = {}
    for kind, ratio in (("circle", 0.045), ("square", 0.030), ("diamond", 0.028),
                        ("cross", 0.045), ("sphere", 0.035), ("ring", 0.055)):
        name = f"WGT_{kind}"
        want = base * ratio
        ob = bpy.data.objects.get(name)
        if ob is not None:
            dim = max(ob.dimensions) if ob.dimensions.length else 0.0
            # 尺寸差 2 倍以上就重建（例如骨架从 0.01 缩放归正到 1）
            if dim and (dim > want * 2.5 or dim < want / 2.5):
                bpy.data.objects.remove(ob, do_unlink=True)
                ob = None
        if ob is None:
            ob = _widget(kind, want, coll)
        cache[kind] = ob
    return cache


def _ik_constraints(arm):
    """列出本插件建的 IK 约束，名字带 .L/.R 后缀便于识别左右。"""
    found = []
    for pb in arm.pose.bones:
        suffix = pb.name.split(".")[-1]
        if suffix not in ("L", "R"):
            continue
        for c in pb.constraints:
            if c.type == 'IK' and c.name.startswith("RP_ik"):
                c.name = "RP_ik_" + ("leg" if "Leg" in pb.name or "leg" in pb.name else "arm") + "." + suffix
                found.append(c)
    return found


def _bone_collections(arm):
    """控制 / 机构 / 扭转 / 变形 四组骨集合（Blender 4.x+）。"""
    made = {}
    try:
        for name in ("控制", "机构", "扭转", "变形"):
            c = arm.data.collections.get(name)
            if c is None:
                c = arm.data.collections.new(name)
            made[name] = c
    except Exception:
        return {}
    return made


# ---------------------------------------------------------------- 极向角
def _front_dir(arm, foot_role, toe_role=None):
    """脚尖朝向（水平分量），用来判断膝盖该往哪边弯。"""
    fb = arm.data.bones.get(foot_role)
    tb = arm.data.bones.get(toe_role) if toe_role else None
    if fb is None:
        return Vector((0, -1, 0))
    if tb is not None:
        v = Vector(tb.head_local) - Vector(fb.head_local)
    else:
        v = Vector(fb.tail_local) - Vector(fb.head_local)
    v.z = 0.0
    if v.length < 1e-6:
        return Vector((0, -1, 0))
    return v.normalized()


def _best_pole_angle(arm, tip_name, ctrl_name, pole_name, front, steps=36):
    """给目标一个抬升测试位移，挑膝盖朝"脚尖方向"最多的极向角。"""
    pb = arm.pose.bones.get(tip_name)
    ctrl = arm.pose.bones.get(ctrl_name)
    if pb is None or ctrl is None:
        return 0.0
    con = next((c for c in pb.constraints if c.type == 'IK'), None)
    if con is None:
        return 0.0
    chain = _chain_bones(arm, tip_name, 2)
    if not chain:
        return 0.0
    leg_len = sum((Vector(b.tail_local) - Vector(b.head_local)).length for b in chain)
    hip = Vector(chain[0].head_local)
    knee_bone = chain[-1]
    old_loc = ctrl.location.copy()
    # 世界 +Z 抬升 18% 腿长，换算到控制器骨空间
    dz = leg_len * 0.18
    local_dz = ctrl.bone.matrix_local.to_3x3().inverted() @ Vector((0.0, 0.0, dz))
    ctrl.location = old_loc + local_dz
    best, best_score = 0.0, -1e18
    for i in range(steps):
        ang = -math.pi + 2 * math.pi * i / steps
        con.pole_angle = ang
        bpy.context.view_layer.update()
        ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
        knee = Vector(ev.pose.bones[knee_bone.name].head)
        score = (knee - hip).dot(front)
        if score > best_score:
            best, best_score = ang, score
    con.pole_angle = best
    ctrl.location = old_loc
    bpy.context.view_layer.update()
    return best


def _rest_rot_dev(arm, names):
    """链上各骨在静止姿态相对 rest 的最大旋转偏差（度）。"""
    bpy.context.view_layer.update()
    worst = 0.0
    for nm in names:
        pb = arm.pose.bones.get(nm)
        if pb is None:
            continue
        q = pb.matrix.to_quaternion() @ pb.bone.matrix_local.to_quaternion().inverted()
        ang = q.angle
        if ang > math.pi:
            ang = 2 * math.pi - ang
        worst = max(worst, math.degrees(ang))
    return worst


def _solve_pole(arm, tip_name, ctrl_name, pole_name, steps=24):
    """按"静止姿态最不容易被拧歪"来挑极向角；返回 (角度, 偏差)。"""
    pb = arm.pose.bones.get(tip_name)
    if pb is None:
        return 0.0, 999.0
    con = next((c for c in pb.constraints if c.type == 'IK'), None)
    if con is None:
        return 0.0, 999.0
    chain = [b.name for b in _chain_bones(arm, tip_name, 2)]
    if pole_name not in arm.pose.bones:
        return 0.0, _rest_rot_dev(arm, chain)
    best_ang, best_dev = con.pole_angle, 1e9
    for i in range(steps):
        ang = -math.pi + 2 * math.pi * i / steps
        con.pole_angle = ang
        dev = _rest_rot_dev(arm, chain)
        if dev < best_dev - 1e-6:
            best_ang, best_dev = ang, dev
        if best_dev < 0.05:
            break
    con.pole_angle = best_ang
    bpy.context.view_layer.update()
    return best_ang, _rest_rot_dev(arm, chain)


def _chain_bones(arm, tip_name, count=2):
    """从 tip 往上取 count 节（含自身），按父→子返回。"""
    b = arm.data.bones.get(tip_name)
    out = []
    while b is not None and len(out) < count:
        out.append(b)
        b = b.parent
    return list(reversed(out))


# ---------------------------------------------------------------- 主函数
def build_ik_rig(armature_name=None, foot_ik=True, hand_ik=False, spine_controls=True,
                 widgets=True, clear=True, keep_fk=True):
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "场景里没有骨架",
                "hint": "先点「给模型建骨架」（模型→骨架），或选「模型 + 骨架」档生成"}
    roles = {}
    for role in ("hips", "spine", "spine1", "spine2", "neck", "head", "shoulder",
                 "upperarm", "forearm", "hand", "upleg", "leg", "foot", "toe"):
        roles[role] = find_role(arm, role)
        if role in ("shoulder", "upperarm", "forearm", "hand", "upleg", "leg", "foot", "toe"):
            roles[role + "_L"] = find_role(arm, role, "L")
            roles[role + "_R"] = find_role(arm, role, "R")
    missing = [k for k, v in roles.items() if v is None]
    if not roles.get("hips") or not roles.get("upleg_L"):
        return {"ok": False, "error": "认不出胯骨或大腿骨", "roles": roles}

    H, z_lo = _body_size(arm)
    out = {"ok": True, "armature": arm.name, "roles": {k: v for k, v in roles.items() if v},
           "steps": []}

    # 1) 清掉旧控制层
    if clear:
        removed = 0
        with _mode(arm, 'EDIT') as eb:
            # B1：连旧的 FK 控制层（build_rig 生成的 FK_* ）一起清，避免两套控制骨并存
            prefixes = (CTRL_PREFIX, IK_PREFIX, POLE_PREFIX) + (() if keep_fk else ("FK_", "JIGL_"))
            doomed = [b.name for b in eb if b.name.startswith(prefixes)]
            for name in doomed:
                eb.remove(eb[name])
                removed += 1
        for pb in arm.pose.bones:
            for c in list(pb.constraints):
                if c.name.startswith("RP_ik"):
                    pb.constraints.remove(c)
        out["removed_bones"] = removed

    # 2) 建控制骨（只进一次 EDIT 模式；嵌套切模式会让 edit_bones 失效）
    made = []
    bones = arm.data.bones

    def head_of(role):
        n = roles.get(role)
        b = bones.get(n) if n else None
        return b.head_local.copy() if b else None

    size = H
    hips_h = head_of("hips") or Vector((0, 0, size * 0.53))
    spine_h = head_of("spine") or hips_h + Vector((0, 0, size * 0.06))
    chest_h = head_of("spine1") or spine_h + Vector((0, 0, size * 0.11))
    uchest_h = head_of("spine2") or chest_h + Vector((0, 0, size * 0.13))
    neck_h = head_of("neck") or uchest_h + Vector((0, 0, size * 0.15))
    head_h = head_of("head") or neck_h + Vector((0, 0, size * 0.10))

    specs = []
    specs.append((f"{CTRL_PREFIX}root", Vector((0, 0, z_lo)),
                  Vector((0, size * 0.12, z_lo)), None))
    # 躯干/头控制骨统一往后上方让开一点，避免与变形骨"叠在一起"
    gap = Vector((0.0, size * 0.055, size * 0.012))
    specs.append((f"{CTRL_PREFIX}hips", hips_h + gap,
                  hips_h + gap + Vector((0, 0, size * 0.06)), f"{CTRL_PREFIX}root"))
    if spine_controls:
        specs.append((f"{CTRL_PREFIX}spine", spine_h + gap, chest_h + gap,
                      f"{CTRL_PREFIX}hips"))
        specs.append((f"{CTRL_PREFIX}chest", chest_h + gap, uchest_h + gap,
                      f"{CTRL_PREFIX}spine"))
        specs.append((f"{CTRL_PREFIX}upperchest", uchest_h + gap, neck_h + gap,
                      f"{CTRL_PREFIX}chest"))
    neck_parent = f"{CTRL_PREFIX}upperchest" if spine_controls else f"{CTRL_PREFIX}hips"
    specs.append((f"{CTRL_PREFIX}neck", neck_h + gap, head_h + gap, neck_parent))
    specs.append((f"{CTRL_PREFIX}head", head_h + gap,
                  head_h + gap + Vector((0, 0, size * 0.09)), f"{CTRL_PREFIX}neck"))

    def front_of(side):
        """脚尖朝向（水平），判断膝盖该往哪边弯。"""
        fb = bones.get(roles.get(f"foot_{side}") or "")
        tb = bones.get(roles.get(f"toe_{side}") or "")
        if fb is None:
            return Vector((0, -1, 0))
        v = (Vector(tb.head_local) - Vector(fb.head_local)) if tb is not None \
            else (Vector(fb.tail_local) - Vector(fb.head_local))
        v.z = 0.0
        return v.normalized() if v.length > 1e-6 else Vector((0, -1, 0))

    for side in ("L", "R"):
        foot_h = head_of(f"foot_{side}")
        knee_h = head_of(f"leg_{side}")
        if foot_h is None:
            continue
        # 脚掌滚动：球关节（脚趾根）为枢轴；IK 脚控制骨挂它下面 → 转它=抬脚跟
        toe_b = bones.get(roles.get(f"toe_{side}") or "")
        ball_h = Vector(toe_b.head_local) if toe_b is not None \
            else foot_h + front_of(side) * (size * 0.12)
        roll_bone = f"{IK_PREFIX}footroll.{side}"
        specs.append((roll_bone, ball_h,
                      ball_h + Vector((0, 0, size * 0.03)), f"{CTRL_PREFIX}root"))
        specs.append((f"{IK_PREFIX}foot.{side}", foot_h,
                      foot_h + Vector((0, -size * 0.12, 0)), roll_bone))
        if knee_h is not None:
            front = front_of(side)
            pole_h = knee_h + front * (size * 0.18)      # 关键：不能与膝同点
            specs.append((f"{POLE_PREFIX}knee.{side}", pole_h,
                          pole_h + front * (size * 0.09), f"{CTRL_PREFIX}root"))
        if hand_ik:
            hand_h = head_of(f"hand_{side}")
            elbow_h = head_of(f"forearm_{side}")
            if hand_h is not None:
                specs.append((f"{IK_PREFIX}hand.{side}", hand_h,
                              hand_h + Vector((size * 0.08, 0, 0)), neck_parent))
            if elbow_h is not None:
                # 手肘朝后弯 → 极向骨放在肘后方
                back = -front_of(side) * (size * 0.16)
                specs.append((f"{POLE_PREFIX}elbow.{side}", elbow_h + back,
                              elbow_h + back * 1.6, f"{CTRL_PREFIX}root"))

    with _mode(arm, 'EDIT') as eb:
        for name, hd, tl, par in specs:
            b = eb.get(name) or eb.new(name)
            made.append(name)
            b.head = hd
            b.tail = tl
            b.roll = 0.0
            b.use_deform = False
            b.use_connect = False
            if par and par in eb:
                b.parent = eb[par]
    out["controls"] = list(made)

    # 3) 约束
    def clear_constraints(pb_name, prefix="RP_ik"):
        pb = arm.pose.bones.get(pb_name)
        if pb is None:
            return
        for c in list(pb.constraints):
            if c.name.startswith(prefix):
                pb.constraints.remove(c)

    bound = []
    # 躯干 / 头：Copy Rotation
    for ctrl, src in ((f"{CTRL_PREFIX}spine", roles.get("spine")),
                      (f"{CTRL_PREFIX}chest", roles.get("spine1")),
                      (f"{CTRL_PREFIX}upperchest", roles.get("spine2")),
                      (f"{CTRL_PREFIX}neck", roles.get("neck")),
                      (f"{CTRL_PREFIX}head", roles.get("head"))):
        if not src or ctrl not in arm.pose.bones:
            continue
        pb = arm.pose.bones.get(src)
        if pb is None:
            continue
        clear_constraints(pb.name)
        con = pb.constraints.new('COPY_ROTATION')
        con.name = "RP_ik_fk_rot"
        con.target = arm
        con.subtarget = ctrl
        con.target_space = 'LOCAL'
        con.owner_space = 'LOCAL'
        bound.append(f"{src} ← {ctrl}")

    # 胯：位置 + 旋转
    hips_src = roles.get("hips")
    if hips_src and f"{CTRL_PREFIX}hips" in arm.pose.bones:
        pb = arm.pose.bones[hips_src]
        clear_constraints(pb.name)
        for t in ('COPY_LOCATION', 'COPY_ROTATION'):
            con = pb.constraints.new(t)
            con.name = "RP_ik_fk_" + t.lower()
            con.target = arm
            con.subtarget = f"{CTRL_PREFIX}hips"
            con.target_space = 'LOCAL'
            con.owner_space = 'LOCAL'
        bound.append(f"{hips_src} ← hips(位置+旋转)")

    # 腿：IK
    ik_done = []
    for side in ("L", "R"):
        up = roles.get(f"upleg_{side}")
        leg = roles.get(f"leg_{side}")
        foot = roles.get(f"foot_{side}")
        if not (up and leg and foot):
            continue
        foot_ctrl = f"{IK_PREFIX}foot.{side}"
        pole = f"{POLE_PREFIX}knee.{side}"
        # IK 必须挂在最后一节（小腿），chain_count=2 往上包含大腿
        tip_pb = arm.pose.bones.get(leg) or arm.pose.bones.get(up)
        if tip_pb is None or foot_ctrl not in arm.pose.bones:
            continue
        clear_constraints(tip_pb.name)
        con = tip_pb.constraints.new('IK')
        con.name = "RP_ik_leg"
        con.target = arm
        con.subtarget = foot_ctrl
        con.chain_count = 2
        con.use_stretch = False
        if pole in arm.pose.bones:
            con.pole_target = arm
            con.pole_subtarget = pole
        # 脚趾反向抵消滚动量（脚尖贴地）
        roll_ctrl = f"{IK_PREFIX}footroll.{side}"
        toe_name = roles.get(f"toe_{side}")
        if toe_name and roll_ctrl in arm.pose.bones:
            tp = arm.pose.bones.get(toe_name)
            if tp is not None:
                # 两套反向约束同时开会互相打架：默认 IK 生效、FK 静音，
                # 具体由 set_ik_switch 按 IK 开/关切换
                for c in tp.constraints:
                    if c.name == "RP_toeflat":
                        c.mute = True
                    if c.name == "RP_ik_toeflat":
                        c.mute = False
                for c in [c for c in tp.constraints if c.name == "RP_ik_toeflat"]:
                    tp.constraints.remove(c)
                tf = tp.constraints.new('COPY_ROTATION')
                tf.name = "RP_ik_toeflat"
                tf.target = arm
                tf.subtarget = roll_ctrl
                tf.owner_space = tf.target_space = 'LOCAL'
                tf.mix_mode = 'ADD'
                tf.use_x, tf.use_y, tf.use_z = False, False, True
                tf.invert_z = True
                tf.influence = 1.0

        # 脚掌跟着脚控制器转
        foot_pb = arm.pose.bones.get(foot)
        if foot_pb is not None:
            clear_constraints(foot_pb.name)
            rc = foot_pb.constraints.new('COPY_ROTATION')
            rc.name = "RP_ik_foot_rot"
            rc.target = arm
            rc.subtarget = foot_ctrl
            rc.target_space = 'LOCAL'
            rc.owner_space = 'LOCAL'
        ik_done.append(f"{leg or up}(IK→{foot_ctrl})")
        ang, dev = _solve_pole(arm, leg, foot_ctrl, pole)
        # 极向骨始终可用（关掉它让 POLE 手柄彻底失效，用户会以为控制骨坏了）
        con.pole_target = arm
        con.pole_subtarget = pole
        con.pole_angle = ang
        ik_done[-1] += f" 极向 {math.degrees(ang):+.0f}°（静止偏差 {dev:.1f}°）"
        bound.append(ik_done[-1])

    # 手：可选 IK
    if hand_ik:
        for side in ("L", "R"):
            fa = roles.get(f"forearm_{side}")
            hand = roles.get(f"hand_{side}")
            ctrl = f"{IK_PREFIX}hand.{side}"
            if not (fa and hand) or ctrl not in arm.pose.bones:
                continue
            pb = arm.pose.bones.get(fa)
            if pb is None:
                continue
            clear_constraints(pb.name)
            con = pb.constraints.new('IK')
            con.name = "RP_ik_arm"
            con.target = arm
            con.subtarget = ctrl
            con.chain_count = 2
            con.use_stretch = False
            pole = f"{POLE_PREFIX}elbow.{side}"
            if pole in arm.pose.bones:
                con.pole_target = arm
                con.pole_subtarget = pole
                ang, dev = _solve_pole(arm, fa, ctrl, pole)
                if dev > 0.5:
                    con.pole_target = None
                    dev2 = _rest_rot_dev(arm, [b.name for b in _chain_bones(arm, fa, 2)])
                    if dev2 <= max(0.5, dev):
                        ang = 0.0
                        dev = dev2
                    else:
                        con.pole_target = arm
                        con.pole_subtarget = pole
                if dev > 2.0:
                    con.influence = 0.0
                    bound.append(f"{fa}(IK→{ctrl}) 静止偏差 {dev:.0f}° → 已自动关闭")
                    continue
                bound.append(f"{fa}(IK→{ctrl}) 极向 {math.degrees(ang):.0f}° 静止偏差 {dev:.2f}°")
            else:
                bound.append(f"{fa}(IK→{ctrl})")

    # 4) 骨集合 + 手柄
    colls = _bone_collections(arm)
    if colls:
        ctrl_set = colls.get("控制")
        mech = colls.get("机构")
        for b in arm.data.bones:
            if ctrl_set and b.name.startswith(CTRL_PREFIX):
                ctrl_set.assign(b)
            elif mech and b.name.startswith((IK_PREFIX, POLE_PREFIX)):
                mech.assign(b)

    # 3.5) 骨集合归类
    colls = _bone_collections(arm)
    if colls:
        for b in arm.data.bones:
            if b.name.startswith(CTRL_PREFIX):
                colls["控制"].assign(b)
            elif b.name.startswith((IK_PREFIX, POLE_PREFIX)):
                colls["机构"].assign(b)
            elif b.name.startswith("TWIST_"):
                colls["扭转"].assign(b)
            elif b.use_deform:
                colls["变形"].assign(b)

    # 3.6) 轴锁：极向骨锁旋转；IK 目标只留 Z 旋转
    for name in made:
        pb = arm.pose.bones.get(name)
        if pb is None:
            continue
        if name.startswith(POLE_PREFIX):
            pb.lock_rotation = (True, True, True)
        elif name.startswith(f"{IK_PREFIX}footroll"):
            pb.lock_rotation = (False, True, True)      # 只转滚动轴，可连续转
        elif name.startswith(IK_PREFIX):
            pb.lock_rotation = (True, True, False)

    # 3.65) 显示：骨头画成细棍（不画胖菱形），并前置，视图干净
    try:
        arm.data.display_type = 'STICK'
        arm.show_in_front = True
    except Exception:
        pass

    # 3.7) IK/FK 开关：只做属性 + 算子切换，**不挂驱动器**
    #     （驱动器在脚本/面板里求值会滞后，导致"建完 IK 拖控制器没反应"）
    root = arm.pose.bones.get(f"{CTRL_PREFIX}root")
    if root is not None:
        for prop in ("ik_foot_l", "ik_foot_r", "ik_hand_l", "ik_hand_r"):
            if prop not in root:
                root[prop] = 1.0
                try:
                    root.id_properties_ui(prop).update(
                        min=0.0, max=1.0,
                        description="状态显示（1=IK / 0=FK）；实际切换请用面板的 IK/FK 按钮")
                except Exception:
                    pass
    for pb in arm.pose.bones:
        for con in pb.constraints:
            if con.type == 'IK' and con.name.startswith("RP_ik"):
                try:
                    if con.driver_remove("influence"):
                        pass
                except Exception:
                    pass
                con.influence = 1.0

    shapes = {}
    if widgets:
        shapes = _ensure_widgets(arm)
        mapping = {}
        for name in made:
            if name.startswith(f"{CTRL_PREFIX}root"):
                mapping[name] = "square"
            elif name.startswith(f"{POLE_PREFIX}"):
                mapping[name] = "diamond"
            elif name.startswith(f"{IK_PREFIX}footroll"):
                mapping[name] = "ring"
            elif name.startswith(f"{IK_PREFIX}foot"):
                mapping[name] = "circle"
            elif name.startswith(f"{IK_PREFIX}hand"):
                mapping[name] = "cross"
            elif name.startswith(f"{CTRL_PREFIX}head"):
                mapping[name] = "sphere"
            else:
                mapping[name] = "circle"
        for name, kind in mapping.items():
            pb = arm.pose.bones.get(name)
            ob = shapes.get(kind)
            if pb is None or ob is None:
                continue
            pb.custom_shape = ob
            pb.use_custom_shape_bone_size = False    # 尺寸已做进网格
            pb.custom_shape_scale_xyz = (1.0, 1.0, 1.0)
        # 控制骨统一配色（Blender 4.x pose bone color）
        for name in made:
            pb = arm.pose.bones.get(name)
            if pb is None:
                continue
            try:
                pb.color.palette = 'THEME04' if name.startswith(POLE_PREFIX) else 'THEME03'
            except Exception:
                pass
            pb.bone.show_wire = True
            pb.bone.use_deform = False
        out["widgets"] = sorted(shapes)

    out["bound"] = bound
    # 建完默认按 IK 生效处理：FK 脚掌/脚趾约束静音，避免两套叠加
    for _side in ("L", "R"):
        try:
            set_ik_switch(arm.name, limb="foot", side=_side, on=True)
        except Exception:
            pass

    out["hierarchy"] = {n: (arm.data.bones[n].parent.name if arm.data.bones.get(n) and
                            arm.data.bones[n].parent else None) for n in made}
    return out


class _mode:
    """with _mode(arm,'EDIT') as eb: ..."""

    def __init__(self, arm, mode):
        self.arm = arm
        self.mode = mode

    def __enter__(self):
        activate(self.arm)
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.mode_set(mode=self.mode)
        return self.arm.data.edit_bones if self.mode == 'EDIT' else self.arm.pose.bones

    def __exit__(self, *exc):
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        return False


class RP_OT_build_ik_rig(bpy.types.Operator):
    bl_idname = "rp.build_ik_rig"
    bl_label = "建 IK 控制骨架"
    bl_description = ("参照 标准 骨架的角色命名，建 Root/Hips/躯干/头 + 脚 IK + 膝盖极向"
                      "（可选手 IK），带可视手柄，编入「控制/机构」骨集合")
    bl_options = {'REGISTER', 'UNDO'}

    armature_name: bpy.props.StringProperty(name="骨架", default="")
    foot_ik: bpy.props.BoolProperty(name="脚 IK", default=True)
    hand_ik: bpy.props.BoolProperty(name="手 IK", default=False)
    spine_controls: bpy.props.BoolProperty(name="躯干控制", default=True)
    widgets: bpy.props.BoolProperty(name="可视手柄", default=True)
    clear: bpy.props.BoolProperty(name="先清旧控制层", default=True)

    def execute(self, context):
        rep = build_ik_rig(self.armature_name or None, self.foot_ik, self.hand_ik,
                           self.spine_controls, self.widgets, self.clear)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{rep['armature']}：控制骨 {len(rep.get('controls', []))} 根，"
                              f"约束 {len(rep.get('bound', []))} 条")
        return {'FINISHED'}


def register_props():
    S = bpy.types.Scene
    S.rp_ik_foot = bpy.props.BoolProperty(name="脚 IK", default=True)
    S.rp_ik_hand = bpy.props.BoolProperty(name="手 IK", default=False)
    S.rp_ik_widgets = bpy.props.BoolProperty(name="可视手柄", default=True)
    S.rp_ik_spine = bpy.props.BoolProperty(name="躯干控制", default=True)


def unregister_props():
    for n in ("foot", "hand", "widgets", "spine"):
        if hasattr(bpy.types.Scene, "rp_ik_" + n):
            delattr(bpy.types.Scene, "rp_ik_" + n)


def set_ik_switch(armature_name=None, limb="foot", side="L", on=True):
    """IK/FK 开关：直接改约束影响 + 同步 CTRL_root 上的属性（不依赖驱动求值）。"""
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "场景里没有骨架",
                "hint": "先点「给模型建骨架」（模型→骨架），或选「模型 + 骨架」档生成"}
    root = arm.pose.bones.get(f"{CTRL_PREFIX}root")
    key = f"ik_{limb}_{side.lower()}"
    value = 1.0 if on else 0.0
    if root is not None:
        if key not in root:
            root[key] = value
        else:
            root[key] = value
    sign = "leg" if limb == "foot" else "arm"
    changed = []
    for pb in arm.pose.bones:
        if not pb.name.endswith("." + side):
            continue
        for c in pb.constraints:
            if c.type == 'IK' and sign in c.name:
                try:
                    c.driver_remove("influence")
                except Exception:
                    pass
                c.influence = value
                changed.append(f"{c.name}={value:.0f}")
    # 脚掌滚动的脚趾反向约束要跟着 IK 开关走（两套不能同时生效）
    if limb == "foot":
        toe_name = f"Toes.{side}"
        toe_pb = arm.pose.bones.get(toe_name)
        if toe_pb is not None:
            for c in toe_pb.constraints:
                if c.name == "RP_toeflat":
                    c.mute = bool(on)
                elif c.name == "RP_ik_toeflat":
                    c.mute = not bool(on)
        # 脚掌上也别让两套约束同时生效（FK 与 IK 各管一半才是对的）
        foot_pb = arm.pose.bones.get(f"Foot.{side}")
        if foot_pb is not None:
            for c in foot_pb.constraints:
                if c.name == "RP_ik_foot_rot":
                    c.mute = not bool(on)
                elif c.name in ("RP_fk_ctl", "RP_fk_loc"):
                    c.mute = bool(on)

    if not changed:
        return {"ok": False, "armature": arm.name, "switch": key,
                "error": "这条肢体还没有 IK 约束（先点「★ 建 IK 控制骨架」）",
                "hint": "或者先确认选中的是 VRM_Rig 而不是网格"}
    return {"ok": True, "armature": arm.name, "switch": key, "value": value,
            "constraints": changed}


class RP_OT_ik_switch(bpy.types.Operator):
    bl_idname = "rp.ik_switch"
    bl_label = "IK/FK 开关"
    bl_description = "把某条肢体在 IK 与 FK 之间切换（脚/手 × 左/右）"
    bl_options = {'REGISTER', 'UNDO'}

    limb: bpy.props.EnumProperty(name="肢体", items=[("foot", "脚", ""), ("hand", "手", "")],
                                 default="foot")
    side: bpy.props.EnumProperty(name="侧", items=[("L", "左", ""), ("R", "右", "")],
                                 default="L")
    on: bpy.props.BoolProperty(name="IK", default=True)

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = set_ik_switch(act.name if act and act.type == 'ARMATURE' else None,
                            self.limb, self.side, self.on)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{rep['switch']} → {rep['value']:.0f}（{len(rep['constraints'])} 条约束）")
        return {'FINISHED'}


CLASSES = (RP_OT_build_ik_rig, RP_OT_ik_switch)
