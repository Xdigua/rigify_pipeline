# 算子与工具清单（自动生成，勿手改）

生成命令：`python tools/blender_pipeline/gen_operators_md.py`
源：`blender_addon/rigify_pipeline/ops/dispatch.py` 的 TOOLS 白名单 + 各算子类。

## 一、MCP / AI 调用口：`rp.call`

```python
bpy.ops.rp.call(tool="preflight", args_json="{}")
result = json.loads(bpy.context.scene["rp_last_json"])["result"]
```

## 二、工具白名单（tool → 算子 → 允许参数）

| tool | 算子 idname | 中文名 | 允许参数 | 读/写 |
|---|---|---|---|---|
| `add_jiggle_bones` | `rp.add_jiggle_bones` | 加软组织抖动（胸/臀） | parts, weight, spring, mesh_name, armature_name | 写 |
| `add_physics_mmd` | `rp.add_physics_mmd` | 加刚体（MMD 物理） | preset, rigid_type, shape, size, mass, friction, bounce, linear_damping, angular_damping, group, add_joints, armature_name, collection, clear_existing, bind_bones, anchor_root, joint_stiffness, joint_taper, joint_limit_deg, feel | 写 |
| `align_ground` | `rp.align_ground` | 贴地对齐 | — | 写 |
| `asset_import` | `rp.asset_import` | 导入选中对象 | — | 写 |
| `asset_import_all` | `rp.asset_import_all` | 全部导入 | — | 写 |
| `asset_list` | `rp.asset_list` | 列出对象 | blend_path | 读 |
| `asset_objects` | `rp.asset_objects` | 列出资产对象 | blend_path | 读 |
| `audit_actions` | `rp.audit_actions` | 动作清单体检 | — | 读 |
| `audit_weights` | `rp.audit_weights` | 权重体检 | — | 读 |
| `bind_rig` | `rp.bind_rig` | 绑定到模型 | mesh_name, auto_weight | 写 |
| `build_ik_rig` | `rp.build_ik_rig` | 建 IK 控制骨架 | armature_name, foot_ik, hand_ik, spine_controls, widgets, clear | 写 |
| `build_rig` | `rp.build_rig` | 一键建控制骨架 | tier, fingers, jiggle, physics, custom, gap, clear, force | 写 |
| `bulge_center` | `rp.bulge_center` | 定中心 | side | 写 |
| `bulge_refresh` | `rp.bulge_refresh` | 按中心刷新 | region, side | 写 |
| `bulge_snap` | `rp.bulge_snap` | 吸附到骨 | side | 写 |
| `bulge_template_delete` | `rp.bulge_template_delete` | 删除塑形模板 | name | 写 |
| `bulge_template_load` | `rp.bulge_template_load` | 应用塑形模板 | name, scale | 写 |
| `bulge_template_save` | `rp.bulge_template_save` | 存塑形模板 | name | 写 |
| `chain_weights` | `rp.chain_weights` | 刷骨链权重 | mesh_name, armature_name, prefix, radius, falloff, replace, max_influences, parent_share, filter_mode, group_name, normal_mode, normal_threshold, smooth, smooth_factor, mirror | 写 |
| `check_deform` | `rp.check_deform` | 形变体检（一个入口） | mode, step, top | 读 |
| `clean_white_model` | `rp.clean_white_model` | 一键白模清理 | bake_shape_keys, keep_eye_parts | 写 |
| `control_visible` | `rp.control_visible` | 显示/隐藏控制手柄 | mode, xray, set_xray | 写 |
| `doctor` | `rp.doctor` | 体检（缺什么、怎么补） | — | 读 |
| `face_keys` | `rp.face_keys` | 建表情键 | mesh_name, blink_strength, mouth_drop, smile_lift | 写 |
| `face_mirror` | `rp.face_mirror` | 左 → 右 同步 | — | 写 |
| `face_pose` | `rp.face_pose` | 表情姿态 | blink, mouth, smile, keyframe | 写 |
| `face_reset` | `rp.face_reset` | 面部全部回到 0.5 | — | 写 |
| `finger_corrective` | `rp.finger_corrective` | 手指校正形变（建键） | mesh_name, inflate, families | 写 |
| `finger_pose` | `rp.finger_pose` | 手指姿态 | mode, keyframe, target, in_place, armature_name | 写 |
| `fit_garment` | `rp.fit_garment` | 服装/头发贴合 | offset | 写 |
| `focus_bones` | `rp.focus_bones` | 只显示控制骨 / 变形骨 | show, armature_name | 写 |
| `ik_switch` | `rp.ik_switch` | IK/FK 开关 | limb, side, on | 写 |
| `init_project` | `rp.init_project` | 初始化动作工程（四段目录 + LFS） | root, dry_run | 写 |
| `inspect_scene` | `rp.inspect_scene` | 场景体检 | — | 读 |
| `limb_bulge` | `rp.limb_bulge` | 膨胀/紧缩修改器 | mesh_name, region, focus, amount, roundness, smooth_iter, smooth_factor, use_center, band, side, mode | 写 |
| `limb_corrective` | `rp.limb_corrective` | 肩/肘/膝校正形变（建键） | mesh_name, inflate | 写 |
| `make_bone_chain` | `rp.make_bone_chain` | 建骨链（头发/裙摆） | segments, length_factor, direction, custom_vec, prefix, add_physics, mass, angular_damping, size, group, clear_physics, joint_stiffness, joint_taper, mirror, armature_name | 写 |
| `make_mmd_model` | `rp.make_mmd_model` | 转 MMD 标准骨 | armature_name | 写 |
| `make_vrm_human` | `rp.make_vrm_human` | 生成人体 | mode, source, gender, muscle, weight, height, age, race, cupsize, muscle_torso, muscle_arm, muscle_leg, butt, bust, asset_path, asset_object, pose, bones65 | 写 |
| `mark_hotspots` | `rp.mark_hotspots` | 标出权重热点 | action, csv_path, mesh_name | 写 |
| `merge_pad_weights` | `rp.merge_pad_weights` | 合并补位骨权重 | mesh_name, dry_run | 写 |
| `model_sources` | `rp.model_sources` | 列出模型来源 | — | 读 |
| `pack_and_clean` | `rp.pack_and_clean` | 打包贴图并清理 | — | 写 |
| `physics_audit` | `rp.physics_audit` | 物理自检 | armature_name | 读 |
| `physics_auto` | `rp.physics_auto` | 一键上刚体 | preset, group_by_part, joints, size, mass, friction, bounce, rigid_type, shape, auto_size, group, joint_stiffness, joint_taper, joint_limit_deg | 写 |
| `physics_display` | `rp.physics_display` | 刚体批量显示 | mode, wire, in_front | 写 |
| `physics_merge_roots` | `rp.physics_merge_roots` | 合并 MMD 根 | — | 写 |
| `physics_native` | `rp.physics_native` | 原生刚体摆动 | stiffness, damping, mass, size, clear_first | 写 |
| `physics_native_clear` | `rp.physics_native_clear` | 清除原生刚体 | — | 写 |
| `physics_preview` | `rp.physics_preview` | 物理预览 | mode, frames | 写 |
| `pose_check` | `rp.pose_check` | 姿态形状检查 | — | 读 |
| `pose_toggle` | `rp.pose_toggle` | A/T 一键切换 | — | 写 |
| `prebend_reset` | `rp.prebend_reset` | 还原预弯 | — | 写 |
| `preflight` | `rp.preflight` | 终检 | refresh | 读 |
| `preset_delete` | `rp.preset_delete` | 删除体型预设 | name | 写 |
| `preset_load` | `rp.preset_load` | 载入体型预设 | name | 写 |
| `preset_save` | `rp.preset_save` | 保存体型预设 | name | 写 |
| `prune_weights` | `rp.prune_weights` | 清远距离权重 | mesh_name, bone_ratio, height_ratio, dry_run | 写 |
| `quick_fix_weights` | `rp.quick_fix_weights` | 一键修权重（11 步链） | — | 写 |
| `retarget_bake` | `rp.retarget_bake` | 世界空间重定向烘焙 | source_rig, use_source_range, frame_start, frame_end | 写 |
| `retarget_check` | `rp.retarget_check` | 重定向体检 | — | 读 |
| `rig_audit_standard` | `rp.rig_audit_standard` | 骨架一致性检查 | armature_name | 读 |
| `rig_fix_standard` | `rp.rig_fix_standard` | 补齐到 65 骨 | rename | 写 |
| `rig_from_mesh` | `rp.rig_from_mesh` | 给模型建骨架 | mesh_name, bones65 | 写 |
| `rig_mode_switch` | `rp.rig_mode_switch` | IK/FK 切换 | mode, build_missing | 写 |
| `rig_normalize` | `rp.rig_normalize` | 归正骨架 | — | 写 |
| `rig_pose` | `rp.rig_pose` | 切换 A/T Pose | pose | 写 |
| `rig_prebend` | `rp.rig_prebend` | 预弯并烘焙 | knee_deg, elbow_deg, bake | 写 |
| `rig_rigify_layer` | `rp.rig_rigify_layer` | 接 Rigify 控件层 | keep_original, rebind, fingers | 写 |
| `rig_twist` | `rp.rig_twist` | 加扭转骨 | influence, split | 写 |
| `rig_unmute` | `rp.rig_unmute` | 解冻控制层 | armature_name | 写 |
| `smooth_hand_weights` | `rp.smooth_hand_weights` | 手部权重平滑 | mesh_name, iterations, factor, reach, dry_run, bones | 写 |
| `split_materials` | `rp.split_materials` | 按区域拆材质（face/body/hand） | mesh_name, head_z, hand_x | 写 |
| `stress_pose` | `rp.stress_pose` | 极限姿态压力测试 | — | 读 |
| `update_finger_corrective` | `rp.update_finger_corrective` | 按姿势写校正值 | mesh_name, strength, max_angle | 写 |
| `weight_hotspots` | `rp.weight_hotspots` | 形变热点定位 | step, top | 读 |
| `weight_step` | `rp.weight_step` | 权重单步 | step, mesh_name, dry_run | 写 |
| `workflow_run` | `rp.workflow_run` | 一键流程 | fill_65, prebend, twist, ik, foot_ik, hand_ik, target | 写 |

## 三、全部算子

| 算子 | 中文名 | 说明 |
|---|---|---|
| `rp.add_jiggle_bones` | 加软组织抖动（胸/臀） | 建 JIGL_ 抖动骨并把胸/臀区域 55% 权重分给它；有 VRM 插件时自动挂 SpringBone |
| `rp.add_physics_mmd` | 加刚体（MMD 物理） | 给骨挂 MMD 刚体：自动补 MMD 模型根；预设=身体碰撞体 / 只给选中骨 / 骨链（自动串关节）；尺寸按骨长倍数，可设质量·摩擦·弹性·阻尼·碰撞组 |
| `rp.align_ground` | 贴地对齐 | 把角色整体抬/降到脚底刚好贴地（骨骼与网格一起平移，不改物体变换） |
| `rp.asset_import` | 导入选中对象 | 导入下拉里选中的对象（只加载它一个） |
| `rp.asset_import_all` | 全部导入 | 把所选 .blend 里的所有网格导入到新集合（资产包一次带走） |
| `rp.asset_list` | 列出对象 | 读取所选 .blend，把所有对象名装进下拉（之后可直接选着导入） |
| `rp.asset_objects` | 列出资产对象 | 只读：列出一个 .blend 资产文件里的对象名（挑好再填进「对象名」） |
| `rp.audit_actions` | 动作清单体检 | 只读：动作命名、帧范围、循环接缝、NLA 归档情况 |
| `rp.audit_weights` | 权重体检 | 只读：零权重顶点、权重和≠1、影响骨>4、非骨骼组、空变形骨 |
| `rp.bind_rig` | 绑定到模型 | 把当前骨架绑到网格：加/换 ARMATURE 修改器、父级设为骨架、补齐 65 个顶点组、删掉非骨骼组；没有权重时可自动刷 |
| `rp.build_ik_rig` | 建 IK 控制骨架 | 参照 标准 骨架的角色命名，建 Root/Hips/躯干/头 + 脚 IK + 膝盖极向（可选手 IK），带可视手柄，编入「控制/机构」骨集合 |
| `rp.build_rig` | 一键建控制骨架 | 唯一入口：按规模建 FK 控制骨架（精简 18 / 标准 28 / 完整 28+2），控制杆在身后、与原骨 90°，旋转和拖拽都能带动模型 |
| `rp.bulge_center` | 定中心 | 创建/重置膨胀中心手柄（在视口里拖动它来定位置） |
| `rp.bulge_refresh` | 按中心刷新 | 按中心手柄当前位置重建权重 |
| `rp.bulge_snap` | 吸附到骨 | 把中心手柄吸附到最近的骨（骨段中点） |
| `rp.bulge_template_delete` | 删除塑形模板 | 删掉一个塑形模板 |
| `rp.bulge_template_load` | 应用塑形模板 | 用模板重建手柄与膨胀修改器（会先清掉现有的中心模式修改器） |
| `rp.bulge_template_save` | 存塑形模板 | 把当前膨胀修改器（部位/侧/强度/带宽/手柄高度）存成模板 |
| `rp.call` | 管线工具分发（MCP 用） | 按白名单调用管线工具：tool=工具名，args_json=JSON 参数字符串 |
| `rp.chain_weights` | 刷骨链权重 | 按顶点到骨链线段的距离自动刷权重；可按顶点组 / 选中顶点 / 法线朝向限定范围 |
| `rp.check_deform` | 形变体检（一个入口） | 三合一只读：static=零权重/和≠1/影响骨>4；pose=六组极限姿态边长拉伸；anim=沿动画跨帧扫热点 |
| `rp.clean_white_model` | 一键白模清理 | 删辅助几何体 → 清材质槽 → 建哑光白材质(#EEEEEE/粗糙0.85/金属0) → 多次 Purge |
| `rp.control_visible` | 显示/隐藏控制手柄 | 一键显隐 IK/FK 控制骨（含自定义形状手柄），并可开 X-Ray |
| `rp.doctor` | 体检（缺什么、怎么补） | 10 项前置检查（含图标与参数一致性），逐条给出「缺什么 / 怎么补」；不知道哪步报错时先点这个 |
| `rp.face_keys` | 建表情键 | 按头部区域生成 眨眼/张嘴/微笑 形态键，并接到 rp_blink / rp_mouth / rp_smile 驱动 |
| `rp.face_mirror` | 左 → 右 同步 | 把每个左侧滑条的值复制到右侧，做左右对称的脸 |
| `rp.face_pose` | 表情姿态 | 直接设置 rp_blink / rp_mouth / rp_smile 三个属性并插帧 |
| `rp.face_reset` | 面部全部回到 0.5 | 把⑤ 捏脸里所有滑条重置成中性（0.5），不加载任何面部 target |
| `rp.finger_corrective` | 手指校正形变（建键） | 给每个指关节建一个"补肉"形态键，消掉 60°~90° 弯曲时的折痕；不用 driver，摆好姿势后用「按姿势写值」一键求解 |
| `rp.finger_pose` | 手指姿态 | 把手指摆成展开或抓握（重定向后手指错位时用） |
| `rp.fit_garment` | 服装/头发贴合 | 把身体的权重迁移到选中的衣服/头发上，并绑到同一骨架 |
| `rp.focus_bones` | 只显示控制骨 / 变形骨 | 一键切换显示层：摆姿势看控制杆、刷权重看变形骨；顺手开启骨架前置显示 |
| `rp.ik_switch` | IK/FK 开关 | 把某条肢体在 IK 与 FK 之间切换（脚/手 × 左/右） |
| `rp.init_project` | 初始化动作工程（四段目录 + LFS） | 创建 01_source/02_assets/03_work/04_export/05_docs，先写 LFS 规则再 git init |
| `rp.inspect_scene` | 场景体检 | 只读：统计场景里的网格/骨架/三角面/贴图缺失/骨骼与权重概况 |
| `rp.limb_bulge` | 膨胀/紧缩修改器 | 腿/臂/躯干 参数化膨胀或紧缩（修改器），不动 target 链，可随时移除 |
| `rp.limb_corrective` | 肩/肘/膝校正形变（建键） | 给肘（LowerArm）与膝（LowerLeg）建「补肉」校正形态键，消掉弯 120° 时内侧的压塌；用「按姿势写值」把当前角度写进去 |
| `rp.make_bone_chain` | 建骨链（头发/裙摆） | 从选中骨尾部继续长出新骨（可多节），可选一键挂刚体+关节；方向可选沿原骨 / 竖直向下 / 自定义 |
| `rp.make_mmd_model` | 转 MMD 标准骨 | 把 VRM 骨架改名成 MMD 标准骨（日文）、补 全ての親/センター 与腿部 IK、删掉控制器骨（只转骨，不导出；导出请用 Blender 自带 File > Export） |
| `rp.make_vrm_human` | 生成人体 | 两档：①只建模型（干净网格，不建骨架/不做 VRM）②模型 + VRM 骨架（52 骨、迁权重、映射人形骨） |
| `rp.mark_hotspots` | 标出权重热点 | 按 docs/checks/weights_hotspots.csv 在对应顶点建红球（名字带顶点号），便于手刷 |
| `rp.merge_pad_weights` | 合并补位骨权重 | 把 Index4.L 这类无动画的补位骨权重并到父骨（修指尖被对拉变形） |
| `rp.model_sources` | 列出模型来源 | 只读：MPFB 是否可用 / 场景里的网格 / 本机资产库里的 .blend 清单 |
| `rp.pack_and_clean` | 打包贴图并清理 | pack_all + 孤立数据清理；导出前跑一次，避免丢图 |
| `rp.physics_audit` | 物理自检 | 导出前自检：物理骨没刚体 / 悬空约束 / 零尺寸 / 关节失效 / 碰撞组分布 |
| `rp.physics_auto` | 一键上刚体 | 按骨自动上刚体：形状/尺寸/质量按骨长推算，按部位分碰撞组，自动补关节并绑定到骨（可反复执行，不会叠加） |
| `rp.physics_display` | 刚体批量显示 | 把所有刚体/关节切成线框并前置显示；再点一次隐藏（只改显示，不动物理数据） |
| `rp.physics_merge_roots` | 合并 MMD 根 | 场景里有多个 MMD 模型根时，合并成一个（保留刚体最多的），导出才不会乱 |
| `rp.physics_native` | 原生刚体摆动 | 给头发/裙摆骨链加 Blender 原生刚体 + 弹簧关节（不依赖 MMD） |
| `rp.physics_native_clear` | 清除原生刚体 | 删掉原生刚体辅助物与骨骼跟随约束 |
| `rp.physics_preview` | 物理预览 | 模拟 N 帧看头发/裙摆怎么动；可烘焙成缓存（播放更稳），也可清掉缓存重算 |
| `rp.pose_check` | 姿态形状检查 | 量当前姿态下的包围盒/表面积变化/左右对称/离地高度，判断有没有撕扯或塌陷 |
| `rp.pose_toggle` | A/T 一键切换 | 在 A-pose 与 T-pose 之间一键切换；自动把结果烘焙进静止姿态，并重建 IK 控制层（控制器不会错位） |
| `rp.prebend_reset` | 还原预弯 | 把膝盖/手肘的预弯角度转回 0°（反向烘焙），并重新贴地 |
| `rp.preflight` | 终检 | 只读：骨架/缩放/材质槽/数据贴图色彩空间/缺失贴图/控制器连通 + 工具箱预检（refresh=True 强制重算缓存） |
| `rp.preset_delete` | 删除体型预设 | 删掉磁盘上的这个预设文件 |
| `rp.preset_load` | 载入体型预设 | 把预设里的所有滑条写回当前场景 |
| `rp.preset_save` | 保存体型预设 | 把当前所有体型 / 捏脸滑条存成一个 JSON 预设 |
| `rp.prune_weights` | 清远距离权重 | 删掉骨头离顶点太远的权重影响（权重泄漏 → 一转弯就飞） |
| `rp.quick_fix_weights` | 一键修权重（11 步链） | 11 步：削越界→指甲→拇指→胯平衡→圆柱化→躯干平滑→关节带→胯盒→膝肘→镜像→归一化；幂等可反复跑，结束时报改动顶点数 |
| `rp.retarget_bake` | 世界空间重定向烘焙 | 按「世界旋转增量」把源动作烘到本骨架：不受源/目标骨轴向差异影响，动作会和参考一致。会新建 RP_<源动作名> 动作 |
| `rp.retarget_check` | 重定向体检 | 动作和参考不一致时先看这里：统计有多少骨没关键帧、源骨架单位、手臂静止角差异，并给出逐条修法 |
| `rp.rig_audit_standard` | 骨架一致性检查 | 对照 标准 参考骨架（65 骨）报出缺骨/多骨/映射结果 |
| `rp.rig_fix_standard` | 补齐到 65 骨 | 按 标准 参考拓扑补出缺失的骨（指节末端 / 脚趾末端 / HeadTop_End），父骨权重分一半给新末端骨 |
| `rp.rig_from_mesh` | 给模型建骨架 | 模型还没有骨架时用：现场加 MPFB 标准骨架 → 生成 VRM 骨架 → 迁权重 → 绑定，之后「建 IK / 建 FK」才有骨架可用 |
| `rp.rig_mode_switch` | IK/FK 切换 | 在建好的 FK 层与 IK 层之间切换：缺层自动补建，切换时隐藏另一层并静音它的约束 |
| `rp.rig_normalize` | 归正骨架 | 应用骨架的旋转与缩放（已是 1/0 时直接跳过），避免后续烘焙算歪 |
| `rp.rig_pose` | 切换 A/T Pose | 把手臂摆成 A-pose（约 40°）或 T-pose（水平），并把结果烘焙成静止姿态，网格同步不撕 |
| `rp.rig_prebend` | 预弯并烘焙 | 在膝/肘做出轻微弯曲并烘焙进静止姿态（幂等：只补差值，重复点击不会越弯越变形） |
| `rp.rig_rigify_layer` | 接 Rigify 控件层 | 生成 Rigify 标准元骨架并对齐到当前角色尺寸，跑 Rigify 生成控件层，再把网格权重就近改名挂到 Rigify 的 DEF 骨上 |
| `rp.rig_twist` | 加扭转骨 | 为上臂与大腿各加一根扭转骨（对半承接父骨权重，随前臂/小腿转一半），防止极端姿势体积塌陷 |
| `rp.rig_unmute` | 解冻控制层 | 把所有被静音的约束恢复（烘焙后手柄不动时点这个） |
| `rp.smooth_hand_weights` | 手部权重平滑 | 手掌/手指权重按网格邻接平滑，修指蹼尖刺 |
| `rp.split_materials` | 按区域拆材质（face/body/hand） | 把人体网格按坐标拆成三个材质槽并填 MMD 字段；VRM/PMX 都不再是白模 |
| `rp.stress_pose` | 极限姿态压力测试 | 只读（会临时摆姿并还原）：六组极限姿态下的边长拉伸上限，>1.45 判失败 |
| `rp.update_finger_corrective` | 按姿势写校正值 | 读当前手指关节角度，把每个校正形态键的值写进去（可再烘进动作） |
| `rp.weight_hotspots` | 形变热点定位 | 只读：沿现有动画跨帧扫边长拉伸，列出最糟顶点坐标 + 主导顶点组（给手刷权重定位） |
| `rp.weight_step` | 权重单步 | 跑权重链里的任意一步（排查/微调用）：削越界、指甲、拇指、胯平衡、圆柱化、躯干平滑、关节带、胯盒子、膝肘平滑、镜像、归一化 |
| `rp.workflow_run` | 一键流程 | 归正 → 补 65 骨 → 预弯 → 扭转 → IK 控制层，一条命令走完 |

## 四、调用纪律

1. AI 一律走 `rp.call`（白名单 + 参数校验 + 结构化结果），不要直接拼 `bpy.ops` —— 算子失败时 Blender 会抛 RuntimeError，只有 `rp.call` 会吃掉并返回 JSON。
2. 结果读 `RP_RESULT` 那一行，或 `Scene['rp_last_json']`；不要解析人类可读日志。
3. 新增工具的顺序：先加 Operator → 再登记到 TOOLS → 再跑本脚本 → 最后才写进 SKILL.md。
