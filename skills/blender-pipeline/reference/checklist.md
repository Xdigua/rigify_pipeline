# 交付终检清单（checklist）

> 5 组 26 项。**任何一项 FAIL 都不许交付**；WARN 要写进交付记录的备注。

## A. 场景与数据

- [ ] A1 `rp.call(tool="inspect_scene")`：三角面数、对象数在预期范围
- [ ] A2 贴图缺失 0 张（`pack_and_clean` 后复核一次）
- [ ] A3 场景已保存（`bpy.data.filepath` 非空且无未保存改动）
- [ ] A4 场景 fps 与动作 fps 一致（项目标准 30）

## B. 骨架与权重

- [ ] B1 骨架缩放 (1,1,1)、位置在原点、旋转归零
- [ ] B2 网格有 Armature 修改器且 object 指向该骨架
- [ ] B3 `audit_weights`：零权重 0
- [ ] B4 权重和 ≠ 1 的顶点 0
- [ ] B5 影响骨 > 4 的顶点 0（或明确接受引擎截断）
- [ ] B6 控制骨（非 DEF）上没有权重
- [ ] B7 `stress_pose`：六组极限姿态 max 拉伸 < 1.45
- [ ] B8 空变形骨数量为 0（或全是已知无用骨）

## C. 动作

- [ ] C1 动作名 `snake_case`（`AN_xxx_loop` 之类大写前缀允许）
- [ ] C2 帧范围与时长符合预期
- [ ] C3 循环动作首尾接缝差 < 阈值，且**末帧不与首帧重复**
- [ ] C4 每个动作有 NLA 归档（轨道名 = 引擎里的剪辑名）
- [ ] C5 骨架处于播放态（`anim_mode("play")`）导出，或明确导出静止姿态

## D. 导出产物

- [ ] D1 `preflight` fails = 0
- [ ] D2 FBX：`add_leaf_bones=False`、`embed_textures=True`、轴 `-Z/Y`
- [ ] D3 GLB：`skins ≥ 1`、`animations` 名字正确
- [ ] D4 产物体积异常检查（比上次大 3 倍要查原因）
- [ ] D5 `_receipt.json` 存在且指纹可复算（P-02）
- [ ] D6 引擎导入是**人工步骤**，不自动做

## E. 许可与归档

- [ ] E1 `_sidecar.json` 存在，`license` 已填、不为 `unknown`
- [ ] E2 `evidence` 至少一条可点击链接
- [ ] E3 `redistributable` 与真实许可一致（Mixamo=false、MPFB 输出 CC0=true）
- [ ] E4 生成式资产记录了 `generated.provider/tier`
- [ ] E5 产物落在 `04_export/`，源码在 `01_source/`，工作文件在 `03_work/`（已 gitignore）
- [ ] E6 交付记录写到 `docs/checks/<日期>_<资产>.md`
