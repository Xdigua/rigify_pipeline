# 现场闸门记录 · 协议对齐后第一次 PASS

- 时间：2026-12-04 01:46（Asia/Shanghai）
- 环境：Blender 5.2.3 LTS（GUI 会话，非 `--factory-startup`）
- 执行方式：MCP `execute_blender_code` → `gate_check(quiet=True)`
- **结论：PASS（9/9 全绿，`next_steps` 为空）**

| 检查 | 结论 | 明细 |
|---|---|---|
| blender | PASS | 5.2.3 LTS |
| mcp_addon | PASS | `blender_mcp` v2.1，enabled=True |
| **mcp_protocol** | **PASS** | **addon=17 == expected=17**（本次对齐的关键项） |
| socket | PASS | 127.0.0.1:9876 reachable |
| saved | PASS | `<未保存>`（无改动，故不算风险） |
| scene | PASS | 1 mesh / 12 tris / fps 24 |
| textures | PASS | 缺失 0 张 |
| mpfb2 | PASS | `bl_ext.blender_org.mpfb` v2.0.18 |
| mmd_tools | PASS | `bl_ext.blender_org.mmd_tools` v4.5.14 |

## 这次对齐做了什么

1. `uvx --python 3.11 mcp-for-blender==2.4.1 install-addon` → 写入 addon v2.1（协议 17），旧文件保留为 `blender_mcp.py.bak`；
2. `mcp-blender/cordis.patch.yml` 钉版本 + 回环地址（备份 `.bak-20261204_010457`）；
3. 重启 Blender + 重启 DSH。

## 对齐前后

| 项 | 之前 | 之后 |
|---|---|---|
| addon 协议 | 16 | **17** |
| `up_to_date` | false | **true** |
| 写操作 | 闸门判定"禁止" | 放行（仍须 `snapshot()` 先行） |
| mpfb2 / mmd_tools | 未加载/未启用 | PASS |

## 仍然成立的纪律（不因闸门变绿而放松）

- `execute_blender_code` 不产生 undo；写操作前 `snapshot(tag=...)`。
- 调用严格串行；上游 socket 无分帧，粘连会静默挂死。
- 导出前必跑 `preflight_export()`；交付用 `run_delivery.py --out … --record …`。
- 本仓库**不自动导入 Godot**：导出物落 `04_export/`，引擎侧人工确认后导入。
