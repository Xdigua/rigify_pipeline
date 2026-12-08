# -*- coding: utf-8 -*-
"""面板属性检查 v2：按函数作用域做线性扫描，正确处理变量复用（op / o1 / r2 …）。"""
import ast
import pathlib

ROOT = pathlib.Path(r"E:\DH_Plugin\blender_addon\rigify_pipeline")


def op_props():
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
                            if fn.startswith(("String", "Bool", "Float", "Int", "Enum", "Pointer")):
                                props.add(t.id)
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    props.add(item.target.id)
            if idname:
                out[idname] = props
    return out


def check():
    src = (ROOT / "ui" / "panel.py").read_text(encoding="utf-8")
    lines = src.splitlines()
    props = op_props()
    bad, cur = [], {}

    def scan_function(start_line):
        """从 def 行开始到下一个同级 def / 文件尾，线性扫描。"""
        mapping, issues = {}, []
        i = start_line
        depth0 = None
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            if i > start_line and (stripped.startswith("def ") or stripped.startswith("class ")):
                break
            # 变量 = xxx.operator("rp.xxx")
            if "=" in stripped and ".operator(" in stripped and '"rp.' in stripped:
                var = stripped.split("=")[0].strip()
                import re
                m = re.search(r'\.operator\("(rp\.[A-Za-z0-9_]+)"', stripped)
                if m and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", var):
                    mapping[var] = m.group(1)
            # 变量.attr = ...
            import re
            m2 = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\s*=", stripped)
            if m2:
                var, attr = m2.groups()
                idname = mapping.get(var)
                if idname:
                    known = props.get(idname)
                    if known is not None and attr not in known:
                        issues.append((idname, attr, i + 1))
            i += 1
        return issues

    for idx, line in enumerate(lines):
        if line.lstrip().startswith("def "):
            bad.extend(scan_function(idx))
    return props, bad


props, bad = check()
print("== 面板 → 算子属性检查 v2 ==")
if bad:
    seen = set()
    for idname, attr, line in bad:
        key = (idname, attr)
        if key in seen:
            continue
        seen.add(key)
        print(f"  [错误] panel.py:{line}  {idname}.{attr} → 算子没有这个属性")
else:
    print("  [OK] 面板设置的属性都存在")
print("算子数:", len(props))
