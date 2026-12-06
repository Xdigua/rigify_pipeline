# MPFB 身体塑形目录（插件 ① 建模面板用）

数据源：本机 MPFB `D:\Blender Plugin\my_scripts\mpfb\data\targets\`（1477 个 target）。
插件只挑出"按部位 × 方向"这一层，做成 30 个 0~1 滑条（`ops/phenotype_catalog.py`）。

## 规则

| 值 | 行为 |
|---|---|
| **0.5** | 中性，**不加载任何 target**（网格与不勾选时完全一致） |
| **> 0.5** | 加载 `-incr`（或 `-up`）target，权重 = `(v-0.5) × 2` |
| **< 0.5** | 加载 `-decr`（或 `-down`）target，权重 = `(0.5-v) × 2` |

手臂 / 腿的条目**左右各一**，可以只调一边（惯用手更壮、单腿更粗）。

## 目录（30 项）

### 躯干（7）
| 滑条 | target |
|---|---|
| 胸肌/背肌 | `torso-muscle-pectoral-incr/decr`、`torso-muscle-dorsi-incr/decr` |
| 肩宽 | `measure-shoulder-dist-incr/decr` |
| 上身厚 | `torso-scale-depth-incr/decr` |
| 上身宽 | `torso-scale-horiz-incr/decr` |
| 腰围 | `measure-waist-circ-incr/decr` |
| 胸围 | `measure-bust-circ-incr/decr` |
| V 型轮廓 | `torso-vshape-incr/decr` |

### 腹部（2）
| 滑条 | target |
|---|---|
| 腹部紧致 | `stomach-tone-incr/decr` |
| 小腹隆起 | `stomach-pregnant-incr/decr` |

### 臀 / 髋（4）
| 滑条 | target |
|---|---|
| 臀部体积 | `buttocks-volume-incr/decr` |
| 髋宽 | `hip-scale-horiz-incr/decr` |
| 髋厚 | `hip-scale-depth-incr/decr` |
| 骨盆紧致 | `pelvis-tone-incr/decr` |

### 胸部（3，仅女性显示）
| 滑条 | target |
|---|---|
| 胸部体积 | `breast-volume-vert-up/down` |
| 胸部间距 | `breast-dist-incr/decr` |
| 胸部挺度 | `breast-point-incr/decr` |

### 手臂（6，左右各 3）
| 滑条 | target |
|---|---|
| 左/右臂肌肉 | `l/r-upperarm-muscle`、`l/r-lowerarm-muscle`、`l/r-upperarm-shoulder-muscle` |
| 左/右臂脂肪 | `l/r-upperarm-fat`、`l/r-lowerarm-fat` |
| 左/右臂粗细 | `l/r-upperarm-scale-horiz`、`l/r-lowerarm-scale-horiz` |

### 腿（8，左右各 4）
| 滑条 | target |
|---|---|
| 左/右腿肌肉 | `l/r-upperleg-muscle`、`l/r-lowerleg-muscle` |
| 左/右腿脂肪 | `l/r-upperleg-fat`、`l/r-lowerleg-fat` |
| 左/右腿粗细 | `l/r-upperleg-scale-horiz`、`l/r-lowerleg-scale-horiz` |
| 左/右腿型(O↔X) | `l/r-leg-valgus-incr/decr` |

## 实现要点（踩过的坑）

1. **`target_full_path()` 只认文件名 basename**，不认子目录，而且是前缀匹配
   （`breast-volume-vert-incr` 会误命中 `-up`）。目录里全部写带后缀的完整名。
2. **`_L` / `_R` 条目不能再做 `l- → r-` 展开**：一开始我对所有条目都展开，
   结果"只设左臂"两侧一起动（785 vs 785），修掉后是 **左侧 785 点 / 右侧 0 点**。
3. **加载时机**：在 `delete_helpers` 之后加载 target（形态键不会干扰 helper 清理）。
4. 权重为 0.5 时不加载任何 target，保证"不调"和"调中间"结果一致。

## 实测（女，1.591 m）

| 设置 | 结果 |
|---|---|
| 左臂+左腿肌肉 = 1.0 | 左侧 785 顶点 / 最大 36.8 mm，**右侧 0 顶点** |
| 臀 = 0 → 1 | 臀厚 0.369 → 0.399 m（+8.1%） |
| 腿 = 0 → 1 | 腿粗 0.149 → 0.167 m（+11.4%） |
| 胸 = 0 → 1（女） | 胸厚 0.223 → 0.233 m（+4.7%） |
| 全目录 0.9 | 生成 45 个 target |

---

# 面部目录（⑤ 捏脸面板，47 项）

| 组 | 条目 | 关键 target |
|---|---|---|
| **头颈**（9） | 头宽/头高/头深/脸变圆/脸型(尖↔方)/后脑厚度/颈围/颈长/双下巴 | `head-scale-*`、`head-fat`、`head-angle-in/out`、`head-back-scale-depth`、`measure-neck-*`、`neck-double` |
| **额头**（3） | 额头高度/太阳穴/额头前倾 | `forehead-scale-vert`、`forehead-temple`、`forehead-trans-forward/backward` |
| **眼**（10，左右） | 眼高/眼袋/眼角(下↔上)/双眼皮/内眦赘皮 | `l/r-eye-height1`、`l/r-eye-bag`、`l/r-eye-corner1-up/down`、`l/r-eye-eyefold-up/down`、`l/r-eye-epicanthus-in/out` |
| **鼻**（6） | 鼻梁驼峰/鼻翼/鼻宽/鼻长/鼻尖/鼻孔宽 | `nose-hump`、`nose-flaring`、`nose-scale-*`、`nose-point-up/down`、`nose-nostrils-width` |
| **嘴**（5） | 嘴角/嘴宽/上唇厚/下唇厚/笑纹 | `mouth-angles-up/down`、`mouth-scale-horiz`、`mouth-upperlip-volume`、`mouth-lowerlip-volume`、`mouth-laugh-lines-in/out` |
| **下巴**（4） | 下巴突出/下巴高度/下巴沟/下颌下拉 | `chin-prominent`、`chin-height`、`chin-cleft`、`chin-jaw-drop` |
| **脸颊**（4，左右） | 脸颊体积/脸颊凹陷 | `l/r-cheek-volume`、`l/r-cheek-inner` |
| **耳**（4，左右） | 耳大小/耳垂 | `l/r-ear-scale`、`l/r-ear-lobe` |
| **眉**（2） | 眉角度/眉高低 | `eyebrows-angle-up/down`、`eyebrows-trans-up/down` |

两个批量算子：
* `rp.face_reset` —— 47 个面部滑条全部回 0.5（中性）
* `rp.face_mirror` —— 9 对左右滑条「左 → 右」同步，做对称脸

---

# 肢体：长度 / 大小 / 围度（本次新增，共 21 条）

## 手臂（9 条）

| 滑条 | 调节什么 | target |
|---|---|---|
| 左/右臂肌肉 | 上臂 + 前臂 + 肩三角肌的肌肉厚度 | `l/r-upperarm-muscle`、`l/r-lowerarm-muscle`、`l/r-upperarm-shoulder-muscle` |
| 左/右臂脂肪 | 上臂 + 前臂的皮下脂肪（整段变圆） | `l/r-upperarm-fat`、`l/r-lowerarm-fat` |
| 左/右臂粗细 | 整条手臂（含手腕）的横截面缩放 | `l/r-upperarm-scale-horiz`、`l/r-lowerarm-scale-horiz` |
| **上臂长** | 肩到肘的长度，**左右一起改** | `measure-upperarm-length-incr/decr` |
| **前臂长** | 肘到腕的长度，**左右一起改** | `measure-lowerarm-length-incr/decr` |
| **上臂围** | 肩下最粗那一圈 | `measure-upperarm-circ-incr/decr` |

## 腿（12 条）

| 滑条 | 调节什么 | target |
|---|---|---|
| 左/右腿肌肉 | 大腿 + 小腿的肌肉厚度 | `l/r-upperleg-muscle`、`l/r-lowerleg-muscle` |
| 左/右腿脂肪 | 大腿 + 小腿皮下脂肪（上缘带一点臀） | `l/r-upperleg-fat`、`l/r-lowerleg-fat` |
| 左/右腿粗细 | 整条腿横截面缩放 | `l/r-upperleg-scale-horiz`、`l/r-lowerleg-scale-horiz` |
| 左/右腿型(O↔X) | 膝部内外翻 | `l/r-leg-valgus-incr/decr` |
| **大腿长** | 髋到膝，左右一起改 | `measure-upperleg-height-incr/decr` |
| **小腿长** | 膝到踝，左右一起改 | `measure-lowerleg-height-incr/decr` |
| **大腿围** | 大腿最粗那一圈 | `measure-thigh-circ-incr/decr` |
| **小腿围** | 小腿最粗那一圈 | `measure-calf-circ-incr/decr` |

## 手（7 条，左右分开）

| 滑条 | 调节什么 | target |
|---|---|---|
| 左/右手大小 | 手掌 + 五指按比例缩放 | `l/r-hand-scale-incr/decr` |
| 左/右手指长 | 只伸长手指，手掌不变 | `l/r-hand-fingers-length-incr/decr` |
| 左/右手指粗 | 五指粗细 | `l/r-hand-fingers-diameter-incr/decr` |
| 手腕围 | 手掌与手臂交界处 | `measure-wrist-circ-incr/decr` |

## 脚（7 条，左右分开）

| 滑条 | 调节什么 | target |
|---|---|---|
| 左/右脚大小 | 长宽高一起缩放 | `l/r-foot-scale-incr/decr` |
| 左/右脚长 | 脚尖到脚跟（前后） | `l/r-foot-scale-depth-incr/decr` |
| 左/右脚宽 | 脚掌左右宽度 | `l/r-foot-scale-horiz-incr/decr` |
| 脚踝围 | 脚踝最细处 | `measure-ankle-circ-incr/decr` |

## 实测（1.804 m 人体，滑条 0.5 → 1.0）

| 滑条 | 效果 |
|---|---|
| 上臂长 | 臂展 1.093 → 1.191 m（**+98.6 mm**，两侧各约 +49 mm） |
| 前臂长 | 臂展 1.093 → 1.135 m（**+42.6 mm**） |
| 大腿长 | 身高 1.804 → 1.908 m（**+103.7 mm**） |
| 小腿长 | 身高 1.804 → 1.885 m（**+81.0 mm**） |
| 左脚长 | 0.244 → 0.298 m（**+54.3 mm**） |
| 左脚大小 | 0.244 → 0.316 m（**+71.8 mm**） |
| 左手大小 | 包围盒 0.135 → 0.192 m（**+57.8 mm**） |

## 重要：长度类必须在绑定前调

`measure-*-length` / `*-height` 会真的把肢体拉长（骨点位置随之变化）。
如果在**已经绑好骨架之后**再改：
* 控制骨仍停在旧的长骨端点上 → 关节位置错位；
* 权重是按旧比例刷的 → 拉伸时出现挤压。

所以顺序应当是 **体型（含长度）→ 绑定 → 权重**，绑好之后只调粗细 / 肌肉 / 脂肪。
