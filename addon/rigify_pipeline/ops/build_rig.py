# -*- coding: utf-8 -*-
"""ops/build_rig.py —— 唯一的控制器构建入口（融合「建FK控制骨架 / 一键控制器 / 预设」）。

以前有三个入口在干同一件事，还互相打架（两套约束抢同一批变形骨、清理前缀不互认）。
现在合并成一个算子 + 三档规模：

    rp.build_rig(tier="slim"|"standard"|"full", fingers, jiggle, physics, gap, clear)

    ┌──────────┬──────────────────────────────────────────────┬────────┬────────┐
    │ tier     │ 内容                                         │ 控制骨 │ 约束   │
    ├──────────┼──────────────────────────────────────────────┼────────┼────────┤
    │ 精简 slim│ 躯干/颈/头 + 大臂→小臂→手 + 大腿→小腿→脚腕→脚 │   18   │  ~35   │
    │ 标准     │ 精简 + 手指（每手 5 根）                      │   28   │  ~45   │
    │ 完整 full│ 标准 + 抖动骨 + MMD 身体碰撞体                │ 28+2   │  ~47   │
    └──────────┴──────────────────────────────────────────────┴────────┴────────┘

设计要点（都是实测踩出来的）：
    * 控制骨放在**模型身后（+Y）**，默认 0.15m，与原骨**严格 90°**；
    * 每根都有**旋转 + 位移**两条通道（只转只能转，G 拖不动是历史 bug）；
    * 联动靠**父子关系**（大臂→小臂→手 / 大腿→小腿→脚腕→脚 / 颈→头），不靠约束互抄；
    * 手指只驱动**根节**，中节末节走 FK 链自然跟随；
    * 清理统一处理 FK_/CTRL_/IK_/MCTRL_/JIGL_ 五种前缀 + 所有 RP_* 约束 + IKT_ 空物体。
"""

import bpy
from mathutils import Vector

from .base import store, pick_armature

# 所有"控制骨"前缀 —— 清理时一并处理，避免交叉使用留半套残骸
CONTROL_PREFIXES = ("FK_", "CTRL_", "IK_", "POLE_", "MCTRL_", "JIGL_")

TIERS = {
    "slim":     dict(label="精简", fingers=False, jiggle=False, physics=False),
    "standard": dict(label="标准", fingers=True,  jiggle=False, physics=False),
    "full":     dict(label="完整", fingers=True,  jiggle=True,  physics=True),
}

# (控制名, 源变形骨, 父控制名)
FK_CHAIN = [
    ("FK_torso", "Spine", "FK_master"),
    ("FK_neck", "Neck", "FK_torso"),
    ("FK_head", "Head", "FK_neck"),
]
FK_SIDES = [
    ("upperarm", "UpperArm", "FK_torso"),
    ("forearm", "LowerArm", "FK_upperarm.{s}"),
    ("hand", "Hand", "FK_forearm.{s}"),
    ("thigh", "UpperLeg", "FK_master"),
    ("shin", "LowerLeg", "FK_thigh.{s}"),
    ("ankle", "Foot", "FK_shin.{s}"),
    ("toes", "Toes", "FK_ankle.{s}"),
]
BONE_ALIASES = {
    "Spine": ("Spine", "上半身"), "Neck": ("Neck", "首"), "Head": ("Head", "頭"),
    "Hips": ("Hips", "下半身"),
    "UpperArm": ("UpperArm", "腕"), "LowerArm": ("LowerArm", "ひじ"),
    "Hand": ("Hand", "手首"),
    "UpperLeg": ("UpperLeg", "足"), "LowerLeg": ("LowerLeg", "ひざ"),
    "Foot": ("Foot", "足首"), "Toes": ("Toes", "つま先"),
}
# 手指：每根一个控制骨，驱动根节
FINGERS = [
    ("thumb", "leftThumbMetacarpal", "左親指０"),
    ("index", "leftIndexProximal", "左人指１"),
    ("middle", "leftMiddleProximal", "左中指１"),
    ("ring", "leftRingProximal", "左薬指１"),
    ("little", "leftLittleProximal", "左小指１"),
]


def _arm(name=None):
    arm = bpy.data.objects.get(name) if name else bpy.context.view_layer.objects.active
    if arm is None or arm.type != 'ARMATURE':
        arm = pick_armature()
    return arm


def _resolve(arm, key):
    for cand in BONE_ALIASES.get(key, (key,)):
        if cand in arm.data.bones:
            return cand
    return None


def _next_seg(arm, name):
    """给一个指节骨名，返回它的下一节（找不到返回 None）。兼容 VRM / MMD。"""
    cands = []
    low = name.lower()
    if "proximal" in low:
        cands.append(name.replace("Proximal", "Intermediate").replace("proximal", "intermediate"))
    if "intermediate" in low:
        cands.append(name.replace("Intermediate", "Distal").replace("intermediate", "distal"))
    if "metacarpal" in low:
        cands.append(name.replace("Metacarpal", "Proximal").replace("metacarpal", "proximal"))
    if "thumb" in low and "proximal" in low:
        cands.append(name.replace("Proximal", "Distal").replace("proximal", "distal"))
    for a, b in (("１", "２"), ("２", "３"), ("０", "１")):
        if a in name:
            cands.append(name.replace(a, b))
    for c in cands:
        if c in arm.data.bones:
            return c
    return None


def _combined_fingers(arm, finger, side):
    """合并手柄（ringlittle）要同时驱动无名指和小指两条链。"""
    if finger != "ringlittle":
        return [finger]
    return ["ring", "little"]


def _finger_chain(arm, finger, side):
    """返回 (近节, 中节, 远节)；缺的节为 None。"""
    root = _finger_root(arm, finger, side)
    if root is None:
        return None, None, None
    mid = _next_seg(arm, root)
    tip = _next_seg(arm, mid) if mid else None
    return root, mid, tip


FINGER_ROOTS = {
    # finger: (VRM 根骨, MMD 根骨)
    "thumb": ("leftThumbMetacarpal", "左親指０"),
    "index": ("leftIndexProximal", "左人指１"),
    "middle": ("leftMiddleProximal", "左中指１"),
    "ring": ("leftRingProximal", "左薬指１"),
    "little": ("leftLittleProximal", "左小指１"),
}


def _finger_root(arm, finger, side):
    """按手指名返回根节骨名（合并手柄也能分别解析 ring / little）。"""
    pair = FINGER_ROOTS.get(finger)
    if pair is None:
        return None
    vrm, mmd = pair
    cands = (vrm, mmd) if side == "L" else (vrm.replace("left", "right"), mmd.replace("左", "右"))
    for c in cands:
        if c in arm.data.bones:
            return c
    return None


def _toe_chain(arm, side):
    """脚趾链（Toes → 其子骨），返回 (第1节, 第2节或 None)。"""
    suffix = "." + side
    t1 = None
    for cand in (f"Toes{suffix}", f"toe{suffix}", f"つま先{suffix}"):
        if cand in arm.data.bones:
            t1 = cand
            break
    if t1 is None:
        for b in arm.data.bones:
            if "toe" in b.name.lower() and b.name.endswith(suffix):
                t1 = b.name
                break
    if t1 is None:
        return None, None
    kids = list(arm.data.bones[t1].children)
    t2 = kids[0].name if kids else None
    return t1, t2


def _ctx(arm):
    wm = bpy.context.window_manager
    win = bpy.context.window or (wm.windows[0] if len(wm.windows) else None)
    screen = bpy.context.screen or (win.screen if win else None)
    area = next((a for a in screen.areas if a.type == 'VIEW_3D'), None) if screen else None
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area else None
    ctx = dict(active_object=arm, object=arm, selected_objects=[arm],
               selected_editable_objects=[arm])
    if win and screen and area and region:
        ctx.update(window=win, screen=screen, area=area, region=region)
    return ctx


def _perp_dir(d, prefer=None):
    """朝身后（+Y）且与骨方向**严格 90°**：把参考轴投影到垂直于骨的平面上。

    骨本身沿 ±Y 时（脚尖/脚掌）改用 +Z 作参考轴；再统一翻到 y>0，保证都在身后。
    注意必须投影——直接返回 +Z 会有 84.4° 的残差（实测过）。
    """
    Y = Vector((0.0, 1.0, 0.0))          # 模型面朝 -Y，所以 +Y 是身后
    ref = prefer or Y
    if abs(d.dot(ref)) > 0.95:
        ref = Vector((0.0, 0.0, 1.0))
    perp = (ref - d * ref.dot(d)).normalized()
    if perp.y < 0:                        # 反方向同样 90°，不影响驱动
        perp = -perp
    return perp


def clear_all(arm, preserve=()):
    """清掉**所有**控制骨（五种前缀）、本插件的所有约束、IK 空物体。"""
    removed_con = 0
    preserve = tuple(preserve)
    for pb in arm.pose.bones:
        if preserve and pb.name.startswith(preserve):
            continue
        for con in list(pb.constraints):
            nm = con.name
            if preserve and nm.startswith("RP_ik"):   # 保留 IK 层的约束
                continue
            if nm.startswith("RP_"):
                pb.constraints.remove(con)
                removed_con += 1
    for ob in [o for o in bpy.data.objects if o.name.startswith(("IKT_", "WGT_"))]:
        bpy.data.objects.remove(ob, do_unlink=True)

    removed_bone = []
    with bpy.context.temp_override(**_ctx(arm)):
        bpy.context.view_layer.objects.active = arm
        arm.select_set(True)
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.mode_set(mode='EDIT')
        eb = arm.data.edit_bones
        for name in [b.name for b in eb if b.name.startswith(CONTROL_PREFIXES)
                     and not (preserve and b.name.startswith(preserve))]:
            eb.remove(eb[name])
            removed_bone.append(name)
        bpy.ops.object.mode_set(mode='OBJECT')
    return removed_bone, removed_con


def build(armature_name=None, tier="standard", fingers=None, jiggle=None,
          physics=None, gap=0.15, length_scale=0.6, clear=True, force=False,
          keep_ik=True):
    """建控制器。tier 决定默认开关，显式传入的 fingers/jiggle/physics 覆盖之。"""
    if tier not in TIERS:
        return {"ok": False, "error": f"未知规模 {tier}，可选 {list(TIERS)}"}
    conf = TIERS[tier]
    use_fingers = conf["fingers"] if fingers is None else bool(fingers)
    use_jiggle = conf["jiggle"] if jiggle is None else bool(jiggle)
    use_physics = conf["physics"] if physics is None else bool(physics)

    arm = _arm(armature_name)
    if arm is None:
        return {"ok": False, "error": "场景里没有骨架",
                "hint": "先点「给模型建骨架」或选「模型 + 骨架」档生成"}

    out = {"ok": True, "armature": arm.name, "tier": tier, "tier_label": conf["label"],
           "steps": []}

    # FK 与 IK 互斥：已经有 IK 控制层时不再静默删掉它（用户报的 BUG）
    has_ik = [b.name for b in arm.data.bones
              if b.name.startswith(("CTRL_", "IK_", "POLE_"))]
    if has_ik and clear and not force:
        return {"ok": False, "armature": arm.name, "ik_layer": len(has_ik),
                "error": f"已有 IK 控制层（{len(has_ik)} 根骨），FK 会把它覆盖掉",
                "hint": "两条路：① 继续用 IK（推荐）；② 传 force=true 让 FK 覆盖 IK"}

    if clear:
        bones, cons = clear_all(arm, preserve=("CTRL_", "IK_", "POLE_") if keep_ik else ())
        out["removed_bones"] = len(bones)
        out["removed_constraints"] = cons
        out["steps"].append(f"清理旧控制器（{len(bones)} 骨 / {cons} 约束）")

    made = []
    with bpy.context.temp_override(**_ctx(arm)):
        bpy.context.view_layer.objects.active = arm
        arm.select_set(True)
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.mode_set(mode='EDIT')
        eb = arm.data.edit_bones

        def mk(ctrl, src_key, parent_ctrl, g, align=False):
            src = _resolve(arm, src_key)
            if src is None or src not in eb:
                return None
            sb = eb[src]
            d = (sb.tail - sb.head).normalized()
            perp = _perp_dir(d)
            length = max((sb.tail - sb.head).length * length_scale, 0.02)
            b = eb.get(ctrl)
            if b is None:
                b = eb.new(ctrl)
                made.append(ctrl)
            b.head = sb.head + perp * g
            if align:
                # 沿骨骼方向的取向：转手柄 = 脚掌/脚趾自然弯曲，方向不会反
                b.tail = b.head + d * max((sb.tail - sb.head).length, 0.02)
                b.roll = sb.roll
            else:
                b.tail = b.head + perp * length
            # 脚趾这类骨本身朝前，垂直方向拿不到 y 分量 → 沿 +Y 平移到身后（方向不变，仍 90°）
            if b.head.y < 0.0:
                shift = Vector((0.0, -b.head.y + g * 0.2, 0.0))
                b.head = b.head + shift
                b.tail = b.tail + shift
            b.roll = 0.0
            b.use_connect = False
            b.use_deform = False
            if parent_ctrl and parent_ctrl in eb:
                b.parent = eb[parent_ctrl]
            return b

        # 根控制器：胯部高度，与胯骨严格 90°
        hips = _resolve(arm, "Hips")
        if hips and hips in eb:
            hb = eb[hips]
            b = eb.get("FK_master") or eb.new("FK_master")
            if "FK_master" not in made:
                made.append("FK_master")
            hd = (hb.tail - hb.head).normalized()
            perp = _perp_dir(hd)
            # 位置：往后让开 gap；取向与 Hips 一致（否则局部复制旋转会反向）
            b.head = hb.head + perp * gap
            b.tail = b.head + hd * 0.06
            b.roll = hb.roll
            b.use_connect = False
            b.use_deform = False
            b.parent = eb[hips].parent

        for ctrl, src_key, parent in FK_CHAIN:
            mk(ctrl, src_key, parent, gap)
        # FK_footroll 建骨：球关节（脚趾根）处，沿脚方向，父级脚掌控制骨
        for suffix in (".L", ".R"):
            side = "L" if suffix == ".L" else "R"
            t1, _t2 = _toe_chain(arm, side)
            if t1 is None or t1 not in eb:
                continue
            tb = eb[t1]
            d = (tb.tail - tb.head).normalized()
            b = eb.get(f"FK_footroll{suffix}") or eb.new(f"FK_footroll{suffix}")
            if b.name not in made:
                made.append(b.name)
            b.head = tb.head
            b.tail = b.head + d * 0.03
            b.roll = tb.roll
            b.use_connect = False
            b.use_deform = False
            ankle_ctrl = f"FK_ankle{suffix}"
            b.parent = eb[ankle_ctrl] if ankle_ctrl in eb else None

        ALIGN_CONTROLS = {"ankle", "toes"}
        for key, src_key, parent_tpl in FK_SIDES:
            for side, suffix in (("L", ".L"), ("R", ".R")):
                parent = parent_tpl.format(s=side) if "{s}" in parent_tpl else parent_tpl
                mk(f"FK_{key}{suffix}", src_key + suffix, parent, gap,
                   align=key in ALIGN_CONTROLS)

        if use_fingers:
            for suffix in (".L", ".R"):
                side = "L" if suffix == ".L" else "R"
                for fname, _vrm, _mmd in FINGERS:
                    fname_real = _combined_fingers(arm, fname, side)[0]
                    p1, p2, p3 = _finger_chain(arm, fname_real, side)
                    # 控制骨挂在"从手掌数第二根"上，没有中节就退回近节
                    src_name = p2 or p1
                    if src_name is None or src_name not in eb:
                        continue
                    sb = eb[src_name]
                    d = (sb.tail - sb.head).normalized()
                    perp = _perp_dir(d)
                    b = eb.get(f"FK_finger_{fname}{suffix}") or eb.new(f"FK_finger_{fname}{suffix}")
                    made.append(b.name)
                    # 位置：中节关节后方 gap（手柄不埋进手里）
                    b.head = sb.head + perp * gap
                    if b.head.y < 0.0:
                        b.head += Vector((0.0, -b.head.y + gap * 0.2, 0.0))
                    # 取向与中节骨一致：转手柄本地 X = 绕真正铰链轴弯曲
                    b.tail = b.head + d * max((sb.tail - sb.head).length, 0.008)
                    b.roll = sb.roll
                    b.use_connect = False
                    b.use_deform = False
                    # 位置/取向都对准第 2 根手指骨；但 parent 必须在链外，
                    # 否则"链内的骨驱动链上的骨"会形成循环依赖，约束会被忽略
                    hand_ctrl = f"FK_hand{suffix}"
                    b.parent = eb[hand_ctrl] if hand_ctrl in eb else eb[src_name].parent

        bpy.ops.object.mode_set(mode='OBJECT')

    # 约束：变形骨 ← 控制骨（旋转 + 位移），联动由父子关系负责
    driven = []
    pairs = [("FK_torso", "Spine"), ("FK_neck", "Neck"), ("FK_head", "Head")]
    for key, src_key, _p in FK_SIDES:
        for suffix in (".L", ".R"):
            pairs.append((f"FK_{key}{suffix}", src_key + suffix))
    for ctrl, src_key in pairs:
        src = _resolve(arm, src_key)
        if ctrl not in arm.data.bones or src is None:
            continue
        pb = arm.pose.bones[src]
        con = pb.constraints.new('COPY_ROTATION')
        con.name = "RP_fk_ctl"
        con.target, con.subtarget = arm, ctrl
        con.owner_space = con.target_space = 'LOCAL'
        con.influence = 1.0
        loc = pb.constraints.new('COPY_LOCATION')
        loc.name = "RP_fk_loc"
        loc.target, loc.subtarget = arm, ctrl
        loc.owner_space = loc.target_space = 'LOCAL'
        loc.influence = 1.0
        driven.append(src)

    if use_fingers:
        for suffix in (".L", ".R"):
            side = "L" if suffix == ".L" else "R"
            for fname, _vrm, _mmd in FINGERS:
                members = _combined_fingers(arm, fname, side)
                ctrl = f"FK_finger_{fname}{suffix}"
                if ctrl not in arm.data.bones:
                    continue
                # 上一方案：中节 100% + 近节 50%（合并手柄则两条链一起驱动）
                targets = []
                for m in members:
                    _p1, _p2, _p3 = _finger_chain(arm, m, side)
                    targets += [(_p2, 1.0), (_p1, 0.5)]
                for bone_name, infl in targets:
                    if not bone_name or bone_name not in arm.data.bones:
                        continue
                    pb = arm.pose.bones[bone_name]
                    for old in [c for c in pb.constraints if c.name.startswith("RP_fk_finger")]:
                        pb.constraints.remove(old)
                    con = pb.constraints.new('COPY_ROTATION')
                    con.name = "RP_fk_finger"
                    con.target, con.subtarget = arm, ctrl
                    con.owner_space = con.target_space = 'LOCAL'
                    con.influence = infl
                    driven.append(bone_name)

    # 脚趾：FK_toes 驱动整条脚趾链（中节 100% + 近节 50%，与手指同规则）
    for suffix in (".L", ".R"):
        side = "L" if suffix == ".L" else "R"
        t1, t2 = _toe_chain(arm, side)
        ctrl = f"FK_toes{suffix}"
        if t1 is None or ctrl not in arm.data.bones:
            continue
        for bone_name, infl in ((t2, 1.0), (t1, 0.5)):
            if not bone_name or bone_name not in arm.data.bones:
                continue
            pb = arm.pose.bones[bone_name]
            for old_c in [c for c in pb.constraints if c.name in ("RP_toe_link", "RP_fk_toe")]:
                pb.constraints.remove(old_c)
            con = pb.constraints.new('COPY_ROTATION')
            con.name = "RP_fk_toe"
            con.target, con.subtarget = arm, ctrl
            con.owner_space = con.target_space = 'LOCAL'
            con.influence = infl
            driven.append(bone_name)

    # 脚掌滚动：球关节处的手柄，抬起脚掌同时把脚趾反向转回来（脚尖贴地）
    for suffix in (".L", ".R"):
        side = "L" if suffix == ".L" else "R"
        t1, _t2 = _toe_chain(arm, side)
        if t1 is None:
            continue
        roll_name = f"FK_footroll{suffix}"
        if roll_name not in arm.data.bones:
            continue
        # 脚掌骨：优先 Foot.L/足首Ｌ 这类带侧后缀的名字
        foot_bone = None
        for cand in (f"Foot{suffix}", f"足首{suffix}", f"足首{suffix.replace('.', '_')}"):
            if cand in arm.data.bones:
                foot_bone = cand
                break
        if foot_bone is None:
            continue
        # 脚掌：用 Child Of 挂在球关节手柄上 → 绕球关节转，脚跟才会抬起
        pb = arm.pose.bones[foot_bone]
        for old_c in [c for c in pb.constraints if c.name == "RP_footroll"]:
            pb.constraints.remove(old_c)
        con = pb.constraints.new('CHILD_OF')
        con.name = "RP_footroll"
        con.target, con.subtarget = arm, roll_name
        try:
            con.set_inverse_pending = True
        except Exception:
            pass
        con.influence = 1.0
        # 脚趾：反向抵消，保持脚尖贴地
        pt = arm.pose.bones[t1]
        for old_c in [c for c in pt.constraints if c.name == "RP_toeflat"]:
            pt.constraints.remove(old_c)
        con2 = pt.constraints.new('COPY_ROTATION')
        con2.name = "RP_toeflat"
        con2.target, con2.subtarget = arm, roll_name
        con2.owner_space = con2.target_space = 'LOCAL'
        con2.mix_mode = 'ADD'
        con2.use_x, con2.use_y, con2.use_z = True, False, False
        con2.invert_x = True
        con2.influence = 1.0
        driven.append(t1)

    # 根控制器带动胯
    hips = _resolve(arm, "Hips")
    if "FK_master" in arm.data.bones and hips:
        pb = arm.pose.bones[hips]
        con = pb.constraints.new('COPY_ROTATION')
        con.name = "RP_fk_master"
        con.target, con.subtarget = arm, "FK_master"
        con.owner_space = con.target_space = 'LOCAL'
        con.influence = 1.0
        driven.append(hips)

    try:
        arm.show_in_front = True
    except Exception:
        pass

    out["controls"] = len([b for b in arm.data.bones if b.name.startswith("FK_")])
    out["finger_controls"] = len([b for b in arm.data.bones if b.name.startswith("FK_finger_")])
    out["driven"] = len(driven)
    out["gap_mm"] = round(gap * 1000, 1)
    out["steps"].append(
        f"{conf['label']}：控制骨 {out['controls']} 根（身后 {out['gap_mm']}mm、与原骨 90°）")
    out["steps"].append(f"驱动变形骨 {out['driven']} 根（旋转 + 位移双通道）")

    # 完整档：抖动 + 物理
    if use_jiggle:
        try:
            from .jiggle import add_jiggle_bones
            j = add_jiggle_bones(armature_name=arm.name)
            out["jiggle"] = j
            made_j = j.get("bones_created") or []
            out["steps"].append(f"抖动骨：{len(made_j)} 根（{'/'.join(made_j)}）")
        except Exception as exc:
            out.setdefault("warnings", []).append(f"抖动失败：{exc}")
    if use_physics:
        # mmd_tools 的刚体算子必须挂在一个 MMD 模型根（mmd_type == 'ROOT'）下面，
        # 普通 VRM 骨架上直接调会报 `'NoneType' object has no attribute 'mmd_type'`。
        try:
            root = next((o for o in bpy.data.objects
                         if getattr(o, "mmd_type", "") == 'ROOT'), None)
            if root is None:
                out["physics"] = {"ok": False, "skipped": "no_mmd_root"}
                out.setdefault("warnings", []).append(
                    "物理：场景里没有 MMD 模型根，已跳过碰撞体（先建 MMD 模型，或用 rp.make_mmd_model / 单独按钮）")
            else:
                from .physics import add_rigid_bodies
                p = add_rigid_bodies(armature_name=arm.name, preset="body_collision", rigid_type='0')
                out["physics"] = p
                if p.get("ok"):
                    out["steps"].append("MMD 身体碰撞体：已建")
                else:
                    out.setdefault("warnings", []).append(f"物理失败：{str(p.get('error'))[:120]}")
        except Exception as exc:
            out.setdefault("warnings", []).append(f"物理失败：{exc}")

    out["total_bones"] = len(arm.data.bones)
    return out


# ---------------------------------------------------------------------------
# 场景属性（面板用）
# ---------------------------------------------------------------------------
TIER_ITEMS = [("slim", "精简（18 根）", "躯干/颈/头 + 大臂→小臂→手 + 大腿→小腿→脚腕→脚"),
              ("standard", "标准（28 根）", "精简 + 手指（每手 5 根）"),
              ("full", "完整（28+2）", "标准 + 抖动骨 + MMD 身体碰撞体")]


def _tier_defaults(self, context):
    """切档时把三个开关按档位默认值刷一遍（用户之后仍可手动改）。

    注意：Blender 的 update 回调必须是 (self, context) 两参 ——
    只写一个 self 会让 EnumProperty 直接注册失败（实测报
    "EnumProperty could not register"）。
    """
    c = TIERS.get(self.rp_rig_tier, TIERS["standard"])
    self.rp_rig_fingers = c["fingers"]
    self.rp_rig_jiggle = c["jiggle"]
    self.rp_rig_physics = c["physics"]


def register_props():
    bpy.types.Scene.rp_rig_tier = bpy.props.EnumProperty(
        name="规模", items=TIER_ITEMS, default="standard",
        description="精简 / 标准 / 完整", update=_tier_defaults)
    bpy.types.Scene.rp_rig_fingers = bpy.props.BoolProperty(name="手指", default=True)
    bpy.types.Scene.rp_rig_jiggle = bpy.props.BoolProperty(name="抖动", default=False)
    bpy.types.Scene.rp_rig_physics = bpy.props.BoolProperty(name="物理", default=False)
    bpy.types.Scene.rp_rig_custom = bpy.props.BoolProperty(
        name="自定义控制器组成",
        description="关掉时完全按「规模」档决定（推荐）；打开后下面的手指/抖动/物理才生效",
        default=False)
    bpy.types.Scene.rp_rig_gap = bpy.props.FloatProperty(
        name="控制骨离关节（米）", default=0.15, min=0.0, max=8.0,
        description="控制杆放在模型身后（+Y）多远")


def unregister_props():
    for name in ("rp_rig_tier", "rp_rig_fingers", "rp_rig_jiggle",
                 "rp_rig_physics", "rp_rig_gap", "rp_rig_custom"):
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)


class RP_OT_build_rig(bpy.types.Operator):
    bl_idname = "rp.build_rig"
    bl_label = "一键建控制骨架"
    bl_description = ("唯一入口：按规模建 FK 控制骨架（精简 18 / 标准 28 / 完整 28+2），"
                      "控制杆在身后、与原骨 90°，旋转和拖拽都能带动模型")
    bl_options = {'REGISTER', 'UNDO'}

    tier: bpy.props.EnumProperty(name="规模", items=TIER_ITEMS, default="standard")
    fingers: bpy.props.BoolProperty(name="手指控制", default=True)
    jiggle: bpy.props.BoolProperty(name="抖动骨", default=False)
    physics: bpy.props.BoolProperty(name="MMD 碰撞体", default=False)
    # False = 完全按 tier 的默认开关（MCP 调用只传 tier 时就是这个行为）；
    # True  = 用上面三个勾选值覆盖档位默认（面板按钮用）
    custom: bpy.props.BoolProperty(name="自定义开关", default=False)
    gap: bpy.props.FloatProperty(name="离关节距离 (m)", default=0.15, min=0.0, max=8.0)
    clear: bpy.props.BoolProperty(name="先清掉旧控制器", default=True)

    force: bpy.props.BoolProperty(
        name="覆盖已有 IK 层", default=False,
        description="已经有 IK 控制层时，强制用 FK 覆盖（会删掉 IK 层）")

    def execute(self, context):
        if self.custom:
            args = (self.fingers, self.jiggle, self.physics)
        else:
            args = (None, None, None)      # 交给 tier 决定，避免默认 True 覆盖 slim
        rep = build(None, self.tier, args[0], args[1], args[2], self.gap, clear=self.clear, force=self.force)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "建控制骨架失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{rep['tier_label']}：控制骨 {rep['controls']} 根，"
                              f"驱动 {rep['driven']} 根变形骨")
        return {'FINISHED'}


CLASSES = (RP_OT_build_rig,)
