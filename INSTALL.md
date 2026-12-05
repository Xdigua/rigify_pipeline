# 安装

## 0. 环境

- Blender **5.2.x**（脚本按 5.2 的目录写；其它版本改路径即可）
- Windows（macOS / Linux 只是 addons 路径不同）

## 1. 装依赖（已随仓库附带，无需下载）

```powershell
$addons = "$env:APPDATA\Blender Foundation\Blender\5.2\scripts\addons"
foreach ($d in @("mpfb","mmd_tools","vrm","cats_blender_plugin","miku_miku_toon")) {
    Copy-Item -Recurse -Force ".\third_party\$d" (Join-Path $addons $d)
}
Copy-Item -Force ".\third_party\blender_mcp\blender_mcp.py" $addons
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
.\install.ps1
# 或
Copy-Item -Recurse .\addon\rigify_pipeline "$env:APPDATA\Blender Foundation\Blender\5.2\scripts\addons\"
# 或用 zip：Blender ▸ 偏好设置 ▸ 插件 ▸ 从磁盘安装 ▸ addon/dist/rigify_pipeline-1.11.0.zip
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
| 白模清理看不出变化 | 旧版只改着色器颜色 | 1.11.0 起同时改 `material.diffuse_color`，Solid 视图也生效 |
| 体型滑条没效果 | 来源不是「MPFB 现场生成」 | 滑条只对 MPFB 生成的人体生效 |
| 绑骨后调长度导致错位 | 长度会移动骨点 | 长度类只在绑定前调 |

## 5. 许可

GPL-3.0-or-later（`LICENSE`）。二次分发请保持开源并保留声明。
