# -*- coding: utf-8 -*-
"""ops/rig_link.py —— 骨架 ↔ 模型 绑定 + IK/FK 层互切。

为什么需要：
    单独建 IK/FK 骨架时，模型不一定挂着这个骨架（armature 修改器指向别的骨架或没有），
    于是"建了控制骨却摆不动模型"。这里提供两个能力：

1. `rp.bind_rig`  把当前骨架绑到选中/同名网格：加 ARMATURE 修改器、建齐顶点组、必要时自动刷权重
2. `rp.rig_mode_switch`  在 FK 层与 IK 层之间切换：缺哪层就补哪层，切换时隐藏对方的骨、静音对方约束
"""

import bpy

from .base import activate, store, pick_armature, clean_error

FK_PREFIXES = ("FK_",)
IK_PREFIXES = ("CTRL_", "IK_", "POLE_")


def _meshes_of(arm, mesh_name=None):
    """要绑定的网格：显式名 > 选中网格 > 已绑定到该骨架的网格 > 骨架同集合里的网格。"""
    if mesh_name:
        m = bpy.data.objects.get(mesh_name)
        return [m] if m and m.type == 'MESH' else []
    sel = [o for o in bpy.context.selected_objects if o.type == 'MESH']
    if sel:
        return sel
    bound = [o for o in bpy.data.objects if o.type == 'MESH' and any(
        md.type == 'ARMATURE' and md.object is arm for md in o.modifiers)]
    if bound:
        return bound
    if arm.users_collection:
        return [o for o in arm.users_collection[0].objects if o.type == 'MESH']
    return [o for o in bpy.context.scene.objects if o.type == 'MESH' and arm.data.bones[0].name in o.vertex_groups]


def _deform_bones(arm):
    return [b for b in arm.data.bones if b.use_deform]


def bind(mesh_name=None, armature_name=None, auto_weight="keep"):
    """把网格绑到骨架。

    auto_weight: keep（保留现有权重，只补空组）/ copy（从原骨架按骨名拷权重）/
                 auto（没有权重时用 Blender 自动权重）
    """
    arm = pick_armature()
    if armature_name:
        arm = bpy.data.objects.get(armature_name) or arm
    if arm is None or arm.type != 'ARMATURE':
        return {"ok": False, "error": "没找到骨架"}

    meshes = _meshes_of(arm, mesh_name)
    if not meshes:
        return {"ok": False, "error": "没找到要绑定的网格",
                "hint": "先选中网格再点，或用 mesh_name 指定"}

    bones = _deform_bones(arm)
    bone_names = {b.name for b in bones}
    report = []
    for mesh in meshes:
        activate(mesh)
        # 1) 去掉指向别的骨架的修改器，保证只有一个 ARMATURE
        removed = []
        for md in list(mesh.modifiers):
            if md.type == 'ARMATURE':
                removed.append(md.object.name if md.object else "?")
                mesh.modifiers.remove(md)
        mod = mesh.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm
        mod.use_vertex_groups = True
        # 修改器放最前，避免被其它修改器吃掉
        try:
            bpy.context.view_layer.objects.active = mesh
            bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=0)
        except Exception:
            pass

        # 2) 父级设为骨架（保留世界变换）
        if mesh.parent != arm:
            mw = mesh.matrix_world.copy()
            mesh.parent = arm
            mesh.matrix_parent_inverse = arm.matrix_world.inverted()
            mesh.matrix_world = mw

        # 3) 补齐顶点组
        made = 0
        for name in bone_names:
            vg = mesh.vertex_groups.get(name)
            if vg is None:
                mesh.vertex_groups.new(name=name)
                made += 1
        # 清掉非骨组（会干扰归一化）
        dropped = 0
        for vg in list(mesh.vertex_groups):
            if vg.name not in bone_names and not vg.name.startswith("_"):
                mesh.vertex_groups.remove(vg)
                dropped += 1

        # 4) 有没有权重
        weighted = sum(1 for v in mesh.data.vertices if v.groups)
        auto_used = ""
        mean_zero = weighted == 0 or weighted < len(mesh.data.vertices) * 0.2
        if auto_weight == "auto" and mean_zero:
            bpy.context.view_layer.objects.active = mesh
            sel = [o for o in bpy.data.objects if o.type == 'MESH']
            for o in sel:
                o.select_set(o is mesh)
            arm.select_set(True)
            try:
                bpy.ops.object.parent_set(type='ARMATURE_AUTO')
            except Exception:
                pass
            weighted = sum(1 for v in mesh.data.vertices if v.groups)
            auto_used = "ARMATURE_AUTO"

        # 4.5) 手指权重按骨距细化 + 保留体积（抓握时关节不再塌成细杆）
        hand_note = ""
        try:
            from ..pipeline.hand_weights import reweight_fingers
            rw = reweight_fingers(mesh, arm)
            if rw.get("ok"):
                hand_note = f"手指权重重算 {rw.get('vertices')} 顶点"
            mod.use_deform_preserve_volume = True
        except Exception as exc:
            hand_note = f"手指权重跳过（{type(exc).__name__}）"

        report.append({
            "mesh": mesh.name,
            "modifier": mod.name,
            "hand_weights": hand_note,
            "removed_modifiers": removed,
            "groups_added": made,
            "groups_dropped": dropped,
            "weighted_verts": weighted,
            "total_verts": len(mesh.data.vertices),
            "auto_weight": auto_used,
        })

    return {"ok": True, "armature": arm.name, "meshes": report,
            "summary": (f"{len(report)} 个网格已绑到 {arm.name}；"
                        f"补组 {sum(r['groups_added'] for r in report)}、"
                        f"删非骨组 {sum(r['groups_dropped'] for r in report)}、"
                        f"有权重顶点 {sum(r['weighted_verts'] for r in report)}")}


def _layer_bones(arm, prefixes):
    return [b.name for b in arm.data.bones if b.name.startswith(prefixes)]


def _constraints_for(arm, names):
    """这些骨自身带有的约束（IK 层：deform 骨上的 IK/LIMIT；FK 层：CTRL 上的 COPY_ROTATION）。"""
    return [(pb, c) for pb in arm.pose.bones for c in pb.constraints]


def activate_layer(arm, mode):
    """只做显隐 + 静音（不建层），供建骨后调用。"""
    mode = "fk" if str(mode).lower() == "fk" else "ik"
    shown = 0
    for b in arm.data.bones:
        is_fk = b.name.startswith(FK_PREFIXES)
        is_ik = b.name.startswith(IK_PREFIXES)
        if is_fk or is_ik:
            b.hide = not ((mode == "fk" and is_fk) or (mode == "ik" and is_ik))
            shown += 0 if b.hide else 1
    muted, restored = 0, 0
    for pb in arm.pose.bones:
        for c in pb.constraints:
            nm = c.name
            is_ik_con = nm.startswith("RP_ik") or (
                c.type in ('IK', 'LIMIT_DISTANCE') and not nm.startswith("RP_fk"))
            is_fk_con = nm.startswith("RP_fk") or c.type in ('COPY_ROTATION', 'COPY_LOCATION') \
                        and pb.name.startswith(FK_PREFIXES)
            if mode == "fk":
                if is_ik_con and not c.mute:
                    c.mute = True
                    muted += 1
                elif is_fk_con and c.mute:
                    c.mute = False
                    restored += 1
            else:                                   # IK 模式
                if is_fk_con and pb.name not in arm.pose.bones and False:
                    pass
                if is_ik_con and c.mute:
                    c.mute = False
                    restored += 1
                elif nm.startswith("RP_fk") and not c.mute:
                    c.mute = True
                    muted += 1
    return {"mode": mode, "visible_bones": shown,
            "constraints_changed": muted + restored}


def switch_mode(mode="ik", armature_name=None, build_missing=True):
    """切到 ik / fk 层：缺层则建，隐藏并静音另一层。"""
    from . import build_rig, ik_controls

    arm = pick_armature()
    if armature_name:
        arm = bpy.data.objects.get(armature_name) or arm
    # 多根骨架时：优先选"网格正在用的那根"，否则切换会作用到错骨架
    if armature_name is None:
        act = bpy.context.view_layer.objects.active
        mesh = act if (act is not None and act.type == 'MESH') else next(
            (o for o in bpy.context.selected_objects if o.type == 'MESH'), None)
        if mesh is not None:
            used = [md.object for md in mesh.modifiers
                    if md.type == 'ARMATURE' and md.object is not None]
            if used:
                arm = used[0]
    if arm is None or arm.type != 'ARMATURE':
        return {"ok": False, "error": "没找到骨架",
                "hint": "先选中骨架或它绑定的网格"}
    mode = str(mode).lower()
    if mode not in ("ik", "fk"):
        return {"ok": False, "error": f"mode 只能是 ik / fk（收到 {mode}）"}

    fk_bones = _layer_bones(arm, FK_PREFIXES)
    ik_bones = _layer_bones(arm, IK_PREFIXES)
    made = []
    if build_missing and mode == "ik" and not ik_bones:
        ik_controls.build_ik_rig(arm.name)
        made.append("IK 控制层")
        ik_bones = _layer_bones(arm, IK_PREFIXES)
    if build_missing and mode == "fk" and not fk_bones:
        # 明确用标准规模（28 根控制骨），别沿用面板里的小规模
        build_rig.build(arm.name, tier="standard", force=True)
        made.append("FK 控制层")
        fk_bones = _layer_bones(arm, FK_PREFIXES)
    if not fk_bones and not ik_bones:
        return {"ok": False, "error": "两层都不存在，先建一层"}

    state = activate_layer(arm, mode)

    # 层对应的骨骼集合（5.x 支持 bone collections）
    coll_name = {"fk": "RP_FK", "ik": "RP_IK"}[mode]
    other = {"fk": "RP_IK", "ik": "RP_FK"}[mode]
    try:
        colls = arm.collections_all
        for cname in (coll_name, other):
            if cname not in [c.name for c in colls]:
                colls.new(cname)
        for b in arm.data.bones:
            if b.name.startswith(FK_PREFIXES):
                colls["RP_FK"].assign(b)
            elif b.name.startswith(IK_PREFIXES):
                colls["RP_IK"].assign(b)
    except Exception:
        pass

    return {"ok": True, "armature": arm.name, "mode": mode,
            "fk_bones": len(fk_bones), "ik_bones": len(ik_bones),
            "built": made, "constraints_changed": state["constraints_changed"],
            "visible_bones": state["visible_bones"],
            "summary": (f"已切到 {'FK' if mode == 'fk' else 'IK'} 层"
                        f"（FK {len(fk_bones)} 骨 / IK {len(ik_bones)} 骨"
                        + (f"；新建 {'、'.join(made)}" if made else "") + "）")}


class RP_OT_bind_rig(bpy.types.Operator):
    bl_idname = "rp.bind_rig"
    bl_label = "绑定到模型"
    bl_description = ("把当前骨架绑到网格：加/换 ARMATURE 修改器、父级设为骨架、"
                      "补齐 65 个顶点组、删掉非骨骼组；没有权重时可自动刷")
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格名", default="")
    auto_weight: bpy.props.EnumProperty(
        name="权重", default='keep',
        items=[('keep', "保留现有", "只在缺组时补空组"),
               ('auto', "没有就自动刷", "检测到几乎没权重时用 Blender 自动权重")])

    def execute(self, context):
        rep = bind(self.mesh_name or None, None, self.auto_weight)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_bind_rig,)


def register_props():
    bpy.types.Scene.rp_grip_deg = bpy.props.IntProperty(
        name="弯曲总量", default=0, min=0, max=200,
        description="0 = 用 1.20.0 原始分级（合计约 170°）；调小可让特写不那么干瘪")
    bpy.types.Scene.rp_ui_compact = bpy.props.BoolProperty(name="简洁界面", default=True)
    bpy.types.Scene.rp_ui_advanced = bpy.props.BoolProperty(name="进阶", default=False)
    bpy.types.Scene.rp_flow = bpy.props.EnumProperty(
        name='流程筛选', default='all',
        items=[('all', '全部', ''), ('rig', '绑骨', ''), ('ctl', '控制', ''), ('check', '检查', '')])
    bpy.types.Scene.rp_rig_pose = bpy.props.EnumProperty(
        name="骨架姿态", default="auto",
        items=[("auto", "自动", "按模型手臂角度自动判断"),
               ("t", "T-Pose", "手臂水平"),
               ("a", "A-Pose", "手臂下垂 40°")])


def unregister_props():
    for n in ("rp_rig_pose", "rp_flow", "rp_ui_compact", "rp_ui_advanced", "rp_grip_deg"):
        if hasattr(bpy.types.Scene, n):
            delattr(bpy.types.Scene, n)
