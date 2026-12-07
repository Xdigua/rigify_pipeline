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

# 摘要行用的中文动作名（避免出现 "rp.xxx" 或笼统的"完成"）
_OP_LABEL = {
    "rp.make_vrm_human": "生成角色",
    "rp.workflow_run": "一键流程",
    "rp.rig_prebend": "预弯烘焙",
    "rp.prebend_reset": "还原预弯",
    "rp.align_ground": "贴地对齐",
    "rp.build_ik_rig": "建 IK 控制层",
    "rp.build_rig": "建 FK 骨架",
    "rp.ik_switch": "IK/FK 切换",
    "rp.physics_auto": "一键上刚体",
    "rp.physics_audit": "物理自检",
    "rp.rig_twist": "加扭转骨",
    "rp.rig_pose": "应用姿态",
    "rp.pose_toggle": "A/T 切换",
    "rp.pose_check": "姿态体检",
    "rp.rig_normalize": "归正",
    "rp.rig_fix_standard": "补 65 骨",
    "rp.rig_audit_standard": "检查 65 骨",
    "rp.rig_rigify_layer": "接 Rigify",
    "rp.make_bone_chain": "建骨链",
    "rp.physics_merge_roots": "合并 MMD 根",
}


def _sec(col, text):
    """画一条分区标题（只占一行文字，不加按钮）。"""
    try:
        col.row(align=True).label(text="▍" + text)
    except Exception:
        pass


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
                r = box.row(align=True)
                r.operator("rp.asset_list", text="列出对象", icon='VIEWZOOM')
                n = len(__import__("json").loads(sc.get("rp_asset_names") or "[]"))
                r.label(text=(f"{n} 个对象" if n else "未列出"))
                box.prop(sc, "rp_asset_pick", text="对象")
                r2 = box.row(align=True)
                r2.operator("rp.asset_import", text="导入选中", icon='IMPORT')
                r2.operator("rp.asset_import_all", text="全部导入", icon='DUPLICATE')
            box.prop(sc, "rp_model_mode", text="模式")
            box.operator("rp.model_sources", text="列出可用来源", icon='FILEBROWSER')

        def _generate(box):
            box.prop(sc, "rp_gen_pose", text="姿态")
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
            op.pose = sc.rp_gen_pose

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
            t1.scale = sc.rp_bulge_scale
            t2 = r.operator("rp.bulge_template_save", text="存")
            t2.name = sc.rp_bulge_template
            r.operator("rp.bulge_template_delete", text="", icon='TRASH').name = sc.rp_bulge_template
            box.prop(sc, "rp_bulge_scale", text="模板强度", slider=True)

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
    bl_label = "骨架"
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

        def _bind(box):
            box.operator("rp.rig_from_mesh", text="★ 给模型建骨架（模型→骨架）",
                         icon='OUTLINER_OB_ARMATURE')
            r = box.row(align=True)
            r.operator("rp.build_rig", text="建 FK 骨架", icon='ARMATURE_DATA')
            r.operator("rp.build_ik_rig", text="建 IK 骨架", icon='CON_ARMATURE')
            box.operator("rp.bind_rig", text="绑定到模型", icon='LINKED')
            r2 = box.row(align=True)
            r2.operator("rp.rig_mode_switch", text="切 IK", icon='CON_KINEMATIC').mode = 'ik'
            r2.operator("rp.rig_mode_switch", text="切 FK", icon='CON_FOLLOWPATH').mode = 'fk'

        def _rig(box):
            row = box.row(align=True)
            row.prop(sc, "rp_rig_tier", text="规模")
            row.prop(sc, "rp_rig_gap", text="间距")
            compact = getattr(sc, "rp_ui_compact", True)
            # 简洁模式：这块整块不画（不再用 hide()，避免半隐藏导致高度抖）
            if not compact:
                adv = box.box()
                adv.prop(sc, "rp_rig_custom", text="自定义")
                row2 = adv.row(align=True)
                row2.enabled = sc.rp_rig_custom
                row2.prop(sc, "rp_rig_fingers", text="手指")
                row2.prop(sc, "rp_rig_jiggle", text="抖动")
                row2.prop(sc, "rp_rig_physics", text="物理")
            if not getattr(sc, "rp_ui_advanced", False):
                op = None
            else:
                op = box.operator("rp.build_rig", text="建 FK 控制骨架（旧版）",
                                  icon='BONE_DATA')
            if op is not None:
                op.tier = sc.rp_rig_tier
                op.gap = sc.rp_rig_gap
                op.custom = sc.rp_rig_custom
                op.fingers = sc.rp_rig_fingers
                op.jiggle = sc.rp_rig_jiggle
                op.physics = sc.rp_rig_physics

        def _parity(box):
            if getattr(sc, "rp_ui_compact", True) or not getattr(sc, "rp_ui_advanced", False):
                return
            r = box.row(align=True)
            r.operator("rp.rig_audit_standard", text="检查 65 骨", icon='CHECKMARK')
            r.operator("rp.rig_fix_standard", text="补齐", icon='ADD')

        def _prep(box):
            compact = getattr(sc, "rp_ui_compact", True)
            r = box.row(align=True)
            if not compact and getattr(sc, "rp_ui_advanced", False):
                r.operator("rp.rig_normalize", text="⇱ 归正", icon='CON_ROTLIKE')
            r.prop(sc, "rp_prebend_knee", text="膝")
            r.prop(sc, "rp_prebend_elbow", text="肘")
            op = box.operator("rp.rig_prebend", text="预弯并烘焙", icon='MOD_ARMATURE')
            op.knee_deg = sc.rp_prebend_knee
            op.elbow_deg = sc.rp_prebend_elbow

        def _extra(box):
            # （A/T 一键切换按钮已按用户要求移除；需要时用进阶里的「姿态 → 应用」）
            if getattr(sc, "rp_ui_advanced", False):
                r = box.row(align=True)
                r.prop(sc, "rp_pose_target", text="姿态")
                op = r.operator("rp.rig_pose", text="应用", icon='ARMATURE_DATA')
                op.pose = sc.rp_pose_target
            if getattr(sc, "rp_ui_compact", True):
                return
            r2 = box.row(align=True)
            r2.operator("rp.rig_twist", text="加扭转骨", icon='MOD_SOFT')
            r2.operator("rp.rig_rigify_layer", text="接 Rigify", icon='LIBRARY_DATA_DIRECT')

        def _ik(box):
            r = box.row(align=True)
            r.prop(sc, "rp_ik_foot", text="脚 IK")
            r.prop(sc, "rp_ik_hand", text="手 IK")
            r = box.row(align=True)
            r.prop(sc, "rp_ik_spine", text="躯干")
            r.prop(sc, "rp_ik_widgets", text="手柄")
            # 简洁模式不画这一行（不再用 hide()，避免真实界面里绘制失败）
            if not getattr(sc, "rp_ui_compact", True):
                r3 = box.row(align=True)
                for lbl, limb, side in (("脚L", "foot", "L"), ("脚R", "foot", "R"),
                                        ("手L", "hand", "L"), ("手R", "hand", "R")):
                    op2 = r3.operator("rp.ik_switch", text=lbl)
                    op2.limb = limb
                    op2.side = side
                    op2.on = True
            rv = box.row(align=True)
            rv.operator("rp.control_visible", text="显示手柄", icon='HIDE_OFF').mode = 'show'
            rv.operator("rp.control_visible", text="隐藏手柄", icon='HIDE_ON').mode = 'hide'
            rv.operator("rp.rig_unmute", text="解冻", icon='UNLOCKED')
            op = box.operator("rp.build_ik_rig", text="★ 建 IK 控制骨架", icon='CON_ARMATURE')
            op.foot_ik = sc.rp_ik_foot
            op.hand_ik = sc.rp_ik_hand
            op.spine_controls = sc.rp_ik_spine
            op.widgets = sc.rp_ik_widgets

        def _display(box):
            box.prop(sc, "rp_bone_view", text="显示")

        def _physics(box):
            compact = getattr(sc, "rp_ui_compact", True)
            r0 = box.row(align=True)
            r0.prop(sc, "rp_physics_feel", text="手感")
            r0.prop(sc, "rp_physics_preset", text="")
            if compact:
                # 简洁模式：只留 一键上刚体 / 自检 / 线框
                rr = box.row(align=True)
                oa = rr.operator("rp.physics_auto", text="★ 一键上刚体", icon='PHYSICS')
                oa.group_by_part = True
                oa.joints = True
                rr.operator("rp.physics_audit", text="自检", icon='CHECKMARK')
                rr.operator("rp.physics_display", text="线框", icon='HIDE_OFF')
                return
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
            # 旧「加刚体」：只在进阶出现（手动逐项），主入口是下面的「一键上刚体」
            if not getattr(sc, "rp_ui_advanced", False):
                op = None
            else:
                op = box.operator("rp.add_physics_mmd", text="手动加刚体（旧版）",
                                  icon='PHYSICS')
            if op is not None:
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
            r0b = box.row(align=True)
            oa = r0b.operator("rp.physics_auto", text="★ 一键上刚体", icon='PHYSICS')
            oa.group_by_part = True
            oa.joints = sc.rp_physics_joints
            oa.rigid_type = sc.rp_physics_type
            oa.size = sc.rp_physics_size
            oa.mass = sc.rp_physics_mass
            oa.friction = sc.rp_physics_friction
            oa.bounce = sc.rp_physics_bounce
            oa.group = sc.rp_physics_group
            oa.joint_stiffness = sc.rp_physics_stiffness
            oa.joint_taper = sc.rp_physics_taper
            oa.joint_limit_deg = sc.rp_physics_limit
            oa.auto_size = True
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

        flow = getattr(sc, "rp_flow", "all")
        compact = getattr(sc, "rp_ui_compact", True)
        adv = getattr(sc, "rp_ui_advanced", False)

        # —— 第一行：流程条 + 两个图标开关（固定位置、无文字、不随状态增减）
        bar = col.row(align=True)
        bar.prop(sc, "rp_flow", expand=True)
        bar.prop(sc, "rp_ui_compact", text="", icon='FULLSCREEN_ENTER', toggle=True,
                 emboss=True)
        bar.prop(sc, "rp_ui_advanced", text="", icon='TOOL_SETTINGS', toggle=True,
                 emboss=True)

        # —— 第二行：一键流程
        top = col.box()
        op = top.operator("rp.workflow_run", text="★ 一键流程（自动判断骨架类型）",
                          icon='PLAY')
        op.fill_65 = getattr(sc, "rp_wf_fill65", True)
        op.prebend = getattr(sc, "rp_wf_prebend", True)
        op.twist = getattr(sc, "rp_wf_twist", True)
        op.ik = getattr(sc, "rp_wf_ik", True)
        op.foot_ik = sc.rp_ik_foot
        op.hand_ik = sc.rp_ik_hand

        # —— 第三行：结果摘要（永远画一行，没结果用占位，避免高度跳动）
        try:
            import json as _json
            _raw = sc.get("rp_last_json")
            _ok, _txt, _icon = True, "就绪", 'INFO'
            if _raw:
                _r = _json.loads(_raw)
                _res = _r.get("result") if isinstance(_r.get("result"), dict) else None
                _ok = bool(_r.get("ok", _res.get("ok") if _res else True))
                if not _ok:
                    _txt = str(_r.get("error") or "失败")[:44]
                    _icon = 'ERROR'
                else:
                    _sum = (_res or {}).get("summary")
                    _note = (_res or {}).get("note")
                    if isinstance(_sum, str) and _sum:
                        _txt = _sum[:44]
                    elif isinstance(_sum, dict) and _sum:
                        _txt = (f"变形骨 {_sum.get('deform')} · 控制 {_sum.get('controls')}"
                                f" · 扭转 {_sum.get('twist')}")[:44]
                    elif _note:
                        _txt = str(_note)[:44]
                    elif (_res or {}).get("skipped"):
                        _txt = str(_res["skipped"])[:44]
                    else:
                        # 没摘要时显示「哪个操作 + 已完成」，不再只写"完成"
                        _txt = f"{_OP_LABEL.get(_r.get('operator', ''), '操作')} 已完成"
                    _icon = 'CHECKMARK'
            top.label(text=_txt, icon=_icon)
        except Exception:
            top.label(text="就绪", icon='INFO')

        # —— 进阶开关（放最下面，切换它不会挤到上面的按钮）
        if adv:
            wr = top.row(align=True)
            wr.prop(sc, "rp_wf_fill65", text="补 65")
            wr.prop(sc, "rp_wf_prebend", text="预弯")
            wr.prop(sc, "rp_wf_twist", text="扭转")
            wr.prop(sc, "rp_wf_ik", text="IK")
        if flow in ("all", "rig"):
            _sec(col, "骨架")
            _safe(_bind, col.box(), "绑定/建骨架")
            _safe(_rig, col.box(), "绑定/骨架")
            _safe(_prep, col.box(), "绑定/整理")
            _safe(_parity, col.box(), "绑定/一致性")
        if flow in ("all", "ctl"):
            _sec(col, "控制层")
            _safe(_extra, col.box(), "绑定/姿态·扭转·Rigify")
            _safe(_ik, col.box(), "绑定/IK")
        if flow in ("all", "check"):
            if not getattr(sc, "rp_ui_compact", True):
                _safe(_display, col.box(), "绑定/显示")
            _sec(col, "物理")
            _safe(_physics, col.box(), "绑定/物理")

        # 场景/交付检查（不属于权重）
        extra = col.box()
        r = extra.row(align=True)
        r.operator("rp.inspect_scene", text="场景检查", icon='SCENE_DATA')
        r.operator("rp.preflight", text="★ 跑终检", icon='CHECKMARK')
        extra.operator("rp.physics_audit", text="物理自检", icon='PHYSICS')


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

        # —— 摘要：当前网格权重概况（读上一次体检结果，不做重计算）
        try:
            import json as _json
            mesh = context.view_layer.objects.active
            if mesh is None or mesh.type != 'MESH':
                mesh = next((o for o in context.selected_objects if o.type == 'MESH'), None)
            info = ""
            if mesh is not None:
                info = f"{mesh.name} · {len(mesh.data.vertices)} 顶点 · {len(mesh.vertex_groups)} 组"
            raw = sc.get("rp_last_json")
            if raw:
                r = _json.loads(raw)
                if r.get("operator", "").endswith(("audit_weights", "quick_fix_weights", "weight_step")):
                    res = r.get("result") or {}
                    if res.get("summary"):
                        info = str(res["summary"])[:48]
                    elif res.get("lowest_stretch") is not None:
                        info = f"最低拉伸 {res['lowest_stretch']:.2f}×"
            col.label(text=info or "选中网格后点检查", icon='MOD_VERTEX_WEIGHT')
        except Exception:
            pass

        # —— 检查
        def _check(box):
            row = box.row(align=True)
            row.prop(sc, "rp_check_mode", text="")
            op = row.operator("rp.check_deform", text="★ 形变检查", icon='PLAY')
            op.mode = sc.rp_check_mode
            row2 = box.row(align=True)
            row2.operator("rp.audit_weights", text="权重体检", icon='CHECKMARK')
            o = row2.operator("rp.mark_hotspots", text="热点标记", icon='MESH_UVSPHERE')
            o.action = "create"

        # —— 一键修
        def _fix(box):
            box.operator("rp.quick_fix_weights", text="★ 一键修权重（11 步）", icon='PLAY')
            row = box.row(align=True)
            row.prop(sc, "rp_weight_step", text="")
            op = row.operator("rp.weight_step", text="执行", icon='CHECKMARK')
            op.step = sc.rp_weight_step
            op = row.operator("rp.weight_step", text="预览", icon='ZOOM_IN')
            op.step = sc.rp_weight_step
            op.dry_run = True

        # —— 常用收尾（三步一键）
        def _common(box):
            r = box.row(align=True)
            o1 = r.operator("rp.weight_step", text="归一化", icon='NORMALIZE_FCURVES')
            o1.step = "normalize"
            o2 = r.operator("rp.weight_step", text="镜像", icon='MOD_MIRROR')
            o2.step = "mirror"
            o3 = r.operator("rp.weight_step", text="削越界", icon='TRASH')
            o3.step = "prune"
            box.operator("rp.prune_weights", text="清远距离权重（修泄漏）", icon='BRUSH_DATA')
            box.operator("rp.merge_pad_weights", text="合并补位骨权重（修指尖）", icon='AUTOMERGE_OFF')
            box.operator("rp.smooth_hand_weights", text="手部权重平滑（修指蹼）", icon='MOD_SMOOTH')

        def _chain_w(box):
            box.operator("rp.chain_weights", text="★ 刷骨链权重（头发/裙摆）",
                         icon='MOD_VERTEX_WEIGHT')

        def _correct(box):
            row = box.row(align=True)
            row.operator("rp.finger_corrective", text="建键", icon='ADD')
            row.operator("rp.update_finger_corrective", text="写值", icon='FILE_REFRESH')
            row.operator("rp.limb_corrective", text="肩肘膝", icon='BONE_DATA')

        _sec(col, "检查")
        _safe(_check, col.box(), "权重/检查")
        _sec(col, "修复")
        _safe(_fix, col.box(), "权重/一键修")
        _safe(_common, col.box(), "权重/常用")
        _sec(col, "骨链 / 补正")
        _safe(_chain_w, col.box(), "权重/骨链")
        _safe(_correct, col.box(), "权重/补正")


# ---------------------------------------------------------------- 细节
class RP_PT_detail(bpy.types.Panel):
    bl_label = "细节"
    bl_idname = "RP_PT_detail"
    bl_parent_id = "RP_PT_main"
    bl_order = 7
    bl_options = {"DEFAULT_CLOSED"}
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        sc = context.scene
        col = self.layout.column(align=True)

        # —— 贴合
        box = col.box()
        box.label(text="服装 / 头发贴合", icon='MOD_CLOTH')
        box.label(text="先选衣服，再 Shift 选身体", icon='INFO')
        row = box.row(align=True)
        row.prop(sc, "rp_fit_offset", text="贴合偏移")
        op = box.operator("rp.fit_garment", text="★ 迁移权重并绑定", icon='LINKED')
        op.offset = sc.rp_fit_offset

        # —— 表情
        box = col.box()
        box.label(text="表情（形态键 + 驱动）", icon='FACE_MAPS')
        op2 = box.operator("rp.face_keys", text="★ 建表情键", icon='SHAPEKEY_DATA')
        op2.blink_strength = sc.rp_face_blink
        op2.mouth_drop = sc.rp_face_mouth
        op2.smile_lift = sc.rp_face_smile
        r = box.row(align=True)
        r.prop(sc, "rp_face_blink", text="眨眼")
        r.prop(sc, "rp_face_mouth", text="张嘴")
        r.prop(sc, "rp_face_smile", text="微笑")
        op3 = box.operator("rp.face_pose", text="应用表情", icon='CHECKMARK')
        op3.blink = sc.rp_face_blink
        op3.mouth = sc.rp_face_mouth
        op3.smile = sc.rp_face_smile

        # —— 原生物理
        box = col.box()
        box.label(text="原生刚体摆动（头发 / 裙摆）", icon='PHYSICS')
        r2 = box.row(align=True)
        r2.prop(sc, "rp_nat_stiffness", text="刚度")
        r2.prop(sc, "rp_nat_damping", text="阻尼")
        r2.prop(sc, "rp_nat_mass", text="质量")
        r3 = box.row(align=True)
        op4 = r3.operator("rp.physics_native", text="★ 加原生刚体", icon='RIGID_BODY')
        op4.stiffness = sc.rp_nat_stiffness
        op4.damping = sc.rp_nat_damping
        op4.mass = sc.rp_nat_mass
        op4.clear_first = True
        r3.operator("rp.physics_native_clear", text="清除", icon='TRASH')



# ---------------------------------------------------------------- 动作
class RP_PT_action(bpy.types.Panel):
    bl_label = "动作"
    bl_idname = "RP_PT_action"
    bl_parent_id = "RP_PT_main"
    bl_order = 6
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY

    def draw(self, context):
        sc = context.scene
        col = self.layout.column(align=True)

        box = col.box()
        box.label(text="手指", icon='HAND')
        r = box.row(align=True)
        r.prop(sc, "rp_bake_fingers", text="含手指（4→3 压缩）")
        r2 = box.row(align=True)
        o1 = r2.operator("rp.finger_pose", text="展开", icon='FULLSCREEN_ENTER')
        o1.mode = "spread"
        o2 = r2.operator("rp.finger_pose", text="抓握", icon='FULLSCREEN_EXIT')
        o2.mode = "grip"
        o3 = r2.operator("rp.finger_pose", text="抓握+插帧", icon='KEYFRAME')
        o3.mode = "grip"
        o3.keyframe = True

        box = col.box()
        box.label(text="把外部动作搬到本骨架", icon='IMPORT')
        row = box.row(align=True)
        op = row.operator("rp.retarget_bake", text="★ 世界空间烘焙", icon='ACTION')
        op.include_fingers = getattr(sc, "rp_bake_fingers", False)
        op.source_rig = getattr(sc, "rp_act_source", "")
        op.use_source_range = True
        row.prop(sc, "rp_act_source", text="")

        box = col.box()
        box.label(text="检查", icon='INFO')
        r = box.row(align=True)
        r.operator("rp.retarget_check", text="重定向体检", icon='VIEWZOOM')

        box = col.box()
        box.label(text="动作资产", icon='ACTION')
        r2 = box.row(align=True)
        r2.operator("rp.audit_actions", text="动作体检", icon='CHECKMARK')
        o = r2.operator("rp.mark_hotspots", text="热点", icon='MESH_UVSPHERE')
        o.action = "create"


CLASSES = (RP_PT_main, RP_PT_model, RP_PT_body, RP_PT_face, RP_PT_rig,
           RP_PT_checks, RP_PT_detail, RP_PT_action)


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
