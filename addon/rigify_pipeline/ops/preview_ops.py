# -*- coding: utf-8 -*-
"""ops/preview_ops.py —— 刚体 / 关节的批量显示与导出前自检。

* ``rp.physics_display``：一键把所有刚体、关节切成线框 + 前置显示，再点一次隐藏
* ``rp.physics_audit``  ：导出前自检（物理骨没刚体、悬空约束、零尺寸、组掩码冲突…）

这两个都只改**显示**与**只读检查**，不动物理数据本身。
"""

import bpy

from .base import store

MMD_BODY = 'RIGID_BODY'
MMD_JOINT = 'JOINT'
MMD_ROOT = 'ROOT'


def _mmd_objects(kind, root=None):
    out = []
    for o in bpy.data.objects:
        if getattr(o, "mmd_type", None) != kind:
            continue
        if root is not None:
            p = o
            ok = False
            while p is not None:
                if p == root:
                    ok = True
                    break
                p = p.parent
            if not ok:
                continue
        out.append(o)
    return out


def find_root(obj):
    p = obj
    while p is not None:
        if getattr(p, "mmd_type", None) == MMD_ROOT:
            return p
        p = p.parent
    return None


def display_bodies(mode="toggle", wire=True, in_front=True, hide=False):
    """mode: show / hide / toggle。返回实际处理的对象数。"""
    bodies = _mmd_objects(MMD_BODY) + _mmd_objects(MMD_JOINT)
    if not bodies:
        return {"ok": False, "error": "场景里没有刚体/关节"}

    if mode == "toggle":
        any_visible = any(not o.hide_get() for o in bodies)
        hide = any_visible

    n = 0
    for o in bodies:
        o.hide_set(bool(hide))
        if not hide:
            if wire:
                o.display_type = 'WIRE'
            o.show_in_front = bool(in_front)
            o.show_name = False
        n += 1
    return {"ok": True, "mode": ("hide" if hide else "show"), "objects": n,
            "wire": bool(wire), "in_front": bool(in_front)}


# ---------------------------------------------------------------- 自检
def _group_bodies(bodies):
    out = {}
    for o in bodies:
        g = int(getattr(o.mmd_rigid, "collision_group_number", 0))
        out.setdefault(g, []).append(o)
    return out


def audit_physics(armature_name=None):
    """导出前自检：返回 {ok, rows:[{name, ok, tip}], counts:{...}}。"""
    rows = []

    arm = bpy.data.objects.get(armature_name) if armature_name else None
    if arm is None:
        arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)

    roots = _mmd_objects(MMD_ROOT)
    rows.append({"name": "MMD 模型根",
                 "ok": len(roots) <= 1,
                 "tip": "没有根（加刚体时会自动建）" if not roots else
                        (f"有 {len(roots)} 个根，只应有 1 个" if len(roots) > 1 else "1 个")})

    bodies = _mmd_objects(MMD_BODY)
    joints = _mmd_objects(MMD_JOINT)
    rows.append({"name": "刚体数量", "ok": True, "tip": f"{len(bodies)} 个"})
    rows.append({"name": "关节数量", "ok": True, "tip": f"{len(joints)} 个"})

    # 1) 刚体绑的骨是否还在
    if arm is not None:
        bones = {b.name for b in arm.data.bones}
        lost = [o.name for o in bodies if str(o.mmd_rigid.bone) not in bones]
        rows.append({"name": "刚体绑定的骨", "ok": not lost,
                     "tip": "全部有效" if not lost else f"{len(lost)} 个刚体绑的骨已不存在：{lost[:3]}"})
    else:
        rows.append({"name": "刚体绑定的骨", "ok": False, "tip": "场景里没有骨架"})

    # 2) 物理骨是否都有刚体
    if arm is not None:
        phys_bones = [pb.name for pb in arm.pose.bones
                      if any(c.type == 'COPY_TRANSFORMS' for c in pb.constraints)]
        covered = {str(o.mmd_rigid.bone) for o in bodies}
        missing = [b for b in phys_bones if b not in covered]
        rows.append({"name": "物理骨的刚体覆盖", "ok": not missing,
                     "tip": "无物理骨" if not phys_bones else
                            ("全覆盖" if not missing else f"{len(missing)} 根骨有物理没刚体：{missing[:3]}")})

    # 3) 零尺寸 / 未设尺寸
    zero = [o.name for o in bodies if max(abs(v) for v in o.mmd_rigid.size) < 1e-4]
    rows.append({"name": "刚体尺寸", "ok": not zero,
                 "tip": "全部已设" if not zero else f"{len(zero)} 个尺寸为 0：{zero[:3]}"})

    # 4) 悬空约束（目标丢失）
    dangling = []
    for o in bpy.data.objects:
        rbc = getattr(o, "rigid_body_constraint", None)
        if rbc is None:
            continue
        if getattr(rbc, "object1", None) is None or getattr(rbc, "object2", None) is None:
            dangling.append(o.name)
    rows.append({"name": "悬空约束", "ok": not dangling,
                 "tip": "无" if not dangling else f"{len(dangling)} 个约束目标丢失：{dangling[:3]}"})

    # 5) 关节是否连着两块存在的刚体
    bad_joints = []
    for j in joints:
        jt = getattr(j, "mmd_joint", None)
        if jt is None:
            continue
        rb_a = getattr(jt, "rigid_bodies", None)
        if rb_a is not None and hasattr(rb_a, "__len__") and len(rb_a) >= 2:
            names = [getattr(x, "name", None) for x in rb_a]
            if any(n not in bpy.data.objects for n in names):
                bad_joints.append(j.name)
    rows.append({"name": "关节连接", "ok": not bad_joints,
                 "tip": "全部有效" if not bad_joints else f"{len(bad_joints)} 个关节引用已删除的刚体"})

    # 6) 碰撞组掩码自洽：同组且掩码未屏蔽 → 会互相碰撞（多数情况是想要，仅提示）
    groups = {}
    for o in bodies:
        groups.setdefault(o.mmd_rigid.collision_group_number, 0)
        groups[o.mmd_rigid.collision_group_number] += 1
    same_group = [g for g, n in groups.items() if n > 1]
    rows.append({"name": "碰撞组分布", "ok": True,
                 "tip": ("只有一组" if not same_group else
                         f"组 {same_group[:4]} 内有多个刚体（同组默认互撞）")})

    # 7) 刚体是否绑到真实存在的骨
    unbound = []
    for o in bodies:
        bone = str(getattr(o.mmd_rigid, "bone", "") or "")
        if not bone or arm is None or bone not in arm.data.bones:
            unbound.append(f"{o.name}→{bone or '空'}")
    rows.append({"name": "刚体绑骨", "ok": not unbound,
                 "tip": "全部绑到骨" if not unbound else
                        f"{len(unbound)} 个没绑或骨不存在：{unbound[:3]}"})

    # 8) 尺寸是否异常（相对骨长）
    odd = []
    for o in bodies:
        bone = str(getattr(o.mmd_rigid, "bone", "") or "")
        size = list(getattr(o.mmd_rigid, "size", []) or [])
        if not size or max(size) <= 0:
            odd.append(f"{o.name}:尺寸≤0")
            continue
        if arm is not None and bone in arm.data.bones:
            L = arm.data.bones[bone].length
            if max(size) > max(0.05, L * 3.5):
                odd.append(f"{o.name}:尺寸{max(size):.2f}>{max(0.05, L*3.5):.2f}")
    rows.append({"name": "尺寸合理", "ok": not odd,
                 "tip": "无异常" if not odd else f"{len(odd)} 个：{odd[:3]}"})

    # 9) 同组互撞（同组内多于 1 个、且掩码没屏蔽自己这一组 → 会互撞）
    clash = []
    for g, items in _group_bodies(bodies).items():
        if len(items) <= 1:
            continue
        for o in items:
            mask = list(getattr(o.mmd_rigid, "collision_group_mask", []) or [])
            if 0 <= g < len(mask) and not mask[g]:
                clash.append(f"{o.name}(组{g})")
                break
    rows.append({"name": "同组互撞", "ok": not clash,
                 "tip": "已屏蔽自身组" if not clash else f"组内有未屏蔽项：{clash[:3]}"})

    # 10) 孤儿刚体（不属于任何骨架/集合）
    orphans = [o.name for o in bodies if o.parent is None and not o.users_collection]
    rows.append({"name": "孤儿刚体", "ok": not orphans,
                 "tip": "无" if not orphans else f"{len(orphans)} 个游离刚体：{orphans[:3]}"})

    fails = [r for r in rows if not r["ok"]]
    return {"ok": not fails, "rows": rows, "fails": len(fails),
            "counts": {"bodies": len(bodies), "joints": len(joints), "roots": len(roots)}}


# ---------------------------------------------------------------- 物理模拟预览
def simulate(frames=60, reset=True):
    """逐帧推进，让 Bullet 把物理算出来（不烘焙，改参数可即时重看）。"""
    scene = bpy.context.scene
    if scene.rigidbody_world is None:
        return {"ok": False, "error": "场景没有刚体世界（先加刚体）"}
    frames = max(1, min(int(frames), 2000))
    old_end = scene.frame_end
    scene.frame_start = 1
    scene.frame_end = frames
    if reset:
        scene.frame_set(1)
    import time
    t0 = time.time()
    for f in range(1, frames + 1):
        scene.frame_set(f)
    dt = time.time() - t0
    return {"ok": True, "frames": frames, "seconds": round(dt, 2),
            "fps": round(frames / dt, 1) if dt else 0,
            "cache": "未烘焙（播放时可实时重算）", "frame_end_restored": old_end}


def bake(frames=None):
    scene = bpy.context.scene
    if scene.rigidbody_world is None:
        return {"ok": False, "error": "场景没有刚体世界（先加刚体）"}
    if frames:
        scene.frame_end = max(1, min(int(frames), 2000))
    scene.frame_start = 1
    scene.frame_set(1)
    try:
        bpy.ops.ptcache.bake_all(bake=True)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return {"ok": True, "baked": True, "frame_end": scene.frame_end,
            "note": "已烘焙；改刚体参数后需要重新烘焙"}


def free_bake():
    scene = bpy.context.scene
    try:
        bpy.ops.ptcache.free_bake_all()
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return {"ok": True, "baked": False}


class RP_OT_physics_display(bpy.types.Operator):
    bl_idname = "rp.physics_display"
    bl_label = "刚体批量显示"
    bl_description = "把所有刚体/关节切成线框并前置显示；再点一次隐藏（只改显示，不动物理数据）"
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(
        name="模式", items=[("toggle", "切换", ""), ("show", "显示", ""), ("hide", "隐藏", "")],
        default="toggle")
    wire: bpy.props.BoolProperty(name="线框", default=True)
    in_front: bpy.props.BoolProperty(name="前置显示", default=True)

    def execute(self, context):
        rep = display_bodies(self.mode, self.wire, self.in_front)
        store(rep)
        if not rep.get("ok"):
            self.report({'WARNING'}, rep.get("error", ""))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{'隐藏' if rep['mode'] == 'hide' else '显示'} {rep['objects']} 个刚体/关节")
        return {'FINISHED'}


class RP_OT_physics_audit(bpy.types.Operator):
    bl_idname = "rp.physics_audit"
    bl_label = "物理自检"
    bl_description = "导出前自检：物理骨没刚体 / 悬空约束 / 零尺寸 / 关节失效 / 碰撞组分布"
    bl_options = {'REGISTER'}

    armature_name: bpy.props.StringProperty(name="骨架名", default="")

    def execute(self, context):
        rep = audit_physics(self.armature_name or None)
        store(rep)
        for r in rep["rows"]:
            if not r["ok"]:
                self.report({'ERROR'}, f"{r['name']}：{r['tip']}")
        if rep["ok"]:
            self.report({'INFO'}, f"物理自检通过（刚体 {rep['counts']['bodies']} / 关节 {rep['counts']['joints']}）")
        return {'FINISHED'}


class RP_OT_physics_preview(bpy.types.Operator):
    bl_idname = "rp.physics_preview"
    bl_label = "物理预览"
    bl_description = ("模拟 N 帧看头发/裙摆怎么动；可烘焙成缓存（播放更稳），也可清掉缓存重算")
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(
        name="模式",
        items=[("simulate", "模拟 N 帧", "逐帧推进，看效果"),
               ("bake", "烘焙缓存", "把模拟结果固化，播放更稳"),
               ("free", "清除缓存", "改过刚体参数后清掉旧缓存")],
        default="simulate")
    frames: bpy.props.IntProperty(name="帧数", default=60, min=1, max=2000)

    def execute(self, context):
        if self.mode == "simulate":
            rep = simulate(self.frames)
        elif self.mode == "bake":
            rep = bake(self.frames)
        else:
            rep = free_bake()
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "物理预览失败"))
            return {'CANCELLED'}
        if self.mode == "simulate":
            self.report({'INFO'}, f"模拟 {rep['frames']} 帧（{rep['seconds']}s，{rep['fps']} fps）")
        elif self.mode == "bake":
            self.report({'INFO'}, f"已烘焙到第 {rep.get('frame_end')} 帧")
        else:
            self.report({'INFO'}, "已清除烘焙缓存")
        return {'FINISHED'}


CLASSES = (RP_OT_physics_display, RP_OT_physics_audit, RP_OT_physics_preview)
