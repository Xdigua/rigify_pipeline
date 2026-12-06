# Blender 人物创建 + 骨骼绑定卡

> 一页纸速查。**新对话直接用，不用重新装东西**（技能在 `~\.dsh\skills`，插件在 Blender 用户目录）。
> 详细原理见 `blender-skills/local/blender-pipeline/SKILL.md` 与 `reference/vrm.md`。

---

## 0. 开工三件事

| 必须满足 | 怎么确认 |
|---|---|
| Blender 开着，MCP 插件在跑 | MCP 端口 `9876` 在监听 |
| `rigify_pipeline` 已启用 | `偏好设置 → 扩展` 里勾着 Rigify Pipeline Toolkit |
| 技能可用 | 新对话的技能列表里有 `blender-pipeline` |

---

## 1. 开场白（复制即用）

### A. 从零出一条 VRM 角色

```
用 blender-pipeline 技能做一个角色：
1) MPFB 生成人体，摆 T-pose 并烘成静止姿态
2) 建 52 骨 VRM 人形骨架（含 30 手指），迁移权重
3) 人物和骨架分集合（角色 > 人物 / 骨骼）
4) 导出 E:\proj\04_export\vrm\hero.v1.vrm，meta 填 title/author
5) 用 three.js 验收，给截图和逐项结果
```

### B. 只要 T-pose 白模

```
用 blender-pipeline 技能：MPFB 生成人体 → T-pose → 删辅助几何体 → 存到 E:\proj\hero.blend
```

### C. 已有模型，只绑骨

```
用 blender-pipeline 技能：给当前场景的网格建 VRM 人形骨架（22 骨 + 30 手指），
迁移权重、按名绑定、分集合、校验后导出
```

### D. 加裙子/头发 + 弹簧骨

```
给现有角色加裙子和头发，8 条裙链 + 3 条发链，配 SpringBone，导出并验收
```

---

## 2. 一条命令

```python
# 面板：3D 视图按 N → 标签「管线」→「生成 T-pose 人体 + VRM 骨架」
rp.call(tool="make_vrm_human", args_json='{"export_path": "//04_export/vrm/hero.v1.vrm"}')
```

```powershell
# 命令行（后台跑）
& "D:\Blender 5.2\blender.exe" --background --python `
  "E:\设计工具\Blender人物制作文档\scripts\make_vrm_human.py" -- --export out\hero.vrm
```

---

## 3. 骨骼规格（三档，按用途选）

| 档位 | 骨数 | 内容 | 适用 |
|---|---|---|---|
| **基础** | 22 | 身体（Hips…Toes，含 UpperChest） | 只看姿态、轻量资产 |
| **标准**（默认） | **52** | 22 + 30 手指（Thumb 用 Metacarpal/Proximal/Distal） | VRM / 手势 / 大多引擎 |
| **带配件** | 85 | 52 + 裙 8×3 + 发 3×3 | 需要 SpringBone |

**骨名映射（MPFB → VRM）**

```
spine05→Hips   spine04→Spine   spine03→Chest   spine02→UpperChest
neck01→Neck    head→Head
clavicle.L→Shoulder.L  upperarm01.L→UpperArm.L  lowerarm01.L→LowerArm.L  wrist.L→Hand.L
upperleg01.L→UpperLeg.L  lowerleg01.L→LowerLeg.L  foot.L→Foot.L  toe1-1.L→Toes.L
finger1-1..3 → leftThumbMetacarpal / leftThumbProximal / leftThumbDistal
finger2..5-1..3 → leftIndex/Middle/Ring/Little + Proximal/Intermediate/Distal
```

---

## 4. 流程七步（脚本内部顺序，改脚本时不能乱）

```
create_human
  → add_standard_rig        （只为读关节位置）
  → delete_helpers          （必须先建骨架，反了会 float division by zero）
  → 摆 T-pose + apply_pose  （烘成静止姿态；会烘掉形态键）
  → build_vrm_rig           （按关节位置建 52 骨）
  → 迁移权重 + 按名绑定      （改顶点组名，不用 ARMATURE_AUTO）
  → 删源骨架 + 清死修改器
  → 显式映射 humanBones → 填 meta → 校验 → 导出
```

---

## 5. 验收断言（不合格别交付）

| 检查 | 判据 | 实测 |
|---|---|---|
| 网格尺寸（T-pose） | 臂展 ≈ 身高 | 1.664 × 0.301 × 1.659 m |
| 顶点数 | 辅助几何体已删 | 13,380 |
| 骨数 / 顶点组 | 相等且一一对应 | 52 / 52（带配件 85） |
| 修改器 | 只剩 1 个 ARMATURE | ✅ |
| humanBones | ≥ 52 且有 30 手指 | 52 |
| **T-pose** | 肩→手 Δy < 0.02 m、Δx > 0.35 m | Δy = 0.000 m，Δx = 0.481 m |
| 身高 | 1.5–1.9 m | 1.669 m |
| SpringBone（带配件） | `VRMC_springBone` 存在 | 11 条链 / 33 关节 |
| 文件体积 | — | 917 KB（无配件）/ 956 KB（带配件） |

验收页：`tools/vrm-viewer/index.html`（15 项自动断言，跑法见其 README）。

---

## 6. 八个坑（全都实测踩过）

| # | 坑 | 现象 | 正确做法 |
|---|---|---|---|
| 1 | 先删 helpers 再建骨架 | `float division by zero` | 建骨架 → 删 helpers |
| 2 | 用 `ARMATURE_AUTO` 绑 MPFB 人体 | 报"骨骼热权重解算失败" | **迁移顶点组名 + `ARMATURE_NAME`** |
| 3 | 拇指段名写 Intermediate | 静默丢弃，humanBones 少 30 条 | 拇指是 Metacarpal/Proximal/Distal |
| 4 | 只靠自动映射 | 静默少骨 | 自动后再**显式写** `human_bones.<attr>.node.bone_name` |
| 5 | 在 object 上找 VRM 扩展 | `hasattr(obj,"vrm1")` 恒 False | 扩展在 **`armature.data`** 上 |
| 6 | meta 标题写 `name` | 文件里变成字符串 `"undefined"` | 写 **`vrm_name`** |
| 7 | `credit_notation='notRequired'` | TypeError，后续字段一起失效 | 只接受 `required` / `unnecessary` |
| 8 | 骨链 `use_connect=True` | 骨头被吸到父骨 tail，发片跑到脚下 | 一律 `use_connect=False` |

---

## 7. 分集合

```
角色
├── 人物   Human / Skirt / Hair
└── 骨骼   VRM_Rig
```

```python
rp.call(tool="build_rig"   # 分集合功能已移除, args_json='{"root_name":"角色","mesh_col":"人物","arm_col":"骨骼"}')
```

要点：对象可属多集合，实现是「先 link 再 unlink 旧的」；重复跑幂等。

---

## 7.5 绑定完发现"没有关节节点控制各部位"？

**这不是 bug**：VRM 人形骨架只要求 52 根**变形骨**（deform bones），规范里没有控制骨、没有 IK。
所以刚生成时在姿态模式只能一根根转骨头，30 根手指基本没法用。

补一层控制器（不动网格、不动权重）：

```python
rp.call(tool="build_rig", args_json='{"armature_name": "VRM_Rig"}')
# 面板：管线工具 →「加控制器（IK 手脚）」
```

加完的样子：**99 骨 = 52 变形 + 47 控制**（66 个约束，0 个驱动器）。

### 每个部位都有自己的控制器（逐个列）

| 部位 | 控制器 | 怎么用 |
|---|---|---|
| 整体 | `CTRL_root` | 移动 = 全身位移 |
| 骨盆 / 腰 / 胸 / 上胸 | `CTRL_hips` `CTRL_spine` `CTRL_chest` `CTRL_upperchest` | 转 = 对应躯干段旋转 |
| 脖子 / 头 | `CTRL_neck` `CTRL_head` | 转 = 脖子/头旋转 |
| 肩 / 上臂 / 前臂 / 手 | `CTRL_shoulder.L/R` `CTRL_upperarm.L/R` `CTRL_lowerarm.L/R` `CTRL_hand.L/R` | 每段一个，转它就转那一段 |
| 大腿 / 小腿 / 脚 / 脚趾 | `CTRL_upperleg.L/R` `CTRL_lowerleg.L/R` `CTRL_foot.L/R` `CTRL_toes.L/R` | 每段一个 |
| 手 IK | `IK_hand.L/R` + 肘极向 `IK_elbow.L/R` | 拖位置 |
| 脚 IK | `IK_foot.L/R` + 膝极向 `IK_knee.L/R` | 拖位置 |
| 手指弯曲 | `CTRL_thumb/index/middle/ring/little.L/R` | 转 = 该指三段联动（1.0/0.8/0.6） |
| 手指张合 | `CTRL_spread.L/R` | 转 **Z**：负角张开、正角并拢 |
| IK/FK 开关 | `CTRL_ik_fk.L/R`（手臂）、`CTRL_ik_fk_leg.L/R`（腿） | `rp.toggle_ik_fk` 一键切，见下 |

### IK/FK 怎么切（不要用驱动器）

```python
# IK/FK 切换已移除；纯 FK 用 rp.build_fk_controls。原调用: rp.call(旧 tool, args_json='{"limb":"arm","use_ik":false}')   # 手臂切 FK
# IK/FK 切换已移除；纯 FK 用 rp.build_fk_controls。原调用: rp.call(旧 tool, args_json='{"limb":"leg","use_ik":true}')    # 腿切回 IK
# IK/FK 切换已移除；纯 FK 用 rp.build_fk_controls。原调用: rp.call(旧 tool, args_json='{"limb":"both","side":"L","use_ik":false}')  # 只左边
```

面板里也有四个按钮：**手臂 IK / 手臂 FK / 腿 IK / 腿 FK**。

> ⚠️ 原本想用「自定义属性 + Driver」自动切换，**实测两次把 Blender 直接搞崩**，
> 所以改成显式算子改 `influence`。控制骨上仍保留 `ik_fk` 属性，但只作状态记录，不驱动约束。

### 看不到控制器？按这个顺序查

1. **姿态模式**：`Ctrl+Tab` 进 Pose Mode（物体模式只能看到一根整体骨）；
2. **骨骼集合可见性**：`物体数据属性 → 骨骼集合`，勾上「控制」，取消「变形」（这样视口里只剩手柄）；
3. **显示方式**：`物体数据属性 → 视口显示` 里勾上 `显示在前`（Already 打开）；名字可以用 `显示名称`；
4. **确认真的存在**：`rp.call(tool="inspect_scene")` 看 `armatures.<名>.bones`，加了控制器应是 **99**；
   或者跑 `print([b.name for b in arm.data.bones if b.name.startswith(("CTRL_","IK_"))])` 应得 47 个。

**验证过的数字**：

- `IK_hand.L` 抬 0.15 m → `Hand.L` 实际移动 **0.137 m**
- `CTRL_head` 转 15° → Head 骨 **14.9°**
- `CTRL_index.L` 转 40° → 近节 **40.0°**、中节 **31.5°**（累计 71.5°）、远节 **23.2°**（累计 94.7°），
  指尖划出 **8.4 cm**；同时 `CTRL_little.R` 转动对食指影响 **0.0 mm**（互不干扰）
- `CTRL_spread.L` 绕 Z **−25°** → 食指-小指间距 **+0.25 cm**（张开）；正角则并拢
- FK 模式（`use_ik=false`）转 `CTRL_upperarm.L` 35° → 手移动 **28.9 cm**；转 `CTRL_upperleg.L` 30° → 脚 **41.4 cm**
- IK 模式下同样转上臂 35° → 手偏移 **0.0 cm**（被 IK 抵消，符合预期）
- 逐段单独测（绕 Z 20°）：`CTRL_chest`→颈 13.7 cm、`CTRL_upperchest`→颈 11.0 cm、
  `CTRL_shoulder.L`→手 21.7 cm、`CTRL_upperarm.L`→手 16.7 cm、`CTRL_lowerarm.L`→手 8.3 cm、
  `CTRL_upperleg.L`→脚 27.8 cm、`CTRL_lowerleg.L`→脚 14.1 cm、`CTRL_foot.L`→脚趾 4.6 cm

**骨集合**（嵌套，按部位显示）：

```
控制
├── 控制_躯干   7 根（root + hips/spine/chest/upperchest/neck/head）
├── 控制_手    14 根（4 段 FK ×2 + IK_hand/IK_elbow ×2 + 手臂开关 ×2）
├── 控制_脚    14 根（4 段 FK ×2 + IK_foot/IK_knee ×2 + 腿开关 ×2）
└── 控制_手指  12 根（每指一个 + 每手一个张合）
变形            52 根（真实的变形骨）
```

手指控制的做法：控制骨复制近节骨的 head/tail/roll（朝向一致），三段各挂一个
`COPY_ROTATION`（LOCAL/LOCAL），并用 **influence 做逐节递减**：

| 段 | influence | 转 40° 时实测 |
|---|---|---|
| Proximal（近节） | **1.0** | +40.0° |
| Intermediate（中节） | **0.8** | +31.5°（累计 71.5°） |
| Distal（远节） | **0.6** | +23.2°（累计 94.7°） |

系数在脚本里是 `FINGER_CURL = (1.0, 0.8, 0.6)`，想让手指更"硬"就把后两个调大。
`influence` 之所以能当系数用：它按比例把约束结果混合回原旋转，效果正好等于「旋转量 × 系数」。

配套细节：

- 骨集合多出 **「控制」**（47 根，下分躯干/手/脚/手指）与 **「变形」**（52 根）→ 在 `物体数据属性 → 骨骼集合` 里点眼睛即可只显示控制器；
- 控制骨给了圆环/方块显示形状（`WGT_circle` / `WGT_cube`，隐藏网格），并打开了 `显示名称`，视口里能直接看到骨名；
- 控制骨 `use_deform=False`，**不参与蒙皮**；实测导出 VRM 后 `humanBones` 仍是 52 条、关节 54 个；
- 脚本可重跑（会先删旧的 `CTRL_*` / `IK_*` 再建），幂等；骨集合查找用**递归**（`BoneCollections.get()` 只查根层，
  否则会重复长出 `控制_躯干.001`）；
- 不想要手指控制就传 `{"finger_controls": false}`（少 12 根骨、少 40 个约束）。

## 7.6 要 MMD / PMX 版？

VRM 是英文骨名，MMD 认日文标准骨（`全ての親` / `センター` / `上半身` / `左腕` / `左足ＩＫ`）。
一条命令改成 MMD 并导出 PMX：

```python
rp.call(tool="make_mmd_model", args_json='{"export_path": "//04_export/mmd/hero.pmx"}')
# 面板：管线工具 →「改成 MMD 模型并导出 PMX」
```

脚本做四步：改名（骨 + 顶点组）→ 补 `全ての親`/`センター` 与腿 IK → **删掉控制器骨** → 建 ROOT 层级并 `export_pmx`。

**实测结果**：PMX 758 KB、**58 骨**（52 + 根链 2 + IK 骨 4）、14,515 顶点、1 材质、**4 条 IK**；
导出后重新导入能完整还原（58 骨、4 条 IK）。

三个坑：
1. MMD Tools 的 `convert_to_mmd_model` 在 Blender 5.2 会崩（用了已移除的 `pose.bone_groups`）→ 自己搭层级；
2. **Cats 插件内嵌的旧版 mmd_tools 会抢注算子**，导出时用它必然 `bone.layers` 报错 →
   算子内部已自动临时禁用 Cats、重载独立版，导完恢复；
3. PMX 会写入骨架里**所有**骨（`bone.hide` 无效）→ 必须导出前删控制器骨。

⚠️ **不要在同一具骨架上同时做 VRM 和 MMD**：改名会毁掉 VRM 的 humanBones 映射。两条线要出就各存一份 `.blend`。
详见 `blender-skills/local/blender-pipeline/reference/mmd.md`。

---

### 顺带一个坑：场景里有残留的旧骨架会阻断 VRM 导出
如果 `vrm.model_validate` / 导出返回 `CANCELLED`，先看场景里是不是有**两具 VRM 骨架**或导入过的其它绑骨
（MMD/Rigify 残留）。实测：把 `Human.001 / VRM_Rig.001 / MMD 残留` 隔离后 validate 立刻 `FINISHED`。
MMD 的 `全ての親` 骨长 5 m，在视口里就是那个"巨大的黑色三角"，也是干扰源。

---

## 7.7 模型是白模？拆材质

MPFB 人体**没有材质槽**，不处理的话 VRM 里 `materials: 0`、PMX 里是白模。

```python
rp.call(tool="split_materials", args_json='{"head_z": 1.50, "hand_x": 0.58}')
# 面板：① 建模 / 转换 → 按区域拆材质
```n
按坐标拆三个槽（T-pose 下很稳）：face（z≥1.50）/ hand（|x|≥0.58）/ body，实测 3188 / 3396 / 6794 面，并顺手填 MMD 材质字段。

## 8. 常用算子速查（人体/绑骨相关）

| 想做什么 | 工具名 | 读/写 |
|---|---|---|
| 生成 T-pose 人体 + VRM 骨 | `make_vrm_human` | 写 |
| 人物/骨骼分集合 | `organize_collections` | 写 |
| 场景体检 | `inspect_scene` | 读 |
| 权重体检 | `audit_weights` | 读 |
| 修权重（先预览） | `fix_weights`（`dry_run:true` 只统计） | 写 |
| 权重压力测试 | `stress_pose` | 读 |
| 形变热点定位 | `weight_hotspots` | 读 |
| 导出前终检 | `preflight` | 读 |
| 导出 GLB / FBX / VRM | `export_glb` / `export_fbx` / `make_vrm_human` | 写 |
| 一键交付（终检+导出+收据+sidecar） | `delivery`（`dry_run:true` 只算不写） | 写 |
| 全量工具表 | `reference/operators.md` | — |

调用格式统一：

```python
rp.call(tool="<工具名>", args_json='{"参数": "值"}')
```

---

## 9. 产物长什么样

```
04_export/vrm/hero.v1.vrm               ← 角色（含骨骼/权重/弹簧骨）
04_export/vrm/hero.v1.vrm_receipt.json  ← 收据（输入指纹 + 参数）
04_export/vrm/hero.v1.vrm_sidecar.json  ← 许可（license/evidence/可否再分发）
04_export/vrm/_delivery_history.json    ← 交付趋势（体积/顶点/骨数）
docs/checks/…_acceptance.md             ← 验收记录
```

---

## 10. 报错对照

| 提示 | 处理 |
|---|---|
| `终检未通过，已拒绝导出` | 展开终检区看红色项，按 ↳ 建议修 |
| `骨架非均匀缩放 (2,1,1)` | 姿态模式 Alt+S 清零 → Apply |
| `缺失贴图: [...]` | External Data → Find Missing Files，再 `pack_and_clean` |
| `license=unknown 会让审计 FAIL` | 交付时选许可并填 evidence 链接 |
| `安全模式下拒绝执行写入类工具` | 该功能已移除（旧版遗留），重启 Blender 即可 |
| `assign_..._automatically` 返回 CANCELLED | 补 `armature_object_name=` 参数 |
| `springs = 0` | 自动分配不吃自建链，手动 `springs.add()` |
