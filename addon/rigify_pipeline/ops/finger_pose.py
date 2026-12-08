# -*- coding: utf-8 -*-
"""ops/finger_pose.py —— 抓握 / 展开（唯一保留的"手型"功能）。

按手指链分组、自动找弯曲轴、按关节分级——旧版把所有手指骨都绕本地 Z 转 62°，
拇指和食指本地轴不同，会把手扭坏。
"""
import math

import bpy
from mathutils import Quaternion

from .base import store, pick_armature, is_tpose


def apply_finger_pose(armature_name=None, mode="grip", keyframe=False, curl_deg=None):
    arm = pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    ok_t, ang = is_tpose(arm)
    if not ok_t:
        return {"ok": False,
                "error": f"当前骨架不是 T 型站姿（上臂与水平夹角 {ang:.0f}°）",
                "hint": "手型只支持 T 型：先把骨架摆成 T 型（或重新生成 T 型人体）再抓握",
                "pose_deg": round(ang, 1)}

    grip = (mode or "grip").lower() not in ("spread", "open", "展开")

    chains = {}
    for pb in arm.pose.bones:
        low = pb.name.lower()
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
        return {"ok": False, "error": "没找到手指骨",
                "hint": "确认骨架带 VRM/MMD 手指骨（leftIndexProximal 之类）"}

    def depth(pb):
        d, b = 0, pb.bone
        while b.parent:
            d += 1
            b = b.parent
        return d

    def angles_for(finger, count):
        if not grip:
            return [math.radians(4)] * count
        base = [15, 25, 20, 15] if finger == "thumb" else [45, 70, 55, 40]
        out = [math.radians(base[min(i, len(base) - 1)]) for i in range(count)]
        if curl_deg is not None:
            total = sum(out) or 1.0
            k = math.radians(curl_deg) / total
            out = [a * k for a in out]
        return out

    def tip_of(chain):
        pb = chain[-1]
        ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return arm.matrix_world @ ev.pose.bones[pb.name].tail

    touched, detail = 0, {}
    for (side, finger), chain in chains.items():
        chain = sorted(chain, key=depth)
        if not chain:
            continue
        hand = arm.pose.bones.get(f"Hand.{side}")
        wrist = (arm.matrix_world @ hand.head) if hand else None

        # 若骨架带 FK 手指手柄，变形骨会被 COPY_ROTATION 接管 → 直接转手柄，
        # 角度取 1.20.0 分级里的"中节档"，效果与原方案一致
        ctrl = arm.pose.bones.get(f"FK_finger_{finger}.{side}")
        ctrl_ang = 0.0
        if ctrl is not None:
            _base = angles_for(finger, 4)
            ctrl_ang = _base[1] if len(_base) > 1 else _base[0]

        def apply_sign(sign):
            if ctrl is not None:
                ctrl.rotation_mode = 'QUATERNION'
                ctrl.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), sign * ctrl_ang)
                bpy.context.view_layer.update()
                return
            for pb, ang in zip(chain, angles_for(finger, len(chain))):
                pb.rotation_mode = 'QUATERNION'
                pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), sign * ang)
            bpy.context.view_layer.update()

        if ctrl is not None and not grip:
            ctrl.rotation_mode = 'QUATERNION'
            ctrl.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)

        if wrist is not None and grip:
            best = None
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


def unmute_all(armature_name=None):
    arm = pick_armature(armature_name)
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


class RP_OT_finger_pose(bpy.types.Operator):
    bl_idname = "rp.finger_pose"
    bl_label = "手指姿态"
    bl_description = "把手指摆成抓握或展开"
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(name="姿态", items=[
        ("grip", "抓握", "手指弯曲成握持"), ("spread", "展开", "手指伸直张开")], default="grip")
    curl_deg: bpy.props.IntProperty(
        name="弯曲总量", default=0, min=0, max=200,
        description="0 = 用 1.20.0 原始分级（合计约 170°）")
    keyframe: bpy.props.BoolProperty(name="插入关键帧", default=False)
    armature_name: bpy.props.StringProperty(name="骨架", default="")

    def execute(self, context):
        rep = apply_finger_pose(self.armature_name or None, self.mode, self.keyframe,
                               (self.curl_deg or None))
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


class RP_OT_rig_unmute(bpy.types.Operator):
    bl_idname = "rp.rig_unmute"
    bl_label = "解冻控制层"
    bl_description = "把被静音的约束全部恢复（手柄不动时点这个）"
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


CLASSES = (RP_OT_finger_pose, RP_OT_rig_unmute)
