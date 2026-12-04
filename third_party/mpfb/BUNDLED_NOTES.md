# MPFB2 2.0.18（随仓库分发，GPL-3.0）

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
Copy-Item -Recurse -Force .\third_party\mpfb `
  "$env:APPDATA\Blender Foundation\Blender\5.2\scripts\addons\mpfb"
```

缺 MPFB 时插件不会崩：建人退回算子、滑条不产生 target、白模清理跳过该步。
