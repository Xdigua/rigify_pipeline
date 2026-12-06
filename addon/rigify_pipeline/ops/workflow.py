# -*- coding: utf-8 -*-
"""ops/workflow.py —— 一键流程：归正 → 补 65 骨 → 预弯 → 扭转(可选) → IK 控制层。

一条命令把"能用的骨架"做出来；每步的返回都收进报告，失败会在哪步停一目了然。
"""

import bpy

from .base import store
from . import rig_prep, rig_standard, rig_twist, ik_controls
from .ik_controls import _pick_armature


def _looks_rigify(arm):
    names = [b.name for b in arm.data.bones]
    if not names:
        return False
    rigged = sum(1 for n in names if n.startswith(("ORG-", "DEF-", "MCH-")))
    return rigged >= max(8, len(names) * 0.25)


def run(armature_name=None, fill_65=True, prebend=True, knee_deg=4.0, elbow_deg=3.0,
        twist=True, ik=True, foot_ik=True, hand_ik=True, spine_controls=True,
        widgets=True, normalize=True, target="auto"):
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    mode = target
    if mode == "auto":
        mode = "rigify" if _looks_rigify(arm) else "vrm"
    if mode == "rigify":
        # Rigify 骨架：自带 IK/FK 与 DEF 骨，只补扭转（其余步骤不适用）
        steps = []
        if twist:
            steps.append({"name": "扭转骨",
                          "ok": True, "result": rig_twist.add_twist(arm.name)})
        return {"ok": True, "armature": arm.name, "target": "rigify", "steps": steps,
                "summary": {"deform": len([b for b in arm.data.bones if b.use_deform]),
                            "missing": 0,
                            "controls": len([b for b in arm.data.bones
                                             if b.name.startswith(("CTRL_", "IK_", "POLE_"))]),
                            "twist": len([b for b in arm.data.bones
                                          if b.name.startswith("TWIST_")])},
                "note": "Rigify 骨架：跳过归正/补骨/预弯/IK（这些由 Rigify 自己管）"}
    steps = []

    def step(name, fn):
        try:
            rep = fn()
        except Exception as exc:
            return {"name": name, "ok": False, "error": f"{type(exc).__name__}: {exc}"}
        ok = bool(rep.get("ok", True))
        return {"name": name, "ok": ok, "result": rep}

    if normalize:
        steps.append(step("归正", lambda: rig_prep.normalize(arm.name)))
        if not steps[-1]["ok"]:
            return {"ok": False, "armature": arm.name, "steps": steps,
                    "error": steps[-1].get("error", "归正失败")}
    if fill_65:
        steps.append(step("补 65 骨", lambda: rig_standard.fix(arm.name)))
        if not steps[-1]["ok"]:
            return {"ok": False, "armature": arm.name, "steps": steps,
                    "error": steps[-1].get("error", "补骨失败")}
    if prebend:
        sc = bpy.context.scene
        knee_deg = float(getattr(sc, "rp_prebend_knee", knee_deg) or knee_deg)
        elbow_deg = float(getattr(sc, "rp_prebend_elbow", elbow_deg) or elbow_deg)
        steps.append(step("预弯", lambda: rig_prep.prebend(arm.name, knee_deg, elbow_deg, True)))
        if not steps[-1]["ok"]:
            return {"ok": False, "armature": arm.name, "steps": steps,
                    "error": steps[-1].get("error", "预弯失败")}
    if twist:
        steps.append(step("扭转骨", lambda: rig_twist.add_twist(arm.name)))
    if ik:
        steps.append(step("IK 控制层", lambda: ik_controls.build_ik_rig(
            arm.name, foot_ik, hand_ik, spine_controls, widgets, True)))
        if not steps[-1]["ok"]:
            return {"ok": False, "armature": arm.name, "steps": steps,
                    "error": steps[-1].get("error", "IK 失败")}

    # 收尾：贴地对齐（预弯/姿态烘焙后可能离地几毫米）
    try:
        steps.append({"name": "贴地", "ok": True,
                      "result": rig_prep.align_to_ground(arm.name)})
    except Exception:
        pass

    # 收尾自检
    audit = rig_standard.audit(arm.name)
    ikc = [b.name for b in arm.data.bones if b.name.startswith(("CTRL_", "IK_", "POLE_"))]
    summary = {
        "deform": audit.get("deform_count"),
        "missing": len(audit.get("missing") or []),
        "controls": len(ikc),
        "twist": len([b for b in arm.data.bones if b.name.startswith("TWIST_")]),
    }
    return {"ok": True, "armature": arm.name, "target": "vrm",
            "steps": steps, "summary": summary}


class RP_OT_workflow_run(bpy.types.Operator):
    bl_idname = "rp.workflow_run"
    bl_label = "一键流程"
    bl_description = "归正 → 补 65 骨 → 预弯 → 扭转 → IK 控制层，一条命令走完"
    bl_options = {'REGISTER', 'UNDO'}

    fill_65: bpy.props.BoolProperty(name="补 65 骨", default=True)
    prebend: bpy.props.BoolProperty(name="预弯", default=True)
    twist: bpy.props.BoolProperty(name="扭转骨", default=True)
    ik: bpy.props.BoolProperty(name="IK 控制层", default=True)
    foot_ik: bpy.props.BoolProperty(name="脚 IK", default=True)
    hand_ik: bpy.props.BoolProperty(name="手 IK", default=True)
    target: bpy.props.EnumProperty(
        name="目标", default="auto",
        items=[("auto", "自动", ""), ("vrm", "VRM/标准骨架", ""), ("rigify", "Rigify", "")])

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = run(act.name if act and act.type == 'ARMATURE' else None,
                  self.fill_65, self.prebend, 4.0, 3.0, self.twist, self.ik,
                  self.foot_ik, self.hand_ik, True, True, target=self.target)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        s = rep["summary"]
        self.report({'INFO'}, f"{rep['armature']}：变形骨 {s['deform']}（缺 {s['missing']}）· "
                              f"控制 {s['controls']} · 扭转 {s['twist']}")
        return {'FINISHED'}


def register_props():
    S = bpy.types.Scene
    S.rp_ui_compact = bpy.props.BoolProperty(
        name="简洁界面", default=True,
        description="只显示最常用的一两行；关掉后显示全部进阶参数")
    for name, label in (("rp_wf_fill65", "补 65 骨"), ("rp_wf_prebend", "预弯"),
                        ("rp_wf_twist", "扭转骨"), ("rp_wf_ik", "IK 控制层")):
        setattr(S, name, bpy.props.BoolProperty(name=label, default=True))
    S.rp_ui_advanced = bpy.props.BoolProperty(
        name="进阶选项", default=False,
        description="显示 FK 控制层、手动姿态、归正、物理细参等低频项")
    S.rp_flow = bpy.props.EnumProperty(
        name="流程",
        items=[("all", "全部", ""), ("rig", "① 骨架", ""), ("ctl", "② 控制", ""),
               ("check", "③ 检查", "")],
        default="all", description="点哪步只展开对应块")


def unregister_props():
    for n in ("rp_flow", "rp_ui_compact", "rp_ui_advanced", "rp_wf_fill65",
              "rp_wf_prebend", "rp_wf_twist", "rp_wf_ik"):
        if hasattr(bpy.types.Scene, n):
            delattr(bpy.types.Scene, n)


CLASSES = (RP_OT_workflow_run,)
