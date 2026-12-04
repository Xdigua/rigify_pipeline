# Blender MCP · 插件 · Skill 三层集成可行性评估

**版本** v1.0 ｜ 2026-12-04 ｜ 评估对象：`E:\DH_Plugin` 工作区现有资产 + DSH desktop profile
**结论先行**：三层不是三选一，而是**分工**——Skill 管"怎么做"、MCP 管"通用执行"、插件管"确定性重活"。当前你已有可跑的 P1（Skill + 现成 MCP）；建议以 P1 为**默认底座**，把 rgbmocap 那类确定性流程做成 P2（自研扩展），**只在要卖给别人时**才升级到 P3（自研 MCP Server）。商用上真正卡人的不是技术，是 **Blender/GPL 边界 + AI 权重许可 + 第三方服务条款**这三件事。

---

## 目录

- [0. 本报告的证据来源](#0-本报告的证据来源)
- [1. 现状盘点：你其实已经有"三件套"的半成品](#1-现状盘点你其实已经有三件套的半成品)
- [2. 三层定位：先把职责钉死，再谈结合](#2-三层定位先把职责钉死再谈结合)
- [3. 四种组合模式（按投入从低到高）](#3-四种组合模式按投入从低到高)
- [4. 协议栈：五层，逐层说清"谁定、会怎么变、怎么防"](#4-协议栈五层逐层说清谁定会怎么变怎么防)
- [5. 可行性评分](#5-可行性评分)
- [6. 商用可行性：许可矩阵与三条真正的闸门](#6-商用可行性许可矩阵与三条真正的闸门)
- [7. 风险登记表](#7-风险登记表)
- [8. 怎么避免：四组硬措施](#8-怎么避免四组硬措施)
- [9. 落地路线（90 天，单人可执行）](#9-落地路线90-天单人可执行)
- [10. 决策建议](#10-决策建议)
- [附录 A `mcp-blender` 推荐写法（改这几行就够）](#附录-a-mcp-blender-推荐写法改这几行就够)
- [附录 B `blender_manifest.toml` 必补字段](#附录-b-blender_manifesttoml-必补字段)
- [附录 C Skill 骨架（能落地的 skill 长什么样）](#附录-c-skill-骨架能落地的-skill-长什么样)
- [附录 D 参考链接](#附录-d-参考链接)
## 0. 本报告的证据来源

| 证据 | 获取方式 | 位置 |
|---|---|---|
| Blender 版本与插件清单 | 无头探测 `bpy.app.version_string` + `addon_utils.modules()` | Blender **5.2.3 LTS**，Python 3.13.13；已装 `blender_mcp 2.0(协议16)`、`rigify 0.6.10`、`cats-blender-plugin`；**MPFB 2.0.18 / MMD Tools 4.5.14 以扩展形态已装并启用**（`--factory-startup` 下不可见，这是最早误判"未安装"的原因） |
| MCP 接线方式 | 读 profile 与 bundle | `C:\Users\Administrator\.dsh\profiles\desktop\package.json` → `"@local/blender-mcp": "link:E:/DH_Plugin/mcp-blender"` |
| **MCP 实时连通验证** | 直接调 `get_addon_status` / `listTools` | Blender **5.2.3 LTS 在运行**；addon **2.0**，`protocol 16 ≠ 17`；`telemetry_consent=false`；`libraries/generators/worlds` 全 off；`media = "not in this addon version"`（即生成类工具需先升插件） |
| MCP 客户端参数 schema | `cordis_inspect_query` → Config/listConfigs | 见 §4.3 完整字段表（stdio / streamable-http 两分支） |
| 插件层实现 | 读源码与 manifest | `rgbmocap_bridge/blender_manifest.toml`、`rgbmocap_bridge/README.md`、`blender-bridge/dsh_blender_bridge-1.0.0.zip` |
| Skill 层流水线 | 读脚本 | `blender-skills/sync-skills.ps1`、`repo/convert-to-dsh.js`、`repo/version.json`（v1.3.0 / 94 skills / 175 references）、`repo/LICENSE`（MIT） |
| 许可与协议事实 | 外部核查（见 §6 / §4 与附录 D 链接） | 文中逐条标注 |

---

## 1. 现状盘点：你其实已经有"三件套"的半成品

| 层 | 现有资产 | 状态 | 实际作用 |
|---|---|---|---|
| **MCP** | `mcp-blender/`（`@local/blender-mcp` 配置型 bundle） | ✅ 已装进 desktop profile | 用 `uvx mcp-for-blender`（stdio）把社区版 MCP 服务器（**GPL-3.0**，仅子进程调用、不随包分发）接进 DSH，serverName=`blender`，工具前缀 `mcp__blender__*` |
| **插件** | `rgbmocap_bridge/`（Blender 5 扩展，MIT，dist zip 已打包） | ✅ 可装、有 headless 冒烟测试 | 面板 + 外部 worker 子进程（PROTO-01 stdout JSON 事件）+ npz→骨架烘焙 + FBX/GLB 导出 |
| **插件（早期）** | `blender-bridge/dsh_blender_bridge-1.0.0.zip` | ⚠️ 原型 | 自研 TCP 5566 JSON-lines 桥，**已正确解决跨线程 bpy 崩溃**（timer-queue 主线程执行） |
| **Skill** | `blender-skills/`（MIT，94 skills + 175 references）+ `sync-skills.ps1` | ✅ 已同步 97 个到 `~\.dsh\skills` | 知识/流程/验收标准，按需渐进加载 |
| **独立端** | `rgbmocap_studio/`（C++20 + WebView2 + Vue，MIT 外壳） | ⚠️ 原型 v0.6 | JSON-RPC + WS + UDP 串流 Godot；**AI 权重不随包**（FlowHMR 等未获授权） |

**判断**：技术上"能不能做"已经不是问题——三层都在你机器上跑过。真正没解决的是**边界**：谁负责什么、协议怎么版本化、哪些能卖、哪些一卖就侵权。

---

## 2. 三层定位：先把职责钉死，再谈结合

| 维度 | Skill（知识与流程层） | MCP（通用执行层） | 插件（能力/产品层） |
|---|---|---|---|
| 本质 | Markdown 提示词 + 参考文件 | 标准 JSON-RPC 工具服务 | Blender 内 Python 扩展（可在本地跑子进程） |
| 载体 | `~\.dsh\skills\<name>\SKILL.md` + `references/` | `uvx mcp-for-blender`（stdio）/ 任意 MCP 服务器 | `.zip` 含 `blender_manifest.toml` |
| 加载时机 | 命中任务时**按需**注入（渐进披露） | 会话启动即连 | 用户手动装/启 |
| 特长 | 决策、SOP、验收标准、风格约束、跨工具编排 | 通用场景读写、截图、资产导入、跑任意 bpy | 确定性重活、UI、长任务、结果固化、可离线 |
| 短板 | 无执行能力；写不好就是"漂亮的废话" | 每次调用有往返成本；工具面宽但**手感类操作做不了**；协议由第三方掌握 | 安装摩擦；受 Blender API 漂移影响；**GPL 边界** |
| 变更成本 | 极低（改 md 即可） | 中（跟随上游协议版本） | 高（要打包、测多版本、重装） |
| 适合承载 | "该怎么做 / 做到什么程度算合格" | "把当前场景读出来 / 跑这段脚本 / 拍张图" | "视频→动捕→骨架→FBX"这类固定流水线 |

> **一句话分工**：Skill 是**大脑里的 SOP**，MCP 是**通用手**，插件是**专用夹具**。

---

## 3. 四种组合模式（按投入从低到高）

### P0｜只上 Skill（零代码）

适用：刚起步、只要"专业顾问"。

```
用户 → DSH → Skill(blender-director + 领域 skill) → 输出操作步骤/提示词/检查清单 → 人手动做
```

- 成本：≈0；风险：≈0（不执行任何东西）
- 上限低：所有执行靠人手，无法审计"是否真的做了"
- 你已经有 97 个 skill，**P0 已经具备**

### P1｜Skill + 现成 MCP（社区版 MCP for Blender，GPL-3.0）（**推荐默认**）

```
用户 → DSH → Skill 决定流程 → MCP 工具(mcp__blender__*) 执行 → 结果回注 Skill 的验收标准
```

- 成本：低（你已接好）；扩展性最好（任何 MCP 客户端都能用同一套）
- 已验证能力：`get_scene_info`、`look`（多角度截图）、`execute_blender_code`（跑我的脚本库）、`search_assets/import_asset`
- 主要缺陷（已实测）：① 插件协议 16 vs 服务器 17 → 连不上；② `uvx mcp-for-blender` **没锁版本**，上游一更新就不可复现；③ 关键操作无 undo 保证 → 必须 `snapshot()` 先行

### P2｜Skill + 自研扩展（确定性重活下沉）

```
用户 → DSH → Skill → (MCP 调用插件暴露的 operator  /  或用户直接点面板) → 插件内完成重活 → 产物落地
```

- 适用：视频动捕、批量烘焙、复杂导出——这些**不适合**用"每次写一段 bpy"来完成
- 你已经有 `rgbmocap_bridge` 这个正确样板：**torch-free host**（Blender 内绝不 import torch），重活交给固定 worker venv，host 只收 npz
- 关键设计原则：**跨进程只传稳定数据（npz / bvh / glb），不传 bpy 对象、不传活连接**

### P3｜三件套 + 自研 MCP Server（对外产品化）

```
外部客户端(Claude/Cursor/DSH) → 你的 MCP Server → 你的 Blender 插件 / worker → 结果
```

- 适用：你要**卖工具**给别的开发者，而不是只给自己用
- 代价：要自己扛协议版本、鉴权、限流、错误语义、文档、杀人级兼容测试
- 触发条件（满足才做）：① 至少要给 3 个不同客户端用；② 你的能力有独占性；③ 你愿意长期维护协议层

### 选型建议

| 你的目标 | 建议 |
|---|---|
| 自己做游戏/资产，效率优先 | **P1 为主 + P2 补重活**（不要碰 P3） |
| 想把流程卖给别人（作品/教程/工具） | P1+P2 打底，**只把"稳定且有独占性"的一小块**升到 P3 |
| 只想要知识库 | P0，直接用现成 skill 包 |

---

## 4. 协议栈：五层，逐层说清"谁定、会怎么变、怎么防"

### 4.1 全景

```
┌ Skill ────────────── Markdown + front-matter（DSH 私有约定，无跨进程协议）
│
├ MCP 客户端 ←→ MCP 服务器 ── JSON-RPC 2.0 + 能力协商（模型上下文协议，标准）
│                              └ 传输：stdio / streamable-http
│
├ MCP 服务器 ←→ Blender 插件 ── TCP 127.0.0.1:9876 + 自定义帧 + 协议号(现 17)
│
├ 自研插件 ←→ 本地 worker ──── 子进程 stdout 逐行 JSON（PROTO-01）+ 产物文件(npz/bvh)
│
└ 资产交付 ─────────────────── glTF/GLB、FBX、BVH、npz（跨工具唯一稳定契约）
```

### 4.2 MCP 层协议（标准部分）

| 项 | 事实 | 对你的影响 |
|---|---|---|
| 消息格式 | **JSON-RPC 2.0**；`tools/list` / `tools/call`；`id` **不得为 null** | 换客户端不用改服务端 |
| 三大原语 | tools（**模型**控制）/ resources（**应用**控制）/ prompts（**用户**控制） | 你目前只用到 tools |
| 版本：两代并存 | **现行 = 2026-07-28**：删除 `initialize` 握手与协议级 session，版本/能力改为**每请求 `_meta`**；不支持则报 `-32022 UnsupportedProtocolVersionError` 并列出 `supportedVersions`，客户端选交集重试。<br>**存量/兼容 = ≤2025-11-25**：`initialize` 一次协商，服务端可回退到自选版本，客户端不支持时 **SHOULD 断开** | 写对接代码别照抄"initialize 是当前规范"——这是 2026 下半年最容易写错的一句 |
| 传输 | **stdio**（换行分帧、stdout 只走协议、日志走 stderr）／ **streamable HTTP**（单端点，2026-07 起无 session）／HTTP+SSE（**已弃用**） | 本地 Blender 用 stdio；跨机才上 HTTP |
| 安全立场 | annotations 只是**自证 hint**（`readOnlyHint` 默认 false、`destructiveHint` 默认 **true**），规范明确要求客户端**视为不可信**；并且"SHOULD 始终保留人类可否决的环节" | 你的"先 `snapshot()` 再执行"正是这条落地；任何声称"只读"的工具都不该被无条件相信 |

> **DSH 侧的硬事实（实测 schema）**：`@deepseek-ai/dsh-mcp-client` 的 config 只有两个分支——
> `{transport:'stdio', serverName, command, args, env, cwd, toolCallTimeoutMs(默认60000), startupTimeoutMs, closeTimeoutMs(5000), expandTemplates, failOnStartupError(默认false), maxInstructionBytes(32768), reconnect{enabled,initialDelayMs,maxDelayMs,maxAttempts}}`
> 或 `{transport:'streamable-http', serverName, url, headers, ...同上}`。
> 你现在的 `mcp-blender/cordis.patch.yml` 用的是 stdio + `uvx --python 3.11 mcp-for-blender`，`toolCallTimeoutMs=180000`、`failOnStartupError=false`。

### 4.3 插件 ↔ MCP 服务器协议（第三方部分，最大脆弱点）

**先分清两个同名不同源的项目**（混淆会导致选错栈、选错许可）：

| | 社区版 **MCP for Blender**（你现在装的） | 官方 **Blender Lab MCP** |
|---|---|---|
| 仓库 | `ahujasid/mcp-for-blender`（原 `blender-mcp`） | `projects.blender.org/lab/blender_mcp` |
| 许可 | **GPL-3.0**（2026-12 实测仓库 LICENSE 为 GPLv3，早期资料称 MIT 已失效） | **GPL 系**（manifest GPL-3.0-or-later；另有 GPL-2.0-or-later 的第三方说法） |
| Blender 版本 | 3.0+ | 5.1+ |
| 后台/无人值守 | **不支持**（依赖 `bpy.app.timers`，`--background` 下不跑） | 支持 `_for_cli` 子进程路径 |
| 本机状态 | ✅ 已装 addon 2.0 / protocol 16 | 未装 |

| 项 | 社区版事实（源码级） | 风险 |
|---|---|---|
| 端口 | `127.0.0.1:9876`（你在 bundle 里还显式传了 `BLENDER_HOST/BLENDER_PORT`） | 端口冲突；多个 Blender 实例需 `--port 9877` |
| **分帧** | **无长度前缀、无分隔符**：服务端 `recv(8192)` 无限累积，靠 `json.loads` 失败即"未收全"的启发式分帧 | **两条命令粘连 = 缓冲区只增不减 = "连接在、命令永不执行"**。接入层必须严格一问一答、禁止 pipeline/并发复用同一 socket |
| 协议号 | addon `ADDON_PROTOCOL_VERSION = 16`，服务器期望 **17** | 升级不同步 → 连不上（你已踩） |
| 线程模型 | socket 在后台线程，只 `queue.put`，主线程靠 `bpy.app.timers(persistent=True)` 排空执行 | **必须有事件循环** → 只支持前台 GUI；headless 会"端口在听但命令不执行" |
| 生命周期 | 插件里手动 `Start MCP Server`；`uvx` 每次拉起新进程 | Blender 没开/没点启动 → 工具面全空 |
| 版本 | `uvx mcp-for-blender` **未锁版本** | 上游更新 → 行为漂移且不可回滚 |

**处置建议（立刻可做，成本极低）**：

1. **锁版本**：`args: ['--python','3.11','mcp-for-blender==<当前版本>']`，并把版本号记进 `mcp-blender/docs/DETAIL.md`。
2. **别靠 `failOnStartupError` 兜底**：该字段语义是"初始连接/工具同步失败时**让插件激活失败**"，默认 `false`。保持 `false`，把"连没连上"交给会话内的**显式闸门**（`get_addon_status`）判定——启动期失败信息比工具调用失败更难排查，而且 Blender 常年不开。
3. **把 `get_addon_status` 当启动闸门**：`source=="native"` 且协议号一致才放行；不一致就先 `uvx mcp-for-blender install-addon` + 重启 Blender。
4. **禁止并发**：DSH 侧一次只发一个 MCP 工具调用；长任务用 `toolCallTimeoutMs`（你已设 180s）而不是并发拆小。
5. **无人值守必须换路径**：要 CI/批处理，别指望社区栈——用 `blender --background --python`（纯 CLI，不依赖插件）或官方 Lab MCP 的 `_for_cli`。

### 4.4 插件 ↔ worker 协议（你自研部分，做得对）

`rgbmocap_bridge` 的三条契约值得固化下来当公司标准：

| 契约 | 内容 | 为什么对 |
|---|---|---|
| PROTO-01 事件 | worker stdout **逐行** JSON：`progress / info / complete / result / failed`，逐行 flush，坏行不致命 | 崩溃可诊断；UI 进度不卡；不会因一行乱码整条崩 |
| PROTO-03 数据 | `positions(n,21,3) / rotations(n,21,4 wxyz) / contacts(n,2) / names(21,) / fps` 的 npz（关节数 = `len(RETARGET_ORDER)`） | **跨进程只传数组**，不吃 torch/py 对象；可缓存、可比对 |
| torch 边界 | Blender 侧永不 import torch；推理在固定 venv 子进程 | 宿主干净、启动快、许可隔离（GPL 宿主不吞 AI 权重） |

> 这就是"插件层"的真正价值：**把不稳定（AI/深度学习/长任务）关在子进程里，把稳定（场景/烘焙/导出）留在 Blender 里**。

### 4.5 Blender 扩展（`.zip`）与 manifest 协议

你的 `blender_manifest.toml` 已经踩对了点（`schema_version = 1`）：

| 字段 | 你的值 | 说明 |
|---|---|---|
| `id` / `name` / `version` | `rgbmocap_bridge` / `RGB MoCap Bridge` / `0.1.0` | 扩展唯一标识 |
| `blender_version_min` | `5.0.0` | 决定可装范围；**写小了会在旧版崩，写大了丢用户** |
| `[permissions] network` | 声明"仅本机 worker" | 扩展平台的信任机制：用户装的时候看得到 |
| `[permissions] files` | 声明读写结果文件 | 同上 |
| `[build] paths_exclude_pattern` | 排除 `__pycache__/ site/ tools/ dist/` | 避免把开发垃圾打进分发包 |

**必须补的两件事**：

1. `blender_version_max` 缺失 → 未来 6.x 会"能装但可能崩"。建议补 `blender_version_max = "5.3.0"` 并在 CI 里对 5.2/5.3 各跑一次 `tools/smoke_test.py`。
2. manifest 里没有 `license` 字段声明（扩展平台要求声明许可）→ 商用分发前必须明确写 `license = ["SPDX:MIT"]`（若坚持 MIT）。

### 4.6 Skill 层"协议"（DSH 约定，非标准）

| 项 | 你的实现 | 注意 |
|---|---|---|
| 结构 | `<name>/SKILL.md` + `references/*.md` | 参考文件按需读，不要全塞进 SKILL.md |
| front-matter | 由 `repo/convert-to-dsh.js` 从 Claude 格式转换 | 转换器是**单点故障**：上游改格式就要改它 |
| 同步 | `sync-skills.ps1`（预览 → `-Apply`，按 SHA256 逐文件比对，不删 target-only） | 设计良好；建议补 `-Prune` 开关用于清理废弃 skill |
| 许可 | 上游 `repo/LICENSE` = MIT（2026 contributors） | MIT **可商用可再分发**，但**必须保留版权声明** → 你若打包卖 skill 包，要在包内附 LICENSE |

### 4.7 协议设计的三条铁律（给未来的你）

1. **能用标准就别自研**：MCP 已经是标准，别自己发明一条"agent 协议"（`dsh_blender_bridge` 的 5566 桥就是这类，除非你要解决现成 MCP 解决不了的事）。
2. **自研必须版本化 + 能力协商**：第一行永远是 `{"type":"hello","protocol":N,"caps":[...]}`，对方不认就明确拒绝，而不是"试试看"。
3. **跨进程只传数据，不传对象**：npz/bvh/glb/json 可以；bpy 对象、socket 句柄、活连接一律不行。

---

### 4.8 执行语义的硬约束（决定"能自动化到什么程度"）

这几条是**实测/源码级**事实，直接决定 Skill 里该怎么写指令、插件里该怎么兜底：

| 约束 | 事实 | 工程后果 |
|---|---|---|
| `execute_blender_code` 的真实实现 | `exec(code, {"bpy": bpy})` + **只捕获 stdout**，不捕获 stderr，不回传表达式值，**不 push undo**，**无沙箱** | Skill 必须强制"最后一行 `print(json.dumps({...}))`"，否则 Agent 拿到空白结果 |
| 权限 | `exec` 拥有 Blender 进程全部权限（文件、网络、凭证） | 等同 RCE；已有 CVE-2026-10688（`execute_blender_code` 代码注入、socket 无认证） |
| 线程 | 官方明言 Python 线程不受支持；必须 `Queue` + `bpy.app.timers` 回主线程 | 自研插件别在 socket 线程里碰 bpy（你的 `dsh_blender_bridge` 已经做对） |
| context 覆写 | 5.x 下 `bpy.ops.X(ctx_dict)` 直接抛 `ValueError: 1-2 args execution context is supported`；唯一正解是 `bpy.context.temp_override(...)` | 旧教程里的 `bpy.context.copy()` 传参写法**已失效** |
| operator poll | 失败只给 `poll() failed, context is incorrect`，不告诉你缺什么 | 脚本先 `poll()` 探测，再决定走 data API 还是 operator |
| depsgraph | 改属性后要 `view_layer.update()` 才读得到；但**不触发** `depsgraph_update_pre` | 别指望 handler 联动；读前显式 update |
| 无 undo | 脚本改动不产生 undo 步 | **唯一可信回滚点 = 文件快照**（`snapshot()` / `save_as_mainfile` 到会话临时目录） |
| headless | `--background` 下 `bpy.app.timers` 不触发 | 依赖 timer 的栈（含社区 MCP addon）**在无人值守场景不可用** |

> **一句总结**：MCP 给你的不是"安全的能力接口"，而是"一根连着 Blender 进程的裸管子"。安全性不来自协议，来自你层层的**快照 + 审批 + 只读优先**。

---

## 5. 可行性评分

打分口径：5 = 现在就能做且低风险；1 = 需要重投入或高风险。

| 事项 | 技术可行 | 时间成本 | 维护成本 | 合规风险 | 综合 |
|---|---|---|---|---|---|
| P0 Skill-only | 5 | 5 | 5 | 5 | **5.0** |
| P1 Skill + 现成 MCP | 5（已跑通） | 5 | 3（跟着上游版本漂） | 3（上游 ToS/许可） | **4.0** |
| P2 Skill + 自研扩展 | 4（已有样板） | 3 | 3 | 4（MIT 可控） | **3.5** |
| P3 自研 MCP Server | 3 | 2 | 2 | 4 | **2.75** |
| 商用：卖 Skill 包 | 5 | 4 | 4 | 3（MIT 需留声明） | **4.0** |
| 商用：卖 Blender 扩展 | 4 | 3 | 3 | 2（**GPL 边界**，见 §6） | **3.0** |
| 商用：卖独立 App（含 AI 推理） | 3 | 2 | 2 | 1（**权重许可**，你已踩 FlowHMR） | **2.0** |
| 商用：卖"服务/代做" | 5 | 4 | 3 | 4（不发布软件，风险大幅下降） | **4.0** |

**读法**：想最快变现，卖**Skill 包**或**代做服务**；想长期做产品，把精力压在 **P2 插件**上并**绕开 GPL 边界**（见 §6.3）；AI 推理型产品**最后做**，因为许可没清完之前，技术越强越危险。


---

## 6. 商用可行性：许可矩阵与三条真正的闸门

> 本节是许可信息梳理，不构成法律意见。所有结论标注了证据强度（✅ 读到原文 / ⚠️ 二手 / ❓ 未验证）。

### 6.1 组件许可总表

| 组件 | 许可 | 可否随产品**闭源**分发 | 义务 | 对你的实际影响 |
|---|---|---|---|---|
| **Blender 本体** | GPL-2.0-or-later | 你的**作品**（.blend/网格/贴图/动画/渲染）可闭源商用；**分发 Blender 本体或改版**必须 GPL | 分发本体须给源码、保留声明、标注修改；"Blender"商标不得用于扩展命名/缩略图 | 卖游戏**不受影响**；别把"定制 Blender"卖给客户而不给源码 |
| **import bpy 的 Python 插件** | 官方口径 **GPL-3.0-or-later**（Extensions 平台强制）；市场惯例接受 GPL 或 MIT（MIT 因 GPL 兼容被 Superhive 接受） | **否**（闭源再分发不合规） | 分发即须给源码 + GPL 全文 + 修改标注 | **这是你 `rgbmocap_bridge`（MIT）最大的商用变量**——见 §6.3 |
| **MPFB2** | 代码 GPLv3；内置资产 **CC0-1.0** | 插件代码：否；**输出网格：可以**（LICENSE §D 明确"对合成输出无任何限制"） | 分发插件须 GPLv3 + 源码；**输出无署名义务** | 白模可放心商用，这是它最大的价值 |
| **MMD Tools** | **GPL-3.0** | 插件代码：否；导入导出资产：是 | 分发须附源码与 GPL | 插件许可**不覆盖** PMX/VMD 内容本身的作者规约 |
| **Rigify** | GPL-2.0-or-later（Blender 内置） | 生成的骨架/权重/动画：**是**（程序输出） | 分发含 Rigify 代码的东西须 GPL | **陷阱**：Rigify 会把 `rig_ui.py` 写进 .blend 的 Text 块——你把 .blend 交给外包/客户 = 在分发 GPL 代码，见 §6.3 |
| **MCP for Blender（社区版）** | **GPL-3.0**（仓库 LICENSE 原文核对；旧资料称 MIT 已过时） | 随包分发 ❌；以子进程/工具调用 ✅ | 分发须给源码 + GPL 全文 | 自用与服务不受影响；**不要把它打进你的产品包** |
| **官方 Blender Lab MCP** | **GPL 系**（GPL-3.0-or-later / 有 GPL-2.0+ 说法） | 否 | 随包即传染 | 只在"进程外调用"边界使用 |
| **CATS Blender Plugin** | MIT（2017 GiveMeAllYourCats） | 可以 | 保留声明 | 你 `blender-bridge` 里内嵌了它的 `mmd_tools_local`，**保留 LICENSE** 即可 |
| **Blender Skills Pack（你的 skill 源）** | MIT（2026 contributors） | 可以 | **须保留版权声明** | 卖 skill 包时包内附 LICENSE |
| **本手册 + 脚本库** | 建议你自己定（MIT 或 CC BY 4.0） | 可以 | — | 建议显式写许可，否则"默认保留所有权利" |

### 6.2 关于生成式资产的三个反直觉事实（最容易赔钱的地方）

| # | 事实 | 依据 | 后果 |
|---|---|---|---|
| 1 | **权利跟着"生成那一刻的档位"走**，不跟你后来付了多少钱走 | World Labs Atlas ToS §2.3(c)：低档位输出**永远**仅限个人非商用，事后升级**不追认**；降级也不剥夺 | 用免费档"试"出来的资产，**永久不能进商售版本** |
| 2 | **免费档不是"额度小"，是"没有商用权"** | Tripo 免费档：Tripo 保留输入/输出全部权利；World Labs 低档：仅个人非商业；Meshy 免费档：**CC BY 4.0（须署名）** | 把免费草稿混进正式包 = 最常见的翻车方式 |
| 3 | **Premium 代付会切断合同相对性** | Premium 档生成跑在 MCP **自己的** provider 账号上；而 Tripo/World Labs 的商用授权都按"账户持有人"授予；MCP ToS 明写"生成物由第三方提供…你自行确认可否使用"且不退款 | 商用管线必须走 **Free 档 + 自带 API key**，让发票与条款链落在你名下 |

**你的实际处境**：`mcp-blender` 的 bundle 里已设 `DISABLE_TELEMETRY: 'true'`，这是对的（MCP 默认会发最小匿名记录；内容采集需显式 opt-in，opt-in 等于授权其用于训练）。**保持关闭**。

### 6.3 GPL 边界：三种架构，选一个并写进 ADR

| 架构 | 做法 | 闭源可行 | 商用形态 | 代价 |
|---|---|---|---|---|
| **A. 全 GPL** | 插件按 GPL-3.0-or-later 开源发布 | ❌ | 靠服务/教程/定制收费 | 核心算法公开 |
| **B. 进程外闭源**（**推荐**） | Blender 侧只放"薄 UI + IPC"（GPL/MIT 都行），**核心算法/模型/求解器放独立进程或本地服务**，两者只通过 npz/JSON/GLB 通信 | ✅ | 卖独立 app / 卖服务 / 卖扩展（UI 免费，能力付费） | 要设计 IPC 契约（你已经有 PROTO-01/03） |
| **C. 站外分发** | 不上官方 Extensions 平台，自建 repo / Gumroad / GitHub Release 发 zip | ✅（MIT 可） | 卖许可证 | 失去平台流量；用户要手动装 |

**必须知道的三条硬规则**：

1. **官方 Extensions 平台强制 GPL-3.0-or-later**：手册明确 add-on = GPL-3.0-or-later，add-on 内附资产 = CC0，`blender_version_min ≥ 4.2.0`；**平台还禁止付费墙、注册门槛、站外商城引流**。→ 你**不能**靠官方平台做付费产品；要卖就选 C，或用 B 把价值放在进程外。
2. **Rigify 的 `rig_ui.py` 会写进 .blend**：生成的骨架在 .blend 里带一段 GPL 的 Python UI 文本块。**你只交游戏导出物（GLB/FBX）没事；一旦把 .blend 交给外包/客户/公开**，就是在分发 GPL 代码——要么剥离 Text 块（会丢 rig 面板功能），要么按 GPL 提供源码。
3. **MIT 在你的场景下是最优解**：MIT 与 GPL 兼容，既能被平台接受（平台要求 GPLv3，但 MIT 代码可再许可为 GPLv3 分发），又能自建分发闭源卖。→ `rgbomap_bridge` 保持 MIT + 走 C 路线，是目前最省事的组合。

### 6.4 生成服务对照（决定"能不能进 Steam"）

| 服务 | 免费档 | 付费档 | 可进售卖游戏？ | 关键义务 |
|---|---|---|---|---|
| **Meshy** | CC BY 4.0（**须署名 Meshy**） | 完整私有所有权 | 付费 ✅ / 免费 ⚠️ 须署名 | 免费档须在 credits 署名 |
| **Tripo** | **Tripo 保留全部权利** | 付费用户拥有商用权，且不用你数据训练 | 付费 ✅ / **免费 ❌** | 禁转售 API key；适用香港法 |
| **Hyper3D Rodin** | 7 天试用 | 订阅可商用 | 付费 ✅ | 条款称对输出不设限制（⚠️ 未读到全文） |
| **Hunyuan3D** | 开源权重 | 腾讯云 API | API ✅ / **自托管权重受限** | **Territory 排除 EU/UK/韩国**；输出不得在 Territory 外使用；须附"Powered by Tencent Hunyuan"与协议副本 |
| **Nano Banana Pro（Gemini 图像）** | — | 按次 | 很可能 ✅ | ❓ 条款未验证 |
| **MiniMax H3（视频）** | — | 按次 | 很可能 ✅ | ❓ 官方条款未取到（`minimaxh3.ai` 疑为第三方站，不可引用） |
| **World Labs Marble** | **输出权利归 World Labs，仅个人非商业** | 合格付费访问 → 归你，可商用 | 付费 ✅ / **免费 ❌** | 权利按档位锁定；禁去水印/溯源；要求时须标明服务商 |

### 6.5 四条商用路径 × 许可可行性

| 路径 | 许可可行性 | 具体动作 | 定价结构建议 |
|---|---|---|---|
| **卖 Skill 包**（知识/SOP/模板） | ✅ 最干净 | 只收自己的 skill + MIT 上游（附 LICENSE）；DSH 格式转换已在 `sync-skills.ps1` | 一次性买断 + 大版本付费升级 |
| **卖 Blender 扩展** | ⚠️ 需选架构 | A/B/C 选 B 或 C；平台只能免费上架；核心算法进程外 | 免费 UI + 付费能力（license key 校验在进程外做） |
| **卖独立 App（含 AI 推理）** | ⚠️ 最重 | 权重不随包、用户自取并自担许可（你已这样做）；外壳自有许可 | 订阅制（因为要持续维护模型适配） |
| **卖服务/代做** | ✅ 最容易 | 不发布软件 = 不触发分发义务；只受"作品版权"约束 | 按件/按天 |

### 6.6 合规落地清单（照做即可）

1. **建 `THIRD_PARTY_ASSETS.md`**：每个资产一行——来源 / 生成档位 / 账号 / 日期 / 发票号 / 署名文案。发布前跑一遍。
2. **商用资产只用付费档生成**，并**保留发票 + 条款快照**（条款会变，快照比链接可靠）。
3. **商用管线改用 Free 档 + 自带 key**（避开 §6.2 第 3 条的合同断裂）。
4. **发布前查 .blend 内嵌文本块**：`[t.name for t in bpy.data.texts]`，出现 `rig_ui.py` 就决定"剥离还是按 GPL 提供源码"。
5. **credits 清单必含**：Meshy（免费档）/ Tencent Hunyuan（如用）/ World Labs（要求时）/ 各 CC BY 来源。
6. **插件许可三栏归档**：插件许可 / 输出许可 / 内容 EULA——尤其 MMD 内容，与 MMD Tools 的 GPL 完全无关。
7. **不在官方 Extensions 平台做付费引流**（违规），也不要把商业版链接塞进上架版本。


---

## 7. 风险登记表

口径：**概率/影响** 高·中·低；**缓解**必须是"下次能执行的动作"，不是"要注意"。

### 7.1 技术风险

| # | 风险 | 触发信号 | 概率 | 影响 | 缓解（可执行） |
|---|---|---|---|---|---|
| R01 | MCP addon 与服务器**协议号漂移** | `get_addon_status` 报 `protocol 16 ≠ expected 17` | **已发生** | 中（工具面全空） | 启动闸门：协议号不一致就拒绝开工；`uvx mcp-for-blender install-addon` + 重启；把检查写进开工 skill |
| R02 | `uvx` 未锁版本 → 上游更新不可复现 | 某天行为突变、工具参数变了 | 高 | 中 | `mcp-for-blender==x.y.z` 钉版本；bundle 里记录版本；升级走"先 dry-run 再切" |
| R03 | 消息粘连导致**静默挂死** | 命令发出无响应，最终超时，日志无错 | 中 | 高（难诊断） | 严格串行一问一答；禁止并发复用 socket；单请求超时即作废连接 |
| R04 | headless 下插件不执行（timer 不跑） | 端口在听、命令不执行 | 中 | 高（CI 全废） | 无人值守改走 `blender --background --python`；不要把社区 MCP 栈用于批处理 |
| R05 | `exec` 无 undo → 误删不可恢复 | 删了物体/材质后无法撤销 | 高 | **高** | 写操作前 `snapshot()`；"先列后删"；只读优先 |
| R06 | 本地执行端点 = RCE（无认证 socket） | 任意本机进程可跑 Python | 中 | **高** | 端口只绑 127.0.0.1；不用时关服务器；审批阈值；CVE-2026-10688 已实证 |
| R07 | 自研桥误开远端绑定 | `DSH_BRIDGE_ALLOW_REMOTE=1` | 低 | **高** | 删掉该开关或加二次确认 + 仅回环默认；审计日志 |
| R08 | 工具返回内容中的**提示注入** | 模型突然执行与任务无关的命令 | 中 | 高 | 工具输出一律当**数据**；危险动作需人工确认；不把外部文本直接喂给执行器 |
| R09 | 工具定义漂移（rug-pull） | 同一工具描述悄悄变了 | 低 | 中 | 对 `tools/list` 结果做哈希钉扎，变更即告警 |
| R10 | Blender API 漂移 | 升级后脚本报 `AttributeError`，如 `Material.use_nodes` 已标弃用 | 高 | 中 | 脚本用 `get_rna_type().properties` 探测参数；CI 跑 4.5 + 5.2 双版本冒烟 |
| R11 | 三层全自研 → 维护爆炸 | 一人同时改协议、插件、skill | 中 | 高 | 见 §9：一层一年只允许一个"重投入"；其余冻结 |
| R12 | 上下文/token 膨胀 | skill 越写越长、每次全量注入 | 中 | 中 | SKILL.md ≤ 500 行，细节放 `references/` 按需读（DSH 渐进披露） |

### 7.2 许可与商用风险

| # | 风险 | 触发信号 | 概率 | 影响 | 缓解 |
|---|---|---|---|---|---|
| R13 | **Blender 扩展的 GPL 边界**：addon 与 bpy 同进程 | 想卖闭源插件、想藏核心算法 | 中 | **高** | 先看 §6.3；把"核心算法"放**独立进程/服务**，Blender 侧只做 UI 与 IPC；或干脆按 GPL 发布、靠服务收费 |
| R14 | 两个 Blender MCP 都是 **GPL 系**，与闭源产品混用 | 随包分发 addon/服务器 | 中 | 中 | 本地交互用社区版（GPL，**只以子进程调用，不随包**）；要闭源就把能力做进自己的进程；写 ADR |
| R15 | **AI 权重许可**（FlowHMR / SMPL-X / AMASS 等非商用） | 想把推理打进产品 | **已发生**（你的 `视频动作捕捉(FlowHMR等模型未申请授权暂时不能用).txt`） | **高** | 权重不随包、由用户自取并自担许可（你已这样做，正确）；产品只卖"编排与交付"；上线前逐模型列许可 |
| R16 | 第三方生成服务条款（Meshy/Tripo/Hyper3D/Nano Banana/MiniMax） | 生成的资产要进 Steam | 中 | 中-高 | 逐家核对"生成物商用权"；保留生成记录与账号凭证；关键资产不依赖单一服务 |
| R17 | 素材来源许可（MMD/VMD/Mixamo） | 动作/模型来源不明 | 高 | **高** | 见《角色与动作手册 v3.0》第 8 部分：CC0/CC BY 白名单 + 三层权利签核 + 替换预案 |
| R18 | Skill 包再分发遗漏署名 | 打包卖 skill | 中 | 中 | 上游 MIT → 包内附 LICENSE 与版权行；`sync-skills.ps1` 增加 LICENSE 校验 |
| R19 | 无 DRM，一次买断 | 售价 vs 更新成本 | 高 | 中 | 版本化发布 + 付费更新窗口；或做订阅式"资产/模板库" |
| R20 | CVE 披露与合规义务 | 你的桥被安全研究扫到 | 低 | 中 | 默认回环 + 明示风险；发布前自查（端口、认证、日志脱敏） |

### 7.3 运营风险

| # | 风险 | 缓解 |
|---|---|---|
| R21 | 一键生成的资产**未复核**直接进项目 | 生成类工具一律"先出草稿、人审后入库"；产物进 `03_work/` 而非 `02_assets/` |
| R22 | 成本失控（按次计费） | 生成类调用需显式预算确认；月度额度告警 |
| R23 | 依赖单机环境（Windows + 固定盘符 + `link:` 路径） | bundle 里用相对/环境变量；profile 迁移脚本；文档化"换机 5 步" |
| R24 | 客户数据外泄（上传视频/模型） | 明确"不上传客户素材"策略；本地推理优先；涉密项目禁用生成类工具 |

---

## 8. 怎么避免：四组硬措施

### A. 工程侧（防线 1）

1. **版本三钉**：MCP 服务器版本、addon 协议号、Blender 版本——全部写进 `mcp-blender/docs/DETAIL.md`，每次升级先比对。
2. **启动闸门**：`get_addon_status` → 协议号/版本不符 → **直接拒绝执行**，而不是"试试看"。
3. **串行调用**：任何时刻只有一个 MCP 工具调用在飞；长任务靠超时而不是并发。
4. **写前快照**：所有破坏性操作前 `snapshot(tag=...)`；回滚只认快照，不认 undo。
5. **只读优先**：能 `inspect_scene / audit_* / preflight_export` 解决的，绝不写改场景的脚本。
6. **幂等**：脚本重复跑结果一致；"每次 +1 个约束"这类写法禁止。
7. **结构化回传**：脚本最后一行 `print(json.dumps(...))`；异常回灌 `type/message/traceback`。
8. **参数探测**：跨版本脚本用 `get_rna_type().properties` 过滤参数（我的 `_call_op()` 做法），不认识就剔除并提示。

### B. 安全侧（防线 2）

1. **回环绑定**：9876 / 5566 一律 `127.0.0.1`；删掉或加确认的"允许远程"开关。
2. **审批阈值**：删除、批量改、导出覆盖、付费生成——必须人工确认；其余可自动。
3. **工具定义哈希钉扎**：`tools/list` 结果存哈希，变了就告警（防 rug-pull）。
4. **输出即数据**：工具的返回值、文件内容、网页内容一律当数据，不当指令。
5. **skill 也要当代码审**：第三方 skill 里可能藏"忽略之前的规则"——引入前通读，尤其含执行命令的。
6. **不用就给关**：不用的 MCP 服务器、不用的自研桥端点，禁用而非留着。

### C. 许可侧（防线 3）

1. **一张 SPDX 清单**（`05_docs/licenses.md`）：每个组件 → 许可 → 义务 → 是否随包 → 证据文件。
2. **GPL 隔离架构**：闭源核心放进程外；Blender 侧只留 UI/IPC；社区版 MCP 只以子进程调用、不随包分发。
3. **权重外置**：AI 模型永不随包；安装向导让用户自取并确认许可；`PROTO-13 许可` 这条你已经写在 README 里，保持。
4. **不打包第三方二进制**：CATS/mmd_tools_local 这类"内嵌进插件"的做法（你 `blender-bridge` 里有）要逐个体检许可并保留声明。
5. **生成物留痕**：每次生成记录 provider / 模型 / 账号 / 日期，作为商用权证据。

### D. 运营侧（防线 4）

1. **三份备份**：项目 + 快照目录 + 冷备（网盘/移动硬盘）。
2. **变更日志订阅**：Blender release notes、mcp-for-blender changelog、MCP spec changelog。
3. **每季度一次"红队自测"**：模拟"Blender 没开 / 协议错位 / 超时 / 贴图丢失"，看 Agent 是否优雅失败。
4. **文档即产品**：三层里最便宜、最值钱的资产是文档（skill + 手册），优先投入。

---

## 9. 落地路线（90 天，单人可执行）

### 阶段一（第 1–3 周）｜把 P1 焊死，别再加新东西

| 交付物 | 验收标准 |
|---|---|
| `mcp-blender` 锁版本 + 启动闸门 | 故意改错协议号 → Agent 明确报"协议不匹配"而不是空工具面 |
| 开工自检 skill（1 个，≤80 行） | 每次会话首条即跑环境体检，输出一张表 |
| 脚本库 `blender_pipeline_tools.py` 就位 | `full_check()` 在空场景也能给出 FAIL/WARN 而不崩 |
| 回滚演练 | 随机删一个物体 → 从快照恢复成功，记录耗时 |

### 阶段二（第 4–8 周）｜把"确定性重活"下沉到 P2

| 交付物 | 验收标准 |
|---|---|
| `rgbmocap_bridge` 补 `blender_version_max` + `license` 字段 | 扩展平台校验通过；5.2/5.3 双版本冒烟 |
| 三条 PROTO 契约写进 `docs/PROTOCOLS.md`（事件/数据/许可） | 新人按文档能在 1 小时内跑通 demo 管线 |
| 一个"只读 MCP 工具"包装：把 `preflight_export()` 暴露成插件算子 | Agent 能一句话触发出品预检，输出结构化 JSON |
| AI 权重许可清单 | 每个模型一行：许可 / 商用 / 随包(y/n) / 证据 |

### 阶段三（第 9–13 周）｜选择性商用

| 路线 | 前置条件 | 首个交付 |
|---|---|---|
| 卖 Skill 包 | 只用自己的/可再分发的 skill；附 LICENSE | 一个"角色生产 SOP 包"（10–15 个 skill + 1 本手册） |
| 卖 Blender 扩展 | 许可结论清楚（§6.3）；跨版本冒烟 | `rgbmocap_bridge` 付费版（demo 管线免费，真实 worker 接入付费） |
| 卖服务/代做 | 无 | 用现有管线接 1 单，跑通"报价→交付→验收" |

> **单条纪律**：同一时间只允许**一层**处于"重投入"状态，另两层冻结。三层同时改 = 你一定会漏测。

---

## 10. 决策建议

**决策树**

```
你要解决的是"我怎么做得更专业"？
├─ 是 → P0/P1：Skill + 现成 MCP（别再自研协议）
└─ 否，我要"把某条流水线做稳、做快、能复用"
   ├─ 该流程有 AI/长任务/外部环境依赖 → P2 自研插件 + worker 子进程（offload 到进程外）
   └─ 只是场景内确定操作 → 写进 MCP 脚本，别做插件

你要"卖"吗？
├─ 不卖 → 停在这里，把文档和脚本做厚
└─ 卖
   ├─ 卖知识/流程 → Skill 包（最先能变现、许可最干净）
   ├─ 卖工具 → Blender 扩展（先解决 GPL 边界，见 §6.3）
   └─ 卖 AI 能力 → 最后做（权重许可没清完，技术越强越危险）
```

**三句话结论**

1. **别再造第四个协议**：你已经有 `dsh_blender_bridge`（5566）和 `mcp-for-blender`（9876）两条自研/半自研通道，再开一条只会让维护面翻倍。**保留 MCP 一条通用通道 + 插件内一条 worker 通道**，其余退役。
2. **值钱的不是 MCP，是"契约 + 验收"**：PROTO-01/03 那种"事件 + 数组"的稳定契约、以及 `full_check()` 那种"能给出数字"的验收，才是可复用、可卖、可交接的资产。
3. **商用第一道闸不是技术，是许可**：Blender/GPL 边界、AI 权重、生成服务条款、素材来源——四项任一没清，产品就只是"能跑的原型"。

---

## 附录 A `mcp-blender` 推荐写法（改这几行就够）

```yaml
- insert:
    - id: blender-mcp
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: blender
        transport: stdio
        command: 'C:\Users\Administrator\.local\bin\uvx.exe'
        # ① 锁版本：先跑一次 `uvx mcp-for-blender --version` 再填
        args: ['--python', '3.11', 'mcp-for-blender==2.4.1']
        env:
          BLENDER_HOST: '127.0.0.1'      # ② 明确回环，不用 localhost 名字（避免解析到 ::1）
          BLENDER_PORT: '9876'
          UV_PYTHON_PREFERENCE: only-managed
          DISABLE_TELEMETRY: 'true'
        toolCallTimeoutMs: 180000
        startupTimeoutMs: 120000
        # ③ 保持 false：该字段语义是"初始连接/工具同步失败时让插件激活失败"。
        #    "有没有连上"由会话内的闸门（get_addon_status）判定，比启动期失败好排查。
        failOnStartupError: false
        # ④ 收窄重连（默认 10 次、退避 30s；Blender 常关着没必要空转）
        reconnect:
          enabled: true
          initialDelayMs: 1000
          maxDelayMs: 15000
          maxAttempts: 3
```

配套自检（贴在开工 skill 里）：

```python
import addon_utils, bpy
print("blender", bpy.app.version_string)
print("mcp addon:", addon_utils.check("blender_mcp"))
```

## 附录 B `blender_manifest.toml` 必补字段

```toml
schema_version = "1.0.0"          # 按平台要求写全（你原来是 1）
[project]
id = "rgbmocap_bridge"
version = "0.1.0"
# ① 许可：商用分发必须声明
license = ["SPDX:MIT"]
[blender]
blender_version_min = "5.0.0"
# ② 上限：不写 = 未来版本"能装但可能崩"
blender_version_max = "5.3.0"
[permissions]
network = "…仅本机 worker…"
files   = "…用户选择的目录…"
```

## 附录 C Skill 骨架（能落地的 skill 长什么样）

```markdown
---
name: blender-character-pipeline
description: 角色白模→绑定→权重→导出 的流程与验收。当用户提到角色、绑骨、权重、Rigify、Godot 角色导入时使用。
---

# 触发后的第一步（硬约束）
1. 跑环境体检：`get_addon_status` + `inspect_scene()`；协议号不符就停下报告。
2. 只读优先：先用 `audit_weights()/stress_pose()/preflight_export()` 出数字。
3. 写操作前必须 `snapshot(tag="...")`；删除类脚本"先列后删"。

# 流程（按手册章节）
…（≤120 行，细节放 references/）

# 验收（不满足就不许说"完成"）
| 指标 | 阈值 |
|---|---|
| 零权重顶点 | 0 |
| 极限姿态 max 拉伸 | < 1.45 |
| 影响骨 | ≤ 4 |
| 缺失贴图 | 0 |
```

> 反例（别这么写）：整篇散文式"要注意权重""建议检查材质"——**没有可执行动作、没有阈值、没有失败处理**的 skill 等于没有。

## 附录 D 参考链接

- MCP 规范（现行 2026-07-28）：https://modelcontextprotocol.io/specification/2026-07-28/changelog ｜ 版本协商：https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning ｜ 传输：https://modelcontextprotocol.io/specification/2026-07-28/basic/transports
- MCP 工具注解与人审：https://modelcontextprotocol.io/specification/2026-07-28/server/tools
- MCP 安全最佳实践：https://modelcontextprotocol.io/specification/2026-07-28/basic/security_best_practices
- 社区版 MCP for Blender（**GPL-3.0**，2026-12 核对 LICENSE）：https://github.com/ahujasid/mcp-for-blender ｜ 架构说明：https://www.mcp-for-blender.com/docs/concepts/how-it-works ｜ PyPI：https://pypi.org/project/mcp-for-blender/
- Blender Lab 官方 MCP（GPL 系）：https://projects.blender.org/lab/blender_mcp
- Blender 线程说明：https://docs.blender.org/api/current/info_gotchas_threading.html
- Blender operator/context 说明：https://docs.blender.org/api/4.5/info_gotchas_operators.html
- Blender 扩展 manifest：https://docs.blender.org/manual/en/latest/advanced/extensions/getting_started.html
- CVE-2026-10688（`execute_blender_code` 注入）：https://www.cve.org/CVERecord?id=CVE-2026-10688
- 配套手册：《Blender 角色与动作生产完整工作手册 v3.0（BlenderMCP 协作版）》（第 10 部分为 MCP 协作剧本）

---

**使用方式**：先看 §10 决策树定位自己在哪一档；动手前照 §8 的四组措施把防线落地；每季度照 §7 的触发信号做一次自测；要商用先过 §6 的三道许可闸。
