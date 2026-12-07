# -*- coding: utf-8 -*-
"""ops/dispatch.py —— MCP 层的唯一入口（工具白名单 + 参数校验 + 只读/写入分级）。

为什么需要它：
    文档 §3.3 想做"一个 MCP tool 对应一个 Operator"。我们复用的是现成的
    blender-mcp（GPL-3.0，不宜改），它只暴露 execute_blender_code 这类通用口。
    所以在插件侧做一个**受控分发器**：MCP 只需 `rp.call(tool="build_rig", args_json=...)`，
    内核按白名单找到对应 Operator 并执行 —— 效果等价于"工具定义"，但不需要新写 MCP server。

白名单 = 工具契约：不在表里的名字一律拒绝（避免 AI 拼错算子名乱跑）。
"""

import json

import bpy

from .base import clean_error, store

# tool 名称 -> (算子 idname, 允许的参数, 类型 read|write)
TOOLS = {
    "inspect_scene": ("rp.inspect_scene", (), "read"),
    "audit_weights": ("rp.audit_weights", (), "read"),
    "stress_pose": ("rp.stress_pose", (), "read"),
    "weight_hotspots": ("rp.weight_hotspots", ("step", "top"), "read"),
    "fit_garment": ("rp.fit_garment", ("offset",), "write"),
    "physics_native": ("rp.physics_native", ("stiffness", "damping", "mass", "size", "clear_first"), "write"),
    "physics_native_clear": ("rp.physics_native_clear", (), "write"),
    "face_keys": ("rp.face_keys", ("mesh_name", "blink_strength", "mouth_drop", "smile_lift"), "write"),
    "face_pose": ("rp.face_pose", ("blink", "mouth", "smile", "keyframe"), "write"),
    "smooth_hand_weights": ("rp.smooth_hand_weights", ("mesh_name", "iterations", "factor", "reach", "dry_run", "bones"), "write"),
    "merge_pad_weights": ("rp.merge_pad_weights", ("mesh_name", "dry_run"), "write"),
    "prune_weights": ("rp.prune_weights", ("mesh_name", "bone_ratio", "height_ratio", "dry_run"), "write"),
    "rig_unmute": ("rp.rig_unmute", ("armature_name",), "write"),
    "control_visible": ("rp.control_visible", ("mode", "xray", "set_xray"), "write"),
    "finger_pose": ("rp.finger_pose", ("mode", "keyframe", "target", "in_place", "armature_name"), "write"),
    "audit_actions": ("rp.audit_actions", (), "read"),
    "face_reset": ("rp.face_reset", (), "write"),
    "face_mirror": ("rp.face_mirror", (), "write"),
    "weight_step": ("rp.weight_step", ("step", "mesh_name", "dry_run"), "write"),
    "check_deform": ("rp.check_deform", ("mode", "step", "top"), "read"),
    # 以下为统一入口的**弃用别名**（仍可用，面板不再显示）
    "preflight": ("rp.preflight", ("refresh",), "read"),
    "clean_white_model": ("rp.clean_white_model", ("bake_shape_keys", "keep_eye_parts"), "write"),
    "make_vrm_human": ("rp.make_vrm_human",
                        ("mode", "source", "gender", "muscle", "weight", "height", "age", "race", "cupsize",
                            "muscle_torso", "muscle_arm", "muscle_leg", "butt", "bust",
                            "asset_path", "asset_object", "pose", "bones65"), "write"),
    "asset_list": ("rp.asset_list", ("blend_path",), "read"),
    "asset_import": ("rp.asset_import", (), "write"),
    "asset_import_all": ("rp.asset_import_all", (), "write"),
    "model_sources": ("rp.model_sources", (), "read"),
    "asset_objects": ("rp.asset_objects", ("blend_path",), "read"),
    "rig_from_mesh": ("rp.rig_from_mesh", ("mesh_name", "bones65"), "write"),
    "bind_rig": ("rp.bind_rig", ("mesh_name", "auto_weight"), "write"),
    "rig_mode_switch": ("rp.rig_mode_switch", ("mode", "build_missing"), "write"),
    "retarget_bake": ("rp.retarget_bake",
                       ("source_rig", "use_source_range", "frame_start",
                        "frame_end"), "write"),
    "retarget_check": ("rp.retarget_check", (), "read"),
    "workflow_run": ("rp.workflow_run", ("fill_65", "prebend", "twist", "ik",
                                          "foot_ik", "hand_ik", "target"), "write"),
    "ik_switch": ("rp.ik_switch", ("limb", "side", "on"), "write"),
    "pose_toggle": ("rp.pose_toggle", (), "write"),
    "pose_check": ("rp.pose_check", (), "read"),
    "rig_pose": ("rp.rig_pose", ("pose",), "write"),
    "rig_twist": ("rp.rig_twist", ("influence", "split"), "write"),
    "rig_rigify_layer": ("rp.rig_rigify_layer", ("keep_original", "rebind", "fingers"), "write"),
    "rig_normalize": ("rp.rig_normalize", (), "write"),
    "align_ground": ("rp.align_ground", (), "write"),
    "prebend_reset": ("rp.prebend_reset", (), "write"),
    "rig_prebend": ("rp.rig_prebend", ("knee_deg", "elbow_deg", "bake"), "write"),
    "rig_audit_standard": ("rp.rig_audit_standard", ("armature_name",), "read"),
    "rig_fix_standard": ("rp.rig_fix_standard", ("rename",), "write"),
    "build_ik_rig": ("rp.build_ik_rig", ("armature_name", "foot_ik", "hand_ik",
                                          "spine_controls", "widgets", "clear"), "write"),
    "build_rig": ("rp.build_rig", ("tier", "fingers", "jiggle", "physics", "custom", "gap", "clear", "force"), "write"),
    # 兼容旧名：build_fk_controls == build_rig（tier 默认 standard）




    "make_mmd_model": ("rp.make_mmd_model", ("armature_name",), "write"),
    "add_jiggle_bones": ("rp.add_jiggle_bones", ("parts", "weight", "spring", "mesh_name", "armature_name"), "write"),
    "doctor": ("rp.doctor", (), "read"),
    "quick_fix_weights": ("rp.quick_fix_weights", (), "write"),
    "focus_bones": ("rp.focus_bones", ("show", "armature_name"), "write"),
    "mark_hotspots": ("rp.mark_hotspots", ("action", "csv_path", "mesh_name"), "write"),
    "finger_corrective": ("rp.finger_corrective", ("mesh_name", "inflate", "families"), "write"),
    "update_finger_corrective": ("rp.update_finger_corrective", ("mesh_name", "strength", "max_angle"), "write"),
    "split_materials": ("rp.split_materials", ("mesh_name", "head_z", "hand_x"), "write"),
    "limb_corrective": ("rp.limb_corrective", ("mesh_name", "inflate"), "write"),
    "add_physics_mmd": ("rp.add_physics_mmd", ("preset", "rigid_type", "shape", "size", "mass",
                                                  "friction", "bounce", "linear_damping",
                                                  "angular_damping", "group", "add_joints",
                                                  "armature_name", "collection", "clear_existing", "bind_bones", "anchor_root",
                                                  "joint_stiffness", "joint_taper",
                                                  "joint_limit_deg", "feel"), "write"),
    "init_project": ("rp.init_project", ("root", "dry_run"), "write"),

    "make_bone_chain": ("rp.make_bone_chain", ("segments", "length_factor", "direction",
                                               "custom_vec", "prefix", "add_physics", "mass",
                                               "angular_damping", "size", "group",
                                               "clear_physics", "joint_stiffness", "joint_taper", "mirror",
                                               "armature_name"), "write"),
    "chain_weights": ("rp.chain_weights", ("mesh_name", "armature_name", "prefix",
                                           "radius", "falloff", "replace",
                                           "max_influences", "parent_share",
                                           "filter_mode", "group_name",
                                           "normal_mode", "normal_threshold", "smooth", "smooth_factor", "mirror"), "write"),
    "limb_bulge": ("rp.limb_bulge", ("mesh_name", "region", "focus", "amount", "roundness",
                                     "smooth_iter", "smooth_factor", "use_center", "band", "side", "mode"), "write"),
    "bulge_template_save": ("rp.bulge_template_save", ("name",), "write"),
    "bulge_template_load": ("rp.bulge_template_load", ("name", "scale"), "write"),
    "bulge_template_delete": ("rp.bulge_template_delete", ("name",), "write"),
    "bulge_center": ("rp.bulge_center", ("side",), "write"),
    "bulge_snap": ("rp.bulge_snap", ("side",), "write"),
    "bulge_refresh": ("rp.bulge_refresh", ("region", "side"), "write"),
    "physics_merge_roots": ("rp.physics_merge_roots", (), "write"),
    "physics_auto": ("rp.physics_auto",
                      ("preset", "group_by_part", "joints", "size", "mass",
                       "friction", "bounce", "rigid_type", "shape", "auto_size",
                       "group", "joint_stiffness", "joint_taper",
                       "joint_limit_deg"), "write"),
    "physics_preview": ("rp.physics_preview", ("mode", "frames"), "write"),
    "physics_display": ("rp.physics_display", ("mode", "wire", "in_front"), "write"),
    "physics_audit": ("rp.physics_audit", ("armature_name",), "read"),
    "preset_save": ("rp.preset_save", ("name",), "write"),
    "preset_load": ("rp.preset_load", ("name",), "write"),
    "preset_delete": ("rp.preset_delete", ("name",), "write"),

    "pack_and_clean": ("rp.pack_and_clean", (), "write"),

}

# 旧工具名 → 现在用的名字。只为兼容老脚本/MCP 调用，不进 TOOLS、不在界面出现。
LEGACY_ALIASES = {
    "rig_audit_mixamo": "rig_audit_standard",
    "rig_fix_mixamo": "rig_fix_standard",
    "audit_mixamo": "rig_audit_standard",
    "fix_mixamo": "rig_fix_standard",
}


def _allowed_args(op_id):
    """从算子 RNA 读它真正支持的属性名（避免手写白名单漏项）。"""
    mod, _, name = op_id.partition(".")
    op = getattr(getattr(bpy.ops, mod, None), name, None)
    if op is None:
        return set()
    try:
        rna = op.get_rna_type()
    except Exception:
        return set()
    return {p.identifier for p in rna.properties
            if p.identifier not in ("rna_type", "bl_property")}


def call(tool, args=None):
    canonical = LEGACY_ALIASES.get(tool)
    if canonical is not None:
        tool = canonical
    if tool not in TOOLS:
        return {"ok": False, "error": f"未知工具 {tool!r}", "available": sorted(TOOLS)}
    op_id, allowed, kind = TOOLS[tool]
    args = dict(args or {})
    # 白名单 = 手写元组 ∪ 算子 RNA 实际属性（自动补漏，手写表过时也不挡）
    rna_allowed = _allowed_args(op_id)
    merged = set(allowed) | rna_allowed if allowed else rna_allowed
    bad = [k for k in args if k not in merged]
    if bad:
        return {"ok": False, "error": f"{tool} 不支持参数 {bad}", "allowed": sorted(merged),
                "kind": kind}

    module_name, func = op_id.split(".", 1)
    op_module = getattr(bpy.ops, module_name)
    # 枚举参数：外部传的是"名字"，但 bpy 只认 identifier（如 __p2）
    op = getattr(op_module, func)
    try:
        rna = op.get_rna_type()
        for k, v in list(args.items()):
            if isinstance(v, str) and k in rna.properties:
                prop = rna.properties[k]
                if prop.type == 'ENUM':
                    ids = [i.identifier for i in prop.enum_items]
                    if v not in ids:
                        for i in prop.enum_items:
                            if i.name == v:
                                args[k] = i.identifier
                                break
    except Exception:
        pass
    # 预设是动态枚举（identifier 是 __pN），提前按名字换成 identifier
    if tool in ("preset_load", "preset_delete") and isinstance(args.get("name"), str):
        try:
            from .preset_ops import list_presets
            names = list_presets()
            if args["name"] in names:
                args["name"] = f"__p{names.index(args['name'])}"
        except Exception:
            pass
    try:
        ret = op(**args)
    except Exception as exc:
        import traceback as _tb
        frames = _tb.extract_tb(exc.__traceback__)
        where = ""
        for fr in reversed(frames):
            if "rigify_pipeline" in fr.filename:
                where = f"{fr.filename.split('rigify_pipeline')[-1].lstrip(chr(92)+chr(47))}:{fr.lineno} in {fr.name}"
                break
        raw = f"{type(exc).__name__}: {exc}"
        msg = clean_error(exc)
        try:
            from .doctor import hint_for
            hint = hint_for(raw)
        except Exception:
            hint = ""
        return {"ok": False, "error": msg, "where": where, "hint": hint,
                "operator": op_id, "kind": kind}
    last = bpy.context.scene.get("rp_last_json")
    return {"ok": 'FINISHED' in ret, "operator": op_id, "kind": kind,
            "operator_return": list(ret),
            "result": json.loads(last) if last else None}


class RP_OT_call(bpy.types.Operator):
    bl_idname = "rp.call"
    bl_label = "管线工具分发（MCP 用）"
    bl_description = "按白名单调用管线工具：tool=工具名，args_json=JSON 参数字符串"
    bl_options = {'REGISTER'}

    tool: bpy.props.StringProperty(name="工具名", default="preflight")
    args_json: bpy.props.StringProperty(name="参数 JSON", default="{}")

    def execute(self, context):
        try:
            args = json.loads(self.args_json or "{}")
        except Exception as exc:
            store({"ok": False, "error": f"args_json 不是合法 JSON: {exc}"})
            self.report({'ERROR'}, "args_json 解析失败")
            return {'CANCELLED'}
        res = call(self.tool, args)
        store(res)
        self.report({'INFO'} if res.get("ok") else {'WARNING'}, f"rp.call {self.tool}")
        return {'FINISHED'}


CLASSES = (RP_OT_call,)
