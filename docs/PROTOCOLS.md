# PROTOCOLS — 跨进程与跨工具的稳定契约

**版本** v1.0 ｜ 2026-12-04 ｜ 状态：草案（由可行性评估 §9 阶段二产出）
**适用范围**：`rgbmocap_bridge`（Blender 扩展）↔ worker、worker ↔ Studio、Blender ↔ MCP、Blender ↔ 引擎。

> **为什么单独成文**：代码会重写，契约不该重写。任何"跨进程/跨工具"的东西，改动前先改这份文档，再改代码。
> **判定标准**：如果一段逻辑只能在某个实现里成立、换个进程就说不清，那它就不该进契约。

---

## 0. 契约总览

| 编号 | 契约 | 边界 | 版本策略 | 稳定性 |
|---|---|---|---|---|
| **P-01** | 事件流（worker → host） | 子进程 stdout | 只增不改；未知事件忽略 | 稳定 |
| **P-02** | 缓存收据（receipt） | worker 内部 + 落盘 | 收据含身份签名，不匹配即重算 | 稳定 |
| **P-03** | 数据载体（npz / bvh） | 任意进程 ↔ Blender | 字段只增；形状不兼容即拒绝 | 稳定 |
| **P-04** | 资产交付（glb / fbx） | Blender ↔ 引擎 | 跟引擎版本走 | 稳定（有外部约束） |
| **P-05** | MCP 接线（Blender ↔ agent） | 本地 socket + stdio | **由上游控制，必须钉版本** | 脆弱 |
| **P-06** | 许可与署名元数据 | 随资产走 | 缺字段 = 不可发布 | 稳定 |

**版本号写法**：`P-03@1.2`。不兼容变更 → 主版本 +1，且**新旧并存一个发布周期**，不做热切换。

---

## P-01 事件流协议（worker → host）

### 适用范围
Blender 扩展 / Studio 服务拉起的外部 worker 进程。**只走 stdout，一行一个 JSON**；日志走 stderr（host 不得把 stderr 当协议解析）。

### 消息格式

```json
{"event":"progress","stage":"infer","current":12,"total":300,"message":"frame 12/300"}
{"event":"info","message":"using runtime_exmr (torch 2.x)"}
{"event":"compute_plan","stages":["decode","infer","retarget"],"est_seconds":420}
{"event":"result","npz":"D:/work/exmr_out_0001.npz"}
{"event":"complete","elapsed_seconds":418}
{"event":"failed","message":"CUDA OOM at frame 87","code":"E_CUDA_OOM"}
```

### 硬规则

1. **逐行 flush**：每条事件后必须 `flush()`，否则 host 收不到进度。
2. **UTF-8 增量解码**：host 侧必须用增量解码器（多字节字符会被 `read()` 切开），不能对 chunk 直接 `decode('utf-8')`。
3. **坏行不致命**：解析失败的行记 `raw` 日志后继续；**不得**因此中断管线。
4. **单向 + 单写者**：只有 worker 写 stdout；host 只能通过 stdin/参数下发指令，**不得**用 stdout 回写。
5. **终点唯一**：一次运行**恰好一条** `complete` 或 `failed`；`result` 是"产物指针"，可（通常）先于 `complete` 出现，典型顺序 `…progress → result → complete`；终点事件之后不得再有任何事件，然后 worker 负责退出。
6. **不阻塞 UI**：host 在后台线程读 stdout，事件入队，主线程用 `bpy.app.timers` 消费。

### 事件表（未知事件必须忽略，不得报错）

| event | 必需字段 | 语义 |
|---|---|---|
| `progress` | `stage`,`current`,`total` | 进度；`total` 可为 0（未知） |
| `info` | `message` | 日志性质，可在 UI 折叠 |
| `compute_plan` | `stages` | 开跑前的计划，UI 可展示 |
| `result` | `npz`（绝对路径） | **产物是文件，不是数据流** |
| `complete` | — | 正常收尾 |
| `failed` | `message`,`code` | 异常收尾；`code` 见下 |

### 错误码（新增只追加，不复用）

| code | 含义 | host 处置 |
|---|---|---|
| `E_NO_RUNTIME` | worker 环境缺失（venv 不存在） | 提示安装，给出路径 |
| `E_BAD_INPUT` | 输入视频/文件不可读 | 让用户换文件 |
| `E_CUDA_OOM` | 显存不足 | 建议降分辨率/分段 |
| `E_MODEL_LICENSE` | 权重未授权 | 终止并提示 §P-06 |
| `E_CANCELLED` | 用户取消 | 静默 |
| `E_INTERNAL` | 其它 | 附 traceback 到 stderr |

### 验收
- [ ] 故意输出一条 `{坏 json` → 管线继续，日志有 raw 记录
- [ ] 妈妈字体/emoji 出现在 `message` → host 不乱码
- [ ] 中途 Ctrl+C → host 收到 `failed:E_CANCELLED` 或进程退出码非 0，UI 复位
- [ ] worker 崩溃（无终点事件）→ host 超时后报 `E_INTERNAL`，不留僵尸进程

---

## P-02 缓存收据（receipt）

> 复用推理结果的唯一合法依据。**没有收据 = 必须重算**。

```json
{"stage":"exmr","input_sha256":"…","model":"exmr@1.4","params":{"fps":30},
 "created":"2026-12-04T00:31:00+08:00","output":"exmr_out_0001.npz"}
```

规则：输入哈希 / 模型标识 / 关键参数 三者任一变化 → 收据失效。收据与产物同目录、同名加 `_receipt.json`。

---

## P-03 数据载体契约

### npz（桥接首选）

| 键 | 形状 | dtype | 语义 |
|---|---|---|---|
| `positions` | `(n, 21, 3)` | float32 | 关节位置，**米**，T-pose 对齐，Z-up（Blender 系） |
| `rotations` | `(n, 21, 4)` | float32 | 四元数 **wxyz**，父骨骼空间 |
| `contacts` | `(n, 2)` | uint8 | 左/右脚接触标志（1=接触） |
| `names` | `(21,)` | `S…` | 关节名，顺序 = RETARGET_ORDER |
| `fps` | 标量 | int32 | 帧率，**必须**给出 |

`RETARGET_ORDER`：`hips, spine, chest, neck, head, shoulder_L, upper_arm_L, forearm_L, hand_L, shoulder_R, upper_arm_R, forearm_R, hand_R, thigh_L, shin_L, foot_L, toe_L, thigh_R, shin_R, foot_R, toe_R`

**校验（host 侧必须先跑）**：形状 / dtype / `names` 与顺序 / `fps>0` / 数值有限（无 NaN）。任一不过 → 拒绝加载，报 `E_BAD_DATA`，**不要**尝试修补。

> **关节数口径（2026-12 修正）**：`n_joints = len(RETARGET_ORDER) = 21`。旧文档写 23 是笔误——代码（`core.RETARGET_ORDER`、`demo_motion.NAMES`、`rig.load_npz`）与样例数据都是 21，已由 `tools/protocol_checks.py` 断言锁定。若要加手指/眼骨，属**不兼容变更** → 契约主版本 +1，且新旧并存一个周期。

### BVH（交换/交付）

- 单位米、Z-up；关节名同上表；帧率与 `Frame Time` 一致；**根节点带位移**（不要压掉）。
- 读入方如为 Y-up 引擎，由导出环节转换，**不在 BVH 里做**。

### 通用规则
- **只传数组，不传对象**（不要把 torch tensor / bpy 对象序列化过去）
- 浮点统一 float32；整数统一 int32/uint8
- 时间基准：`fps` + 帧号，禁止"秒"与"帧"混用

---

## P-04 资产交付契约（Blender → 引擎）

| 项 | 规定 | 依据 |
|---|---|---|
| 格式 | **GLB 默认**；FBX 仅在引擎/客户强制时 | Godot 官方推荐 glTF |
| 单位 | 1 单位 = 1 m | 否则引擎里 100× |
| 轴向 | Blender Z-up/-Y 朝前 → 引擎 Y-up/+Z 朝前（导出器负责） | 不要手改 |
| 骨骼 | 只导变形骨（`Only Deform Bones`）；去 `DEF-` 前缀；名字禁 `:` `/` 空格 | glTF 会替换 `:`→`_` |
| 动画 | 名字 = `AN_{角色}_{动作}_{变体}`，循环动作含 `loop` | Godot 用名字判循环 |
| 影响骨 | ≤ 4 | 引擎默认截断 |
| 贴图 | 内嵌或同目录，命名 `_BaseColor/_Normal/_Roughness` | 引擎按名关联 |

**禁止**：交付 `.blend` 源文件给客户（会连带分发 Rigify 的 `rig_ui.py`，见可行性报告 §6.3），除非明确按 GPL 处理。

---

## P-05 MCP 接线契约（最脆弱的一层）

| 项 | 规定 |
|---|---|
| 版本 | **三钉**：`mcp-for-blender==x.y.z`、addon 协议号、Blender 版本。升级前先记录旧值 |
| 启动闸门 | 每次开工先 `get_addon_status`；协议号不符 → **拒绝执行写操作**，提示 `uvx mcp-for-blender install-addon` + 重启 |
| 调用 | **严格串行**，一次一个工具调用；上游 socket 无分帧，粘连会导致静默挂死 |
| 超时 | 单调用 `toolCallTimeoutMs`（建议 180s）；超时即视为连接不可信，下次调用前重新探测 |
| 回滚 | 写操作前 `snapshot()`；MCP 执行**不产生 undo 步** |
| 无人值守 | 社区栈依赖 `bpy.app.timers`，`--background` 下不跑 → 批处理改用 `blender --background --python` |
| 安全 | 端口只绑 `127.0.0.1`；执行端点等同 RCE，禁用远端绑定 |

---

## P-06 许可与署名元数据（缺字段 = 不可发布）

随每个资产一份 sidecar：

```json
{"id":"dance_a","source":"quaternius","tier":"free","license":"CC0",
 "evidence":["licenses/quat_url.txt"],"attribution":null,
 "generated":{"provider":null,"model":null,"account":null,"date":null,"invoice":null},
 "redistributable":true}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `license` | ✅ | `CC0` / `CC-BY-4.0` / `licensed` / `unknown` |
| `tier` | 生成资产必填 | `free` / `paid`——**权利跟生成时档位走**，付费档才能商用 |
| `evidence` | ✅ | 规约截图 / URL / readme 原文路径 |
| `attribution` | CC-BY 必填 | 要写进 credits 的原文 |
| `redistributable` | ✅ | 能否把原始文件再分发（Mixamo=false） |

**发布前检查**：`license != unknown` 且 `tier != free`（生成资产）且 credits 覆盖所有 `attribution`。

### 断言规则（`check_p06_sidecar` / `license_audit.py` 实际执行的）

| 规则 | 判定 |
|---|---|
| 必填 `id / source / license / evidence / redistributable` | 缺任一 → FAIL |
| `license` 取值 | 只接受 `CC0`、`licensed`、`CC-BY-*`、`unknown`；`unknown` → **FAIL** |
| `CC-BY-*` | 必须有非空 `attribution`（要写进 credits 的原文） |
| `generated.provider` 存在但 `tier` 缺失 | FAIL（权利跟生成档位走） |
| **`tier=free` + provider ∈ {tripo, worldlabs}** | **FAIL**（免费档不给商用权） |
| `redistributable=true` + provider ∈ {mixamo, rokoko, actorcore, truebones} | **FAIL**（可嵌入成品，不可再分发原始文件） |
| `evidence` 每一项 | URL 直接放行；相对路径必须相对 sidecar 真实存在，否则 FAIL |

> 这些规则是"最小可执行版"，不是法律意见：它拦的是**已知的、结构性的**坑（unknown、免费档商用、再分发），拿不准的仍然要人看。新增 provider 时改 `protocol_checks.py` 顶部两个集合，并在本节补一行。

---

## 变更流程

1. 提 PR 改本文档 + 改实现 + 改验收脚本，三者同一提交；
2. 不兼容变更：主版本 +1，host 同时支持新旧一个发布周期，日志标注协商结果；
3. 回收：连续两个发布周期无实现引用 → 删除该契约并记入 CHANGELOG。

## 落地状态（2026-12-04）

| 契约 | 断言实现 | 调用点 |
|---|---|---|
| P-01 事件流 | `tools/protocol_checks.py::check_p01_events / check_p01_utf8` | `tools/smoke_test.py` 的 `worker_events`、`proto01_utf8`、`proto01_tolerance` |
| P-02 缓存收据 | 实现 `rgbmocap_bridge/receipt.py`；校验 `check_p02_receipt`（独立重算 sha256，不复用实现） | `proto02_receipt`、`proto02_rejects_param_change`；`demo_worker` 落盘 `<npz>_receipt.json` |
| P-03 数据载体 | `check_p03_npz`（含反例自检 `proto03_rejects_bad`） | `proto03_npz` |
| P-04 资产交付 | `check_p04_glb` | `proto04_glb` |
| P-05 MCP 接线 | `tools/gate_check.py`（版本/协议/端口/场景/能力一次判完） | 会话内 `gate_check()`；无头 `blender -b -P tools/gate_check.py -- --json out.json` |
| P-06 许可元数据 | `check_p06_sidecar`（单份）+ `tools/license_audit.py`（批量出表、退出码即门禁） | 冒烟 `proto06_sidecar`、`proto06_rejects_unknown_license`；CI `license_audit.py docs/sidecars` |

**三层防线（CI 友好）**：

```powershell
# 1) 断言本身没坏（不需要 Blender，10 条正/反例）
python rgbmocap_bridge\tools\protocol_checks.py --selfcheck

# 2) 端到端（需要 Blender，17 条检查）
blender --background --factory-startup --python rgbmocap_bridge\tools\smoke_test.py

# 3) 现场闸门（在正在运行的 Blender 里）
blender --background --python rgbmocap_bridge\tools\gate_check.py -- --json out\gate.json
```

CI 模板：`.github/workflows/contract.yml`（`contract` job 跑 ①，`blender-smoke` job 跑 ②）。

单跑（CI 可用）：

```powershell
python rgbmocap_bridge\tools\protocol_checks.py --selfcheck
python rgbmocap_bridge\tools\protocol_checks.py <某个.npz> <某个.glb> <某个_receipt.json>
```

> **本轮修掉的文档 bug**：`positions / rotations / names` 的关节数在 README 与源码注释里写作 **23**，而代码（`core.RETARGET_ORDER`）与样例数据实际是 **21**。以 **21** 为准，README / rig.py / demo_worker.py / core.py 注释已同步修正。这类"文档与实现不一致"正是脚本化断言的收益——`smoke_test` 第一次带上契约断言就把它抓出来了。
