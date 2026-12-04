# 新对话冷启动卡（30 秒进入可开工状态）

> 场景：**刚开一个新对话**，里面没有任何上下文。这张卡负责把四件事确认完，然后立刻能干活。
> 配套：[人物创建带骨骼绑定卡](Blender人物创建带骨骼绑定卡.md) · [动作层卡](Blender动作层卡.md) · [资产验收卡](Blender资产验收卡.md)

---

## 0. 四件事，缺一件就别开工

| # | 要确认 | 怎么确认 | 失败怎么办 |
|---|---|---|---|
| 1 | **Blender 开着 + MCP 在跑** | 9876 端口在监听 | 开 Blender → 启用 MCP for Blender 插件 |
| 2 | **插件就绪** | `rp.call(tool="inspect_scene")` 能返回 | `偏好设置 → 扩展` 勾 Rigify Pipeline Toolkit |
| 3 | **技能可用** | 技能列表里有 `blender-pipeline` | 用 `@C:\Users\Administrator\.dsh\skills\blender-pipeline\SKILL.md` 直接喂 |
| 4 | **目标与参数清楚** | 要做什么、资产名、导出到哪 | 缺就**先问**，不要猜 |

---

## 1. 开场白（复制即用，最短版）

```
新对话冷启动：先确认 Blender MCP（9876）能通、rigify_pipeline 插件在位，
然后 @C:\Users\Administrator\.dsh\skills\blender-pipeline\SKILL.md 读手册。
确认完再问我这次做什么，不要先动手。
```

## 2. 开场白（带任务版）

```
用 blender-pipeline 技能，先做冷启动自检（MCP / 插件 / 技能三项），
自检通过后执行：{{任务一句话}}
资产名 {{资产名}}，导出到 {{导出目录}}，不使用自动导入 Godot。
```

---

## 3. 自检的两个命令

**① 端口（PowerShell，不用开 Blender 界面）**

```powershell
if (Get-NetTCPConnection -LocalPort 9876 -State Listen -ErrorAction SilentlyContinue) {
  "MCP OK"
} else { "MCP 未监听：开 Blender 并启用 MCP 插件" }
```

**② 插件 + 场景（AI 侧调用）**

```python
rp.call(tool="inspect_scene")     # 能返回 = 插件在
rp.call(tool="preflight")          # 能返回 = 终检可用（顺便看有没有明显问题）
```

健康输出的形状（**注意骨数是嵌在 `armatures` 里的，不是顶层字段**）：

```json
{
  "tool_version": "3.0",
  "blender": "5.2.3 LTS",
  "file": "E:\\proj\\hero.blend",
  "fps": 30, "frames": [1, 250], "engine": "BLENDER_EEVEE", "unit_scale": 1.0,
  "objects": {
    "Human": {"type": "MESH", "verts": 13380, "tris": 26756, "vgroups": 52,
              "armature": "VRM_Rig", "materials": ["base"], "shape_keys": 0, "scale": [1,1,1]}
  },
  "armatures": {
    "VRM_Rig": {"bones": 52, "deform_bones": 52, "nonuniform_scale": false, "collections": []}
  },
  "actions": {}, "images": {}, "warnings": []
}
```

读的时候按这个路径取：网格顶点数 `objects.<名>.verts`、骨架骨数 `armatures.<名>.bones`。
`warnings` 非空要念出来（例：网格存在非均匀缩放）。

---

## 4. 冷启动故障对照（三条占九成）

| 现象 | 原因 | 处理 |
|---|---|---|
| `Communication error with Blender` / 超时 | Blender 没开，或 MCP 插件没启动 | 开 Blender → 侧栏 MCP 面板 → Start Server |
| `rp.call` 报 `unknown tool` 或算子不存在 | 插件没启用 / 版本旧 | 扩展面板启用；或重跑 `python tools/blender_pipeline/install_addon.py` |
| AI 完全没提技能 | 技能描述没命中 | 直接 `@` SKILL.md；或明说"用 blender-pipeline 技能" |
| 场景是空的 | 新文件 | 正常，说清要建什么即可 |

---

## 5. 我该用哪张卡？（路由）

| 我想… | 用哪张 | 一句话判据 |
|---|---|---|
| 从零做一具带骨骼的角色 | 人物创建带骨骼绑定卡 | 出来是 52 骨 VRM 人形骨 |
| **绑完骨没法摆姿势 / 想要 IK 手柄** | **控制器层**（见人物卡 7.5 节 + `reference/vrm.md`） | `rp.build_rig` → 80 骨 = 52 + 28 |
| 给已有角色套动作 | 动作层卡 | GLB 里 `animations` 有 `AN_*` |
| 改完东西，确认没坏 | 资产验收卡 | 三档全过（结构 / Blender / three.js 15 项） |
| 连不上 / 报错 / 不知道从哪下手 | **本卡** | — |

> 控制器层的三件事：**IK 手脚**（拖位置）、**每指弯曲 + 张合**（转角度）、**IK/FK 开关**（改 `ik_fk` 属性）。
> 提示词坞里有独立一张「控制器层：IK/FK + 手指弯曲/张合」，也可以直接点它。

---

## 6. 30 秒脚本（想自动化就这么写）

```python
import bpy, json
checks = {}
checks["addon"] = hasattr(bpy.ops.rp, "call")

arm = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)
mesh = next((o for o in bpy.data.objects if o.type == 'MESH'), None)
checks["armature"] = arm.name if arm else None
checks["mesh"] = mesh.name if mesh else None
checks["bones"] = len(arm.data.bones) if arm else 0
checks["scene_objects"] = len(bpy.data.objects)
print("COLD_START", json.dumps(checks, ensure_ascii=False))
```

期望：`addon: true`，其余按你当前场景实际值。

---

## 7. 冷启动完成后，第一句话应该长这样

> "自检 OK（MCP 通 / 插件 22 算子 / 技能已读）。当前场景：Human 13,380 顶点 + VRM_Rig 52 骨。
> 现在按人物卡执行：…"

**不要**冷启动完直接闷头跑——先报现状，让人能在半路叫停。

---

## 8. 一个真实空场景的自检长什么样

刚开 Blender、什么都没建时：

```json
COLD_START {"addon": true, "armature": null, "mesh": null, "bones": 0, "scene_objects": 2}
```

`addon: true` = 插件在位；`scene_objects: 2` 是默认的 Camera + Light。
**空场景不是故障**，说清要建什么就行。
