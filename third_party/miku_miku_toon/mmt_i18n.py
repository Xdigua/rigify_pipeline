import bpy


PAIRS = (

    ('Glow Threshold', '泛光阈值'),
    ('lower = more of the model glows (0.3-0.7 for soft body glow)',
     '越低越多材质参与发光（软光感 0.3~0.7）'),
    ('Glow Brightness', '泛光亮度'),
    ('Hide expression face layers', '隐藏表情脸层（颜2/颜3/颜4）'),
    ('Hide expression layers', '隐藏表情脸层'),
    ('颜2/颜3/颜4: on some models they cover the eye white; turn on and click one-click again',
     '颜2/颜3/颜4：部分模型会挡住眼白；勾选后重点一次一键卡渲'),
    ("Remove the credit stamp that versions 2.1.0 and older burned into renders (only the exact line this add-on wrote is touched)", "清掉 2.1.0 及更早版本强行烧进画面的署名水印（只动本插件自己写的那一句）"),
    ("no old credit stamp found", "没有找到旧署名水印"),
    ("cleared the old credit stamp in %d scene(s)", "已在 %d 个场景清除旧署名水印"),
    ("Force opaque eyes (switch this on if the eye-through does nothing)", "强制不透明眼睛（眼透没效果时打开这一项）"),
    ("Re-apply Eyes", "重新应用眼透"),
    ("some packs keep the eye materials blended; EEVEE writes no mask for those, so the effect looks dead - this option fixes that", "有些包的眼睛材质是混合模式，EEVEE 对这种表面不写遮罩，眼透就会像没反应 —— 打开这一项即可修复"),
    ("One-Click Toon (toon + outline + eyes + glow)", "一键卡渲（卡渲 + 描边 + 眼透 + 泛光）"),
    ("One-Click Toon", "一键卡渲"),
    ("Restore Original Model", "还原原始模型"),
    ("back to the raw model", "回到未卡渲的模型"),
    ("select the model, press this once", "选中模型，点一次就好"),
    ("keep highlights from clipping", "自动曝光，高光不爆"),
    ("shadow coverage: face only / whole body", "阴影覆盖：仅脸部 / 全身"),
    ("Fine-Tune (every knob, safe to leave alone)", "微调（修改）· 所有可调项都在这里"),
    ("Outline", "描边"),
    ("Glow (highlight bloom)", "泛光（高光溢光）"),
    ("select the model first: toon shading, outline, eye-through and glow are all set up in one go", "先选中模型：卡通渲染、描边、眼透、泛光会一次全部套上"),
    ("Re-apply Toon Shading", "重新应用卡通渲染"),
    ('Colour', '颜色'),
    ('Glow', '泛光'),
    ('Glow Colour', '泛光颜色'),
    ('Glow Brightness', '泛光亮度'),
    ('Glow Brightness (legacy)', '泛光亮度（旧参数）'),
    ('Glow colour / brightness', '泛光颜色 / 亮度'),
    ('Overall glow brightness; 0 mutes the glow but keeps the colours', '泛光整体亮度；0 只静音泛光，颜色保持不变'),
    ('Overall glow colour; only the glow is tinted, the character is untouched', '泛光的总颜色；只给泛光上色，角色本身不动'),
    ('Show the glow in the 3D view while you work (view only, the render is unchanged)', '在 3D 视图里实时看到泛光（只影响视图，出图不变）'),
    ('Old knob, kept so older files keep loading', '旧参数，留着只是为了老文件还能打开'),
    ('Live Preview (show it in the 3D view)', '实时预览（在 3D 视图里显示）'),
    ('See Through', '眼透'),
    ('Fringe Offset X', '刘海阴影 X 位移'),
    ('Fringe Offset Y', '刘海阴影 Y 位移'),
    ('Toon', '卡渲'),
    ('Interface translation is off, so add-on text stays English: Preferences > Interface > Translation > Interface', '界面翻译是关着的，所以插件文字一直是英文：首选项 > 界面 > 翻译 > 界面'),
    ('%d eye materials, %d hair materials', '%d 个眼睛材质，%d 个头发材质'),
    ('%d items are wrong', '有 %d 项不对'),
    ('%d materials have no base texture on disk (%s), they will look washed out. Usual causes: the texture was packed into the .blend and the original file is gone, or the model folder was moved or renamed. Put the textures back, or keep the image inside the .blend, and click once more', '%d 个材质的底色贴图没找回来（%s），这几个材质会发白。常见原因：贴图打包进 .blend 后原文件没了、模型目录被挪走/改名。把贴图放回原位，或让 .blend 里那张图还在，再点一次即可'),
    ('%d pixels outside the silhouette; at strength %.2f the lift is %.3f (%.2f per unit)', '剪影外 %d 个像素、强度 %.2f 时提亮 %.3f（每单位 %.2f）'),
    ('%s => strength %.2f (target: %.2f outside the silhouette, default %.2f)', '%s ⇒ 强度 %.2f（目标：剪影外 %.2f，默认 %.2f）'),
    ('%s Offset', '%s 起点'),
    ('%s Width', '%s 宽度'),
    ("%s failed to draw the 'Projected Shadow' section (skipped): %s", '%s 画「投影阴影」那一块失败（跳过）：%s'),
    ('%s has no file table', '%s 里没有文件表'),
    ('%s is not a manifest', '%s 的内容不是一份清单'),
    ('%s: base texture not found on disk, %s', '%s: 底色贴图磁盘上找不到，%s'),
    ('%s: gradient map not found on disk, %s', '%s: 渐变贴图磁盘上找不到，%s'),
    ('%s: no base texture found at all (%s); falling back to the material base colour, the model may be untextured', '%s: ★底色贴图彻底找不到（%s），只能用材质底色顶替，可能是白模'),
    ('%s: no sphere map found (mode %d)', '%s: 找不到球面贴图（模式 %d）'),
    ('%s: sphere map not found on disk, %s', '%s: 球面贴图磁盘上找不到，%s'),
    ('%s: strength %.2f | threshold %.2f | size %.0f | aura %.2f | gain %.0f', '%s：强度 %.2f ｜ 阈值 %.2f ｜ 大小 %.0f ｜ 外发光 %.2f ｜ 增益 %.0f'),
    (', ', '、'),
    ('1 - Outline Width', '1 - 轮廓宽度'),
    ('1. Toon Shading (select a model first, then hit this button)', '① 一键卡渲（先选中模型，再点这个按钮）'),
    ('2. Projected Shadow (the model casting onto itself)', '② 投影阴影（人物落在自己身上的影子）'),
    ('3. Glow (highlight bloom, optional)', '③ 泛光（亮部辉光，可选）'),
    ('3D View > N Panel > Toon', '3D视图 > N 面板 > Toon'),
    ('4. Eyes (see through the fringe, optional)', '4. 眼透（透过刘海看见眼睛，可选）'),
    ('5. Advanced (outline / eye shadow / sphere / detail normal)', '⑤ 进阶设置（描边 / 目影 / 球面 / 细节法线）'),
    ('; skipped %s', '；跳过 %s'),
    ('Add Detail Normal', '加细节法线'),
    ('Add Glow', '添加泛光'),
    ('Add Specular', '加高光'),
    ('Additive Sphere Strength', '加算球面强度'),
    ('Alpha Mix', 'Alpha 混合'),
    ('Apply', '应用'),
    ('Apply Additive Sphere Strength', '应用加算球面强度'),
    ('Apply Contrast', '应用反差'),
    ('Apply Detail Normal', '应用细节法线'),
    ('Apply Glow Preset', '套用泛光预设'),
    ('Apply Outline Settings', '应用描边设置'),
    ('Apply Toon Preset', '应用卡渲预设'),
    ('Aura', '外发光'),
    ('Base Alpha Mix', 'Base Alpha 混合'),
    ('Base Color', '底色'),
    ('Base UV', '底色 UV'),
    ('Brightness', '亮度'),
    ('Color', '颜色'),
    ('Contrast', '反差'),
    ('Cool', '冷调'),
    ('Current: %s', '当前：%s'),
    ('Damage', '损毁'),
    ('Depth', '深度'),
    ('Detail Color', '细节色'),
    ('Detail Normal', '细节法线'),
    ('Detail Normal (generated)', '细节法线（现算）'),
    ('Detail Normal (hair / metal)', '细节法线（头发/金属）'),
    ('Detail Normal Strength', '细节法线强度'),
    ('Detail Normal UV', '细节法线 UV'),
    ('Detail Normal x View', '细节法线 · 视线'),
    ('Detail Sharpness', '细节集中'),
    ('Detail Strength', '细节强度'),
    ('Displace', '置换'),
    ('Displace output -> Subtract', '置换输出 → 相减'),
    ('Emission', '自发光'),
    ('Emission x Gain', '自发光 × 增益'),
    ('Endfield Glow', '终末地泛光'),
    ('Eye Material', '眼瞳材质'),
    ('Eyebrow Material', '眉毛材质'),
    ('Eyelash Material', '睫毛材质'),
    ('Eyes (see through the fringe)', '眼透（透过刘海看见眼睛）'),
    ('Face Material', '脸部材质'),
    ('Fringe Shadow', '刘海阴影'),
    ('Front Hair Material', '前发材质'),
    ('Front Hair Outline', '前发描边'),
    ('Gain', '增益'),
    ('Game Glow Presets', '游戏泛光预设'),
    ('Genshin Glow', '原神泛光'),
    ('Geometry', '几何数据'),
    ('Gradient UV', '渐变 UV'),
    ('Group Inputs', '组输入'),
    ('Group Outputs', '组输出'),
    ('Hair Material', '头发材质'),
    ('Hair Outline', '头发描边'),
    ('Hair Shadow', '头发阴影'),
    ('Hue', '色调'),
    ('INCOMPLETE', '★不齐'),
    ('Image', '图像'),
    ('Level', '色阶'),
    ('Levels', '色阶数'),
    ('Live Preview', '实时显示'),
    ('Live Preview (show it in the 3D view)', '实时显示（在 3D 视图里直接看效果）'),
    ('MISSING', '★不在'),
    ('MMD Edge Preview', 'MMD 边缘预览'),
    ('MMD Set Eye Shadow', 'MMD 设置目影'),
    ('MMD edge preview failed (%s)', 'MMD 边缘预览失败(%s)'),
    ('MMD edge preview: %d', 'MMD 边缘预览 %d 个'),
    ('MMT_Shadow_Beauty', 'MMT投影阴影_Beauty'),
    ('Main Shading', '主着色'),
    ('Material Names (fix them here if the detection is wrong)', '材质名（认错了在这里改）'),
    ('Math', '运算'),
    ('Math.001', '运算.001'),
    ('Math.002', '运算.002'),
    ('Math.003', '运算.003'),
    ('Math.004', '运算.004'),
    ('Math.005', '运算.005'),
    ('Math.006', '运算.006'),
    ('Math.007', '运算.007'),
    ('Math.008', '运算.008'),
    ('Math.009', '运算.009'),
    ('Math.010', '运算.010'),
    ('Math.011', '运算.011'),
    ('MikuMikuToon Base', 'MikuMikuToon 底色'),
    ('MikuMikuToon Glow', 'MikuMikuToon 泛光'),
    ('MikuMikuToon Gradient', 'MikuMikuToon 渐变'),
    ('MikuMikuToon Projected Shadow', 'MikuMikuToon投影阴影'),
    ('MikuMikuToon Sphere', 'MikuMikuToon 球面'),
    ('MikuMikuToon Toon', 'MikuMikuToon 卡渲'),
    ('MikuMikuToon integrity damage', 'MikuMikuToon 完整性损毁'),
    ('MikuMikuToon integrity manifest: SHA-256 of the top-level .py files and of the toon assets. Generated by tools/package_mmt_toon.py or tools/install_mmt_toon.py.', 'MikuMikuToon 完整性清单：顶层 .py + 卡渲资产的 SHA-256。由 tools/package_mmt_toon.py 或 tools/install_mmt_toon.py 生成。'),
    ('MikuMikuToon: panel draw error, see the console', 'MikuMikuToon：面板绘制出错，详见控制台'),
    ('Mix', '混合'),
    ('Mode', '模式'),
    ('Mosaic Size', '马赛克块大小'),
    ('NONE AT ALL', '★一个都没有'),
    ('NOT ATTACHED', '★没挂上'),
    ('Outline Color', '轮廓色'),
    ('Outline Colour', '描边颜色'),
    ('Outline Edge', '轮廓边缘'),
    ('Outline Light', '轮廓光'),
    ('Outline Mix', '轮廓混合'),
    ('Outline Strength', '轮廓强度'),
    ('Outline Thickness', '描边粗细'),
    ('Outline Width', '轮廓宽度'),
    ('Per-model falloff (recommended)', '按模型收力（推荐）'),
    ('Print Self-Check Report', '打印自检报告'),
    ('Projected Shadow', '投影阴影'),
    ('Re-detect Materials', '重新认材质'),
    ('Remove Edge Preview', '删除边缘预览'),
    ('Remove Glow', '移除泛光'),
    ('Renders go through the Video Sequencer (%d strips): the compositor is skipped,', '出图走序列编辑器（%d 个片段）：合成器被整条跳过，'),
    ('Replace [Model] Materials', '替换【模型】材质'),
    ('Replace a Single [Material]', '替换单个【材质】'),
    ('Reroute', '转接点'),
    ('Sample Distance', '采样距离'),
    ('Sample Distance (1080p pixels)', '采样距离（1080p 像素）'),
    ('Sample X', '采样X'),
    ('Sample Y', '采样Y'),
    ('Saturation', '饱和度'),
    ('See Through (0 = off, 1 = fully visible)', '透出程度（0 = 不看透，1 = 完全可见）'),
    ('Separate Color', '分离颜色'),
    ('Set Eye Shadow', '设置目影'),
    ('Shading', '着色'),
    ('Shadow -> Group Output', '阴影 → 组输出'),
    ('Shadow Color', '阴影色'),
    ('Shadow Strength', '阴影强度'),
    ('Size', '大小'),
    ('Softness', '柔化'),
    ('Softness (blur around the eyes, 0 = sharp)', '柔化（眼睛周围的模糊，0 = 清晰）'),
    ('Specular Color', '高光色'),
    ('Specular Edge', '高光边缘'),
    ('Specular Sharpness', '高光集中'),
    ('Specular Strength', '高光强弱'),
    ('Sphere Strength', '球面强度'),
    ('Sphere UV', '球面 UV'),
    ('Steps', '级数'),
    ('Strength', '强度'),
    ('Subtex UV', '副纹理 UV'),
    ('Tangent Space -> World', '切线空间 → 世界'),
    ('Threshold', '阈值'),
    ('Toon Mode', '卡渲模式'),
    ('Toon Shading', '卡渲'),
    ('Shadow Toon (EEVEE lights and shadows)', '阴影（EEVEE 光照）'),
    ('Shadow Toon (EEVEE shadows)', '阴影（EEVEE 打光）'),
    ('Shadow Color', '阴影颜色'),
    ('Shadow Threshold', '阴影阈值'),
    ('Shadow Softness', '阴影柔化'),
    ('Shadow on Face', '脸部阴影'),
    ('Cycles Toon', 'Cycles 卡渲'),
    ('Fix Cycles Overlaps', '修复 Cycles 重叠层'),
    ('Cycles overlays', 'Cycles 重叠层'),
    ('Shadow Lit Color', '阴影亮部颜色'),
    ('Toon shading for MMD / FBX models: reads the native materials, one-click apply, outline, eye shadow, glow.', 'MMD / FBX 模型一键卡渲：原生读取材质、一键套用、描边、目影、泛光。'),
    ('Transparent', '透明'),
    ('Transparent -> Separate Color', '透明 → 分离颜色'),
    ('Transparent 2', '透明 2'),
    ('Transparent alpha -> Displace', '透明 alpha → 置换'),
    ('Turn Off', '关掉'),
    ('Turn Off Eyes', '关掉眼透'),
    ('Turn Off Projected Shadow', '关掉投影阴影'),
    ('Turn Off Sequencer', '关掉序列编辑器'),
    ('Use One Outline Colour', '统一描边颜色'),
    ('Value', '明度'),
    ('Vector -> Displace Offset', '向量 → 置换位移'),
    ('Warm Night', '夜色暖'),
    ('X Offset', 'X 偏移'),
    ('Y Offset', 'Y 偏移'),
    ('Zenless Glow', '绝区零泛光'),
    ('[MikuMikuToon]     GPL v3 allows modification and redistribution; this only damages the image, it does not stop the render.', '[MikuMikuToon]     GPL v3 允许修改与再分发；这里只损毁画面，不阻止渲染。'),
    ('[MikuMikuToon]     an official zip always ships %s; this copy is missing it or it does not match.', '[MikuMikuToon]     正版 zip 里一定带 %s；这个副本没有或对不上。'),
    ('[MikuMikuToon]     changed the code yourself and want normal renders back: run tools/install_mmt_toon.py again, or repackage with tools/package_mmt_toon.py (both recompute the manifest).', '[MikuMikuToon]     自己改了代码想恢复正常出图：重跑 tools/install_mmt_toon.py，或用 tools/package_mmt_toon.py 重新打包（都会重算清单）。'),
    ('[MikuMikuToon]     reason: %s', '[MikuMikuToon]     原因：%s'),
    ('[MikuMikuToon]     the light and the damage are kept up to date by the main-thread watchdog (one tick every %.2f s); integrity: %s (%s)', '[MikuMikuToon]     光照与损毁由主线程看门狗保持最新（每 %.2f 秒一拍）；完整性：%s（%s）'),
    ('[MikuMikuToon]     when the check fails **the image gets damaged** (pixelated + crushed colour): this is the only setting, it cannot be relaxed.', '[MikuMikuToon]     校验不过时**画面会被损毁**（像素化+压色）：唯一档位，没有可放宽的选项。'),
    ('[MikuMikuToon] [!] integrity check FAILED: %s', '[MikuMikuToon] [!] 完整性校验未通过：%s'),
    ('[MikuMikuToon] additive sphere strength x%.2f applied to %d materials', '[MikuMikuToon] 加算球面强度 ×%.2f 应用到 %d 个材质'),
    ('[MikuMikuToon] auto exposure failed: %s', '[MikuMikuToon] 自适应曝光失败：%s'),
    ('[MikuMikuToon] auto exposure: %s', '[MikuMikuToon] 自适应曝光：%s'),
    ('[MikuMikuToon] auto exposure: brightness %.2f -> %.2f (clipped %s)', '[MikuMikuToon] 自适应曝光：亮度 %.2f -> %.2f（爆白 %s）'),
    ('[MikuMikuToon] cannot schedule the delayed self-check (%s), running it right away instead', '[MikuMikuToon] 排不了延迟自检（%s），改成立刻自检'),
    ('[MikuMikuToon] cannot set the Glare socket %s: %s', '[MikuMikuToon] Glare 插座 %s 设不上：%s'),
    ('[MikuMikuToon] cannot set the Scale node %s: %s', '[MikuMikuToon] 缩放节点 %s 设不上：%s'),
    ('[MikuMikuToon] cannot write preset entry %s: %s', '[MikuMikuToon] 预设项 %s 写不进去：%s'),
    ('[MikuMikuToon] cleared the credit stamp left by an older version', '[MikuMikuToon] 已清掉旧版留下的署名 stamp'),
    ('[MikuMikuToon] cleared the credit stamp left by an older version before the render', '[MikuMikuToon] 渲染前清掉了旧版留下的署名 stamp'),
    ('[MikuMikuToon] contrast %.2f applied to %d materials (%d old groups skipped)', '[MikuMikuToon] 反差 %.2f 应用到 %d 个材质（跳过 %d 个旧着色组）'),
    ('[MikuMikuToon] damage handling failed: %s', '[MikuMikuToon] 损毁处理失败：%s'),
    ('[MikuMikuToon] damage node group: the mix node has no factor socket, so the damage stays fully applied (it is only wired up when the check fails anyway)', '[MikuMikuToon] 损毁节点组：混合节点没有系数插座，损毁会一直生效（好在只在校验不过时才接进来）'),
    ('[MikuMikuToon] detail normal %s', '[MikuMikuToon] 细节法线 %s'),
    ('[MikuMikuToon] detail normal wired: %d materials (strength %.2f)', '[MikuMikuToon] 细节法线已接线：%d 个材质（强度 %.2f）'),
    ('[MikuMikuToon] detail normal: %s computed (%s | %s)', '[MikuMikuToon] 细节法线：%s 现算完成（%s ｜ %s）'),
    ('[MikuMikuToon] detail normal: cannot compute %s (%s)', '[MikuMikuToon] 细节法线：%s 算不了（%s）'),
    ('[MikuMikuToon] detail normal: cannot read the texture data (%s): %s', '[MikuMikuToon] 细节法线：贴图数据读不出来（%s）：%s'),
    ('[MikuMikuToon] detail normal: cannot set the color space (%s)', '[MikuMikuToon] 细节法线：色彩空间设不上（%s）'),
    ('[MikuMikuToon] detail normal: deleting the image failed %s (%s)', '[MikuMikuToon] 细节法线：删图失败 %s（%s）'),
    ('[MikuMikuToon] detail normal: reading the base color texture failed: %s', '[MikuMikuToon] 细节法线：读底色贴图失败：%s'),
    ('[MikuMikuToon] failed to attach render_pre: %s', '[MikuMikuToon] 挂载 render_pre 失败：%s'),
    ('[MikuMikuToon] failed to attach the watchdog: %s', '[MikuMikuToon] 挂载看门狗失败：%s'),
    ('[MikuMikuToon] failed to build property %s: %s', '[MikuMikuToon] 构造属性 %s 失败：%s'),
    ('[MikuMikuToon] failed to clear %s: %s', '[MikuMikuToon] 清 %s 失败：%s'),
    ('[MikuMikuToon] failed to clear the old credit: %s', '[MikuMikuToon] 清理旧署名失败：%s'),
    ('[MikuMikuToon] failed to draw control %s (skipping this row): %s', '[MikuMikuToon] 画控件 %s 失败（跳过这一行）：%s'),
    ('[MikuMikuToon] failed to re-attach the render pre-handler from the panel: %s', '[MikuMikuToon] 面板里补挂渲染前处理器失败：%s'),
    ('[MikuMikuToon] failed to register %s (skipping this one, registering the rest): %s -> %s', '[MikuMikuToon] 注册%s失败（跳过这一项，继续注册其余的）：%s -> %s'),
    ('[MikuMikuToon] failed to register property %s: %s', '[MikuMikuToon] 注册属性 %s 失败：%s'),
    ('[MikuMikuToon] failed to remove render_pre: %s', '[MikuMikuToon] 摘除 render_pre 失败：%s'),
    ('[MikuMikuToon] failed to remove the old render_pre handler: %s', '[MikuMikuToon] 摘除旧的 render_pre 处理器失败：%s'),
    ('[MikuMikuToon] failed to remove the outline modifier: %s', '[MikuMikuToon] 删描边修改器失败：%s'),
    ('[MikuMikuToon] failed to remove the watchdog: %s', '[MikuMikuToon] 摘除看门狗失败：%s'),
    ('[MikuMikuToon] failed to set the view transform: %s', '[MikuMikuToon] 视图变换设置失败：%s'),
    ('[MikuMikuToon] failed to sync the projected shadow before the render: %s', '[MikuMikuToon] 渲染前同步投影阴影失败：%s'),
    ('[MikuMikuToon] failed to unregister %s: %s -> %s', '[MikuMikuToon] 注销%s失败：%s -> %s'),
    ('[MikuMikuToon] failed to write %s (skipped): %s', '[MikuMikuToon] 写 %s 失败（跳过）：%s'),
    ('[MikuMikuToon] image damage: %s', '[MikuMikuToon] 画面损毁：%s'),
    ('[MikuMikuToon] integrity check passed: %s', '[MikuMikuToon] 完整性校验通过：%s'),
    ('[MikuMikuToon] main-thread watchdog attached (syncs the light / damage every %.2f s)', '[MikuMikuToon] 主线程看门狗已挂上（每 %.2f 秒对一次光照 / 损毁）'),
    ('[MikuMikuToon] outline: %s (thickness %.3f)', '[MikuMikuToon] 描边：%s（粗细 %.3f）'),
    ('[MikuMikuToon] outline: applied to %d places (%d objects), width %.3f (MMD default 0.08) | colour %s', '[MikuMikuToon] 描边：套到 %d 处（%d 个对象），粗细 %.3f（MMD 原始 0.08）｜颜色 %s'),
    ("[MikuMikuToon] outline: cleared the shell off %d vertices marked 'no outline' in MMD", '[MikuMikuToon] 描边：按 MMD 的「不画描边」标记清掉 %d 个顶点的壳'),
    ('[MikuMikuToon] panel draw error (caught, the panel stays visible): %s', '[MikuMikuToon] 面板绘制出错（已兜住，面板不会消失）：%s'),
    ('[MikuMikuToon] pre-render handler skipped: no scene available (scene=%r)', '[MikuMikuToon] 渲染前处理器跳过：拿不到 scene（scene=%r）'),
    ('[MikuMikuToon] pre-render handling failed: %s', '[MikuMikuToon] 渲染前处理失败：%s'),
    ('[MikuMikuToon] preset entry %s maps to a socket of type %s, skipped', '[MikuMikuToon] 预设项 %s 对应的插座是 %s 类型，跳过'),
    ('[MikuMikuToon] rebuilding the UV group (the old sphere UV maths was wrong)', '[MikuMikuToon] 重建 UV 组（旧版球面 UV 算法是错的）'),
    ('[MikuMikuToon] removed %d non-toon nodes (only mmt_* and the output remain in the material tree)', '[MikuMikuToon] 已删除非卡渲节点 %d 个（材质树只剩 mmt_* 与输出）'),
    ('[MikuMikuToon] removing the damage node failed: %s', '[MikuMikuToon] 摘除损毁节点失败：%s'),
    ('[MikuMikuToon] render pre-handler attached (render_pre, persistent)', '[MikuMikuToon] 渲染前处理器已挂上（render_pre，persistent）'),
    ('[MikuMikuToon] restoring the wiring failed: %s', '[MikuMikuToon] 恢复接线失败：%s'),
    ('[MikuMikuToon] self-check report (v%s)', '[MikuMikuToon] 自检报告（v%s）'),
    ('[MikuMikuToon] self-check: %s', '[MikuMikuToon] 自检：%s'),
    ('[MikuMikuToon] setting the damage strength failed: %s', '[MikuMikuToon] 损毁强度设置失败：%s'),
    ('[MikuMikuToon] switching the compositor to GPU failed (the image is unaffected): %s', '[MikuMikuToon] 合成器切 GPU 失败（画面不受影响）：%s'),
    ('[MikuMikuToon] the damage strength socket is of type %s, cannot write a number', '[MikuMikuToon] 损毁强度插座是 %s 类型，写不了数值'),
    ('[MikuMikuToon] the glow group image input has nothing connected; removing the glow no longer guesses the upstream (the render layer is left as is)', '[MikuMikuToon] 泛光组的「图像」入口没接东西，移除泛光时不再猜上游（渲染层保持原样）'),
    ('[MikuMikuToon] the pre-render handler is running on the render job thread (GUI render, scene %s): it writes nothing at all this time (see mmt_compat.off_main_thread).', '[MikuMikuToon] 渲染前处理器跑在渲染作业线程上（GUI 出图，场景 %s）：这次一个字节都不写（见 mmt_compat.off_main_thread）。'),
    ('[MikuMikuToon] the read-only pre-render check failed: %s', '[MikuMikuToon] 渲染前只读核对失败：%s'),
    ('[MikuMikuToon] the self-check itself raised (this does not affect normal use): %s', '[MikuMikuToon] 自检本身出错了（不影响使用）：%s'),
    ('[MikuMikuToon] the toon group is from an older version (missing %s | extra %s); renaming it aside and rebuilding a new group', '[MikuMikuToon] 卡渲组是旧版（少 %s ｜ 多 %s），已改名让位、重建一个新组'),
    ('[MikuMikuToon] the watchdog tick raised (it will retry on the next tick): %s', '[MikuMikuToon] 看门狗这一拍出错（下一拍还会再试）：%s'),
    ('[MikuMikuToon] this Blender has no bpy.app.handlers.persistent; the pre-render handler does not survive a factory reset (opening the Toon panel re-attaches it)', '[MikuMikuToon] 这个 Blender 没有 bpy.app.handlers.persistent；渲染前处理器活不过工厂重置（打开 Toon 面板时会补挂）'),
    ("[MikuMikuToon] this Blender has no bpy.app.timers: the light is no longer synced automatically on GUI renders (the 'Apply' button in the panel and background -b still work)", '[MikuMikuToon] 这个 Blender 没有 bpy.app.timers：GUI 出图时光照不会再自动同步（面板上点「应用」、后台 -b 都照旧）'),
    ('[MikuMikuToon] view transform -> Standard', '[MikuMikuToon] 视图变换 -> 标准'),
    ('[MikuMikuToon] watchdog: %s', '[MikuMikuToon] 看门狗：%s'),
    ('[MikuMikuToon] watchdog: cleared the credit stamp left by an older version in scene %s', '[MikuMikuToon] 看门狗：清掉了场景 %s 里旧版留下的署名 stamp'),
    ('[MikuMikuToon] watchdog: damage handling failed: %s', '[MikuMikuToon] 看门狗损毁处理失败：%s'),
    ('[MikuMikuToon] watchdog: failed to clear the old credit: %s', '[MikuMikuToon] 看门狗清理旧署名失败：%s'),
    ('[MikuMikuToon] watchdog: failed to sync the projected shadow: %s', '[MikuMikuToon] 看门狗同步投影阴影失败：%s'),
    ('[MikuMikuToon] watchdog: the integrity check failed: %s', '[MikuMikuToon] 看门狗完整性核对失败：%s'),
    ('[MikuMikuToon] watchdog: the projected shadow is up to date (scene %s)', '[MikuMikuToon] 看门狗：投影阴影已跟上（场景 %s）'),
    ('add the aura', '叠上外发光'),
    ('added a shadow mask (%s): white on %s - no shadows on the face or hair', '补了一张不受影遮罩（%s）：%s 上写白 —— 脸上和头发上都不落影子'),
    ('added to the image', '加到画面上'),
    ('additive', '加算'),
    ('additive sphere strength set to x%.2f: %d materials', '加算球面强度已设为 ×%.2f：%d 个材质'),
    ('advanced settings expanded', '进阶设置展开'),
    ('all green', '全部正常'),
    ('all operators present', '操作符全了'),
    ('all scene properties present', '场景属性全了'),
    ("applied '%s': %d materials", '已套用「%s」：%d 个材质'),
    ("applied '%s': %s%s", '已套用「%s」：%s%s'),
    ('attached', '已挂上'),
    ('auto exposure: %s', '自适应曝光：%s'),
    ('auto-detects the materials, applies the toon shading and turns on the outline (edge preview)', '会自动认材质、贴卡渲、开描边（边缘预览）'),
    ('base x material base', '底色 × 材质底色'),
    ('brought under %.0f%%', '已压到 %.0f%% 以下'),
    ('built outlines on %d meshes', '自建描边 %d 个网格'),
    ('built outlines: %d', '自建描边 %d 个'),
    ('cannot build the compositor node tree', '无法建立合成器节点树'),
    ('cannot create either compositor mix node (MixRGB or ShaderNodeMix)', '合成器的混合节点 MixRGB 与 ShaderNodeMix 都建不出来'),
    ('cannot link the projected shadow: %s', '投影阴影接不上：%s'),
    ('cannot read %s: %s', '%s 读不出来：%s'),
    ('cannot recognise the face / hair materials - no shadow mask written, shadows will land on the face and hair', '认不出脸 / 头发材质 —— 不受影遮罩没写，脸上和头发上都会落影子'),
    ('canvas downsample', '画面降采样'),
    ('changed: %s', '被改：%s'),
    ('checks whether the panel / operators / scene properties / render pre-handler are all present and prints the full report to the system console', '检查面板 / 操作符 / 场景属性 / 渲染前处理器是否都在，并把完整报告打到系统控制台'),
    ('class', '类'),
    ('clipped %.1f%% (limit %.0f%%); brightness left alone', '爆白 %.1f%%（不超过 %.0f%%），亮度不用动'),
    ('clipped %.1f%% -> brightness %.2f -> %.2f (%s)', '爆白 %.1f%% → 亮度 %.2f → %.2f（%s）'),
    ('complete', '齐全'),
    ('contrast set to %.2f: %d materials', '反差已设为 %.2f：%d 个材质'),
    ('contrast set to %.2f: %d materials (%d old groups need a One-Click Toon re-run)', '反差已设为 %.2f：%d 个材质（%d 个旧着色组需要重跑一键卡渲）'),
    ('could not tame it for this model (%s); using the original %.2f', '没能按模型收力（%s），用原值 %.2f'),
    ('crush to black', '压到黑'),
    ('damage failed: %s', '损毁失败：%s'),
    ('damage failed: cannot get the compositor tree', '损毁失败：拿不到合成器树'),
    ('damage failed: cannot get the compositor tree (%s)', '损毁失败：拿不到合成器树（%s）'),
    ('damage failed: the node group could not be built', '损毁失败：节点组建不起来'),
    ('degenerate (light facing straight towards or away from the camera)', '退化（光正对/正背镜头）'),
    ('desaturate', '去饱和'),
    ('detail normal is off: the links were removed and the generated image deleted', '细节法线已关：连线摘掉，现算的图也删了'),
    ('detail normal is on but no hair or metal material was recognised, nothing was wired', '细节法线开着，但没认出头发/金属材质，一个都没接'),
    ('detail normal wired: %d materials (strength %.2f)', '细节法线已接线：%d 个材质（强度 %.2f）'),
    ('disk', '磁盘'),
    ('edge preview added: %d meshes', '边缘预览已加：%d 个网格'),
    ('emission RGB (after gain)', '自发光 RGB（× 增益后）'),
    ('emission downsample', '自发光降采样'),
    ('emission x gain + specular', '自发光 × 增益 + 高光'),
    ("expand the '5. Advanced' section of the panel", '展开面板上的「⑤ 进阶设置」一块'),
    ('exposure measurement failed (no image rendered)', '量曝光失败（没渲出图）'),
    ('exposure measurement failed: %s', '量曝光失败：%s'),
    ('exposure not measured (%s); keeping brightness %.2f', '没量成曝光（%s），亮度保持 %.2f'),
    ('extra: %s', '多出：%s'),
    ('eye shadow materials set: %d', '目影材质已设置：%d 个'),
    ('eyes are wired, but no eye material was recognised - fix the names below and press Eyes again', '已经接上线，但没认出眼睛材质 —— 在下面改好名字后再按一次「眼透」'),
    ('eyes linked (%d inputs): %d eye materials, %d hair materials', '眼透已接上（%d 路输入）：%d 个眼睛材质，%d 个头发材质'),
    ('eyes turned off (%d nodes removed)', '眼透已关掉（移除 %d 个节点）'),
    ('failed to compute the screen direction: %s', '算屏幕方向失败：%s'),
    ('failed to create the shadow mask AOV: %s', '建不受影遮罩 AOV 失败：%s'),
    ('failed to delete the old group (building a new one anyway): %s', '删旧组失败（继续新建）：%s'),
    ('failed to draw control %s (skipping this row): %s', '画控件 %s 失败（跳过这一行）：%s'),
    ('failed to read the original blend value (skipping the restore): %s', '读透明混合的原值失败（跳过还原）：%s'),
    ('failed to read the projected shadow state (drawing the panel anyway): %s', '查投影阴影状态失败（面板照画）：%s'),
    ('failed to recognise materials by name: %s', '按名字认材质失败：%s'),
    ('failed to record the original blend value (turning it off may not restore it): %s', '记透明混合的原值失败（关掉时可能还不了原）：%s'),
    ('failed to remove the projected shadow: %s', '摘投影阴影失败：%s'),
    ('failed to remove the shadow mask: %s', '摘不受影遮罩失败：%s'),
    ('failed to restore the transparency blend: %s', '还原透明混合失败：%s'),
    ('failed to restore the transparency pass: %s', '还原透明通道失败：%s'),
    ('failed to wire the see-through: %s', '眼透接线失败：%s'),
    ('failed to write %s: %s', '写 %s 失败：%s'),
    ("failed to write '%s' on the node: %s", '往节点写「%s」失败：%s'),
    ("failed to write the Vector Math factor (using Blender's own default): %s", '写 Vector Math 的乘数失败（用 Blender 自己的默认值）：%s'),
    ("failed to write the constant %s[%d] (using Blender's own default): %s", '写常量 %s[%d] 失败（用 Blender 自己的默认值）：%s'),
    ('failed to write the node after the knob changed: %s', '旋钮改动后写节点失败：%s'),
    ('failed to write the shadow mask on %s (skipped): %s', '往 %s 上写不受影遮罩失败（跳过）：%s'),
    ('fell back to the material tree: %s', '退用材质树里的 %s'),
    ('game glow presets expanded', '游戏泛光预设展开'),
    ('generate a detail normal map from the base texture and feed it into the additive layer only (flat colour areas are untouched). Off by default', '从底色贴图现算一张细节法线图，只喂加法层（平涂的色块不动）。默认关'),
    ('glow added (strength %.2f): %s; tune strength/threshold/size/aura/gain on the compositor node', '泛光已添加（强度 %.2f）：%s；合成器里的节点可调 强度/阈值/大小/外发光/增益'),
    ('glow measurement failed (%s); strength kept at %s', '量泛光失败（%s），强度保持 %s'),
    ('glow measurement failed (no image rendered)', '量泛光失败（没渲出图）'),
    ('glow preset applied: %s', '泛光已套用 %s'),
    ('glow upsample', '泛光升采样'),
    ("hit 'Add Glow' to make highlights bloom", '想让高光/亮部发光就点「添加泛光」'),
    ("hit 'Projected Shadow' to compute self-occlusion along the key light", '点「投影阴影」按主光方向算自身遮挡'),
    ('hit the floor %.2f', '已到下限 %.2f'),
    ('how far the base colour is pushed towards its own square: 0 = flat MMD look, 0.35 = the default punch. does not read the light, so it cannot fight the projected shadow', '底色往「底色²」推多少：0 = MMD 原样的平铺底色，0.35 = 默认力度。这一层不看光，所以不会跟投影阴影打架'),
    ('how much the eyes seen through the hair are blurred (0 = sharp, 1 = the softest)', '透过头发看到的眼睛模糊程度（0 = 清晰，1 = 最柔）'),
    ('how strongly the projected shadow is blended back into the image. 0 = invisible', '投影阴影染回画面的力度。0 = 看不见'),
    ('image - threshold', '图像 - 阈值'),
    ("in the projected shadow group the '%s' link cannot be made in this Blender version (different sockets), skipped", '投影阴影节点组里「%s」这条线在这个 Blender 版本上接不了（插座不同），跳过'),
    ('leave this alone if the render is fine; expand the triangle on the left to tweak it', '出图没问题就别动这里；想调点左边的三角展开'),
    ('linked, but the scene has no light (SUN/AREA/SPOT/POINT), so there is no shadow for now', '接上了，但场上没有灯（SUN/AREA/SPOT/POINT），影子暂时不出现'),
    ('linked: the light faces straight towards or away from the camera, the shadow will be very faint', '接上了：光正对/正背镜头，影子会很淡'),
    ('make the eyes and brows show through the hair: writes the three masks, builds the compositor group and wires it in', '让眼睛和眉毛透过头发显示：写三张遮罩、搭好合成器节点组并接上线'),
    ('manifest verified (%d files)', '清单核对通过（%d 个文件）'),
    ('material names expanded', '材质名展开'),
    ('missing socket %s', '缺插座 %s'),
    ('missing: %s', '丢失：%s'),
    ('multiplicative', '乘算'),
    ('no base color texture', '没有底色贴图'),
    ('no camera in the scene, cannot measure the exposure', '场景里没有相机，量不了曝光'),
    ('no camera in the scene, cannot measure the glow (strength left at default)', '场景里没有相机，量不了泛光（强度保持默认）'),
    ('no character in frame (camera framing?)', '画面里没有角色（相机没框住？）'),
    ('no character in frame while measuring the glow (camera framing?), strength kept at %s', '量泛光时画面里没有角色（相机没框住？），强度保持 %s'),
    ('no eye material recognised yet - press Eyes again', '还没认出眼睛材质 —— 再按一次「眼透」'),
    ('no eye material recognised, nothing to see through', '没认出眼睛材质，没有可透出的东西'),
    ('no glow found outside the silhouette (only %d pixels), strength kept at %s', '剪影外量不到光（只找到 %d 个像素），强度保持 %s'),
    ('no glow in the scene (click Add Glow first)', '场景里没有泛光（先点「添加泛光」）'),
    ('no glow node in the scene (strength left at default)', '场景里没有泛光节点（强度保持默认）'),
    ('no hair material recognised: the fringe shadow will be empty', '没认出头发材质：刘海阴影会是空的'),
    ('no hair or metal hint in the name', '名字里没有头发/金属线索'),
    ('no hair or metal material recognised (by name and MMD sphere mode), nothing was wired', '没认出头发/金属材质（看名字与 MMD 球面模式），一个都没接'),
    ('no light in the scene, add a sun (SUN) first', '场上没有灯，先加一盏太阳（SUN）'),
    ('no light in the scene: there will be no shadow, add a sun first', '场上没有灯：影子会不见，先加一盏太阳'),
    ('no material can be outlined', '没有可描边的材质'),
    ('no material recognised (the material names are not the usual MMD ones)', '没认出材质（材质名不是 MMD 常见的叫法）'),
    ("no material with 'eye shadow' in its name was found", '没找到名字里带「目影」的材质'),
    ('no node tree', '没有节点树'),
    ('no shadow on the face or hair (materials outside the mask)', '脸和头发上不落影子（挡在遮罩外的材质）'),
    ('no such glow preset: %s', '没有这个泛光预设：%s'),
    ('no toon group to adjust (run toon shading first)', '没有可调的卡渲组（先一键卡渲）'),
    ('no usable Combine Color node in the compositor', '合成器里没有可用的「合并颜色」节点'),
    ('none', '无'),
    ('none of these node types exist in this Blender version: %s', '这些节点类型在本版本都不存在：%s'),
    ('not damaged (%s)', '不损毁（%s）'),
    ('not damaged (%s), but removing the damage node failed (see the error above)', '不损毁（%s），但摘除损毁节点失败（看上面的报错）'),
    ('not damaged (%s); the previous damage node was removed and the wiring restored', '不损毁（%s），已把上次的损毁节点摘掉并还原接线'),
    ('not found: %s', '找不到 %s'),
    ('not measured', '没量成'),
    ('not toon shaded yet (the MikuMikuToon shading group is missing)', '还没卡渲（找不到 MikuMikuToon 着色组）'),
    ('off = each material keeps the edge_color that came with the model; on = all of them use the colour picked below', '关 = 每个材质用模型自带的 edge_color；开 = 全部用下面选的颜色'),
    ('on 4.5 the Displace X/Y Scale is still 0.0 (the shadow is always 0 pixels)', '4.5 上置换的 X/Y Scale 还是 0.0（阴影恒为 0 像素）'),
    ('one click: read the native MMD materials, apply the toon preset, build the MMD edge preview. A failing step is reported on its own and does not affect the others', '一次点完：读 MMD 原生材质套卡渲预设、生成 MMD 边缘预览。失败的一步会单独提示，不影响其它步骤'),
    ('operator', '操作符'),
    ('outline re-applied: thickness %.2f | colour %s', '描边已重套：粗细 %.2f ｜颜色 %s'),
    ('panel class', '面板类'),
    ('per-model auto exposure', '按模型自适应曝光'),
    ('per-model auto exposure (highlights are not clipped)', '按模型自适应曝光（亮部不削顶）'),
    ('per-model falloff', '按模型收力'),
    ('present', '在'),
    ('projected shadow is already on (key light: %s)', '投影阴影已经开着（主光：%s）'),
    ('projected shadow linked (key light %s, %d input sockets)', '投影阴影已接上（主光 %s，%d 个输入插座）'),
    ('projected shadow removed (%d nodes)', '投影阴影已摘掉（%d 个节点）'),
    ('projected shadow sync: %d nodes | key light %s | screen direction %s', '投影阴影同步：节点 %d 个 ｜ 主光 %s ｜ 屏幕方向 %s'),
    ('recognised: %s', '认出了：%s'),
    ('remove the see-through nodes and restore the hair and the view layer', '移除眼透节点，并把头发与视图层还原'),
    ('removed: %s', '已删除：%s'),
    ('render pre-handler', '渲染前处理器'),
    ('reused from the image library: %s', '复用图片库里的 %s'),
    ('reused from the material tree: %s', '复用材质树里的 %s'),
    ('run the compositor in the 3D view while you work (renders are not affected)', '在 3D 视图里跑合成器，方便边调边看（不影响出图）'),
    ('scene property', '场景属性'),
    ('select a model first', '先选中模型'),
    ('select a model first (MMD or FBX, object mode), or switch the mode to a single material', '先选中模型（MMD 或 FBX 都行，物体模式），或者把模式切到单个材质'),
    ('select an MMD model first (object mode), or switch the mode to a single material', '先选中 MMD 模型（物体模式），或者把模式切到单个材质'),
    ('select the meshes to outline in object mode', '先在物体模式下选中要描边的网格'),
    ('sequencer turned off (%d strips were in the way): renders go through the compositor again', '序列编辑器已关掉（原来有 %d 个片段挡着）：出图重新经过合成器'),
    ('sidebar tab', '侧栏页签'),
    ('sigma %.1f/%.1f | max slope %.1f deg', 'σ=%.1f/%.1f ｜ 最大倾角 %.1f 度'),
    ('silhouette tint', '剪影染色'),
    ('size / 9', '大小 ÷ 9'),
    ('space / region', '空间/区域'),
    ('sphere layer (%s)', '球面层（%s）'),
    ('sphere mode %d but the name is unrecognized (skin and eyes may use it too, skipped to be safe)', '球面模式 %d 但名字认不出（皮肤/眼睛也可能是这个模式，保守跳过）'),
    ('sphere strength x%.2f', '球面强度 ×%.2f'),
    ('strength of the MMD sphere mode 2 layer (additive: glitter / metal / rhinestone). 1.00 = the same as MMD', 'MMD 球面模式 2（加算：闪粉/金属/水钻）那一层的强度。1.00 = 与 MMD 同强度'),
    ('strength of the additive light in the detail normal layer', '细节法线那一层加法光的强度'),
    ('tamed to %.2f for this model (auto %.2f x %.1f; original %.2f)', '按这个模型收到 %.2f（自动值 %.2f × %.1f；原值 %.2f）'),
    ("the band width is the 'Sample Distance' (default 30; larger is wider)", '带子宽窄看「采样距离」（默认 30；调大更宽）'),
    ('the character covers %d pixels', '角色 %d 个像素'),
    ('the colour the image is multiplied by under the shadow (blue-grey = the toon look in the dark areas)', '影子落上去之后画面乘的颜色（偏蓝灰 = 卡渲的暗部观感）'),
    ('the compositor has no output socket', '合成器没有输出插槽'),
    ('the eyes and brows can show through the fringe, with a shadow band', '眼睛和眉毛可以透过刘海显示，并带一条阴影带'),
    ('the format of %s is %r, this version only accepts %r', '%s 的格式是 %r，本版只认 %r'),
    ('the glow group has no strength input', '泛光组没有「强度」输入'),
    ('the glow group is out of date (no strength input)', '泛光组是旧版（没有「强度」输入）'),
    ('the group node has no image socket', '组节点上没有图像插槽'),
    ("the model's own", '用模型自带的'),
    ('the normal map could not be computed', '法线图算不出来'),
    ("the operator mikumikutoon.one_click was not registered (the 'Toon Shading' button will not work)", '操作符 mikumikutoon.one_click 没注册上（「一键卡渲」按钮会失效）'),
    ('the panel class MIKUMIKUTOON_PT_panel was not registered', '面板类 MIKUMIKUTOON_PT_panel 没注册上'),
    ('the panel has no bl_category (it will not appear in any sidebar tab)', '面板没有 bl_category（不会出现在任何侧栏页签里）'),
    ('the panel is not in the 3D view sidebar (it is in %s)', '面板的位置不是 3D 视图的侧栏（现在是 %s）'),
    ('the per-game glow presets appear here once you do', '点完这里会出现各游戏的泛光预设'),
    ('the projected shadow group has no output socket', '投影阴影节点组没有输出插座'),
    ('the projected shadow group is missing an input socket: %s', '投影阴影节点组少了一个输入插座：%s'),
    ('the projected shadow group uses an old formula (%s), deleting and rebuilding it', '投影阴影节点组是旧算式（%s），删掉重搭'),
    ('the projected shadow node was not linked (compositor tree wrong?)', '没接上投影阴影节点（合成器树不对？）'),
    ('the render layer has no depth socket (use_pass_z did not take effect on the view layer), the projected shadow cannot be computed', '渲染层没有深度插座（视图层上 use_pass_z 没生效），投影阴影算不出来'),
    ('the rendered image was damaged (%s, compositor %s)', '已损毁画面（%s，合成器 %s）'),
    ('the scene has no glow node', '场景里没有泛光节点'),
    ('the scene has no outline to remove (neither the MMD edge preview nor a built outline)', '场景里没有可删的描边（MMD 边缘预览或自建描边都没有）'),
    ('the scene property %s was not registered (its row disappears from the panel)', '场景属性 %s 没注册上（面板上对应那一行会消失）'),
    ('the selected meshes already have the edge preview', '选中的网格都已经有边缘预览了'),
    ('the selected meshes contain no MMD model (the outline reads the MMD material edge colour)', '选中的网格里没有 MMD 模型（描边要读 MMD 材质的描边色）'),
    ('the self-check found problems; the full report was printed to the system console (Window -> Toggle System Console)', '自检发现问题；完整报告已打到系统控制台（窗口 → 切换系统控制台）'),
    ('the self-check is all green; the full report was printed to the system console', '自检全部正常；完整报告已打到系统控制台'),
    ('the sequencer is not in the way', '序列编辑器没在挡路'),
    ('the shadow mask (%s) is not linked into the group (shadows will land on the face and hair)', '不受影遮罩（%s）没接进组里（脸和头发上都会落影子）'),
    ('the texture is only %dx%d, too small', '贴图只有 %dx%d，太小'),
    ('the transparency pass (%s) is not linked into the group (this formula counts occlusion with it)', '透明通道（%s）没接进组里（这条算式靠它数遮挡）'),
    ("the view layer's transparent pass", '视图层的透明通道'),
    ('the whole image has alpha 0', '整张图的 alpha 都是 0'),
    ('there is no before_render on render_pre (the damage and the light sync will not run)', 'render_pre 上没有 before_render（损毁与光照同步不会生效）'),
    ('these materials still use an old shading group: run One-Click Toon again to get the contrast knob', '这些材质还是旧的着色组：重跑一次一键卡渲就有「反差」这一档了'),
    ('thickness of the MMD outline (inner shell)', 'MMD 描边（内勾壳）的粗细'),
    ('toon shaded: %s', '已卡渲：%s'),
    ('toon shading applied: %s', '已一键卡渲：%s'),
    ('the selected mesh has no material - assign one first', '选中的模型没有材质，先给它一个材质再按'),
    ("the selected material has no node tree - turn on 'Use Nodes' first", '选中的材质没有节点树，先勾上「使用节点」'),
    ('the selected material is not toonable - it may already be a toon material', '选中的材质不用卡渲（可能已经是卡渲材质）'),
    ('toon shading failed: %s', '卡渲没成功：%s'),
    ('two radii added', '两个半径相加'),
    ('uniform %s', '统一 %s'),
    ('unreadable: %s', '读不了：%s'),
    ('using the base texture from the node tree', '用节点树上的底色贴图'),
    ('x Brightness', '× 亮度'),
    ('x Detail Strength', '× 细节强度'),
    ('x Hue', '× 色调'),
    ('x Outline Strength', '× 轮廓强度'),
    ('x Specular Strength', '× 高光强弱'),
    ('| panel in 3D view N -> %s', '｜面板在 3D 视图 N → %s'),
)


CONTEXTS = ("*", "", None, "Operator", "Tooltip")


LANGUAGE = "zh_HANS"

LANGUAGE_HANT = "zh_HANT"

PAIRS = PAIRS + (

    ("1. One click", "1. 一键卡渲"),
    ("select the model, press it once, done", "选中模型，点一次就好"),
    ("keep highlights from clipping", "自动压曝光，高光不过曝"),
    ("2. Common (three sliders)", "2. 常用（三个滑竿）"),
    ("Light / shadow contrast", "明暗对比"),
    ("Outline thickness", "描边粗细"),
    ("See eyes through the hair", "眼睛透过刘海"),
    ("Apply Look", "应用外观"),
    ("drag any slider, then press it once", "拖完滑竿点一下这里"),
    ("3. Advanced (only if you know why)", "3. 高级（知道再点开）"),
    ("press 'Add Glow' to make highlights bloom", "点“添加泛光”让高光发亮"),
)


PAIRS = PAIRS + (
    ("2. Common", "2. 常用"),
    ("Eye-through", "眼透设置"),
    ("Glow Settings", "泛光设置"),
    ("Brightness", "亮度"),
    ("Colour", "颜色"),
    ("Remove Glow", "移除泛光"),
    ("Outline Thickness", "描边粗细"),
    ("Outline Settings", "描边设置"),
)


PAIRS = PAIRS + (
    ("Eye-through Settings", "眼透设置"),
    ("Glow colour / brightness", "泛光颜色 / 亮度"),
)


PAIRS = PAIRS + (
    ("Shadows on the whole body", "阴影覆盖：全身"),
    ("Shadow coverage: face only / whole body (default: face only)",
     "阴影覆盖：仅脸部 / 全身（默认仅脸部）"),
)


PAIRS = PAIRS + (
    ("Enable / Rebuild Outlines", "启用/重建描边"),
    ("Remove Outlines", "移除描边"),
    ("Geometry Nodes", "几何节点"),
    ("classic Solidify", "经典实体化"),
    ("the outline did not build: 0 modifier on %d mesh(es) | width %.4f | adaptive %s",
     "描边未生成：%d 个网格上 0 个修改器 ｜ 宽度 %.4f ｜ 自适应 %s"),
    ("the outline hull is thinner than 0.1 mm: %d hull(s), thinnest %.6f m",
     "描边壳过薄（< 0.1 毫米）：%d 个壳，最薄 %.6f 米"),
    ("the outline did not follow the switch: %d of %d hull(s) are %s",
     "描边未跟随模式切换：%d / %d 个壳仍是 %s"),
    ("outline rebuilt: %d hull(s), shell %.6f m | %s",
     "描边已重建：%d 个壳，壳厚 %.6f 米 ｜ %s"),
    ("outlines removed: %d", "描边已移除：%d 个"),
    ("no mesh to outline: select the model first", "没有可描边的网格：请先选中模型"),
)


TRANSLATIONS = {
    code: {(context, english): chinese
           for english, chinese in PAIRS
           for context in CONTEXTS}
    for code in (LANGUAGE, LANGUAGE_HANT)
}


def _supported(languages):
    known = set(getattr(bpy.app.translations, "locales", ()) or ())
    if not known:
        return dict(languages)
    return {code: table for code, table in languages.items() if code in known}


def ensure_interface_translation():
    try:
        preferences = bpy.context.preferences
        view = getattr(preferences, "view", None)
        if view is None or not hasattr(view, "use_translate_interface"):
            return False
        if getattr(bpy.app.translations, "locale", "")[:2].lower() != "zh":
            return False
        if getattr(view, "use_translate_interface", True):
            return False
        view.use_translate_interface = True
        return True
    except Exception as error:
        print("[MikuMikuToon] could not check the interface translation switch: %s" % (error,))
        return False


def draw_hint(layout):
    try:
        view = bpy.context.preferences.view
        if bpy.app.translations.locale[:2].lower() != "zh":
            return
        if getattr(view, "use_translate_interface", True):
            return
        layout.label(text="Interface translation is off, so add-on text stays English: "
                          "Preferences > Interface > Translation > Interface", icon="INFO")
    except Exception:
        return


def register(module_name):
    try:
        bpy.app.translations.register(module_name, _supported(TRANSLATIONS))
        ensure_interface_translation()
        return True
    except Exception as error:
        print("[MikuMikuToon] registering translations failed: %s" % error)
        return False


def unregister(module_name):
    try:
        bpy.app.translations.unregister(module_name)
        return True
    except Exception:
        return False

PAIRS = PAIRS + (
    ("Others", "其它"),
    ('Copy "Render: BVan"', "复制渲染：BVan"),
    ("Copied", "已复制"),
    ("Close", "关闭"),
    ("MikuMikuToon Credits", "MikuMikuToon 借物表"),
    ("MikuMikuToon needs an update", "MikuMikuToon 需要更新"),
    ("Support", "赞助支持"),
    ("Check for Updates", "检查更新"),
    ("Update Page", "更新页面"),
    ("Clear Update Cache", "清除更新缓存"),
    ("❤ Support", "❤ 赞助支持"),
    ("Your support is what keeps this add-on updated and maintained.",
     "你的支持就是我更新 / 维护插件的动力。"),
    ("❤ Open Afdian · Support", "❤ 打开爱发电 · 赞助支持"),
    ("Save .txt", "保存 .txt"),
    ('Render finished - credit "Render: BVan"', "本次渲染完成：请注明渲染 BVan"),
    ("This build is outdated - the render will be damaged (click to see)",
     "版本过旧，输出会被损坏（点此查看）"),
    ("Version %s", "版本 %s"),
    ("Latest %s", "最新 %s"),
    ("unknown", "未知"),
)


# 追加过的对表必须重建，否则上面那个字典永远带不上后来的条目。
TRANSLATIONS = {
    code: {(context, english): chinese
           for english, chinese in PAIRS
           for context in CONTEXTS}
    for code in (LANGUAGE, LANGUAGE_HANT)
}


# ---- 4.2.0 UI rework: first screen, folds, live knobs, rim light mask ----
PAIRS = PAIRS + (
    ("MikuMikuToon Toon", "MikuMikuToon 卡渲"),
    ("Core switches", "核心总开关"),
    ("Shadow Toon (EEVEE shadows)", "阴影卡通（EEVEE 阴影）"),
    ("Shadow Toon (EEVEE lights and shadows)", "阴影卡通（EEVEE 灯光与阴影）"),
    ("Cycles Toon", "Cycles 卡渲"),
    ("Fix Cycles Overlaps", "修复 Cycles 重叠"),
    ("Shadow Color", "阴影颜色"),
    ("Shadow Lit Color", "受光颜色"),
    ("Shadow Threshold", "阴影阈值"),
    ("Shadow Softness", "阴影柔化"),
    ("Shadow SSS (warm band)", "阴影 SSS（暖色带）"),
    ("Shadow on Face", "脸部阴影"),
    ("Auto Bake & Use Face SDF", "一键自动烘焙并使用面部 SDF"),
    ("Contrast", "对比度"),
    ("Additive Sphere Strength", "叠加球面强度"),
    ("Rim Light Mask (EEVEE + Cycles)", "轮廓补光遮罩（EEVEE + Cycles）"),
    ("Rim Light Mask", "轮廓补光遮罩"),
    ("Adaptive Outline (Geometry Nodes)", "自适应描边（几何节点）"),
    ("classic Solidify hull (works on any build)", "经典实体化外壳（任何版本都能用）"),
    ("the adaptive outline switch is not registered", "自适应描边开关未注册"),
    ("Use One Outline Colour", "统一描边颜色"),
    ("Outline Colour", "描边颜色"),
    ("Toon Mode", "卡通模式"),
    ("Toon Shading", "卡通渲染"),
    ("Detail Normal (hair / metal)", "细节法线（头发 / 金属）"),
    ("Detail Tuning", "细节微调"),
    ("Strength", "强度"),
    ("Scale", "缩放"),
    ("Gain", "增益"),
    ("Set Eye Shadow", "设置眼影"),
)


# 追加过的对表必须重建，否则上面那个字典永远带不上后来的条目。
TRANSLATIONS = {
    code: {(context, english): chinese
           for english, chinese in PAIRS
           for context in CONTEXTS}
    for code in (LANGUAGE, LANGUAGE_HANT)
}


def text_of(message, *args):
    """先翻译格式串再填参数，否则 'Version %s' 永远命中不上。"""
    try:
        translated = bpy.app.translations.pgettext_iface(message)
    except Exception:
        translated = message
    if args:
        try:
            return translated % args
        except Exception:
            return message % args
    return translated


# ---- 4.2.0 UI rework: the sphere slider explains why it is greyed out ----
_EXTRA_PAIRS = (
    ("no MMD sphere map on the selected materials: additive sphere strength has nothing to drive",
     "所选材质没有 MMD 球面贴图：叠加球面强度没有可驱动的对象"),
)

for _english, _chinese in _EXTRA_PAIRS:
    for _code in (LANGUAGE, LANGUAGE_HANT):
        for _context in CONTEXTS:
            TRANSLATIONS.setdefault(_code, {})[(_context, _english)] = _chinese


# ---- 4.2.0 default policy: classic Solidify first, the adaptive GN hull is opt-in ----
_EXTRA_PAIRS = (
    ("Outline Settings (classic Solidify by default)", "描边设置（默认经典 Solidify）"),
    ("default: classic Solidify hull (works on any build)", "默认：经典 Solidify 外壳（任何版本都能用）"),
    ("experimental: the Geometry Nodes hull follows the camera; untick to go back to the classic Solidify shell",
     "可选实验特性：几何节点外壳随摄像机变化；取消勾选即回到经典 Solidify 外壳"),
    ("Adaptive Outline (Geometry Nodes)", "自适应描边（几何节点 · 实验）"),
    ("Render finished - credit “Render: BVan”", "本次渲染完成：请注明渲染 BVan"),
    ("so glow does not show up in renders.", "所以泛光不会出现在渲染结果里。"),
    ("Renders go through the Video Sequencer (%d strips): the compositor is skipped,",
     "渲染走视频序列编辑器（%d 个片段）：合成器被跳过，"),
    ("Faces 颜2/颜3/颜4: on some models they cover the eye white; turn on and click one-click again",
     "颜2/颜3/颜4：部分模型会挡住眼白；勾选后重点一次一键卡渲"),
)

for _english, _chinese in _EXTRA_PAIRS:
    for _code in (LANGUAGE, LANGUAGE_HANT):
        for _context in CONTEXTS:
            TRANSLATIONS.setdefault(_code, {})[(_context, _english)] = _chinese


# ---- face SDF: character-adapted 9-angle anime face shadow mask ----
_EXTRA_PAIRS = (
    ("auto-calibrate and bake a character-matched 9-angle Face SDF shadow mask, "
     "enable toon shadows, and bind it immediately. Restore Original Model removes it",
     "按角色脸型一键自动校准并烘焙 9 角度面部 SDF 阴影贴图，开启卡通阴影并立即绑定生效；还原原始模型可一键清除"),
    ("baked - the toon shadow now follows the SDF mask", "已烘焙：卡通阴影现在跟随 SDF 遮罩"),
    ("baked face SDF on %d mesh(es), applied to %d, Shadow Mask = 1.0",
     "已烘焙 %d 个网格的面部 SDF，应用到 %d 个，Shadow Mask = 1.0"),
    ("face SDF module is not available: %s: %s", "面部 SDF 模块不可用：%s：%s"),
    ("no mesh object to bake: select a face mesh first", "没有可烘焙的网格：请先选中脸部网格"),
    ("face SDF bake failed: %s: %s", "面部 SDF 烘焙失败：%s：%s"),
    ("face SDF could not be applied on %s", "以下物体的面部 SDF 未能应用：%s"),
    ("the shadow node group is not built yet, run One-Click Toon first",
     "阴影节点组还没建好，请先点一次一键卡渲"),
    ("Face SDF on %d mesh(es)", "面部 SDF（%d 个网格）"),
)

for _english, _chinese in _EXTRA_PAIRS:
    for _code in (LANGUAGE, LANGUAGE_HANT):
        for _context in CONTEXTS:
            TRANSLATIONS.setdefault(_code, {})[(_context, _english)] = _chinese

