# MMD 版（MMD Tools：VRM 骨架 → MMD 标准骨 → PMX）

> 用途：把已经绑好的 VRM 人体改成 **MMD 标准骨架**并导出 `.pmx`，供 MMD / PMX Editor / MMD 动作库使用。
> 一条命令：`rp.call(tool="make_mmd_model", args_json='{"export_path": "//04_export/mmd/hero.pmx"}')`

## 为什么不能直接把 VRM 骨架导成 PMX

VRM 用英文骨名（`Hips` / `Spine` / `UpperArm.L`），MMD 认的是**日文标准骨**
（`全ての親` / `センター` / `上半身` / `左腕` / `左足ＩＫ`）。
名字不对，MMD 里既不算标准骨，也挂不上 IK 与动作库。

## 骨名映射（VRM → MMD）

| VRM | MMD | VRM | MMD |
|---|---|---|---|
| Hips | 下半身 | Shoulder.L/R | 左肩 / 右肩 |
| Spine | 上半身 | UpperArm.L/R | 左腕 / 右腕 |
| Chest | 上半身2 | LowerArm.L/R | 左ひじ / 右ひじ |
| UpperChest | 上半身3（额外骨） | Hand.L/R | 左手首 / 右手首 |
| Neck | 首 | UpperLeg.L/R | 左足 / 右足 |
| Head | 頭 | LowerLeg.L/R | 左ひざ / 右ひざ |
| Foot.L/R | 左足首 / 右足首 | Toes.L/R | 左つま先 / 右つま先 |

手指：`leftIndexProximal/Intermediate/Distal` → `左人指１/２/３`；
`Thumb Metacarpal/Proximal/Distal` → `左親指０/１/２`（中指→中指、Ring→薬指、Little→小指）。

**改名必须"骨 + 顶点组"成对做**。Blender 会同步骨名与顶点组，但脚本里仍然显式检查一遍更稳。

## 脚本做的四步

```
rename_to_mmd()      52 骨 + 顶点组改成 MMD 名
add_mmd_root()       补 全ての親 → センター，下半身/上半身 挂到 センター；加 足ＩＫ / つま先ＩＫ 与 IK 约束
strip_controls()     删掉 CTRL_/IK_ 控制器骨和 RP_ 约束（PMX 里不能有这些）
convert_and_export() 建 ROOT 空物体 ← 骨架 ← 网格，再 export_pmx
```

## 验收（实测）

| 项 | 值 |
|---|---|
| PMX 大小 | **758 KB** |
| 骨数 | **58**（52 变形 + 全ての親 / センター + 4 个 IK 骨） |
| 顶点 | 14,515 |
| 材质 | 1 |
| IK | **4 条**（左/右 足ＩＫ 链 2、左/右 つま先ＩＫ 链 1） |
| 往返验证 | 导出后重新导入 → 58 骨、4 条 IK 全部回来 ✅ |

## 物理：刚体 + 关节（MMD 不用 SpringBone）

`scripts/make_mmd_physics.py` 会加一条裙子（4 链 ×3 段）和头发（2 链 ×3 段），并配物理：

| 项 | 实测 |
|---|---|
| 刚体 | **18 个**（裙 12 + 发 6，`type='1'` 物理、`shape='CAPSULE'`、碰撞组 1/2） |
| 关节 | **12 个**（每链相邻两段一个） |
| PMX 体积 | 827.9 KB |
| 往返验证 | 重新导入 → **18 刚体 / 12 关节 / 76 骨** 全部还原 ✅ |

**两个 API 坑**：
1. `mmd_tools.rigid_body_add()` **不要传 kwargs**（`friction/mass/name_j` 会 `TypeError`），
   先无参调用建出刚体，再改 `obj.mmd_rigid` 的字段（`type`/`shape`/`size`/`collision_group_number`）。
   `type` 是字符串枚举 `'0'/'1'/'2'`（0 静止、1 物理、2 物理+骨）。
2. `joint_add()` 要对**选中的两个刚体对象**调用，一次建一个关节。

## 物理：刚体 + 关节（MMD 不用 SpringBone）

> 说明：裙/发配件按需求**已移除**，最终模型不带物理。以下是当时验证过的做法与数据，需要时照做。

`scripts/make_mmd_physics.py` 会加一条裙子（4 链 ×3 段）和头发（2 链 ×3 段），并配物理：

| 项 | 实测 |
|---|---|
| 刚体 | **18 个**（裙 12 + 发 6，`type='1'` 物理、`shape='CAPSULE'`、碰撞组 1/2） |
| 关节 | **12 个**（每链相邻两段一个） |
| PMX 体积 | 827.9 KB |
| 往返验证 | 重新导入 → **18 刚体 / 12 关节 / 76 骨** 全部还原 ✅ |

**两个 API 坑**：
1. `mmd_tools.rigid_body_add()` **不要传 kwargs**（`friction/mass/name_j` 会 `TypeError`），
   先无参调用建出刚体，再改 `obj.mmd_rigid` 的字段（`type`/`shape`/`size`/`collision_group_number`）。
   `type` 是字符串枚举 `'0'/'1'/'2'`（0 静止、1 物理、2 物理+骨）。
2. `joint_add()` 要对**选中的两个刚体对象**调用，一次建一个关节。

## 动作：VMD 往返

```python
bpy.ops.mmd_tools.export_vmd(filepath="out.vmd", scale=12.5, use_pose_mode=True, use_frame_range=True)
bpy.ops.mmd_tools.import_vmd(filepath="out.vmd", scale=0.08, margin=0,
                            bone_mapper='PMX', dictionary='DISABLED', use_pose_mode=True)
```

实测：30 帧动作（センター 上下 + 左腕 抬起）→ VMD **0.9 KB**；
导入后新建动作 `test_wave_bone`，**13 条 fcurve 落在 `センター` / `左腕`**，帧范围 30–59 ✅

**骨名映射的两个参数别搞混**：

| 参数 | 取值 | 说明 |
|---|---|---|
| `bone_mapper` | `BLENDER` / `PMX` / `RENAMED_BONES` | 用哪套名字表；PMX 模型用 `PMX` |
| `dictionary` | `DISABLED` / `INTERNAL` | **是内置翻译表开关，不是文件路径**（传路径会 TypeError） |

想要自定义改名映射，只能靠 `bone_mapper='RENAMED_BONES'`（配合模型里记录的改名表）或先批量改骨名。


## 物理（不建裙发，只给已有骨挂刚体）

```python
rp.call(tool="add_physics_mmd",
        args_json='{"preset":"body_collision","rigid_type":"0","shape":"CAPSULE","size":0.06,"add_joints":true}')
# preset=body_collision → 躯干+四肢 17 个被动碰撞体（MMD 里布料/头发要撞的就是它们）
# preset=selected       → 只给姿态模式选中的骨挂（rigid_type='1' 物理、'2' 物理+骨）
```

实测：**17 刚体 / 13 关节**（父骨→子骨各一个），面板在 **② 绑定 → 物理（MMD 刚体）**。

API 坑：`rigid_body_add()` **不能传 kwargs**（会 TypeError），先无参建再改 `obj.mmd_rigid`；
且这个版本 `mmd_rigid.bone` 是**骨名字符串**，不是 Bone 对象（按对象写 `.name` 会 AttributeError）。
## 材质：MMD 材质字段

`convert_materials` 会把 Principled 转成 MMD 材质，之后 `material.mmd_material` 才有 **24 个字段**。

**按区域拆材质**（MPFB 人体是**单个连通块**，没有独立眼球几何，按坐标分区最实际）：

| 槽 | 判据 | 面数 | diffuse |
|---|---|---|---|
| face | 面中心 z ≥ 1.50 | 3,188 | (0.98, 0.85, 0.78) |
| body | 其余，且 \|x\| < 0.58 | 6,794 | (0.95, 0.82, 0.75) |
| hand | \|x\| ≥ 0.58（T-pose 时手在最外侧） | 3,396 | (0.93, 0.80, 0.72) |

字段分量数**不统一**，写错就报 "sequences of dimension 0"：

| 字段 | 分量数 |
|---|---|
| `diffuse_color` / `ambient_color` / `specular_color` | **3** |
| `edge_color` | **4** |
| `sphere_texture_type` | 字符串枚举 `'0'~'3'`（0 无、1 SPH…） |

实测：导出后重新导入 → **3 个材质**（face/body/hand）、58 骨、4 条 IK、758.2 KB ✅

注意：**MPFB 生成的人体网格本身没有材质**（`data.materials` 为空），必须先 `materials.new()` +
设置 Base Color，否则 PMX 里是白模或被自动塞占位材质。

## 三个坑（都实测踩过）

1. **`mmd_tools.convert_to_mmd_model` 在 Blender 5.2 会崩**：它内部用了 `armature.pose.bone_groups`，
   5.x 已移除 → `AttributeError`。所以自己搭层级（ROOT 空物体 ← 骨架 ← 网格），不用这个算子。
2. **Cats 插件内嵌的 `mmd_tools_local` 会抢注 `mmd_tools.*`**，那份是旧版，导出时用 `bone.layers`
   （5.x 已移除）必然报错。**导出前要临时禁用 Cats**、重载独立版 `bl_ext.blender_org.mmd_tools`，
   导完再恢复。`rp.make_mmd_model` 已自动处理这一步。
3. **PMX 会写入骨架里的所有骨**（`bone.hide` 不管用），所以必须在导出前**删掉控制器骨**，
   否则 99 骨的 VRM 骨架会变成一个 99 骨的 PMX。

## 与 VRM 的关系

- 想要 **VRM/VRChat/three.js** → `rp.make_vrm_human` + `rp.build_rig`（英文骨名 + 控制器）
- 想要 **MMD/PMX** → 再做 `rp.make_mmd_model`（日文标准骨 + 删控制器 + 导 PMX）

两条线**不要同时**在一具骨架上做：改名会毁掉 VRM 的 humanBones 映射。要两边都出，先复制一份 `.blend`。
