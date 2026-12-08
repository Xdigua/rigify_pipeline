# 更新记录

## 1.20.10

### 移除
- **动作功能整体移除**：动作面板、世界空间烘焙（retarget_bake）、重定向体检（retarget_check）、
  动作体检（audit_actions）、动作热点（mark_hotspots）全部删除

### 新增
- **手型**：`rp.finger_pose`（抓握 / 展开），按链分组 + 自动找弯曲轴 + 按关节分级
- **服装/头发贴合**：`rp.fit_garment`（权重迁移 + 同骨架绑定，可选收缩包裹）
- **表情**：`rp.face_keys` / `rp.face_pose`（眨眼 / 张嘴 / 微笑 形态键 + 参数控制）
- **原生刚体摆动**：`rp.physics_native` / `rp.physics_native_clear`（头发、裙摆，不依赖 MMD）
- **权重工具**：`rp.smooth_hand_weights`（区域权重平滑）、`rp.merge_pad_weights`（合并补位骨）、
  `rp.prune_weights`（清远距离权重）
- **骨架工具**：`rp.control_visible`（显示/隐藏手柄，按骨骼集合）、`rp.rig_unmute`（解冻控制层）
- **资产库**：`rp.asset_list` / `rp.asset_import` / `rp.asset_import_all`（272 对象包实测一次导入 247 网格）
- **给模型建骨架**：`rp.rig_from_mesh`（MPFB 可用则走标准骨，否则"标准人体模板 + 包围盒缩放"）

### 修复
- 重量级：绑定动作后模型变形（胯 10.5× → 2.87×，见 docs/功能边界说明.md）
- 手指姿态严重形变（旧版所有手指骨绕本地 Z 转 62°）
- 多骨架场景"切 IK/FK 切错骨架"、重复建骨架导致双修改器
- 界面：面板去序号、权重面板只留权重、终检并入骨架
