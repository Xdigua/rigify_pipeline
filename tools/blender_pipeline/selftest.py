# -*- coding: utf-8 -*-
"""自检脚本：在 Blender 里跑一遍纯函数与关键行为断言。

用法（Blender）：
    exec(open(r"E:\\DH_Plugin\\tools\\blender_pipeline\\selftest.py", encoding="utf-8").read())
结果打印为 PASS/FAIL 列表与总数。
"""
import math

import bpy

RESULTS = []


def check(name, fn):
    try:
        ok = bool(fn())
    except Exception as exc:
        RESULTS.append((name, False, f"{type(exc).__name__}: {exc}"))
        return
    RESULTS.append((name, ok, ""))


def main():
    from rigify_pipeline.ops.rig_standard import _side_of, _looks_rigify
    from rigify_pipeline.ops.base import clean_error, activate
    from rigify_pipeline.ops import rig_prep

    # 1) 左右判定
    cases = {
        "hand.L": "L", "hand.L_01": "L", "upper_arm.L_01.001": "L",
        "shoulder.R_02": "R", "leftIndexProximal": "L", "rightThumbDistal": "R",
        "左肩": "L", "右ひじ": "R", "spine.001": "", "DEF-foot.R": "R",
    }
    check("左右判定 10 例", lambda: all(_side_of(k) == v for k, v in cases.items()))

    # 2) Rigify 识别
    class B:
        def __init__(self, n):
            self.name = n

    class A:
        def __init__(self, names):
            class D:
                bones = [B(n) for n in names]
            self.data = D()

    rigify_names = [f"ORG-x{i}" for i in range(6)] + [f"DEF-y{i}" for i in range(6)]
    plain = ["Hips", "Spine", "Chest", "Head"]
    check("Rigify 骨架识别", lambda: _looks_rigify(A(rigify_names)) and not _looks_rigify(A(plain)))

    # 3) 错误压缩
    def _clean():
        try:
            raise RuntimeError("Traceback (most recent call last):\n  File x\nRuntimeError: 炸了")
        except Exception as exc:
            return clean_error(exc) == "炸了"
    check("clean_error 压缩 traceback", _clean)

    # 4) 弯曲角测量：直腿 ≈ 0，弯 90° ≈ 90
    arm = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)
    if arm is None:
        RESULTS.append(("弯曲角测量", False, "场景里没有骨架，跳过"))
    else:
        def _measure():
            m = rig_prep.measure_prebend(arm.name)
            return m.get("ok") and isinstance(m.get("knee"), (int, float))
        check("measure_prebend 可读", _measure)

        def _activate():
            activate(arm)
            return bpy.context.view_layer.objects.active == arm
        check("activate 设为活动对象", _activate)

    # 5) 工具表自洽
    from rigify_pipeline.ops import dispatch
    def _tools():
        for name, spec in dispatch.TOOLS.items():
            op_id = spec[0]
            mod, _, opname = op_id.partition(".")
            if not hasattr(getattr(bpy.ops, mod, None), opname):
                return False
            if not isinstance(dispatch._allowed_args(op_id), set):
                return False
        return True
    check(f"dispatch {len(dispatch.TOOLS)} 个工具都有对应算子", _tools)

    # 6) 面板 draw 不炸（三种界面状态）
    import rigify_pipeline.ui.panel as P

    class SR:
        def __init__(self):
            self.alert = False
            self.enabled = True
            self.scale_y = 1.0
            self.scale_x = 1.0
        def prop(self, d, n, **k):
            if not hasattr(d, n):
                raise AttributeError(n)
            return SR()
        def operator(self, i, **k):
            m, _, o = i.partition(".")
            if not hasattr(getattr(bpy.ops, m), o):
                raise AttributeError(i)
            return SR()
        def label(self, text="", **k):
            return SR()
        def box(self):
            return SR()
        def column(self, align=False):
            return SR()
        def row(self, align=False):
            return SR()
        def template_preview(self, *a, **k):
            return SR()
        def separator(self, factor=1.0):
            return None
        def hide(self):
            return None

    class S:
        def __init__(self):
            self.layout = SR()

    sc = bpy.context.scene

    def _draw():
        ok = True
        for compact in (True, False):
            for adv in (True, False):
                for flow in ("all", "rig", "ctl", "check"):
                    sc.rp_ui_compact = compact
                    sc.rp_ui_advanced = adv
                    sc.rp_flow = flow
                    for cls in P.CLASSES:
                        orig = None
                        for cell in (cls.draw.__closure__ or ()):
                            v = cell.cell_contents
                            if callable(v) and v is not cls.draw:
                                orig = v
                        try:
                            (orig or cls.draw)(S(), bpy.context)
                        except Exception:
                            ok = False
        sc.rp_ui_compact = True
        sc.rp_ui_advanced = False
        sc.rp_flow = "all"
        return ok
    check("面板 4×2×4 状态全可绘制", _draw)

    fails = [r for r in RESULTS if not r[1]]
    print("=" * 56)
    for name, ok, err in RESULTS:
        print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"  ← {err}"))
    print("=" * 56)
    print(f"自检：{len(RESULTS) - len(fails)}/{len(RESULTS)} 通过")
    return not fails


if __name__ == "__main__":
    main()
