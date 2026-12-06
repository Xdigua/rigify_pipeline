# -*- coding: utf-8 -*-
"""ops/rig_prep.py —— 解决上轮列的三个限制：
1. `rp.rig_normalize`：骨架归正（应用旋转/缩放），FBX 导入的 0.01 缩放/90° 旋转一键修平
2. `rp.rig_prebend`：膝盖/手肘预弯（写进静止姿态，IK 不再受直腿奇异点影响）
3. 手 IK 已在 ik_controls 里，这里只管极向方向 + 选项
"""

import math

import bpy
from mathutils import Vector

from .base import store, activate
from .ik_controls import find_role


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


def _arm(armature_name=None):
    if armature_name:
        return bpy.data.objects.get(armature_name)
    return next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)


def _skinned(arm):
    return _skinned_meshes(arm)


def _skinned_meshes(arm):
    return [o for o in bpy.data.objects
            if o.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == arm
                                        for m in o.modifiers)]


def normalize_rig(armature_name=None):
    return normalize(armature_name)


def normalize(armature_name=None):
    """归正：应用骨架（及其蒙皮网格）的**旋转与缩放**，并报告两者前后值。"""
    import math as _math

    arm = _arm(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    meshes_all = _skinned_meshes(arm)
    bones_scaled = [pb.name for pb in arm.pose.bones
                    if any(abs(v - 1.0) > 1e-4 for v in pb.scale)]
    mesh_scaled = [o.name for o in meshes_all
                   if any(abs(v - 1.0) > 1e-4 for v in o.scale)]
    before = {"scale": [round(v, 4) for v in arm.scale],
              "rot_deg": [round(_math.degrees(v), 2) for v in arm.rotation_euler],
              "bones_scaled": len(bones_scaled), "meshes_scaled": mesh_scaled}
    if (abs(arm.scale.x - 1) < 1e-4 and abs(arm.scale.y - 1) < 1e-4
            and abs(arm.scale.z - 1) < 1e-4 and max(abs(v) for v in arm.rotation_euler) < 1e-4):
        return {"ok": True, "armature": arm.name,
                "skipped": "无需归正：旋转 0° / 缩放 1.00",
                "before": before}
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    arm.select_set(True)
    meshes = meshes_all
    for m in meshes:
        m.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    after = {"scale": [round(v, 4) for v in arm.scale],
             "rot_deg": [round(_math.degrees(v), 2) for v in arm.rotation_euler],
             "bones_scaled": len([pb for pb in arm.pose.bones
                                  if any(abs(v - 1.0) > 1e-4 for v in pb.scale)])}
    rep = {"ok": True, "armature": arm.name, "meshes": [m.name for m in meshes],
           "before": before, "after": after}
    if after["bones_scaled"]:
        rep["hint"] = (f"还有 {after['bones_scaled']} 根骨带缩放（骨骼级）；"
                       "归正只处理物体级旋转/缩放，骨骼级需在姿态模式清变换")
    return rep


def _mute_constraints(arm, mute=True):
    for pb in arm.pose.bones:
        for c in pb.constraints:
            c.mute = mute


def _rot_about(arm, bone_name, pivot, axis, deg):
    """绕 pivot（世界/骨架空间点）与 axis 旋转某骨。"""
    pb = arm.pose.bones.get(bone_name)
    if pb is None:
        return
    from mathutils import Matrix
    R = (Matrix.Translation(pivot) @ Matrix.Rotation(math.radians(deg), 4, axis)
         @ Matrix.Translation(-pivot))
    pb.matrix = R @ pb.matrix
    bpy.context.view_layer.update()


def _bend_chain(arm, upper, lower, end_bone, deg, want_sign, direction=1.0):
    """在 upper→lower→end 链上弯曲：deg 是**增量**，direction=+1 正弯、-1 还原。"""
    from mathutils import Vector
    b_up = arm.data.bones.get(upper)
    b_lo = arm.data.bones.get(lower)
    if b_up is None or b_lo is None or abs(deg) < 1e-6:
        return 0.0
    hip = Vector(b_up.head_local)
    knee = Vector(b_lo.head_local)
    ankle = Vector(b_lo.tail_local)
    axis = (knee - hip).cross(ankle - knee)
    if axis.length < 1e-6:
        axis = Vector((1.0, 0.0, 0.0))
    axis.normalize()
    # 先确定"正弯"的方向符号：让末端朝 want_sign 指的轴走
    probe = 0.05
    best_sign, best_score = 1.0, -1e9
    for sign in (1.0, -1.0):
        _rot_about(arm, lower, knee, axis, probe * sign)
        pos = Vector(arm.pose.bones[lower].tail)
        score = pos.y * want_sign
        _rot_about(arm, lower, knee, axis, -probe * sign)
        if score > best_score:
            best_sign, best_score = sign, score
    applied = deg * best_sign * direction
    _rot_about(arm, lower, knee, axis, applied)
    if end_bone:
        _rot_about(arm, end_bone, Vector(arm.pose.bones[lower].tail), axis, -applied * 0.5)
    return applied


_PREBEND_UNDO = {}


def _prune_undo():
    """清掉已被删除骨架的快照，避免字典泄漏。"""
    for k in list(_PREBEND_UNDO):
        if k not in bpy.data.objects:
            _PREBEND_UNDO.pop(k, None)


def _snapshot(arm, meshes):
    """记录预弯前的骨矩阵与网格坐标，供「还原预弯」精确撤回。"""
    activate(arm)
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.mode_set(mode='EDIT')
    bones = {eb.name: (eb.head.copy(), eb.tail.copy(), eb.roll)
             for eb in arm.data.edit_bones}
    bpy.ops.object.mode_set(mode='OBJECT')
    coords = {}
    for mo in meshes:
        coords[mo.name] = [v.co.copy() for v in mo.data.vertices]
    _PREBEND_UNDO[arm.name] = {"bones": bones, "coords": coords}


def _restore(arm):
    snap = _PREBEND_UNDO.get(arm.name)
    if not snap:
        return False
    bpy.context.view_layer.objects.active = arm
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    activate(arm)
    bpy.ops.object.mode_set(mode='EDIT')
    ebs = arm.data.edit_bones
    for name, (head, tail, roll) in snap["bones"].items():
        eb = ebs.get(name)
        if eb is None:
            continue
        eb.head = head
        eb.tail = tail
        eb.roll = roll
    bpy.ops.object.mode_set(mode='OBJECT')
    for name, co in snap["coords"].items():
        mo = bpy.data.objects.get(name)
        if mo is None or len(co) != len(mo.data.vertices):
            continue
        flat = []
        for c in co:
            flat.extend((c.x, c.y, c.z))
        mo.data.vertices.foreach_set("co", flat)
        mo.data.update()
    return True


def _bend_angle(arm, upper, lower):
    """实测弯曲角（读**姿态**下的骨位置，静止时等价于 rest）。"""
    pb_up = arm.pose.bones.get(upper)
    pb_lo = arm.pose.bones.get(lower)
    if pb_up is None or pb_lo is None:
        return None
    from mathutils import Vector as V
    knee = V(pb_lo.head)
    v1 = V(pb_up.head) - knee
    v2 = V(pb_lo.tail) - knee
    if v1.length < 1e-6 or v2.length < 1e-6:
        return None
    return round(180.0 - math.degrees(v1.angle(v2)), 2)


def measure_prebend(armature_name=None):
    """读当前实际预弯角度（左右取平均），用于和面板目标比较。"""
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    out = {}
    for side in ("L", "R"):
        up = find_role(arm, "upleg", side)
        lo = find_role(arm, "leg", side)
        fa = find_role(arm, "forearm", side)
        ua = find_role(arm, "upperarm", side)
        if up and lo:
            out[f"knee_{side}"] = _bend_angle(arm, up, lo)
        if ua and fa:
            out[f"elbow_{side}"] = _bend_angle(arm, ua, fa)
    knees = [v for k, v in out.items() if k.startswith("knee") and v is not None]
    elbows = [v for k, v in out.items() if k.startswith("elbow") and v is not None]
    return {"ok": True, "armature": arm.name, "detail": out,
            "knee": round(sum(knees) / len(knees), 2) if knees else 0.0,
            "elbow": round(sum(elbows) / len(elbows), 2) if elbows else 0.0}


def _set_bend(arm, upper, lower, end_bone, target, want_sign=1.0, tol=0.15,
              max_step=2.0, max_iter=40):
    """闭环把关节弯到 target 度（每步 ≤2°，实测反馈；轴向不对会自动换向，失败就中止）。"""
    cur = _bend_angle(arm, upper, lower)
    if cur is None:
        return None
    if abs(target - cur) <= tol:
        return cur
    sign = 1.0
    for i in range(max_iter):
        if abs(target - cur) <= tol:
            return cur
        step = max(-max_step, min(max_step, target - cur))
        before = cur
        _bend_chain(arm, upper, lower, end_bone, abs(step), want_sign,
                    sign if step > 0 else -sign)
        cur = _bend_angle(arm, upper, lower)
        if cur is None:
            return None
        # 几乎没变化（转到相切方向了）或越转越远 → 换向并撤回这一步
        if (abs(cur - before) < 0.02 or abs(target - cur) > abs(target - before)) and i < 6:
            _bend_chain(arm, upper, lower, end_bone, abs(step), want_sign,
                        -sign if step > 0 else sign)
            cur = _bend_angle(arm, upper, lower) or before
            sign = -sign
            continue
        # 安全阀：偏离目标太远说明轴不对，撤回并中止
        if abs(cur - target) > 60:
            _bend_chain(arm, upper, lower, end_bone, abs(cur - before), want_sign,
                        -1.0 if cur > before else 1.0)
            return _bend_angle(arm, upper, lower)
    return _bend_angle(arm, upper, lower)


def prebend(armature_name=None, knee_deg=4.0, elbow_deg=3.0, bake=True,
            normalize=True):
    """膝/肘预弯（幂等）：只补"目标 − 已弯"的差值，重复执行不会越弯越变形。"""
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    meshes = _skinned(arm)
    if not meshes:
        return {"ok": False, "error": "没有蒙皮网格，预弯没有意义"}

    # A1：以**实测膝角**为准（撤销/手工改过骨也能判断对），属性只作兜底
    m = measure_prebend(arm.name)
    cur_knee = m.get("knee") if m.get("ok") else None
    cur_elbow = m.get("elbow") if m.get("ok") else None
    if cur_knee is None:
        cur_knee = float(arm.get("rp_prebend_knee", 0.0) or 0.0)
    if cur_elbow is None:
        cur_elbow = float(arm.get("rp_prebend_elbow", 0.0) or 0.0)
    d_knee = knee_deg - cur_knee
    d_elbow = elbow_deg - cur_elbow
    if abs(d_knee) < 0.2 and abs(d_elbow) < 0.2:
        return {"ok": True, "armature": arm.name, "skipped": "已经是目标角度",
                "knee_deg": cur_knee, "elbow_deg": cur_elbow}

    _prune_undo()
    _snapshot(arm, meshes)
    norm = None
    if normalize:
        norm = normalize_rig(arm.name)
    activate(arm)
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.mode_set(mode='POSE')
    _mute_constraints(arm, True)
    # 关键：烘焙前必须脱离动画并清姿态，否则会把"当前姿态"烘进网格（手指就是这样被永久压坏的）
    saved_action = None
    if arm.animation_data and arm.animation_data.action:
        saved_action = arm.animation_data.action
        arm.animation_data.action = None
    bpy.ops.pose.select_all(action='SELECT')
    bpy.ops.pose.transforms_clear()

    touched = []
    achieved = {}
    for side in ("L", "R"):
        up = find_role(arm, "upleg", side)
        lo = find_role(arm, "leg", side)
        foot = find_role(arm, "foot", side)
        if up and lo:
            # 膝往身后弯（+Y）
            achieved[f"knee_{side}"] = _set_bend(arm, up, lo, foot, float(knee_deg), 1.0)
            touched.append(lo)
        ua = find_role(arm, "upperarm", side)
        fa = find_role(arm, "forearm", side)
        hand = find_role(arm, "hand", side)
        if ua and fa:
            # 肘往身前弯（-Y）
            achieved[f"elbow_{side}"] = _set_bend(arm, ua, fa, hand, float(elbow_deg), -1.0)
            touched.append(fa)
    bpy.context.view_layer.update()

    baked = []
    if bake:
        for mo in meshes:
            dg = bpy.context.evaluated_depsgraph_get()
            ev = mo.evaluated_get(dg)
            me = ev.to_mesh()
            coords = [v.co.copy() for v in me.vertices]
            ev.to_mesh_clear()
            baked.append((mo, coords))
    bpy.ops.pose.armature_apply(selected=False)
    if bake:
        for mo, coords in baked:
            if len(coords) != len(mo.data.vertices):
                continue
            flat = []
            for co in coords:
                flat.extend((co.x, co.y, co.z))
            mo.data.vertices.foreach_set("co", flat)
            mo.data.update()
    _mute_constraints(arm, False)
    bpy.ops.object.mode_set(mode='OBJECT')
    if saved_action is not None and arm.animation_data is not None:
        arm.animation_data.action = saved_action
    arm["rp_prebend_knee"] = float(knee_deg)
    arm["rp_prebend_elbow"] = float(elbow_deg)
    return {"ok": True, "armature": arm.name, "normalized": norm,
            "knee_deg": knee_deg, "elbow_deg": elbow_deg,
            "delta": [round(d_knee, 2), round(d_elbow, 2)],
            "achieved": achieved,
            "detached_action": saved_action.name if saved_action else None,
            "bones": touched, "baked": [m.name for m, _c in baked]}


def align_to_ground(armature_name=None):
    """把角色整体抬/降到脚底贴地：**骨骼与网格一起平移**，不改物体变换。"""
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    meshes = _skinned(arm)
    if not meshes:
        return {"ok": False, "error": "没有蒙皮网格"}
    dg = bpy.context.evaluated_depsgraph_get()
    zmin = 1e9
    for mo in meshes:
        ev = mo.evaluated_get(dg)
        me = ev.to_mesh()
        mw = mo.matrix_world
        for v in me.vertices:
            z = (mw @ v.co).z
            if z < zmin:
                zmin = z
        ev.to_mesh_clear()
    if abs(zmin) < 1e-5:
        return {"ok": True, "armature": arm.name, "shift": 0.0}
    activate(arm)
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    from mathutils import Vector as V
    dz = -zmin
    bpy.ops.object.mode_set(mode='EDIT')
    for eb in arm.data.edit_bones:
        eb.head = eb.head + V((0.0, 0.0, dz))
        eb.tail = eb.tail + V((0.0, 0.0, dz))
    bpy.ops.object.mode_set(mode='OBJECT')
    for mo in meshes:                     # 网格同步平移（保持绑定关系不变）
        mw = mo.matrix_world
        inv = mw.inverted()
        for v in mo.data.vertices:
            v.co = inv @ ((mw @ v.co) + V((0.0, 0.0, dz)))
        mo.data.update()
    return {"ok": True, "armature": arm.name, "shift": round(dz, 5)}


def register_props():
    S = bpy.types.Scene
    S.rp_prebend_knee = bpy.props.FloatProperty(name="膝盖", default=4.0, min=0.0, max=25.0)
    S.rp_prebend_elbow = bpy.props.FloatProperty(name="手肘", default=3.0, min=0.0, max=25.0)


def unregister_props():
    for n in ("knee", "elbow"):
        if hasattr(bpy.types.Scene, "rp_prebend_" + n):
            delattr(bpy.types.Scene, "rp_prebend_" + n)


def reset_prebend(armature_name=None):
    """还原预弯：撤回上一次预弯（骨矩阵 + 网格坐标），并重新贴地。"""
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    snap = _PREBEND_UNDO.get(arm.name)
    if not snap:
        # 没有快照（重开文件/Ctrl+Z 后）：退回"反向转回 0"
        knee = float(arm.get("rp_prebend_knee", 0.0) or 0.0)
        elbow = float(arm.get("rp_prebend_elbow", 0.0) or 0.0)
        if abs(knee) < 0.2 and abs(elbow) < 0.2:
            return {"ok": True, "armature": arm.name, "skipped": "没有可还原的预弯",
                    "ground": align_to_ground(arm.name)}
        rep = prebend(arm.name, 0.0, 0.0, True, True)
        rep["ground"] = align_to_ground(arm.name)
        rep["reset"] = True
        rep["approximate"] = True
        return rep
    ok = _restore(arm)
    arm["rp_prebend_knee"] = 0.0
    arm["rp_prebend_elbow"] = 0.0
    _PREBEND_UNDO.pop(arm.name, None)
    ground = align_to_ground(arm.name)
    return {"ok": bool(ok), "armature": arm.name, "reset": True,
            "restored_bones": len(snap["bones"]), "ground": ground}


class RP_OT_prebend_reset(bpy.types.Operator):
    bl_idname = "rp.prebend_reset"
    bl_label = "还原预弯"
    bl_description = "把膝盖/手肘的预弯角度转回 0°（反向烘焙），并重新贴地"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = reset_prebend(act.name if act and act.type == 'ARMATURE' else None)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        if rep.get("skipped"):
            self.report({'INFO'}, "本来就是 0°，没有需要还原的预弯")
        else:
            self.report({'INFO'}, f"已还原预弯，贴地 {rep.get('ground', {}).get('shift')} m")
        return {'FINISHED'}


class RP_OT_rig_normalize(bpy.types.Operator):
    bl_idname = "rp.rig_normalize"
    bl_label = "归正骨架"
    bl_description = "应用骨架的旋转与缩放（已是 1/0 时直接跳过），避免后续烘焙算歪"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = normalize(act.name if act and act.type == 'ARMATURE' else None)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        if rep.get("skipped"):
            self.report({'INFO'}, rep["skipped"])
        else:
            b0, a0 = rep.get("before", {}), rep.get("after", {})
            self.report({'INFO'}, f"归正：旋转 {b0.get('rot_deg')}° → {a0.get('rot_deg')}°，"
                                  f"缩放 {b0.get('scale')} → {a0.get('scale')}")
        return {'FINISHED'}


class RP_OT_rig_prebend(bpy.types.Operator):
    bl_idname = "rp.rig_prebend"
    bl_label = "预弯并烘焙"
    bl_description = ("在膝/肘做出轻微弯曲并烘焙进静止姿态（幂等：只补差值，"
                      "重复点击不会越弯越变形）")
    bl_options = {'REGISTER', 'UNDO'}

    knee_deg: bpy.props.FloatProperty(name="膝", default=4.0, min=0.0, max=30.0,
                                      description="膝盖预弯角度")
    elbow_deg: bpy.props.FloatProperty(name="肘", default=3.0, min=0.0, max=30.0,
                                       description="手肘预弯角度")
    bake: bpy.props.BoolProperty(name="同步烘焙网格", default=True)
    ground: bpy.props.BoolProperty(name="烘焙后贴地", default=True)

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = prebend(act.name if act and act.type == 'ARMATURE' else None,
                      self.knee_deg, self.elbow_deg, self.bake)
        if rep.get("ok") and self.ground:
            rep["ground"] = align_to_ground(rep.get("armature"))
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        if rep.get("skipped"):
            self.report({'INFO'}, f"预弯已是目标角度（{rep.get('knee_deg')}° / "
                                  f"{rep.get('elbow_deg')}°），未改动")
        else:
            self.report({'INFO'}, f"预弯 {self.knee_deg}° / {self.elbow_deg}°，"
                                  f"改动 {len(rep.get('bones') or [])} 骨，"
                                  f"烘焙 {len(rep.get('baked') or [])} 网格")
        return {'FINISHED'}


class RP_OT_align_ground(bpy.types.Operator):
    bl_idname = "rp.align_ground"
    bl_label = "贴地对齐"
    bl_description = "把角色整体抬/降到脚底刚好贴地（骨骼与网格一起平移，不改物体变换）"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = align_to_ground(act.name if act and act.type == 'ARMATURE' else None)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"贴地完成，平移 {rep.get('shift')} m")
        return {'FINISHED'}


CLASSES = (RP_OT_align_ground, RP_OT_prebend_reset, RP_OT_rig_normalize, RP_OT_rig_prebend)
