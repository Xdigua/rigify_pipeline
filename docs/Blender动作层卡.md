# Blender 动作层卡（Mixamo / Rigify / NLA / 导出）

> 配套：[人物创建带骨骼绑定卡](Blender人物创建带骨骼绑定卡.md)（那个人物做完之后，从这张卡开始做动作）。
> 相关技能参考：`blender-skills/local/blender-pipeline/reference/retarget.md`

---

## 0. 先认清三条路

| 路线 | 做法 | 适合 | 风险 |
|---|---|---|---|
| **A. 引擎侧重定向**（推荐） | 导出 T-pose 白模 → Mixamo 上传 → 自动绑骨 → 下载带动画的 FBX | 要一堆 Mixamo 动作、快速出成品 | 角色比例被 Mixamo 归一化 |
| **B. Mixamo 动作 → 自己的骨架** | 导入 Mixamo FBX，按 delta 公式重定向到 VRM/MPFB 骨 | 骨架已经是 VRM 52 骨、必须保留 | 权重是 A-pose 自动权重时，全身会变形（**已确认不可交付**） |
| **C. 自己 K / Rigify 动作库** | 关键帧或 Rigify 自带动作 | 少量定制动作 | 工作量大 |

> **实测结论**：把 Mixamo 动作自动重定向到 MPFB/Rigify 的 DEF 骨，全身变形无法接受
> （权重是按 A-pose 自动算的）。要么走 A，要么先把权重手工刷到位再走 B。

---

## 1. Mixamo 导入五条纪律

| # | 纪律 | 不遵守的后果 |
|---|---|---|
| 1 | **导入前先设好场景 FPS**（`bpy.context.scene.render.fps = 30`） | 帧数被压缩：45 → 22 → 11 → 5 帧 |
| 2 | **不要对 0.01 缩放的源对象 `transform_apply`** | 骨骼飞出去 160 m |
| 3 | 取动作要用 `src.animation_data.action`，**不要按名字猜** | 选中陈旧的同名动作 |
| 4 | 只用旋转做重定向，**不要继承 location/scale** | 位置整体漂移 |
| 5 | 烘焙前确认动作已绑到目标骨架的 action slot | 关键帧写不进去 |

```python
bpy.context.scene.render.fps = 30          # 必须在 import 之前
bpy.ops.import_scene.fbx(filepath=fbx_path)
src = bpy.context.selected_objects[0]
act = src.animation_data.action            # 唯一的可信来源
```

---

## 2. 重定向公式（走 B 路线时）

**核心：传的是"增量"，不是绝对朝向。**

```python
q_target[i] = (q_src_anim[i] @ q_src_rest[i].inverted()) @ q_target_rest[i]
```

```python
# 骨架要求
# 1) src 与 dst 的 rest 四元数都要先抓，且要覆盖**所有** pose bone（不只是要动的）
rest_src  = {pb.name: pb.matrix.to_quaternion() for pb in src.pose.bones}
rest_dst  = {pb.name: pb.matrix.to_quaternion() for pb in dst.pose.bones}

# 2) 每帧只写 rotation_quaternion，写 matrix 会被约束覆盖
for f in range(f_start, f_end + 1):
    scene.frame_set(f)
    for name, q in deltas.items():
        pb = dst.pose.bones.get(name)
        if pb:
            pb.rotation_mode = 'QUATERNION'
            pb.rotation_quaternion = q
            pb.keyframe_insert("rotation_quaternion", frame=f)
```

**两个必须做的补齐**

1. **父骨补齐**：目标骨可能没有对应名字 → 按"基名"向上找（`ORG-spine.006` → `DEF-spine.006`），否则脸部表情骨不跟随；
2. **全部 DEF 骨都要 K**：只 K 手臂会导致其它骨停在 rest，看起来像"半身僵住"。

---

## 3. 烘焙：5.2 没有可用的 nla.bake

```
bpy.ops.nla.bake(...)  →  RuntimeError: 无可供烘焙
```

替代方案：**手动逐帧写关键帧**，并且要先给动作建 slot：

```python
act = bpy.data.actions.new("AN_hero_run")
dst.animation_data_create()
dst.animation_data.action = act
act.slots.new(id_type='OBJECT', name=dst.name)   # 缺这行关键帧会写空
```

---

## 4. 装配：NLA 与"骨架消失"事故

```python
track = dst.animation_data.nla_tracks.new()
strip = track.strips.new("run", int(act.frame_range[0]), act)
strip.name = "AN_hero_run"
track.mute = False            # 别忘了
scene.frame_set(int(strip.frame_start))   # 停在条带外会"看不到动作"
```

**"骨架和动作没有了"的三个真实原因**（都踩过）：

1. 骨架 `hide_viewport = True`（导出后忘了开回来）；
2. NLA track 被 mute；
3. 当前帧在 strip 范围之外。

→ 用 `rp.call(tool="build_rig"   # 绑定态/播放态切换已移除, args_json='{"mode":"play"}')` 一键切到播放态。

---

## 5. 命名与导出

| 项 | 规则 | 例 |
|---|---|---|
| 动作名 | `AN_` 前缀 + snake_case | `AN_hero_run_loop` |
| FPS | Godot 建议统一 **30** | — |
| 导出 | `rp.call(tool="build_rig"   # 导出已移除，用 Blender 自带 File > Export, ...)` 或 `delivery` | — |
| 校验 | GLB 里要有 `animations` 数组且名字对得上 | `['AN_mpfb_run_loop']` |

```json
// 期望（解析 GLB 的 JSON chunk）
{"animations": ["AN_hero_run_loop"], "skins": 1}
```

**隐藏骨架会导致 GLB 没有 skin/animation** —— 导出前先 `anim_mode play`。

---

## 6. 动作体检（`rp.audit_actions`）

| 字段 | 合格 |
|---|---|
| 动作数量 | 与预期一致，无 `Action.001` 这类碎片 |
| 命名 | 全部 snake_case + `AN_` 前缀 |
| 帧范围 | 起始 1，长度与 fps 对得上（30 fps 的 1 秒 = 30 帧） |
| 根骨 | 有位移就不要有意外旋转；循环动作首尾帧一致 |
| 曲线 | 无全 0 曲线、无 NaN |

---

## 7. 报错对照

| 现象 | 原因 | 处理 |
|---|---|---|
| 帧数比预期少（45→22→11→5） | import 前没设 fps | 先设 `scene.render.fps=30` 再 import |
| 角色飞到天上 / 飞出 160 m | 对 0.01 缩放源做了 transform_apply | 不要 apply，或用 delta 公式 |
| `无可供烘焙` | Blender 5.2 `nla.bake` 不可用 | 手动逐帧 K 帧 |
| 关键帧写了但没动画 | action 没有 slot | `act.slots.new(id_type='OBJECT', ...)` |
| 摆姿势设 matrix 无效 | DEF 骨有 COPY_TRANSFORMS 约束 | 只操作控制骨，或改 `matrix_basis` |
| 导出后没有动画 | 骨架隐藏 / NLA mute / 帧在条带外 | `anim_mode play` + 检查 mute |
| 全身变形 | 自动重定向到 A-pose 自动权重骨架 | 走相机路线 A，或先刷权重 |

---

## 8. 一句话流程

```
设 fps 30 → import → 取 animation_data.action → 抓两套 rest → 逐帧写 delta 旋转
→ 建 slot 写关键帧 → NLA 装条带（不 mute）→ anim_mode play
→ audit_actions 体检 → 导出 GLB → 解析 JSON 确认 animations 名字
```
