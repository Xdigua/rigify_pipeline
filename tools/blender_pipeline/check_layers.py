"""check_layers.py —— 三层一致性门禁：Skill / 插件 / MCP / 文档。

查什么：
    1. `RP_OT_*` 算子（插件层）是否都登记在 `ops/dispatch.py` 的 TOOLS 里（MCP 层）
    2. TOOLS 里的 op_id 是否真的存在（防拼错）
    3. `reference/operators.md` 是否与 TOOLS 完全一致
    4. 技能 `scripts/*.py` 与插件 `pipeline/*.py` 是否同源
    5. 文档里 `tool="xxx"` 的引用是否真实存在

用法：
    python tools/blender_pipeline/check_layers.py           # 只报告
    python tools/blender_pipeline/check_layers.py --strict   # 有差异退出码 1（CI）
"""

from __future__ import annotations

import ast
import hashlib
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[2]
ADDON = ROOT / "blender_addon" / "rigify_pipeline"
SKILL = ROOT / "blender-skills" / "local" / "blender-pipeline"
DOCS = ROOT / "docs"

# 设计上就不是工具：调度器本身、安全模式开关
NOT_TOOLS = {"rp.call", "rp.toggle_safe_mode"}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def parse_operators() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for py in (ADDON / "ops").glob("*.py"):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, ast.ClassDef) or not node.name.startswith("RP_OT_"):
                continue
            bl_id = None
            props: list[str] = []
            for item in node.body:
                if isinstance(item, ast.Assign) and getattr(item.targets[0], "id", "") == "bl_idname":
                    bl_id = getattr(item.value, "value", None)
                elif isinstance(item, ast.AnnAssign) and getattr(item.target, "id", ""):
                    props.append(item.target.id)
                elif isinstance(item, ast.Assign) and isinstance(item.value, ast.Call):
                    fn = getattr(item.value.func, "id", "")
                    if fn.endswith("Property") and item.targets:
                        props.append(item.targets[0].id)
            if bl_id:
                out[bl_id] = {"params": props, "file": py.name}
    return out


def parse_aliases() -> set[str]:
    """读 dispatch.py 里的兼容别名（这些名字也能调用，文档里出现不算错）。"""
    src = (ROOT / "blender_addon" / "rigify_pipeline" / "ops" / "dispatch.py")
    if not src.exists():
        src = pathlib.Path(r"E:\DH_Plugin\blender_addon\rigify_pipeline\ops\dispatch.py")
    if not src.exists():
        return set()
    text = src.read_text(encoding="utf-8")
    m = re.search(r"LEGACY_ALIASES\s*=\s*\{(.*?)\}", text, re.S)
    if not m:
        return set()
    return set(re.findall(r'"([a-z_0-9]+)"\s*:', m.group(1)))


def parse_tools() -> dict[str, tuple]:
    src = (ADDON / "ops" / "dispatch.py").read_text(encoding="utf-8")
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "TOOLS":
            return ast.literal_eval(node.value)
    return {}


def parse_operators_md() -> set[str]:
    md = SKILL / "reference" / "operators.md"
    if not md.exists():
        return set()
    text = md.read_text(encoding="utf-8")
    return {m.strip("`") for m in re.findall(r"`rp\.[a-z_0-9]+`", text)}


def main() -> int:
    strict = "--strict" in sys.argv
    problems: list[str] = []

    ops = parse_operators()
    tools = parse_tools()
    tool_ops = {v[0] for v in tools.values()}
    print(f"插件算子 RP_OT_*：{len(ops)}")
    print(f"MCP 工具白名单 TOOLS：{len(tools)}")

    print("\n== 1) 算子未登记到 TOOLS ==")
    missing = sorted(set(ops) - tool_ops - NOT_TOOLS)
    print("  " + ("、".join(missing) if missing else "（无）"))
    if missing:
        problems.append(f"{len(missing)} 个算子未登记：{'、'.join(missing)}")

    print("\n== 2) TOOLS 指向不存在的算子 ==")
    bad = sorted(o for o in tool_ops if o not in ops)
    print("  " + ("、".join(bad) if bad else "（无）"))
    if bad:
        problems.append(f"{len(bad)} 个白名单项指向不存在的算子：{'、'.join(bad)}")

    print("\n== 3) reference/operators.md 与 TOOLS 对比 ==")
    md_set = parse_operators_md() - NOT_TOOLS
    only_md = sorted(md_set - tool_ops)
    only_code = sorted(tool_ops - md_set)
    print(f"  文档有、代码无：{'、'.join(only_md) if only_md else '（无）'}")
    print(f"  代码有、文档无：{'、'.join(only_code) if only_code else '（无）'}")
    if only_md or only_code:
        problems.append("operators.md 与 TOOLS 不一致，跑 gen_operators_md.py")

    print("\n== 4) skill scripts 与插件 pipeline 对比 ==")
    s_dir, p_dir = SKILL / "scripts", ADDON / "pipeline"
    diff = 0
    for s in sorted(s_dir.glob("*.py")):
        p = p_dir / s.name
        if not p.exists():
            print(f"  [缺] {s.name}: 插件 pipeline 里没有同名文件")
            diff += 1
            continue
        same = sha(s) == sha(p)
        print(f"  [{'同' if same else '异'}] {s.name:<26} skill={sha(s)} plugin={sha(p)}")
        if not same:
            diff += 1
    if diff:
        problems.append(f"{diff} 个脚本在 skill 与插件之间不一致")

    print("\n== 5) 文档里 tool=\"xxx\" 的引用 ==")
    known = set(tools)
    bad_refs: dict[str, set] = {}
    docs_to_scan = list(DOCS.glob("*.md")) + list((SKILL / "reference").glob("*.md")) + [SKILL / "SKILL.md"]
    for doc in docs_to_scan:
        if not doc.exists():
            continue
        text = doc.read_text(encoding="utf-8", errors="ignore")
        aliases = parse_aliases()
    for name in re.findall(r'tool="([a-z_0-9]+)"', text):
        if name in aliases:
            continue
            if name not in known and name != "xxx":
                bad_refs.setdefault(name, set()).add(doc.name)
    if bad_refs:
        for name, docs_ in sorted(bad_refs.items()):
            print(f"  [✗] tool=\"{name}\"  @ {', '.join(sorted(docs_))}")
        problems.append(f"{len(bad_refs)} 个文档引用了不存在的工具名")
    else:
        print("  （全部存在）")

    print("\n" + "=" * 56)
    if problems:
        print(f"结论：{len(problems)} 类不一致")
        for p in problems:
            print("  -", p)
        return 1 if strict else 0
    print("结论：三层一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
