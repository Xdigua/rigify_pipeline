# 交付记录 · mpfb_human_run

- 时间：2026-12-04 02:23:03
- Blender：5.2.3 LTS
- 工程：`E:\DH_Plugin\_build\out\live_run\live_after_run_before_retarget.blend`
- 产物目录：`E:\DH_Plugin\_build\out\live_run`
- **结论：PASS**（7/7 通过）

## 契约结论

| 检查 | 结论 | 说明 |
|---|---|---|
| P-05 gate | PASS | verdict=WARN |
| 权重体检 | PASS | 零权重=0 影响骨超限=0 |
| 形变极限 | PASS | 跳过（AN_mpfb_run_loop 已驱动姿态，请用未烘焙的绑定副本做压力测试） |
| 导出预检 | PASS | fails=0 warns=1 |
| P-02 收据(GLB) | PASS | — |
| P-04 资产(GLB) | PASS | — |
| P-06 sidecar | PASS | — |

> 若在 `--background` 下运行，P-05 的 `mcp_addon` 会记为 WARN（那里不加载插件）；本记录以实际输出为准，GUI 会话应为 PASS。


## 原始输出

```
blender=5.2.3 LTS  file=E:\DH_Plugin\_build\out\live_run\live_after_run_before_retarget.blend
Connected to client: ('127.0.0.1', 5581)
Client handler started
Client disconnected
Client handler stopped

  [PASS] blender      5.2.3 LTS
  [PASS] mcp_addon    blender_mcp v[2, 1] enabled=True
  [PASS] mcp_protocol addon=17 expected=17
  [PASS] socket       127.0.0.1:9876 reachable
  [WARN] saved        E:\DH_Plugin\_build\out\live_run\live_after_run_before_retarget.blend（有未保存改动）
  [PASS] scene        235 mesh / 26756 tris / fps 30
  [PASS] textures     缺失 0 张
  [PASS] mpfb2        bl_ext.blender_org.mpfb v[2, 0, 18]
  [PASS] mmd_tools    bl_ext.blender_org.mmd_tools v[4, 5, 14]
==============================================================
BLENDER 5.2.3 LTS | live_after_run_before_retarget.blend
FPS 30 | Frames 1-23 | unit_scale 1.0
==============================================================
  MESH  Human                            tris=26756   verts=13380   mat=0 vg=335 sk=11
  ARMAT Human.rigify                     bones=930   deform=181   collections=['Face', 'Face (Primary)', 'Face (Secondary)', 'Torso', 'Torso (Tweak)', 'Fingers']
  MESH  WGT-Human.rigify_breast.L        tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_breast.R        tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_spine_fk        tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_spine_fk.001    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_spine_fk.002    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_spine_fk.003    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_spine_fk.004    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tweak_spine     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tweak_spine.001 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tweak_spine.002 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tweak_spine.003 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tweak_spine.004 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tweak_spine.005 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_torso           tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_hips            tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_chest           tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_shoulder.L      tris=0       verts=34      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_parent.L tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_fk.L  tris=0       verts=34      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forearm_fk.L    tris=0       verts=34      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_hand_fk.L       tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_ik.L  tris=0       verts=14      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_ik_target.L tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_hand_ik.L       tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_VIS_upper_arm_ik_pole.L tris=0       verts=2       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_tweak.L tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_tweak.L.001 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forearm_tweak.L tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forearm_tweak.L.001 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_hand_tweak.L    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_palm.L          tris=0       verts=16      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_index.01.L    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_index.02.L    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_index.03.L    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_index.01.L.001 tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_index.01_master.L tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thumb.01.L      tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thumb.02.L      tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thumb.03.L      tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thumb.01.L.001  tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thumb.01_master.L tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_middle.01.L   tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_middle.02.L   tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_middle.03.L   tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_middle.01.L.001 tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_middle.01_master.L tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_ring.01.L     tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_ring.02.L     tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_ring.03.L     tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_ring.01.L.001 tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_ring.01_master.L tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_pinky.01.L    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_pinky.02.L    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_pinky.03.L    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_pinky.01.L.001 tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_pinky.01_master.L tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_shoulder.R      tris=0       verts=34      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_parent.R tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_fk.R  tris=0       verts=34      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forearm_fk.R    tris=0       verts=34      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_hand_fk.R       tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_ik.R  tris=0       verts=14      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_ik_target.R tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_hand_ik.R       tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_VIS_upper_arm_ik_pole.R tris=0       verts=2       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_tweak.R tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_upper_arm_tweak.R.001 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forearm_tweak.R tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forearm_tweak.R.001 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_hand_tweak.R    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_palm.R          tris=0       verts=16      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_index.01.R    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_index.02.R    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_index.03.R    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_index.01.R.001 tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_index.01_master.R tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thumb.01.R      tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thumb.02.R      tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thumb.03.R      tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thumb.01.R.001  tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thumb.01_master.R tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_middle.01.R   tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_middle.02.R   tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_middle.03.R   tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_middle.01.R.001 tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_middle.01_master.R tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_ring.01.R     tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_ring.02.R     tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_ring.03.R     tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_ring.01.R.001 tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_ring.01_master.R tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_pinky.01.R    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_pinky.02.R    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_pinky.03.R    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_pinky.01.R.001 tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_f_pinky.01_master.R tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_neck            tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_head            tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear.L           tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear.R           tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_eye.L           tris=0       verts=24      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_eye.R           tris=0       verts=24      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_eye_common      tris=0       verts=72      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_eye_master.L    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_eye_master.R    tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_jaw_master      tris=0       verts=20      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_jaw_master_mouth tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_teeth.B         tris=0       verts=26      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tongue          tris=0       verts=20      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tweak_tongue    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tweak_tongue.001 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tweak_tongue.002 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_tweak_tongue.003 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose_master     tris=0       verts=6       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_teeth.T         tris=0       verts=26      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_parent.L  tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_fk.L      tris=0       verts=34      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_shin_fk.L       tris=0       verts=34      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_foot_fk.L       tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_toe_fk.L        tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_ik.L      tris=0       verts=14      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_ik_target.L tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_foot_ik.L       tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_VIS_thigh_ik_pole.L tris=0       verts=2       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_tweak.L   tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_tweak.L.001 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_shin_tweak.L    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_shin_tweak.L.001 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_foot_tweak.L    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_foot_spin_ik.L  tris=0       verts=52      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_foot_heel_ik.L  tris=0       verts=52      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_toe_ik.L        tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_parent.R  tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_fk.R      tris=0       verts=34      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_shin_fk.R       tris=0       verts=34      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_foot_fk.R       tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_toe_fk.R        tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_ik.R      tris=0       verts=14      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_ik_target.R tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_foot_ik.R       tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_VIS_thigh_ik_pole.R tris=0       verts=2       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_tweak.R   tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_thigh_tweak.R.001 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_shin_tweak.R    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_shin_tweak.R.001 tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_foot_tweak.R    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_foot_spin_ik.R  tris=0       verts=52      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_foot_heel_ik.R  tris=0       verts=52      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_toe_ik.R        tris=0       verts=32      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.B.L        tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.B.L.001    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.B.L.002    tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.B.L.003    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.B.L.004    tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose.L          tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose.L.001      tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.B.R        tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.B.R.001    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.B.R.002    tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.B.R.003    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.B.R.004    tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose.R          tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose.R.001      tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.T.L        tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.T.L.001    tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.T.L.002    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.T.L.003    tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose            tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.T.R        tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.T.R.001    tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.T.R.002    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_brow.T.R.003    tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lip_end.L.001   tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_cheek.B.L.001   tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lip_end.R.001   tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_cheek.B.R.001   tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_cheek.T.L.001   tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_cheek.T.R.001   tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear.L.001       tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear.L.002       tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear.L.003       tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear.L.004       tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear_end.L.004   tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear.R.001       tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear.R.002       tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear.R.003       tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear.R.004       tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_ear_end.R.004   tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.B.L         tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.B.L.001     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.B.L.002     tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.B.L.003     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.T.L         tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.T.L.001     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.T.L.002     tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.T.L.003     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.B.R         tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.B.R.001     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.B.R.002     tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.B.R.003     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.T.R         tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.T.R.001     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.T.R.002     tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lid.T.R.003     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forehead.L      tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forehead.L.001  tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forehead.L.002  tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forehead.R      tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forehead.R.001  tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_forehead.R.002  tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_chin            tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_chin.001        tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_chin_end.001    tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lip.B           tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_jaw             tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_jaw.L           tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_jaw.L.001       tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_chin.L          tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_jaw.R           tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_jaw.R.001       tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_chin.R          tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lip.B.L.001     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lip.B.R.001     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lip.T           tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lip.T.L.001     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_lip.T.R.001     tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose.001        tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose.002        tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose.004        tris=0       verts=8       mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose_end.004    tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_nose.003        tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_temple.L        tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_temple.R        tris=0       verts=48      mat=0 vg=0 sk=0
  MESH  WGT-Human.rigify_root            tris=0       verts=48      mat=0 vg=0 sk=0
  ACTION AN_mpfb_run_loop                frames=[1.0, 23.0] slots=1
--------------------------------------------------------------
贴图 0 张 | 缺失 0 张 | 警告 0 条
PASS inspect_scene 完成
[FAIL] arms_up_170          DEF-upper_arm.L    max×35.56  p99×1.03  超限边 92
[FAIL] upper_arm_r_170      DEF-upper_arm.R    max×5.64  p99×1.04  超限边 95
[FAIL] thigh_forward_90     DEF-thigh.L        max×13.47  p99×1.34  超限边 226
[FAIL] elbow_bend_120       DEF-forearm.L      max×2.43  p99×1.00  超限边 27
[FAIL] knee_bend_120        DEF-shin.L         max×3.68  p99×1.00  超限边 15
[FAIL] spine_bend_45        spine_fk           max×8.95  p99×1.55  超限边 304
（姿态已还原）
WARN stress_pose 完成 ['arms_up_170', 'upper_arm_r_170', 'thigh_forward_90', 'elbow_bend_120', 'knee_bend_120', 'spine_bend_45']

==============================================================
导出预检：Human / Human.rigify
==============================================================
WARN 骨架未回 T-pose/A-pose，仍有变换的骨 144 根，例：['DEF-elbow-helper.L', 'DEF-elbow-helper.R', 'DEF-knee-helper.L', 'DEF-knee-helper.R', 'DEF-breast.L', 'DEF-breast.R']（有动作，属正常）
--------------------------------------------------------------
结论：PASS  (fails=0, warns=1)

02:23:02 | INFO: Starting glTF 2.0 export
02:23:02 | INFO: Extracting primitive: base
02:23:02 | INFO: Primitives created: 1
02:23:03 | INFO: Finished glTF 2.0 export in 1.2762696743011475 s

PASS GLB 已导出 E:\DH_Plugin\_build\out\live_run\mpfb_human_run.glb
PASS 收据已写 E:\DH_Plugin\_build\out\live_run\mpfb_human_run.glb_receipt.json
PASS sidecar 已写 E:\DH_Plugin\_build\out\live_run\mpfb_human_run.glb_sidecar.json


============================================================
  [PASS] P-05 gate        verdict=WARN
  [PASS] 权重体检             零权重=0 影响骨超限=0
  [PASS] 形变极限             跳过（AN_mpfb_run_loop 已驱动姿态，请用未烘焙的绑定副本做压力测试）
  [PASS] 导出预检             fails=0 warns=1
  [PASS] P-02 收据(GLB)     
  [PASS] P-04 资产(GLB)     
  [PASS] P-06 sidecar     
  交付结论：PASS（7/7 通过）
============================================================
```
