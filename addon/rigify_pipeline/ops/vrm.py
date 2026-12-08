# -*- coding: utf-8 -*-
"""ops/vrm.py —— T 型站姿 + VRM 人形骨绑定（一条命令出 .vrm）。

流程（详见 pipeline/make_vrm_human.py 的注释）：
    人体 → 标准骨架（只为取关节位置）→ 删辅助几何体 → 摆 T-pose 并烘成静止姿态
    → 新建 22 骨 VRM 人形骨架 → **迁移原权重**（改顶点组名，不重算热权重）
    → 按名绑定 → 删源骨架/死修改器 → VRM 自动映射人形骨 → 校验 → 导出 .vrm

为什么不用 ARMATURE_AUTO：MPFB 人体有重叠壳体，热权重会报"解算失败"，
部分顶点拿不到权重；迁移 MPFB 原有权重又快又稳（实测 22 组全迁移、243 个孤儿组清掉）。
"""

import os

import bpy

from . import phenotype_catalog as CAT

from ..pipeline import make_vrm_human as mk
from .base import store


class RP_OT_make_vrm_human(bpy.types.Operator):
    bl_idname = "rp.make_vrm_human"
    bl_label = "生成人体"
    bl_description = ("两档：①只建模型（干净网格，不建骨架/不做 VRM）"
                      "②模型 + VRM 骨架（52 骨、迁权重、映射人形骨）")
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(
        name="模式",
        items=[('model', "只建模型", "只创建网格模型：不建骨架、不迁权重、不做 VRM（建模阶段用这个）"),
               ('rig', "模型 + 骨架", "创建模型并建 52 骨 VRM 人形骨架、迁移权重、映射人形骨")],
        default='model')
    source: bpy.props.EnumProperty(
        name="来源",
        items=[('mpfb', "MPFB 现场生成", "用 MPFB2 现场生成一个人体"),
               ('scene', "场景里的网格", "用当前选中的网格（自己雕的 / 外部导入的）"),
               ('asset', "本机资产库", "从资产库的 .blend 取一个网格（只建模，不建骨架）")],
        default='mpfb')
    gender: bpy.props.EnumProperty(
        name="性别",
        description="MPFB 生成人体时的表型性别（只对「MPFB 现场生成」有效）",
        items=[('neutral', "中性", "不偏向男女，MPFB 默认体型"),
               ('female', "女", "女性表型"),
               ('male', "男", "男性表型")],
        default='neutral')
    bones65: bpy.props.BoolProperty(
        name="直接补到 65 骨", default=True,
        description="生成骨架后立即补齐标准 65 骨（指节末端/脚趾末端/头顶）") 
    pose: bpy.props.EnumProperty(
        name="参考姿态",
        items=[("t", "T-Pose", "双臂水平"), ("a", "A-Pose", "双臂下垂 40°")],
        default="t",
        description="建骨架用的参考姿态",
    )
    muscle: bpy.props.FloatProperty(name="肌肉", default=0.5, min=0.0, max=1.0,
                                    description="0=最小 1=最大（MPFB macro muscle）")
    weight: bpy.props.FloatProperty(name="体重", default=0.5, min=0.0, max=1.0,
                                    description="0=最瘦 1=最胖")
    height: bpy.props.FloatProperty(name="身高", default=0.5, min=0.0, max=1.0,
                                    description="0=最矮 1=最高")
    age: bpy.props.FloatProperty(name="年龄", default=0.5, min=0.0, max=1.0,
                                 description="0=婴儿 1=老年")
    cupsize: bpy.props.FloatProperty(name="胸部", default=0.5, min=0.0, max=1.0,
                                     description="0=最小 1=最大（只对女性有意义）")
    muscle_torso: bpy.props.FloatProperty(name="胸肌", default=0.5, min=0.0, max=1.0,
                                    description="0.5 中性；越大越明显（加载 MPFB muscle_torso target）")
    muscle_arm: bpy.props.FloatProperty(name="手臂", default=0.5, min=0.0, max=1.0,
                                    description="0.5 中性；越大越明显（加载 MPFB muscle_arm target）")
    muscle_leg: bpy.props.FloatProperty(name="腿", default=0.5, min=0.0, max=1.0,
                                    description="0.5 中性；越大越明显（加载 MPFB muscle_leg target）")
    butt: bpy.props.FloatProperty(name="臀", default=0.5, min=0.0, max=1.0,
                                    description="0.5 中性；越大越明显（加载 MPFB butt target）")
    bust: bpy.props.FloatProperty(name="胸部体积", default=0.5, min=0.0, max=1.0,
                                    description="0.5 中性；越大越明显（加载 MPFB bust target）")
    race: bpy.props.EnumProperty(
        name="人种", items=[('universal', "通用", ""), ('african', "非洲", ""),
                            ('asian', "亚洲", ""), ('caucasian', "高加索", "")],
        default='universal')
    asset_path: bpy.props.StringProperty(name="资产 .blend", subtype='FILE_PATH', default="")
    asset_object: bpy.props.StringProperty(name="对象名（留空取第一个）", default="")

    def execute(self, context):
        # ---- 来源：场景网格 / 资产库 ----
        if self.source in ("scene", "asset"):
            from .model_sources import import_asset_mesh
            if self.source == "asset":
                if not self.asset_path:
                    self.report({'ERROR'}, "选了「本机资产库」但没填资产 .blend 路径")
                    return {'CANCELLED'}
                imp = import_asset_mesh(self.asset_path, self.asset_object or None)
                if not imp.get("ok"):
                    self.report({'ERROR'}, imp.get("error", "资产导入失败"))
                    return {'CANCELLED'}
                mesh = bpy.data.objects.get(imp["object"])
            else:
                mesh = context.view_layer.objects.active
                if mesh is None or mesh.type != 'MESH':
                    mesh = next((o for o in context.selected_objects if o.type == 'MESH'), None)
                if mesh is None:
                    self.report({'ERROR'}, "先在场景里选中一个网格")
                    return {'CANCELLED'}
                imp = {"object": mesh.name, "verts": len(mesh.data.vertices),
                       "dims": [round(v, 3) for v in mesh.dimensions]}
            rep = {"ok": True, "mode": "model_only", "source": self.source,
                   "object": mesh.name, "verts": imp.get("verts"),
                   "dims": imp.get("dims"),
                   "note": ("来源不是 MPFB：只负责把模型带进场景。"
                            "要骨架请用「② 绑定 → 一键建控制骨架」，"
                            "或在 MPFB 人体上走「模型 + 骨架」档")}
            store(rep)
            self.report({'INFO'}, f"模型就绪：{mesh.name}（{rep['verts']} 顶点）")
            return {'FINISHED'}

        # 导出已从插件移除：这里只建模型 / 骨架，导出请用 Blender 自带 File > Export
        # 只建模型时：选了 T-Pose 也要先按 T 生成（否则永远是 MPFB 默认 A 形）
        want_t = (self.pose == 't')
        argv = ["--model-only"] if (self.mode == 'model' and not want_t) else []
        if self.source == 'mpfb':
            # 塑形滑条存在 Scene 上（面板直接写），算子同名属性若存在则优先
            _sc = bpy.context.scene
            values = {}
            for _k, _l in CAT.props_spec():
                _v = getattr(self, _k, None)
                if _v is None:
                    _v = getattr(_sc, "rp_model_" + _k, 0.5)
                values[_k] = _v
            pairs = CAT.targets_for_values(
                values, female=(self.gender == 'female'),
                strength=getattr(_sc, "rp_model_strength", 1.0),
                boosts=CAT.boosts_from_scene(_sc))
            argv += ["--gender", self.gender,
                     "--muscle", f"{self.muscle:.3f}",
                     "--weight", f"{self.weight:.3f}",
                     "--height", f"{self.height:.3f}",
                     "--age", f"{self.age:.3f}",
                     "--cupsize", f"{self.cupsize:.3f}",
                     "--race", self.race,
                     "--targets", ",".join(f"{n}:{w:.3f}" for n, w in pairs)]
        if self.mode != 'model' or want_t:
            argv += ["--pose", self.pose]
        report = mk.make_vrm_human(argv)
        if report.get("ok") is False:
            from .base import store
            store(report)
            self.report({'ERROR'}, report.get("error", "生成失败") + " ｜ " + (report.get("hint") or ""))
            return {'CANCELLED'}
        if self.bones65 and self.mode != 'model' and report.get("vrm_rig"):
            from . import rig_standard
            rep65 = rig_standard.fix(report["vrm_rig"])
            report["bones65"] = {"before": rep65.get("before"), "after": rep65.get("after"),
                                 "made": len(rep65.get("made") or []),
                                 "missing_after": rep65.get("missing_after")}
        if self.mode == 'model' and want_t:
            # 摆完 T-Pose 就把骨架与绑定清掉，只留网格
            rig = bpy.data.objects.get(report.get("vrm_rig") or "")
            meshes = [o for o in bpy.data.objects if o.type == 'MESH'
                      and any(md.type == 'ARMATURE' and md.object is rig for md in o.modifiers)]
            for m in meshes:
                for md in list(m.modifiers):
                    if md.type == 'ARMATURE':
                        m.modifiers.remove(md)
                for vg in list(m.vertex_groups):
                    m.vertex_groups.remove(vg)
                if m.parent is rig:
                    mw = m.matrix_world.copy()
                    m.parent = None
                    m.matrix_world = mw
            if rig is not None:
                bpy.data.objects.remove(rig, do_unlink=True)
            if meshes:
                main = meshes[0]
                report["object"] = main.name
                report["verts"] = len(main.data.vertices)
                report["dims"] = [round(v, 3) for v in main.dimensions]
            report["rig_stripped"] = True
            report["pose"] = self.pose

        if self.mode == 'model':
            ok = bool(report.get("dims"))
        else:
            ok = bool(report.get("vrm_rig"))
        store(dict(report, ok=ok))
        if self.mode == 'model':
            self.report({'INFO'}, f"模型已建：{report.get('verts')} 顶点 / "
                                  f"{report.get('dims')} m（{self.pose.upper()}-Pose，未建骨架）")
            return {'FINISHED'}
        self.report({'INFO'} if ok else {'WARNING'},
                    f"骨架就绪：{report.get('bone_count')} 骨 / {report.get('vgroups')} 顶点组")
        return {'FINISHED'} if ok else {'CANCELLED'}


CLASSES = (RP_OT_make_vrm_human,)

# 面板「建模」区的模式选项（只建模 / 模型+骨架 / 全流程）
MODEL_ITEMS = [("model", "只建模型", "只创建网格模型，不建骨架、不做 VRM"),
               ("rig", "模型 + 骨架", "再建 52 骨 VRM 骨架并迁权重"),
               ("full", "模型 + 骨架 + 导出", "再加导出 .vrm")]





def register_props():
    bpy.types.Scene.rp_gen_pose = bpy.props.EnumProperty(
        name="参考姿态", items=[("t", "T-Pose", ""), ("a", "A-Pose", "")],
        default="t", description="生成骨架时的参考姿态")
    bpy.types.Scene.rp_model_mode = bpy.props.EnumProperty(
        name="模式", items=MODEL_ITEMS, default="model",
        description="建模默认只创建模型；需要骨架/导出再选其它档")
    bpy.types.Scene.rp_model_source = bpy.props.EnumProperty(
        name="来源",
        items=[('mpfb', "MPFB 现场生成", "用 MPFB2 现场生成一个人体"),
               ('scene', "场景里的网格", "用当前选中的网格"),
               ('asset', "本机资产库", "从资产库 .blend 取网格")],
        default='mpfb')
    bpy.types.Scene.rp_asset_path = bpy.props.StringProperty(
        name="资产 .blend", subtype='FILE_PATH', default="")
    bpy.types.Scene.rp_model_gender = bpy.props.EnumProperty(
        name="性别",
        items=[('neutral', "中性", "不偏向男女（MPFB 默认体型）"),
               ('female', "女", "女性表型"),
               ('male', "男", "男性表型")],
        default='neutral',
        description="只对「MPFB 现场生成」有效")
    bpy.types.Scene.rp_model_muscle = bpy.props.FloatProperty(
        name="肌肉", default=0.5, min=0.0, max=1.0)
    bpy.types.Scene.rp_model_weight = bpy.props.FloatProperty(
        name="体重", default=0.5, min=0.0, max=1.0)
    bpy.types.Scene.rp_model_height = bpy.props.FloatProperty(
        name="身高", default=0.5, min=0.0, max=1.0)
    bpy.types.Scene.rp_model_age = bpy.props.FloatProperty(
        name="年龄", default=0.5, min=0.0, max=1.0)
    bpy.types.Scene.rp_model_muscle_torso = bpy.props.FloatProperty(
        name="胸肌", default=0.5, min=0.0, max=1.0)
    bpy.types.Scene.rp_model_muscle_arm = bpy.props.FloatProperty(
        name="手臂", default=0.5, min=0.0, max=1.0)
    bpy.types.Scene.rp_model_muscle_leg = bpy.props.FloatProperty(
        name="腿", default=0.5, min=0.0, max=1.0)
    bpy.types.Scene.rp_model_butt = bpy.props.FloatProperty(
        name="臀", default=0.5, min=0.0, max=1.0)
    bpy.types.Scene.rp_model_bust = bpy.props.FloatProperty(
        name="胸部体积", default=0.5, min=0.0, max=1.0)
    bpy.types.Scene.rp_model_race = bpy.props.EnumProperty(
        name="人种", items=[('universal', "通用", ""), ('african', "非洲", ""),
                            ('asian', "亚洲", ""), ('caucasian', "高加索", "")],
        default='universal')
    bpy.types.Scene.rp_model_cupsize = bpy.props.FloatProperty(
        name="胸部", default=0.5, min=0.0, max=1.0)



    for _entry in CAT.all_entries():
        setattr(bpy.types.Scene, "rp_model_" + _entry["key"],
                bpy.props.FloatProperty(name=_entry["label"], default=0.5, min=0.0, max=1.0,
                                        description=_entry.get("desc", "")))

    bpy.types.Scene.rp_model_strength = bpy.props.FloatProperty(
        name="塑形强度", default=3.0, min=0.2, max=8.0,
        description="所有局部塑形滑条的形变倍率；1.0 = MPFB 原始强度")
    for _g, _p in CAT.BOOST_PROP.items():
        setattr(bpy.types.Scene, _p, bpy.props.FloatProperty(
            name=_g, default=1.0, min=1.0, max=8.0,
            description=f"{_g}部位的额外倍率（只加强这一块）"))


def unregister_props():
    if hasattr(bpy.types.Scene, "rp_gen_pose"):
        delattr(bpy.types.Scene, "rp_gen_pose")
    for _n in ("rp_model_mode", "rp_model_source", "rp_asset_path", "rp_model_gender",
               "rp_model_muscle", "rp_model_weight", "rp_model_height",
               "rp_model_age", "rp_model_race", "rp_model_cupsize",
               "rp_model_muscle_torso", "rp_model_muscle_arm",
               "rp_model_muscle_leg", "rp_model_butt", "rp_model_bust",
               "rp_model_strength",
               *CAT.BOOST_PROP.values(),
               *("rp_model_" + k for k, _ in CAT.props_spec())):
        if hasattr(bpy.types.Scene, _n):
            delattr(bpy.types.Scene, _n)
