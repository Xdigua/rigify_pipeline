# rigify_pipeline · Blender 人物管线工具箱

把「建人物 → 调体型 → 绑骨架 → 修权重 → 手型/表情 → 体检」收成一套 Blender 插件算子（`rp.*`），
配套 MCP 工具表、命令行脚本与中文文档。

- **插件版本**：1.20.19
- **Blender**：5.2+（Python 3.13）
- **许可**：GPL-3.0-or-later
- **面板**：`视图3D ▸ 侧栏（N）▸ 管线`
- **依赖**：`deps/` 里已带上 **MPFB 2.0.18**（必需）与 **MCP for Blender**（可选），
  安装方式见 [`deps/README.md`](deps/README.md)

## 主要能力

| 模块 | 说明 |
|---|---|
| 建模 | MPFB 现场生成（性别 / 年龄 / 肌肉 / 体重 / 身高）、资产库导入、或直接用场景网格 |
| 体型 | 51 个滑条（躯干 / 腹 / 臀髋 / 胸 / 臂 / 腿 / 手 / 脚），手臂腿手脚可左右分开 |
| 捏脸 | 47 个滑条（头颈 / 额 / 眼 / 鼻 / 嘴 / 下巴 / 颊 / 耳 / 眉）|
| 塑形 | 膨胀/紧缩修改器 + 可拖拽手柄 + 4 个塑形模板 |
| 绑定 | 一键「模型 → 骨架 → 控制 → 检查」流程；补 65 变形骨、归正、预弯、扭转骨、IK 控制层、贴地 |
| 权重 | 11 步权重链 + 单步微调；骨链自动刷权重 |
| 手型 | **抓握 / 展开**（`rp.finger_pose`）：按手指链分组、自动找弯曲轴、按关节分级 |
| 细节 | 服装/头发贴合（权重迁移 + 同骨架绑定）、表情形态键（眨眼/张嘴/微笑）、原生刚体摆动（头发裙摆）|
| 权重修复 | 一键修权重 11 步、手部权重平滑、合并补位骨权重、清远距离权重、骨链权重 |
| 物理 | MMD 刚体 + 原生刚体摆动 + 手感预设 + 模拟/烘焙/清缓存 |
| 体检 | 静态 / 摆姿 / 动画三种形变体检；权重体检；物理自检；终检 |

> 说明：动作重定向（Mixamo 等外部动作烘焙）已在 1.20.0 **移除**，只保留抓握/展开两种手型。

## 安装

1. 装插件（二选一）
   - 直接装包：Blender ▸ 偏好设置 ▸ 插件 ▸ 安装 ▸ 选 `addon/dist/rigify_pipeline-1.20.19.zip`
   - 或用源码：把 `addon/rigify_pipeline/` 复制到
     `%APPDATA%\Blender Foundation\Blender\5.2\scripts\addons\`
2. 启用插件：偏好设置 ▸ 插件 ▸ 搜索「管线」
3. 面板：`视图3D ▸ N 侧栏 ▸ 管线`

依赖（MPFB2 / MMD Tools / VRM / CATS 等）不在本仓库内，按需从各自官方渠道安装。

## 快速上手

```
建模 ▸ MPFB 现场生成 ▸ ★ 生成/导入模型
骨架 ▸ ★ 一键流程      （归正 → 补 65 骨 → 预弯 → 扭转 → IK → 贴地）
权重 ▸ 一键修权重
细节 ▸ 手型：抓握 / 展开
骨架 ▸ 终检：跑检查
```

手部不满意时：

```
权重 ▸ 一键修权重 → 合并补位骨权重 → 手部权重平滑
（肩胸：手部权重平滑，bones 填 Shoulder.L,Shoulder.R,UpperArm.L,UpperArm.R,UpperChest,Neck）
```

## 面板

```
建模 / 体型 / 捏脸 / 骨架 / 权重 / 细节
```

## 目录

```
addon/rigify_pipeline/    插件源码
addon/dist/*.zip          可直接安装
docs/                     中文文档（docs/INDEX.md）
skills/blender-pipeline/  Skill（SKILL.md + reference/）
tools/blender_pipeline/   构建与校验脚本（install_addon / check_layers / audit_static / selftest）
```

## 开发自检

```bash
python tools/blender_pipeline/check_layers.py --strict   # 三层（算子 / dispatch / 面板）一致
python tools/blender_pipeline/audit_static.py           # 静态审计
# selftest 需在 Blender 内运行（依赖 bpy）
```

## 许可

GPL-3.0-or-later。详见 `LICENSE`。
