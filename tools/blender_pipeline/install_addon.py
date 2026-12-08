#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""install_addon.py —— 把 blender_addon/rigify_pipeline 安装到 Blender 用户 addons 目录。

为什么不直接打包成 extension：本地开发迭代快，复制目录即可；要分发给别人才用
`blender_addon/build_zip.py` 出 zip，再从「偏好设置 > 扩展 > 从磁盘安装」。

用法：
    python tools/blender_pipeline/install_addon.py             # 安装/更新 + 字节码校验
    python tools/blender_pipeline/install_addon.py --dry-run    # 只看会复制到哪
"""

from __future__ import annotations

import argparse
import compileall
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "blender_addon" / "rigify_pipeline"
ADDON_NAME = "rigify_pipeline"

def _version_dirs():
    """按版本号从新到旧列出 %APPDATA%/Blender Foundation/Blender/<ver>/scripts/addons。"""
    base = Path(os.environ.get("APPDATA", "")) / "Blender Foundation" / "Blender"
    out = []
    if base.is_dir():
        for d in sorted(base.iterdir(), reverse=True):
            if not d.is_dir():
                continue
            try:
                key = tuple(int(x) for x in d.name.split("."))
            except Exception:
                continue
            cand = d / "scripts" / "addons"
            out.append((key, cand))
    out.sort(key=lambda kv: kv[0], reverse=True)
    return [c for _k, c in out]


CANDIDATES = tuple(_version_dirs()) or (
    Path(os.environ.get("APPDATA", "")) / "Blender Foundation" / "Blender" / "5.3" / "scripts" / "addons",
)


def user_addons_dir() -> Path:
    env = os.environ.get("BLENDER_USER_ADDONS")
    if env:
        return Path(env)
    for c in CANDIDATES:
        if c.parent.parent.exists():
            return c
    raise SystemExit("找不到 Blender 用户 addons 目录，请设置 BLENDER_USER_ADDONS")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--target", default=None, help="自定义 addons 目录")
    args = ap.parse_args(argv)

    if not SRC.is_dir():
        raise SystemExit(f"源码目录不存在：{SRC}")
    target_dir = Path(args.target) if args.target else user_addons_dir()
    dest = target_dir / ADDON_NAME
    print(f"源  : {SRC}")
    print(f"目标: {dest}")
    if args.dry_run:
        return 0

    target_dir.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(SRC, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    ok = compileall.compile_dir(str(dest), quiet=1, force=True)
    print("字节码编译:", "OK" if ok else "FAILED")
    if not ok:
        return 1
    size = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
    print(f"已安装 {ADDON_NAME}（{size/1024:.0f} KB）。到 Blender：偏好设置 > 插件 > 搜索 "
          f"「管线」启用，或重启 Blender。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
