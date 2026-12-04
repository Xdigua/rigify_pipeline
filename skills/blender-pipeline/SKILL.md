---
name: blender-pipeline
description: Blender 角色动作生产管线的操作手册（MPFB2 人体 / T-pose / Rigify 绑骨 / 权重 / 动作 / Godot 导出 / 许可 sidecar）。三层结构里本技能是"说明书"：真正的实现是 rigify_pipeline 插件（rp.* 算子），MCP 只是手。当用户要求生成人体、做 T-pose、修权重、重定向动作、导出 FBX/GLB、初始化动作工程、写 sidecar 或排查导出失败时使用。
---

# Blender 角色动作管线（Skill 层）

> 三层结构：**Skill（本文件）= 说明书** → **插件 `rigify_pipeline` = 唯一真相源** → **MCP = 手**。
> 所有 bpy 操作都在插件里；**不要**在会话里现写 bpy 片段做同样的事，先查 `reference/operators.md`。

## 0. 开工三步

1. **闸门**：`gate_check()`（Blender/插件/协议/socket/贴图/MPFB/MMD Tools 九项）。协议不匹配就停。
2. **快照**：动结构之前 `rp.snapshot(tag="before_xxx")` —— MCP 执行 bpy 代码**没有 undo**。
3. **读场景**：`rp.call(tool="inspect_scene")`，先看再动。

```python
# 统一调用口（白名单分发，等价于 MCP 工具）
bpy.ops.rp.call(tool="inspect_scene", args_json="{}")
result = json.loads(bpy.context.scene["rp_last_json"])["result"]
```

## 1. 三条主线

| 目标 | 调用 | 结束判据 |
|---|---|---|
| 只要一个 T-pose 人体底模 | `rp.make_vrm_human`（顺带建好 VRM 人形骨并导出 .vrm） | 臂展/身高 0.95–1.10、腕 z≈肩 z、残留姿态 0（见 `reference/tpose.md`、`reference/vrm.md`） |
| 绑完骨发现"没法摆姿势" | `rp.build_rig`（IK 手脚 + 上身控制 + 每指一个控制骨 + IK/FK 开关 + 控制骨按部位分集合） | 80 骨 = 52 变形 + 28 控制；IK 拖 0.15 m → 手移动 ≈0.14 m；见 `reference/vrm.md` 控制器层 |
| 要给 MMD 加物理（不做裙发） | `rp.add_physics_mmd`（身体碰撞体 / 选中骨刚体，可补关节） | 17 刚体 / 13 关节（身体预设） |
| 量形变得到离谱数字 | 先过滤 <3mm 碎边（MPFB 基础网格自带 6822 条） | 手指 21.2mm → **1.6mm** |
| 肘/胯一弯就折 | `rp.add_joint_loops`（关节插 2 圈 + 门控平滑） | 肘 16.5mm→**3.3mm**、胯 15.8→**9.4mm**、腕→2.3mm |
| 移动胸口骨 胸部跟着折/变形 | `rp.cylindrical_spine_weights`（躯干权重只跟高度） | 前/后位移比 0.44→**0.97**；上半身2 45° 仅 +2.9mm |
| 转上半身3 折出一条痕 | `rp.smooth_weights`（只平滑躯干骨族） | 25° 时最大伸长 19.6mm→**3.7mm**，>5mm 的边 0 条 |
| 胸口/腋下被手臂拖走 | `rp.prune_limb_weights`（按骨族边界削越界） | 乳房区腕权重 0.11→0.00；抬臂 60° 胸口最大位移 0.3 cm |
| 左右不对称（右手/右脚"不对"） | `rp.symmetrize_weights`（按镜像顶点对取平均） | 6508 对；Foot.L/R 517/517、Hand 432/432、错侧顶点 0 |
| 模型是白模 / 要 MMD 材质 | `rp.split_materials`（按区域拆 face/body/hand 并填 MMD 字段） | 3 个材质槽、面数 3188/6794/3396 |
| 要 **MMD/PMX** 而不是 VRM | `rp.make_mmd_model`（改成日文标准骨 + 补 全ての親/センター + 腿 IK + 删控制器 + 导 PMX） | 58 骨、4 条 IK、导出后重新导入能还原；见 `reference/mmd.md` |
| Rigify 绑骨 + 权重 + 动作 | `rp.audit_weights` → `rp.fix_weights(dry_run=true)` 先看会改多少 → 真修 → `rp.stress_pose` → `rp.audit_actions` | 零权重 0、影响骨>4 为 0、`max×<1.45`、动作名 snake_case |
| 交付 | `rp.delivery`（终检→GLB→sidecar→契约复核→记录，一步到位）或分开跑 `rp.preflight` → `rp.export_fbx`/`rp.export_glb` → `rp.write_sidecar` | 终检 fails=0；导出目录有 fb/glb + `_receipt.json` + `_sidecar.json` |

几个好用的开关：

- **先看能不能交**：`rp.call(tool="build_rig"   # 交付/导出已移除, args_json='{"dry_run": true, ...}')` —— 只跑终检 + 许可检查，
  不写任何文件，返回计划产物路径。
- **FBX 细项**：`embed_textures`（默认 True）、`only_deform`（只导 DEF 骨，引擎侧不需要控制骨时开）。
- **终检缓存**：面板里的终检结果按"场景指纹"缓存，改场景才重算；要强制刷新用 `rp.preflight_refresh`。

**只读原则**：批量体检只用 `read` 类工具（inspect_scene / audit_weights / check_deform …），
只放行 `inspect_scene` / `audit_weights` / `stress_pose` / `audit_actions` / `preflight`。

## 2. 硬性参数（任何脚本都必须一致，详见 `reference/params.md`）

```
FBX: bake_anim=True, add_leaf_bones=False, path_mode='COPY', embed_textures=True,
     axis_forward='-Z', axis_up='Y', apply_modifiers=True, apply_scale_options='FBX_SCALE_ALL'
MMD: PMX/VMD Scale=0.08；导 VMD 必须同时选中 Mesh+Armature
材质: 白模 Base Color #EEEEEE / Roughness 0.85 / Metallic 0
数据贴图(Rough/Normal/Metal/AO): Image Texture 必须 Non-Color
```

## 3. 流程红线（违反即返工）

1. MPFB：**先调滑块再 Bake shape keys**，烘焙不可回退（先 `rp.snapshot`）。
2. 双层眼球/辅助碎片必删，材质槽清空后再 Purge —— 用 `rp.clean_white_model`，别手写。
3. 权重修复只在**极限姿态**下判断：`rp.stress_pose` 给出 max×，>1.45 才算有问题。
4. 绑定顺序：先网格 → Shift 选骨架 → Ctrl+P 自动权重。
5. **导出的防呆不可绕过**：`rp.export_*` 会先跑终检，失败直接拒绝；只有明确知道后果才 `force=true`。
6. 非均匀缩放是 Godot 硬报错项：Export 前 Alt+G/Alt+R/Alt+S 清零。
7. 烘焙过动作的骨架要在**绑定态/播放态**之间切：`rp.anim_mode(mode="rest"/"play")`。
   （约束静音 + NLA 静音 vs 放开，混用会得到"半截姿态"，看起来像模型坏了。）

## 4. 资产与许可

- 四段目录：`01_source(只读)/02_assets(入库)/03_work(gitignore)/04_export(快照)`，
  `rp.init_project` 一次建好并写好 LFS 规则（**.gitattributes 必须在首个 commit 前存在**）。
- 命名：`snake_case + YYYYMMDD + v主.次`；禁 `final/改3/中文/空格`。
- 每个产物必须有 sidecar：`license` 必填、`evidence` 必填；`license=unknown` 会让许可审计 FAIL。
  MPFB 输出是 **CC0**；Mixamo 是**可嵌入不可再分发**（`license=licensed, redistributable=false`）。

## 5. 何时读哪个参考

| 情况 | 读 |
|---|---|
| 要调算子 / 忘了参数名 | `reference/operators.md`（由插件 TOOLS 白名单生成，别手改） |
| 要写导出脚本、核对参数 | `reference/params.md` |
| 做 T-pose 底模 | `reference/tpose.md` |
| 重定向 Mixamo/MMD 动作 | `reference/retarget.md`（含"为什么自动重定向会在肩髋塌"的结论） |
| 交付前 | `reference/checklist.md` |

## 6. 输出要求

- 结果一律读 `RP_RESULT` 那一行 JSON（或 `Scene['rp_last_json']`），**不要解析人类可读日志**。
- 报告里必须带：算子名、关键数字（顶点数/骨数/max×/fails）、产物路径与大小。
- 不确定就先跑只读算子（`inspect_scene`/`audit_weights`/`preflight`），别猜。
