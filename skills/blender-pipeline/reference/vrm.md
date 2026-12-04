# T 型站姿 + VRM 人形骨（vrm）

> 目标：**静止姿态就是 T-pose** 的网格，骨架是 VRM 标准人形骨（22 根），可直接导出 `.vrm`。

## 一条命令

```python
rp.call(tool="make_vrm_human", args_json='{"export_path": "//04_export/vrm/hero_v1.0.vrm"}')
```

或命令行：

```bash
python scripts/make_vrm_human.py --export out/hero_v1.0.vrm --record out/vrm_report.json
```

内部 7 步：`create_human` → `add_standard_rig`（只为取关节位置）→ `delete_helpers`
→ 摆 T-pose 并 `apply_pose` → 建 22 骨 `VRM_Rig` → 迁移权重 + 按名绑定 → 删源骨架/死修改器
→ VRM 自动映射人形骨 → 校验 → 导出。

## 验收断言

| 项 | 正常值 |
|---|---|
| 网格尺寸（T-pose） | 1.664 × 0.301 × 1.659 m（臂展≈身高） |
| 顶点数 | 13,380（辅助几何体已删） |
| VRM 骨数 | **52**（22 身体 + 30 手指） |
| 顶点组 | 52（与骨一一对应，无孤儿组） |
| 修改器 | 只剩 1 个 `ARMATURE` → `VRM_Rig` |
| VRM humanBones | **52 条**，`specVersion: 1.0` |
| 导出体积 | ≈ 0.9 MB |

## 骨名映射（MPFB → VRM）

```
身体：spine05→Hips  spine04→Spine  spine03→Chest  spine02→UpperChest
      neck01→Neck   head→Head
      clavicle.L→Shoulder.L  upperarm01.L→UpperArm.L  lowerarm01.L→LowerArm.L  wrist.L→Hand.L
      upperleg01.L→UpperLeg.L  lowerleg01.L→LowerLeg.L  foot.L→Foot.L  toe1-1.L→Toes.L
手指：finger1-1..3 → leftThumbMetacarpal / leftThumbProximal / leftThumbDistal
      finger2-1..3 → leftIndexProximal / leftIndexIntermediate / leftIndexDistal
      finger3/4/5   同理（Middle / Ring / Little）
```

## 八个坑（全部实测）

1. **先建骨架再删辅助几何体**：反了会 `float division by zero`（MPFB 建骨架要用 helpers）。
2. **不要用 `ARMATURE_AUTO`**：MPFB 人体有重叠壳体，热权重会报"解算失败"，部分顶点没权重。
   正确做法是**迁移 MPFB 原权重**——把顶点组改名成 VRM 骨名，再 `parent_set(type='ARMATURE_NAME')`。
3. **拇指是 Metacarpal/Proximal/Distal，没有 Intermediate**；其余四指才是 Proximal/Intermediate/Distal。
   名字写错不会报错，只会**在导出时被静默丢弃**（humanBones 少 30 条）。
4. **别只靠自动识别**：`assign_vrm1_..._automatically` 会漏人形骨。稳妥做法是自动识别后再
   **显式写一遍** `ext.vrm1.humanoid.human_bones.<attr>.node.bone_name`（我们的 `assign_explicit`）。
5. **VRM 扩展挂在 `armature.data` 上**，不是 object 上（`hasattr(obj, "vrm1")` 恒为 False）。
6. **`assign_vrm1_..._automatically` 必须显式传 `armature_object_name`**，靠 context 推断会返回 `CANCELLED`（不报错）。
7. **导出算子是 `bpy.ops.export_scene.vrm`**，不是 `bpy.ops.vrm.export_scene`（后者不存在）。
8. **死修改器**要在删掉源骨架**之后**再清理（那时 `object` 才变 None）。

## 控制器层（绑定完必须加，否则没法摆姿势）

VRM 人形骨架只有 **52 根变形骨**，规范里没有控制骨、没有 IK、没有骨集合 ——
刚生成时在姿态模式只能一根根转骨头，30 根手指基本不可用。

```python
rp.call(tool="build_rig", args_json='{"armature_name": "VRM_Rig", "finger_controls": true}')
```

产出 **99 骨 = 52 变形 + 47 控制**，66 个约束、**0 个驱动器**：

| 控制骨 | 数量 | 机制 | 用法 |
|---|---|---|---|
| `CTRL_root` | 1 | 父级 | 整体移动 |
| `CTRL_hips / spine / chest / upperchest / neck / head` | 6 | Copy Rotation（LOCAL） | 转 = 对应躯干段旋转 |
| `CTRL_shoulder / upperarm / lowerarm / hand .L/R` | 8 | Copy Rotation（LOCAL） | 每段一个，转它就转那一段（FK） |
| `CTRL_upperleg / lowerleg / foot / toes .L/R` | 8 | Copy Rotation（LOCAL） | 同上（FK） |
| `IK_hand.L/R` + `IK_elbow.L/R` | 4 | IK（链 2，极向） | 拖 = 手臂 |
| `IK_foot.L/R` + `IK_knee.L/R` | 4 | IK（链 2，极向） | 拖 = 腿 |
| `CTRL_thumb/index/middle/ring/little.L/R` | 10 | Copy Rotation ×3 段，X 轴，influence 1.0/0.8/0.6 | 转 = 手指逐节弯曲 |
| `CTRL_spread.L/R` | 2 | Copy Rotation **Z 轴** ADD，influence 0.8 | 转 Z：**负角张开、正角并拢** |
| `CTRL_ik_fk.L/R`（手臂）、`CTRL_ik_fk_leg.L/R`（腿） | 4 | 切换按钮已移除；需要时手动改 IK 约束 influence | 1=IK，0=FK |

**IK/FK 切换（重要）**：

```python
# IK/FK 切换已移除：现在统一用纯 FK 控制骨架（rp.build_fk_controls）

```

原本用「自定义属性 + Driver」自动驱动 IK influence，**实测两次直接把 Blender 搞崩**
（`WinError 10054`，进程重启）。改成显式算子后稳定。控制骨上的 `ik_fk` 属性只作状态记录。

**约束顺序**：FK 的 Copy Rotation 必须**先**加、IK **后**加，否则 FK 会盖掉 IK。
脚本里 FK 约束块在 IK 块之前，就是这个原因。

**骨集合**（嵌套）：`控制` → `控制_躯干`(7) / `控制_手`(14) / `控制_脚`(14) / `控制_手指`(12)，外加 `变形`(52)。
注意 `arm.data.collections.get()` **只查根层**，找子集合必须递归，否则会重复长出 `控制_躯干.001`。

**看不到控制器时**：① 必须进 Pose Mode；② 骨骼集合里勾「控制」、取消「变形」；
③ `物体数据属性 → 视口显示` 打开「显示在前 / 显示名称」；④ `inspect_scene` 里 `bones` 应是 **99**。

**实测数字**（改脚本后拿这些对账）：

| 操作 | 结果 |
|---|---|
| `IK_hand.L` 抬 0.15 m | `Hand.L` 移动 **0.137 m** |
| `CTRL_head` 转 15° | Head 骨 **14.9°** |
| `CTRL_index.L` 转 40° | 近节 40.0° / 中节 31.5° / 远节 23.2°（累计 94.7°），指尖 8.4 cm |
| `CTRL_spread.L` 绕 Z −25° | 食指-小指间距 **+0.25 cm**（张开） |
| FK 模式转 `CTRL_upperarm.L` 35° | 手移动 **28.9 cm** |
| FK 模式转 `CTRL_upperleg.L` 30° | 脚移动 **41.4 cm** |
| IK 模式转上臂 35° | 手偏移 **0.0 cm**（被 IK 抵消） |
| 逐段（绕 Z 20°） | chest→颈 13.7、upperchest→颈 11.0、shoulder→手 21.7、upperarm→手 16.7、lowerarm→手 8.3、upperleg→脚 27.8、lowerleg→脚 14.1、foot→脚趾 4.6（cm） |

**为什么手指用 influence 当系数**：`COPY_ROTATION` 的 influence 按比例把结果混合回原旋转，
效果正好等于「旋转量 × 系数」，所以 `1.0 / 0.8 / 0.6` 就是逐节递减。

**为什么张合是 Z 轴**：手指骨本地 X = 弯曲、Y = 绕指自转（几乎不动）、Z = 外展/内收
（实测本地 Z 20° → 指尖 2.57 cm，X/Y 都接近 0）。符号约定见上表。

**导出注意**：控制骨 `use_deform=False`，导出 VRM 后 `humanBones` 仍是 52 条、关节 54 个；
glTF 会警告 `multiple root bones`（`Hips` 与 `CTRL_root` 都是根），**不影响结果**，不用为它改层级。

## 场景组织：人物与骨骼分集合

脚本（以及算子 `rp.organize_collections`）会把场景整理成：

```
角色
├── 人物     Human / Skirt / Hair …（所有网格）
└── 骨骼     VRM_Rig（骨架）
```

要点：Blender 对象可以同时属于多个集合，所以实现是「先 link 到目标集合，再从其它集合 unlink」，
否则会在视口里出现两份。场景根集合不直接挂对象，方便整体移动/隐藏/导出选择。

## SpringBone 的现状

`bpy.ops.vrm.assign_spring_bone1_automatically(armature_object_name=...)` 返回 FINISHED，
但裸人体**没有头发/裙摆链**，所以导出的 `.vrm` 里没有 `VRMC_springBone` 扩展 —— 这是正常的。
有裙子/头发后再跑一次即可自动生成弹簧骨。

## meta 的两个坑（导出后才看得出来）

1. **标题字段是 `vrm_name`**，不是 `name`。`meta.name` 是 PropertyGroup 自己的名字，
   写了等于没写 —— 导出后文件里 `meta.name` 会变成字符串 `"undefined"`。
2. **`credit_notation` 只接受 `required` / `unnecessary`**（没有 `notRequired`）。
   写错会抛 `TypeError`，而且**同一批赋值后面的字段会一起没生效**（比如 `allow_redistribution`）。

CC0 资产的推荐画像（脚本 `license_profile="cc0"` 自动设置）：

```
avatar_permission = everyone      commercial_usage = personalProfit
modification      = allowModification   credit_notation = unnecessary
allow_redistribution = True
```

## Three.js 验收（导出之后必做）

`tools/vrm-viewer/index.html` 用 three.js + @pixiv/three-vrm 加载 `.vrm`，自动跑 14 项断言：

| 断言 | 判据 |
|---|---|
| humanBones 数量 | ≥ 52（含 30 手指） |
| 必需骨 | hips/spine/chest/neck/head + 四肢全部到位 |
| **T-pose** | 肩→手 `Δy < 0.02 m` 且 `Δx > 0.35 m` |
| 身高 | 1.5 – 1.9 m |
| 蒙皮 / 材质 | SkinnedMesh ≥ 1 且材质 ≥ 1 |

实测结果见 `docs/checks/20261204_vrm_acceptance.md`（14 项全过）。
无头截图命令见 `tools/vrm-viewer/README.md`，用 `--enable-unsafe-swiftshader` 才能在无 GPU 的机器上跑 WebGL。

## 还能加的（VRM 可选骨）

手指（`leftThumbProximal` 等 15×2）、眼睛（`leftEye`）、下颌（`jaw`）都不是必需。
需要表情/口型时再加，并在 VRM 面板里补 `expressions` 映射。

## 权重：两侧必须对称（右手/右脚"看着不对"的根因）

MPFB 的自动权重是**整网格一次算出来**的，同一侧的镜像顶点拿到的权重并不完全相等。
实测（同一具骨架）：

| 骨组 | 修复前 | 修复后 |
|---|---|---|
| Hand.L / Hand.R | 519 / 354 顶点 | **432 / 432**，权重和 180.2 / 180.2 |
| Toes.L / Toes.R | 946 / 811 | **811 / 811**，746.9 / 746.9 |
| Foot.L / Foot.R | 517 / 453 | **517 / 517**，321.6 / 321.5 |
| 错侧顶点（左手权重落在 −X） | **84**（手）/ **135**（脚） | **0** |

三处修法（都已进 `make_vrm_human.py` + `rp.symmetrize_weights`）：

1. **无侧别的组要按顶点分侧**：`toenails`/`fingernails` 是左右都覆盖的组，之前一律给 `.L`，
   导致右脚 135 个顶点、右手 84 个顶点挂到左边 → 现在按顶点 X 正负分到 Toes.L/R、Hand.L/R。
2. **辅助组必须丢弃**：`helper-tights`、`helper-skirt`、`helper-hair`、`joint-*` 是 MPFB 的遮罩组，
   参与蒙皮会把布料/裙面权重混进身体。
3. **镜像对齐**：`rp.symmetrize_weights` 按坐标找镜像顶点对（实测 6508 对 / 中线 188），
   同侧骨权重取平均后分别写回两侧 —— 这一步才能让 Foot.L/R 从 517/453 变成 517/517。

排序也必须确定性：`sorted(acc, key=(-round(w,4), name))`，否则并列权重下的"前 4 名"左右不一致。
## 权重：削掉肢体骨越界（胸口/腋下/大腿根）

MPFB 的 `upperarm01` 是"肩三角肌"骨、`neck01~03` 覆盖到胸锁乳突肌，它们本来就会爬到躯干上；
合并成 52 骨后这些溢出变成错权重，表现是**抬手时胸口跟着动、转头时胸骨跟着转**。

实测（乳房区 |x|<0.12, z 1.22~1.34, 前侧）：

| 骨 | 修复前平均权重 | 修复后 |
|---|---|---|
| 上半身3（UpperChest） | 0.59 | **0.61** |
| 上半身2（Chest） | 0.25 | **0.26** |
| 肩 L / R | 0.06 / 0.06 | 0.07 / 0.07 |
| **腕（UpperArm）** | **0.11** | **0.00** |

抬臂 60° 后胸口 271 个顶点的位移：**中位 0.00 cm / 最大 0.30 cm**（修之前会有 1~2 cm 跟随）。

`rp.prune_limb_weights` 的边界（按骨自己的 head 位置算，不写死坐标）：

| 骨族 | 只允许 | 实削顶点 |
|---|---|---|
| 上臂 | \|x\| ≥ 0.75 × head 的 \|x\| | 109+109 |
| 前臂 | 0.90 × | 35+37 |
| 手 | 0.95 × | 13+13 |
| 大腿 | 0.45 × | 113+113 |
| 小腿 | 0.60 × | 6+6 |
| 脖子 | z ≥ head.z − 0.06 | 31 |

共改 **552 顶点 / 削 585 个越界影响**，削光的一律回退到 `UpperChest`。
## 权重：平滑掉硬折痕（"转上半身3 就折一道"）

MPFB 有 5 段脊椎（spine01~05），VRM 只有 4 段，合并后 `上半身2`(Chest 1.020~1.095)
与 `上半身3`(UpperChest 1.095~1.239) 之间的过渡带只剩一两圈线，一转就折。

实测（上半身3 转 25° 的最大边长拉伸 / 绝对伸长）：

| 阶段 | 最大绝对伸长 | 拉伸倍数 | >5mm 的边 |
|---|---|---|---|
| 迁移后（未处理） | **+19.6 mm** | 2.1× | 435 条 |
| + 平滑 30 轮 f=0.6 | **+3.7 mm** | 1.54× | **0 条** |

`rp.smooth_weights` 只平滑**躯干骨族**（Hips/Spine/Chest/UpperChest/Neck/肩），
区域限定在 `|x|<0.34, z 0.80~1.50`，手臂/腿/手指权重一律不动。

**踩过的坑（很致命）**：削越界权重时，如果某个顶点被削光就"回退到 UpperChest"，
大腿根 / 指尖这种顶点会被判给上半身 → 转上半身3 时那块肉被拽出 **+191 mm**。
正确做法：削光时**保留原本最大的那个影响**，绝不跨区回退。
## 权重：躯干"圆柱化"（修"移动胸口骨 胸部就变形"）

同一高度上，MPFB 迁移来的权重**前后差得很远**，一转身就把躯干折一下：

| 高度 | 上半身3 权重：前胸 / 侧 / 后背（修复前） |
|---|---|
| z=1.20 | 0.39 / 0.70 / **0.86** |
| z=1.28 | 0.58 / 0.41 / **0.94** |

后背几乎完全跟随、前胸只跟一半 → 截面被剪切，前/后位移比只有 **0.44**。

`rp.cylindrical_spine_weights` 让躯干骨权重**只跟高度 z 有关**（1cm 高度带 → 归一化平均
→ ±3cm 移动平均 → 按带重写，腋下手臂份额保持不变）：

| 指标 | 修复前 | 修复后 |
|---|---|---|
| 前/后位移比（上半身3 25°） | **0.44** | **0.97** |
| 上半身2 25° / 45° 最大伸长 | — | +1.5mm / +2.9mm（>5mm 边 0） |
| 上半身3 25° / 45° 最大伸长 | +19.6mm（更早版本） | +5.6mm / +11.4mm |

处理顺序（重建脚本已内置）：
`迁移 → 削越界 → 圆柱化 → 平滑 → 镜像`
## 拓扑：关节加环切（肘/胯/腕/膝）

MPFB 四肢是低模，肘与胯处只有一两圈线（实测边长达 23mm），45° 就折。

`rp.add_joint_loops`（面板 ③ 体检）：在每个关节两侧用 `bisect_plane` 插 2 圈短线，
**只喂附近的面**（半径 13cm），再做**带距离门控**的肢体权重平滑（每根骨只在自己 1.6×骨长+5cm 内扩散）。

实测（45°）：

| 关节 | 加线前 | 加线后 |
|---|---|---|
| 左ひじ（肘） | +16.5mm / 11 条边 >5mm | **+3.3mm / 0 条** |
| 左足（胯） | +15.8mm / 9 条 | **+9.4mm / 5 条** |
| 左手首（腕） | +3.9mm | **+2.3mm** |
| 左ひざ（膝） | +0.4mm | **+0.2mm** |

加线量：4 个关节 ×2 圈 ≈ **+366 顶点**（13746 顶点 / 13742 面）。

**两个必须知道的坑**：
1. `bisect_plane` 必须只喂附近几何，否则一刀把整个骨盆/躯干切开；
2. 肢体权重平滑必须门控，否则手/腿权重糊到躯干上 —— 实测不带门控时"转一根手指把全身拉出 38mm"。

### 手指：仍然不达标（原因已查清）

手指骨只有 2.3~2.7cm，加 2 圈环切（+2980 顶点）后 45° 仍有 **+21mm**。
沿 `左人指１` 轴线取样看到的权重剖面说明问题不在密度：

```
u=-20mm  左親指０ 0.73, 左人指１ 0.15, 左中指１ 0.06
u=  0mm  左人指１ 0.45, 左親指０ 0.37, 左中指１ 0.18
u=+15mm  左人指１ 0.75, 左人指２ 0.18, 左親指０ 0.04
```

食指根部有 **73% 权重挂在拇指骨（親指０）** 上、还混着中指骨 —— 这是 MPFB 手掌权重本身的问题，
靠平滑压不平（平滑只是把它摊开）。要彻底好，需要**按手指轴重建权重**（手指链上用 smoothstep
沿线分配 + Voronoi 约束只允许自己那根手指），已列为下一步；手工刷权重同样可行。
## 测量陷阱：<3mm 的碎边会让"形变"指标失真

MPFB 基础网格本身有 **6822 条 <3mm 的细边**（指甲、褶皱、睫毛等）。这些边在旋转时
相对伸长比可以很夸张（1.2mm → 18mm 听着吓人），但绝对位移都发生在 1mm 尺度上。

按两种口径测 `左人指１` 转 45°：

| 口径 | 最大伸长 | >5mm 的边 |
|---|---|---|
| 全部边 | +21.2mm | 14 条（全是 <3mm 的碎边） |
| 忽略 <3mm 碎边 | **+1.6mm** | **0 条** |

同理：`左中指１` +24.8mm → **+3.9mm**、`左小指１` +15.7mm → **+1.4mm**。
**结论：手指本身没问题**，之前的"手指变形"是碎边把指标带偏了（只有拇指 +10.0mm / 3 条偏大，
建议手工刷一下拇指根部）。

所以评估形变时**必须过滤碎边**，否则会为了一个看不见的 1mm 边去重做整个手。

## 测量陷阱：<3mm 的碎边会让"形变"指标失真（结尾）
## 最终权重验收（45° 弯曲，过滤 <3mm 碎边）

| 关节 | 初始 | 现在 |
|---|---|---|
| 左ひじ（肘） | +16.5mm / 11 条边 | **+3.6mm / 0 条** |
| 左足（胯） | +15.8mm / 9 条 | **+9.2mm / 5 条** |
| 左手首（腕） | +3.9mm | **+3.1mm** |
| 左ひざ（膝） | +0.4mm | **+0.1mm** |
| 左親指１ | +18.3mm / 9 条 | **+10.4mm / 4 条** |
| 左人指１ | +21.2mm / 14 条 | **+4.3mm / 0 条** |

剩余 9 个热点已导出：`docs/checks/weights_hotspots.csv`
（列：bone / stretch_mm / edge_len_mm / vertex / x / y / z / top_weights）

两个残留：
* **胯部折痕**（z≈0.69，x≈0.03~0.07）：`下半身 0.64 / 左足 0.36` 卡在 24mm 长边上；
* **拇指**（x≈0.73）：`親指２ 0.84 + 手首 0.12`，拇指尖仍带手掌权重。

### 致命坑：删顶点组可能造出零权重顶点

手工"清掉某根骨的权重"时，如果那个顶点**只有这一根骨**，删完就变成零权重 → 顶点留在原地，
而邻居被骨骼带走 —— 实测一次这样的操作让所有关节指标炸到 **+385mm**（不是权重不对，是顶点掉了）。
**规矩：任何 remove 权重之后必须补一次零权重检查 + 就近骨回填。**

自动能达到的就是上面这些数字；再往下要走手工刷权重（按 CSV 定位），或换绑定方案。
## 手指：小角度没问题，大角度必折（实测角度曲线）

同一具干净骨架（13982 顶点、肘/胯/腕/膝各 4 圈环切、肢体权重 20 轮门控平滑），
只转一根手指的第二关节，最大边长伸长（过滤 <3mm 碎边）：

| 角度 | 左人指１ | 左中指１ | 左ひじ（对照） | 左足（对照） |
|---|---|---|---|---|
| 30° | **2.8mm / 0 条** | 5.2mm / 1 条 | 2.5mm / 0 条 | 9.4mm / 5 条 |
| 45° | **4.3mm / 0 条** | 7.5mm / 3 条 | 3.6mm / 0 条 | 9.2mm / 5 条 |
| 60° | 5.8mm / 2 条 | 9.7mm / 5 条 | 4.4mm / 0 条 | 9.0mm / 5 条 |
| 90° | 8.2mm / 12 条 | 13.1mm / 8 条 | 5.8mm / 7 条 | 8.6mm / 5 条 |

结论：
* **≤45° 正常**（4mm 级，视觉上顺）；
* **60° 以上开始出现折痕**，90° 明显 —— 这是"单关节大角度 + 3 节圆管几何"的固有极限，
  不是权重错。真实手部动画的惯例是把 90° 分摊到 3 个关节（每节 30°）。

试过再给手指加 2 圈环切（+416 顶点）后反而略差（45° 4.3→5.3mm、90° 8.2→10.6mm）：
加线后 20 轮平滑把权重摊得太宽，说明**手指不该再加线，而该分摊角度或做校正形变**。

想彻底消掉 90° 折痕，只有两条路：
1. **校正形变（corrective shape key）**：按关节角度驱动一个"补肉"形态键（专业做法，需加驱动）；
2. **手工刷权重**：按 `docs/checks/weights_hotspots.csv` 定位那几个顶点。
## 手指大角度：校正形变（可选步骤，不用 driver）

`rp.finger_corrective` 给 20 个指关节各建一个"补肉"形态键（`CORR_<骨名>`）：
关节附近顶点沿半径外推（高斯掩码，关节处最强、向两端衰减）。
`rp.update_finger_corrective` 读当前姿势的关节角度，把每个键的值写成 `angle/90`（钳制 0~1.5），
**不需要 driver**（这轮实测 driver 在 5.2 上会让 Blender 崩，所以改成算子求解）。

实测（关节内侧截面厚度，90° 弯曲）：

| 关节 | 伸直 | 90°（无校正） | 90°（校正×1.0） | 90°（校正×1.5） |
|---|---|---|---|---|
| 左人指１ | 10.7mm | 4.4mm | **4.9mm** | 5.2mm |
| 左中指１ | 8.6mm | 5.6mm | **6.8mm** | 7.5mm |
| 左薬指１ | 4.9mm | 3.8mm | **4.6mm** | — |

中指恢复 56% 的塌陷量，人指恢复约 10%（手指越细越难补）。

**体积代价（重要）**：带 20 个形态键导出时
* `.vrm` **926.8 KB → 7830 KB**（glTF 每个 morph 都要存一份顶点位置，21× 数据）；
* `.pmx` **843.4 KB → 1262 KB**。
所以交付默认**不带**形态键；需要时再跑 `rp.finger_corrective` 并重新导出。
## 指尖：指甲片要跟末节骨（不是手骨）

迁移时 `fingernails`/`toenails` 这两个**无左右后缀**的组按名字兜底给了 `Hand`/`Toes`，
结果**指甲片和指尖帽挂在手骨上**：实测 194 个顶点距末节骨只有 3~5mm，却带 **~38% `手首` 权重**。

后果：弯指时指甲被留在原地，指尖"跟随度"只有 **0.56**（1.0 = 完全跟随）。

`rp.fix_nail_weights`：把"贴着末节骨（8mm 内）却带着手骨权重"的顶点改挂到最近的末节骨，
份额合并后归一化（每次重建实际改 **168 个顶点**，零权重保持 0）。

| 指标 | 修复前 | 修复后 |
|---|---|---|
| 指尖跟随度（离末节骨<6mm） | 0.56 | **0.86** |
| 指甲片上的手骨权重 | ~38% | **0** |

指尖形变（过滤碎边）：人指３ 45° **2.6mm**／90° 5.0mm、中指３ 90° 5.0mm、親指２ 90° 2.7mm。
## 部位主控 + 左右相互映射（不用 driver）

`scripts/make_map_controls.py`（面板：② 绑定 → 「建主控+映射」）会建：

| 主控 | 驱动的变形骨 |
|---|---|
| MCTRL_Hand_L/R | 左手首 / 右手首（Hand.L/R） |
| MCTRL_LowerArm_L/R | 左ひじ / 右ひじ |
| MCTRL_UpperLeg_L/R、MCTRL_LowerLeg_L/R | 足 / ひざ |
| MCTRL_Foot_L/R | 足首 |
| MCTRL_Head / Neck / UpperChest / Chest / Spine / Hips | 头 / 首 / 上半身3 / 上半身2 / 上半身 / 下半身 |

约束：变形骨 `Copy Rotation(LOCAL)` ← 主控（名 `RP_FROM_CTRL`）；
右侧主控再 `Copy Rotation(LOCAL)` ← 左侧主控（名 `RP_MIRROR`）——因为左右主控的
**静止姿态互为 X 镜像**，复制局部旋转天然得到镜像动作。

实测（转 MCTRL_Hand_L 30°）：

```
左手首 head (0.651, -0.019, 1.32)
右手首 head (-0.651, -0.019, 1.32)   ← 严格 X 镜像
```

`rp.toggle_mirror` 批量开关 `RP_MIRROR`（关掉后可以自己单独摆右边）；
`rp.mirror_pose` 做一次性精确镜像（L2R / R2L）。

**坑**：从 MCP 调这条链必须走脚本（`exec`），因为 `bpy.ops.object.mode_set` 在
dispatch 上下文里没有窗口 → 进不了编辑模式（报「上下文缺失活动物体」）。
面板按钮在 UI 里点没问题。

## 软组织抖动（胸 / 臀）

`scripts/make_jiggle_bones.py`：建 `JIGL_chest_L/R`、`JIGL_glute_L/R` 四根骨，
把胸/臀区域顶点分 **55%** 权重给抖动骨（其余留给原骨），实测覆盖
**胸 130+130 顶点、臀 29+29 顶点**。有 VRM 插件时同时挂 SpringBone 链；
没有则骨骼+权重已就绪，可在 VRM/MMD 里手动加弹簧/刚体。
### 控制器：唯一入口 `rp.build_rig`（三档：精简 / 标准 / 完整）

三个旧入口（`build_fk_controls` / `build_controls` / `build_preset`）与旧四层
（`CTRL_` / `IK_` / `MCTRL_` / `add_control_rig`）**全部删除**，合并成一个算子：

```
rp.build_rig(tier="slim"|"standard"|"full", fingers, jiggle, physics, custom, gap, clear)
```

| 档位 | 内容 | 控制骨 | 约束 | 总骨 |
|---|---|---|---|---|
| **精简 slim** | 躯干/颈/头 + 大臂→小臂→手 + 大腿→小腿→脚腕→脚 | 18 | 35 | 70 |
| **标准 standard** | 精简 + 手指（每手 5 根） | 28（含手指 10） | 45 | 80 |
| **完整 full** | 标准 + 抖动骨（胸/臀）+ MMD 身体碰撞体 | 28 + 4 抖动 | 45 | 84 |

实测（转大臂 90°、拖手 5cm）：

| 档位 | 转大臂 | 拖手 |
|---|---|---|
| 精简 | 635.5mm | 50.0mm |
| 标准 | 635.5mm | 50.0mm |
| 完整 | 635.5mm | 50.0mm |

#### 关键设计

* **`custom` 开关**：`custom=false`（MCP 默认）时完全按档位默认值；
  `custom=true`（面板按钮）时用三个勾选覆盖档位。**没有这个开关，运算符默认
  `fingers=True` 会把「精简」档覆盖成 28 根**（踩过）。
* **抖动**：`JIGL_chest_L/R`（各 130 顶点）、`JIGL_glute_L/R`（各 24 顶点），权重 0.55。
* **物理**：mmd_tools 的刚体算子必须挂在一个 `mmd_type == 'ROOT'` 的 MMD 模型根下，
  VRM 骨架上直接调会报 `'NoneType' object has no attribute 'mmd_type'`。
  现在会**先检测根，没有就跳过并给出提示**，不再把整档报成失败。
* **清理统一**：`FK_/CTRL_/IK_/MCTRL_/JIGL_` 五种前缀 + 所有 `RP_*` 约束 + `IKT_` 空物体，
  一次清干净（以前两套清理器前缀不互认，交叉使用会留半套残骸）。
* 控制骨仍在**身后 +Y 0.15m**、与原骨**严格 90°**，旋转 + 位移双通道。

#### 面板

```
② 绑定
┌ 控制器（融合：规模 + 手指/抖动/物理） ┐
│ 规模: [ 标准（28 根） ▾ ]             │
│ [√ 手指] [ 抖动] [ 物理]              │
│ 离关节 (m): 0.150                     │
│ [ ★ 一键建控制骨架 ]                   │
└───────────────────────────────────────┘
```

选档位会自动把三个勾选刷成该档默认值（`update` 回调必须是 `(self, context)` 两参，
只写一个 `self` 会让 `EnumProperty` 直接注册失败）。