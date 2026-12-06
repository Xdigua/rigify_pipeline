"""make_vrm_controls.py —— 给 VRM_Rig 加一层"控制器"（IK 手/脚 + 上身旋转控制）。

问题：VRM 人形骨架是 52 根**纯变形骨**，没有控制骨、没有 IK、没有骨集合。
在姿态模式里只能一根根转骨头，手指 30 根更是没法用。

做法（全部加在同一个骨架上，不动网格、不动权重）：
    1. 骨集合：「变形」(52 根原骨) + 「控制」(新骨)
    2. 上身控制：CTRL_hips / spine / chest / neck / head，用 Copy Rotation 驱原骨
    3. 四肢 IK：IK_hand.L/R、IK_foot.L/R + 肘/膝极向目标（IK_elbow / IK_knee）
    4. 控制骨 use_deform=False（不参与蒙皮），并给圆环显示形状

导出注意：控制骨会作为额外节点写进 glTF/VRM（不影响 humanBones 的 52 条映射），
需要干净骨架时用 `only_deform` 导出。
"""

from __future__ import annotations

import math

import bpy
from mathutils import Vector

CTRL_PREFIX = "CTRL_"
IK_PREFIX = "IK_"
COLL_DEFORM = "变形"
COLL_CONTROL = "控制"

# 上身控制：(控制骨名, 源骨名)
SPINE_CTRLS = [
    ("CTRL_hips", "Hips"),
    ("CTRL_spine", "Spine"),
    ("CTRL_chest", "Chest"),
    ("CTRL_upperchest", "UpperChest"),
    ("CTRL_neck", "Neck"),
    ("CTRL_head", "Head"),
]

# 四肢逐段 FK 控制（每个部位一个旋转手柄）：(控制骨名后缀, 源骨名后缀)
FK_LIMB_CTRLS = [
    ("shoulder", "Shoulder"),
    ("upperarm", "UpperArm"),
    ("lowerarm", "LowerArm"),
    ("hand", "Hand"),
    ("upperleg", "UpperLeg"),
    ("lowerleg", "LowerLeg"),
    ("foot", "Foot"),
    ("toes", "Toes"),
]

# IK/FK 开关：手臂一组、腿一组（各自独立）
IKFK_SWITCHES = [("CTRL_ik_fk", "arm"), ("CTRL_ik_fk_leg", "leg")]

# 手指三段（VRM 命名）：拇指是 Metacarpal/Proximal/Distal，其余四指 Proximal/Intermediate/Distal
FINGER_SEGMENTS = {
    "Thumb": ["Metacarpal", "Proximal", "Distal"],
    "Index": ["Proximal", "Intermediate", "Distal"],
    "Middle": ["Proximal", "Intermediate", "Distal"],
    "Ring": ["Proximal", "Intermediate", "Distal"],
    "Little": ["Proximal", "Intermediate", "Distal"],
}

# 每节的弯曲系数：近节全量，中节 80%，远节 60%（真手指是逐节递减的）。
# 用 COPY_ROTATION 的 influence 实现——它按比例把结果混合回原旋转，正好等于"旋转量 × 系数"。
FINGER_CURL = (1.0, 0.8, 0.6)

# 骨集合分组（控制骨按部位分开，做姿势时按需显示）
CTRL_COLLECTIONS = {
    "躯干": ("CTRL_root", "CTRL_hips", "CTRL_spine", "CTRL_chest", "CTRL_upperchest",
             "CTRL_neck", "CTRL_head"),
    "手": tuple(f"CTRL_{p}.{s}" for p in ("shoulder", "upperarm", "lowerarm", "hand")
               for s in ("L", "R"))
          + tuple(f"IK_hand.{s}" for s in ("L", "R"))
          + tuple(f"IK_elbow.{s}" for s in ("L", "R"))
          + tuple(f"CTRL_ik_fk.{s}" for s in ("L", "R")),
    "脚": tuple(f"CTRL_{p}.{s}" for p in ("upperleg", "lowerleg", "foot", "toes")
               for s in ("L", "R"))
          + tuple(f"IK_foot.{s}" for s in ("L", "R"))
          + tuple(f"IK_knee.{s}" for s in ("L", "R"))
          + tuple(f"CTRL_ik_fk_leg.{s}" for s in ("L", "R")),
    "手指": tuple(f"CTRL_{f}.{s}" for s in ("L", "R")
               for f in ("thumb", "index", "middle", "ring", "little")) + ("CTRL_spread.L", "CTRL_spread.R"),
}


def _obj_mode():
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')


def _clean_old(arm):
    """删掉上一次生成的控制器，保证脚本可重复跑。"""
    _obj_mode()
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    old = [eb for eb in arm.data.edit_bones
           if eb.name.startswith((CTRL_PREFIX, IK_PREFIX))]
    for eb in old:
        arm.data.edit_bones.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')
    for pb in arm.pose.bones:
        for c in list(pb.constraints):
            if c.type in {'IK', 'COPY_ROTATION'} and c.name.startswith("RP_"):
                pb.constraints.remove(c)
    return len(old)


def _widget(shape="circle", radius=0.05, name="WGT_circle"):
    """控制骨的自定义显示形状（一个空的线框网格对象）。"""
    old = bpy.data.objects.get(name)
    if old:
        return old
    me = bpy.data.meshes.new(name)
    verts, edges = [], []
    if shape == "circle":
        seg = 24
        import math
        for i in range(seg):
            a = 2 * math.pi * i / seg
            verts.append((math.cos(a) * radius, 0.0, math.sin(a) * radius))
        edges = [(i, (i + 1) % seg) for i in range(seg)]
    else:  # cube
        r = radius
        verts = [(-r, -r, -r), (r, -r, -r), (r, r, -r), (-r, r, -r),
                 (-r, -r, r), (r, -r, r), (r, r, r), (-r, r, r)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4),
                 (0, 4), (1, 5), (2, 6), (3, 7)]
    me.from_pydata(verts, edges, [])
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.hide_viewport = True
    ob.hide_render = True
    bpy.context.scene.collection.objects.link(ob)
    return ob


def add_controls(arm, finger_controls=True):
    """建控制骨 + 约束 + 骨集合。返回统计。"""
    _obj_mode()
    removed = _clean_old(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')

    eb = arm.data.edit_bones
    made_ctrl, made_ik, made_finger = [], [], []

    def new_bone(name, head, tail, parent=None):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        b.use_deform = False
        if parent and parent in eb:
            b.parent = eb[parent]
        return b

    # 根控制：放到原点，所有控制骨都挂在它下面
    root_src = eb.get("Hips")
    root = new_bone("CTRL_root", (0, 0, 0), (0, 0, 0.12))
    made_ctrl.append("CTRL_root")

    # 上身控制：直接复制对应变形骨的位置
    for ctrl_name, src_name in SPINE_CTRLS:
        src = eb.get(src_name)
        if src is None:
            continue
        b = new_bone(ctrl_name, src.head.copy(), src.tail.copy(), parent="CTRL_root")
        b.roll = src.roll
        made_ctrl.append(ctrl_name)

    # 四肢逐段 FK 控制：肩/上臂/前臂/手、上腿/下腿/脚/脚趾，每个部位一个旋转手柄
    for side in ("L", "R"):
        for ctrl_suffix, src_suffix in FK_LIMB_CTRLS:
            src = eb.get(f"{src_suffix}.{side}")
            if src is None:
                continue
            b = new_bone(f"{CTRL_PREFIX}{ctrl_suffix}.{side}",
                         src.head.copy(), src.tail.copy(), parent="CTRL_root")
            b.roll = src.roll
            made_ctrl.append(b.name)

    # 四肢 IK 目标 + 极向
    for side in ("L", "R"):
        hand = eb.get(f"Hand.{side}")
        foot = eb.get(f"Foot.{side}")
        lower_arm = eb.get(f"LowerArm.{side}")
        lower_leg = eb.get(f"LowerLeg.{side}")
        if hand:
            b = new_bone(f"{IK_PREFIX}hand.{side}", hand.tail.copy(),
                         hand.tail + Vector((0, 0.06, 0)), parent="CTRL_root")
            made_ik.append(b.name)
        if lower_arm:
            pole = lower_arm.head + Vector((0, 0.28, -0.05))   # 肘部极向：往后
            b = new_bone(f"{IK_PREFIX}elbow.{side}", pole,
                         pole + Vector((0, 0.05, 0)), parent="CTRL_root")
            made_ik.append(b.name)
        if foot:
            b = new_bone(f"{IK_PREFIX}foot.{side}", foot.tail.copy(),
                         foot.tail + Vector((0, -0.08, 0)), parent="CTRL_root")
            made_ik.append(b.name)
        if lower_leg:
            pole = lower_leg.head + Vector((0, -0.30, 0))      # 膝部极向：往前
            b = new_bone(f"{IK_PREFIX}knee.{side}", pole,
                         pole + Vector((0, -0.05, 0)), parent="CTRL_root")
            made_ik.append(b.name)

    # 手指弯曲控制：每根手指 1 个控制骨（挂在该手 IK 目标下）
    if finger_controls:
        for side, en in (("L", "left"), ("R", "right")):
            hand_ctrl = f"{IK_PREFIX}hand.{side}"
            parent = hand_ctrl if hand_ctrl in eb else f"Hand.{side}"
            for finger, segs in FINGER_SEGMENTS.items():
                first = eb.get(f"{en}{finger}{segs[0]}")
                if first is None:
                    continue
                ctrl_name = f"{CTRL_PREFIX}{finger.lower()}.{side}"
                b = new_bone(ctrl_name, first.head.copy(), first.tail.copy(), parent=parent)
                b.roll = first.roll
                made_finger.append(ctrl_name)
            # 张合控制：放在手掌中心，绕 Y 轴转动 = 手指张开/并拢
            hand = eb.get(f"Hand.{side}")
            if hand:
                center = (hand.head + hand.tail) * 0.5
                b = new_bone(f"{CTRL_PREFIX}spread.{side}", center,
                             center + Vector((0, 0.05, 0)), parent=parent)
                # 说明：本地方向决定了"负角=张开、正角=并拢"，见卡片的轴向约定
                made_finger.append(b.name)

    # IK/FK 切换控制（自定义属性 ik_fk：1=IK，0=FK），手臂一组、腿一组
    for side in ("L", "R"):
        hand = eb.get(f"Hand.{side}")
        foot = eb.get(f"Foot.{side}")
        pairs = [("CTRL_ik_fk", hand, Vector((0, -0.06, 0.06))),
                 ("CTRL_ik_fk_leg", foot, Vector((0, -0.04, 0.12)))]
        for ctrl_name, anchor_bone, offs in pairs:
            if anchor_bone is None:
                continue
            anchor = anchor_bone.head + offs
            b = new_bone(f"{ctrl_name}.{side}", anchor,
                         anchor + Vector((0, 0.05, 0)), parent="CTRL_root")
            made_ik.append(b.name)

    bpy.ops.object.mode_set(mode='OBJECT')

    # ---- 约束：上身 Copy Rotation，四肢 IK
    pose = arm.pose.bones
    for ctrl_name, src_name in SPINE_CTRLS:
        tb = pose.get(src_name)
        if tb is None or ctrl_name not in pose:
            continue
        c = tb.constraints.new('COPY_ROTATION')
        c.name = "RP_ctrl_rot"
        c.target = arm
        c.subtarget = ctrl_name
        c.target_space = 'LOCAL'
        c.owner_space = 'LOCAL'

    # ---- 四肢逐段 FK 控制（必须在 IK 之前加，约束按顺序求值：IK 要在后面才能压住 FK）
    for side in ("L", "R"):
        for ctrl_suffix, src_suffix in FK_LIMB_CTRLS:
            tb = pose.get(f"{src_suffix}.{side}")
            ctrl_name = f"{CTRL_PREFIX}{ctrl_suffix}.{side}"
            if tb is None or ctrl_name not in pose:
                continue
            c = tb.constraints.new('COPY_ROTATION')
            c.name = "RP_fk_rot"
            c.target = arm
            c.subtarget = ctrl_name
            c.target_space = 'LOCAL'
            c.owner_space = 'LOCAL'

    for side in ("L", "R"):
        la, ll = pose.get(f"LowerArm.{side}"), pose.get(f"LowerLeg.{side}")
        if la and f"{IK_PREFIX}hand.{side}" in pose:
            c = la.constraints.new('IK')
            c.name = "RP_ik_arm"
            c.target = arm
            c.subtarget = f"{IK_PREFIX}hand.{side}"
            c.chain_count = 2
            if f"{IK_PREFIX}elbow.{side}" in pose:
                c.pole_target = arm
                c.pole_subtarget = f"{IK_PREFIX}elbow.{side}"
                c.pole_angle = 1.5708
        if ll and f"{IK_PREFIX}foot.{side}" in pose:
            c = ll.constraints.new('IK')
            c.name = "RP_ik_leg"
            c.target = arm
            c.subtarget = f"{IK_PREFIX}foot.{side}"
            c.chain_count = 2
            if f"{IK_PREFIX}knee.{side}" in pose:
                c.pole_target = arm
                c.pole_subtarget = f"{IK_PREFIX}knee.{side}"
                c.pole_angle = -1.5708

    # ---- 手指：控制骨驱动三段（X 轴弯曲，逐节递减）+ 张合（Y 轴追加）
    if finger_controls:
        for side, en in (("L", "left"), ("R", "right")):
            spread_ctrl = f"{CTRL_PREFIX}spread.{side}"
            for finger, segs in FINGER_SEGMENTS.items():
                ctrl_name = f"{CTRL_PREFIX}{finger.lower()}.{side}"
                if ctrl_name not in pose:
                    continue
                for seg_i, seg in enumerate(segs):
                    tb = pose.get(f"{en}{finger}{seg}")
                    if tb is None:
                        continue
                    c = tb.constraints.new('COPY_ROTATION')
                    c.name = "RP_finger_rot"
                    c.target = arm
                    c.subtarget = ctrl_name
                    c.target_space = 'LOCAL'
                    c.owner_space = 'LOCAL'
                    c.influence = FINGER_CURL[min(seg_i, len(FINGER_CURL) - 1)]
                    # 只吃 X 轴（弯曲），Y 留给张合，避免两个控制互相打架
                    c.use_y = False
                    c.use_z = False
                    if seg_i == 0 and spread_ctrl in pose:
                        sp = tb.constraints.new('COPY_ROTATION')
                        sp.name = "RP_spread"
                        sp.target = arm
                        sp.subtarget = spread_ctrl
                        sp.target_space = 'LOCAL'
                        sp.owner_space = 'LOCAL'
                        sp.mix_mode = 'ADD'
                        # 手指的"外展/内收"在骨本地是 Z 轴（实测：本地 Z 20° → 指尖位移 2.57 cm；
                        # 本地 X 才是弯曲，本地 Y 是绕手指自转几乎不动）
                        sp.use_x = False
                        sp.use_y = False
                        sp.influence = 0.8

    # ---- IK/FK 切换：控制骨一个自定义属性驱动手臂 IK 的 influence
    # ---- IK/FK 切换：**不用驱动器**（实测两次 Blender 崩在这一步）。
    # 改为把开关状态写进自定义属性 ik_fk（0/1），由 set_ik_fk() / 面板按钮真正去改 influence。
    for side in ("L", "R"):
        for switch in ("CTRL_ik_fk", "CTRL_ik_fk_leg"):
            ctrl = pose.get(f"{switch}.{side}")
            if ctrl is None:
                continue
            if "ik_fk" not in ctrl:
                ctrl["ik_fk"] = 1.0
            try:
                ctrl.id_properties_ui("ik_fk").update(
                    min=0.0, max=1.0, soft_min=0.0, soft_max=1.0,
                    description="1 = IK，0 = FK（手动改 IK 约束 influence 即可）")
            except Exception:
                pass

    # ---- 骨集合：控制（按部位分 4 个子集合）+ 变形
    _purge_dupe_cols(arm)
    coll_ctl = _find_col(arm, COLL_CONTROL) or arm.data.collections.new(COLL_CONTROL)
    coll_def = _find_col(arm, COLL_DEFORM)
    if coll_def is None:
        coll_def = arm.data.collections.new(COLL_DEFORM)
    for b in arm.data.bones:
        if not b.name.startswith((CTRL_PREFIX, IK_PREFIX)):
            coll_def.assign(b)

    made_groups = []
    for group, names in CTRL_COLLECTIONS.items():
        sub_name = f"{COLL_CONTROL}_{group}"
        sub = _find_col(arm, sub_name) or arm.data.collections.new(sub_name)
        if sub.parent is None and sub.name != COLL_CONTROL:
            try:
                sub.parent = coll_ctl
            except Exception:
                pass
        for n in names:
            b = arm.data.bones.get(n)
            if b is not None:
                sub.assign(b)
                if hasattr(coll_ctl, "unassign") and b.name in coll_ctl.bones:
                    coll_ctl.unassign(b)      # 父集合里不再重复挂，避免显示两遍
        made_groups.append(sub_name)

    # ---- 显示形状（按部位给不同大小，太小会在视口里看不见）
    circle = _widget("circle", 0.05, "WGT_circle")
    cube = _widget("cube", 0.05, "WGT_cube")
    size_map = {}
    for name in made_ctrl:
        if name == "CTRL_root":
            size_map[name] = (cube, 1.0)
        elif any(name.startswith(f"{CTRL_PREFIX}{p}.") for p in
                 ("shoulder", "upperarm", "lowerarm", "hand", "upperleg", "lowerleg", "foot", "toes")):
            size_map[name] = (circle, 1.3)
        else:                                  # 躯干
            size_map[name] = (circle, 1.7)
    for name in made_ik:
        size_map[name] = (circle, 1.5)         # IK 目标 / 极向 / 开关
    for name in made_finger:
        if "spread" in name:
            size_map[name] = (circle, 1.0)
        else:
            size_map[name] = (circle, 0.7)
    for name, (shape, scale) in size_map.items():
        pb = pose.get(name)
        if pb:
            pb.custom_shape = shape
            pb.custom_shape_scale_xyz = (scale, scale, scale)

    arm.show_in_front = True
    arm.data.display_type = 'OCTAHEDRAL'
    arm.data.show_names = True          # 视口里直接显示骨名，方便找控制器

    ndrv = 0
    if arm.animation_data and arm.animation_data.drivers:
        ndrv = len(arm.animation_data.drivers)
    return {"removed_old": removed, "controls": made_ctrl, "ik": made_ik,
            "fingers": made_finger, "groups": made_groups,
            "constraints": sum(len(pb.constraints) for pb in pose),
            "drivers": ndrv,
            "collections": [c.name for c in arm.data.collections]}


def _find_col(arm, name):
    """按名字找骨集合——**必须递归**：`arm.data.collections.get()` 只查根层，
    子集合返回 None，会导致重复建出 "控制_躯干.001"。"""
    def walk(colls):
        for c in colls:
            if c.name == name:
                return c
            got = walk(c.children)
            if got is not None:
                return got
        return None
    return walk(arm.data.collections)


def _purge_dupe_cols(arm):
    """清掉历史遗留的 xxx.001 骨集合（同名冲突产生的）。"""
    removed = []
    def walk(colls):
        for c in list(colls):
            walk(c.children)
            if c.name.endswith((".001", ".002", ".003")) and not c.bones:
                removed.append(c.name)
                arm.data.collections.remove(c)
    walk(arm.data.collections)
    return removed


def set_ik_fk(arm, side=None, use_ik=True, limb="arm"):
    """切换 IK/FK：直接改 IK 约束的 influence，并同步控制骨上的 ik_fk 属性（不要用驱动器）。

    limb: "arm" 或 "leg"；side: "L"/"R"，None = 两侧都改。
    """
    sides = ("L", "R") if side is None else (side,)
    target = "LowerArm" if limb == "arm" else "LowerLeg"
    switch = "CTRL_ik_fk" if limb == "arm" else "CTRL_ik_fk_leg"
    changed = []
    for s in sides:
        pb = arm.pose.bones.get(f"{target}.{s}")
        if pb is None:
            continue
        for con in pb.constraints:
            if con.type == 'IK':
                con.influence = 1.0 if use_ik else 0.0
                changed.append(f"{target}.{s}")
        ctrl = arm.pose.bones.get(f"{switch}.{s}")
        if ctrl is not None:
            ctrl["ik_fk"] = 1.0 if use_ik else 0.0
    return {"changed": changed, "use_ik": use_ik, "limb": limb, "side": side or "both"}


def main(arm_name=None, finger_controls=True):
    arm = bpy.data.objects.get(arm_name) if arm_name else next(
        (o for o in bpy.data.objects if o.type == 'ARMATURE' and len(o.data.bones) >= 20), None)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    rep = add_controls(arm, finger_controls=finger_controls)
    rep.update({"ok": True, "armature": arm.name,
                "bones": len(arm.data.bones),
                "deform_bones": sum(1 for b in arm.data.bones if b.use_deform)})
    return rep


if __name__ == "__main__":
    import json
    print("VRM_CONTROLS " + json.dumps(main(), ensure_ascii=False))


