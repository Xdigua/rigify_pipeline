# deps —— 需要的第三方插件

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
