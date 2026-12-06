# -*- coding: utf-8 -*-
"""ops/rig_standard.py —— 照着 标准 参考骨架（Y Bot，65 骨）把角色骨架补齐/对齐。

参考拓扑（65 根）：
    Hips
    ├ Spine → Spine1 → Spine2 ┬ Neck → Head → HeadTop_End
    │                         ├ Shoulder.L → Arm.L → ForeArm.L → Hand.L → (拇指 4 + 四指各 4)
    │                         └ Shoulder.R → ...同样
    ├ UpLeg.L → Leg.L → Foot.L → ToeBase.L → Toe_End.L
    └ UpLeg.R → ...同样

本模块做三件事：
1. **审计**：把当前骨架的变形骨按角色映射到参考拓扑，报出缺哪些、多哪些；
2. **补齐**：缺的骨按父骨方向外推生成（指节末端、脚趾末端、HeadTop_End），并把父骨的权重
   分一半给新末端骨（权重和仍为 1，末端区域才受影响）；
3. **改名**（可选）：统一成**不加前缀**的通用命名（Hips / LeftArm / LeftHandIndex1 …），
   连带改顶点组名。标准 动作重定向是按骨名匹配的，前缀可有可无。
"""

import bpy
from mathutils import Vector

from .base import store, activate

# 角色 → 参考拓扑名（左）；右侧把 Left 换 Right
CHAIN_L = [
    ("hips", "Hips", None),
    ("spine", "Spine", "Hips"),
    ("spine1", "Spine1", "Spine"),
    ("spine2", "Spine2", "Spine1"),
    ("neck", "Neck", "Spine2"),
    ("head", "Head", "Neck"),
    ("headtop", "HeadTop_End", "Head"),
]
ARM_L = [
    ("shoulder", "LeftShoulder", "Spine2"),
    ("upperarm", "LeftArm", "LeftShoulder"),
    ("forearm", "LeftForeArm", "LeftArm"),
    ("hand", "LeftHand", "LeftForeArm"),
]
LEG_L = [
    ("upleg", "LeftUpLeg", "Hips"),
    ("leg", "LeftLeg", "LeftUpLeg"),
    ("foot", "LeftFoot", "LeftLeg"),
    ("toe", "LeftToeBase", "LeftFoot"),
    ("toe_end", "LeftToe_End", "LeftToeBase"),
]
FINGERS = [
    ("thumb", "Thumb", 4),
    ("index", "Index", 4),
    ("middle", "Middle", 4),
    ("ring", "Ring", 4),
    ("little", "Pinky", 4),
]

# 源骨架命名 → 角色（覆盖 VRM / MPFB / Rigify / 标准 四套）
SOURCE_PATTERNS = {
    "hips": ("hips", "pelvis"),
    "spine": ("spine", "spine.001", "spine_01", "abdomen"),
    "spine1": ("spine1", "spine.002", "chest", "spine_02", "spine2"),
    "spine2": ("spine2", "spine.003", "upperchest", "spine_03"),
    "neck": ("neck",),
    "head": ("head",),
    "headtop": ("headtop_end", "headtop", "head_end", "headtopend"),
    "shoulder": ("shoulder", "clavicle"),
    "upperarm": ("upperarm", "upper_arm", "arm", "arm.l", "arm.r"),
    "forearm": ("lowerarm", "forearm", "lower_arm", "forearm.l", "forearm.r"),
    "hand": ("hand",),
    "upleg": ("upperleg", "thigh", "upleg", "upper_leg", "leg.l", "leg.r"),
    "leg": ("lowerleg", "shin", "leg", "calf", "lower_leg"),
    "foot": ("foot", "ankle"),
    "toe": ("toes", "toebase", "toe", "ball"),
    "toe_end": ("toe_end", "toetip", "toe_end.l", "toe_end.r"),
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
    return next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)


def _key(name):
    return name.split(":")[-1].lower().replace("-", "").replace("_", "").replace(".", "")


def _side_of(name):
    """左右判定。注意 hand.L_01 / upper_arm.L_01.001 这种 Rigify 命名也要判对。"""
    low = name.lower()
    if name.startswith(("左", "左_")):
        return "L"
    if name.startswith(("右", "右_")):
        return "R"
    l_hit = (low.endswith((".l", "_l")) or ".l_" in low or "_l_" in low
             or "left" in low or low.startswith("l_"))
    r_hit = (low.endswith((".r", "_r")) or ".r_" in low or "_r_" in low
             or "right" in low or low.startswith("r_"))
    if l_hit and not r_hit:
        return "L"
    if r_hit and not l_hit:
        return "R"
    if l_hit and r_hit:            # 同时命中（如 left_...right_）按结尾算
        return "L" if low.endswith((".l", "_l")) else "R"
    return ""


def _pick(arm, role, side=""):
    """按角色取骨（只看变形骨）。"""
    pats = SOURCE_PATTERNS.get(role, ())
    best = None
    for b in arm.data.bones:
        # 控制骨/扭转骨一律不参与角色匹配（否则 upperarm 会匹配到 TWIST_upperarm）
        if b.name.startswith(("FK_", "CTRL_", "IK_", "POLE_", "JIGL_", "TWIST_", "MCH_", "ORG-")):
            continue
        if not b.use_deform:
            continue
        low = _key(b.name)
        for p in pats:
            pk = _key(p)
            if low == pk or low.endswith(pk) or low.startswith(pk):
                s = _side_of(b.name)
                if side and s and s != side:
                    continue
                if side and not s:
                    continue
                # 优先完全匹配，其次后缀匹配
                if low == pk:
                    return b.name
                best = best or b.name
    return best


def _finger_pick(arm, finger, joint_index, side):
    """取手指第 n 节（1 起）。按 VRM/MPFB/Rigify 命名规律找。"""
    low_side = "left" if side == "L" else "right"
    alias = {"little": ("little", "pinky"), "thumb": ("thumb",),
             "index": ("index",), "middle": ("middle",), "ring": ("ring",)}.get(
                 finger, (finger.lower(),))
    want = tuple(f"{low_side}{a}" for a in alias) + tuple(alias) + \
           tuple(f"{low_side}_{a}" for a in alias)
    cands = []
    for b in arm.data.bones:
        if not b.use_deform:
            continue
        n = _key(b.name)
        if not any(n.startswith(w) or w in n for w in want):
            continue
        if _side_of(b.name) not in ("", side):
            continue
        order = 0
        for tag, idx in (("metacarpal", 1), ("proximal", 1 if finger != "thumb" else 2),
                         ("intermediate", 2), ("distal", 3), ("1", 1), ("2", 2),
                         ("3", 3), ("4", 4)):
            if tag in n:
                order = idx
                break
        cands.append((order, n, b.name))
    cands.sort()
    if not cands:
        return None
    if joint_index <= len(cands):
        return cands[joint_index - 1][2]
    return cands[-1][2]


def _deform_bones(arm):
    return [b for b in arm.data.bones
            if b.use_deform and not b.name.startswith(("FK_", "CTRL_", "IK_", "POLE_", "JIGL_", "TWIST_"))]


def _looks_rigify(arm):
    names = [b.name for b in arm.data.bones]
    if not names:
        return False
    rigged = sum(1 for n in names if n.startswith(("ORG-", "DEF-", "MCH-", "FK-", "IK-")))
    return rigged >= max(8, len(names) * 0.25)


def audit(armature_name=None, allow_rigify=False):
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    if _looks_rigify(arm) and not allow_rigify:
        return {"ok": False, "rigify": True,
                "error": "这是 Rigify 生成的骨架（ORG-/DEF-/MCH- 命名），不适用标准 65 骨检查",
                "hint": "补骨请用 Rigify 元骨架（rp.rig_rigify_layer），或传 allow_rigify=true 强行检查"}
    deform = _deform_bones(arm)
    found = {}
    for role in ("hips", "spine", "spine1", "spine2", "neck", "head", "headtop"):
        found[role] = _pick(arm, role)
    for role in ("shoulder", "upperarm", "forearm", "hand", "upleg", "leg", "foot", "toe", "toe_end"):
        for side in ("L", "R"):
            found[f"{role}_{side}"] = _pick(arm, role, side)
    for finger, _label, joints in FINGERS:
        for side in ("L", "R"):
            # 同一根骨不能同时算两节：从近到远分配，重复的算"缺"
            seen = []
            for j in range(1, joints + 1):
                nm = _finger_pick(arm, finger, j, side)
                if nm and nm not in seen:
                    seen.append(nm)
                    found[f"{finger}{j}_{side}"] = nm
                else:
                    found[f"{finger}{j}_{side}"] = None
    missing = sorted(k for k, v in found.items() if not v)
    mapped = {k: v for k, v in found.items() if v}
    used = set(mapped.values())
    extra = sorted(b.name for b in deform if b.name not in used)
    return {"ok": True, "armature": arm.name, "deform_count": len(deform),
            "reference_count": 65, "mapped": mapped, "missing": missing, "extra": extra,
            "gap": 65 - len(mapped)}


def _extrapolate(arm, parent_bone, factor=0.9, max_len=0.05):
    """沿父骨方向外推一节（指节末端 / 脚趾末端 / 头顶）。
    加 max_len 上限，避免 HeadTop_End 变成头上的一根长刺。"""
    d = (Vector(parent_bone.tail_local) - Vector(parent_bone.head_local))
    if d.length < 1e-6:
        d = Vector((0, 0, 1)) * 0.01
    length = min(d.length * factor, max_len)
    tail = Vector(parent_bone.tail_local) + d.normalized() * length
    return Vector(parent_bone.tail_local), tail


def fix(armature_name=None, rename=False, create=True, split_weights=True,
        allow_rigify=False):
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    rep = audit(arm.name, allow_rigify=allow_rigify)
    if not rep.get("ok"):
        return rep
    made, renamed = [], []
    mesh_objs = [o for o in bpy.data.objects
                 if o.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == arm
                                             for m in o.modifiers)]

    # 1) 补骨
    if create and rep["missing"]:
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        activate(arm)
        bpy.ops.object.mode_set(mode='EDIT')
        eb = arm.data.edit_bones
        todo = {}
        for key in rep["missing"]:
            if key == "headtop":
                pb = _pick(arm, "head")
                if pb and pb in eb:
                    hd, tl = _extrapolate(arm, arm.data.bones[pb], 1.0)
                    b = eb.new("HeadTop_End")
                    b.head, b.tail = hd, tl
                    b.parent = eb[pb]
                    b.use_deform = True
                    made.append(b.name)
                continue
            for role, label, count in FINGERS:
                for j in range(1, count + 1):
                    if key != f"{role}{j}_L" and key != f"{role}{j}_R":
                        continue
                    side = key[-1]
                    prev = rep["mapped"].get(f"{role}{j - 1}_{side}") or rep["mapped"].get(f"hand_{side}")
                    if not prev or prev not in eb:
                        continue
                    nm = f"{label}{j}" + (".L" if side == "L" else ".R")
                    if nm in eb:
                        continue
                    hd, tl = _extrapolate(arm, arm.data.bones[prev], 0.9)
                    b = eb.new(nm)
                    b.head, b.tail = hd, tl
                    b.parent = eb[prev]
                    b.use_deform = True
                    made.append(b.name)
            for role, nm_l in (("toe_end", None),):
                for side in ("L", "R"):
                    if key != f"toe_end_{side}":
                        continue
                    prev = rep["mapped"].get(f"toe_{side}")
                    if not prev or prev not in eb:
                        continue
                    nm = "Toe_End" + (".L" if side == "L" else ".R")
                    if nm in eb:
                        continue
                    hd, tl = _extrapolate(arm, arm.data.bones[prev], 0.9)
                    b = eb.new(nm)
                    b.head, b.tail = hd, tl
                    b.parent = eb[prev]
                    b.use_deform = True
                    made.append(b.name)
        bpy.ops.object.mode_set(mode='OBJECT')

    # 2) 新骨权重组：父骨权重对半分
    new_groups = []
    if made and split_weights:
        rep2 = audit(arm.name)
        for nm in made:
            b = arm.data.bones.get(nm)
            if b is None or b.parent is None:
                continue
            src = b.parent.name
            for mo in mesh_objs:
                vg_src = mo.vertex_groups.get(src)
                if vg_src is None:
                    continue
                vg_new = mo.vertex_groups.get(nm) or mo.vertex_groups.new(name=nm)
                # 只分"父骨末端附近"的权重
                head = Vector(b.head_local)
                rad = max((Vector(b.tail_local) - head).length * 1.6, 0.01)
                idx = []
                for v in mo.data.vertices:
                    if (v.co - head).length > rad:
                        continue
                    w = 0.0
                    for g in v.groups:
                        if g.group == vg_src.index:
                            w = g.weight
                            break
                    if w > 0.001:
                        idx.append((v.index, w))
                if not idx:
                    continue
                vg_new.add([i for i, _w in idx], 0.5, 'REPLACE')
                vg_src.add([i for i, _w in idx], 0.5, 'REPLACE')
                new_groups.append(f"{nm}（{len(idx)} 顶点）")

    # 3) 改名（可选）：骨 + 顶点组
    if rename:
        rep3 = audit(arm.name)
        table = {}
        for key, src in rep3["mapped"].items():
            if not src:
                continue
            tgt = None
            if key in ("hips", "spine", "spine1", "spine2", "neck", "head", "headtop"):
                tgt = {"hips": "Hips", "spine": "Spine", "spine1": "Spine1", "spine2": "Spine2",
                       "neck": "Neck", "head": "Head", "headtop": "HeadTop_End"}[key]
            elif key in ("shoulder", "upperarm", "forearm", "hand", "upleg", "leg", "foot", "toe", "toe_end"):
                for side in ("L", "R"):
                    if key == f"_{side}":
                        pass
            if key.endswith("_L") or key.endswith("_R"):
                side = key[-1]
                short = key[:-2]
                s2 = "Left" if side == "L" else "Right"
                m = {"shoulder": "Shoulder", "upperarm": "Arm", "forearm": "ForeArm",
                     "hand": "Hand", "upleg": "UpLeg", "leg": "Leg", "foot": "Foot",
                     "toe": "ToeBase", "toe_end": "Toe_End", "headtop": "HeadTop_End"}
                if short in m:
                    tgt = s2 + m[short]
                elif short[:-1] in [f[0] for f in FINGERS]:
                    for finger, label, joints in FINGERS:
                        if short == f"{finger}{short[-1:]}" or short.startswith(finger):
                            tgt = s2 + "Hand" + label + short[-1]
                            break
            if tgt and tgt != src:
                table[src] = tgt
        for old, new in table.items():
            b = arm.data.bones.get(old)
            if b is None or new in arm.data.bones:
                continue
            b.name = new
            for mo in mesh_objs:
                vg = mo.vertex_groups.get(old)
                if vg is not None:
                    vg.name = new
            renamed.append(f"{old}→{new}")

    after = audit(arm.name)
    rep_out = {"ok": True, "armature": arm.name, "before": rep["deform_count"],
               "after": after["deform_count"], "reference": 65,
               "missing_before": len(rep["missing"]), "missing_after": len(after["missing"]),
               "made": made, "renamed": renamed, "weights": new_groups,
               "extra_after": after["extra"]}
    return rep_out


class RP_OT_rig_audit_standard(bpy.types.Operator):
    bl_idname = "rp.rig_audit_standard"
    bl_label = "骨架一致性检查"
    bl_description = "对照 标准 参考骨架（65 骨）报出缺骨/多骨/映射结果"
    bl_options = {'REGISTER'}

    def execute(self, context):
        rep = audit()
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{rep['deform_count']} 变形骨 / 参考 65，缺 {len(rep['missing'])}，"
                              f"多 {len(rep['extra'])}")
        return {'FINISHED'}


class RP_OT_rig_fix_standard(bpy.types.Operator):
    bl_idname = "rp.rig_fix_standard"
    bl_label = "补齐到 65 骨"
    bl_description = ("按 标准 参考拓扑补出缺失的骨（指节末端 / 脚趾末端 / HeadTop_End），"
                      "父骨权重分一半给新末端骨")
    bl_options = {'REGISTER', 'UNDO'}

    rename: bpy.props.BoolProperty(name="改名为通用命名（不加前缀）", default=False,
                                   description="把骨名统一成 Hips / LeftArm / LeftHandIndex1 这种通用写法，不加  前缀")

    def execute(self, context):
        rep = fix(rename=self.rename)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{rep['before']} → {rep['after']} 骨（参考 65），"
                              f"新增 {len(rep['made'])}，改名 {len(rep['renamed'])}")
        return {'FINISHED'}


CLASSES = (RP_OT_rig_audit_standard, RP_OT_rig_fix_standard)
