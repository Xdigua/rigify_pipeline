# -*- coding: utf-8 -*-
"""ops/phenotype_catalog.py —— MPFB 身体塑形目录（面板与算子共用一份定义）。

本机 MPFB 的 `data/targets/` 里有 1477 个变形目标，这里按"部位 × 方向"挑出可用的一组：
每个滑条 0~1，0.5 = 中性（不加载任何 target），
> 0.5 加载 `-incr`（或 `-up`），< 0.5 加载 `-decr`（或 `-down`），权重 = |v-0.5| × 2。

* 手臂 / 腿 的肌肉、脂肪、粗细、腿型都是**左右各一份**（`l-` / `r-` 前缀），
  所以可以只练一边；
* 胸部 / 腹部 / 臀髋是单条；
* `female_only` 的条目在男性时由面板隐藏（腿部/手臂不分性别）。

目标名已逐个核对过本机文件（1477 个 target 里存在）。
"""


# 每条滑条到底改什么（面板里悬停显示）
DESC = {
    # ---- 躯干
    "torso_muscle": "胸大肌 + 背阔肌的厚度，只加肌肉不加脂肪",
    "shoulder": "两侧肩点的距离（肩宽），影响锁骨与三角肌起点",
    "torso_depth": "胸腔前后厚度（侧面看变厚/变薄）",
    "torso_width": "胸腔左右宽度（正面看变宽/变窄）",
    "waist": "腰围，改的是肋骨下缘到髂骨之间的那一圈",
    "bust_circ": "胸围（含胸部与背部的整体一圈）",
    "vshape": "倒三角轮廓：肩宽加大 + 腰收窄的组合",
    # ---- 腹部 / 臀髋 / 胸部
    "stomach": "腹部紧致度（脂肪变薄、腹肌更贴）",
    "pregnant": "小腹前凸（孕期肚子那种形状）",
    "butt": "臀大肌体积（侧面翘度与正面宽度都会变）",
    "hip_width": "髋骨左右宽度（骨盆外扩）",
    "hip_depth": "髋部前后厚度",
    "pelvis": "骨盆区域的紧致度与收窄",
    "bust": "乳房体积（女性；up 抬高饱满 / down 平缓）",
    "bust_dist": "两侧乳房间距（聚拢 ↔ 分开）",
    "bust_point": "乳房前突程度（挺 ↔ 平）",
    # ---- 手臂
    "arm_muscle_L": "左上臂 + 左前臂 + 左肩三角肌的肌肉厚度",
    "arm_muscle_R": "右上臂 + 右前臂 + 右肩三角肌的肌肉厚度",
    "arm_fat_L": "左上臂 + 左前臂的皮下脂肪（整段变圆）",
    "arm_fat_R": "右上臂 + 右前臂的皮下脂肪（整段变圆）",
    "arm_width_L": "左侧整条手臂（含手腕）的横截面缩放，范围最大",
    "arm_width_R": "右侧整条手臂（含手腕）的横截面缩放，范围最大",
    "arm_len_upper": "上臂长度（肩到肘），左右一起改；改完要重新绑骨",
    "arm_len_lower": "前臂长度（肘到腕），左右一起改；改完要重新绑骨",
    "arm_circ": "上臂围（肩下最粗那一圈）",
    # ---- 腿
    "leg_muscle_L": "左大腿 + 左小腿的肌肉厚度",
    "leg_muscle_R": "右大腿 + 右小腿的肌肉厚度",
    "leg_fat_L": "左大腿 + 左小腿的皮下脂肪（上缘会带到一点臀）",
    "leg_fat_R": "右大腿 + 右小腿的皮下脂肪（上缘会带到一点臀）",
    "leg_width_L": "左侧整条腿的横截面缩放",
    "leg_width_R": "右侧整条腿的横截面缩放",
    "leg_shape_L": "左腿膝部内外翻：往 X 型（膝内扣）或 O 型（膝外张）",
    "leg_shape_R": "右腿膝部内外翻：往 X 型（膝内扣）或 O 型（膝外张）",
    "leg_len_upper": "大腿长度（髋到膝），左右一起改；改完要重新绑骨",
    "leg_len_lower": "小腿长度（膝到踝），左右一起改；改完要重新绑骨",
    "thigh_circ": "大腿围（最粗那一圈）",
    "calf_circ": "小腿围",
    # ---- 手
    "hand_scale_L": "左手整体大小（手掌 + 五指按比例缩放）",
    "hand_scale_R": "右手整体大小（手掌 + 五指按比例缩放）",
    "finger_len_L": "左手五指长度（手掌不变，只伸长手指）",
    "finger_len_R": "右手五指长度（手掌不变，只伸长手指）",
    "finger_dia_L": "左手五指粗细",
    "finger_dia_R": "右手五指粗细",
    "wrist_circ": "手腕围（手掌与手臂交界处）",
    # ---- 脚
    "foot_scale_L": "左脚整体大小（长宽高一起）",
    "foot_scale_R": "右脚整体大小（长宽高一起）",
    "foot_len_L": "左脚前后长度（脚尖到脚跟）",
    "foot_len_R": "右脚前后长度（脚尖到脚跟）",
    "foot_width_L": "左脚左右宽度（脚掌宽）",
    "foot_width_R": "右脚左右宽度（脚掌宽）",
    "ankle_circ": "脚踝围",
}


def _lr(base):
    """l-xxx-incr → [l-xxx-incr, r-xxx-incr]。"""
    if base.startswith("l-"):
        return [base, "r-" + base[2:]]
    return [base]


def _expand(bases):
    out = []
    for b in bases:
        out.extend(_lr(b))
    return out


# key, label, group, female_only, incr bases, decr bases
_RAW = [
    # ---------------------------------------------------------------- 躯干
    ("torso_muscle", "胸肌/背肌", "躯干", False,
     ["torso-muscle-pectoral-incr", "torso-muscle-dorsi-incr"],
     ["torso-muscle-pectoral-decr", "torso-muscle-dorsi-decr"]),
    ("shoulder", "肩宽", "躯干", False,
     ["measure-shoulder-dist-incr"], ["measure-shoulder-dist-decr"]),
    ("torso_depth", "上身厚", "躯干", False,
     ["torso-scale-depth-incr"], ["torso-scale-depth-decr"]),
    ("torso_width", "上身宽", "躯干", False,
     ["torso-scale-horiz-incr"], ["torso-scale-horiz-decr"]),
    ("waist", "腰围", "躯干", False,
     ["measure-waist-circ-incr"], ["measure-waist-circ-decr"]),
    ("bust_circ", "胸围", "躯干", False,
     ["measure-bust-circ-incr"], ["measure-bust-circ-decr"]),
    ("vshape", "V 型轮廓", "躯干", False,
     ["torso-vshape-incr"], ["torso-vshape-decr"]),

    # ---------------------------------------------------------------- 腹部
    ("stomach", "腹部紧致", "腹部", False,
     ["stomach-tone-incr"], ["stomach-tone-decr"]),
    ("pregnant", "小腹隆起", "腹部", False,
     ["stomach-pregnant-incr"], ["stomach-pregnant-decr"]),

    # ---------------------------------------------------------------- 臀 / 髋
    ("butt", "臀部体积", "臀髋", False,
     ["buttocks-volume-incr"], ["buttocks-volume-decr"]),
    ("hip_width", "髋宽", "臀髋", False,
     ["hip-scale-horiz-incr"], ["hip-scale-horiz-decr"]),
    ("hip_depth", "髋厚", "臀髋", False,
     ["hip-scale-depth-incr"], ["hip-scale-depth-decr"]),
    ("pelvis", "骨盆紧致", "臀髋", False,
     ["pelvis-tone-incr"], ["pelvis-tone-decr"]),

    # ---------------------------------------------------------------- 胸部（女）
    ("bust", "胸部体积", "胸部", True,
     ["breast-volume-vert-up"], ["breast-volume-vert-down"]),
    ("bust_dist", "胸部间距", "胸部", True,
     ["breast-dist-incr"], ["breast-dist-decr"]),
    ("bust_point", "胸部挺度", "胸部", True,
     ["breast-point-incr"], ["breast-point-decr"]),

    # ---------------------------------------------------------------- 手臂（左右）
    ("arm_muscle_L", "左臂肌肉", "手臂", False,
     ["l-upperarm-muscle-incr", "l-lowerarm-muscle-incr",
      "l-upperarm-shoulder-muscle-incr"],
     ["l-upperarm-muscle-decr", "l-lowerarm-muscle-decr",
      "l-upperarm-shoulder-muscle-decr"]),
    ("arm_muscle_R", "右臂肌肉", "手臂", False,
     ["r-upperarm-muscle-incr", "r-lowerarm-muscle-incr",
      "r-upperarm-shoulder-muscle-incr"],
     ["r-upperarm-muscle-decr", "r-lowerarm-muscle-decr",
      "r-upperarm-shoulder-muscle-decr"]),
    ("arm_fat_L", "左臂脂肪", "手臂", False,
     ["l-upperarm-fat-incr", "l-lowerarm-fat-incr"],
     ["l-upperarm-fat-decr", "l-lowerarm-fat-decr"]),
    ("arm_fat_R", "右臂脂肪", "手臂", False,
     ["r-upperarm-fat-incr", "r-lowerarm-fat-incr"],
     ["r-upperarm-fat-decr", "r-lowerarm-fat-decr"]),
    ("arm_width_L", "左臂粗细", "手臂", False,
     ["l-upperarm-scale-horiz-incr", "l-lowerarm-scale-horiz-incr", "measure-upperarm-circ-incr"],
     ["l-upperarm-scale-horiz-decr", "l-lowerarm-scale-horiz-decr", "measure-upperarm-circ-decr"]),
    ("arm_width_R", "右臂粗细", "手臂", False,
     ["r-upperarm-scale-horiz-incr", "r-lowerarm-scale-horiz-incr", "measure-upperarm-circ-incr"],
     ["r-upperarm-scale-horiz-decr", "r-lowerarm-scale-horiz-decr", "measure-upperarm-circ-decr"]),

    # ---------------------------------------------------------------- 腿（左右）
    ("leg_muscle_L", "左腿肌肉", "腿", False,
     ["l-upperleg-muscle-incr", "l-lowerleg-muscle-incr"],
     ["l-upperleg-muscle-decr", "l-lowerleg-muscle-decr"]),
    ("leg_muscle_R", "右腿肌肉", "腿", False,
     ["r-upperleg-muscle-incr", "r-lowerleg-muscle-incr"],
     ["r-upperleg-muscle-decr", "r-lowerleg-muscle-decr"]),
    ("leg_fat_L", "左腿脂肪", "腿", False,
     ["l-upperleg-fat-incr", "l-lowerleg-fat-incr"],
     ["l-upperleg-fat-decr", "l-lowerleg-fat-decr"]),
    ("leg_fat_R", "右腿脂肪", "腿", False,
     ["r-upperleg-fat-incr", "r-lowerleg-fat-incr"],
     ["r-upperleg-fat-decr", "r-lowerleg-fat-decr"]),
    ("leg_width_L", "左腿粗细", "腿", False,
     ["l-upperleg-scale-horiz-incr", "l-lowerleg-scale-horiz-incr",
      "measure-thigh-circ-incr", "measure-calf-circ-incr",
      "l-upperleg-scale-depth-incr", "l-lowerleg-scale-depth-incr", "measure-knee-circ-incr"],
     ["l-upperleg-scale-horiz-decr", "l-lowerleg-scale-horiz-decr",
      "measure-thigh-circ-decr", "measure-calf-circ-decr",
      "l-upperleg-scale-depth-decr", "l-lowerleg-scale-depth-decr", "measure-knee-circ-decr"]),
    ("leg_width_R", "右腿粗细", "腿", False,
     ["r-upperleg-scale-horiz-incr", "r-lowerleg-scale-horiz-incr",
      "measure-thigh-circ-incr", "measure-calf-circ-incr",
      "r-upperleg-scale-depth-incr", "r-lowerleg-scale-depth-incr", "measure-knee-circ-incr"],
     ["r-upperleg-scale-horiz-decr", "r-lowerleg-scale-horiz-decr",
      "measure-thigh-circ-decr", "measure-calf-circ-decr",
      "r-upperleg-scale-depth-decr", "r-lowerleg-scale-depth-decr", "measure-knee-circ-decr"]),
    ("leg_shape_L", "左腿型(O↔X)", "腿", False,
     ["l-leg-valgus-incr"], ["l-leg-valgus-decr"]),
    ("leg_shape_R", "右腿型(O↔X)", "腿", False,
     ["r-leg-valgus-incr"], ["r-leg-valgus-decr"]),

    # ------------------------------------------------------------ 手臂长度 / 围度（左右一起）
    ("arm_len_upper", "上臂长", "手臂", False,
     ["measure-upperarm-length-incr"], ["measure-upperarm-length-decr"]),
    ("arm_len_lower", "前臂长", "手臂", False,
     ["measure-lowerarm-length-incr"], ["measure-lowerarm-length-decr"]),
    ("arm_circ", "上臂围", "手臂", False,
     ["measure-upperarm-circ-incr"], ["measure-upperarm-circ-decr"]),

    # ------------------------------------------------------------ 腿长度 / 围度（左右一起）
    ("leg_len_upper", "大腿长", "腿", False,
     ["measure-upperleg-height-incr"], ["measure-upperleg-height-decr"]),
    ("leg_len_lower", "小腿长", "腿", False,
     ["measure-lowerleg-height-incr"], ["measure-lowerleg-height-decr"]),
    ("thigh_circ", "大腿围", "腿", False,
     ["measure-thigh-circ-incr"], ["measure-thigh-circ-decr"]),
    ("calf_circ", "小腿围", "腿", False,
     ["measure-calf-circ-incr"], ["measure-calf-circ-decr"]),

    # ------------------------------------------------------------ 手（左右分开）
    ("hand_scale_L", "左手大小", "手", False,
     ["l-hand-scale-incr"], ["l-hand-scale-decr"]),
    ("hand_scale_R", "右手大小", "手", False,
     ["r-hand-scale-incr"], ["r-hand-scale-decr"]),
    ("finger_len_L", "左手指长", "手", False,
     ["l-hand-fingers-length-incr"], ["l-hand-fingers-length-decr"]),
    ("finger_len_R", "右手指长", "手", False,
     ["r-hand-fingers-length-incr"], ["r-hand-fingers-length-decr"]),
    ("finger_dia_L", "左手指粗", "手", False,
     ["l-hand-fingers-diameter-incr"], ["l-hand-fingers-diameter-decr"]),
    ("finger_dia_R", "右手指粗", "手", False,
     ["r-hand-fingers-diameter-incr"], ["r-hand-fingers-diameter-decr"]),
    ("wrist_circ", "手腕围", "手", False,
     ["measure-wrist-circ-incr"], ["measure-wrist-circ-decr"]),

    # ------------------------------------------------------------ 脚（左右分开）
    ("foot_scale_L", "左脚大小", "脚", False,
     ["l-foot-scale-incr"], ["l-foot-scale-decr"]),
    ("foot_scale_R", "右脚大小", "脚", False,
     ["r-foot-scale-incr"], ["r-foot-scale-decr"]),
    ("foot_len_L", "左脚长", "脚", False,
     ["l-foot-scale-depth-incr"], ["l-foot-scale-depth-decr"]),
    ("foot_len_R", "右脚长", "脚", False,
     ["r-foot-scale-depth-incr"], ["r-foot-scale-depth-decr"]),
    ("foot_width_L", "左脚宽", "脚", False,
     ["l-foot-scale-horiz-incr"], ["l-foot-scale-horiz-decr"]),
    ("foot_width_R", "右脚宽", "脚", False,
     ["r-foot-scale-horiz-incr"], ["r-foot-scale-horiz-decr"]),
    ("ankle_circ", "脚踝围", "脚", False,
     ["measure-ankle-circ-incr"], ["measure-ankle-circ-decr"]),
]

def _names_for(key, bases):
    """带 _L / _R 后缀的条目已是单侧，不能再展开（否则左右会一起动）。"""
    if key.endswith("_L") or key.endswith("_R"):
        return list(bases)
    return _expand(bases)


CATALOG = [
    {"key": k, "label": lab, "group": grp, "female_only": fem,
     "incr": _names_for(k, incr), "decr": _names_for(k, decr),
     "desc": DESC.get(k, "")}
    for k, lab, grp, fem, incr, decr in _RAW
]

GROUPS = ("躯干", "腹部", "臀髋", "胸部", "手臂", "腿", "手", "脚")

NEUTRAL = 0.5


# ============================================================ 面部（⑤ 捏脸面板）
# 同样 0.5 = 中性；带 _L / _R 的是单侧（眼/耳/颊/眉可左右分开）。
_FACE_RAW = [
    # ---------------- 头 / 颈
    ("head_width", "头宽", "头颈", False,
     ["head-scale-horiz-incr"], ["head-scale-horiz-decr"]),
    ("head_height", "头高", "头颈", False,
     ["head-scale-vert-incr"], ["head-scale-vert-decr"]),
    ("head_depth", "头深", "头颈", False,
     ["head-scale-depth-incr"], ["head-scale-depth-decr"]),
    ("head_round", "脸变圆", "头颈", False,
     ["head-fat-incr"], ["head-fat-decr"]),
    ("head_angle", "脸型(尖↔方)", "头颈", False,
     ["head-angle-out"], ["head-angle-in"]),
    ("head_back", "后脑厚度", "头颈", False,
     ["head-back-scale-depth-incr"], ["head-back-scale-depth-decr"]),
    ("neck_circ", "颈围", "头颈", False,
     ["measure-neck-circ-incr"], ["measure-neck-circ-decr"]),
    ("neck_len", "颈长", "头颈", False,
     ["measure-neck-height-incr"], ["measure-neck-height-decr"]),
    ("neck_double", "双下巴", "头颈", False,
     ["neck-double-incr"], ["neck-double-decr"]),

    # ---------------- 额头
    ("forehead_h", "额头高度", "额头", False,
     ["forehead-scale-vert-incr"], ["forehead-scale-vert-decr"]),
    ("forehead_temple", "太阳穴", "额头", False,
     ["forehead-temple-incr"], ["forehead-temple-decr"]),
    ("forehead_out", "额头前倾", "额头", False,
     ["forehead-trans-forward"], ["forehead-trans-backward"]),

    # ---------------- 眼（左右）
    ("eye_height_L", "左眼高", "眼", False,
     ["l-eye-height1-incr"], ["l-eye-height1-decr"]),
    ("eye_height_R", "右眼高", "眼", False,
     ["r-eye-height1-incr"], ["r-eye-height1-decr"]),
    ("eye_bag_L", "左眼袋", "眼", False,
     ["l-eye-bag-incr"], ["l-eye-bag-decr"]),
    ("eye_bag_R", "右眼袋", "眼", False,
     ["r-eye-bag-incr"], ["r-eye-bag-decr"]),
    ("eye_corner_L", "左眼角(下↔上)", "眼", False,
     ["l-eye-corner1-up"], ["l-eye-corner1-down"]),
    ("eye_corner_R", "右眼角(下↔上)", "眼", False,
     ["r-eye-corner1-up"], ["r-eye-corner1-down"]),
    ("eye_fold_L", "左双眼皮", "眼", False,
     ["l-eye-eyefold-up"], ["l-eye-eyefold-down"]),
    ("eye_fold_R", "右双眼皮", "眼", False,
     ["r-eye-eyefold-up"], ["r-eye-eyefold-down"]),
    ("epicanthus_L", "左内眦赘皮", "眼", False,
     ["l-eye-epicanthus-out"], ["l-eye-epicanthus-in"]),
    ("epicanthus_R", "右内眦赘皮", "眼", False,
     ["r-eye-epicanthus-out"], ["r-eye-epicanthus-in"]),

    # ---------------- 鼻
    ("nose_hump", "鼻梁驼峰", "鼻", False,
     ["nose-hump-incr"], ["nose-hump-decr"]),
    ("nose_flare", "鼻翼外扩", "鼻", False,
     ["nose-flaring-incr"], ["nose-flaring-decr"]),
    ("nose_width", "鼻宽", "鼻", False,
     ["nose-scale-horiz-incr"], ["nose-scale-horiz-decr"]),
    ("nose_len", "鼻长", "鼻", False,
     ["nose-scale-depth-incr"], ["nose-scale-depth-decr"]),
    ("nose_tip", "鼻尖(下↔上)", "鼻", False,
     ["nose-point-up"], ["nose-point-down"]),
    ("nostril", "鼻孔宽", "鼻", False,
     ["nose-nostrils-width-incr"], ["nose-nostrils-width-decr"]),

    # ---------------- 嘴
    ("mouth_angle", "嘴角(下↔上)", "嘴", False,
     ["mouth-angles-up"], ["mouth-angles-down"]),
    ("mouth_width", "嘴宽", "嘴", False,
     ["mouth-scale-horiz-incr"], ["mouth-scale-horiz-decr"]),
    ("upperlip", "上唇厚度", "嘴", False,
     ["mouth-upperlip-volume-incr"], ["mouth-upperlip-volume-decr"]),
    ("lowerlip", "下唇厚度", "嘴", False,
     ["mouth-lowerlip-volume-incr"], ["mouth-lowerlip-volume-decr"]),
    ("laugh_lines", "笑纹", "嘴", False,
     ["mouth-laugh-lines-in"], ["mouth-laugh-lines-out"]),

    # ---------------- 下巴 / 颌
    ("chin_prom", "下巴突出", "下巴", False,
     ["chin-prominent-incr"], ["chin-prominent-decr"]),
    ("chin_height", "下巴高度", "下巴", False,
     ["chin-height-incr"], ["chin-height-decr"]),
    ("chin_cleft", "下巴沟", "下巴", False,
     ["chin-cleft-incr"], ["chin-cleft-decr"]),
    ("jaw_drop", "下颌下拉", "下巴", False,
     ["chin-jaw-drop-incr"], ["chin-jaw-drop-decr"]),

    # ---------------- 脸颊（左右）
    ("cheek_vol_L", "左脸颊体积", "脸颊", False,
     ["l-cheek-volume-incr"], ["l-cheek-volume-decr"]),
    ("cheek_vol_R", "右脸颊体积", "脸颊", False,
     ["r-cheek-volume-incr"], ["r-cheek-volume-decr"]),
    ("cheek_inner_L", "左脸颊凹陷", "脸颊", False,
     ["l-cheek-inner-incr"], ["l-cheek-inner-decr"]),
    ("cheek_inner_R", "右脸颊凹陷", "脸颊", False,
     ["r-cheek-inner-incr"], ["r-cheek-inner-decr"]),

    # ---------------- 耳（左右）
    ("ear_size_L", "左耳大小", "耳", False,
     ["l-ear-scale-incr"], ["l-ear-scale-decr"]),
    ("ear_size_R", "右耳大小", "耳", False,
     ["r-ear-scale-incr"], ["r-ear-scale-decr"]),
    ("ear_lobe_L", "左耳垂", "耳", False,
     ["l-ear-lobe-incr"], ["l-ear-lobe-decr"]),
    ("ear_lobe_R", "右耳垂", "耳", False,
     ["r-ear-lobe-incr"], ["r-ear-lobe-decr"]),

    # ---------------- 眉
    ("brow_angle", "眉角度", "眉", False,
     ["eyebrows-angle-up"], ["eyebrows-angle-down"]),
    ("brow_pos", "眉高低", "眉", False,
     ["eyebrows-trans-up"], ["eyebrows-trans-down"]),
]

FACE_CATALOG = [
    {"key": k, "label": lab, "group": grp, "female_only": fem,
     "incr": _names_for(k, incr), "decr": _names_for(k, decr),
     "desc": DESC.get(k, "")}
    for k, lab, grp, fem, incr, decr in _FACE_RAW
]

FACE_GROUPS = ("头颈", "额头", "眼", "鼻", "嘴", "下巴", "脸颊", "耳", "眉")


def all_entries():
    return CATALOG + FACE_CATALOG


def entries(group=None, female=None, face=None):
    """按分组 / 性别筛条目；face=True 只看面部，face=False 只看身体。"""
    out = []
    pool = FACE_CATALOG if face else (CATALOG if face is False else all_entries())
    for e in pool:
        if group is not None and e["group"] != group:
            continue
        if female is not None and e["female_only"] and not female:
            continue
        out.append(e)
    return out


def targets_for_value(entry, value):
    """单个滑条 → [(target 名, 权重)]。0.5 附近不产生任何 target。"""
    value = max(0.0, min(1.0, float(value)))
    delta = value - NEUTRAL
    if abs(delta) < 0.02:
        return []
    names = entry["incr"] if delta > 0 else entry["decr"]
    weight = round(abs(delta) * 2.0, 3)
    return [(n, weight) for n in names]


BOOST_PROP = {
    "躯干": "rp_boost_torso", "腹部": "rp_boost_belly", "臀髋": "rp_boost_hip",
    "胸部": "rp_boost_bust", "手臂": "rp_boost_arm", "腿": "rp_boost_leg",
    "手": "rp_boost_hand", "脚": "rp_boost_foot",
}


def boosts_from_scene(scene):
    out = {}
    for group, prop in BOOST_PROP.items():
        if hasattr(scene, prop):
            out[group] = float(getattr(scene, prop))
    return out


def targets_for_values(values, female=True, strength=1.0, boosts=None):
    """{key: value} → 全部 (target, weight)；同名去重取最大权重。

    ``strength`` 是全局倍率（默认 1.0）：MPFB 的 target 是线性偏移，
    权重 2.0 就等于两倍形变，用来把"变化太小"的滑条放大。
    """
    merged = {}
    for e in all_entries():
        if e["female_only"] and not female:
            continue
        for name, w in targets_for_value(e, values.get(e["key"], NEUTRAL)):
            merged[name] = max(merged.get(name, 0.0), w)
    k = max(0.1, min(8.0, float(strength)))
    CURVE = 0.85          # 次幂曲线：中段也能看出变化
    boosts = boosts or {}
    # 部位倍率：同一条 target 可能来自不同组，取最大倍率
    per_target = {}
    for e in all_entries():
        if e["female_only"] and not female:
            continue
        b = max(1.0, min(8.0, float(boosts.get(e["group"], 1.0))))
        for name, _w in targets_for_value(e, values.get(e["key"], NEUTRAL)):
            per_target[name] = max(per_target.get(name, 1.0), b)
    return sorted((n, round(min(8.0, (w ** CURVE) * k * per_target.get(n, 1.0)), 3))
                  for n, w in merged.items())


def props_spec():
    """[(key, label)]，给算子/场景属性用（身体 + 面部）。"""
    return [(e["key"], e["label"]) for e in all_entries()]
