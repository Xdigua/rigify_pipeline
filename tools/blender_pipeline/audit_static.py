# -*- coding: utf-8 -*-
"""静态审查：算子 / dispatch / 面板 / 场景属性 / 文档 的一致性。"""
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
