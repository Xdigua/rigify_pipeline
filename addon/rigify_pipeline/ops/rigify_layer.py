# -*- coding: utf-8 -*-
"""ops/rigify_layer.py —— 接 Rigify 控件层。

思路：不动现有的 65 骨变形骨架，而是
1. 生成一份 Rigify 标准元骨架（basic_human），按当前角色身高/胯位**缩放到同一尺寸**；
2. 跑 `rigify_generate()` 得到 Rigify 控件层（含 IK/FK 切换、扭转型控制器）；
3. 把蒙皮网格的顶点组按**就近匹配**改名到 Rigify 的 DEF 骨，并挂到新骨架上。

这样：变形与导出仍可回到 65 骨标准，动画制作可以用 Rigify 那套控件。
"""

import bpy
from mathutils import Vector

from .base import store

META_NAME = "RP_Rigify_Meta"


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


def _deform_bones(arm):
    return [b for b in arm.data.bones
            if b.use_deform and not b.name.startswith(("FK_", "CTRL_", "IK_", "POLE_",
                                                       "JIGL_", "TWIST_"))]


def _ensure_rigify():
    import addon_utils
    ok, enabled = addon_utils.check("rigify")
    if not enabled:
        try:
            addon_utils.enable("rigify", default_set=True)
            enabled = True
        except Exception as exc:
            return False, f"启用 rigify 失败：{exc}"
    return enabled, None


FINGER_MAP = (
    ("thumb", ("thumb",), ("Thumb",)),
    ("index", ("index",), ("Index",)),
    ("middle", ("middle",), ("Middle",)),
    ("ring", ("ring",), ("Ring",)),
    ("pinky", ("pinky", "little"), ("Pinky", "Little")),
)


def _src_finger_bones(arm, side):
    """从源骨架取每根手指的三节（近→远），返回 {rigify_name: [bone, bone, bone]}。"""
    out = {}
    if arm is None or getattr(arm, "data", None) is None:
        return out
    try:
        bones = list(arm.data.bones)
    except Exception:
        return out
    for rig_name, aliases, _caps in FINGER_MAP:
        chain = []
        for b in bones:
            low = b.name.lower()
            if side.lower() not in low:
                continue
            if not any(a in low for a in aliases):
                continue
            if "metacarpal" in low or "proximal" in low or "intermediate" in low or "distal" in low:
                chain.append(b)
            elif any(t in low for t in ("1", "2", "3")):
                chain.append(b)
        # 按从手掌到指尖排序（用与 hand 的距离）
        hand = next((b for b in bones if b.name.lower().startswith("hand") and
                     side.lower() in b.name.lower()), None)
        if hand is not None:
            base = Vector(hand.head_local)
            chain.sort(key=lambda b: (Vector(b.head_local) - base).length)
        # 去重
        seen, uniq = set(), []
        for b in chain:
            if b.name not in seen:
                seen.add(b.name)
                uniq.append(b)
        if len(uniq) >= 2:
            out[rig_name] = uniq[:3]
    return out


def _add_fingers(meta_obj, src_arm, side):
    """把手指链加进元骨架。"""
    data = _src_finger_bones(src_arm, side)
    if not data:
        return []
    hand_name = f"hand.{side}"
    added = []
    bpy.context.view_layer.objects.active = meta_obj
    bpy.ops.object.mode_set(mode='EDIT')
    eb = meta_obj.data.edit_bones
    for rig_name, bones in data.items():
        parent = eb.get(hand_name)
        for i, sb in enumerate(bones, start=1):
            nm = f"{rig_name}.{i:02d}.{side}" if rig_name != "thumb" else f"thumb.{i:02d}.{side}"
            if nm in eb:
                continue
            nb = eb.new(nm)
            nb.head = Vector(sb.head_local)
            nb.tail = Vector(sb.tail_local)
            nb.use_deform = True
            nb.use_connect = (i > 1)
            if parent is not None:
                nb.parent = parent
            parent = nb
            added.append(nm)
    bpy.ops.object.mode_set(mode='OBJECT')
    # 第一节点 rigify_type
    for rig_name, bones in data.items():
        nm = f"{rig_name}.01.{side}" if rig_name != "thumb" else f"thumb.01.{side}"
        pb = meta_obj.pose.bones.get(nm)
        if pb is not None:
            try:
                pb.rigify_type = "limbs.super_finger"
            except Exception:
                pass
    return added


def build_rigify_layer(armature_name=None, keep_original=True, rebind=True,
                       fingers=True):
    ok, err = _ensure_rigify()
    if not ok:
        return {"ok": False, "error": err}
    from rigify.metarigs import Basic

    arm = _pick_armature(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}
    src_deform = _deform_bones(arm)
    if not src_deform:
        return {"ok": False, "error": "当前骨架没有变形骨"}
    meshes = _skinned(arm)

    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for o in bpy.context.view_layer.objects:
        o.select_set(False)

    # 1) 建元骨架
    old = bpy.data.objects.get(META_NAME)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    meta = bpy.data.armatures.new(META_NAME)
    meta_obj = bpy.data.objects.new(META_NAME, meta)
    bpy.context.scene.collection.objects.link(meta_obj)
    bpy.context.view_layer.objects.active = meta_obj
    meta_obj.select_set(True)
    try:
        Basic.basic_human.create(meta_obj)
    except Exception as exc:
        bpy.data.objects.remove(meta_obj, do_unlink=True)
        return {"ok": False, "error": f"生成元骨架失败：{exc}"}
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    # 2) 缩放/平移元骨架，贴合当前角色
    src_hips = next((b for b in src_deform if "hips" in b.name.lower()), src_deform[0])
    src_top = max((b.tail_local.z for b in src_deform), default=1.0)
    src_bottom = min((b.head_local.z for b in src_deform), default=0.0)
    src_h = max(1e-4, src_top - src_bottom)

    meta_bones = [b for b in meta_obj.data.bones]
    meta_top = max(b.tail_local.z for b in meta_bones)
    meta_bottom = min(b.head_local.z for b in meta_bones)
    meta_h = max(1e-4, meta_top - meta_bottom)
    meta_hips = next((b for b in meta_bones if b.name in ("spine", "hips")), meta_bones[0])
    s = src_h / meta_h
    offset = Vector(src_hips.head_local) - Vector(meta_hips.head_local) * s

    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    meta_obj.select_set(True)
    bpy.context.view_layer.objects.active = meta_obj
    bpy.ops.object.mode_set(mode='EDIT')
    for eb in meta_obj.data.edit_bones:
        eb.head = eb.head * s + offset
        eb.tail = eb.tail * s + offset
    bpy.ops.object.mode_set(mode='OBJECT')

    # 2.5) 补手指链
    finger_bones = []
    if fingers:
        for side in ("L", "R"):
            finger_bones += _add_fingers(meta_obj, arm, side)
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

    # 3) 生成控件层
    bpy.ops.object.mode_set(mode='POSE')
    try:
        bpy.ops.pose.rigify_generate()
    except Exception as exc:
        bpy.ops.object.mode_set(mode='OBJECT')
        return {"ok": False, "error": f"Rigify 生成失败：{exc}",
                "hint": "确认 rigify 插件已启用，且元骨架没有被锁定"}
    bpy.ops.object.mode_set(mode='OBJECT')

    rig = None
    for o in bpy.context.scene.objects:
        if o.type == 'ARMATURE' and o is not meta_obj and o.name != arm.name:
            if any(b.name.startswith(("DEF-", "ORG-", "MCH-")) for b in o.data.bones):
                rig = o
                break
    if rig is None:
        return {"ok": False, "error": "没找到 Rigify 生成的骨架"}

    # 4) 权重改挂：按角色映射到 Rigify DEF 骨，Rigify 没有的部位补骨
    mapped, unmapped, added = [], [], []
    if rebind and meshes:
        from .ik_controls import find_role

        def_bones = {b.name: b for b in rig.data.bones if b.name.startswith("DEF-")}

        def torso_chain():
            ours = [find_role(arm, r) for r in ("hips", "spine", "spine1", "spine2", "neck", "head")]
            ours = [n for n in ours if n]
            ours.sort(key=lambda n: arm.data.bones[n].head_local.z)
            theirs = sorted((n for n in def_bones if n.startswith("DEF-spine")),
                            key=lambda n: def_bones[n].head_local.z)
            return dict(zip(ours, theirs))

        table = torso_chain()
        for side in ("L", "R"):
            for role, tpl in (("shoulder", "DEF-shoulder.{s}"), ("upperarm", "DEF-upper_arm.{s}"),
                              ("forearm", "DEF-forearm.{s}"), ("hand", "DEF-hand.{s}"),
                              ("upleg", "DEF-thigh.{s}"), ("leg", "DEF-shin.{s}"),
                              ("foot", "DEF-foot.{s}"), ("toe", "DEF-toe.{s}")):
                src = find_role(arm, role, side)
                tgt = tpl.format(s=side)
                if src and tgt in def_bones:
                    table[src] = tgt

        # 手指：按 Rigify 命名映射到 DEF-f_xxx.0N.s / DEF-thumb.0N.s
        for side in ("L", "R"):
            for rig_name, aliases, caps in FINGER_MAP:
                chain = _src_finger_bones(arm, side).get(rig_name) or []
                for i, sb in enumerate(chain, start=1):
                    tgt = (f"DEF-{rig_name}.{i:02d}.{side}" if rig_name != "thumb"
                           else f"DEF-thumb.{i:02d}.{side}")
                    if tgt in def_bones:
                        table[sb.name] = tgt

        # 需要补的骨：不在映射表里的变形骨（指端、扭转骨、头顶/脚趾末端）
        need = []
        for b in src_deform:
            if b.name in table:
                continue
            parent = None
            for role, tpl in (("hand", "DEF-hand.{s}"), ("toe", "DEF-toe.{s}"),
                              ("upleg", "DEF-thigh.{s}"), ("head", "DEF-spine.006")):
                if role == "head":
                    parent = "DEF-spine.006" if "DEF-spine.006" in def_bones else None
                    break
                side = "L" if b.name.endswith(".L") else ("R" if b.name.endswith(".R") else "")
                if not side:
                    continue
                if role in b.name.lower() or (role == "hand" and any(
                        k in b.name.lower() for k in ("thumb", "index", "middle", "ring", "little", "pinky"))):
                    t = tpl.format(s=side)
                    if t in def_bones:
                        parent = t
                        break
            need.append((b.name, parent, Vector(b.head_local), Vector(b.tail_local)))

        if need:
            bpy.context.view_layer.objects.active = rig
            bpy.ops.object.mode_set(mode='EDIT')
            eb = rig.data.edit_bones
            for name, parent, head, tail in need:
                if name in eb:
                    continue
                nb = eb.new(name)
                nb.head = head
                nb.tail = tail
                nb.use_deform = True
                if parent and parent in eb:
                    nb.parent = eb[parent]
                added.append(name)
            bpy.ops.object.mode_set(mode='OBJECT')

        for mo in meshes:
            for vg in list(mo.vertex_groups):
                tgt = table.get(vg.name)
                if tgt and tgt != vg.name:
                    mapped.append(f"{vg.name}→{tgt}")
                    vg.name = tgt
                elif vg.name not in added and vg.name not in [b.name for b in rig.data.bones]:
                    unmapped.append(vg.name)
            for m in list(mo.modifiers):
                if m.type == 'ARMATURE':
                    mo.modifiers.remove(m)
            mod = mo.modifiers.new("Armature", 'ARMATURE')
            mod.object = rig
            mo.parent = rig
            mo.matrix_parent_inverse = rig.matrix_world.inverted()

    if not keep_original:
        bpy.data.objects.remove(arm, do_unlink=True)
    meta_obj.hide_viewport = True
    return {"ok": True, "source": arm.name, "rigify_rig": rig.name,
            "meta": meta_obj.name, "scale": round(s, 4),
            "rigify_bones": len(rig.data.bones),
            "def_bones": len([b for b in rig.data.bones if b.name.startswith("DEF-")]),
            "renamed": mapped[:40], "renamed_count": len(mapped),
            "added_bones": added, "finger_bones": finger_bones,
            "unmapped": sorted(set(unmapped))[:20]}


class RP_OT_rig_rigify_layer(bpy.types.Operator):
    bl_idname = "rp.rig_rigify_layer"
    bl_label = "接 Rigify 控件层"
    bl_description = ("生成 Rigify 标准元骨架并对齐到当前角色尺寸，跑 Rigify 生成控件层，"
                      "再把网格权重就近改名挂到 Rigify 的 DEF 骨上")
    bl_options = {'REGISTER', 'UNDO'}

    keep_original: bpy.props.BoolProperty(name="保留原骨架", default=True)
    rebind: bpy.props.BoolProperty(name="权重改挂到新骨架", default=True)
    fingers: bpy.props.BoolProperty(name="补手指链", default=True,
                                   description="给元骨架补手指（Rigify basic_human 本身没有）")

    def execute(self, context):
        act = context.view_layer.objects.active
        rep = build_rigify_layer(
            act.name if act and act.type == 'ARMATURE' else None,
            self.keep_original, self.rebind, self.fingers)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Rigify：{rep['rigify_rig']}（{rep['def_bones']} 根 DEF 骨），"
                              f"改名 {rep['renamed_count']} 个顶点组")
        return {'FINISHED'}


CLASSES = (RP_OT_rig_rigify_layer,)
