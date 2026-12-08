# -*- coding: utf-8 -*-
"""build_release_repo.py —— 生成"可直接上传 GitHub"的完整发布仓库。

用法：
    python build_release_repo.py            # 重建（会先删掉旧目录）
    python build_release_repo.py --keep-git # 保留 .git 与历史，只同步内容

产物：E:\\DH_Plugin\\blender_addon\\dist\\github-release\\
    README / INSTALL / CHANGELOG / LICENSE(GPL-3.0) / .gitignore / .gitattributes
    install.ps1 / push-to-github.ps1
    addon/rigify_pipeline/      插件源码
    addon/dist/*.zip            安装包
    scripts/                    管线脚本
    docs/                       文档（+ README 索引）
    skills/blender-pipeline/    Skill
    third_party/                mpfb(76MB) / mmd_tools / vrm / cats / miku / blender_mcp
"""
import hashlib
import pathlib
import os
import shutil
import stat
import subprocess
import sys

ROOT = pathlib.Path(r"E:\DH_Plugin")
OUT = ROOT / "blender_addon" / "dist" / "github-release"
ADDON = ROOT / "blender_addon" / "rigify_pipeline"
DIST = ROOT / "blender_addon" / "dist"
SKILL = ROOT / "blender-skills" / "local" / "blender-pipeline"
DOCS = ROOT / "docs"
THIRD = {
    "mpfb": pathlib.Path(r"D:\Blender Plugin\my_scripts\mpfb"),
    "mmd_tools": pathlib.Path(r"D:\Blender Plugin\my_scripts\mmd_tools"),
    "vrm": pathlib.Path(r"D:\Blender Plugin\my_scripts\vrm"),
    "cats_blender_plugin": pathlib.Path(
        r"C:\Users\Administrator\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\cats-blender-plugin-master"),
    "miku_miku_toon": pathlib.Path(r"D:\Blender Plugin\my_scripts\miku_miku_toon"),
}
MCP = pathlib.Path(
    r"C:\Users\Administrator\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\blender_mcp.py")

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".git", "*.blend1", "*.blend2", "*.log", "Thumbs.db")


def _force_rmtree(path):
    """删目录，遇到只读文件先改属性再删。"""
    def onerr(func, p, exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except Exception:
            pass
    shutil.rmtree(path, onerror=onerr)
def version() -> str:
    for line in (ADDON / "__init__.py").read_text(encoding="utf-8").splitlines():
        if '"version"' in line and "(" in line:
            v = line.split("(")[1].split(")")[0]
            return ".".join(x.strip() for x in v.split(","))
    return "0.0.0"


def copy(src, dst, label=None):
    if not src.exists():
        print(f"  跳过（源不存在）: {src}")
        return
    if dst.exists():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst, ignore=IGNORE)
    n = sum(1 for f in dst.rglob("*") if f.is_file())
    print(f"  {label or dst.relative_to(OUT)}  ({n} 文件)")


def write(rel, text):
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def main():
    keep_git = "--keep-git" in sys.argv
    if OUT.exists():
        if keep_git and (OUT / ".git").exists():
            for child in OUT.iterdir():
                if child.name == ".git":
                    continue
                _force_rmtree(child) if child.is_dir() else (os.chmod(child, stat.S_IWRITE), child.unlink())
        else:
            shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    ver = version()
    print(f"[1] 插件 v{ver}")
    copy(ADDON, OUT / "addon" / "rigify_pipeline")

    (OUT / "addon" / "dist").mkdir(parents=True, exist_ok=True)
    for z in sorted(DIST.glob("rigify_pipeline-*.zip")):
        if z.name.startswith("rigify_pipeline-github"):
            continue
        if ver not in z.name:
            continue                      # 只放当前版本
        shutil.copy2(z, OUT / "addon" / "dist" / z.name)
        print(f"  addon/dist/{z.name}  ({z.stat().st_size // 1024} KB)")

    print("[2] 脚本 / 文档 / Skill")
    copy(SKILL / "scripts", OUT / "scripts")
    copy(DOCS, OUT / "docs")
    copy(SKILL, OUT / "skills" / "blender-pipeline")

    print("[3] 第三方依赖")
    for name, src in THIRD.items():
        copy(src, OUT / "third_party" / name)
    (OUT / "third_party" / "blender_mcp").mkdir(parents=True, exist_ok=True)
    if MCP.exists():
        shutil.copy2(MCP, OUT / "third_party" / "blender_mcp" / "blender_mcp.py")
        print("  third_party/blender_mcp/blender_mcp.py")

    print("[4] 元文件")
    gpl = (OUT / "third_party" / "mmd_tools" / "LICENSE").read_text(encoding="utf-8", errors="replace")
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
    write("LICENSE", header + gpl)

    write("README.md", f"""# Blender 人物管线工具箱（rigify_pipeline）

把「建人物 → 调体型 → 绑骨架 → 修权重 → 体检」做成一键的 Blender 插件（算子前缀 `rp.*`），
外加 MCP 工具表、命令行脚本与中文文档。

- 插件版本：**{ver}**｜Blender **5.2+**（Python 3.13）
- 许可：**GPL-3.0-or-later**（见 `LICENSE`）
- 面板：`视图3D ▸ 侧栏 ▸ 管线`（建模 / 体型 / 捏脸 / 绑定 / 权重 / 终检）

## 能做什么

| 模块 | 说明 |
|---|---|
| **建模** | MPFB 现场生成（性别 / 肌肉 / 体重 / 身高 / 年龄 / 人种）、资产库导入、或直接用场景网格；**每次生成自动新建集合**（人体_001、人体_002…） |
| **体型** | **51 个 0~1 滑条**：躯干 7 · 腹部 2 · 臀髋 4 · 胸部 3(女) · 手臂 9 · 腿 12 · **手 7** · **脚 7**；手臂/腿/手/脚均可**左右分开**调 |
| **捏脸** | **47 个滑条**：头颈 9 · 额头 3 · 眼 10 · 鼻 6 · 嘴 5 · 下巴 4 · 脸颊 4 · 耳 4 · 眉 2 |
| **塑形** | **膨胀 / 紧缩修改器**：腿 / 臂 / 躯干 × 整体 / 上段 / 下段 × 两侧 / 左 / 右；中心手柄可**拖拽**、可**吸附到骨**；参数支持**左右两套手柄并存**；另有 **4 个塑形模板**（大腿粗 / 小腿粗 / 收腰 / 手臂）可存可套 |
| **绑定** | 一键建 FK 控制骨架（28 根控制骨，身后 0.15 m、与原骨 90°）；MMD 刚体（自动补模型根、质量/摩擦/弹性/阻尼/碰撞组、骨链自动关节）|
| **物理** | **手感预设**（长直发 / 卷发 / 百褶裙 / 披风）、**关节刚度 + 逐节软化**、锚定根节、自身碰撞屏蔽、**模拟 60 帧 / 烘焙 / 清缓存** |
| **骨链** | 头发 / 裙摆骨链生成（可**左右镜像**）、**自动刷权重**（按到骨距离，可按顶点组 / 选中 / 法线内外限定范围 + 拉普拉斯平滑 + **权重镜像**）|
| **权重** | 11 步权重链（削越界 → 指甲 → 拇指 → 胯平衡 → 圆柱化 → 平滑 → 关节带渐变 → 胯盒子 → 膝肘平滑 → 镜像 → 归一化）+ 单步微调 |
| **体检** | 静态 / 摆姿 / 动画三种形变体检，零权重、权重和、影响骨数、拉伸倍率；物理自检 9 项 |
| **终检** | 11 项只读检查（骨架、缩放、材质、贴图色彩空间、控制器连通性…） |
| **预设** | 体型预设（105 项 + 自动缩略图，存 105 项滑条 + 手柄位置 + 膨胀参数）；塑形模板单独存 |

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
   `%APPDATA%\\Blender Foundation\\Blender\\5.2\\scripts\\addons\\`
3. 面板：`建模` → 选「MPFB 现场生成」→ 点「★ 生成 / 导入模型」
4. `体型` 调身材（滑条 + 塑形强度 + 膨胀修改器 / 塑形模板）
5. `绑定` 建骨架（含刚体与物理手感）→ `权重` 一键修 → `终检` 跑检查

## 许可

GPL-3.0-or-later。`third_party/` 各组件保留原始许可（GPL-3.0 / MIT，见目录内文件）。
资产产出物不受 GPL 约束；受约束的是插件代码本身的分发。
""")

    write("INSTALL.md", f"""# 安装

## 0. 环境

- Blender **5.2.x**（脚本按 5.2 的目录写；其它版本改路径即可）
- Windows（macOS / Linux 只是 addons 路径不同）

## 1. 装依赖（已随仓库附带，无需下载）

```powershell
$addons = "$env:APPDATA\\Blender Foundation\\Blender\\5.2\\scripts\\addons"
foreach ($d in @("mpfb","mmd_tools","vrm","cats_blender_plugin","miku_miku_toon")) {{
    Copy-Item -Recurse -Force ".\\third_party\\$d" (Join-Path $addons $d)
}}
Copy-Item -Force ".\\third_party\\blender_mcp\\blender_mcp.py" $addons
```

| 组件 | 版本 | 必需性 |
|---|---|---|
| MPFB2 | 2.0.18 | 生成人体必需（76 MB，含 data/targets 与 data/rigs） |
| MMD Tools | 4.5.14 | 转 MMD 骨 / 刚体 |
| VRM Add-on | 4.10.5 | VRM 人形骨映射 |
| Cats Blender Plugin | 0.19.0 | 可选（与 MMD Tools 冲突时插件内部会临时停用它） |
| MikuMikuToon | 4.3.4 | 可选（卡通材质） |
| blender_mcp.py | — | 想让 AI 调 `rp.call` 时必需 |

## 2. 装插件

```powershell
.\\install.ps1
# 或
Copy-Item -Recurse .\\addon\\rigify_pipeline "$env:APPDATA\\Blender Foundation\\Blender\\5.2\\scripts\\addons\\"
# 或用 zip：Blender ▸ 偏好设置 ▸ 插件 ▸ 从磁盘安装 ▸ addon/dist/rigify_pipeline-{ver}.zip
```

启用后：`视图3D ▸ N 面板 ▸ 管线`。

## 3. 改完代码不重启 Blender 的热刷新

```python
import bpy, sys, importlib
for n in ("RP_PT_main","RP_PT_model","RP_PT_body","RP_PT_face",
          "RP_PT_rig","RP_PT_checks","RP_PT_preflight"):
    c = getattr(bpy.types, n, None)
    if c: bpy.utils.unregister_class(c)
sys.modules.pop("rigify_pipeline.ui.panel", None)
import rigify_pipeline.ui.panel as P
importlib.reload(P)
for c in P.CLASSES: bpy.utils.register_class(c)
```

## 4. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 面板还是旧样子 | 进程里跑的是旧模块 | 上面的热刷新，或重启 Blender；必要时删 `addons/rigify_pipeline/**/__pycache__` |
| 按钮点了没反应 | `poll()` 不满足（没有网格/骨架） | 先有网格或骨架再点 |
| 白模清理看不出变化 | 旧版只改着色器颜色 | {ver} 起同时改 `material.diffuse_color`，Solid 视图也生效 |
| 体型滑条没效果 | 来源不是「MPFB 现场生成」 | 滑条只对 MPFB 生成的人体生效 |
| 绑骨后调长度导致错位 | 长度会移动骨点 | 长度类只在绑定前调 |

## 5. 许可

GPL-3.0-or-later（`LICENSE`）。二次分发请保持开源并保留声明。
""")

    write("CHANGELOG.md", f"""# 更新记录

## 1.20.19
- 只支持 T 型站姿：`给模型建骨架` 与 `抓握/展开` 都会先判姿态，A 型直接拒绝并给出改法
- 建骨架门禁放在最前面（复用已有骨架的分支也不放行）；判据=手比肩低超过 8% 身高
- 抓握判据=UpperArm 与水平夹角 ≤20°；面板标题改「仅 T 型」，撤掉骨架姿态下拉
- 实测：A 型两处均被拒；T 型建骨架 65 骨、手臂匹配 3.0°，抓握 12 条链正常

## 1.20.18
- 面板撤掉「弯曲总量」（curl_deg 参数保留在 API）
- 修 A 型抓握变形根因：`rig_from_mesh` 搬骨时未搬 roll，手指本地 X 不是弯曲轴 → 改用 `align_roll(模板本地Z轴)`
- 实测：A 型模型抓握从"指节压成扁片"变为正常握拳

## 1.20.17
- 用 Blender MCP 实测定位：`pick_armature` 把骨架名字当网格用 → 抓握会转到临时模板骨架，网格被拉出 95 倍碎片；现在接受名字/对象，实测降到 1.99
- `rig_from_mesh` 搬权重后清理指尖 `Hand.*` 权重并归一化（最大拉伸 95 → 8.9，渲染正常握拳）
- 说明「弯曲总量」= curl_deg，按比例缩放整套屈曲角度（0 = 原始 170°）

## 1.20.16
- 修面板 `curl_deg` 属性缺失导致的 AttributeError（算子补属性 + 传参）
- 「给模型建骨架」：拓扑一致时按顶点对应搬骨与 MPFB 权重；实测手臂匹配 14°、各骨距网格 0.0 cm
- 拓扑不一致时退回包围盒缩放 + 自动权重

## 1.20.15
- 抓握整段回到 1.20.0 方案（45/70/55/40 分级、本地 X 轴、正负试探取最近）
- 撤掉 1.20.12-1.20.14 的手部预处理/细分/重算权重/对掌/汇聚与 hand_refine、hand_subdiv
- 适配：检测 FK_finger 手柄时转手柄（否则被约束覆盖，实测抓握无效）
- 新增「弯曲总量」滑条（0 = 原始 170°）
- 绑定阶段新增手指权重按骨距细化（pipeline/hand_weights.py）

## 1.20.14
- 移除 `rp.hand_refine`（按钮/算子/模块）
- 抓握内置一次性预处理：平滑细分 + 同指同侧重算权重 + 保留体积（实测 27514 顶点）
- 撤掉拇指对掌/手指汇聚（实测造成指节穿插）

## 1.20.13
- 新增 `rp.hand_refine`（手部精修）：手指区域平滑细分 + 按骨距重算权重 + 保留体积
- 实测：13380 → 37804 顶点，27512 顶点权重重算，抓握时手指不再塌成细杆
- 说明：本 MPFB 安装只有 base.obj，没有单独高精度手部网格，故改为精修基础手

## 1.20.12
- `IK_footroll` 换成滚轮环手柄（`WGT_ring`），锁轴后只能绕滚动轴连续转
- 抓握修复：改为驱动 `FK_finger_*` 控制骨（原来转变形骨被约束覆盖、完全不动）
- 抓握选轴改为数据驱动（试 X/Z × 正负号，取指尖最靠掌心者），角度降到 42°/25°
- 新增 `rp.hand_subdiv`（手指区域细分 + 权重平滑）；Armature 默认开保留体积
- 实测：指尖→掌心 0.148 → 0.110 m；细分后 13380 → 22249 顶点

## 1.20.11
- 手指控制骨取消合并，恢复 5 个手柄（拇指/食指/中指/无名指/小指），每手 8 个控制骨
- 脚掌滚动接入 IK 层：新增 `IK_footroll.L/R`（球关节），`IK_foot` 挂其下；实测脚跟 +4.37cm / 脚尖 +0.36cm
- `rp.ik_switch` 联动切换脚掌/脚趾的 FK 与 IK 约束，两套不再互相干扰
- 建完 IK 骨架默认 IK 生效

## 1.20.10
- 新增脚掌滚动 `FK_footroll.L/R`：Child Of 绕球关节，抬脚跟时脚尖贴地（实测脚跟 +3.78cm / 脚尖 0.00cm）
- 脚部控制骨减量：删除 `FK_toe_link`，脚趾由 `FK_toes` 驱动整条脚趾链
- 手部整理：无名指+小指合并为 `FK_finger_ringlittle`（每手 4 个手指手柄）
- 修复：`_finger_root`/`_finger_chain` 重复定义导致小指不跟随；`Foot` 无侧后缀导致脚掌滚动约束未创建

## 1.20.9
- 手指控制退回上一方案：中节 100% + 近节 50%（实测近节 20°、中节 59°、远节 58°）
- 脚部控制优化：脚掌/脚趾控制骨改为沿骨骼方向取向；脚趾联动骨驱动整条脚趾链
  （`FK_ankle` 转 25° → 脚趾末端 8.7 cm；`FK_toe_link` 转 30° → 4.0 cm）

## 1.20.8
- 手指控制骨：位置+取向对准第 2 根手指骨，驱动近节与远节（中节为枢轴）；parent 在链外避免循环依赖
- 脚趾联动：新增 `FK_toe_link.L/R`，驱动整条脚趾链
- 总控制骨方向修正：`FK_master` 取向与 Hips 一致，转 30° → Hips 30°（轴同向度 1.00）

## 1.20.7
- 手指控制骨改挂「从手掌数第二根」：中节 100% + 近节 50%，转手柄整根手指自然卷曲
- 新增 `_finger_chain` / `_next_seg`，兼容 VRM（Proximal/Intermediate/Distal）与 MMD（人指１/２/３）

## 1.20.6
- 修「骨架」面板 `NameError: name 'top' is not defined`（删一键流程时误删 box 定义）
- 把 `rp_flow / rp_ui_compact / rp_ui_advanced` 迁到 rig_link，面板不再缺属性
- **移除全部表情功能**（face_keys / face_pose / face_targets / face_target_list + 两个模块）
- 静态审计新增：函数内 import 遮蔽、面板引用属性缺失 两条检查

## 1.20.5
- 表情改用 MPFB target（eye-closure / mouth-open / mouth-corner-puller）：眨眼只动眼睑 115 顶点
- 新增 `rp.face_targets` / `rp.face_target_list`；面板加「全开预览 / 清零」
- 面板对新场景属性做 getattr 兜底（旧注册残留也不报错）
- 静态检查新增「面板设置算子属性必须存在」

## 1.20.4
- 给模型建骨架：T/A 姿态自动判定 + 模板同姿态生成（匹配度 5-6°）
- 恢复「加抖动骨」按钮（修 EDIT 模式缺失的 RuntimeError）
- 移除「一键流程」（面板/算子/模块）
- 表情加「全开预览 / 清零」

## 1.20.3
- 移除「切 IK / 切 FK」按钮与算子 
p.rig_mode_switch（建 IK / 建 FK 骨架保留）

- 修 
p.make_vrm_human 的 UnboundLocalError: store（函数内 import 遮蔽了模块级导入）
- udit_static.py 新增「函数内 import 遮蔽模块级符号」检查，顺手修掉 rig_prep / make_vrm_controls 两处同类隐患

## 1.20.0（动作功能移除 · 手型保留 · 权重/贴合/表情/原生物理）
- **移除**：动作面板与全部动作算子（世界空间烘焙 / 重定向体检 / 动作体检 / 热点），仅保留「抓握 / 展开」

- **手指姿态重写**：按链 + 自动找弯曲轴 + 分级角度（抓握 2.07× / 展开 1.98×）
- **新工具**：`smooth_hand_weights`（区域权重平滑，可指定骨）、`merge_pad_weights`（合并补位骨）
- 手/胸拉伸经三步平滑 5.4× → 2.87×

- **权重面板整理**：只保留权重相关功能（检查/一键修/常用收尾/骨链/补正）+ 摘要行；
  建骨架、绑定、切换、终检等移到「骨架」面板

- **修**：`给模型建骨架` 在 helper 几何缺失时不再报错，改用"标准人体模板 + 包围盒缩放"建 65 骨并自动权重

- **修**：重复建骨架导致网格多修改器（现在复用已有骨架）；去掉骨名不标准的比例法兜底
- **修**：IK/FK 切换改为"网格正在用的骨架"，多骨架场景不再切错

- **修**：`给模型建骨架` 的 tuple 解包错误与骨架/模型错位（parent 与变换）；MPFB 不可用时退到比例法建骨架
- **界面**：面板标题去序号；删除「终检」面板，按钮并入「权重」

- **修极向骨失效**：IK 极向（POLE）不再被自动关闭，手柄可拖动
- **绑定块新增**：建 FK 骨架 / 建 IK 骨架 两个明确按钮
- **只建模型支持 T-Pose**：宽度 1.665 m（A 形 1.214 m），且不留骨架与顶点组

- **绑定到模型**：`rp.bind_rig` 一键换 ARMATURE 修改器、设父级、补齐顶点组、清非骨组
- **IK/FK 互切**：`rp.rig_mode_switch`，两层并存互不删除；切 IK 拖脚 12 cm、切 FK 转手 28.4 cm，互不泄漏

- **烘焙约束处理**：烘焙时静音 IK/扭转约束、结束后保持 FK（`restore_constraints=False`）
- **骨架选择**：19 个模块统一 `pick_armature()`，多骨架场景不再选错
- **端到端验证**：新角色 65 骨 / 15 控制 / 权重链改 9 545 顶点 / 烘焙旋转偏差 **0.00°** / 平均拉伸 1.00×

- **权重反馈**：一键修权重改为逐步计数 + 总改动顶点数，面板直接显示；文案 8 步 → 11 步
- **权重镜像**：镜面改包围盒中点、KDTree 2mm 配对；左右不对称时明确跳过并给原因（不再静默写 0 个）

- **重定向对接修正**：① 错行按角色校验丢弃 ② 烘焙改局部增量（父骨旋转不再叠加，拉伸 633×→3~6×）
  ③ 源骨架自动避开已重定向动作；实测手臂摆动角与源**逐帧完全一致**
- **重定向体检**：`rp.retarget_check` 统计有帧骨数 / 源单位 / 静止姿态，逐条给修法
- **世界空间烘焙**：`rp.retarget_bake` 按世界旋转增量烘焙，与两侧骨骼滚转约定无关

- **修**：`rig_prebend` 烘焙前脱开动画并清姿态（会把"当前动作第 1 帧"永久烘进网格 → 指尖被压坏）
- **修**：FK_master 长度随间距放大（改固定 6cm）；摘要行"完成"改中文动作名；
  移除 A/T 一键切换按钮；**IK 层被 FK 静默覆盖**（改为拒绝，force 才覆盖）；
  归正报告拆成旋转/缩放/网格/骨骼级

- **界面开关重做**：简洁/进阶改为顶部两个**图标开关**（无文字、位置固定）；摘要行常驻；
  进阶开关移到底部；去掉半隐藏 `hide()` → 面板不再跳动
- **手柄显示修复**：手柄集合不再 hide_viewport（否则自定义形状不渲染、退化成大骨形），
  手柄物体挪到 z=-100 并禁选；骨架显示改 STICK + 前置

- **审查问题全清**：P0 功能重复 5 组、P1 状态一致性 4 处、P2 边界 5 项、P3 界面 3 项、P4 代码 3 项
  - 预弯改**实测膝角闭环**（Ctrl+Z 后仍准确，0→4→8→4→0 全部命中）
  - 贴地改**骨骼+网格平移**（不再吃掉物体位移），新增 `rp.align_ground`
  - 一键流程新增 `target=auto/vrm/rigify` 分支；参数改由面板 4 个开关驱动
  - `physics_auto` 参数全透传；新增 `rp.physics_merge_roots`
  - dispatch 参数白名单改为 RNA 自动生成；新增 `selftest.py`（7/7 通过）
  - 界面二次分层：简洁 29 / 完整 54 / 完整+进阶 62 个控件

- **还原预弯 `rp.prebend_reset`**：快照式精确撤回（65 骨 + 网格，实测表面积/踝位/zmin 完全复原）
- **末端骨 5 cm 上限**：`HeadTop_End` 14 → 5 cm，不再像头顶长刺

- **预弯/一键流程幂等**：记录已弯角度，只补差值（<0.2° 跳过）；实测连点 3 次预弯与 3 次流程，网格表面积/zmin/zmax 完全不变

- **预弯重做**：改按"关节弯曲平面"旋转（不再绕错轴拉扯网格），实测表面积变化仅 +0.017%
- **贴地对齐 `align_to_ground`**：预弯后 / A-T 切换后 / 一键流程收尾自动贴地（连续切 3 次 zmin 稳定 −0.0）

- **控制骨让位**：躯干/头控制骨后移 5.5% 身高 + 上抬 1.2%，重合对 14 → 4（剩余为 IK 目标，显示手柄不显示骨）
- **A/T 一键切换** `rp.pose_toggle`：控制块首行放大按钮，切换后自动重建 15 根控制骨
- 一键流程实测可重复执行（连跑两次 84 骨、无 `.001` 重复骨）

- **修复**：预弯先归正；改姿态后自动重建控制层；IK 去掉影响驱动器（建完即可用）；刚体补齐躯干 6 骨
- **界面精简**：`rp_ui_compact` 默认开，绑定面板控件 55 → 29（进阶项收起）

- **物理自检 13 项**：新增 刚体绑骨 / 尺寸合理 / 同组互撞 / 孤儿刚体；尺寸口径改为按米（0.5×骨长）
- **姿态形状体检 `rp.pose_check`**：包围盒 / 表面积变化 / 对称增量（以静止为基线）/ 离地；
  实测 A-pose 宽 1.2135、T-pose 宽 1.5233、对称增量 0.0 cm
- **生成即 65 骨**：`rp.make_vrm_human(bones65=true)` → 52 补到 65（缺 0）

- **一键流程 `rp.workflow_run`**：归正→补 65 骨→预弯→扭转→IK，实测 52→65 骨、15 控制骨、4 扭转骨
- **面板流程条**：绑定面板顶部 `全部 / ① 骨架 / ② 控制 / ③ 检查`，点哪步只展开对应块
- **刚体自动配置 `rp.physics_auto`**：形状/尺寸/质量按骨长推算，按部位分 4 个碰撞组，
  自动补关节（实测 18 刚体 / 15 关节 / 4 组），可反复执行

- **控制骨优化**：骨集合扩到 控制/机构/扭转/变形 四组；极向骨锁旋转、IK 目标只留 Z 旋转；
  `CTRL_root` 加 IK/FK 开关属性 + 驱动器；新增 `rp.ik_switch`（实测切 FK 后拖动脚控制器，踝位移 18.0→0.0 cm）
- **带手指的 Rigify 元骨架**：生成前补 `index/middle/ring/pinky/thumb` 三节链并设 `super_finger`，
  实测 DEF 骨 35→**65**、顶点组 **52 全映射**、补骨 0、静止位移 0.00 cm

- **A-pose / T-pose 可选**：`rp.make_vrm_human(pose="a")` 或面板「姿态」下拉；
  另有 `rp.rig_pose` 事后切换（烘焙进静止姿态，实测手臂 −40°、宽度 1.523→1.214 m）
- **扭转骨**：`rp.rig_twist` 加 `TWIST_upperarm/thigh`（与父骨重合、权重对半、随前臂/小腿转一半），
  静止位移 0.0 cm，可反复执行；不计入 65 骨审计
- **接 Rigify 控件层**：`rp.rig_rigify_layer` 生成 Rigify 元骨架→对齐尺寸→`rigify_generate`→
  按角色映射 22 个顶点组到 `DEF-*`，Rigify 元骨架没有的手指 30 根自动补骨挂到 `DEF-hand`，静止位移 0.0 cm
- 新增 `docs/插件优化方案.md`（只针对本插件的界面与功能优化清单）

- **旧工具名兼容别名**：`dispatch.LEGACY_ALIASES` 内部转调（不进 TOOLS、不进界面、不进报错列表）
- 新增 `docs/建模与骨架方案.md`：模型/骨架的可选路线、双层架构建议、四项待补能力

- **命名清理与整体整理**：插件/文档里所有外部前缀文本清零，骨名统一通用写法；
  旧骨架对照模块 → `rig_standard.py`，算子 `rp.rig_audit_standard` / `rp.rig_fix_standard`；
  绑定面板重排为 骨架 → 整理 → 一致性 → IK → 显示 → 物理 六块；
  新增 `docs/插件结构.md` 与 `docs/INDEX.md` 导航


- 新增**塑形模板**：手柄高度（按身高比例 `center_h`）+ 部位/侧/强度/带宽 存成模板；
  内置 腿塑形·大腿粗 / 腿塑形·小腿粗 / 收腰 / 手臂塑形；算子 `rp.bulge_template_save/load/delete`；
  面板再加 **模板强度**（0~2.5）整套缩放
- **部位判定改为按肢体轴线距离分类**（腿轴 = 膝盖高度 |x| 中位数、臂轴 = 外侧点拟合斜线、躯干轴 = 中线），
  修好「调腿却带动腰」「调躯干把肩和上臂吸进去」「手被算进臂」；
  实测：腿 +0.5 → 腿宽 +20%，腰与前臂 0.000 变化
- **幅度加大**：塑形强度默认 **3.0**（上限 8）+ 滑条权重 0.85 次幂曲线；单条 target 叠加张数上限 8
  实测（腿粗细，基准 137.6 mm）：滑条 0.6 → **+25.5%（35 mm）**、0.8 → **+61.6%（85 mm）**
- 膨胀/紧缩：部位（腿/臂/躯干/腿+臂）× 焦点（整体/上段/下段）× 侧（两侧/左/右），
  中心手柄可拖拽、可吸附到骨，左右两套手柄并存；Displace 沿法线实现，不动 Z 轴
- **修左手臂连手掌手指整体变形**：手臂 IK 极向角从未计算 → 静止解到 180° 翻转分支；
  改为按"静止旋转偏差最小"统一求解腿/手极向 + 静止自检 + 兜底自动关闭（实测静止偏差 180°→0.00°，网格位移 0.000 cm）
- 骨架改名**不加 `` 前缀**（通用写法，默认不改名）；手指标识补 `little↔pinky` 别名
- **标准 65 骨一致性**：`rp.rig_audit_standard` 审计、`rp.rig_fix_standard` 补齐
  （指节末端 ×10 / Toe_End ×2 / HeadTop_End，父骨权重对半分，静止网格位移 0.000 m，52→65）
- **骨架归正** `rp.rig_normalize`：应用旋转+缩放，修 FBX 的 0.01 缩放 / 90° 旋转（幂等）
- **预弯并烘焙** `rp.rig_prebend`：膝盖/手肘预弯写进静止姿态 + 烘焙网格，消除 IK 直链奇异点
- **手 IK**：极向放肘后方，IK 挂前臂链末节
- **IK 控制层（参照 参考骨架）**：按角色识别 4 套命名（通用/MPFB/VRM/Rigify）；
  CTRL_root/hips/spine/chest/upperchest/neck/head + IK_foot.L/R + POLE_knee.L/R，全部非变形骨，
  分入「控制/机构」骨集合；5 种可视手柄（方/圆/菱/十字/球）；
  IK 挂链末节（小腿）并自动搜极向角——实测静止残差 0.00 cm、抬脚 30 cm 落点误差 0.01 cm、膝盖朝前
- 修崩溃：跟随处理器改为 `bpy.app.timers` 延迟执行（原先在 depsgraph 求值期写 ID 属性会硬崩）；
  注销列表补齐 `shape_mod / bulge_template / chain_weights / chain`


- 新增**塑形模板**：把手柄高度（按身高比例 `center_h`）+ 部位 / 侧 / 强度 / 带宽存成模板，
  与「体型预设」分离（预设存 MPFB 滑条，模板存几何膨胀）
- 内置 4 个：腿塑形·大腿粗 / 腿塑形·小腿粗 / 收腰 / 手臂塑形（首次启用自动写出）
- 算子：`rp.bulge_template_save / load / delete`；面板「模板 + 套用 / 存 / 删」

## 1.12.0 吸附到骨 · 左右多手柄 · 预设存手柄

- **吸附到骨**：`rp.bulge_snap` 把手柄吸到最近的形变骨（骨段中点）
- **左右多手柄并存**：`RP_Bulge_center` / `_L` / `_R`，顶点组按 X 侧软遮罩（中缝 4% 淡出）
- **预设记录手柄与膨胀**：`_bulge` 段存手柄坐标 + 修改器参数，载入时重建
- 修：Modifier 不支持 IDProperties → 参数改存场景注册表；先建组后删组导致"没组=对全身生效"；
  动态枚举不认名字（`enum "名字" not found in ('__p0'…)`）
- 整份重写 `ops/shape_mod.py`（此前补丁把 `_weight()` 尾部挪进了 `add_bulge()`）

## 1.11.0 膨胀中心可拖拽

- 中心手柄空物体 + 带宽余弦衰减权重（`w = 0.5·(1+cos(π·d/band))`）
- `rp.bulge_center` / `rp.bulge_refresh`；勾「跟随」由 `depsgraph_update_post` 自动重建（节流 8 mm，带重入锁）

## 1.10.0 焦点 + 躯干

- 焦点：整体 / 上段 / 下段（决定作用高度窗口）；部位增加**躯干**，强度支持负值（紧缩）
- 修：给修改器设 `origin` 会把网格在 Z 上顶起 0.11 m（脚离地）；Smooth 用在窄带上会撕裂 → 默认 0；
  STRETCH 连带缩放 Z → 改 **Displace + NORMAL**；躯干加横向上限 `axmax` 避免吸到手臂

## 1.9.0 膨胀修改器

- 新增 `rp.limb_bulge`：按高度/横向位置建渐变顶点组 → Displace（沿法线）→ 可选 Smooth
- 只改几何，不写 shape key，随时可移除；实测 0.35 强度 → 大腿 +22% / 小腿 +12%，手臂 +0.0%
- 修：Blender 5.x 的 Simple Deform 没有 BULGE；factor 正负反了（越大越细）

## 1.8.0 部位倍率

- 8 个部位倍率（躯干 / 腹 / 臀髋 / 胸 / 臂 / 腿 / 手 / 脚），只加强某一块
- 塑形强度上限 1.6 → 6.0；腿/臂粗细并入厚度与膝围 target
- 文档记录变形红线：单条滑条 × 总倍率 > ×2.5 会走形

## 1.7.0 塑形强度 + 权重镜像

- **塑形强度**（默认 1.6）：MPFB 的 shape key 值会被夹到 1.0，>1 用**叠加多张键**实现
- 刷权重支持**左右镜像**（按 -x 位置配对顶点）
- 修：腿粗细合并围度 target 后大腿变化 +28.8 → +48.1 mm

## 1.6.0 手感预设 · 权重平滑 · 骨链镜像

- 物理手感预设：长直发 / 卷发 / 百褶裙 / 披风（质量、角阻尼、刚度、软化、摆角、尺寸）
- 刷权重后做拉普拉斯平滑（默认 2 次）+ 跨组归一化（权重和恒为 1.000）
- 骨链左右镜像建链（`.L/.R`、`_L/_R`、`l-/r-`、`left/right`、`左/右`）

## 1.5.0 关节刚度 + 权重边界

- 关节角弹簧 `joint_stiffness` + 逐节软化 `joint_taper` + 每节摆角（同时写入 Blender 约束与 `mmd_joint.spring_angular`）
- 刷权重边界：范围（全部 / 顶点组内 / 选中顶点）× 法线（不看法线 / 只刷外侧 / 只刷内侧）

## 1.4.0 骨链权重 · 预设缩略图 · 物理预览

- `rp.chain_weights`：按到骨线段距离自动刷头发/裙摆权重（25344 顶点全部覆盖，权重和 = 1）
- 预设自动渲染 256² 缩略图（EEVEE，1.3 s，透明背景，距离 = 高度 × 1.95）
- `rp.physics_preview`：模拟 / 烘焙 / 清缓存；修好"播时间轴骨不动"（mmd_tools 不建骨↔刚体约束，
  补 `CHILD_OF + childof_set_inverse`，而不是会把骨搬走的 `COPY_TRANSFORMS`）

## 1.3.0 仓库化 + 体型扩容

- GitHub 仓库 + 依赖整套入库（MPFB2 2.0.18 / mmd_tools / vrm / cats / miku / blender_mcp），许可证 **GPL-3.0-or-later**
- 体型滑条 **30 → 51 条**（手臂 9 / 腿 12 / 手 7 / 脚 7，左右可分开）；每条补悬停说明，成对滑条加标题行
- 捏脸 47 条独立面板；面板去编号，改为 建模 / 体型 / 捏脸 / 绑定 / 权重 / 终检
- 修：白模清理 `poll()` 过严 + Solid 视图看不到颜色变化

## 1.2.0 集合 + 刚体

- 每次生成模型新建集合 `人体_001`、`人体_002`…，结果里返回 `collection`
- 刚体大修：自动补 MMD 模型根；`size` 是**骨长倍数**（默认 0.6）不是米；新增质量 / 摩擦 / 弹性 /
  线阻尼 / 角阻尼 / 碰撞组 / 补关节；预设扩充；结果回报每个刚体的对象名与绑定骨
- 文档：`docs/刚体与集合.md`

## 1.1.0 界面重做

- 移除交付 / 导出算子（导出改用 Blender 自带 `File ▸ Export`）
- 面板去掉状态灯、报错提示、操作建议、构建标记；每块独立容错
- 体型 / 捏脸接入 MPFB target 目录（身体 30 + 面部 47，0.5 中性，左右可分开）
- 表型改用 `HumanService.create_human(macro_detail_dict=…)`，修好"女性胸部没差别"
- 权重链 11 步合并为 `rp.weight_step(step=…)`，归一化移到链尾
- 算子 50 → 28；MCP 工具 51 → 26；包体 1018 KB → ~130 KB

## 1.0.0 首版

- 白模清理 / 权重体检 / 导出防呆 / 许可 sidecar
""")

    write(".gitignore", """__pycache__/
*.py[cod]
*.blend1
*.blend2
*.log
.DS_Store
Thumbs.db
_build/
out/
""")

    write(".gitattributes", """* text=auto eol=lf

*.zip   binary
*.gz    binary
*.png   binary
*.jpg   binary
*.blend binary
""")

    write("install.ps1", """# 把 rigify_pipeline 复制进 Blender 的 addons 目录（Windows）
$ErrorActionPreference = "Stop"
$dest = Join-Path $env:APPDATA "Blender Foundation\\Blender\\5.2\\scripts\\addons"
if (-not (Test-Path $dest)) { New-Item -ItemType Directory -Path $dest | Out-Null }
Copy-Item -Recurse -Force (Join-Path $PSScriptRoot "addon\\rigify_pipeline") (Join-Path $dest "rigify_pipeline")
Get-ChildItem -Path (Join-Path $dest "rigify_pipeline") -Recurse -Directory -Filter "__pycache__" |
    Remove-Item -Recurse -Force
Write-Host "已安装到 $dest\\rigify_pipeline"
Write-Host "打开 Blender > 偏好设置 > 插件 > 搜索「管线」启用（或重启 Blender）"
""")

    write("push-to-github.ps1", """# 推送到 GitHub（令牌需 Contents: RW，classic 令牌需 repo）
param(
    [Parameter(Mandatory = $true)][string]$Repo,
    [string]$Token = "",
    [string]$Branch = "main"
)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path ".git")) { throw "当前目录不是 git 仓库" }
$url = "https://github.com/$Repo.git"
if ($Token) { $url = "https://x-access-token:$Token@github.com/$Repo.git" }
if ((git remote 2>$null) -contains "origin") { git remote remove origin | Out-Null }
git remote add origin $url
git push -u origin $Branch
if ($Token) { git remote set-url origin "https://github.com/$Repo.git"; Write-Host "origin 已还原为不含令牌的地址" }
""")

    write("push-over-ssh.ps1", r"""# 用 SSH 推送到 GitHub（HTTPS 被墙走这条；22 端口或 443 备用口）
# 前提：把 ~/.ssh/id_ed25519_dhplugin.pub 加到 GitHub ▸ Settings ▸ SSH keys
param(
    [Parameter(Mandatory = $true)][string]$Repo,
    [string]$Branch = "main",
    [string]$KeyPath = "$env:USERPROFILE\.ssh\id_ed25519_dhplugin",
    [switch]$Port443
)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path ".git")) { throw "当前目录不是 git 仓库：$PSScriptRoot" }
if (-not (Test-Path $KeyPath)) { throw "找不到私钥：$KeyPath" }
$url = if ($Port443) { "ssh://git@ssh.github.com:443/$Repo.git" } else { "git@github.com:$Repo.git" }
if ((git remote 2>$null) -contains "origin") { git remote remove origin | Out-Null }
git remote add origin $url
$env:GIT_SSH_COMMAND = "ssh -i `"$KeyPath`" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
Write-Host "→ SSH 推送到 $Repo ($Branch)"
git push -u origin $Branch
Write-Host "完成：https://github.com/$Repo"
""")

    # 文档索引
    write("docs/README.md", """# 文档索引

## 上手
- [三层工具链使用说明.md](三层工具链使用说明.md)
- [Blender新对话冷启动卡.md](Blender新对话冷启动卡.md)
- [管线工具速查卡.md](管线工具速查卡.md)
- [MPFB身体塑形目录.md](MPFB身体塑形目录.md) —— 98 个滑条对应的 MPFB target 全表 + 实测数据

## 建模与绑定
- [Blender人物创建带骨骼绑定卡.md](Blender人物创建带骨骼绑定卡.md)
- [形变验收标准.md](形变验收标准.md)
- [Blender资产验收卡.md](Blender资产验收卡.md)

## 动作
- [Blender动作层卡.md](Blender动作层卡.md)
- [PROTOCOLS.md](PROTOCOLS.md)

## 审查记录
- [管线工具代码审查_修复记录.md](管线工具代码审查_修复记录.md)
- [管线工具冗余审查_v1.2.md](管线工具冗余审查_v1.2.md)
- [管线工具重复功能审查.md](管线工具重复功能审查.md)
- [MCP·插件·Skill 三层集成可行性评估 v1.0.md](MCP·插件·Skill 三层集成可行性评估 v1.0.md)
- [对话整理与三层对齐.md](对话整理与三层对齐.md)

## 其它
- `preflight-checklist.md`、`checks/`、`sidecars/`、`proposed-cordis-blender-mcp.yml`
""")

    write("third_party/README.md", """# 第三方依赖（全部随仓库分发）

| 目录 | 组件 | 版本 | 许可 | 上游 |
|---|---|---|---|---|
| `mpfb/` | MPFB2 | 2.0.18 | GPL-3.0 | https://github.com/makehumancommunity/mpfb2 |
| `mmd_tools/` | MMD Tools | 4.5.14 | GPL-3.0 | https://github.com/UuuNyaa/blender_mmd_tools |
| `vrm/` | VRM Add-on | 4.10.5 | MIT OR GPL-3.0-or-later | https://github.com/saturday06/VRM-Addon-for-Blender |
| `cats_blender_plugin/` | Cats Blender Plugin | 0.19.0 | GPL-3.0 | https://github.com/absolute-quantum/cats-blender-plugin |
| `miku_miku_toon/` | MikuMikuToon | 4.3.4 | 见目录内 LICENSE | MMD 生态 |
| `blender_mcp/` | BlenderMCP 桥 | — | 见 NOTICE.md | https://github.com/ahujasid/blender-mcp |

MPFB 约 76 MB（`data/targets` 37 MB + `data/rigs` 28 MB），说明见 `mpfb/BUNDLED_NOTES.md`。

## 放到哪

复制到 `%APPDATA%\\Blender Foundation\\Blender\\5.2\\scripts\\addons\\` 下对应目录名，
然后在 Blender 偏好设置里逐个启用。一键脚本见根目录 `INSTALL.md`。

## 注意

- 这些代码不是本项目编写的，**不要**在本仓库里修改它们；
- MMD Tools 与 Cats 会争用 `mmd_tools` 相关类，本插件转 MMD 骨时会在内部临时停用 Cats。
""")

    write("third_party/mpfb/BUNDLED_NOTES.md", """# MPFB2 2.0.18（随仓库分发，GPL-3.0）

- 上游：https://github.com/makehumancommunity/mpfb2
- 本目录是上游源码 + 数据资产的完整副本，未做修改；版权归 MPFB2 作者。
- 体积约 76 MB：`data/targets` 37 MB（1258 个 `.target.gz`）、`data/rigs` 28 MB。

## 本插件用到它哪些部分

| 用途 | API / 数据 |
|---|---|
| 建人体 `rp.make_vrm_human(source="mpfb")` | `HumanService.create_human(macro_detail_dict=…)` |
| 体型 / 捏脸 98 个滑条 | `TargetService.load_target()` + `data/targets/**` |
| 白模清理 | `bpy.ops.mpfb.delete_helpers` |
| 兜底建人 | `bpy.ops.mpfb.create_human` |

## 安装

```powershell
Copy-Item -Recurse -Force .\\third_party\\mpfb `
  "$env:APPDATA\\Blender Foundation\\Blender\\5.2\\scripts\\addons\\mpfb"
```

缺 MPFB 时插件不会崩：建人退回算子、滑条不产生 target、白模清理跳过该步。
""")

    write("third_party/vrm/NOTICE.md", """# VRM Add-on for Blender —— 许可

源码文件头标注 `SPDX-License-Identifier: MIT OR GPL-3.0-or-later`（上游未附 LICENSE 文件）。
引用请保留文件头 SPDX 行。上游：https://github.com/saturday06/VRM-Addon-for-Blender
""")

    write("third_party/blender_mcp/NOTICE.md", """# BlenderMCP 桥接脚本 —— 许可

`blender_mcp.py` 随 BlenderMCP 分发（MIT），本仓库仅作副本。
上游：https://github.com/ahujasid/blender-mcp
不需要 AI 调用 `rp.call` 时可删除本目录。
""")

    print("[5] 统计")
    files = [f for f in OUT.rglob("*") if f.is_file() and ".git" not in f.parts]
    size = sum(f.stat().st_size for f in files) / 1024 / 1024
    print(f"  {len(files)} 文件 / {size:.1f} MB  →  {OUT}")

    if not (OUT / ".git").exists():
        print("[6] git init + 首次提交")
        run = lambda *a: subprocess.run(a, cwd=OUT, check=False,
                                        capture_output=True, text=True)
        run("git", "init", "-q")
        run("git", "config", "core.autocrlf", "false")
        run("git", "config", "core.safecrlf", "false")
        run("git", "config", "user.name", "DH_Plugin")
        run("git", "config", "user.email", "dh_plugin@local")
        run("git", "add", "-A")
        r = run("git", "commit", "-q", "-m", f"rigify_pipeline {ver} + 全套依赖（GPL-3.0-or-later）")
        print("  commit:", "ok" if r.returncode == 0 else r.stderr.strip()[:200])
        run("git", "branch", "-M", "main")
        print("  branch: main")


if __name__ == "__main__":
    main()
