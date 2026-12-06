# T-pose 人体底模（tpose）

> 目标：**静止姿态就是 T-pose** 的网格（不是"当前摆成 T"）。MPFB 生成的原始人体是 A-pose。

## 一条命令

```bash
python scripts/make_human_tpose.py --name TposeHuman \
    --export E:/out/tpose_human.fbx --record E:/out/tpose_report.json
```

脚本内部四步：`mpfb.create_human` → `mpfb.add_standard_rig`（137 骨）→ 摆臂成 ±X → `mpfb.apply_pose`。

## 验收断言（不满足就是没做成）

| 断言 | 阈值 | 正常值 |
|---|---|---|
| 腕 z ≈ 肩 z | < 0.01 m | 1.320 / 1.320 |
| 臂展 ÷ 身高 | 0.95 – 1.10 | 1.675 ÷ 1.694 = 0.989 |
| 残留姿态骨 | 0 根 | 0 |
| 形态键 | 0（apply_pose 会烘掉） | 0 |
| 身高 | 1.5 – 1.9 m | 1.694 |

## 五个坑

1. `apply_pose` 的 poll **只认 armature 为 active**；active=mesh → `context is incorrect`。
2. `apply_pose` 会**烘掉全部形态键**（11→0）。要表情就先 `rp.snapshot`。
3. 必须**先摆臂再 apply**，否则烘进去的还是 A-pose。
4. 标准骨架手臂链是 `upperarm01/upperarm02/lowerarm01/lowerarm02/wrist`，**没有 `hand`**。
5. 摆臂要用矩阵绕骨头旋转（`pb.matrix = T(head) @ R @ T(-head) @ pb.matrix`），
   改 `rotation_quaternion` 需要自己换算 roll，Rigify 骨朝向不一，容易退化成"扭一下"。
