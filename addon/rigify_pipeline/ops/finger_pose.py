# -*- coding: utf-8 -*-
"""ops/finger_pose.py —— 抓握 / 展开（唯一保留的"手型"功能）。

按手指链分组、自动找弯曲轴、按关节分级——旧版把所有手指骨都绕本地 Z 转 62°，
拇指和食指本地轴不同，会把手扭坏。
"""
import math

import bpy
from mathutils import Quaternion, Vector

from .base import store, pick_armature


def _finger_group_idx(mesh):
    return {g.index for g in mesh.vertex_groups
            if any(k in g.name.lower() for k in
                   ("index", "middle", "ring", "little", "thumb"))}


def _finger_verts(mesh, thresh=0.2):
    gi = _finger_group_idx(mesh)
    return [v.index for v in mesh.data.vertices
            if any(g.group in gi and g.weight > thresh for g in v.groups)]


def enable_preserve_volume(mesh_name=None, on=True):
    """给 Armature 修改器开双四元数（保留体积），减少关节塌陷。"""
    meshes = [bpy.data.objects.get(mesh_name)] if mesh_name else list(bpy.data.objects)
    n = 0
    for ob in meshes:
        if ob is None or ob.type != 'MESH':
            continue
        for md in ob.modifiers:
            if md.type == 'ARMATURE':
                md.use_deform_preserve_volume = bool(on)
                n += 1
    return n


def subdivide_fingers(mesh_name=None, armature_name=None, cuts=1):
    """把手指区域细分一次：增加关节环线，弯曲时才不会塌成细杆。"""
    import bmesh
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else None
    if mesh is None:
        mesh = next((o for o in bpy.data.objects if o.type == 'MESH'
                     and any(m.type == 'ARMATURE' for m in o.modifiers)), None)
    if mesh is None or mesh.type != 'MESH':
        return {"ok": False, "error": "没找到绑定网格"}
    verts = set(_finger_verts(mesh))
    if not verts:
        return {"ok": False, "error": "没有手指权重顶点"}
    before = len(mesh.data.vertices)
    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    bm.verts.ensure_lookup_table()
    faces = [f for f in bm.faces if all(v.index in verts for v in f.verts)]
    if not faces:
        bm.free()
        return {"ok": False, "error": "手指区域没找到面"}
    edges = list({e for f in faces for e in f.edges})
    bmesh.ops.subdivide_edges(bm, edges=edges, cuts=cuts, use_grid_fill=True)
    bm.to_mesh(mesh.data)
    bm.free()
    mesh.data.update()
    enable_preserve_volume(mesh.name, True)
    sm = smooth_hand_weights(mesh.name, armature_name)
    return {"ok": True, "mesh": mesh.name, "before": before, "after": len(mesh.data.vertices),
            "faces": len(faces), "smooth": sm.get("ok"),
            "summary": f"{mesh.name}：手指细分 {before} → {len(mesh.data.vertices)} 顶点"
                       + ("，权重已平滑" if sm.get("ok") else "")}


class RP_OT_hand_subdiv(bpy.types.Operator):
    bl_idname = "rp.hand_subdiv"
    bl_label = "细分手指"
    bl_description = "手指区域加环线并平滑权重（抓握塌陷时用）"
    bl_options = {'REGISTER', 'UNDO'}

    cuts: bpy.props.IntProperty(name="细分次数", default=1, min=1, max=3)
    mesh_name: bpy.props.StringProperty(name="网格", default="")

    def execute(self, context):
        rep = subdivide_fingers(self.mesh_name or None, None, self.cuts)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


def prepare_hand_once(mesh, arm, cuts=2, smooth=0.6, blend=0.55):
    """手指平滑细分 + 按骨距重算权重，只做一次（网格上打标记）。"""
    if mesh is None or arm is None or mesh.type != 'MESH':
        return {"ok": False, "error": "缺网格或骨架"}
    if mesh.get("rp_hand_ready"):
        return {"ok": True, "skipped": True, "summary": "手部已预处理"}

    import bmesh
    keys = ("index", "middle", "ring", "little", "thumb")
    gi = {g.index for g in mesh.vertex_groups if any(k in g.name.lower() for k in keys)}
    if not gi:
        return {"ok": False, "error": "没有手指权重组"}
    verts = [v.index for v in mesh.data.vertices
             if any(g.group in gi and g.weight > 0.05 for g in v.groups)]
    if not verts:
        return {"ok": False, "error": "没有手指权重顶点"}

    before = len(mesh.data.vertices)
    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    bm.verts.ensure_lookup_table()
    vset = set(verts)
    faces = [f for f in bm.faces if all(v.index in vset for v in f.verts)]
    if faces:
        bmesh.ops.subdivide_edges(bm, edges=list({e for f in faces for e in f.edges}),
                                  cuts=cuts, use_grid_fill=True, smooth=smooth,
                                  smooth_falloff='LINEAR')
    bm.to_mesh(mesh.data)
    bm.free()
    mesh.data.update()

    # 按"点到骨骼线段距离"重算手指权重
    segs = {}
    for g in mesh.vertex_groups:
        if not any(k in g.name.lower() for k in keys):
            continue
        bn = arm.data.bones.get(g.name)
        if bn is None:
            continue
        segs[g.index] = (arm.matrix_world @ bn.head_local, arm.matrix_world @ bn.tail_local)

    if segs:
        # 骨骼元信息：属于哪根手指、哪一侧
        def bone_meta(name):
            low = name.lower()
            finger = next((k for k in keys if k in low), "?")
            side = "L" if (low.endswith(".l") or "left" in low) else "R"
            return finger, side

        meta = {k: bone_meta(mesh.vertex_groups[k].name) for k in segs}
        mw = mesh.matrix_world
        co = [mw @ v.co for v in mesh.data.vertices]
        radius = {k: max(0.004, (b - a).length * 0.55) for k, (a, b) in segs.items()}

        def seg_dist(pt, a, b):
            ab = b - a
            t = 0.0 if ab.length_squared < 1e-12 else max(0.0, min(1.0, (pt - a).dot(ab) / ab.length_squared))
            return (pt - (a + ab * t)).length

        for vi in range(len(co)):
            pt = co[vi]
            # 先找最近的手指骨 → 决定这根顶点属于哪根手指
            nearest, nd = None, 1e9
            for k, (a, b) in segs.items():
                d = seg_dist(pt, a, b)
                if d < nd:
                    nearest, nd = k, d
            if nearest is None or nd > 0.02:
                continue
            my_finger, my_side = meta[nearest]
            # 只允许同指同侧的骨参与
            allowed = {k: seg_dist(pt, *segs[k]) for k in segs
                       if meta[k] == (my_finger, my_side)}
            if not allowed:
                continue
            ws = {}
            for k, d in allowed.items():
                r = radius[k] * (1.0 + blend)
                if d <= r:
                    w = (1.0 - d / r) ** 1.5
                    if w > 1e-4:
                        ws[k] = w
            if not ws:
                ws = {nearest: 1.0}
            tot = sum(ws.values())
            for k in segs:
                if k in ws:
                    continue
                try:
                    mesh.vertex_groups[k].remove([vi])
                except Exception:
                    pass
            for k, w in ws.items():
                mesh.vertex_groups[k].add([vi], w / tot, 'REPLACE')

    for md in mesh.modifiers:
        if md.type == 'ARMATURE':
            md.use_deform_preserve_volume = True
    try:
        bpy.ops.object.vertex_group_normalize_all(group_select_mode='ALL', lock_active=False)
    except Exception:
        pass
    mesh["rp_hand_ready"] = 1
    return {"ok": True, "before": before, "after": len(mesh.data.vertices),
            "summary": f"手部预处理：{before}→{len(mesh.data.vertices)} 顶点"}


def smooth_hand_weights(mesh_name=None, armature_name=None, factor=0.8, repeat=6):
    """只对手部（手指骨有权重的顶点）做权重平滑，缓解关节处的细杆/塌陷变形。"""
    arm = pick_armature(armature_name)
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else None
    if mesh is None:
        mesh = next((o for o in bpy.data.objects
                     if o.type == 'MESH' and any(m.type == 'ARMATURE' for m in o.modifiers)), None)
    if mesh is None or mesh.type != 'MESH':
        return {"ok": False, "error": "没找到绑定网格"}

    finger_groups = {g.index for g in mesh.vertex_groups
                     if any(k in g.name.lower() for k in
                            ("index", "middle", "ring", "little", "thumb"))}
    if not finger_groups:
        return {"ok": False, "error": "网格里没有手指权重组"}

    idxs = []
    for v in mesh.data.vertices:
        if any(g.group in finger_groups and g.weight > 0.05 for g in v.groups):
            idxs.append(v.index)
    if not idxs:
        return {"ok": False, "error": "没有手指权重顶点"}

    prev_active = bpy.context.view_layer.objects.active
    bpy.context.view_layer.objects.active = mesh
    mesh.select_set(True)
    for o in bpy.context.selected_objects:
        if o is not mesh:
            o.select_set(False)
    try:
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_mode(type='VERT')
        bpy.ops.mesh.select_all(action='DESELECT')
        bpy.ops.object.mode_set(mode='OBJECT')
        for i in idxs:
            mesh.data.vertices[i].select = True
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.object.vertex_group_smooth(group_select_mode='ALL', factor=factor, repeat=repeat)
        # 骨骼数上限 4 + 归一化，避免"一根骨 100%"造成的折角
        try:
            bpy.ops.object.vertex_group_limit_total(group_select_mode='ALL', limit=4)
        except Exception:
            pass
        try:
            bpy.ops.object.vertex_group_normalize_all(group_select_mode='ALL', lock_active=False)
        except Exception:
            pass
        bpy.ops.object.mode_set(mode='OBJECT')
    except Exception as exc:
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass
        return {"ok": False, "error": f"平滑失败：{type(exc).__name__}: {exc}"}
    finally:
        if prev_active is not None:
            bpy.context.view_layer.objects.active = prev_active

    return {"ok": True, "mesh": mesh.name, "vertices": len(idxs),
            "summary": f"{mesh.name}：手部 {len(idxs)} 顶点权重已平滑"}


def apply_finger_pose(armature_name=None, mode="grip", keyframe=False, curl_deg=None):
    arm = pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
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
        base = [12, 22, 28, 20] if finger == "thumb" else [45, 65, 30, 25]
        out = [math.radians(base[min(i, len(base) - 1)]) for i in range(count)]
        if curl_deg is not None:
            total = sum(out) or 1.0
            k = math.radians(curl_deg) / total
            out = [a * k for a in out]
        return out

    def palm_center(side):
        """掌心位置（世界）：Hand 骨 head 往 tail 方向 35% 处。"""
        hand = arm.pose.bones.get(f"Hand.{side}")
        if hand is None:
            return None
        ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
        hb = ev.pose.bones.get(hand.name)
        if hb is None:
            return None
        return arm.matrix_world @ hb.head.lerp(hb.tail, 0.35)

    def tip_of(chain):
        pb = chain[-1]
        ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return arm.matrix_world @ ev.pose.bones[pb.name].tail

    def reset(chain):
        for pb in chain:
            pb.rotation_mode = 'QUATERNION'
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        bpy.context.view_layer.update()

    def curl(chain, axis, sign, scale=1.0):
        if len(chain) == 1:
            # 控制骨路径：一根手柄带动整条链，角度取大一些
            ang = math.radians(30 if finger == "thumb" else 62) * scale
            for pb in chain:
                pb.rotation_mode = 'QUATERNION'
                pb.rotation_quaternion = Quaternion(axis, sign * ang)
            bpy.context.view_layer.update()
            return
        for pb, ang in zip(chain, angles_for(finger, len(chain))):
            pb.rotation_mode = 'QUATERNION'
            pb.rotation_quaternion = Quaternion(axis, sign * ang * scale)
        bpy.context.view_layer.update()

    def palm_axis(side):
        """掌心法线（世界），拇指对掌与手指汇聚都绕它转。"""
        hand = arm.pose.bones.get(f"Hand.{side}")
        if hand is None:
            return Vector((0.0, 1.0, 0.0))
        m = arm.matrix_world @ hand.bone.matrix_local
        return (m.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()

    def extra_rot(pb, world_axis, deg, side):
        """在已有姿态上再叠加一个绕世界轴的旋转（换到骨骼本地）。"""
        rot = (arm.matrix_world @ pb.bone.matrix_local).to_3x3()
        local = rot.inverted() @ world_axis
        if local.length < 1e-6:
            return
        q = Quaternion(local.normalized(), math.radians(deg))
        pb.rotation_quaternion = pb.rotation_quaternion @ q

    touched, detail = 0, {}
    for (side, finger), chain in chains.items():
        chain = sorted(chain, key=depth)
        if not chain:
            continue
        center = palm_center(side)
        # 若 FK 手指控制骨存在，变形骨被 COPY_ROTATION 接管，
        # 直接转变形骨没用（实测抓握完全不动）→ 改成转控制骨
        ctrl = arm.pose.bones.get(f"FK_finger_{finger}.{side}")
        drive = [ctrl] if ctrl is not None else chain
        if ctrl is not None:
            detail[f"{finger}.{side}.via"] = ctrl.name

        if not grip:
            reset(drive)
            touched += len(drive)
            continue

        # 试 X / Z 两个本地轴 × 正负号（半角），取指尖最靠近掌心的组合
        best = None
        for axis in (Vector((1.0, 0.0, 0.0)), Vector((0.0, 0.0, 1.0))):
            for sign in (1.0, -1.0):
                curl(drive, axis, sign, 0.5)
                ref = center if center is not None else arm.matrix_world @ chain[0].head
                d = (tip_of(chain) - ref).length
                if best is None or d < best[0]:
                    best = (d, axis, sign)
        reset(drive)
        if best is None:
            continue
        _, axis, sign = best
        curl(drive, axis, sign, 1.0)
        # 拇指对掌/手指汇聚都试过，实测会让指节互相穿插，这里不再叠加
        ref = center if center is not None else arm.matrix_world @ chain[0].head
        detail[f"{finger}.{side}"] = round((tip_of(chain) - ref).length, 3)
        detail[f"{finger}.{side}.axis"] = ("X" if axis.x else "Z") + ("+" if sign > 0 else "-")
        touched += len(drive)
        if keyframe:
            for pb in chain:
                pb.keyframe_insert("rotation_quaternion",
                                   frame=bpy.context.scene.frame_current, group=pb.name)

    smooth_msg = ""
    if grip:
        try:
            mesh = next((o for o in bpy.data.objects if o.type == 'MESH'
                         and any(m.type == 'ARMATURE' for m in o.modifiers)), None)
            prep = prepare_hand_once(mesh, arm)
            if prep.get("ok") and not prep.get("skipped"):
                smooth_msg = prep.get("summary", "")
        except Exception as exc:
            smooth_msg = f"（预处理异常：{exc}）"
        try:
            enable_preserve_volume(None, True)
        except Exception:
            pass
        try:
            sm = smooth_hand_weights(None, arm.name if arm else None)
            smooth_msg = sm.get("summary", "") if sm.get("ok") else f"（平滑跳过：{sm.get('error')}）"
        except Exception as exc:
            smooth_msg = f"（平滑异常：{exc}）"

    label = "抓握" if grip else "展开"
    return {"ok": True, "armature": arm.name, "bones": touched, "mode": label,
            "chains": len(chains), "tip_dist": detail, "keyframed": bool(keyframe),
            "summary": f"{arm.name}：{touched} 条手指链 → {label}"
                       + ("，已插帧" if keyframe else "")
                       + (f"；{smooth_msg}" if smooth_msg else "")}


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


CLASSES = (RP_OT_finger_pose, RP_OT_rig_unmute, RP_OT_hand_subdiv)
