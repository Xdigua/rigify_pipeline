# -*- coding: utf-8 -*-
"""ops/bone_map.py —— 骨名/角色解析（纯通用，与任何外部插件无关）。

把"源骨名（mixamorig:* 风格 / 日文 MMD 名）"解析成
"目标骨架里对应的骨名"，支持 VRM 英文命名与 MMD 日文命名两套。
"""

import bpy
from .ik_controls import find_role

# Mixamo 风格源名 → 本骨架角色
_ROLE_BY_SRC = {
    "hips": "hips", "pelvis": "hips", "root": "hips",
    "spine": "spine", "spine1": "spine1", "spine2": "spine2", "chest": "spine1",
    "neck": "neck", "head": "head", "headtop_end": "headtop", "headtop": "headtop",
}
_SIDE_ROLE_ORDER = (
    ("shoulder", "shoulder"), ("upperarm", "upperarm"), ("forearm", "forearm"),
    ("lowerarm", "forearm"), ("hand", "hand"), ("thigh", "upleg"),
    ("upperleg", "upleg"), ("upleg", "upleg"), ("lowerleg", "leg"),
    ("shin", "leg"), ("calf", "leg"), ("foot", "foot"), ("toebase", "toe"),
    ("toe", "toe"), ("arm", "upperarm"), ("leg", "leg"),
)
_CONTROL_PREFIX = ("FK_", "CTRL_", "IK_", "POLE_", "JGL_", "JIGL_", "TWIST_",
                   "MCH-", "ORG-", "DEF-")
_FINGER_WORDS = ("thumb", "index", "middle", "ring", "pinky", "little")


# MMD 转换后的日文骨名（全角数字）
_JP_BODY = {
    ("hips", ""): ("下半身", "センター", "腰"),
    ("spine", ""): ("上半身",),
    ("spine1", ""): ("上半身2", "上半身３"),
    ("spine2", ""): ("上半身3", "上半身４"),
    ("neck", ""): ("首",),
    ("head", ""): ("頭",),
    ("headtop", ""): ("頭頂",),
    ("shoulder", "L"): ("左肩",), ("shoulder", "R"): ("右肩",),
    ("upperarm", "L"): ("左腕",), ("upperarm", "R"): ("右腕",),
    ("forearm", "L"): ("左ひじ",), ("forearm", "R"): ("右ひじ",),
    ("hand", "L"): ("左手首",), ("hand", "R"): ("右手首",),
    ("upleg", "L"): ("左足",), ("upleg", "R"): ("右足",),
    ("leg", "L"): ("左ひざ",), ("leg", "R"): ("右ひざ",),
    ("foot", "L"): ("左足首",), ("foot", "R"): ("右足首",),
    ("toe", "L"): ("左つま先",), ("toe", "R"): ("右つま先",),
}
_JP_FINGER = {"thumb": "親指", "index": "人指", "middle": "中指",
              "ring": "薬指", "pinky": "小指", "little": "小指"}


def _jp_bone(arm, role, side="", idx=0):
    """在骨架里找对应的日文（MMD）骨名。"""
    names = {b.name for b in arm.data.bones}
    if role in ("index", "middle", "ring", "pinky", "little", "thumb"):
        word = _JP_FINGER.get(role, role)
        pref = "左" if side == "L" else ("右" if side == "R" else "")
        # 全角数字：１ ２ ３；拇指是 ０ １ ２
        table = "０１２３４"
        digits = [idx] if role != "thumb" else [max(0, idx - 1), idx, idx + 1]
        for d in digits:
            d = max(0, min(len(table) - 1, d))
            for cand in (f"{pref}{word}{table[d]}", f"{pref}{word}{d}"):
                if cand in names:
                    return cand
        for n in names:
            if word in n and (not pref or n.startswith(pref)):
                return n
        return ""
    for cand in _JP_BODY.get((role, side), ()) + _JP_BODY.get((role, ""), ()):
        if cand in names:
            return cand
    return ""


def _norm(src):
    """mixamorig:LeftUpLeg → ('LeftUpLeg', 'L', 'upleg', 0)"""
    name = str(src).split(":")[-1].split("|")[-1]
    low = name.lower()
    side = ""
    if low.startswith("left") or low.endswith("_l") or low.endswith(".l"):
        side = "L"
    elif low.startswith("right") or low.endswith("_r") or low.endswith(".r"):
        side = "R"
    digits = "".join(ch for ch in low if ch.isdigit())
    core = low.replace("left", "").replace("right", "")
    core = core.replace("_l", "").replace("_r", "").replace(".l", "").replace(".r", "")
    core = "".join(ch for ch in core if not ch.isdigit())
    return name, side, core.strip("_ ."), int(digits) if digits else 0


_FINGER_CAP = {"index": "Index", "middle": "Middle", "ring": "Ring",
               "pinky": "Little", "little": "Little", "thumb": "Thumb"}


def _finger_target(arm, finger, side, idx):
    """Mixamo 手指第 idx 节 → 本骨架骨名（1 近 / 2 中 / 3 远 / 4 指尖）。"""
    cap = _FINGER_CAP.get(finger, finger.capitalize())
    pref = "left" if side == "L" else ("right" if side == "R" else "")
    sfx = "L" if side == "L" else "R"
    names = {b.name for b in arm.data.bones}
    if finger == "thumb":
        table = {1: f"{pref}ThumbMetacarpal", 2: f"{pref}ThumbProximal",
                 3: f"{pref}ThumbDistal", 4: f"Thumb4.{sfx}"}
    else:
        table = {1: f"{pref}{cap}Proximal", 2: f"{pref}{cap}Intermediate",
                 3: f"{pref}{cap}Distal", 4: f"{cap}4.{sfx}"}
    # 源骨架第 4 节通常是"指尖标记骨"（不动、无几何），驱动它会把指尖压扁 → 直接跳过
    if idx >= 4:
        return ""
    for key in (idx, 3, 2, 1):
        cand = table.get(key)
        if cand and cand in names:
            return cand
    return ""


def _role_of(src):
    """源名 → (角色, 侧, 序号)。"""
    name, side, core, digit = _norm(src)
    low = core.replace("_", "").replace(".", "").replace(" ", "")
    if any(w in low for w in _FINGER_WORDS):
        finger = next(w for w in _FINGER_WORDS if w in low)
        finger = "pinky" if finger in ("pinky", "little") else finger
        return finger, side, (digit or 1)
    if low in _ROLE_BY_SRC:
        role = _ROLE_BY_SRC[low]
        if role == "spine":
            role = {1: "spine1", 2: "spine2"}.get(digit, "spine")
        return role, side, 0
    for key, role in _SIDE_ROLE_ORDER:
        if low.startswith(key) or key in low:
            return role, side, 0
    return "", side, 0


def _target_for(arm, src):
    """源骨名 → 本骨架骨名（英文优先，失败退日文）。"""
    role, side, idx = _role_of(src)
    if not role:
        return ""
    if role == "head":
        for b in arm.data.bones:
            if b.name.startswith(_CONTROL_PREFIX):
                continue
            if b.name.lower() in ("head", "頭"):
                return b.name
        return _jp_bone(arm, "head", side, idx)
    if role == "headtop":
        for cand in ("HeadTop_End", "頭頂"):
            if cand in arm.data.bones:
                return cand
        return ""
    if role in ("index", "middle", "ring", "pinky", "thumb"):
        strict = _finger_target(arm, role, side, idx)
        if strict:
            return strict
        return _jp_bone(arm, role, side, idx)
    # 身体：先英文角色，再日文
    eng = find_role(arm, role, side) if side else find_role(arm, role)
    if eng and not eng.startswith(_CONTROL_PREFIX):
        return eng
    return _jp_bone(arm, role, side, idx)


