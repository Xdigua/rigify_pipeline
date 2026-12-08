# -*- coding: utf-8 -*-
"""静态审查：算子 / dispatch / 面板 / 场景属性 / 文档 的一致性。"""
import ast
import pathlib
import re

ROOT = pathlib.Path(r"E:\DH_Plugin\blender_addon\rigify_pipeline")


def py_files():
    return [p for p in ROOT.rglob("*.py") if "__pycache__" not in str(p)]


def read(p):
    return p.read_text(encoding="utf-8", errors="ignore")


# 1) 定义了多少算子
op_defs = {}
for p in py_files():
    for m in re.finditer(r'bl_idname\s*=\s*"([^"]+)"', read(p)):
        op_defs[m.group(1)] = p.name

# 2) dispatch 表
dispatch_src = read(ROOT / "ops" / "dispatch.py")
tools = dict(re.findall(r'"([a-z0-9_]+)":\s*\(\s*"([^"]+)"', dispatch_src))
aliases = dict(re.findall(r'"([a-z0-9_]+)":\s*"([a-z0-9_]+)"', dispatch_src))
tools = {k: v for k, v in tools.items() if v.startswith("rp.")}

# 3) 面板里引用的算子
panel_src = read(ROOT / "ui" / "panel.py")
panel_ops = set(re.findall(r'operator\("(rp\.[a-zA-Z0-9_]+)"', panel_src))
panel_ops |= set(re.findall(r'op\s*=\s*\w+\.operator\("(rp\.[a-zA-Z0-9_]+)"', panel_src))

# 4) 场景属性
props_def = {}
for p in py_files():
    for m in re.finditer(r'(?:bpy\.types\.Scene|S)\.(rp_[a-z0-9_]+)\s*=\s*bpy\.props\.', read(p)):
        props_def.setdefault(m.group(1), []).append(p.name)
panel_props = set(re.findall(r'\.prop\(\s*(?:sc|context\.scene|scene)\s*,\s*"([a-z0-9_]+)"', panel_src))

print("=== 算子 ===")
print("定义:", len(op_defs))
unused_ops = sorted(set(op_defs) - set(tools.values()) - panel_ops)
print("既不在 dispatch 也不在面板:", unused_ops)
missing = sorted(set(panel_ops) - set(op_defs))
print("面板引用但没定义:", missing)
bad_tools = sorted({v for v in tools.values() if v not in op_defs})
print("dispatch 指向不存在的算子:", bad_tools)

print("\n=== dispatch ===")
print("工具数:", len(tools), "| 别名:", aliases)
dup_targets = {}
for k, v in tools.items():
    dup_targets.setdefault(v, []).append(k)
print("多个工具指向同一算子:", {v: ks for v, ks in dup_targets.items() if len(ks) > 1})

print("\n=== 场景属性 ===")
print("定义:", len(props_def))
print("重复定义:", {k: v for k, v in props_def.items() if len(v) > 1})
missing_props = sorted(p for p in panel_props if p not in props_def and not p.startswith(("rp_vrm", "rp_mat")))
print("面板用但未在现查列表:", missing_props[:20])

print("\n=== 界面块 ===")
blocks = re.findall(r'def (_[a-z]+)\(box\)', panel_src)
print("面板块:", blocks)
print("compact 判断次数:", panel_src.count("rp_ui_compact"))


# ---------------------------------------------------------------- 名称遮蔽审查
def check_import_shadow():
    """函数内 import 一个模块级已导入的同名符号 → 该符号在函数里变局部，别处用就 UnboundLocalError。"""
    bad = []
    for p in py_files():
        text = read(p)
        tree = ast.parse(text)
        top_level = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)) and getattr(node, "col_offset", 0) == 0:
                for a in node.names:
                    nm = a.asname or a.name.split(".")[0]
                    top_level.add(nm)
        for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            for node in ast.walk(fn):
                if isinstance(node, (ast.Import, ast.ImportFrom)) and getattr(node, "col_offset", 0) > 0:
                    for a in node.names:
                        nm = a.asname or a.name.split(".")[0]
                        if nm in top_level:
                            bad.append((p.name, getattr(node, "lineno", 0), nm))
    return bad


shadow = check_import_shadow()
if shadow:
    print("\n== 6) 函数内 import 遮蔽模块级符号 ==")
    for f, ln, nm in shadow:
        print(f"  [错误] {f}:{ln}  局部 import `{nm}` 遮蔽了模块级同名导入 → 可能 UnboundLocalError")
else:
    print("\n== 6) 函数内 import 遮蔽 ==")
    print("  [OK] 无")

FAILURES = [x for x in (globals().get("FAILURES") or [])]
FAILURES += shadow


# ---------------------------------------------------------------- 场景属性缺失
def check_missing_props():
    """面板里 sc.rp_xxx 用到的属性，必须有某个模块在 register_props 里定义过。"""
    panel = read(ROOT / "ui" / "panel.py")
    used = set(re.findall(r"\bsc\.(rp_[a-z0-9_]+)", panel))
    used |= set(re.findall(r'getattr\(sc,\s*"(rp_[a-z0-9_]+)"', panel))
    defined = set()
    for f in py_files():
        t = read(f)
        defined |= set(re.findall(r"Scene\.(rp_[a-z0-9_]+)\s*=", t))
        defined |= set(re.findall(r"S\.(rp_[a-z0-9_]+)\s*=", t))
    return sorted(used - defined)


missing = check_missing_props()
FAIL_MISSING_PROPS = missing
print("\n== 7) 面板引用的场景属性 ==")
if missing:
    for name in missing:
        print(f"  [错误] sc.{name} 面板在用，但没有模块定义它 → 面板会 NameError/AttributeError")
else:
    print("  [OK] 全部有定义")
