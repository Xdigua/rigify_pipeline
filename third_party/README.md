# 第三方依赖（全部随仓库分发）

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

复制到 `%APPDATA%\Blender Foundation\Blender\5.2\scripts\addons\` 下对应目录名，
然后在 Blender 偏好设置里逐个启用。一键脚本见根目录 `INSTALL.md`。

## 注意

- 这些代码不是本项目编写的，**不要**在本仓库里修改它们；
- MMD Tools 与 Cats 会争用 `mmd_tools` 相关类，本插件转 MMD 骨时会在内部临时停用 Cats。
