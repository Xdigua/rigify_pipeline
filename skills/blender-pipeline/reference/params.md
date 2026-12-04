# 硬性参数速查（params）

> 任何导入/导出脚本都必须与这里的值一致。改参数 = 改这里 + 插件实现 + 手册，三处同步。

## FBX（→ Godot / Unity）

```python
bpy.ops.export_scene.fbx(
    filepath=path,
    use_selection=True,
    bake_anim=True,
    add_leaf_bones=False,          # 铁律：leaf bones 会在引擎里多出一层骨
    path_mode='COPY',
    embed_textures=True,           # 贴图双保险（copy + embed）
    axis_forward='-Z', axis_up='Y',
    apply_modifiers=True,
    apply_scale_options='FBX_SCALE_ALL',
)
```

| 参数 | 值 | 违反后果 |
|---|---|---|
| `add_leaf_bones` | **False** | 引擎里骨骼多一层，重定向/动画全乱 |
| `bake_anim` | True | 没有动作 |
| `apply_scale_options` | `FBX_SCALE_ALL` | 模型比例错（cm/m 混乱） |
| `embed_textures` | True | 换机器丢贴图 |

## GLB

```
export_format='GLB', export_apply=True, export_animations=True,
export_animation_mode='NLA_TRACKS'(有轨道时) / 'ACTIONS',
export_yup=True, export_skins=True, export_morph=True
```
- 剪辑名 = NLA 轨道名；**隐藏的骨架不会导出**（GLB 里既无 skin 也无 animation）。

## MMD（MMD Tools v4）

| 项 | 值 |
|---|---|
| PMX / VMD 导入 Scale | **0.08** |
| 导 VMD 选择 | Mesh + Armature **同时**选中（模型根） |
| 物理 | 需要时勾 Bake physics，30 fps 对齐 |

## 材质

| 项 | 值 |
|---|---|
| 白模 Base Color | #EEEEEE（0.933, 0.933, 0.933） |
| Roughness | 0.85 |
| Metallic | 0 |
| 数据贴图（Rough/Normal/Metal/AO/Height） | Image Texture → **Non-Color** |
| Godot 导出前节点 | 仅 Principled BSDF + Image Texture 直连 |

## 骨骼与权重

| 项 | 值 |
|---|---|
| 每顶点影响骨上限 | 4（`fix_weights` 用 `limit_total(group_select_mode='BONE_DEFORM')`） |
| 权重和 | 1.0（`normalize_all` 同样限 BONE_DEFORM，别动 MPFB 遮罩组） |
| 压力测试阈值 | max 边长拉伸 < **1.45** |
| 膝盖 Pole Angle | 0° |
| 手肘 | ±90° |
| 骨架缩放 | 必须 (1,1,1)，非均匀 → Godot 报错 |

## 控制器层（`add_control_rig`）

```python
rp.call(tool="build_rig", args_json='{"armature_name": "VRM_Rig", "finger_controls": true}')
# IK/FK 切换已移除（现在用纯 FK：rp.build_fk_controls）
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `armature_name` | 空 | 留空自动选骨数 ≥ 20 的骨架 |
| `finger_controls` | `true` | 每指一个弯曲控制 + 每手一个张合（关掉少 12 骨、少 40 约束） |

| 常量 | 值 | 含义 |
|---|---|---|
| 总骨数 | **99** = 52 变形 + 47 控制 | 加完的判据 |
| 约束数 | **66** | 6 躯干 + 16 四肢 FK + 4 IK + 30 手指 + 10 张合 |
| 驱动器 | **0** | 不用 Driver（实测会崩 Blender） |
| `FINGER_CURL` | `(1.0, 0.8, 0.6)` | 近/中/远节弯曲系数 |
| 张合 influence | 0.8 | Z 轴 ADD；**负角张开、正角并拢** |
| 张合轴 | 本地 **Z** | 本地 X=弯曲、Y=自转，别搞错 |
| 约束顺序 | FK 先、IK 后 | 反过来 FK 会盖掉 IK |

骨集合：`控制` → `控制_躯干`(7) / `控制_手`(14) / `控制_脚`(14) / `控制_手指`(12)，另有 `变形`(52)。
控制骨 `use_deform=False`，不参与蒙皮。查找子集合**必须递归**（`collections.get()` 只查根层）。

## 帧率

| 场景 | 值 |
|---|---|
| 项目统一 | 30 fps |
| Mixamo 源 | 60 fps（导入时按目标 fps 重采样，**先设场景 fps 再导入**） |

## Git LFS

需要在 `.gitattributes` 里走 LFS：`*.blend *.fbx *.vmd *.pmx *.pmd *.glb *.gltf *.png *.jpg *.exr`
文本规则：`*.json text`、`*.md text`；`.gitignore` 里必须有 `03_work/`、`*.blend1`。
**LFS 规则必须先于首个 commit 存在**，否则历史里的大文件无法回收。
