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

from .base import store

# tool 名称 -> (算子 idname, 允许的参数, 类型 read|write)
TOOLS = {
    "inspect_scene": ("rp.inspect_scene", (), "read"),
    "audit_weights": ("rp.audit_weights", (), "read"),
    "stress_pose": ("rp.stress_pose", (), "read"),
    "weight_hotspots": ("rp.weight_hotspots", ("step", "top"), "read"),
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
                            "asset_path", "asset_object"), "write"),
    "model_sources": ("rp.model_sources", (), "read"),
    "asset_objects": ("rp.asset_objects", ("blend_path",), "read"),
    "build_rig": ("rp.build_rig", ("tier", "fingers", "jiggle", "physics", "custom", "gap", "clear"), "write"),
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
    "bulge_template_load": ("rp.bulge_template_load", ("name",), "write"),
    "bulge_template_delete": ("rp.bulge_template_delete", ("name",), "write"),
    "bulge_center": ("rp.bulge_center", ("side",), "write"),
    "bulge_snap": ("rp.bulge_snap", ("side",), "write"),
    "bulge_refresh": ("rp.bulge_refresh", ("region", "side"), "write"),
    "physics_preview": ("rp.physics_preview", ("mode", "frames"), "write"),
    "physics_display": ("rp.physics_display", ("mode", "wire", "in_front"), "write"),
    "physics_audit": ("rp.physics_audit", ("armature_name",), "read"),
    "preset_save": ("rp.preset_save", ("name",), "write"),
    "preset_load": ("rp.preset_load", ("name",), "write"),
    "preset_delete": ("rp.preset_delete", ("name",), "write"),

    "pack_and_clean": ("rp.pack_and_clean", (), "write"),

}

def call(tool, args=None):
    if tool not in TOOLS:
        return {"ok": False, "error": f"未知工具 {tool!r}", "available": sorted(TOOLS)}
    op_id, allowed, kind = TOOLS[tool]
    args = dict(args or {})
    bad = [k for k in args if k not in allowed]
    if bad:
        return {"ok": False, "error": f"{tool} 不支持参数 {bad}", "allowed": list(allowed),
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
        msg = f"{type(exc).__name__}: {exc}"
        try:
            from .doctor import hint_for
            hint = hint_for(msg)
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
