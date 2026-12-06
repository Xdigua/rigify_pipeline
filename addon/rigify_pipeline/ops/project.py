# -*- coding: utf-8 -*-
"""ops/project.py —— 动作工程脚手架（四段目录 + Git LFS 规则）。

顺序红线（文档 §2.5）：**先写 .gitignore/.gitattributes，再 git init**，
否则 LFS 规则不在首个提交里，历史里的大文件再也压不回来。
"""

import os
import subprocess

import bpy

from .base import store

DIRS = (
    "01_source/vmd", "01_source/pmx", "01_source/fbx",
    "02_assets/rigs", "02_assets/motions", "02_assets/metadata",
    "03_work",
    "04_export/fbx", "04_export/glb",
    "05_docs",
)

GITIGNORE = """03_work/
*.blend1
__pycache__/
.DS_Store
Thumbs.db
*.tmp
*.log
"""

GITATTRIBUTES = """*.blend filter=lfs diff=lfs merge=lfs -text
*.fbx filter=lfs diff=lfs merge=lfs -text
*.vmd filter=lfs diff=lfs merge=lfs -text
*.pmx filter=lfs diff=lfs merge=lfs -text
*.pmd filter=lfs diff=lfs merge=lfs -text
*.glb filter=lfs diff=lfs merge=lfs -text
*.gltf filter=lfs diff=lfs merge=lfs -text
*.png filter=lfs diff=lfs merge=lfs -text
*.jpg filter=lfs diff=lfs merge=lfs -text
*.exr filter=lfs diff=lfs merge=lfs -text
*.json text
*.md text
"""


def init_project(root, dry_run=False):
    root = bpy.path.abspath(root) if root else ""
    if not root:
        return {"ok": False, "error": "未指定工程根目录"}
    os.makedirs(root, exist_ok=True)

    made = []
    for d in DIRS:
        p = os.path.join(root, d)
        if not os.path.isdir(p):
            os.makedirs(p, exist_ok=True)
            made.append(d)

    written = []
    for name, content in ((".gitignore", GITIGNORE), (".gitattributes", GITATTRIBUTES)):
        p = os.path.join(root, name)
        if not os.path.exists(p):
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(content)
            written.append(name)

    result = {"ok": True, "root": root, "dirs_created": made,
              "rules_written": written, "git": "skipped"}
    if dry_run:
        result["git"] = "dry-run"
        return result

    def run(args):
        return subprocess.run(args, cwd=root, capture_output=True, text=True, timeout=60)

    try:
        if not os.path.isdir(os.path.join(root, ".git")):
            r1 = run(["git", "init"])
            r2 = run(["git", "lfs", "install", "--local"])
            result["git"] = "init+lf s" if r2.returncode == 0 else "init (lfs 不可用)"
            if r1.returncode != 0:
                result["git_init_stderr"] = r1.stderr.strip()[:400]
        else:
            result["git"] = "已存在仓库，未重复 init"
    except FileNotFoundError:
        result["git"] = "未找到 git，请手动执行 git lfs install && git init"
    except subprocess.TimeoutExpired:
        result["git"] = "git 超时"
    return result


class RP_OT_init_project(bpy.types.Operator):
    bl_idname = "rp.init_project"
    bl_label = "初始化动作工程（四段目录 + LFS）"
    bl_description = "创建 01_source/02_assets/03_work/04_export/05_docs，先写 LFS 规则再 git init"
    bl_options = {'REGISTER'}

    root: bpy.props.StringProperty(name="工程根目录", subtype='DIR_PATH', default="")
    dry_run: bpy.props.BoolProperty(name="只建目录不碰 git", default=False)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        result = init_project(self.root, dry_run=self.dry_run)
        store(result)
        self.report({'INFO'} if result.get("ok") else {'ERROR'},
                    f"工程：{result.get('root', '')} | git={result.get('git')}")
        return {'FINISHED'} if result.get("ok") else {'CANCELLED'}


CLASSES = (RP_OT_init_project,)
