# -*- coding: utf-8 -*-
"""静态检查：面板给算子设置的属性，必须在算子类里真实存在。

（就是"骨架功能报错"这类问题的常见来源：面板 `op.pose = ...`，算子却没声明 pose 属性。）
"""
import ast
import pathlib

ROOT = pathlib.Path(r"E:\DH_Plugin\blender_addon\rigify_pipeline")


def op_props():
    """bl_idname → 声明的属性名集合"""
    out = {}
    for f in ROOT.rglob("ops/*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            idname = None
            props = set()
            for item in cls.body:
                if isinstance(item, ast.Assign):
                    for t in item.targets:
                        if isinstance(t, ast.Name) and t.id == "bl_idname" and isinstance(item.value, ast.Constant):
                            idname = item.value.value
                        elif isinstance(t, ast.Name) and isinstance(item.value, ast.Call):
                            fn = getattr(item.value.func, "attr", "")
                            if fn.startswith("String") or fn.startswith("Bool") or fn.startswith("Float") \
                               or fn.startswith("Int") or fn.startswith("Enum") or fn.startswith("Pointer"):
                                props.add(t.id)
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    props.add(item.target.id)
            if idname:
                out[idname] = props
    return out


def panel_assignments():
    """(算子 idname, 属性名, 行号) 面板里 op.xxx = ... 的赋值"""
    out = []
    src = (ROOT / "ui" / "panel.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    # 收集 变量名 → 算子 idname
    var_op = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            fn = node.value.func
            if isinstance(fn, ast.Attribute) and fn.attr == "operator" and node.value.args:
                a0 = node.value.args[0]
                if isinstance(a0, ast.Constant) and isinstance(a0.value, str) and a0.value.startswith("rp."):
                    for t in node.targets:
                        if isinstance(t, ast.Name):
                            var_op.setdefault(t.id, a0.value)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name):
                    base = t.value.id
                    if base in var_op:
                        out.append((var_op[base], t.attr, getattr(node, "lineno", 0)))
        # 链式 .operator(...).mode = 'ik' 这种
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            fn = node.value.func
            if isinstance(fn, ast.Attribute) and fn.attr == "operator":
                pass
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            pass
    return out


props = op_props()
bad = []
for idname, attr, line in panel_assignments():
    known = props.get(idname)
    if known is None:
        bad.append((idname, attr, line, "算子不存在"))
    elif attr not in known:
        bad.append((idname, attr, line, "属性未声明"))

print("== 面板 → 算子属性检查 ==")
if bad:
    for idname, attr, line, why in bad:
        print(f"  [错误] panel.py:{line}  {idname}.{attr} → {why}")
else:
    print("  [OK] 面板设置的属性都存在")
print("算子数:", len(props))
