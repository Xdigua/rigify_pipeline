# -*- coding: utf-8 -*-
"""ops/base.py —— 所有 Operator 共用的执行与回报封装。

约定（三层工具链的"契约"）：
    * 每个 Operator 只调用 pipeline 里的**纯函数**，自身不含业务逻辑；
    * 结果统一序列化成 JSON，写到 Scene.rp_last_json，并在控制台打印一行
      `RP_RESULT {json}`，MCP 侧只需抓这一行即可拿到结构化结果；
    * 失败不抛异常吞掉流程，而是 report + 返回 CANCELLED。
"""

import json
import traceback

import bpy


def store(result):
    """把结果挂到场景上，面板与 MCP 都能读。"""
    try:
        bpy.context.scene["rp_last_json"] = json.dumps(result, ensure_ascii=False)
    except Exception:
        pass
    print("RP_RESULT " + json.dumps(result, ensure_ascii=False))
    return result


def execute(op, fn, label=None, **kwargs):
    """统一执行壳：op=Operator 实例，fn=纯函数。"""
    label = label or op.bl_label
    try:
        result = fn(**kwargs)
    except Exception as exc:
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                  "traceback": traceback.format_exc()[-1200:]}
        op.report({'ERROR'}, f"{label} 失败：{type(exc).__name__}: {exc}")
        store(result)
        return {'CANCELLED'}

    # 工具箱里不少函数返回字符串（路径）或 None；统一包一层，保证 AI 侧永远是对象
    if not isinstance(result, dict):
        result = {"ok": result is not None,
                  "value": result if isinstance(result, (str, int, float, bool)) else str(result)}
    store(result)
    ok = True if not isinstance(result, dict) else bool(result.get("ok", True))
    if ok:
        op.report({'INFO'}, f"{label} 完成")
        return {'FINISHED'}
    op.report({'WARNING'}, f"{label} 有未通过项，详见控制台 RP_RESULT")
    return {'FINISHED'}


class RP_BaseOperator:
    """混入类：给所有算子提供统一的 invoke/execute 习惯。"""

    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return True


def activate(obj):
    """把对象设为活动并确保它能进模式切换（取消隐藏、选中、必要时链接进当前视图层）。"""
    if obj is None:
        return False
    vl = bpy.context.view_layer
    try:
        if obj.name not in vl.objects:
            vl.layer_collection.collection.objects.link(obj)
    except Exception:
        pass
    try:
        obj.hide_set(False)
        obj.hide_viewport = False
    except Exception:
        pass
    for o in vl.objects:
        try:
            o.select_set(False)
        except Exception:
            pass
    try:
        obj.select_set(True)
    except Exception:
        pass
    vl.objects.active = obj
    return True


def ensure_object_mode():
    """当前不是物体模式就切回去（失败也不抛）。"""
    try:
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
    except Exception:
        pass


def clean_error(exc):
    """把算子异常压成一句人能看懂的话。"""
    text = str(exc)
    if "Traceback" in text:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        tail = lines[-1] if lines else text
        tail = tail.split(":", 1)[-1].strip() if tail.lower().startswith("runtimeerror") else tail
        return tail or "算子执行失败"
    return text.splitlines()[0] if text else "算子执行失败"

def pick_armature(mesh=None):
    """选骨架：显式名字/对象 > 激活 > 选中 > 网格的骨架修改器 > 顶点组命中最多 > 场景第一个。

    第一个参数历史上既传过网格对象、也传过骨架名字，这里两种都接受。
    """
    if isinstance(mesh, str):
        ob = bpy.data.objects.get(mesh)
        if ob is not None and ob.type == 'ARMATURE':
            return ob
        mesh = None
    if mesh is not None and getattr(mesh, "type", None) == "ARMATURE":
        return mesh

    act = bpy.context.view_layer.objects.active
    if act is not None and act.type == 'ARMATURE':
        return act
    sel = [o for o in bpy.context.selected_objects if o.type == 'ARMATURE']
    if sel:
        return sel[0]

    m = mesh
    if m is None:
        m = act if (act is not None and act.type == 'MESH') else next(
            (o for o in bpy.context.selected_objects if o.type == 'MESH'), None)
    if m is not None:
        for mod in m.modifiers:
            if mod.type == 'ARMATURE' and mod.object is not None:
                return mod.object
        names = {g.name for g in m.vertex_groups}
        best, best_hit = None, 0
        for o in bpy.context.scene.objects:
            if o.type != 'ARMATURE':
                continue
            hit = sum(1 for b in o.data.bones if b.name in names)
            if hit > best_hit:
                best, best_hit = o, hit
        if best is not None:
            return best

    return next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)


def tpose_angle(arm=None):
    """上臂方向与水平的夹角（度）。≈0 表示 T 型站姿，30°+ 一般是 A 型。"""
    import math
    from mathutils import Vector

    arm = arm or pick_armature()
    if arm is None:
        return None
    best = None
    for side in ("L", "R"):
        b = arm.data.bones.get(f"UpperArm.{side}")
        if b is None:
            continue
        d = (arm.matrix_world @ b.tail_local) - (arm.matrix_world @ b.head_local)
        if d.length < 1e-6:
            continue
        d.normalize()
        ang = math.degrees(math.acos(max(-1.0, min(1.0, abs(d.x)))))
        best = ang if best is None else min(best, ang)
    return best


def is_tpose(arm=None, tol=20.0):
    ang = tpose_angle(arm)
    return (True, 0.0) if ang is None else (ang <= tol, ang)
