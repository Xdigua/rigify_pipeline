# Blender 资产验收卡（结构 / Blender 侧 / 运行时）

> 配套：[人物创建带骨骼绑定卡](Blender人物创建带骨骼绑定卡.md)、[动作层卡](Blender动作层卡.md)。
> 原则：**"算子返回 FINISHED" 不等于合格**，只认数字和运行结果。

---

## 0. 三档验收，逐档过

| 档 | 查什么 | 工具 | 不合格后果 |
|---|---|---|---|
| **① 结构** | 文件里有没有该有的东西 | 解析 GLB/VRM 的 JSON chunk | 引擎里"看不到/没动画" |
| **② Blender 侧** | 终检、权重、动作命名 | `rp.preflight` / `audit_weights` / `audit_actions` | 导入报错、变形 |
| **③ 运行时** | 真加载、真驱动、姿态对不对 | three.js 验收页 | 到用户手里才发现坏了 |

**三档全绿才算交付。**

---

## 1. ① 结构验收（不用开 Blender）

```powershell
& 'D:\Blender 5.2\5.2\python\bin\python.exe' -c @"
import json, struct, pathlib
p = pathlib.Path(r'<你的文件>.vrm')
d = p.read_bytes(); clen = struct.unpack('<I', d[12:16])[0]
g = json.loads(d[20:20+clen].decode('utf-8'))
print('KB:', round(len(d)/1024,1))
print('extensionsUsed:', g.get('extensionsUsed'))
v = g['extensions'].get('VRMC_vrm') or {}
print('humanBones:', len(v.get('humanoid',{}).get('humanBones',{})))
print('meta.name:', v.get('meta',{}).get('name'))
sb = g['extensions'].get('VRMC_springBone') or {}
print('springs:', len(sb.get('springs',[])), 'joints:', sum(len(s.get('joints',[])) for s in sb.get('springs',[])))
print('meshes:', [m.get('name') for m in g.get('meshes',[])], 'skins:', len(g.get('skins',[])))
print('animations:', [a.get('name') for a in g.get('animations',[])])
"@
```

**期望值（本次实测）**

| 字段 | 期望 |
|---|---|
| `humanBones` | 52（含 30 手指）；带配件不变 |
| `extensionsUsed` | `['VRMC_vrm']`，带弹簧时加 `['VRMC_springBone']` |
| `meta.name` | 不是 `undefined` |
| `skins` | 1（**0 就是骨架被隐藏了**） |
| `animations` | 名字是 `AN_*` snake_case；空数组说明动作没导进去 |
| 体积 | 917 KB（无配件）/ 956 KB（带配件） |

---

## 2. ② Blender 侧验收

```python
rp.call(tool="preflight")        # 导出前终检：fails 必须 = 0
rp.call(tool="audit_weights")    # 零权重 0、影响骨>4 为 0
rp.call(tool="audit_actions")    # 动作命名/帧范围/碎片
rp.call(tool="inspect_scene")    # 尺寸、骨数、材质、贴图
```

| 检查 | 合格线 |
|---|---|
| 终检 fails | **0**（warns 可以留，但要看懂） |
| 零权重顶点 | 0 |
| 影响骨 > 4 的顶点 | 0（引擎会截断到 4） |
| T-pose | 臂展/身高 0.95–1.10，腕 z ≈ 肩 z |
| 非均匀缩放 | 骨架 1,1,1 |
| 缺失贴图 | 0（否则 `pack_and_clean`） |

---

## 3. ③ 运行时验收（three.js，15 项断言）

```powershell
cd E:\DH_Plugin\tools\vrm-viewer
Copy-Item <你的文件>.vrm .\hero_v1.0.vrm -Force      # 文件名要改，页面写死了
python -m http.server 8777 --bind 127.0.0.1           # 必须 http，file:// 会被 CORS 挡
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --headless=new `
  --enable-unsafe-swiftshader --use-gl=angle --use-angle=swiftshader `
  --hide-scrollbars --window-size=1520,900 --virtual-time-budget=30000 `
  --screenshot=report.png http://127.0.0.1:8777/index.html
```

**断言清单与实测值**

| # | 断言 | 判据 | 实测 |
|---|---|---|---|
| 1 | VRM 版本 | `specVersion` 存在 | 1 |
| 2 | 标题/作者 | 非 undefined | `MPFB T-pose Human (52 bones)` / `DH_Plugin` |
| 3 | 许可画像 | 5 个字段可读 | everyone / personalProfit / allowModification / unnecessary / true |
| 4 | humanBones | ≥ 52 | 52 |
| 5 | 必需骨缺失 | 无 | 无 |
| 6 | 手指骨 | 30 | 30 |
| 7 | 左肩→左手 | Δy < 0.02 且 Δx > 0.35 | Δy 0.000 / Δx 0.481 |
| 8 | 右肩→右手 | 同上 | Δy 0.000 / Δx 0.481 |
| 9 | 身高 | 1.5–1.9 | 1.669 |
| 10 | 蒙皮网格 | ≥ 1 | 3（人 + 裙 + 发） |
| 11 | 三角面 | 记录用 | 27,158 |
| 12 | 材质 | ≥ 1 | 1 |
| 13 | 表情 | 18（VRM 预置） | 18，每 1.6 s 轮换 |
| 14 | SpringBone 关节 | > 0（带配件时） | 22（three-vrm 口径）/ 文件里 33 |
| 15 | SpringBone 链 | > 0 | 7 条 |

---

## 4. 判定标准

| 结果 | 怎么处理 |
|---|---|
| **FAIL（红色）** | 必须修完再交付，不接受"下次再说" |
| **WARN（黄色）** | 记录原因（例：无头发所以 0 弹簧骨），可以交付 |
| 断言全 PASS 但看起来不对 | 以**截图**为准，说明断言不够，补断言 |

**特别提醒**：这几类问题**不会报错**，只有运行时才看得见——

- `meta.name` 变成字符串 `"undefined"`
- 拇指段名写错 → humanBones 静默少 30 条
- 骨架隐藏 → 文件里没有 skin / animation
- 自动映射漏骨 → 表面 FINISHED

---

## 5. 留档模板

```markdown
# 验收记录 · <资产名>

- 时间 / 文件 / 体积
- 结论：全部通过（N 项） / N 项不合格

| 检查 | 结果 | 判定 |
|---|---|---|
| …（照第 1、3 节的表填） | | |

## 本次发现并修掉的问题
1. …

## 已知未覆盖
- …
```

现成样例：`docs/checks/20261204_vrm_acceptance.md`

---

## 6. 验收自己的坑

| 现象 | 原因 | 处理 |
|---|---|---|
| 页面全黑 | 无 GPU 环境的 WebGL | 加 `--enable-unsafe-swiftshader` |
| 一直 `加载中…` | 用了 `file://` | 起 `http.server` |
| `VRMUtils.combineSkeletons is not a function` | three-vrm 版本差异 | 全部改可选调用 `VRMUtils.x?.(scene)` |
| 高度测出来 1.989 m | 有网格跑到脚底下了 | 先查各网格 bbox，不要只信整体 |
| 截图里没有面板文字 | 虚拟时间不够 | `--virtual-time-budget` 加到 30000 |

---

## 7. 30 秒快速复核（改完模型就跑这个）

```python
rp.call(tool="preflight")        # fails=0？
rp.call(tool="audit_actions")    # 动作名还对？
# 然后：起 http 服务 → 无头截图 → 看右侧是不是"全部通过"
```
