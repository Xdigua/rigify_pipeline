"""make_vrm_human.py —— MPFB 人体 → T 型站姿 → VRM 人形骨架 → 绑骨 → VRM 校验/导出。

为什么自建骨架而不是直接用 MPFB 的 137 骨：
    VRM 只需要一套**标准人形骨**（21~55 根，命名 Hips/Spine/Chest/…/Toes.L）。
    直接用 MPFB 骨架会让 VRM 自动映射失败，也不符合 VRM 的 T-pose 参考姿态要求。

流程（每一步都可单独重跑）：
    1. create_human（若不存在）
    2. add_standard_rig（只为读关节位置）
    3. 摆 T-pose：双臂沿 ±X 伸直 → apply_pose 烘成静止姿态
    4. 按关节位置新建 VRM_Rig（21 骨）
    5. ARMATURE_AUTO 自动权重绑定
    6. 删掉临时 MPFB 骨架
    7. VRM 自动映射人形骨 + 校验 + 导出 .vrm

用法：
    blender --background --python make_vrm_human.py -- --export out/hero_v1.0.vrm
"""

from __future__ import annotations

import argparse
import json
import math
import sys

import bpy
from mathutils import Matrix, Vector

ARM_CHAIN = ("upperarm01", "upperarm02", "lowerarm01", "lowerarm02", "wrist")

# (VRM 骨名, 头取哪个骨的头, 尾取哪个骨的头/尾)
VRM_BONES = [
    ("Hips", ("spine05", "head"), ("spine04", "head")),
    ("Spine", ("spine04", "head"), ("spine03", "head")),
    ("Chest", ("spine03", "head"), ("spine02", "head")),
    ("UpperChest", ("spine02", "head"), ("spine01", "head")),
    ("Neck", ("neck01", "head"), ("head", "head")),
    ("Head", ("head", "head"), ("head", "tail")),
    ("Shoulder.L", ("clavicle.L", "head"), ("upperarm01.L", "head")),
    ("UpperArm.L", ("upperarm01.L", "head"), ("lowerarm01.L", "head")),
    ("LowerArm.L", ("lowerarm01.L", "head"), ("wrist.L", "head")),
    ("Hand.L", ("wrist.L", "head"), ("wrist.L", "tail")),
    ("Shoulder.R", ("clavicle.R", "head"), ("upperarm01.R", "head")),
    ("UpperArm.R", ("upperarm01.R", "head"), ("lowerarm01.R", "head")),
    ("LowerArm.R", ("lowerarm01.R", "head"), ("wrist.R", "head")),
    ("Hand.R", ("wrist.R", "head"), ("wrist.R", "tail")),
    ("UpperLeg.L", ("upperleg01.L", "head"), ("lowerleg01.L", "head")),
    ("LowerLeg.L", ("lowerleg01.L", "head"), ("foot.L", "head")),
    ("Foot.L", ("foot.L", "head"), ("toe1-1.L", "head")),
    ("Toes.L", ("toe1-1.L", "head"), ("toe1-1.L", "tail")),
    ("UpperLeg.R", ("upperleg01.R", "head"), ("lowerleg01.R", "head")),
    ("LowerLeg.R", ("lowerleg01.R", "head"), ("foot.R", "head")),
    ("Foot.R", ("foot.R", "head"), ("toe1-1.R", "head")),
    ("Toes.R", ("toe1-1.R", "head"), ("toe1-1.R", "tail")),
]

# 手指：MPFB finger1..5 × 3 段 → VRM 手指骨。
# 注意：VRM 规范里**拇指是 Metacarpal/Proximal/Distal**（没有 Intermediate），
# 其余四指是 Proximal/Intermediate/Distal —— 名字写错会自动映射失败、导出被静默丢弃。
FINGER_MAP = [(1, "Thumb"), (2, "Index"), (3, "Middle"), (4, "Ring"), (5, "Little")]
THUMB_SEGMENTS = ["Metacarpal", "Proximal", "Distal"]
FINGER_SEGMENTS = ["Proximal", "Intermediate", "Distal"]
SIDE_EN = {"L": "left", "R": "right"}

PARENTS = {
    "Spine": "Hips", "Chest": "Spine", "UpperChest": "Chest", "Neck": "UpperChest",
    "Head": "Neck",
    "Shoulder.L": "UpperChest", "Shoulder.R": "UpperChest",
    "UpperArm.L": "Shoulder.L", "UpperArm.R": "Shoulder.R",
    "LowerArm.L": "UpperArm.L", "LowerArm.R": "UpperArm.R",
    "Hand.L": "LowerArm.L", "Hand.R": "LowerArm.R",
    "UpperLeg.L": "Hips", "UpperLeg.R": "Hips",
    "LowerLeg.L": "UpperLeg.L", "LowerLeg.R": "UpperLeg.R",
    "Foot.L": "LowerLeg.L", "Foot.R": "LowerLeg.R",
    "Toes.L": "Foot.L", "Toes.R": "Foot.R",
}

# VRM 骨名 <- MPFB 骨名（权重靠"改顶点组名"迁移，而不是重算热权重）
GROUP_FROM = {
    "Hips": "spine05", "Spine": "spine04", "Chest": "spine03", "UpperChest": "spine02",
    "Neck": "neck01", "Head": "head",
    "Shoulder.L": "clavicle.L", "UpperArm.L": "upperarm01.L",
    "LowerArm.L": "lowerarm01.L", "Hand.L": "wrist.L",
    "Shoulder.R": "clavicle.R", "UpperArm.R": "upperarm01.R",
    "LowerArm.R": "lowerarm01.R", "Hand.R": "wrist.R",
    "UpperLeg.L": "upperleg01.L", "LowerLeg.L": "lowerleg01.L",
    "Foot.L": "foot.L", "Toes.L": "toe1-1.L",
    "UpperLeg.R": "upperleg01.R", "LowerLeg.R": "lowerleg01.R",
    "Foot.R": "foot.R", "Toes.R": "toe1-1.R",
}

# 手指条目在 GROUP_FROM 之后补齐（要引用上面的字典）
for _side in ("L", "R"):
    for _mpfb_idx, _vrm_finger in FINGER_MAP:
        _segments = THUMB_SEGMENTS if _vrm_finger == "Thumb" else FINGER_SEGMENTS
        for _seg_i, _seg in enumerate(_segments, start=1):
            _vrm_name = f"{SIDE_EN[_side]}{_vrm_finger}{_seg}"
            _mpfb_bone = f"finger{_mpfb_idx}-{_seg_i}.{_side}"
            VRM_BONES.append((_vrm_name, (_mpfb_bone, "head"), (_mpfb_bone, "tail")))
            GROUP_FROM[_vrm_name] = _mpfb_bone
            if _seg_i == 1:
                PARENTS[_vrm_name] = f"Hand.{_side}"
            else:
                PARENTS[_vrm_name] = f"{SIDE_EN[_side]}{_vrm_finger}{_segments[_seg_i - 2]}"

# VRM 骨骼名 -> 扩展里的属性名（显式映射用，不依赖自动识别的启发式）
VRM_ATTR = {
    "Hips": "hips", "Spine": "spine", "Chest": "chest", "UpperChest": "upper_chest",
    "Neck": "neck", "Head": "head",
}
for _side, _en in (("L", "left"), ("R", "right")):
    VRM_ATTR.update({
        f"Shoulder.{_side}": f"{_en}_shoulder", f"UpperArm.{_side}": f"{_en}_upper_arm",
        f"LowerArm.{_side}": f"{_en}_lower_arm", f"Hand.{_side}": f"{_en}_hand",
        f"UpperLeg.{_side}": f"{_en}_upper_leg", f"LowerLeg.{_side}": f"{_en}_lower_leg",
        f"Foot.{_side}": f"{_en}_foot", f"Toes.{_side}": f"{_en}_toes",
    })
    for _mpfb_idx, _vrm_finger in FINGER_MAP:
        _segments = THUMB_SEGMENTS if _vrm_finger == "Thumb" else FINGER_SEGMENTS
        for _seg in _segments:
            VRM_ATTR[f"{_en}{_vrm_finger}{_seg}"] = f"{_en}_{_vrm_finger.lower()}_{_seg.lower()}"




# ---------------------------------------------------------------------------
# 上下文兜底：从 MCP / 命令行 exec 进来时 bpy.context 没有 window，
# bpy.ops.mpfb.* 会炸 `'Context' object has no attribute 'active_object'`。
# 统一用带窗口的 temp_override 包一层，面板点击时这层是空操作。
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------- 集合管理
def new_model_collection(prefix="人体"):
    """每次生成都开一个新集合（人体_001、人体_002…），避免多个模型混在一起。"""
    n = 1
    while bpy.data.collections.get(f"{prefix}_{n:03d}") is not None:
        n += 1
    col = bpy.data.collections.new(f"{prefix}_{n:03d}")
    bpy.context.scene.collection.children.link(col)
    return col


def adopt_into(col, *objs):
    """把对象移进目标集合（从其它集合里摘掉，避免一个物体挂多处）。"""
    if col is None:
        return
    for o in objs:
        if o is None:
            continue
        if o.name not in col.objects:
            col.objects.link(o)
        for c in list(o.users_collection):
            if c != col:
                c.objects.unlink(o)


def focus_collection(col):
    """把目标集合设为活动集合，后续 MPFB 新建的辅助物体会落进来。"""
    if col is None:
        return
    vl = bpy.context.view_layer

    def walk(lc):
        if lc.collection == col:
            return lc
        for child in lc.children:
            r = walk(child)
            if r is not None:
                return r
        return None

    lc = walk(vl.layer_collection)
    if lc is not None:
        vl.active_layer_collection = lc


def _ctx_override():
    """拿一个带 3D 视图的窗口上下文。

    注意：从 rp.call / MCP 进来时 `bpy.context.window` 和 `bpy.context.screen`
    都是 None（算子是嵌套执行），必须从 window_manager.windows[0] 取。
    """
    wm = bpy.context.window_manager
    win = bpy.context.window or (wm.windows[0] if len(wm.windows) else None)
    screen = bpy.context.screen or (win.screen if win else None)
    if screen is None:
        return None
    area = next((a for a in screen.areas if a.type == 'VIEW_3D'), None)
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area else None
    if not (area and region):
        return None
    return dict(window=win, screen=screen, area=area, region=region)


def mpfb_available():
    """MPFB 是否真的可用（扩展已装并启用，或脚本路径里能 import 到）。"""
    try:
        if not hasattr(bpy.ops, "mpfb"):
            return False
        return hasattr(bpy.ops.mpfb, "create_human")
    except Exception:
        return False


def mpfb_hint():
    """给用户的下一步：三条都能装回 MPFB。"""
    return ("① 偏好设置 ▸ 文件路径 ▸ 脚本 ▸ 添加 `D:\\Blender Plugin\\my_scripts` 然后重启；"
            "② 或 偏好设置 ▸ 获取扩展 ▸ 从磁盘安装 ▸ 选 `mpfb-2.0.18.zip`；"
            "③ 或联网从 extensions.blender.org 搜 MPFB 安装（需先启用「在线访问」）")


def safe_op(op, **kwargs):
    """在完整上下文里执行 bpy.ops；无法补上下文时直接调用（面板场景）。"""
    ov = _ctx_override()
    if ov is None:
        return op(**kwargs)
    with bpy.context.temp_override(**ov):
        return op(**kwargs)

def _aim(pb, direction):
    d = (pb.tail - pb.head).normalized()
    t = Vector(direction).normalized()
    axis = d.cross(t)
    if axis.length < 1e-6:
        return
    rot = Matrix.Rotation(d.angle(t), 4, axis.normalized())
    pb.matrix = Matrix.Translation(pb.head) @ rot @ Matrix.Translation(-pb.head) @ pb.matrix
    bpy.context.view_layer.update()


def make_mesh_tpose(mesh, rig, pose="t"):
    """把双臂摆到目标姿态并烘成静止姿态。pose="t" 水平；pose="a" 下垂 40°。"""
    for pb in rig.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    ang = 0.0 if pose != "a" else -0.6981317      # -40°
    dirs = (("L", (math.cos(ang), 0, math.sin(ang))),
            ("R", (-math.cos(ang), 0, math.sin(ang))))
    for side, d in dirs:
        for seg in ARM_CHAIN:
            pb = rig.pose.bones.get(f"{seg}.{side}")
            if pb:
                _aim(pb, d)
    # 双腿并拢（VRM 参考姿态要求两脚与髋同宽即可，这里保持原样）
    safe_op(bpy.ops.object.select_all, action='DESELECT')
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    safe_op(bpy.ops.mpfb.apply_pose)   # 烘成静止姿态（会烘掉形态键）
    bpy.context.view_layer.update()


def build_vrm_rig(mesh, src_rig, name="VRM_Rig"):
    """按源骨架的关节位置新建 VRM 标准人形骨架。"""
    data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    safe_op(bpy.ops.object.mode_set, mode='EDIT')

    made = {}
    for bone_name, head_ref, tail_ref in VRM_BONES:
        hb, hpart = head_ref
        tb, tpart = tail_ref
        hp = getattr(src_rig.pose.bones[hb], hpart, None)
        tp = getattr(src_rig.pose.bones[tb], tpart, None)
        if hp is None or tp is None:
            continue
        eb = data.edit_bones.new(bone_name)
        eb.head = src_rig.matrix_world @ hp
        eb.tail = src_rig.matrix_world @ tp
        made[bone_name] = eb

    for bone_name, parent in PARENTS.items():
        if bone_name in made and parent in made:
            made[bone_name].parent = made[parent]

    safe_op(bpy.ops.object.mode_set, mode='OBJECT')
    return arm, sorted(made)


# 完整映射：MPFB 137 骨里**所有带权重的**都要有归属，否则那部分权重直接消失 →
# 顶点零权重（不动）或权重和 <1（塌陷），做动作就"变形"。
# 多个 MPFB 骨可以合并到一个 VRM 骨（骨骼更少，但权重不丢）。
MPFB_TO_VRM_MERGE = {
    # 躯干
    "spine05": "Hips", "spine04": "Spine", "spine03": "Chest",
    "spine02": "UpperChest", "spine01": "UpperChest",
    "pelvis.L": "Hips", "pelvis.R": "Hips", "breast.L": "Chest", "breast.R": "Chest",
    # 颈 / 头 / 脸
    "neck01": "Neck", "neck02": "Neck", "neck03": "Neck",
    "head": "Head", "jaw": "Head", "tongue01": "Head", "tongue02": "Head",
    "orbit.L": "Head", "orbit.R": "Head", "eye.L": "Head", "eye.R": "Head",
    "oculi01.L": "Head", "oculi01.R": "Head",
}
for _side, _en in (("L", "left"), ("R", "right")):
    MPFB_TO_VRM_MERGE.update({
        f"clavicle.{_side}": f"Shoulder.{_side}",
        f"shoulder01.{_side}": f"Shoulder.{_side}",
        f"shoulder02.{_side}": f"Shoulder.{_side}",
        f"upperarm01.{_side}": f"UpperArm.{_side}",
        f"upperarm02.{_side}": f"UpperArm.{_side}",
        f"lowerarm01.{_side}": f"LowerArm.{_side}",
        f"lowerarm02.{_side}": f"LowerArm.{_side}",
        f"wrist.{_side}": f"Hand.{_side}",
        f"upperleg01.{_side}": f"UpperLeg.{_side}",
        f"upperleg02.{_side}": f"UpperLeg.{_side}",
        f"lowerleg01.{_side}": f"LowerLeg.{_side}",
        f"lowerleg02.{_side}": f"LowerLeg.{_side}",
        f"foot.{_side}": f"Foot.{_side}",
        f"toe1-1.{_side}": f"Toes.{_side}",
        f"toe1-2.{_side}": f"Toes.{_side}",
    })
    for _i, _vrm_f in ((1, "Thumb"), (2, "Index"), (3, "Middle"), (4, "Ring"), (5, "Little")):
        _segs = ("Metacarpal", "Proximal", "Distal") if _vrm_f == "Thumb" \
            else ("Proximal", "Intermediate", "Distal")
        for _si, _seg in enumerate(_segs, start=1):
            MPFB_TO_VRM_MERGE[f"finger{_i}-{_si}.{_side}"] = f"{_en}{_vrm_f}{_seg}"

# 这些是 MPFB 的遮罩/辅助组，不该参与蒙皮
MASK_GROUPS = {"Left", "Right", "Mid", "body", "HelperGeometry", "JointCubes"}
MASK_PREFIX = ("helper-", "joint-")          # helper-tights / helper-skirt / joint-r-foot-2 …

# 没有左右后缀、但覆盖左右两侧的组 → 按顶点 X 正负分到对应侧
# （之前一律塞给 .L，导致"右手/右脚权重跑到左边"，实测右脚 135 个顶点、右手 84 个顶点错侧）
SIDE_SPLIT_GROUPS = {
    "toenails": ("Toes.L", "Toes.R"),
    "fingernails": ("Hand.L", "Hand.R"),
    "nail": ("Hand.L", "Hand.R"),
}

# 名字兜底规则：(关键字, 目标)。比"最近骨"更可控，避免耳朵/嘴唇被判给躯干
NAME_RULES = [
    (("ear", "lip", "scalp", "brow", "nose", "cheek", "eye", "orbit", "jaw", "tongue", "teeth"), "Head"),
    (("nipple",), "Chest"),
    (("fingernail",), "Hand.L"),
    (("toenail",), "Toes.L"),
]


def _target_by_name(name, vrm_set):
    low = name.lower()
    for keys, target in NAME_RULES:
        if any(k in low for k in keys):
            # 带 .R 的指甲等要落到右侧
            if target.endswith(".L") and (".r" in low or name.endswith(".R")):
                alt = target[:-1] + "R"
                if alt in vrm_set:
                    return alt
            if target in vrm_set:
                return target
    return None


def migrate_weights(mesh, vrm_bones, src_rig=None, max_influences=4):
    """把 MPFB 权重**完整合并**到 VRM 骨上，并重新归一化。

    旧做法（只改名 + 删多余组）会丢掉 213 个组的权重：
        实测 270 顶点变成零权重、7,423 顶点权重和 < 1（平均 0.72）→ 一做动作就变形。
    现在的做法：
        1. 读每个顶点原有 (组, 权重)
        2. 按 MPFB_TO_VRM_MERGE 累加到目标 VRM 骨（多对一合并）
        3. 只保留最大的 4 个影响（引擎上限），再归一化到 1.0
        4. 重建顶点组并写回
    """
    me = mesh.data
    vrm_set = set(vrm_bones)
    old_names = {g.index: g.name for g in mesh.vertex_groups}
    original = []
    for v in me.vertices:
        original.append([(old_names[g.group], g.weight) for g in v.groups if g.weight > 0])

    merged_to = {}
    dropped = set()
    # 兜底：没在映射表里的 MPFB 骨（耳朵/嘴唇/提肌/指甲…）→ 按"离哪个已映射骨最近"归属，
    # 否则这些权重会被丢掉，然后被"补到 Hips"（耳朵跟着胯走，必然变形）。
    fallback = {}
    if src_rig is not None:
        mapped_src = [(n, src_rig.data.bones[n].head_local.copy())
                      for n in MPFB_TO_VRM_MERGE if n in src_rig.data.bones]
        for b in src_rig.data.bones:
            if b.name in MPFB_TO_VRM_MERGE:
                continue
            if not mapped_src:
                continue
            nearest = min(mapped_src, key=lambda nb: (b.head_local - nb[1]).length)
            fallback[b.name] = MPFB_TO_VRM_MERGE[nearest[0]]

    for names in original:
        for name, _w in names:
            if name in MASK_GROUPS:
                continue
            target = MPFB_TO_VRM_MERGE.get(name) or fallback.get(name) or _target_by_name(name, vrm_set)
            if target in vrm_set:
                merged_to[name] = target
            elif name in vrm_set:                 # 已经是 VRM 名字
                merged_to[name] = name
            else:
                dropped.add(name)

    # 重建 52 个顶点组
    for vg in list(mesh.vertex_groups):
        mesh.vertex_groups.remove(vg)
    groups = {name: mesh.vertex_groups.new(name=name) for name in sorted(vrm_set)}

    zero = 0
    for vi, names in enumerate(original):
        acc = {}
        x = me.vertices[vi].co.x
        for name, w in names:
            low = name.lower()
            if name in MASK_GROUPS or low.startswith(MASK_PREFIX):
                continue
            split = SIDE_SPLIT_GROUPS.get(low)
            if split is not None:                  # 无侧别的组（指甲）→ 按顶点 X 分侧
                target = split[0] if x >= 0 else split[1]
            else:
                target = merged_to.get(name)
            if target:
                acc[target] = acc.get(target, 0.0) + w
        if not acc:                                # 没有任何可用权重 → 归到 Hips，避免"钉在地上"
            zero += 1
            acc["Hips"] = 1.0
        # 排序要**确定性**：先按权重（4 位小数四舍五入）降序，再按骨名升序。
        # 只按原始权重排会留下浮点并列，左右两侧的"前 4 名"可能不同 → 足部左右差 64 个顶点。
        top = sorted(acc.items(), key=lambda kv: (-round(kv[1], 4), kv[0]))[:max_influences]
        total = sum(w for _, w in top) or 1.0
        for name, w in top:
            groups[name].add([vi], w / total, 'REPLACE')

    return {"groups": len(groups), "merged_pairs": len(merged_to),
            "dropped_groups": sorted(dropped)[:8], "n_dropped": len(dropped),
            "zero_weight_verts_repaired": zero}


def cleanup_modifiers(mesh):
    """删掉 MPFB 留下的死修改器（源骨架已删）与遮罩修改器，只保留一个 ARMATURE。"""
    removed = []
    for m in list(mesh.modifiers):
        if m.type == 'MASK' or (m.type == 'ARMATURE' and getattr(m, "object", None) is None):
            removed.append(f"{m.type}:{m.name}")
            mesh.modifiers.remove(m)
    return removed


def bind_by_name(mesh, arm):
    """按顶点组名绑定（组名此时已与骨名一致）。"""
    safe_op(bpy.ops.object.select_all, action='DESELECT')
    mesh.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    safe_op(bpy.ops.object.parent_set, type='ARMATURE_NAME')


def assign_vrm_humanoid(arm):
    safe_op(bpy.ops.object.select_all, action='DESELECT')
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    results = {}
    for op_name in ("assign_vrm1_humanoid_human_bones_automatically",
                    "assign_vrm0_humanoid_human_bones_automatically"):
        fn = getattr(bpy.ops.vrm, op_name, None)
        if fn is None:
            continue
        try:
            # 必须显式传 armature_object_name：靠 context 推断会返回 CANCELLED
            results[op_name] = list(safe_op(fn, armature_object_name=arm.name))
        except Exception as exc:
            results[op_name] = f"{type(exc).__name__}: {exc}"
    return results


def ensure_materials(mesh):
    """MPFB 人体默认**没有材质槽**，VRM 导出来就是 0 材质。这里按区域补 3 个：
    face（头，z≥1.50）/ hand（T-pose 时 |x|≥0.58）/ body（其余）。
    """
    me = mesh.data
    if me.materials and len([m for m in me.materials if m]) >= 3:
        return [m.name for m in me.materials]
    specs = [("face", (0.98, 0.85, 0.78)), ("body", (0.95, 0.82, 0.75)), ("hand", (0.93, 0.80, 0.72))]
    me.materials.clear()
    for name, color in specs:
        m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
        m.use_nodes = True
        bsdf = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        me.materials.append(m)
    for p in me.polygons:
        c = p.center
        p.material_index = 0 if c.z >= 1.50 else (2 if abs(c.x) >= 0.58 else 1)
    return [m.name for m in me.materials]


def assign_explicit(arm):
    """把 52 根骨**显式**写进 VRM 扩展的 humanBones。

    自动识别只认它认识的命名，名字一偏就静默丢弃（我们踩过：手指写了 Intermediate
    而 VRM 规范是 Proximal/Distal，结果导出里 humanBones 只有 22 条）。
    """
    ext = getattr(arm.data, "vrm_addon_extension", None)
    if ext is None or not hasattr(ext, "vrm1"):
        return {"ok": False, "error": "骨架上没有 VRM 扩展"}
    hb = ext.vrm1.humanoid.human_bones
    done, missing = [], []
    for vrm_name, attr in VRM_ATTR.items():
        if vrm_name not in arm.data.bones:
            missing.append(vrm_name)
            continue
        entry = getattr(hb, attr, None)
        if entry is None:
            missing.append(f"{vrm_name}(no attr {attr})")
            continue
        entry.node.bone_name = vrm_name
        done.append(f"{attr}<-{vrm_name}")
    return {"ok": not missing, "assigned": len(done), "missing": missing[:8]}


def set_meta(arm, title="", author="", version="1.0", license_profile="cc0"):
    """填 VRM meta。

    坑：VRM 扩展里**标题字段是 `vrm_name`**，不是 `name`（`name` 是 PropertyGroup 自己的名字），
    写 `name` 会被忽略，导出后 meta.name 变成字符串 "undefined"。
    """
    ext = getattr(arm.data, "vrm_addon_extension", None)
    if ext is None or not hasattr(ext, "vrm1"):
        return {"ok": False, "error": "没有 VRM 扩展"}
    meta = ext.vrm1.meta
    done = []
    if title and hasattr(meta, "vrm_name"):
        meta.vrm_name = title
        done.append("vrm_name")
    if author:
        entry = meta.authors.add()
        entry.value = author
        done.append("authors")
    if version and hasattr(meta, "version"):
        meta.version = version
        done.append("version")

    # 许可画像：MPFB 输出是 CC0，默认权限就该放开；不想放开就传 license_profile="strict"
    if license_profile == "cc0":
        # 枚举标识符要对：credit_notation 只有 required / unnecessary
        for attr, value in (("avatar_permission", "everyone"),
                            ("commercial_usage", "personalProfit"),
                            ("modification", "allowModification"),
                            ("credit_notation", "unnecessary"),
                            ("allow_redistribution", True)):
            try:
                setattr(meta, attr, value)
                done.append(attr)
            except Exception as exc:
                done.append(f"{attr}!{type(exc).__name__}")
    return {"ok": True, "fields": done}


def assign_spring_bones(arm):
    """自动配弹性骨（头发/裙摆这类链）；没有可配的链时不会报错，只是没有 spring。"""
    safe_op(bpy.ops.object.select_all, action='DESELECT')
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    fn = getattr(bpy.ops.vrm, "assign_spring_bone1_automatically", None)
    if fn is None:
        return {"skipped": "算子不存在"}
    try:
        return {"return": list(fn(armature_object_name=arm.name))}
    except Exception as exc:
        return {}


def validate(arm):
    safe_op(bpy.ops.object.select_all, action='DESELECT')
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    try:
        ret = safe_op(bpy.ops.vrm.model_validate)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return {"return": list(ret)}


def _apply_mpfb_phenotype(opts):
    """把 MPFB2 新建人体的表型（性别/肌肉/体重/身高/年龄/人种/胸围）一次设好。

    MPFB2 的 create_human 从 SceneConfigSet（NEW_HUMAN_PROPERTIES，前缀 NH_）读参数。
    这些属性是**动态注册**的：模块没被 import 时 scene 上根本没有 NH_* 属性，
    所以必须先拿配置对象用 set_value()，再用"直接写场景属性"兜底。
    """
    sc = bpy.context.scene
    err = None
    wants = [(k, v) for k, v in opts.items() if v]
    label = "/".join(f"{k}={v}" for k, v in wants)
    for modname in ("bl_ext.blender_org.mpfb", "mpfb"):
        try:
            panel = __import__(modname + ".ui.new_human.newhuman.newhumanpanel",
                               fromlist=["NEW_HUMAN_PROPERTIES"])
            props = panel.NEW_HUMAN_PROPERTIES
            props.set_value("add_phenotype", True, sc)
            props.set_value("phenotype_influence", 1.0, sc)
            for key, value in wants:
                props.set_value("phenotype_" + key, value, sc)
            return f"{label}(via {modname})"
        except Exception as exc:
            err = exc
    for key, value in wants:
        prop = "NH_phenotype_" + key
        if hasattr(sc, prop):
            try:
                setattr(sc, prop, value)
            except Exception:
                pass
    if hasattr(sc, "NH_phenotype_gender"):
        return f"{label}(direct)"
    print(f"PHENOTYPE_WARN 无法设置表型：{type(err).__name__}: {err}")
    return "默认(失败)"


def _phenotype_from_args(args):
    """把命令行参数转成 MPFB 的 macro 字典（0~1 连续值）。"""
    gender = getattr(args, "gender", "neutral")
    base = {"female": 0.0, "neutral": 0.5, "male": 1.0}.get(gender, 0.5)

    def _f(name, default=0.5):
        """取浮点参数；**0.0 是合法值**，不能写成 `x or default`。"""
        value = getattr(args, name, None)
        if value is None:
            return default
        return max(0.0, min(1.0, float(value)))

    return {
        "gender": base,
        "age": _f("age"),
        "muscle": _f("muscle"),
        "weight": _f("weight"),
        "height": _f("height"),
        "cupsize": _f("cupsize"),
        "race": getattr(args, "race", "universal") or "universal",
        "muscle_torso": _f("muscle_torso"),
        "muscle_arm": _f("muscle_arm"),
        "muscle_leg": _f("muscle_leg"),
        "butt": _f("butt"),
        "bust": _f("bust"),
    }


def _describe_phenotype(pheno):
    return ("性别{gender:.2f}/年龄{age:.2f}/肌肉{muscle:.2f}/体重{weight:.2f}"
            "/身高{height:.2f}/胸{cupsize:.2f}/{race}").format(**pheno)


def _create_human_with_phenotype(pheno):
    """直接调 MPFB 的 HumanService.create_human（吃连续 macro），失败退回算子。"""
    err = None
    for modname in ("bl_ext.blender_org.mpfb", "mpfb"):
        try:
            hs = __import__(modname + ".services.humanservice",
                            fromlist=["HumanService"]).HumanService
            ts = __import__(modname + ".services.targetservice",
                            fromlist=["TargetService"]).TargetService
            macro = ts.get_default_macro_info_dict()
            for key in ("gender", "age", "muscle", "weight", "height", "cupsize"):
                macro[key] = float(pheno[key])
            race = pheno["race"]
            for key in ("african", "asian", "caucasian"):
                macro["race"][key] = 0.0
            if race == "universal":
                for key in ("african", "asian", "caucasian"):
                    macro["race"][key] = 1.0 / 3.0
            else:
                macro["race"][race] = 1.0
            return hs.create_human(mask_helpers=True, detailed_helpers=True,
                                   extra_vertex_groups=True, feet_on_ground=True,
                                   scale=0.1, macro_detail_dict=macro)
        except Exception as exc:
            err = exc
    print(f"PHENOTYPE_WARN 直接建人体失败，退回 mpfb.create_human：{type(err).__name__}: {err}")
    safe_op(bpy.ops.mpfb.create_human)
    return bpy.context.view_layer.objects.active




def _apply_targets(human, spec):
    """spec = "name:weight,name:weight"（由插件按表型目录算好再传进来）。"""
    items = []
    for part in str(spec or "").split(","):
        if ":" not in part:
            continue
        name, _, weight = part.rpartition(":")
        try:
            items.append((name.strip(), float(weight)))
        except ValueError:
            continue
    loaded, warn = 0, []
    if not items:
        return {"loaded": 0, "warnings": warn}
    for modname in ("bl_ext.blender_org.mpfb", "mpfb"):
        try:
            ts = __import__(modname + ".services.targetservice",
                            fromlist=["TargetService"]).TargetService
        except Exception as exc:
            warn.append(f"{modname}: {type(exc).__name__}")
            continue
        for name, weight in items:
            try:
                path = ts.target_full_path(name)
                if not path:
                    warn.append(f"找不到 {name}")
                    continue
                # MPFB 会把 shape key 值夹到 1.0，>1 的强度靠叠加多张键实现
                w = max(0.0, min(8.0, float(weight)))
                stacks = []
                whole = int(w)
                frac = round(w - whole, 4)
                for i in range(whole):
                    stacks.append((1.0, "" if i == 0 else f"_s{i + 1}"))
                if frac > 1e-3:
                    stacks.append((frac, "" if whole == 0 else "_f"))
                if not stacks:
                    continue
                for si, (wv, suffix) in enumerate(stacks):
                    ts.load_target(human, path, weight=wv, name=name + suffix)
                    loaded += 1
            except Exception as exc:
                warn.append(f"{name}: {type(exc).__name__}")
        return {"loaded": loaded, "warnings": warn[:8]}
    return {"loaded": loaded, "warnings": warn[:8]}


def make_vrm_human(argv=None):
    """跑完整流程并返回 report dict（供插件算子/命令行共用）。"""
    if not mpfb_available():
        return {"ok": False,
                "error": "未检测到 MPFB2（bpy.ops.mpfb.create_human 不存在）",
                "hint": mpfb_hint(),
                "steps": [],
                "blender": tuple(bpy.app.version)}
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesh", default=None)
    ap.add_argument("--gender", default="neutral",
                    choices=["neutral", "male", "female"],
                    help="MPFB 表型性别：neutral / male / female")
    ap.add_argument("--muscle", type=float, default=0.5, help="0~1")
    ap.add_argument("--weight", type=float, default=0.5, help="0~1")
    ap.add_argument("--height", type=float, default=0.5, help="0~1")
    ap.add_argument("--age", type=float, default=0.5, help="0=婴儿 1=老年")
    ap.add_argument("--cupsize", type=float, default=0.5, help="0~1，仅女性有效")
    ap.add_argument("--muscle_torso", type=float, default=0.5)
    ap.add_argument("--muscle_arm", type=float, default=0.5)
    ap.add_argument("--muscle_leg", type=float, default=0.5)
    ap.add_argument("--butt", type=float, default=0.5)
    ap.add_argument("--bust", type=float, default=0.5)
    ap.add_argument("--race", default="universal")
    ap.add_argument("--targets", default="",
                    help="name:weight,name:weight（插件按表型目录算好）")
    ap.add_argument("--breastsize", default=None, help="兼容旧参数，已由 --cupsize 取代")
    ap.add_argument("--model-only", action="store_true",
                    help="只创建模型：不建骨架、不迁权重、不做 VRM（建模阶段用）")
    ap.add_argument("--pose", default="t", choices=("t", "a"),
                    help="参考姿态：t=T-pose（水平） a=A-pose（下垂 40°）")
    ap.add_argument("--export", default=None)
    ap.add_argument("--record", default=None)
    ap.add_argument("--title", default="MPFB T-pose Human (52 bones)")
    ap.add_argument("--author", default="DH_Plugin")
    ap.add_argument("--version", default="1.0")
    args = ap.parse_args(argv)

    report = {"steps": []}

    mesh = bpy.data.objects.get(args.mesh) if args.mesh else None
    if mesh is None:
        pheno = _phenotype_from_args(args)
        mesh = _create_human_with_phenotype(pheno)
        if mesh is None:
            report["ok"] = False
            report["error"] = "MPFB 建人体失败（HumanService 与算子都不可用）"
            return report
        report["steps"].append("create_human(" + _describe_phenotype(pheno) + ")")
        _col = new_model_collection()
        adopt_into(_col, mesh)
        focus_collection(_col)
        report["collection"] = _col.name


    # ---- 只建模：给出一个干净的网格就收工（不建骨架 / 不迁权重 / 不做 VRM）----
    if args.model_only:
        report["mode"] = "model_only"
        try:
            safe_op(bpy.ops.object.select_all, action='DESELECT')
            mesh.select_set(True)
            bpy.context.view_layer.objects.active = mesh
            safe_op(bpy.ops.mpfb.delete_helpers)
            report["steps"].append("delete_helpers")
            detail = _apply_targets(mesh, getattr(args, "targets", ""))
            if detail.get("loaded"):
                report["steps"].append(f"局部塑形 target：{detail['loaded']} 根")
            if detail.get("warnings"):
                report.setdefault("warnings", []).extend(detail["warnings"])
        except Exception as exc:
            report["delete_helpers"] = f"{type(exc).__name__}: {exc}"
        report["materials"] = ensure_materials(mesh)
        report["verts"] = len(mesh.data.vertices)
        report["dims"] = [round(v, 3) for v in mesh.dimensions]
        report["modifiers"] = [m.type for m in mesh.modifiers]
        report["note"] = "model_only：只建模型；需要骨架/权重请用 mode=rig 或 build_rig"
        if args.export:
            report["export_error"] = "model_only 不导出（.vrm 需要人形骨架）"
        print("VRM_HUMAN " + json.dumps(report, ensure_ascii=False)[:4000])
        report["ok"] = True
        if args.record:
            with open(args.record, "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=2)
        return report

    src_rig = next((o for o in bpy.data.objects
                    if o.type == 'ARMATURE' and o.parent is None and o != mesh), None)
    if src_rig is None or "upperarm01.L" not in [b.name for b in src_rig.data.bones]:
        safe_op(bpy.ops.object.select_all, action='DESELECT')
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = mesh
        safe_op(bpy.ops.mpfb.add_standard_rig)
        src_rig = next(o for o in bpy.data.objects
                       if o.type == 'ARMATURE' and o.name.startswith(mesh.name))
        report["steps"].append("add_standard_rig")

    report["source_rig"] = src_rig.name
    # 辅助几何体必须在**建骨架之后**删：MPFB 建骨架时会用到它们，先删会 float division by zero
    try:
        safe_op(bpy.ops.object.select_all, action='DESELECT')
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = mesh
        safe_op(bpy.ops.mpfb.delete_helpers)
        report["steps"].append("delete_helpers")
    except Exception as exc:
        report["delete_helpers"] = f"{type(exc).__name__}"
    make_mesh_tpose(mesh, src_rig, getattr(args, "pose", "t") or "t")
    report["steps"].append("apply_pose:" + str(getattr(args, "pose", "t") or "t"))
    report["tpose_dims"] = [round(v, 3) for v in mesh.dimensions]

    arm, bones = build_vrm_rig(mesh, src_rig)
    if report.get("collection"):
        adopt_into(bpy.data.collections.get(report["collection"]), mesh, arm)
        focus_collection(bpy.data.collections.get(report["collection"]))
    report["vrm_rig"] = arm.name
    report["bones"] = bones
    report["bone_count"] = len(bones)
    report["steps"].append("build_vrm_rig")

    report["weights"] = migrate_weights(mesh, bones, src_rig=src_rig)
    bind_by_name(mesh, arm)
    report["steps"].append("bind_by_name")
    report["vgroups"] = len(mesh.vertex_groups)

    bpy.data.objects.remove(src_rig, do_unlink=True)
    report["steps"].append("removed_source_rig")
    # 删骨架之后才能识别"死修改器"（此时它的 object 才变成 None）
    report["modifiers_removed"] = cleanup_modifiers(mesh)
    report["modifiers"] = [(m.type, getattr(getattr(m, "object", None), "name", None))
                           for m in mesh.modifiers]

    report["vrm_assign"] = assign_vrm_humanoid(arm)
    report["vrm_assign_explicit"] = assign_explicit(arm)
    report["vrm_meta"] = set_meta(arm, args.title, args.author, args.version)
    report["vrm_spring"] = assign_spring_bones(arm)
    report["materials"] = ensure_materials(mesh)
    report["vrm_validate"] = validate(arm)
    # 已取消「人物 / 骨骼分集合」

    if args.export:
        safe_op(bpy.ops.object.select_all, action='DESELECT')
        arm.select_set(True)
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = arm
        try:
            safe_op(bpy.ops.export_scene.vrm, filepath=args.export)
            report["export"] = args.export
        except Exception as exc:
            report["export_error"] = f"{type(exc).__name__}: {exc}"

    print("VRM_HUMAN " + json.dumps(report, ensure_ascii=False)[:4000])
    report["ok"] = True
    if args.record:
        with open(args.record, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
    return report


def main():
    rep = make_vrm_human()
    return 0 if rep.get("vrm_rig") else 1


if __name__ == "__main__":
    raise SystemExit(main())
