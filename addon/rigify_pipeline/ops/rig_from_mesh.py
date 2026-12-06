# -*- coding: utf-8 -*-
"""ops/rig_from_mesh.py —— 只有模型时，现场建骨架并绑定。

「建 IK 骨架 / 建 FK 骨架」报"没找到骨架"就是这种情况：场景里只有网格。
这个算子补齐那一步：MPFB 加标准骨架 → 生成 VRM 骨架 → 迁权重 → 绑定 → 删原骨架。
"""

import bpy

from .base import activate, store, clean_error


def rig_from_mesh(mesh_name=None, bones65=True):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        sel = [o for o in bpy.context.selected_objects if o.type == 'MESH']
        mesh = sel[0] if sel else None
    if mesh is None:
        return {"ok": False, "error": "没选中模型",
                "hint": "先选中要绑骨的模型，或在 mesh_name 里写名字"}

    from ..pipeline import make_vrm_human as MK

    activate(mesh)
    steps = []
    try:
        before = set(bpy.data.objects)
        MK.safe_op(bpy.ops.mpfb.add_standard_rig)
        steps.append("MPFB 标准骨架")
        new_rigs = [o for o in bpy.data.objects
                    if o.type == 'ARMATURE' and o not in before]
        src_rig = new_rigs[0] if new_rigs else None
        if src_rig is None:
            return {"ok": False, "error": "MPFB 没生成骨架（该模型可能不是 MPFB 人体）",
                    "steps": steps,
                    "hint": "非 MPFB 模型请用「模型 + 骨架」档重新生成，或手动建骨架后用「绑定到模型」"}

        arm = MK.build_vrm_rig(mesh, src_rig, name="VRM_Rig")
        steps.append("VRM 骨架 " + arm.name)
        MK.cleanup_modifiers(mesh)
        MK.bind_by_name(mesh, arm)
        steps.append("绑定 " + mesh.name + " → " + arm.name)
        if src_rig.name in bpy.data.objects:
            bpy.data.objects.remove(src_rig, do_unlink=True)
            steps.append("删原骨架")

        made65 = None
        if bones65:
            from . import rig_standard
            made65 = rig_standard.fix(arm.name)

        return {"ok": True, "armature": arm.name, "mesh": mesh.name, "steps": steps,
                "bones": len(arm.data.bones),
                "bones65": ({"before": made65.get("before"), "after": made65.get("after")}
                            if made65 else None),
                "summary": f"{mesh.name} 已建骨架 {arm.name}（{len(arm.data.bones)} 骨）并绑定"}
    except Exception as exc:
        return {"ok": False, "error": clean_error(exc), "steps": steps}


class RP_OT_rig_from_mesh(bpy.types.Operator):
    bl_idname = "rp.rig_from_mesh"
    bl_label = "给模型建骨架"
    bl_description = ("模型还没有骨架时用：现场加 MPFB 标准骨架 → 生成 VRM 骨架 → 迁权重 → 绑定，"
                      "之后「建 IK / 建 FK」才有骨架可用")
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格名", default="")
    bones65: bpy.props.BoolProperty(name="补齐 65 骨", default=True)

    def execute(self, context):
        rep = rig_from_mesh(self.mesh_name or None, self.bones65)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_rig_from_mesh,)
