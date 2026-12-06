#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_operators_md.py —— 从插件源码生成 reference/operators.md（防三层漂移）。

为什么不手写：手写的算子表一定会和代码漂移。这里用 ast 静态解析
`blender_addon/rigify_pipeline/ops/dispatch.py` 里的 TOOLS 白名单，
再抓每个算子类的 bl_label / bl_description / bl_options，生成表格。

用法：
    python tools/blender_pipeline/gen_operators_md.py            # 写文件
    python tools/blender_pipeline/gen_operators_md.py --check    # 只校验是否最新（CI 用）
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADDON = ROOT / "blender_addon" / "rigify_pipeline"
DISPATCH = ADDON / "ops" / "dispatch.py"
TARGET = ROOT / "blender-skills" / "local" / "blender-pipeline" / "reference" / "operators.md"


def parse_tools():
    tree = ast.parse(DISPATCH.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "TOOLS":
            return ast.literal_eval(node.value)
    raise SystemExit("dispatch.py 里没找到 TOOLS 白名单")


def parse_operators():
    """扫 ops/*.py，收集 class -> (idname, label, description, undo)"""
    info = {}
    for py in (ADDON / "ops").glob("*.py"):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
            rec = {"idname": None, "label": None, "desc": None, "undo": False}
            for stmt in cls.body:
                if not isinstance(stmt, ast.Assign):
                    continue
                name = getattr(stmt.targets[0], "id", None)
                try:
                    value = ast.literal_eval(stmt.value)
                except Exception:
                    continue
                if name == "bl_idname":
                    rec["idname"] = value
                elif name == "bl_label":
                    rec["label"] = value
                elif name == "bl_description":
                    rec["desc"] = value
                elif name == "bl_options" and isinstance(value, (set, frozenset, tuple, list)):
                    rec["undo"] = "UNDO" in value
            if rec["idname"]:
                info[rec["idname"]] = rec
    return info


def render():
    tools = parse_tools()
    ops = parse_operators()
    lines = [
        "# 算子与工具清单（自动生成，勿手改）",
        "",
        "生成命令：`python tools/blender_pipeline/gen_operators_md.py`",
        "源：`blender_addon/rigify_pipeline/ops/dispatch.py` 的 TOOLS 白名单 + 各算子类。",
        "",
        "## 一、MCP / AI 调用口：`rp.call`",
        "",
        "```python",
        'bpy.ops.rp.call(tool="preflight", args_json="{}")',
        'result = json.loads(bpy.context.scene["rp_last_json"])["result"]',
        "```",
        "",
        "## 二、工具白名单（tool → 算子 → 允许参数）",
        "",
        "| tool | 算子 idname | 中文名 | 允许参数 | 读/写 |",
        "|---|---|---|---|---|",
    ]
    for tool, spec in sorted(tools.items()):
        op_id, allowed, kind = spec
        rec = ops.get(op_id, {})
        lines.append(
            f"| `{tool}` | `{op_id}` | {rec.get('label') or '—'} | "
            f"{', '.join(allowed) if allowed else '—'} | "
            f"{'写' if kind == 'write' else '读'} |")
    lines += ["", "## 三、全部算子", "", "| 算子 | 中文名 | 说明 |", "|---|---|---|"]
    for op_id, rec in sorted(ops.items()):
        lines.append(f"| `{op_id}` | {rec['label'] or '—'} | {(rec['desc'] or '—').replace('|', '/')} |")
    lines += [
        "",
        "## 四、调用纪律",
        "",
        "1. AI 一律走 `rp.call`（白名单 + 参数校验 + 结构化结果），不要直接拼 `bpy.ops` —— "
        "算子失败时 Blender 会抛 RuntimeError，只有 `rp.call` 会吃掉并返回 JSON。",
        "2. 结果读 `RP_RESULT` 那一行，或 `Scene['rp_last_json']`；不要解析人类可读日志。",
        "3. 新增工具的顺序：先加 Operator → 再登记到 TOOLS → 再跑本脚本 → 最后才写进 SKILL.md。",
        "",
    ]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只校验，不写文件（不一致则退出码 1）")
    args = ap.parse_args(argv)
    text = render()
    if args.check:
        current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if current.strip() != text.strip():
            print("operators.md 与代码不一致，请重跑生成", file=sys.stderr)
            return 1
        print("operators.md 与代码一致")
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(text, encoding="utf-8")
    print(f"写入 {TARGET} ({len(text.splitlines())} 行)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

