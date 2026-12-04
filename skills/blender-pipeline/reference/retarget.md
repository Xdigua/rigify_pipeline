# 动作重定向（retarget）

## 一句话结论

**把 Mixamo 动作自动重定向到 MPFB + Rigify 的 DEF 骨上，出不来能交付的质量。**
肩、髋、腋下必塌 —— 因为 MPFB 的自动权重是按 A-pose 生成的，不是为这套动作生成的。
要 Mixamo 动作，走：T-pose 网格 → 导出 FBX（无骨架）→ Mixamo Auto-Rigger → 下载 With Skin。

MMD（VMD）方向相反，权重是自带的，重定向可行，但必须按下面的流程走。

## Mixamo → Rigify（脚本 `retarget_mixamo.py`，仅供研究/试验）

已解决的工程问题（复用价值高）：

| 问题 | 现象 | 解法 |
|---|---|---|
| rest pose 不同 | 全身沿骨骼轴"扭麻花" | 必须转**增量**：`q_target = (q_src_anim ∘ q_src_rest⁻¹) ∘ q_target_rest`，不能直接照搬绝对朝向 |
| 源骨架 0.01 缩放 | apply scale 后角色飞到 160 m | 不要 `transform_apply`；只取旋转不取根位移 |
| `nla.bake` 不可用 | 恒返回"无可供烘焙" | 自建 action，逐帧写关键帧（slot 必须 bind） |
| 未映射骨冻结 | 耳朵/眼睛/下颌留在原地，脸被撕开 | 未映射 DEF 骨也要打帧：**沿层级找"基名"对得上的祖先**（`ORG-spine.006` → 用 `DEF-spine.006` 的旋转）∘ 自己的静止相对朝向 |
| 帧率 | 45 帧变 11 帧 | **先设场景 fps 再导入**，导入器会按场景 fps 重采样；之后再重采样就砍半 |
| 循环 | 首尾同帧导致卡一帧 | 删掉末帧（与首帧重复的那帧） |

## MMD → Rigify

1. MMD Tools 导入 PMX（Scale **0.08**），确认骨骼朝向与 Rigify 的 `DEF-*` 对应。
2. VMD 只导动作：同时选中 Mesh + Armature（模型根）。
3. 重定向目标控制器**强制 IK**（MMD 底层是 IK；设 FK 必滑步）。
4. Bake Action：**Visual Keying + Clear Constraints + Only Selected** 三项必勾。
5. 烘焙后切 `rp.anim_mode(mode="play")` 验证，再 `rp.audit_actions` 看命名/接缝。

## 验收

- `rp.audit_actions`：命名 snake_case、帧范围符合预期、首尾接缝差 < 阈值。
- `rp.weight_hotspots`（工具箱函数）：跨帧扫边长拉伸，给出最糟顶点坐标与主导顶点组，
  用来定位"该手刷哪里"（注意：极短边会放大倍率，6 mm 边 + 3 cm 位移就是 5×）。
- 导出后在引擎里看：**不要**只看 Blender 视口。
