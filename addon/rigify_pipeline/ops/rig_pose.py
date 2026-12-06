# -*- coding: utf-8 -*-
"""ops/rig_pose.py —— A-pose / T-pose 开关（把姿态写进静止姿态并烘焙网格）。

做法和「预弯」同一套：静音约束 → 摆出手臂角度 → 抓当前变形网格坐标 →
`pose.armature_apply` 把姿态变静止 → 坐标写回网格。网格不撕，骨骼与网格一起变。
"""

import math

import bpy
from mathutils import Matrix, Vector

from .base import store, activate
from .ik_controls import find_role

APOSE_DEG = -40.0    # 手臂相对水平线（负=向下，A-pose）
TPOSE_DEG = 0.0      # T-pose：手臂水平


def _pick_armature(armature_name=None):
    """优先用当前激活骨架，其次场景里第一根。"""
    if armature_name:
        return bpy.data.objects.get(armature_name)
    act = bpy.context.view_layer.objects.active
    if act is not None and act.type == 'ARMATURE':
        return act
    sel = [o for o in bpy.context.selected_objects if o.type == 'ARMATURE']
    if sel:
        return sel[0]
    return next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)


def _skinned(arm):
    return [o for o in bpy.data.objects
            if o.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == arm
                                        for m in o.modifiers)]


def _arm_dir(arm, bone_name):
    """骨骼当前姿态下的方向（armature 空间，水平面角度）。"""
    pb = arm.pose.bones.get(bone_name)
    if pb is None:
        return None
    d = (Vector(pb.tail) - Vector(pb.head))
    if d.length < 1e-6:
        return None
    return d.normalized()


def _elevation_deg(arm, bone_name):
    """手臂相对水平线的抬升角（正=向上）。"""
    d = _arm_dir(arm, bone_name)
    if d is None:
        return 0.0
    return math.degrees(math.atan2(d.z, abs(d.x) or 1e-6))


def _aim(pb, direction, arm):
    """把骨头对准目标方向（世界/armature 空间）。"""
    d = (Vector(pb.tail) - Vector(pb.head))
    if d.length < 1e-6:
        return
    d.normalize()
    t = Vector(direction).normalized()
    axis = d.cross(t)
    if axis.length < 1e-6:
        return
    rot = Matrix.Rotation(d.angle(t), 4, axis.normalized())
    pb.matrix = Matrix.Translation(pb.head) @ rot @ Matrix.Translation(-pb.head) @ pb.matrix
    bpy.context.view_layer.update()


def _set_arm_angle(arm, side, target_deg):
    """把整条手臂（上臂/前臂/手）对准目标抬升角。"""
    up = find_role(arm, "upperarm", side)
    if not up:
        return None
    sign = 1.0 if side == "L" else -1.0
    ang = math.radians(target_deg)
    d = Vector((math.cos(ang) * sign, 0.0, math.sin(ang)))
    for role in ("upperarm", "forearm", "hand"):
        name = find_role(arm, role, side)
        pb = arm.pose.bones.get(name) if name else None
        if pb is not None:
            _aim(pb, d, arm)
    bpy.context.view_layer.update()
    return round(_elevation_deg(arm, up), 2)


def set_pose(armature_name=None, pose="a"):
    """把骨架摆成 A / T pose，并把结果烘焙成静态（不改控制层）。"""
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    meshes = _skinned(arm)
    if not meshes:
        return {"ok": False, "error": "没有蒙皮网格"}
    target = APOSE_DEG if pose == "a" else TPOSE_DEG
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    activate(arm)
    bpy.ops.object.mode_set(mode='POSE')
    muted = []
    for pb in arm.pose.bones:
        for c in pb.constraints:
            if not c.mute:
                c.mute = True
                muted.append(c)
    before = {s: round(_elevation_deg(arm, find_role(arm, "upperarm", s) or ""), 1)
              for s in ("L", "R")} if True else {}
    reached = {s: _set_arm_angle(arm, s, target) for s in ("L", "R")}
    bpy.context.view_layer.update()

    baked = []
    for mo in meshes:
        dg = bpy.context.evaluated_depsgraph_get()
        ev = mo.evaluated_get(dg)
        me = ev.to_mesh()
        coords = [v.co.copy() for v in me.vertices]
        ev.to_mesh_clear()
        baked.append((mo, coords))
    bpy.ops.pose.armature_apply(selected=False)
    for mo, coords in baked:
        if len(coords) != len(mo.data.vertices):
            continue
        flat = []
        for co in coords:
            flat.extend((co.x, co.y, co.z))
        mo.data.vertices.foreach_set("co", flat)
        mo.data.update()
    for c in muted:
        c.mute = False
    bpy.ops.object.mode_set(mode='OBJECT')
    rebuilt = None
    ctl = [b.name for b in arm.data.bones
           if b.name.startswith(("CTRL_", "IK_", "POLE_"))]
    if ctl:
        # 姿态改了，原来的控制骨位置全部对不上 → 直接按新姿态重建
        from .ik_controls import build_ik_rig
        r = build_ik_rig(arm.name, foot_ik=True, hand_ik=True, spine_controls=True,
                         widgets=True, clear=True)
        rebuilt = len(r.get("controls") or [])
    ground = None
    try:
        from .rig_prep import align_to_ground
        ground = align_to_ground(arm.name)
    except Exception:
        pass
    shapes = {}
    if meshes:
        shapes = measure(meshes[0])
    return {"ok": True, "armature": arm.name, "pose": "A" if pose == "a" else "T",
            "shape": shapes, "controls_rebuilt": rebuilt, "ground": ground,
            "target_deg": target, "reached": reached, "before": before,
            "baked": [m.name for m, _c in baked]}


def _sym_error(pts, bucket=0.01):
    """左右对称误差：把右半点按 (y,z) 分桶，左半点查镜像桶里的最近点。"""
    right = {}
    for p in pts:
        if p.x < -0.02:
            key = (round(p.y / bucket), round(p.z / bucket))
            cur = right.get(key)
            right[key] = p if cur is None else cur
    worst = 0.0
    found = 0
    for p in pts:
        if p.x <= 0.02:
            continue
        key = (round(p.y / bucket), round(p.z / bucket))
        q = right.get(key)
        if q is None:
            continue
        found += 1
        worst = max(worst, (Vector((-p.x, p.y, p.z)) - q).length)
    return worst, found


def measure(mesh):
    """量网格：包围盒、表面积、对称误差（当前形变 vs 静止两套）。"""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = mesh.evaluated_get(dg)
    me = ev.to_mesh()
    mw = mesh.matrix_world
    pts = [mw @ v.co for v in me.vertices]
    area = 0.0
    try:
        sc = mw.to_scale()
        for poly in me.polygons:
            area += poly.area
        area *= sc.x * sc.y
    except Exception:
        pass
    ev.to_mesh_clear()
    if not pts:
        return {}
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    sym_now, found = _sym_error(pts)
    rest_pts = [mw @ v.co for v in mesh.data.vertices]
    sym_rest, _f2 = _sym_error(rest_pts)
    rest_area = 0.0
    try:
        sc = mw.to_scale()
        rest_area = sum(p.area for p in mesh.data.polygons) * sc.x * sc.y
    except Exception:
        pass
    return {"width": round(max(xs) - min(xs), 4), "depth": round(max(ys) - min(ys), 4),
            "height": round(max(zs) - min(zs), 4), "area": round(area, 4),
            "rest_area": round(rest_area, 4),
            "sym_now": round(sym_now, 4), "sym_rest": round(sym_rest, 4),
            "sym_matched": found, "z_min": round(min(zs), 4)}


def check_pose(armature_name=None, mesh_name=None, area_tol=0.15, sym_tol=0.02):
    """姿态形状体检：包围盒 / 表面积变化 / 对称增量 / 离地。"""
    arm = bpy.data.objects.get(armature_name) if armature_name else next(
        (o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    if mesh_name:
        meshes = [bpy.data.objects[mesh_name]] if mesh_name in bpy.data.objects else []
    else:
        meshes = [o for o in bpy.data.objects
                  if o.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == arm
                                              for m in o.modifiers)]
    meshes = [m for m in meshes if m.type == 'MESH']
    if not meshes:
        return {"ok": False, "error": "没找到蒙皮网格"}
    # A4：多网格时逐个量，取最差
    worst = {}
    total_area = total_rest = 0.0
    for mo in meshes:
        cur = measure(mo)
        if not cur:
            continue
        total_area += cur["area"]
        total_rest += cur["rest_area"]
        for k in ("width", "depth", "height"):
            worst[k] = max(worst.get(k, 0.0), cur[k])
        worst["z_min"] = min(worst.get("z_min", 1e9), cur["z_min"])
        d = cur["sym_now"] - cur["sym_rest"]
        if d > worst.get("sym_delta", -1e9):
            worst["sym_delta"] = d
            worst["sym_now"], worst["sym_rest"] = cur["sym_now"], cur["sym_rest"]
            worst["sym_matched"] = cur["sym_matched"]
    if not worst:
        return {"ok": False, "error": "网格为空"}
    cur = {"width": worst["width"], "depth": worst["depth"], "height": worst["height"],
           "area": total_area, "rest_area": total_rest,
           "sym_now": worst.get("sym_now", 0.0), "sym_rest": worst.get("sym_rest", 0.0),
           "sym_matched": worst.get("sym_matched", 0), "z_min": worst["z_min"]}
    mesh = meshes[0]
    base = cur["rest_area"] or 1.0
    area_change = (cur["area"] - cur["rest_area"]) / base
    sym_delta = cur["sym_now"] - cur["sym_rest"]
    rows = [
        {"name": "包围盒", "ok": cur["height"] > 0.3,
         "tip": f"宽 {cur['width']} · 深 {cur['depth']} · 高 {cur['height']} m"},
        {"name": "表面积", "ok": abs(area_change) <= area_tol,
         "tip": f"相对静止 {area_change*100:+.1f}%（阈值 ±{area_tol*100:.0f}%）"},
        {"name": "对称增量", "ok": sym_delta <= sym_tol,
         "tip": (f"姿态 {cur['sym_now']*100:.1f} cm − 静止 {cur['sym_rest']*100:.1f} cm "
                 f"= {sym_delta*100:+.1f} cm（阈值 {sym_tol*100:.0f} cm，匹配 {cur['sym_matched']} 点）")},
        {"name": "离地", "ok": -0.02 <= cur["z_min"] <= 0.25,
         "tip": f"最低点 {cur['z_min']} m"},
    ]
    fails = [r for r in rows if not r["ok"]]
    return {"ok": not fails, "armature": arm.name,
            "mesh": mesh.name if len(meshes) == 1 else f"{len(meshes)} 个网格",
            "rows": rows, "fails": len(fails), "metrics": cur}


class RP_OT_pose_check(bpy.types.Operator):
    bl_idname = "rp.pose_check"
    bl_label = "姿态形状检查"
    bl_description = "量当前姿态下的包围盒/表面积变化/左右对称/离地高度，判断有没有撕扯或塌陷"
    bl_options = {'REGISTER'}

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = check_pose(act.name if act and act.type == 'ARMATURE' else None)
        store(rep)
        if not rep.get("ok"):
            for r in rep.get("rows", []):
                if not r["ok"]:
                    self.report({'WARNING'}, f"{r['name']}：{r['tip']}")
            if rep.get("error"):
                self.report({'ERROR'}, rep["error"])
        else:
            self.report({'INFO'}, "姿态形状正常")
        return {'FINISHED'}


class RP_OT_rig_pose(bpy.types.Operator):
    bl_idname = "rp.rig_pose"
    bl_label = "切换 A/T Pose"
    bl_description = ("把手臂摆成 A-pose（约 40°）或 T-pose（水平），并把结果烘焙成静止姿态，"
                      "网格同步不撕")
    bl_options = {'REGISTER', 'UNDO'}

    pose: bpy.props.EnumProperty(name="姿态", items=[("a", "A-Pose", ""), ("t", "T-Pose", "")],
                                 default="a")

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = set_pose(act.name if act and act.type == 'ARMATURE' else None,
                       self.pose)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{rep['pose']} Pose：手臂 {rep['reached']}°（目标 {rep['target_deg']}°）")
        return {'FINISHED'}


def register_props():
    bpy.types.Scene.rp_pose_target = bpy.props.EnumProperty(
        name="姿态", items=[("a", "A-Pose", ""), ("t", "T-Pose", "")], default="a")


def unregister_props():
    if hasattr(bpy.types.Scene, "rp_pose_target"):
        delattr(bpy.types.Scene, "rp_pose_target")


def toggle_pose(armature_name=None):
    """A ↔ T 一键切换；中文名：A/T 一键切换（自动重建控制层）。"""
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    up = find_role(arm, "upperarm", "L")
    cur = round(_elevation_deg(arm, up), 1) if up else 0.0
    target = "a" if cur > -20 else "t"
    rep = set_pose(arm.name, target)
    rep["from_deg"] = cur
    rep["to"] = target
    return rep


class RP_OT_pose_toggle(bpy.types.Operator):
    bl_idname = "rp.pose_toggle"
    bl_label = "A/T 一键切换"
    bl_description = ("在 A-pose 与 T-pose 之间一键切换；自动把结果烘焙进静止姿态，"
                      "并重建 IK 控制层（控制器不会错位）")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = toggle_pose(act.name if act and act.type == 'ARMATURE' else None)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"切到 {rep['pose']} Pose（手臂 {rep['reached']}°，"
                              f"控制骨重建 {rep.get('controls_rebuilt') or 0} 根）")
        return {'FINISHED'}


CLASSES = (RP_OT_rig_pose, RP_OT_pose_toggle, RP_OT_pose_check)
