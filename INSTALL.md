# 安装说明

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
2. 右上角 ▸ 从磁盘安装 ▸ 选 `addon/dist/rigify_pipeline-1.20.13.zip`
3. 勾选启用，搜索「管线」

### 方式 B：源码

把 `addon/rigify_pipeline/` 整个目录复制到：

```
%APPDATA%\Blender Foundation\Blender\5.2\scripts\addons\
```

重启 Blender 并在偏好设置里勾选启用。

## 装 MPFB2（缺了会报 `bpy.ops.mpfb.create_human could not be found`）

三选一：

| 方式 | 操作 |
|---|---|
| **A. 复用已有安装（最快）** | 偏好设置 ▸ 文件路径 ▸ **脚本** ▸ `+` ▸ 填已有路径（例如 `D:\Blender Plugin\my_scripts`）▸ 保存 ▸ 重启 Blender |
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
