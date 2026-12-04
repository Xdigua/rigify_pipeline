# Blender 人物管线工具箱（rigify_pipeline）

把「建人物 → 调体型 → 绑骨架 → 修权重 → 体检」做成一键的 Blender 插件（算子前缀 `rp.*`），
外加 MCP 工具表、命令行脚本与中文文档。

- 插件版本：**1.1.1**｜Blender **5.2+**（Python 3.13）
- 许可：**GPL-3.0-or-later**（见 `LICENSE`）
- 面板：`视图3D ▸ 侧栏 ▸ 管线`（建模 / 体型 / 捏脸 / 绑定 / 权重 / 终检）

## 能做什么

| 模块 | 说明 |
|---|---|
| **建模** | MPFB 现场生成（性别 / 肌肉 / 体重 / 身高 / 年龄 / 人种）、资产库导入、或直接用场景网格 |
| **体型** | **51 个 0~1 滑条**：躯干 7 · 腹部 2 · 臀髋 4 · 胸部 3(女) · 手臂 9 · 腿 12 · **手 7** · **脚 7**；手臂/腿/手/脚均可**左右分开**调 |
| **捏脸** | **47 个滑条**：头颈 9 · 额头 3 · 眼 10 · 鼻 6 · 嘴 5 · 下巴 4 · 脸颊 4 · 耳 4 · 眉 2 |
| **绑定** | 一键建 FK 控制骨架（28 根控制骨，身后 0.15 m、与原骨 90°）、MMD 刚体 |
| **权重** | 11 步权重链（削越界 → 指甲 → 拇指 → 胯平衡 → 圆柱化 → 平滑 → 关节带渐变 → 胯盒子 → 膝肘平滑 → 镜像 → 归一化）+ 单步微调 |
| **体检** | 静态 / 摆姿 / 动画三种形变体检，零权重、权重和、影响骨数、拉伸倍率 |
| **终检** | 11 项只读检查（骨架、缩放、材质、贴图色彩空间、控制器连通性…） |

滑条含义：**0.5 = 中性（不加载任何 target）**，往右加载 `-incr`、往左加载 `-decr`；
鼠标悬停在滑条上有逐条中文说明。**长度类滑条（上臂长/前臂长/大腿长/小腿长）必须在绑定前调**。

## 目录

```
addon/rigify_pipeline/     插件源码
addon/dist/*.zip           可直接安装的包
scripts/                   命令行脚本（make_vrm_human.py 等）
docs/                      中文文档（含 docs/README.md 索引）
skills/blender-pipeline/   Skill：SKILL.md + reference/ + scripts/
third_party/               依赖全套（mpfb 76MB / mmd_tools / vrm / cats / miku / blender_mcp）
```

## 快速开始

1. 装依赖：`third_party/` 已含全套，按 `INSTALL.md` 一条命令复制进 addons
2. 装插件：`install.ps1`，或把 `addon/rigify_pipeline` 复制到
   `%APPDATA%\Blender Foundation\Blender\5.2\scripts\addons\`
3. 面板：`建模` → 选「MPFB 现场生成」→ 点「★ 生成 / 导入模型」
4. `体型` 调身材 → `绑定` 建骨架 → `权重` 一键修 → `终检` 跑检查

## 许可

GPL-3.0-or-later。`third_party/` 各组件保留原始许可（GPL-3.0 / MIT，见目录内文件）。
资产产出物不受 GPL 约束；受约束的是插件代码本身的分发。

## 推送到 GitHub

本机 443 到 github.com 不可达，用 SSH：

`powershell
.\\push-over-ssh.ps1 -Repo "Xdigua/rigify_pipeline"            # 22 端口
.\\push-over-ssh.ps1 -Repo "Xdigua/rigify_pipeline" -Port443   # 22 不稳时走 443
`

（需要先把 ~/.ssh/id_ed25519_dhplugin.pub 加到 GitHub 账号的 SSH keys。）