# VRM 验收记录 · hero52_v1.0

- 时间：2026-12-04 10:53
- 资产：`_build/out/vrm/hero52_v1.0.vrm`（917 KB）
- 来源：MPFB2 2.0.18 人体 → T-pose → 22 身体骨 + 30 手指骨
- 验收工具：three.js 0.160 + @pixiv/three-vrm 3.0（`tools/vrm-viewer/index.html`）
- 结论：**全部通过（14 项）**

## 逐项结果

| 检查 | 结果 | 判定 |
|---|---|---|
| VRM 版本 | `specVersion 1` | PASS |
| 标题 / 作者 | `MPFB T-pose Human (52 bones)` / `DH_Plugin` | PASS |
| 许可画像 | 头像 everyone · 商用 personalProfit · 修改 allowModification · 署名 unnecessary · 再分发 true | PASS |
| humanBones 数量 | **52 根** | PASS |
| 必需骨缺失 | 无 | PASS |
| 手指骨 | 30 根 | PASS |
| left 肩→手 | Δy = 0.000 m，Δx = 0.481 m | PASS（手臂水平） |
| right 肩→手 | Δy = 0.000 m，Δx = 0.481 m | PASS（手臂水平） |
| 身高 | 1.666 m | PASS |
| 蒙皮网格 | 1 个 | PASS |
| 三角面 | 26,756 | — |
| 材质数量 | 1 | PASS |
| 表情 | 18 个（VRM 预置） | PASS |
| SpringBone 关节 | 0 个 | WARN（裸人体无发/裙链，符合预期） |

## 复现

```powershell
cd E:\DH_Plugin\tools\vrm-viewer
Copy-Item E:\DH_Plugin\_build\out\vrm\hero52_v1.0.vrm .\ -Force
python -m http.server 8777 --bind 127.0.0.1
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --headless=new `
  --enable-unsafe-swiftshader --use-gl=angle --use-angle=swiftshader `
  --window-size=1520,900 --virtual-time-budget=25000 `
  --screenshot=report.png http://127.0.0.1:8777/index.html
```

---

# 第二轮：加裙子 + 头发 + SpringBone（hero_v1.0.vrm）

- 资产：`_build/vrm-viewer/hero_v1.0.vrm`（约 951 KB）
- 骨架：52 骨 → **85 骨**（+8 条裙链 ×3 + 3 条发链 ×3）
- 网格：3 个（Human 13,380 / Skirt 216 / Hair 24 顶点）
- 结论：**全部通过（15 项）**

| 检查 | 结果 | 判定 |
|---|---|---|
| humanBones | 52（手指 30） | PASS |
| T-pose | 左右肩→手 Δy = 0.000 m，Δx = 0.481 m | PASS |
| 身高 | 1.669 m | PASS |
| 蒙皮网格 | 3 个 | PASS |
| 三角面 | 27,158 | — |
| 表情 | 18 个，页面每 1.6 s 轮换一次（截图时显示 `aa`） | PASS |
| **SpringBone** | **7 条链 / 21 个关节**，`VRMC_springBone` 扩展存在 | PASS |

## 这一轮踩到的两个坑

1. **`assign_spring_bone1_automatically` 对我们的链返回 FINISHED 但 `springs = 0`**。
   自动分配依赖它自己的启发式（骨骼命名/父子形态），自建链不吃这一套。
   改为**手动建 spring**：`ext.spring_bone1.springs.add()` → 每条链一个 spring，逐 joint 写
   `node.bone_name / stiffness / gravity_power / drag_force / hit_radius`。
2. **骨链用 `use_connect=True` 会被吸附到父骨 tail**，脚本算好的坐标作废（发片直接跑到脚下，
   导出的整体高度变成 1.989 m）。统一改成 `use_connect=False`，坐标以自己算的为准。

另外裙子一开始用 4 条链 + 单链硬权重，模拟时裙面会被撕成几片；
改成 **8 条链 + 相邻两链线性混合权重**后明显好转（本 demo 仍是"验证弹簧骨"用途，
不是可直接投产的裙子：缺少碰撞体、布料拓扑和分层权重）。


## 这次验收发现并修掉的问题

1. **VRM meta 标题字段是 `vrm_name`**（不是 `name`）——写 `name` 只改了 PropertyGroup 自己的名字，
   导出后文件里 `meta.name` 变成字符串 `"undefined"`。已改并验证标题正确出现。
2. **`credit_notation` 的合法值是 `required` / `unnecessary`**，不是 `notRequired`；
   写错会抛 `TypeError`，导致后续 `allow_redistribution` 一起没生效。已改。
3. **`VRMUtils.combineSkeletons` 在 three-vrm 3.0 里不存在**（页面报 `is not a function`）。
   改成全部可选调用 `VRMUtils.xxx?.(scene)`。

## 已知未覆盖

- SpringBone 无内容（需要有头发/裙摆才能验证弹簧骨）；
- 未测试表情驱动（18 个表情可用，但没有做逐帧表情动画验证）；
- 未在 Unity/UniVRM、VSeeFace、VRChat 里加载——如需要，我可以补一份 UniVRM 导入清单。
