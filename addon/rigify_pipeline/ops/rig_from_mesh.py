# -*- coding: utf-8 -*-
"""ops/rig_from_mesh.py —— 只有模型时，现场建骨架并绑定。

「建 IK 骨架 / 建 FK 骨架」报"没找到骨架"就是这种情况：场景里只有网格。
这个算子补齐那一步：MPFB 加标准骨架 → 生成 VRM 骨架 → 迁权重 → 绑定 → 删原骨架。
"""

import bpy

from .base import activate, store, clean_error


def _bbox(mesh):
    from mathutils import Vector
    co = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    xs = [c.x for c in co]; ys = [c.y for c in co]; zs = [c.z for c in co]
    return (min(xs), max(xs)), (min(ys), max(ys)), (min(zs), max(zs))


def _procedural_rig(mesh, name="VRM_Rig"):
    """比例法：按包围盒估关节位置，建 21 骨身体骨架（头/脊柱/四肢），再自动权重。"""
    import bmesh  # noqa: F401
    from mathutils import Vector

    (x0, x1), (y0, y1), (z0, z1) = _bbox(mesh)
    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
    H = z1 - z0
    # 面向判定：脚（最低 8% 高度的点）往哪边伸，人就是朝哪边。Blender 里通常朝 -Y。
    co_all = [(mesh.matrix_world @ v.co) for v in mesh.data.vertices]
    feet = [c for c in co_all if c.z < z0 + 0.08 * H]
    if feet:
        toe_y = sum(c.y for c in feet) / len(feet)
        facing = 1.0 if toe_y > cy else -1.0      # +1: 朝 +Y；-1: 朝 -Y
    else:
        facing = -1.0
    # 人朝 -Y 时，其左手在 +X；朝 +Y 时左手在 -X
    left_sign = 1.0 if facing < 0 else -1.0
    half = max(abs(x1 - cx), abs(x0 - cx))
    # 手腕/指尖：取最外侧那一小撮点的实际位置
    co = [(mesh.matrix_world @ v.co) for v in mesh.data.vertices]
    z_sh = z0 + 0.80 * H
    band = [c for c in co if abs(c.z - z_sh) < 0.10 * H and abs(c.x - cx) > 0.12 * H]
    # 手的位置：整网格最外侧（T/A 形都是手最远），比按肩高取样稳
    mesh_hand = max((abs(c.x - cx) for c in co), default=half)
    hand_x = max(max((abs(c.x - cx) for c in band), default=0.0), mesh_hand * 0.95)
    sh_x = max(half * 0.13, 0.03)
    elb_x = sh_x + (hand_x - sh_x) * 0.48
    z_hip = z0 + 0.52 * H
    z_knee = z0 + 0.28 * H
    z_ankle = z0 + 0.045 * H
    hip_x = max(half * 0.08, 0.02)

    data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    for o in bpy.context.view_layer.objects:
        o.select_set(o is arm)
    bpy.ops.object.mode_set(mode='EDIT')
    eb = data.edit_bones

    def mk(n, head, tail, parent=None):
        b = eb.new(n)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if parent:
            b.parent = eb[parent]
        return b

    mk("Hips", (cx, cy, z_hip), (cx, cy, z_hip + 0.06 * H))
    mk("Spine", (cx, cy, z_hip + 0.06 * H), (cx, cy, z0 + 0.64 * H), "Hips")
    mk("Chest", (cx, cy, z0 + 0.64 * H), (cx, cy, z0 + 0.72 * H), "Spine")
    mk("UpperChest", (cx, cy, z0 + 0.72 * H), (cx, cy, z0 + 0.80 * H), "Chest")
    mk("Neck", (cx, cy, z0 + 0.80 * H), (cx, cy, z0 + 0.87 * H), "UpperChest")
    mk("Head", (cx, cy, z0 + 0.87 * H), (cx, cy, z0 + 0.99 * H), "Neck")
    mk("HeadTop_End", (cx, cy, z0 + 0.99 * H), (cx, cy, z1), "Head")
    for sgn, side in ((left_sign, "L"), (-left_sign, "R")):
        mk(f"Shoulder.{side}", (cx + sgn * sh_x * 0.4, cy, z_sh),
           (cx + sgn * sh_x, cy, z_sh), "UpperChest")
        mk(f"UpperArm.{side}", (cx + sgn * sh_x, cy, z_sh),
           (cx + sgn * elb_x, cy, z_sh * 0.99), f"Shoulder.{side}")
        mk(f"LowerArm.{side}", (cx + sgn * elb_x, cy, z_sh * 0.99),
           (cx + sgn * hand_x * 0.82, cy, z_sh * 0.97), f"UpperArm.{side}")
        mk(f"Hand.{side}", (cx + sgn * hand_x * 0.82, cy, z_sh * 0.97),
           (cx + sgn * hand_x, cy, z_sh * 0.95), f"LowerArm.{side}")
        mk(f"UpperLeg.{side}", (cx + sgn * hip_x, cy, z_hip),
           (cx + sgn * hip_x, cy, z_knee), "Hips")
        mk(f"LowerLeg.{side}", (cx + sgn * hip_x, cy, z_knee),
           (cx + sgn * hip_x, cy, z_ankle), f"UpperLeg.{side}")
        mk(f"Foot.{side}", (cx + sgn * hip_x, cy, z_ankle),
           (cx + sgn * hip_x, cy - facing * -0.06 * H, z0 + 0.012 * H), f"LowerLeg.{side}")
        mk(f"Toes.{side}", (cx + sgn * hip_x, cy - facing * -0.06 * H, z0 + 0.012 * H),
           (cx + sgn * hip_x, cy + 0.11 * H, z0 + 0.008 * H), f"Foot.{side}")

    bpy.ops.object.mode_set(mode='OBJECT')

    # 自动权重：先选中网格，再选中骨架，ARMATURE_AUTO
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    mesh.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    try:
        bpy.ops.object.parent_set(type='ARMATURE_AUTO')
    except Exception:
        pass
    return arm


def rig_from_mesh(mesh_name=None, bones65=True):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        sel = [o for o in bpy.context.selected_objects if o.type == 'MESH']
        mesh = sel[0] if sel else None
    if mesh is None:
        return {"ok": False, "error": "没选中模型",
                "hint": "先选中要绑骨的模型，或在 mesh_name 里写名字"}

    from ..pipeline import make_vrm_human as MK
    from mathutils import Matrix

    activate(mesh)

    # 已经绑着骨架就别再造一根（否则网格会挂多个修改器，双重变形 → 看起来"反了"）
    bound = [md.object for md in mesh.modifiers
             if md.type == 'ARMATURE' and md.object is not None]
    good = [a for a in bound if sum(1 for b in a.data.bones if b.use_deform) >= 40]
    if good:
        keep = good[0]
        for md in list(mesh.modifiers):
            if md.type == 'ARMATURE' and md.object is not keep:
                mesh.modifiers.remove(md)
        return {"ok": True, "armature": keep.name, "mesh": mesh.name,
                "steps": ["已有骨架，直接复用"],
                "bones": len(keep.data.bones),
                "summary": f"{mesh.name} 已经绑在 {keep.name}（{len(keep.data.bones)} 骨），"
                           f"未重复建骨架；已清掉多余修改器"}

    # 清掉残缺/空的骨架修改器，避免残留
    for md in list(mesh.modifiers):
        if md.type == 'ARMATURE':
            mesh.modifiers.remove(md)

    steps = []
    arm = None

    # ---- A. 试 MPFB（原始 basemesh 才可用）----
    has_helpers = any(vg.name.startswith("help") or vg.name.startswith("joint")
                      for vg in mesh.vertex_groups)
    if has_helpers:
        try:
            before = set(bpy.data.objects)
            MK.safe_op(bpy.ops.mpfb.add_standard_rig)
            src_rig = next((o for o in bpy.data.objects
                            if o.type == 'ARMATURE' and o not in before), None)
            if src_rig is not None:
                steps.append("MPFB 标准骨架")
                arm, made = MK.build_vrm_rig(mesh, src_rig, name="VRM_Rig")
                arm.matrix_world = Matrix.Identity(4)
                mw = mesh.matrix_world.copy()
                if mesh.parent is not None:
                    mesh.parent = None
                mesh.matrix_world = mw
                MK.cleanup_modifiers(mesh)
                MK.bind_by_name(mesh, arm)
                if mesh.parent is not arm:
                    mw = mesh.matrix_world.copy()
                    mesh.parent = arm
                    mesh.matrix_parent_inverse = arm.matrix_world.inverted()
                    mesh.matrix_world = mw
                steps.append("VRM 骨架 %s（%d 骨）" % (arm.name, len(arm.data.bones)))
                if src_rig.name in bpy.data.objects:
                    bpy.data.objects.remove(src_rig, do_unlink=True)
                    steps.append("删原骨架")
        except Exception:
            arm = None

    # ---- B. 没有 MPFB helper：不硬建（骨名对不上会让后续控制层/权重全乱）----
    if arm is None:
        return {"ok": False,
                "error": "这个模型缺少 MPFB 的 helper 几何，无法按标准建骨",
                "hint": ("请用「建模 ▸ 模式：模型 + 骨架」重新生成一次（会自带 65 骨）；"
                         "或已有骨架时点「绑定到模型」"),
                "steps": steps}

    made65 = None
    if bones65:
        from . import rig_standard
        try:
            made65 = rig_standard.fix(arm.name)
        except Exception:
            made65 = None

    return {"ok": True, "armature": arm.name, "mesh": mesh.name, "steps": steps,
            "bones": len(arm.data.bones),
            "bones65": ({"before": made65.get("before"), "after": made65.get("after")}
                        if made65 else None),
            "summary": "%s 已建骨架 %s（%d 骨）并绑定"
                       % (mesh.name, arm.name, len(arm.data.bones))}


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
