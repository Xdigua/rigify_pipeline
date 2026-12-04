# 交付记录 · demo_char

- 时间：2026-12-04 01:40:32
- Blender：5.2.3 LTS
- 工程：`<未保存>`
- 产物目录：`E:\DH_Plugin\_build\out\delivery`
- **结论：PASS**（8/8 通过）

## 契约结论

| 检查 | 结论 | 说明 |
|---|---|---|
| P-05 gate | PASS | verdict=WARN |
| 权重体检 | PASS | 零权重=0 影响骨超限=0 |
| 形变极限 | PASS | max×1.03 |
| 导出预检 | PASS | fails=0 warns=1 |
| P-02 收据(GLB) | PASS | — |
| P-04 资产(GLB) | PASS | — |
| P-06 sidecar | PASS | — |
| P-02 收据(FBX) | PASS | — |

> 无头模式（`--background`）下插件不加载，P-05 的 `mcp_addon` 会记为 WARN；GUI 会话里应为 PASS。闸门判读以 `gate_check()` 在真实会话的输出为准。


## 原始输出

```
blender=5.2.3 LTS  file=<未保存>

  [PASS] blender      5.2.3 LTS
  [WARN] mcp_addon    blender_mcp v[2, 1] enabled=False（后台模式不加载插件，仅校验文件版本）
  [PASS] mcp_protocol addon=17 expected=17
  [PASS] socket       127.0.0.1:9876 reachable
  [PASS] saved        <未保存>
  [PASS] scene        1 mesh / 92 tris / fps 30
  [PASS] textures     缺失 0 张
  [WARN] mpfb2        未安装 → 白模生成不可用
  [WARN] mmd_tools    未安装 → MMD 重定向不可用
==============================================================
BLENDER 5.2.3 LTS | <未保存>
FPS 30 | Frames 1-250 | unit_scale 1.0
==============================================================
  ARMAT RIG_demo                         bones=2     deform=2     collections=[]
  MESH  Body_demo                        tris=92      verts=48      mat=0 vg=2 sk=0
  ACTION AN_demo_walk_loop               frames=[1.0, 31.0] slots=1
--------------------------------------------------------------
贴图 0 张 | 缺失 0 张 | 警告 0 条
PASS inspect_scene 完成
[PASS] spine_bend_45        spine              max×1.03  p99×1.03  超限边 0
（姿态已还原）
PASS stress_pose 完成 

==============================================================
导出预检：Body_demo / RIG_demo
==============================================================
WARN 网格有位移 (0.0, 0.0, 0.6)（导出前建议 Apply Transform）
--------------------------------------------------------------
结论：PASS  (fails=0, warns=1)

INFO Draco is available, use library at D:\Blender 5.2\5.2\scripts\addons_core\io_scene_gltf2\bf_intern_draco_bridge.dll
INFO MeshOptimizer is available, use library at D:\Blender 5.2\5.2\scripts\addons_core\io_scene_gltf2\bf_intern_meshopt_bridge.dll
01:40:32 | INFO: Starting glTF 2.0 export
01:40:32 | INFO: Extracting primitive: Cylinder
01:40:32 | INFO: Primitives created: 1
01:40:32 | INFO: Finished glTF 2.0 export in 0.010007143020629883 s

PASS GLB 已导出 E:\DH_Plugin\_build\out\delivery\demo_char.glb
PASS 收据已写 E:\DH_Plugin\_build\out\delivery\demo_char.glb_receipt.json
PASS sidecar 已写 E:\DH_Plugin\_build\out\delivery\demo_char.glb_sidecar.json

FBX export starting... 'E:\\DH_Plugin\\_build\\out\\delivery\\demo_char.fbx'
(bpy.data.armatures['RIG_demo'], 'POSE')
export finished in 0.0036 sec.
PASS FBX 已导出 E:\DH_Plugin\_build\out\delivery\demo_char.fbx  (0.02 MB)
PASS 收据已写 E:\DH_Plugin\_build\out\delivery\demo_char.fbx_receipt.json


============================================================
  [PASS] P-05 gate        verdict=WARN
  [PASS] 权重体检             零权重=0 影响骨超限=0
  [PASS] 形变极限             max×1.03
  [PASS] 导出预检             fails=0 warns=1
  [PASS] P-02 收据(GLB)     
  [PASS] P-04 资产(GLB)     
  [PASS] P-06 sidecar     
  [PASS] P-02 收据(FBX)     
  交付结论：PASS（8/8 通过）
============================================================
```
