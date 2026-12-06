# -*- coding: utf-8 -*-
"""新增 rp.rig_from_mesh：给"只有模型"的对象现场建骨架并绑定。

流程（复用已有 pipeline 函数）：
    选中模型 → MPFB 加标准骨架 → build_vrm_rig 生成 VRM 骨架
    → 迁权重 → 绑到网格 → 删掉 MPFB 原骨架
之后「建 IK / 建 FK」就有骨架可用了。
"""

CODE = '''# -*- coding: utf-8 -*-
"""ops/rig_from_mesh.py —— 只给模型时，现场建骨架并绑定。"""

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
        # 1) MPFB 标准骨架
        r = MK.safe_op(bpy.ops.mpfb.add_standard_rig, keep_proportions=True)
        steps.append(("MPFB 标准骨架", r))
        src_rig = next((o for o in bpy.data.objects
                        if o.type == 'ARMATURE' and o.parent is not None
                        and mesh in [c for c in o.children]), None)
        if src_rig is None:
            src_rig = next((o for o in bpy.data.objects
                            if o.type == 'ARMATURE' and o.name.startswith("Human")), None)
        if src_rig is None:
            return {"ok": False, "error": "MPFB 没生成骨架", "steps": steps}

        # 2) VRM 骨架 + 迁权重
        arm = MK.build_vrm_rig(mesh, src_rig, name="VRM_Rig")
        steps.append(("VRM 骨架", arm.name))
        MK.cleanup_modifiers(mesh)
        w = MK.migrate_weights(mesh, [b.name for b in arm.data.bones], src_rig=src_rig)
        steps.append(("迁权重", w.get("groups") if isinstance(w, dict) else str(w)))
        MK.bind_by_name(mesh, arm)
        steps.append(("绑定", "ARMATURE → " + arm.name))

        # 3) 清掉 MPFB 原骨架
        if src_rig and src_rig.name in bpy.data.objects:
            bpy.data.objects.remove(src_rig, do_unlink=True)
            steps.append(("删原骨架", "ok"))

        made65 = None
        if bones65:
            from . import rig_standard
            made65 = rig_standard.fix(arm.name)

        return {"ok": True, "armature": arm.name, "mesh": mesh.name,
                "steps": [s[0] if isinstance(s, tuple) else s for s in steps],
                "bones": len(arm.data.bones),
                "bones65": ({"before": made65.get("before"), "after": made65.get("after")}
                            if made65 else None),
                "summary": f"{mesh.name} 已建骨架 {arm.name}（{len(arm.data.bones)} 骨）并绑定"}
    except Exception as exc:
        return {"ok": False, "error": clean_error(exc), "steps": steps}


class RP_OT_rig_from_mesh(bpy.types.Operator):
    bl_idname = "rp.rig_from_mesh"
    bl_label = "给模型建骨架"
    bl_description = "模型还没有骨架时用：现场加 MPFB 标准骨架 → 生成 VRM 65 骨 → 迁权重 → 绑定"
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
'''
