# -*- coding: utf-8 -*-
"""make_github_upload.py —— 生成"干净版"GitHub 上传目录（不含第三方体积包）。

用法：
    python make_github_upload.py               # 生成 dist/github-upload/
    python make_github_upload.py --zip         # 顺便打成 dist/github-upload.zip

产物结构：
    README.md / LICENSE / CHANGELOG.md / INSTALL.md / .gitignore / .gitattributes
    addon/rigify_pipeline/        插件源码（无 __pycache__）
    addon/dist/rigify_pipeline-*.zip   可直接安装
    docs/                          中文文档
    skills/blender-pipeline/       Skill（SKILL.md + reference）
    tools/blender_pipeline/        构建 / 校验脚本
"""
import pathlib
import shutil
import sys
import zipfile

ROOT = pathlib.Path(r"E:\DH_Plugin")
OUT = ROOT / "blender_addon" / "dist" / "github-upload"
ADDON = ROOT / "blender_addon" / "rigify_pipeline"
DIST = ROOT / "blender_addon" / "dist"
DOCS = ROOT / "docs"
SKILL = ROOT / "blender-skills" / "local" / "blender-pipeline"
TOOLS = ROOT / "tools" / "blender_pipeline"

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".git", "*.blend1", "*.blend2",
                            "*.log", "Thumbs.db", "_*.py", "_*.png", "_*.json", "*.png")


def version():
    import re
    s = (ADDON / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'"version"\s*:\s*\((\d+),\s*(\d+),\s*(\d+)\)', s)
    return ".".join(m.groups()) if m else "unknown"


def copy_dir(src, dst):
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=IGNORE)


README = """# rigify_pipeline · Blender 人物管线工具箱

把「建人物 → 调体型 → 绑骨架 → 修权重 → 手型/表情 → 体检」收成一套 Blender 插件算子（`rp.*`），
配套 MCP 工具表、命令行脚本与中文文档。

- **插件版本**：{ver}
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
   - 直接装包：Blender ▸ 偏好设置 ▸ 插件 ▸ 安装 ▸ 选 `addon/dist/rigify_pipeline-{ver}.zip`
   - 或用源码：把 `addon/rigify_pipeline/` 复制到
     `%APPDATA%\\Blender Foundation\\Blender\\5.2\\scripts\\addons\\`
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
"""

INSTALL = """# 安装说明

## 环境

- Blender **4.2 ~ 5.3**（实测 5.2 / 5.3；Windows / macOS / Linux 均可）
- **依赖（按需）**：
  - **MPFB2** —— 人体生成 / 标准骨架，建模面板的主力来源，**必装**
  - MMD Tools —— 只在 PMX / MMD 刚体相关功能需要
  - VRM Add-on —— 只在 VRM 导出 / 人形骨需要
  - CATS —— 可选

> 装完可以在面板 **建模 ▸ 环境体检** 一键确认哪个缺、缺哪个怎么装。

## 装插件

### 方式 A：安装包（推荐）

1. 打开 Blender ▸ 编辑 ▸ 偏好设置 ▸ 插件
2. 右上角 ▸ 从磁盘安装 ▸ 选 `addon/dist/rigify_pipeline-{ver}.zip`
3. 勾选启用，搜索「管线」

### 方式 B：源码

把 `addon/rigify_pipeline/` 整个目录复制到：

```
%APPDATA%\\Blender Foundation\\Blender\\5.2\\scripts\\addons\\
```

重启 Blender 并在偏好设置里勾选启用。

## 装 MPFB2（缺了会报 `bpy.ops.mpfb.create_human could not be found`）

三选一：

| 方式 | 操作 |
|---|---|
| **A. 复用已有安装（最快）** | 偏好设置 ▸ 文件路径 ▸ **脚本** ▸ `+` ▸ 填已有路径（例如 `D:\\Blender Plugin\\my_scripts`）▸ 保存 ▸ 重启 Blender |
| **B. 从磁盘装扩展** | 偏好设置 ▸ 获取扩展 ▸ 右上 `⌄` ▸ **从磁盘安装** ▸ 选 `mpfb-2.0.18.zip` |
| **C. 联网装** | 偏好设置 ▸ 获取扩展 ▸ 右上 `⌄` ▸ 勾选「在线访问」▸ 搜索 **MPFB** 安装 |

装好后在面板点 **建模 ▸ 环境体检**，应显示「环境齐全」。

## 首次使用

1. `视图3D ▸ N 侧栏 ▸ 管线`
2. 建模 ▸ 「MPFB 现场生成」→ ★ 生成/导入模型
3. 骨架 ▸ 「★ 一键流程」

## 常见问题

| 现象 | 处理 |
|---|---|
| 面板没出现 | 确认插件已勾选；侧栏按 `N` |
| 按钮点不动 | 需要先有网格或骨架（`poll` 条件） |
| 改了源码不生效 | 重新运行 `tools/blender_pipeline/install_addon.py`，并删掉 `addons/rigify_pipeline/**/__pycache__` |
| 报 `bpy.ops.mpfb.create_human ... could not be found` | MPFB2 没装/没启用 → 见上面「装 MPFB2」 |
| 升级 Blender 后插件全变了 | 新版 Blender 用户目录是独立的，需要重装插件、重新加脚本路径 |
"""

GITIGNORE = """__pycache__/
*.py[cod]
*.blend1
*.blend2
*.zip
!addon/dist/*.zip
.DS_Store
Thumbs.db
*.log
"""

GITATTR = """* text=auto eol=lf
*.png binary
*.jpg binary
*.zip binary
"""


def main():
    ver = version()
    if OUT.exists():
        git_dir = OUT / ".git"
        if git_dir.exists():                      # 保留版本库，只清内容
            import os, stat
            for child in OUT.iterdir():
                if child.name == ".git":
                    continue
                if child.is_dir():
                    def onerr(func, path, exc):
                        os.chmod(path, stat.S_IWRITE)
                        func(path)
                    shutil.rmtree(child, onerror=onerr)
                else:
                    os.chmod(child, stat.S_IWRITE)
                    child.unlink()
        else:
            shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)

    copy_dir(ADDON, OUT / "addon" / "rigify_pipeline")
    (OUT / "addon" / "dist").mkdir(parents=True, exist_ok=True)
    for z in sorted(DIST.glob("rigify_pipeline-*.zip")):
        if "github" in z.name or ver not in z.name:
            continue
        shutil.copy2(z, OUT / "addon" / "dist" / z.name)

    copy_dir(DOCS, OUT / "docs")
    copy_dir(SKILL, OUT / "skills" / "blender-pipeline")
    copy_dir(TOOLS, OUT / "tools" / "blender_pipeline")

    (OUT / "README.md").write_text(README.format(ver=ver), encoding="utf-8")
    (OUT / "INSTALL.md").write_text(INSTALL.format(ver=ver), encoding="utf-8")
    (OUT / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    (OUT / ".gitattributes").write_text(GITATTR, encoding="utf-8")

    # LICENSE：GPL-3.0 全文 + 本项目声明
    gpl_src = pathlib.Path(r"D:\Blender Plugin\my_scripts\mmd_tools\LICENSE")
    header = f"""rigify_pipeline — Blender 人物管线工具箱
Copyright (C) 2026 DH_Plugin

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.

SPDX-License-Identifier: GPL-3.0-or-later

===========================================================================

"""
    body = gpl_src.read_text(encoding="utf-8", errors="replace") if gpl_src.exists() else ""
    (OUT / "LICENSE").write_text(header + body, encoding="utf-8")

    # CHANGELOG：取插件版本 + 关键条目
    (OUT / "CHANGELOG.md").write_text(f"""# 更新记录

## {ver}

### 移除
- **动作功能整体移除**：动作面板、世界空间烘焙（retarget_bake）、重定向体检（retarget_check）、
  动作体检（audit_actions）、动作热点（mark_hotspots）全部删除

### 新增
- **手型**：`rp.finger_pose`（抓握 / 展开），按链分组 + 自动找弯曲轴 + 按关节分级
- **服装/头发贴合**：`rp.fit_garment`（权重迁移 + 同骨架绑定，可选收缩包裹）
- **表情**：`rp.face_keys` / `rp.face_pose`（眨眼 / 张嘴 / 微笑 形态键 + 参数控制）
- **原生刚体摆动**：`rp.physics_native` / `rp.physics_native_clear`（头发、裙摆，不依赖 MMD）
- **权重工具**：`rp.smooth_hand_weights`（区域权重平滑）、`rp.merge_pad_weights`（合并补位骨）、
  `rp.prune_weights`（清远距离权重）
- **骨架工具**：`rp.control_visible`（显示/隐藏手柄，按骨骼集合）、`rp.rig_unmute`（解冻控制层）
- **资产库**：`rp.asset_list` / `rp.asset_import` / `rp.asset_import_all`（272 对象包实测一次导入 247 网格）
- **给模型建骨架**：`rp.rig_from_mesh`（MPFB 可用则走标准骨，否则"标准人体模板 + 包围盒缩放"）

### 修复
- 重量级：绑定动作后模型变形（胯 10.5× → 2.87×，见 docs/功能边界说明.md）
- 手指姿态严重形变（旧版所有手指骨绕本地 Z 转 62°）
- 多骨架场景"切 IK/FK 切错骨架"、重复建骨架导致双修改器
- 界面：面板去序号、权重面板只留权重、终检并入骨架
""", encoding="utf-8")

    # ---- deps/：管线需要的第三方插件一起放进来 ----
    deps_dir = OUT / "deps"
    if deps_dir.exists():
        shutil.rmtree(deps_dir)
    deps_dir.mkdir(parents=True, exist_ok=True)
    wanted = [
        (DIST / "mpfb-2.0.18.zip", "mpfb-2.0.18.zip"),
        (pathlib.Path(r"C:\Users\Administrator\AppData\Roaming\Blender Foundation"
                      r"\Blender\5.3\scripts\addons\blender_mcp.py"), "blender_mcp.py"),
    ]
    copied = []
    for src, name in wanted:
        if src.is_file():
            shutil.copy2(src, deps_dir / name)
            copied.append(name)
    (deps_dir / "README.md").write_text("""# deps —— 需要的第三方插件

本管线**自身不包含**这些插件，只是把它们一起放进仓库，方便一次装齐。
全部按其原作者许可分发（见下）。

| 文件 | 用途 | 安装方式 |
|---|---|---|
| `mpfb-2.0.18.zip` | 生成人体 / 体型 / 标准骨架（**必需**）| Blender ▸ 编辑 ▸ 偏好设置 ▸ 获取扩展 ▸ 右上角 ▸ **从磁盘安装**，选这个 zip；装完在插件列表里启用 **MPFB2** |
| `blender_mcp.py` | MCP for Blender（可选，给 AI/脚本远程控制 Blender 用）| 偏好设置 ▸ 插件 ▸ 右上角 ▸ **从磁盘安装**，选这个 .py；启用后 3D 视图侧栏 ▸ MCP for Blender ▸ Connect |

## 可选依赖（不在本仓库，按需从 Blender 扩展平台装）

| 插件 | 用途 |
|---|---|
| **VRM Add-on for Blender** | 导出 VRM / 写入 VRM 元数据与 SpringBone |
| **MMD Tools** | 读写 MMD 模型与动作 |

## 许可

- MPFB2：CC0（MakeHuman 团队）
- MCP for Blender：见其项目主页
- 本仓库自带插件 rigify_pipeline：GPL-3.0-or-later
""", encoding="utf-8")

    n_files = sum(1 for p in OUT.rglob("*") if p.is_file())
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"生成 {OUT}  ({n_files} 文件 / {size/1024/1024:.1f} MB)  版本 {ver}")

    if "--zip" in sys.argv:
        zpath = DIST / "github-upload.zip"
        if zpath.exists():
            zpath.unlink()
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for p in OUT.rglob("*"):
                if p.is_file():
                    z.write(p, p.relative_to(OUT.parent))
        print(f"打包 {zpath}  ({zpath.stat().st_size/1024/1024:.1f} MB)")


if __name__ == "__main__":
    main()
