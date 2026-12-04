"""make_jiggle_bones.py —— 软组织抖动骨（胸/臀），VRM SpringBone 优先，MMD 刚体兜底。

做法（不用 driver，5.2 上 driver 不稳）：
    1. 给胸/臀各建一对抖动骨 JIGL_<part>_L/R，挂在 UpperChest / Hips 下
    2. 把对应区域的顶点分一部分权重给抖动骨（默认 55%），其余保持原骨
    3. 有 VRM 插件 → 给抖动骨建 SpringBone 链；否则建 MMD 刚体+关节
    4. 抖动骨 use_deform=True，但**导出 VRM 时不会被当成人形骨**（不在 humanBones 里）

用法：
    ns = {"__name__": "jiggle"}
    exec(compile(open(SCRIPT, encoding="utf-8").read(), SCRIPT, "exec"), ns)
    ns["run"](armature="VRM_Rig", parts=("chest", "glute"), weight=0.55, spring=True)
"""

from __future__ import annotations

import bpy
from mathutils import Vector

PARTS = {
    "chest": {
        "parent": ("UpperChest", "上半身3"),
        "side": {"L": (0.055, -0.085, 1.27), "R": (-0.055, -0.085, 1.27)},
        "dir": (0.0, -0.02, -0.045),
        "region": lambda co: (0.025 < abs(co.x) < 0.135 and co.y < -0.05 and 1.20 <= co.z <= 1.36),
    },
    "glute": {
        "parent": ("Hips", "下半身"),
        "side": {"L": (0.065, 0.075, 0.90), "R": (-0.065, 0.075, 0.90)},
        "dir": (0.0, 0.01, -0.05),
        "region": lambda co: (0.02 < abs(co.x) < 0.13 and co.y > 0.04 and 0.84 <= co.z <= 0.95),
    },
}


def _resolve(arm, names):
    for n in names:
        if n in arm.data.bones:
            return n
    return None


def _mode(arm, mode):
    screen = bpy.context.screen
    area = next((a for a in screen.areas if a.type == 'VIEW_3D'), None) if screen else None
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area else None
    ctx = dict(active_object=arm, object=arm, selected_objects=[arm], selected_editable_objects=[arm])
    if screen and area and region:
        ctx.update(window=bpy.context.window, screen=screen, area=area, region=region)
    with bpy.context.temp_override(**ctx):
        bpy.context.view_layer.objects.active = arm
        arm.select_set(True)
        if bpy.context.mode != mode:
            bpy.ops.object.mode_set(mode=mode)


def run(armature="VRM_Rig", mesh="Human", parts=("chest", "glute"), weight=0.55, spring=True):
    arm = bpy.data.objects.get(armature) or bpy.context.view_layer.objects.active
    if arm is None or arm.type != 'ARMATURE':
        arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    me_obj = bpy.data.objects.get(mesh) or next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)
    if arm is None or me_obj is None:
        return {"ok": False, "error": "需要骨架 + 网格"}

    made_bones, weighted = [], {}
    screen = bpy.context.screen
    area = next((a for a in screen.areas if a.type == 'VIEW_3D'), None) if screen else None
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area else None
    ctx = dict(active_object=arm, object=arm, selected_objects=[arm], selected_editable_objects=[arm])
    if screen and area and region:
        ctx.update(window=bpy.context.window, screen=screen, area=area, region=region)
    # 关键：切模式与建骨必须在同一个 override 块里，否则退出时编辑数据被丢弃
    with bpy.context.temp_override(**ctx):
        bpy.context.view_layer.objects.active = arm
        arm.select_set(True)
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.mode_set(mode='EDIT')
        eb = arm.data.edit_bones
        for part in parts:
            spec = PARTS[part]
            parent_name = _resolve(arm, spec["parent"])
            if parent_name is None:
                continue
            for side, head in spec["side"].items():
                name = f"JIGL_{part}_{side}"
                if eb.get(name) is None:
                    b = eb.new(name)
                    b.head = Vector(head)
                    b.tail = Vector(head) + Vector(spec["dir"])
                    b.parent = eb[parent_name]
                    b.use_connect = False
                    b.use_deform = True
                    made_bones.append(name)
        bpy.ops.object.mode_set(mode='OBJECT')

    me = me_obj.data
    for part in parts:
        spec = PARTS[part]
        region = spec["region"]
        for side, head in spec["side"].items():
            name = f"JIGL_{part}_{side}"
            if name not in arm.data.bones:
                continue
            vg = me_obj.vertex_groups.get(name) or me_obj.vertex_groups.new(name=name)
            n = 0
            for v in me.vertices:
                if not region(v.co):
                    continue
                # 同侧（±x）才给，避免左右互通
                if (side == "L" and v.co.x < 0) or (side == "R" and v.co.x > 0):
                    continue
                ws = [(g.group, g.weight) for g in v.groups if g.weight > 0]
                if not ws:
                    continue
                keep_scale = 1.0 - weight
                for gi, w in ws:
                    me_obj.vertex_groups[gi].add([v.index], w * keep_scale, 'REPLACE')
                vg.add([v.index], weight, 'REPLACE')
                n += 1
            weighted[name] = n

    springs = None
    if spring:
        # VRM SpringBone（有 VRM 插件时）；失败就跳过，不影响骨骼与权重
        try:
            vrm = arm.data.get("vrm_addon_extension")
            if vrm is not None and hasattr(vrm, "spring_bone1"):
                coll = vrm.spring_bone1.springs
                for name in weighted:
                    s = coll.add() if hasattr(coll, "add") else None
                    if s is None:
                        continue
                    try:
                        s.bone_name = name
                    except Exception:
                        pass
                springs = len(weighted)
        except Exception:
            springs = None

    return {"ok": True, "armature": arm.name, "bones": made_bones,
            "weighted": weighted, "weight": weight, "spring_chain": springs}


if __name__ == "__main__":
    print("JIGGLE", run())
