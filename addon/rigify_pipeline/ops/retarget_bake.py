# -*- coding: utf-8 -*-
"""ops/retarget_bake.py —— 世界空间重定向烘焙（与骨骼轴向约定无关）。

原理：
    源骨在世界空间的旋转增量 q = W_pose · W_rest⁻¹
    目标骨世界朝向 = q · (目标骨静止世界朝向)
这样与"源/目标静止滚转差 90°"完全无关。

用法：
    rp.retarget_bake(armature_name=..., source_rig="Armature", frames=(1, 32))
输出：在目标骨架上新建动作 `RP_<源动作名>`，逐帧写回旋转（以及髋部平移）。
"""

import bpy
from mathutils import Matrix, Vector

from .base import store
from .ik_controls import _pick_armature, find_role

_KEEP_LOC = ("hips", "root")


def _finger_tip_extra(src):
    """目标远节 ← 源第 3 节；若源有第 4 节，记下来当补充弯曲。"""
    from .bone_map import _role_of, _target_for
    extra = {}
    for b in src.data.bones:
        role, side, idx = _role_of(b.name)
        if role not in ("index", "middle", "ring", "pinky", "thumb") or idx != 4:
            continue
        base = b.name[:-1] + "3"
        if base in src.data.bones:
            extra[b.name[:-1] + "3"] = b.name
    return extra


def _pairs(arm, src, include_fingers=False):
    """纯按角色/命名配对（不依赖任何外部插件的映射表）。"""
    from .bone_map import _role_of, _target_for
    out, used_src, used_tgt = [], set(), set()
    for b in src.data.bones:
        role, side, idx = _role_of(b.name)
        if not role:
            continue
        if not include_fingers and role in ("index", "middle", "ring", "pinky", "thumb"):
            continue
        t = _target_for(arm, b.name)
        if not t or t in used_tgt or t not in arm.data.bones:
            continue
        out.append((b.name, t))
        used_src.add(b.name)
        used_tgt.add(t)
    return out


def _control_map(arm):
    """变形骨 → 控制骨（控制骨通过 COPY_ROTATION 驱动它）。"""
    out = {}
    for pb in arm.pose.bones:
        for c in pb.constraints:
            if c.type in ('COPY_ROTATION', 'COPY_TRANSFORMS') and c.subtarget:
                sub = c.subtarget
                if sub.startswith(("CTRL_", "IK_", "POLE_", "FK_")):
                    out.setdefault(pb.name, sub)
    return out


def unmute_all(armature_name=None):
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    n = 0
    for pb in arm.pose.bones:
        for c in pb.constraints:
            if c.mute:
                c.mute = False
                n += 1
    return {"ok": True, "armature": arm.name, "unmuted": n,
            "summary": f"{arm.name}：解冻 {n} 个约束"}


def _world_rot(obj, bone_name):
    """骨在世界空间的旋转（四元数）。"""
    pb = obj.pose.bones.get(bone_name)
    if pb is None:
        return None
    return (obj.matrix_world @ pb.matrix).to_quaternion()


def _rest_world_rot(obj, bone_name):
    b = obj.data.bones.get(bone_name)
    if b is None:
        return None
    return (obj.matrix_world @ b.matrix_local).to_quaternion()


def bake(armature_name=None, source_rig=None, frame_start=None, frame_end=None,
         with_location=True, action_name="", restore_constraints=False,
         include_fingers=False, target="auto", in_place=True):
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到目标骨架"}
    sc = bpy.context.scene
    sname = source_rig or getattr(sc, "source_rig", "") or ""
    src = bpy.data.objects.get(sname)
    if src is None or src.type != 'ARMATURE':
        return {"ok": False, "error": f"没找到源骨架（{sname or '空'}）"}
    if not src.animation_data or not src.animation_data.action:
        return {"ok": False, "error": "源骨架没有动作"}

    # 源骨架若挂的是"已重定向"的动作（*_remap），换成同场景里原始的 Mixamo 骨架
    switched = ""
    if "_remap" in str(src.animation_data.action.name):
        for o in bpy.data.objects:
            if o is src or o.type != 'ARMATURE' or not o.animation_data or not o.animation_data.action:
                continue
            if "_remap" in str(o.animation_data.action.name):
                continue
            if len(o.data.bones) < 20:
                continue
            src, switched = o, o.name
            break

    sact = src.animation_data.action
    f0 = int(frame_start if frame_start is not None else round(sact.frame_range[0]))
    f1 = int(frame_end if frame_end is not None else round(sact.frame_range[1]))
    if f1 <= f0:
        return {"ok": False, "error": f"帧范围不合法：{f0}~{f1}"}

    pairs = _pairs(arm, src, include_fingers)
    if not pairs:
        return {"ok": False, "error": "没有可用的骨配对（检查源骨架是否与目标骨架同构）"}
    src_of = {t: s for s, t in pairs}
    targets = [t for _s, t in pairs]

    # 层级排序：父骨先算
    def depth(name):
        d, b = 0, arm.data.bones.get(name)
        while b and b.parent:
            d += 1
            b = b.parent
        return d
    targets.sort(key=depth)

    rest = {n: arm.matrix_world @ arm.data.bones[n].matrix_local for n in targets}
    rest_dir_t = {n: (rest[n].to_3x3() @ Vector((0, 1, 0))).normalized() for n in targets}
    rest_dir_s = {}
    for _s, _t in pairs:
        b = src.data.bones.get(_s)
        if b is not None:
            rest_dir_s[_s] = ((src.matrix_world.to_3x3() @ b.matrix_local.to_3x3())
                              @ Vector((0, 1, 0))).normalized()
    rest_src_rot = {s: _rest_world_rot(src, s) for s, _t in pairs}
    finger_extra = _finger_tip_extra(src) if include_fingers else {}
    extra_of = {}
    for s_name, t_name in pairs:
        e = finger_extra.get(s_name)
        if e:
            extra_of[t_name] = (s_name, e)
    rest_h = {n: rest[n].to_translation() for n in targets}

    name = action_name or f"RP_{sact.name}"
    if name in bpy.data.actions:
        bpy.data.actions.remove(bpy.data.actions[name])
    act = bpy.data.actions.new(name)
    if arm.animation_data is None:
        arm.animation_data_create()
    old_action = arm.animation_data.action
    arm.animation_data.action = act
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        # 清掉上一轮残留姿态：没被驱动的骨（手指、控制骨）必须回到静止
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)

    hips_t = find_role(arm, "hips")
    hips_s = src_of.get(hips_t) if hips_t else None

    # 腿长比：源比目标高时，髋部位移必须按比例缩，否则腿会被拉长
    def _leg_len(obj, foot_names):
        for n in foot_names:
            if n in obj.data.bones:
                h = (obj.matrix_world @ obj.data.bones[n].head_local)
                hip = obj.pose.bones.get("Hips") or obj.pose.bones.get("mixamorig:Hips")
                if hip is not None:
                    hz = obj.matrix_world @ obj.data.bones[hip.name].head_local
                    return abs(h.z - hz.z)
        return None
    leg_t = _leg_len(arm, ("Foot.L", "Foot.R"))
    leg_s = _leg_len(src, ("mixamorig:LeftFoot", "mixamorig:RightFoot"))
    loc_scale = 1.0
    if leg_t and leg_s and leg_s > 1e-6:
        loc_scale = max(0.5, min(2.0, leg_t / leg_s))
    hip0 = None
    prev_frame = sc.frame_current

    # 约束会覆盖烘焙结果（IK 会把四肢钉在控制骨上、扭转骨会额外加旋转）→ 先全部静音
    muted = []
    for pb in arm.pose.bones:
        for c in pb.constraints:
            if not c.mute:
                c.mute = True
                muted.append(c)

    from mathutils import Quaternion
    # 烘到控制骨还是变形骨
    ctrl = _control_map(arm)
    use_ctrl = (str(target).lower() in ("auto", "controls", "ctrl")) and bool(ctrl)
    write_of = {t: (ctrl.get(t, t) if use_ctrl else t) for t in targets}
    if use_ctrl:
        # 控制层要保持启用，否则烤完手柄还是死的；
        # 但 IK_/POLE_ 的约束必须继续静音，否则 IK 会把腿"抢"回去（朝向差 110°）
        for pb in arm.pose.bones:
            for c in pb.constraints:
                if (c.subtarget or "").startswith(("IK_", "POLE_")):
                    c.mute = True
                else:
                    c.mute = False
        muted = [c for pb in arm.pose.bones for c in pb.constraints if c.mute]
    parent_of = {t: (arm.data.bones[t].parent.name if arm.data.bones[t].parent else None)
                 for t in targets}
    rest_rot = {t: (arm.matrix_world @ arm.data.bones[t].matrix_local).to_quaternion()
                for t in targets}

    for f in range(f0, f1 + 1):
        sc.frame_set(f)
        bpy.context.view_layer.update()

        # 髋部世界位移增量（第 1 帧为基准）
        hip_delta = None
        if with_location and hips_t and hips_s:
            ps = src.pose.bones.get(hips_s)
            if ps is not None:
                src_now = src.matrix_world @ ps.head
                src_rest = src.matrix_world @ src.data.bones[hips_s].head_local
                if hip0 is None:
                    hip0 = src_now - src_rest
                hip_delta = ((src_now - src_rest) - hip0) * loc_scale
                if in_place:
                    # 原地动作：保留上下起伏，去掉前进/横移
                    hip_delta = Vector((0.0, 0.0, hip_delta.z))

        delta_of = {}
        for t in targets:
            s_bone = src_of[t]
            q_now = _world_rot(src, s_bone)
            if q_now is None:
                continue
            # 方向对齐：把目标骨从它的静止骨向转到源骨当前骨向（最短弧）
            pb_s = src.pose.bones.get(s_bone)
            if pb_s is None:
                continue
            pose_dir = (src.matrix_world.to_3x3() @ (Vector(pb_s.tail) - Vector(pb_s.head)))
            if pose_dir.length < 1e-8:
                continue
            pose_dir.normalize()
            # 远节：把源第 4 节的朝向也混一半进来（4 节 → 3 节的压缩）
            ex = extra_of.get(t)
            if ex:
                pb_e = src.pose.bones.get(ex[1])
                if pb_e is not None:
                    d2 = (src.matrix_world.to_3x3() @ (Vector(pb_e.tail) - Vector(pb_e.head)))
                    if d2.length > 1e-8:
                        d2.normalize()
                        pose_dir = (pose_dir + d2).normalized()
            delta_of[t] = rest_dir_t[t].rotation_difference(pose_dir)

        for t in targets:
            d_bone = delta_of.get(t)
            if d_bone is None:
                continue
            # 父骨（沿链向上找已映射的祖先）
            p = parent_of.get(t)
            d_parent = Quaternion()
            while p:
                if p in delta_of:
                    d_parent = delta_of[p]
                    break
                p = parent_of.get(p)
            q_local = d_parent.inverted() @ d_bone
            R = rest_rot[t]
            q_basis = R.inverted() @ q_local @ R
            w = write_of.get(t, t)
            pb = arm.pose.bones[w]
            pb.rotation_mode = 'QUATERNION'
            pb.rotation_quaternion = q_basis
            if t == hips_t and hip_delta is not None:
                basis3 = (arm.matrix_world @ arm.data.bones[t].matrix_local).to_3x3().inverted()
                pb.location = basis3 @ hip_delta

        bpy.context.view_layer.update()
        for t in targets:
            w = write_of.get(t, t)
            pb = arm.pose.bones.get(w)
            if pb is None:
                continue
            pb.keyframe_insert("rotation_quaternion", frame=f, group=w)
            if t == hips_t and hip_delta is not None:
                pb.keyframe_insert("location", frame=f, group=w)

    if restore_constraints:               # 默认不还原：IK/控制层会覆盖烘焙结果
        for c in muted:
            c.mute = False
    sc.frame_set(prev_frame)
    for fc in act.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = 'BEZIER'
    act.use_fake_user = True
    return {"ok": True, "armature": arm.name, "source": src.name,
            "source_switched": switched,
            "action": act.name, "frames": [f0, f1],
            "pairs": len(pairs), "targets_controls": use_ctrl,
            "loc_scale": round(loc_scale, 3), "in_place": bool(in_place),
            "muted_constraints": len(muted),
            "constraints_left_muted": not restore_constraints,
            "previous_action": old_action.name if old_action else None}


class RP_OT_retarget_bake(bpy.types.Operator):
    bl_idname = "rp.retarget_bake"
    bl_label = "世界空间重定向烘焙"
    bl_description = ("按「世界旋转增量」把源动作烘到本骨架：不受源/目标骨轴向差异影响，"
                      "动作会和参考一致。会新建 RP_<源动作名> 动作")
    bl_options = {'REGISTER', 'UNDO'}

    source_rig: bpy.props.StringProperty(name="源骨架", default="")
    use_source_range: bpy.props.BoolProperty(name="用源动作帧范围", default=True)
    in_place: bpy.props.BoolProperty(
        name="原地动作", default=True,
        description="去掉水平位移，只保留上下起伏（走路/跑步循环应该开）")
    target: bpy.props.EnumProperty(
        name="烘焙目标", default="auto",
        items=[("auto", "自动", "有控制层就烘到控制骨（手柄能动），否则烘到变形骨"),
               ("controls", "控制骨", "烘到 CTRL_/IK_ 手柄，约束保持启用"),
               ("deform", "变形骨", "直接烘到变形骨，会静音控制层")],
        description="烘到哪里")
    include_fingers: bpy.props.BoolProperty(
        name="包含手指", default=False,
        description="默认不烘焙手指：源每指 4 节、本骨架 3 节+指尖，节数不一致会把手指卷成一团")
    restore_constraints: bpy.props.BoolProperty(
        name="烘焙后恢复约束", default=False,
        description="默认不恢复：IK 控制层会覆盖烘焙结果，想要 FK 播放请保持关闭")
    frame_start: bpy.props.IntProperty(name="起始帧", default=1)
    frame_end: bpy.props.IntProperty(name="结束帧", default=32)

    def execute(self, context):
        act = context.view_layer.objects.active
        fs = None if self.use_source_range else self.frame_start
        fe = None if self.use_source_range else self.frame_end
        rep = bake(act.name if act and act.type == 'ARMATURE' else None,
                   self.source_rig or None, fs, fe,
                   restore_constraints=self.restore_constraints,
                   include_fingers=self.include_fingers,
                   target=self.target, in_place=self.in_place)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"烘焙完成：{rep['action']}，{rep['pairs']} 对骨，"
                              f"{rep['frames'][0]}~{rep['frames'][1]} 帧")
        return {'FINISHED'}


def apply_finger_pose(armature_name=None, mode="grip", keyframe=False, curl_deg=None):
    """把手指摆成 展开 / 抓握（按关节分级 + 自动找弯曲轴）。"""
    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    import math
    from mathutils import Quaternion, Vector

    mode = (mode or "grip").lower()
    grip = mode not in ("spread", "open", "展开")

    # 手指链：按 (side, finger) 分组，按骨名长度排序（近节→远节）
    chains = {}
    for pb in arm.pose.bones:
        n = pb.name
        low = n.lower()
        if not any(k in low for k in ("index", "middle", "ring", "little", "pinky", "thumb")):
            continue
        if low.startswith(("fk_", "ctrl_", "ik_", "pole_")):
            continue
        side = "L" if (low.endswith(".l") or "left" in low) else "R"
        for finger in ("thumb", "index", "middle", "ring", "little", "pinky"):
            if finger in low:
                chains.setdefault((side, finger), []).append(pb)
                break
    if not chains:
        return {"ok": False, "error": "没找到手指骨", "hint": "确认骨架有 VRM/MMD 手指骨"}

    def order(chain):
        # 由骨链深度排序（父在前）
        def depth(pb):
            d, b = 0, pb.bone
            while b.parent:
                d += 1
                b = b.parent
            return d
        return sorted(chain, key=depth)

    # 每个关节的角度（抓握）；展开时全部接近 0
    def angles_for(finger, count):
        if not grip:
            return [math.radians(4)] * count
        if finger == "thumb":
            base = [15, 25, 20, 15]
        else:
            base = [45, 70, 55, 40]
        out = [math.radians(base[min(i, len(base) - 1)]) for i in range(count)]
        if curl_deg is not None:                      # 用户指定总弯曲度，按比例缩放
            total = sum(out) or 1.0
            k = math.radians(curl_deg) / total
            out = [a * k for a in out]
        return out

    # 试方向：让指尖更靠近手腕的那一侧
    def tip_of(chain):
        pb = chain[-1]
        ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return arm.matrix_world @ ev.pose.bones[pb.name].tail

    touched = 0
    detail = {}
    for (side, finger), chain in chains.items():
        chain = order(chain)
        if not chain:
            continue
        hand = arm.pose.bones.get(f"Hand.{side}")
        wrist = (arm.matrix_world @ hand.head) if hand else None

        def apply_sign(sign):
            for pb, ang in zip(chain, angles_for(finger, len(chain))):
                pb.rotation_mode = 'QUATERNION'
                pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), sign * ang)
            bpy.context.view_layer.update()

        best = None
        if wrist is not None and grip:
            for sign in (1.0, -1.0):
                apply_sign(sign)
                d = (tip_of(chain) - wrist).length
                if best is None or d < best[0]:
                    best = (d, sign)
            apply_sign(best[1])
            detail[f"{finger}.{side}"] = round(best[0], 3)
        else:
            apply_sign(1.0)
        touched += len(chain)
        if keyframe:
            for pb in chain:
                pb.keyframe_insert("rotation_quaternion",
                                   frame=bpy.context.scene.frame_current, group=pb.name)

    label = "抓握" if grip else "展开"
    return {"ok": True, "armature": arm.name, "bones": touched, "mode": label,
            "chains": len(chains), "tip_dist": detail, "keyframed": bool(keyframe),
            "summary": f"{arm.name}：{touched} 根手指骨（{len(chains)} 条链）→ {label}"
                       + ("，已插帧" if keyframe else "")}


class RP_OT_finger_pose(bpy.types.Operator):
    bl_idname = "rp.finger_pose"
    bl_label = "手指姿态"
    bl_description = "把手指摆成展开或抓握（重定向后手指错位时用）"
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(name="姿态", items=[
        ("grip", "抓握", "手指弯曲成握持"), ("spread", "展开", "手指伸直张开")], default="grip")
    keyframe: bpy.props.BoolProperty(name="插入关键帧", default=False)
    armature_name: bpy.props.StringProperty(name="骨架", default="")

    def execute(self, context):
        rep = apply_finger_pose(self.armature_name or None, self.mode, self.keyframe)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


class RP_OT_rig_unmute(bpy.types.Operator):
    bl_idname = "rp.rig_unmute"
    bl_label = "解冻控制层"
    bl_description = "把所有被静音的约束恢复（烘焙后手柄不动时点这个）"
    bl_options = {'REGISTER', 'UNDO'}

    armature_name: bpy.props.StringProperty(name="骨架", default="")

    def execute(self, context):
        rep = unmute_all(self.armature_name or None)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_retarget_bake, RP_OT_finger_pose, RP_OT_rig_unmute)

def _src_items(self, context):
    items = [(o.name, o.name, "") for o in bpy.data.objects if o.type == 'ARMATURE']
    return items or [("", "（场景里没有骨架）", "")]


def register_props():
    bpy.types.Scene.rp_bake_fingers = bpy.props.BoolProperty(
        name="含手指", default=True, description="重定向时包含手指（4 节 → 3 节压缩）")
    bpy.types.Scene.rp_act_source = bpy.props.EnumProperty(
        name="源骨架", items=_src_items,
        description="把哪个骨架的动作搬到当前骨架")


def unregister_props():
    if hasattr(bpy.types.Scene, "rp_act_source"):
        delattr(bpy.types.Scene, "rp_act_source")
