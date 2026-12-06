# -*- coding: utf-8 -*-
"""ops/doctor.py —— 体检 + 一键流程（把 44 个算子收成 3 个按钮）。

为什么加这个模块：
    管线算子多了以后，用户看到的是"点什么都报错、也不知道错在哪"。
    这里做三件事：
      1. `rp.doctor`   —— 8 项前置条件检查，逐条用大白话说"缺什么、怎么补"
      2. `rp.quick_*`  —— 三条一键流程，内部仍调 dispatch 白名单，失败时报告**第几步**失败
      3. `HINTS`       —— 错误关键字 → 人话建议，dispatch 抓异常时自动附上

设计原则：一键流程只做"有依赖顺序的串行调用"，参数写死成安全值；
想细调还是去高级面板点单步算子（两步并存，互不干扰）。
"""

import bpy
import traceback

from .base import store
from . import dispatch

# 错误关键字 → 人话
HINTS = {
    "上下文缺失活动物体": "MCP 调用时没有窗口上下文：脚本路径用 temp_override 包住，或直接在 Blender 面板点按钮",
    "edit_bones": "进不了编辑模式：确认骨架是活动对象，且不要在 MCP 里嵌套 temp_override",
    "active_object": "MCP/脚本上下文缺 window → bpy.ops.mpfb.* 拿不到 active_object；脚本里用 safe_op() 包一层（面板点击不受影响）",
    "一个都不匹配": "骨架里没有这些骨名：先确认是 VRM 线（英文）还是 MMD 线（日文），两套骨名不能混",
    "需要网格 + 骨架": "场景里缺网格或缺骨架：先跑「一键建人物」，或手动建好 MPFB 人体 + 标准骨架",
    "找不到 Hips": "骨架不是 VRM/MPFB 标准骨架：先用 `make_vrm_human` 生成，别拿第三方骨架直接套",
    "MMD Tools": "MMD 插件没启用或版本不对：先用 `_ensure_standalone()` 停用 Cats 再重置 MMD Tools",
    "vrm_addon": "VRM 插件没启用：在 偏好设置 → 插件 里启用 VRM Add-on for Blender",
    "KeyError": "骨名/顶点组名对不上：多半是 VRM 与 MMD 两套命名混用了",
    "division by zero": "骨架尺寸为 0：MPFB 人体要先建骨架再删 helper 几何",
    "0 influences": "顶点没有任何骨骼影响：清权重后必须补零权重回填（跑 weight_step/normalize 或一键修权重）",
}


def hint_for(text):
    for key, msg in HINTS.items():
        if key.lower() in str(text).lower():
            return msg
    return ""


def _mesh():
    return next((o for o in bpy.context.scene.objects if o.type == 'MESH'), None)


def _arm():
    return next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)


def doctor():
    """8 项检查，返回 [{"check","ok","detail","fix"}]。"""
    checks = []

    def add(name, ok, detail, fix=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail, "fix": fix})

    mesh, arm = _mesh(), _arm()
    add("① 场景里有网格", mesh is not None,
        f"网格：{mesh.name}（{len(mesh.data.vertices)} 顶点）" if mesh else "没有 MESH",
        "跑「一键建人物」或手动建 MPFB 人体")
    add("② 场景里有骨架", arm is not None,
        f"骨架：{arm.name}（{len(arm.data.bones)} 骨）" if arm else "没有 ARMATURE",
        "MPFB：建模 → 加标准骨架（要先加骨架再删 helper）")

    if mesh and arm:
        mods = [m for m in mesh.modifiers if m.type == 'ARMATURE']
        add("③ 网格已绑到骨架", bool(mods),
            f"修改器：{[(m.type, m.object.name if m.object else None) for m in mods]}" if mods else "没有骨骼修改器",
            "用「一键建人物」的绑定步骤，或手动 parent_set(type='ARMATURE_NAME')")

        zero = sum(1 for v in mesh.data.vertices if not [g for g in v.groups if g.weight > 0])
        add("④ 没有零权重顶点", zero == 0,
            f"零权重 {zero} 个 / 共 {len(mesh.data.vertices)}",
            "跑 `fix_weights`（就近骨回填），改任何权重后都要复查这一项")

        groups = len(mesh.vertex_groups)
        add("⑤ 顶点组数量合理", groups >= 20,
            f"顶点组 {groups} 个（VRM 应 ≈52，MMD 应 ≈58）",
            "组太少说明权重迁移没做：跑「一键建人物」")

        names = {b.name for b in arm.data.bones}
        vrm_like = sum(1 for n in names if n.endswith((".L", ".R")) or n in ("Hips", "Spine", "Head"))
        mmd_like = sum(1 for n in names if any(k in n for k in ("上半身", "ひじ", "手首")))
        line = "VRM 线（英文骨）" if vrm_like > mmd_like else ("MMD 线（日文骨）" if mmd_like else "未知")
        add("⑥ 产线类型可判定", line != "未知", f"{line}；骨名样例 {list(names)[:3]}",
            "两种线的骨名不能混用：一个 .blend 只做一种产品")

        mats = [m for m in mesh.data.materials if m]
        add("⑦ 材质已拆", len(mats) >= 1,
            f"材质槽 {len(mats)} 个：{[m.name for m in mats][:4]}",
            "MPFB 人体默认没有材质槽：面板 ① 的「拆材质」会自动建 face/body/hand")

        fps = bpy.context.scene.render.fps
        add("⑧ 帧率与单位正常", 20 <= fps <= 120,
            f"fps={fps}，单位缩放={bpy.context.scene.unit_settings.scale_length}",
            "定格动画或误设 fps 会导致动作时长错乱")

    # ⑨ UI 图标合法性：Blender 5.x 每次发布都会删改图标名，写错一个整块面板就报 TypeError
    try:
        valid = set(bpy.types.UILayout.bl_rna.functions['operator'].parameters['icon'].enum_items.keys())
        import os
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        used, bad_files = set(), []
        for base, _dirs, files in os.walk(root):
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                src = open(os.path.join(base, fn), encoding="utf-8").read()
                for m in re.finditer(r"""icon\s*=\s*['"]([A-Z0-9_]+)['"]""", src):
                    used.add(m.group(1))
        bad = sorted(i for i in used if i not in valid)
        add("⑨ UI 图标都合法", not bad,
            f"用到 {len(used)} 种图标" + (f"，无效：{bad}" if bad else "，全部有效"),
            f"把 {bad} 换成有效图标（5.2 的合法清单共 {len(valid)} 个）" if bad else "")
    except Exception as exc:
        add("⑨ UI 图标都合法", False, f"自检失败：{type(exc).__name__}: {exc}", "见 where 定位")

    # ⑩ 白名单参数必须与算子真实属性一致（传了算子没有的参数会直接 TypeError）
    try:
        mism = []
        for name, (op_id, allowed, _kind) in dispatch.TOOLS.items():
            mod, func = op_id.split(".", 1)
            op = getattr(getattr(bpy.ops, mod), func)
            props = set(op.get_rna_type().properties.keys())
            extra = [p for p in allowed if p not in props]
            if extra:
                mism.append(f"{name} 白名单多了 {extra}")
        add("⑩ 工具参数与算子一致", not mism,
            f"{len(dispatch.TOOLS)} 个工具参数全部对得上" if not mism else "；".join(mism[:4]),
            "改 dispatch.TOOLS 的允许参数，或给算子补上属性" if mism else "")
    except Exception as exc:
        add("⑩ 工具参数与算子一致", False, f"自检失败：{type(exc).__name__}: {exc}", "见 where 定位")

    ok_all = all(c["ok"] for c in checks)
    return {"ok": True, "all_green": ok_all, "checks": checks,
            "failures": [c["check"] for c in checks if not c["ok"]]}


# ---------------------------------------------------------------------------
# 一键流程：内部就是 dispatch 白名单的顺序调用，失败时报"第几步"
# ---------------------------------------------------------------------------
def _run_steps(steps):
    done = []
    for label, tool, args in steps:
        rep = dispatch.call(tool, args)
        if not rep.get("ok"):
            err = rep.get("error", "未知错误")
            return {"ok": False, "step": label, "tool": tool, "error": err,
                    "hint": hint_for(err), "done": done,
                    "where": (rep.get("where") or "")}
        done.append(label)
    return {"ok": True, "steps": done}


WEIGHT_CHAIN = [
    ("削肢体越界权重", "weight_step", {"step": "prune"}),
    ("指甲/指尖改挂末节骨", "weight_step", {"step": "nail"}),
    ("拇指尖清手骨", "weight_step", {"step": "thumb"}),
    ("胯部权重平衡", "weight_step", {"step": "hip_balance"}),
    ("躯干圆柱化权重", "weight_step", {"step": "spine_cyl"}),
    ("躯干权重平滑", "weight_step", {"step": "torso_smooth"}),
    ("关节带权重渐变", "weight_step", {"step": "bands"}),
    ("胯部过渡平滑（盒子）", "weight_step", {"step": "hip_box"}),
    ("关节过渡平滑", "weight_step", {"step": "creases"}),
    ("左右镜像", "weight_step", {"step": "mirror"}),
    # 归一化放最后：关节带渐变/平滑都会写出 >4 影响或和≠1 的权重（实测 58 个顶点）
    ("权重归一化（收尾）", "weight_step", {"step": "normalize"}),
]


def quick_fix_weights():
    """一键修权重：11 步权重链（幂等，可反复跑）。返回逐步统计 + 总改动顶点数。"""
    from .weight_step import STEPS
    label_of = {k: v for k, v, _p in STEPS}

    mesh = bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        mesh = next((o for o in bpy.context.selected_objects if o.type == 'MESH'), None)
    before = None
    if mesh is not None and mesh.type == 'MESH':
        before = [tuple(sorted((g.group, round(g.weight, 5)) for g in v.groups))
                  for v in mesh.data.vertices]

    detail = []
    for label, tool, args in WEIGHT_CHAIN:
        rep = dispatch.call(tool, args)
        if not rep.get("ok"):
            return {"ok": False, "step": label, "tool": tool,
                    "error": rep.get("error", "未知错误"),
                    "hint": hint_for(rep.get("error", "")), "done": [d["step"] for d in detail],
                    "detail": detail,
                    "where": rep.get("where") or ""}
        res = rep.get("result") or {}
        # 每步自己会报改了多少：优先取常见字段
        n = None
        for k in ("vertices_changed", "vertices_fixed", "vertices_written", "total",
                  "pairs", "influences_stripped"):
            if isinstance(res.get(k), int):
                n = res[k]
                break
        detail.append({"step": label, "count": n,
                       "skipped": res.get("skipped"), "result": res})

    changed = None
    if before is not None:
        after = [tuple(sorted((g.group, round(g.weight, 5)) for g in v.groups))
                 for v in mesh.data.vertices]
        changed = sum(1 for a, b in zip(before, after) if a != b)

    moved = sum(d["count"] or 0 for d in detail)
    skipped = [f"{d['step']}：{d['skipped']}" for d in detail if d.get("skipped")]
    summary = (f"11 步全过；实际改动 {changed} 个顶点" if changed is not None
               else "11 步全过（未找到网格，无法统计改动）")
    if skipped:
        summary += "；跳过 " + "、".join(skipped)
    return {"ok": True, "steps": [d["step"] for d in detail], "detail": detail,
            "mesh": mesh.name if mesh else None,
            "vertices_changed": changed, "steps_reported": moved,
            "skipped": skipped, "summary": summary}



class RP_OT_doctor(bpy.types.Operator):
    bl_idname = "rp.doctor"
    bl_label = "体检（缺什么、怎么补）"
    bl_description = "10 项前置检查（含图标与参数一致性），逐条给出「缺什么 / 怎么补」；不知道哪步报错时先点这个"
    bl_options = {'REGISTER'}

    def execute(self, context):
        rep = doctor()
        store(rep)
        bad = rep["failures"]
        if bad:
            self.report({'WARNING'}, f"{len(bad)} 项不通过：{bad[0]}")
        else:
            self.report({'INFO'}, "10 项全绿，可以往下走")
        return {'FINISHED'}


class RP_OT_quick_fix_weights(bpy.types.Operator):
    bl_idname = "rp.quick_fix_weights"
    bl_label = "一键修权重（11 步链）"
    bl_description = "11 步：削越界→指甲→拇指→胯平衡→圆柱化→躯干平滑→关节带→胯盒→膝肘→镜像→归一化；幂等可反复跑，结束时报改动顶点数"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        rep = quick_fix_weights()
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, f"第「{rep['step']}」步失败：{rep['error']}"[:200])
            return {'CANCELLED'}
        self.report({'INFO'}, rep.get("summary", "完成"))
        return {'FINISHED'}



CLASSES = (RP_OT_doctor, RP_OT_quick_fix_weights)
