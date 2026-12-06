# 上机前检查单（Preflight）

**用法**：新机器 / 新项目 / 新账号，从上往下打勾；每一项都给了"怎么验"，能跑命令的就不靠记忆。
**约定**：`□` = 待做，`✅` = 已验证并留证（输出贴进 `05_docs/checks/YYYYMMDD_*.md`）。**不要自动导入 Godot**——导出物落在 `04_export/`，引擎侧由人工确认后再导入。

---

## A. 环境（约 10 分钟）

| # | 检查 | 怎么验 | 通过标准 |
|---|---|---|---|
| A1 | Blender 版本 | `blender --version` | 5.2 LTS（4.5 可兜底，3.x 不支持） |
| A2 | 扩展：MPFB / MMD Tools | 会话内 `gate_check()` | 两行都 `PASS`，版本 ≥ 2.0.18 / ≥ 4.5.13 |
| A3 | MCP 插件与协议号 | `gate_check()` 的 `mcp_protocol` 行 | `PASS`（addon 协议 = 服务器期望值） |
| A4 | MCP 端口 | `gate_check()` 的 `socket` 行 | `127.0.0.1:9876 reachable` |
| A5 | 遥测 | `get_addon_status()` | `telemetry_consent: false` |
| A6 | 资产库路径 | 偏好设置 → 文件路径 | 纯英文、本地盘、目录已存在 |
| A7 | 单位与帧率 | `inspect_scene()` | `unit_scale 1.0`、`fps 30` |

> A2/A3 的坑：扩展模块名是 `bl_ext.<repo>.<name>`；且 `--factory-startup` 不加载用户扩展——用 `gate_check()` 而不是自己写探针。

---

## B. 项目骨架（约 15 分钟）

| # | 检查 | 怎么验 | 通过标准 |
|---|---|---|---|
| B1 | 四段目录 | `ls` | `01_source / 02_assets / 03_work / 04_export / 05_docs` 齐 |
| B2 | Git + LFS | `git lfs env` | 已 `git lfs install`；`.gitattributes` 覆盖 blend/fbx/glb/vmd/png |
| B3 | 忽略规则 | `git check-ignore -v 03_work` | 被忽略 |
| B4 | 首次提交顺序 | `git log --oneline` | `.gitignore`/`.gitattributes` 在二进制之前提交 |
| B5 | `.blend` 不入引擎工程 | `rg -l "\.blend"` in engine repo | 无（GPL 与依赖问题，见手册 §6.3/§9.9） |

---

## C. 契约与产物（每批资产）

> **一条命令版**：`blender --background --python scripts\run_delivery.py -- --out ... --asset-id ... --license ... --evidence ... --record 05_docs\checks\<日期>_<资产>.md`
> 它把 C1/C4/C5/C6/C7 与导出一起跑完，末行给"交付结论：PASS（n/m 通过）"；退出码 0 才算过。

| # | 检查 | 怎么验 | 通过标准 |
|---|---|---|---|
| C1 | 导出带收据 | 看 `04_export/` 是否有 `<产物>_receipt.json` / sidecar | 存在，且 `python tools/protocol_checks.py <文件>` 返回 PASS |
| C2 | 许可 sidecar | `python rgbmocap_bridge\tools\license_audit.py 02_assets\metadata` | `FAIL 0`；`license=unknown` 一律不允许 |
| C3 | 生成资产档位 | sidecar 的 `generated.tier` | 商用资产必须 `paid`；免费档产物不得进商售版本 |
| C4 | 权重健康 | `audit_weights()` | 零权重 0、归一化 0 偏差、影响骨 ≤4 |
| C5 | 形变量化 | `stress_pose()` | max 拉伸 <1.45（>2.0 视为失败） |
| C6 | 导出预检 | `preflight_export()` | `ok: true`（FAIL 0） |
| C7 | 引擎交付物校验 | `protocol_checks.py <产物.glb>` | 命名合法、动画有名、无 `JOINTS_1` |

---

## D. 交付与归档

| # | 检查 | 怎么验 | 通过标准 |
|---|---|---|---|
| D1 | T-pose 归零 | `preflight_export()` 的"仍有变换的骨" | 0 |
| D2 | 贴图打包 | `pack_and_clean()` | "未打包 0 张" |
| D3 | 命名审计 | `inspect_scene()` warnings | 0 条 |
| D4 | 检查记录留档 | `05_docs/checks/` | 本轮所有命令输出已存档；用 `run_delivery.py --record` 可直接生成 |
| D5 | 语义化 tag + 冷备 | `git tag -l` | 有 tag，且 `04_export` 已复制到冷备介质 |
| D6 | 引擎导入（**人工**） | — | 由人在 Godot/Unity/UE 里点导入；本项目不自动化这一步 |

---

## E. 卡住时的最快路径

1. `gate_check()` → 看 `verdict` 与 `next_steps`；
2. 协议/端口问题 → 手册 §10.4；
3. 产物不合契约 → `protocol_checks.py <文件>` 看具体哪条；
4. 许可不确定 → `license_audit.py` + 手册第 8 部分的三层权利表；
5. 以上都不解决 → 把 `gate_check` 的 JSON + 出错命令原串贴出来，别只描述现象。
