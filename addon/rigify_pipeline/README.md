# Rigify Pipeline Toolkit（管线工具箱）

Blender 插件，N 面板标签：**3D 视图 → 侧栏 N → 「管线」**。

三层工具链里的**第 2 层（唯一真相源）**：所有 bpy 操作都在这里，Skill 只写"怎么用"，MCP 只是调用入口。

## 面板结构（按工序排列，照顺序点就行）

```
管线工具                     ← 资产概览（网格/顶点/材质/骨架/动作）
├── ① 建模 / 转换            make_vrm_human · split_materials · make_mmd_model · clean_white_model
├── ② 绑定 / 控制器          build_rig（规模：精简18/标准28/完整28+2）
├── ③ 体检 / 权重 / 姿态      inspect_scene · audit_weights · fix_weights(预览/执行) · weight_hotspots · stress_pose · audit_actions
├── ④ 终检             preflight · preflight_refresh（逐项状态灯）
└── 最近一次结果             RP_RESULT 的结构化结果（成功/失败徽章 + JSON 摘要）
```

## 核心约定

| 约定 | 说明 |
|---|---|
| **结构化结果** | 每个算子都往控制台打 `RP_RESULT {json}`，同时写入 `Scene['rp_last_json']` |
| **MCP 白名单** | `rp.call(tool="xxx", args_json='{...}')`，23 个工具，读 7 / 写 16 |
| **幂等** | 建模/控制器/MMD 转换脚本都可重复执行（先清理旧产物再建） |
| **不重复实现** | 面板与 MCP 调用同一批算子；Skill 的 scripts 与 `pipeline/` 哈希一致 |

## 两条互斥产线（别混用）

```
make_vrm_human → build_rig                → .vrm   英文人形骨 52 + 控制器 47（VRChat / three.js / VSeeFace）
make_vrm_human → make_mmd_model          → .pmx   日文标准骨 58 + 4 条 IK（MMD / PMX Editor）
```

改名会毁掉 VRM 的 humanBones 映射，所以**一个目标一个 .blend**。

## 安装

```powershell
python tools/blender_pipeline/install_addon.py     # 复制到用户 addons 目录并编译检查
python blender_addon/build_zip.py                  # 或者打包成 zip，用"从磁盘安装"
```

## 体检

```powershell
python tools/blender_pipeline/check_layers.py --strict   # 三层一致性（算子↔白名单↔文档↔脚本）
python tools/blender_pipeline/gen_operators_md.py --check # 工具表是否与代码一致
```

## 版本

- 1.2.0：移除导出/交付（改由 Blender 自带导出）、控制器合成唯一入口 build_rig；
- 1.1.0：面板五段式重组、新增 `rp.split_materials`、控制器层（FK 控制骨架 + 手指控制）、MMD 产线
- 1.0.0：首个版本（白模清理 / 权重体检 / 导出防呆 / sidecar）
