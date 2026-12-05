# -*- coding: utf-8 -*-
"""ui/panel.py —— 无编号版面板：按用途分成 6 段，只有控件。

设计：
    建模     来源 / 生成 / 整理
    体型     宏参数 + 按部位的身体滑条
    捏脸     按部位的面部滑条 + 批量操作
    绑定     控制骨架 / 显示 / 物理
    权重     体检 + 一键链 + 单步 + 形变补正
    终检     跑终检

约定：
    * 标题里不写序号、不写提示、不写报错；
    * 每块各自 try/except，一块出问题不影响同面板其它控件（错误只进控制台）；
    * 默认只展开「建模」，其余折叠，避免侧栏一打开就是一屏滑条。
"""

import bpy
import traceback

CATEGORY = "管线"


def _safe(fn, box, label):
    try:
        fn(box)
    except Exception:                                  # noqa: BLE001
        print(f"[panel:{label}] 绘制失败：")
        traceback.print_exc()


def _lr_items(items, drawn):
    """把 _L/_R 成对条目合成一行（返回 [(左侧条目, 右侧条目|None)]）。"""
    out, i = [], 0
    while i < len(items):
        e = items[i]
        key = e["key"]
        if key in drawn:
            i += 1
            continue
        if (key.endswith("_L") and i + 1 < len(items)
                and items[i + 1]["key"] == key[:-2] + "_R"):
            out.append((e, items[i + 1]))
            drawn.add(items[i + 1]["key"])
            i += 2
            continue
        out.append((e, None))
        i += 1
    return out


def _pair_title(label):
    """「左臂肌肉」→「臂肌肉」：成对滑条共用的小标题。"""
    for pre in ("左", "右"):
        if label.startswith(pre):
            return label[1:]
    return label


def _draw_sliders(box, sc, items, drawn):
    for left, right in _lr_items(items, drawn):
        if right is None:
            box.prop(sc, "rp_model_" + left["key"], text=left["label"], slider=True)
            continue
        # 成对：先写清调什么，再并排放左右两个滑条
        box.label(text=_pair_title(left["label"]))
        row = box.row(align=True)
        row.prop(sc, "rp_model_" + left["key"], text="左", slider=True)
        row.prop(sc, "rp_model_" + right["key"], text="右", slider=True)


class RP_PT_main(bpy.types.Panel):
    bl_label = "管线工具"
    bl_idname = "RP_PT_main"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        pass


# ---------------------------------------------------------------- 建模
class RP_PT_model(bpy.types.Panel):
    bl_label = "建模"
    bl_idname = "RP_PT_model"
    bl_parent_id = "RP_PT_main"
    bl_order = 1
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        sc = context.scene
        col = self.layout.column(align=True)

        def _source(box):
            box.prop(sc, "rp_model_source", text="来源")
            if sc.rp_model_source == "asset":
                box.prop(sc, "rp_asset_path", text=".blend")
            box.prop(sc, "rp_model_mode", text="模式")
            box.operator("rp.model_sources", text="列出可用来源", icon='FILEBROWSER')

        def _generate(box):
            op = box.operator("rp.make_vrm_human", text="★ 生成 / 导入模型", icon='MESH_DATA')
            op.mode = sc.rp_model_mode
            op.source = sc.rp_model_source
            op.gender = sc.rp_model_gender
            op.muscle = sc.rp_model_muscle
            op.weight = sc.rp_model_weight
            op.height = sc.rp_model_height
            op.age = sc.rp_model_age
            op.race = sc.rp_model_race
            op.cupsize = sc.rp_model_cupsize
            op.asset_path = sc.rp_asset_path

        def _convert(box):
            row = box.row(align=True)
            row.operator("rp.split_materials", text="拆材质", icon='MATERIAL')
            row.operator("rp.clean_white_model", text="白模清理", icon='BRUSH_DATA')
            box.operator("rp.make_mmd_model", text="转 MMD 标准骨", icon='EXPORT')

        _safe(_source, col.box(), "来源")
        _safe(_generate, col.box(), "生成")
        _safe(_convert, col.box(), "整理")


# ---------------------------------------------------------------- 体型
class RP_PT_body(bpy.types.Panel):
    bl_label = "体型"
    bl_idname = "RP_PT_body"
    bl_parent_id = "RP_PT_main"
    bl_order = 2
    bl_options = {"DEFAULT_CLOSED"}
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        from ..ops import phenotype_catalog as CAT
        sc = context.scene
        female = sc.rp_model_gender == "female"
        col = self.layout.column(align=True)

        def _preset(box):
            row = box.row(align=True)
            row.prop(sc, "rp_preset_name", text="名")
            row.operator("rp.preset_save", text="存", icon='FILE_TICK')
            row = box.row(align=True)
            row.operator("rp.preset_load", text="载入预设", icon='IMPORT')
            row.operator("rp.preset_delete", text="", icon='TRASH')
            try:
                from ..ops.preset_ops import thumb_image, list_presets
                names = list_presets()
                if names:
                    img = thumb_image(names[0])
                    if img is not None:
                        box.template_preview(img, show_buttons=False)
            except Exception:
                pass

        def _base(box):
            box.prop(sc, "rp_model_gender", text="性别")
            if female:
                box.prop(sc, "rp_model_cupsize", text="胸部", slider=True)
            r1 = box.row(align=True)
            r1.prop(sc, "rp_model_muscle", text="肌肉", slider=True)
            r1.prop(sc, "rp_model_weight", text="体重", slider=True)
            r2 = box.row(align=True)
            r2.prop(sc, "rp_model_height", text="身高", slider=True)
            r2.prop(sc, "rp_model_age", text="年龄", slider=True)
            box.prop(sc, "rp_model_race", text="人种")
            box.prop(sc, "rp_model_strength", text="塑形强度", slider=True)
            adv = box.box()
            adv.label(text="部位倍率（只加强某一块）")
            r = adv.row(align=True)
            r.prop(sc, "rp_boost_leg", text="腿")
            r.prop(sc, "rp_boost_arm", text="臂")
            r = adv.row(align=True)
            r.prop(sc, "rp_boost_torso", text="躯干")
            r.prop(sc, "rp_boost_hip", text="臀髋")
            r = adv.row(align=True)
            r.prop(sc, "rp_boost_belly", text="腹部")
            r.prop(sc, "rp_boost_bust", text="胸")
            r = adv.row(align=True)
            r.prop(sc, "rp_boost_hand", text="手")
            r.prop(sc, "rp_boost_foot", text="脚")

        def _bulge(box):
            box.label(text="膨胀 / 紧缩修改器（不改 target，可移除）")
            r = box.row(align=True)
            r.prop(sc, "rp_bulge_region", text="")
            r.prop(sc, "rp_bulge_focus", text="")
            box.prop(sc, "rp_bulge_amount", text="强度（负=紧缩）", slider=True)
            r = box.row(align=True)
            r.prop(sc, "rp_bulge_round", text="球化", slider=True)
            r.prop(sc, "rp_bulge_smooth", text="平滑")
            box.prop(sc, "rp_bulge_use_center", text="用中心手柄（可拖动）")
            if sc.rp_bulge_use_center:
                r = box.row(align=True)
                r.prop(sc, "rp_bulge_side", text="侧")
                r.prop(sc, "rp_bulge_band", text="带宽", slider=True)
                box.prop(sc, "rp_bulge_follow", text="跟随中心")
                r = box.row(align=True)
                c = r.operator("rp.bulge_center", text="⊕ 定中心")
                c.side = sc.rp_bulge_side
                sp = r.operator("rp.bulge_snap", text="⇱ 吸附骨")
                sp.side = sc.rp_bulge_side
                rf = r.operator("rp.bulge_refresh", text="↻ 刷新")
                rf.region = sc.rp_bulge_region
                rf.side = sc.rp_bulge_side
            r = box.row(align=True)
            op = r.operator("rp.limb_bulge", text="＋ 应用")
            op.region = sc.rp_bulge_region
            op.focus = sc.rp_bulge_focus
            op.amount = sc.rp_bulge_amount
            op.roundness = sc.rp_bulge_round
            op.smooth_iter = sc.rp_bulge_smooth
            op.use_center = sc.rp_bulge_use_center
            op.band = sc.rp_bulge_band
            op.side = sc.rp_bulge_side
            op.mode = "add"
            op2 = r.operator("rp.limb_bulge", text="× 移除")
            op2.region = sc.rp_bulge_region
            op2.mode = "remove"
            r = box.row(align=True)
            r.prop(sc, "rp_bulge_template", text="模板")
            t1 = r.operator("rp.bulge_template_load", text="套用")
            t1.name = sc.rp_bulge_template
            t2 = r.operator("rp.bulge_template_save", text="存")
            t2.name = sc.rp_bulge_template
            r.operator("rp.bulge_template_delete", text="", icon='TRASH').name = sc.rp_bulge_template

        _safe(_preset, col.box(), "体型/预设")
        _safe(_base, col.box(), "体型/基础")
        _safe(_bulge, col.box(), "体型/膨胀")

        drawn = set()
        for group in CAT.GROUPS:
            items = CAT.entries(group, female, face=False)
            if not items:
                continue
            box = col.box()
            box.label(text=group)
            _safe(lambda b, it=items, g=group: _draw_sliders(b, sc, it, drawn), box, f"体型/{group}")


# ---------------------------------------------------------------- 捏脸
class RP_PT_face(bpy.types.Panel):
    bl_label = "捏脸"
    bl_idname = "RP_PT_face"
    bl_parent_id = "RP_PT_main"
    bl_order = 3
    bl_options = {"DEFAULT_CLOSED"}
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        from ..ops import phenotype_catalog as CAT
        sc = context.scene
        col = self.layout.column(align=True)

        def _batch(box):
            row = box.row(align=True)
            row.operator("rp.face_reset", text="全部归 0.5", icon='LOOP_BACK')
            row.operator("rp.face_mirror", text="左 → 右", icon='MOD_MIRROR')

        _safe(_batch, col.box(), "捏脸/批量")

        drawn = set()
        for group in CAT.FACE_GROUPS:
            items = CAT.entries(group, face=True)
            if not items:
                continue
            box = col.box()
            box.label(text=group)
            _safe(lambda b, it=items, g=group: _draw_sliders(b, sc, it, drawn), box, f"捏脸/{group}")


# ---------------------------------------------------------------- 绑定
class RP_PT_rig(bpy.types.Panel):
    bl_label = "绑定"
    bl_idname = "RP_PT_rig"
    bl_parent_id = "RP_PT_main"
    bl_order = 4
    bl_options = {"DEFAULT_CLOSED"}
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        sc = context.scene
        col = self.layout.column(align=True)

        def _rig(box):
            row = box.row(align=True)
            row.prop(sc, "rp_rig_tier", text="规模")
            row.prop(sc, "rp_rig_gap", text="间距")
            adv = box.box()
            adv.prop(sc, "rp_rig_custom", text="自定义")
            row2 = adv.row(align=True)
            row2.enabled = sc.rp_rig_custom
            row2.prop(sc, "rp_rig_fingers", text="手指")
            row2.prop(sc, "rp_rig_jiggle", text="抖动")
            row2.prop(sc, "rp_rig_physics", text="物理")
            op = box.operator("rp.build_rig", text="★ 建控制骨架", icon='BONE_DATA')
            op.tier = sc.rp_rig_tier
            op.gap = sc.rp_rig_gap
            op.custom = sc.rp_rig_custom
            op.fingers = sc.rp_rig_fingers
            op.jiggle = sc.rp_rig_jiggle
            op.physics = sc.rp_rig_physics

        def _display(box):
            box.prop(sc, "rp_bone_view", text="显示")

        def _physics(box):
            r0 = box.row(align=True)
            r0.prop(sc, "rp_physics_feel", text="手感")
            r0.prop(sc, "rp_physics_preset", text="")
            r1 = box.row(align=True)
            r1.prop(sc, "rp_physics_type", text="")
            r1.prop(sc, "rp_physics_shape", text="")
            r2 = box.row(align=True)
            r2.prop(sc, "rp_physics_size", text="尺寸")
            r3 = box.row(align=True)
            r3.prop(sc, "rp_physics_mass", text="质量")
            r3.prop(sc, "rp_physics_friction", text="摩擦")
            r3.prop(sc, "rp_physics_bounce", text="弹性")
            r4 = box.row(align=True)
            r4.prop(sc, "rp_physics_group", text="碰撞组")
            r4.prop(sc, "rp_physics_joints", text="补关节")
            box.prop(sc, "rp_physics_clear", text="先清空已有刚体/关节")
            box.prop(sc, "rp_physics_bind", text="联动骨骼（播时间轴就能动）")
            box.prop(sc, "rp_physics_anchor", text="锚定骨链根节")
            r7 = box.row(align=True)
            r7.prop(sc, "rp_physics_stiffness", text="关节刚度")
            r7.prop(sc, "rp_physics_taper", text="软化")
            r7.prop(sc, "rp_physics_limit", text="摆角")
            op = box.operator("rp.add_physics_mmd", text="★ 加刚体", icon='PHYSICS')
            op.feel = sc.rp_physics_feel
            op.preset = sc.rp_physics_preset
            op.rigid_type = sc.rp_physics_type
            op.shape = sc.rp_physics_shape
            op.size = sc.rp_physics_size
            op.mass = sc.rp_physics_mass
            op.friction = sc.rp_physics_friction
            op.bounce = sc.rp_physics_bounce
            op.group = sc.rp_physics_group
            op.add_joints = sc.rp_physics_joints
            op.clear_existing = sc.rp_physics_clear
            op.bind_bones = sc.rp_physics_bind
            op.anchor_root = sc.rp_physics_anchor
            op.joint_stiffness = sc.rp_physics_stiffness
            op.joint_taper = sc.rp_physics_taper
            op.joint_limit_deg = sc.rp_physics_limit
            act = context.active_object
            col_name = ""
            if act is not None:
                col = act.users_collection[0] if act.users_collection else None
                col_name = col.name if col else ""
            op.collection = col_name
            r5 = box.row(align=True)
            r5.operator("rp.physics_display", text="刚体线框", icon='HIDE_OFF')
            r5.operator("rp.physics_audit", text="物理自检", icon='CHECKMARK')
            r6 = box.row(align=True)
            o1 = r6.operator("rp.physics_preview", text="模拟 60 帧", icon='PLAY')
            o1.mode, o1.frames = "simulate", 60
            o2 = r6.operator("rp.physics_preview", text="烘焙", icon='REC')
            o2.mode, o2.frames = "bake", 60
            o3 = r6.operator("rp.physics_preview", text="清缓存", icon='X')
            o3.mode = "free"
            btn = box.operator("rp.make_bone_chain", text="★ 建骨链（头发/裙摆）", icon='BONE_DATA')
            btn.segments = 4
            btn.direction = 'inherit'
            btn.add_physics = True
            btn.mirror = sc.rp_chain_mirror
            box.prop(sc, "rp_chain_mirror", text="左右镜像建链")

        _safe(_rig, col.box(), "绑定/骨架")
        _safe(_display, col.box(), "绑定/显示")
        _safe(_physics, col.box(), "绑定/物理")


# ---------------------------------------------------------------- 权重
class RP_PT_checks(bpy.types.Panel):
    bl_label = "权重"
    bl_idname = "RP_PT_checks"
    bl_parent_id = "RP_PT_main"
    bl_order = 5
    bl_options = {"DEFAULT_CLOSED"}
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        sc = context.scene
        col = self.layout.column(align=True)

        def _check(box):
            row = box.row(align=True)
            row.prop(sc, "rp_check_mode", text="")
            op = row.operator("rp.check_deform", text="★ 检查", icon='PLAY')
            op.mode = sc.rp_check_mode
            row2 = box.row(align=True)
            row2.operator("rp.inspect_scene", text="场景", icon='SCENE_DATA')
            row2.operator("rp.audit_actions", text="动作", icon='ACTION')
            o = row2.operator("rp.mark_hotspots", text="热点", icon='MESH_UVSPHERE')
            o.action = "create"

        def _fix(box):
            box.operator("rp.quick_fix_weights", text="★ 一键修权重", icon='PLAY')
            row = box.row(align=True)
            row.prop(sc, "rp_weight_step", text="")
            op = row.operator("rp.weight_step", text="执行", icon='CHECKMARK')
            op.step = sc.rp_weight_step
            op = row.operator("rp.weight_step", text="预览", icon='ZOOM_IN')
            op.step = sc.rp_weight_step
            op.dry_run = True

        def _correct(box):
            row = box.row(align=True)
            row.operator("rp.finger_corrective", text="建键", icon='ADD')
            row.operator("rp.update_finger_corrective", text="写值", icon='FILE_REFRESH')
            row.operator("rp.limb_corrective", text="肩肘膝", icon='BONE_DATA')

        def _chain_w(box):
            box.operator("rp.chain_weights", text="★ 刷骨链权重（头发/裙摆）", icon='MOD_VERTEX_WEIGHT')

        _safe(_check, col.box(), "权重/体检")
        _safe(_fix, col.box(), "权重/修复")
        _safe(_chain_w, col.box(), "权重/骨链")
        _safe(_correct, col.box(), "权重/补正")


# ---------------------------------------------------------------- 终检
class RP_PT_preflight(bpy.types.Panel):
    bl_label = "终检"
    bl_idname = "RP_PT_preflight"
    bl_parent_id = "RP_PT_main"
    bl_order = 6
    bl_options = {"DEFAULT_CLOSED"}
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        col = self.layout.column(align=True)
        row = col.box().row(align=True)
        row.operator("rp.preflight", text="★ 跑终检", icon='CHECKMARK')
        op = row.operator("rp.preflight", text="", icon='FILE_REFRESH')
        op.refresh = True
        row2 = col.box().row(align=True)
        row2.operator("rp.physics_audit", text="★ 物理自检", icon='PHYSICS')


CLASSES = (RP_PT_main, RP_PT_model, RP_PT_body, RP_PT_face, RP_PT_rig,
           RP_PT_checks, RP_PT_preflight)


def _guard_draw(cls):
    orig = cls.draw

    def draw(self, context):
        try:
            orig(self, context)
        except Exception as exc:                       # noqa: BLE001
            box = self.layout.box()
            box.alert = True
            box.label(text=f"{type(exc).__name__}: {str(exc)[:70]}", icon='ERROR')

    cls.draw = draw
    return cls


for _name, _obj in list(globals().items()):
    if _name.startswith("RP_PT_") and isinstance(_obj, type) and issubclass(_obj, bpy.types.Panel):
        _guard_draw(_obj)
