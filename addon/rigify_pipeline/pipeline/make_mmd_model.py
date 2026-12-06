"""make_mmd_model.py —— 把 VRM 骨架改成 MMD 标准骨架，并导出 PMX。

为什么：VRM 用英文骨名（Hips/Spine/…），MMD 生态（MMD 本体、PMX Editor、MMD 动作库）
认的是日文标准骨（全ての親 / センター / 上半身 / 左腕 / 左足ＩＫ …）。
本脚本做三件事：

    1. 骨名 + 对应顶点组一起改成 MMD 标准名（改名必须成对，否则权重会丢）
    2. 补 MMD 根链（全ての親 → センター）与腿部 IK（左足ＩＫ / 左つま先ＩＫ）
    3. 调 MMD Tools 的 convert_to_mmd_model 转成 MMD 模型，再导出 .pmx

用法：
    m = MMDConverter("VRM_Rig")
    m.rename_to_mmd()          # 第 1 步
    m.add_mmd_root()           # 第 2 步
    m.convert_and_export(r"out/hero.pmx")
"""

from __future__ import annotations

import math
import os

import bpy
from mathutils import Vector

# VRM 骨名 → MMD 标准骨名（日文）
MMD_MAP = {
    "Hips": "下半身",
    "Spine": "上半身",
    "Chest": "上半身2",
    "UpperChest": "上半身3",          # MMD 标准只有 上半身/上半身2，3 是额外骨（不损失权重）
    "Neck": "首",
    "Head": "頭",
}
for vrm, mmd in (("Shoulder", "肩"), ("UpperArm", "腕"), ("LowerArm", "ひじ"), ("Hand", "手首")):
    MMD_MAP[f"{vrm}.L"] = f"左{mmd}"
    MMD_MAP[f"{vrm}.R"] = f"右{mmd}"
for vrm, mmd in (("UpperLeg", "足"), ("LowerLeg", "ひざ"), ("Foot", "足首"), ("Toes", "つま先")):
    MMD_MAP[f"{vrm}.L"] = f"左{mmd}"
    MMD_MAP[f"{vrm}.R"] = f"右{mmd}"

# 手指：VRM <finger><Seg>.<side> → MMD 左親指０/１/２、左人指１/２/３ …
FINGER_MMD = {
    "Thumb": ("親指", ["０", "１", "２"]),
    "Index": ("人指", ["１", "２", "３"]),
    "Middle": ("中指", ["１", "２", "３"]),
    "Ring": ("薬指", ["１", "２", "３"]),
    "Little": ("小指", ["１", "２", "３"]),
}
VRM_SEGS = {
    "Thumb": ["Metacarpal", "Proximal", "Distal"],
    "Index": ["Proximal", "Intermediate", "Distal"],
    "Middle": ["Proximal", "Intermediate", "Distal"],
    "Ring": ["Proximal", "Intermediate", "Distal"],
    "Little": ["Proximal", "Intermediate", "Distal"],
}
SIDE_JA = {"L": "左", "R": "右"}

for side in ("L", "R"):
    for finger, (ja, segs) in FINGER_MMD.items():
        for vrm_seg, ja_seg in zip(VRM_SEGS[finger], segs):
            MMD_MAP[f"{'left' if side == 'L' else 'right'}{finger}{vrm_seg}"] = \
                f"{SIDE_JA[side]}{ja}{ja_seg}"


def _ensure_standalone():
    """Cats 内嵌的旧版 mmd_tools 会抢注 mmd_tools.*（导出用 bone.layers，5.x 已移除）。

    脚本直接跑时也要先切回独立版，否则 export_pmx 会报参数不认 / bone.layers 不存在。
    """
    import sys

    import addon_utils
    if not any(k.startswith("cats-") for k in sys.modules):
        return False
    addon_utils.disable("cats-blender-plugin-master", default_set=False)
    addon_utils.disable("bl_ext.blender_org.mmd_tools", default_set=False)
    for k in [k for k in list(sys.modules) if "mmd_tools" in k]:
        del sys.modules[k]
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=True)
    return True


class MMDConverter:
    def __init__(self, armature_name="VRM_Rig"):
        self.arm = bpy.data.objects[armature_name]
        self.report = {}

    # ---------- 1. 改名（骨 + 顶点组成对改） ----------
    def rename_to_mmd(self):
        ren_bones, ren_groups = [], []
        for vrm, mmd in MMD_MAP.items():
            b = self.arm.data.bones.get(vrm)
            if b is None:
                continue
            b.name = mmd                      # 骨名
            ren_bones.append(f"{vrm}→{mmd}")
            for child in self.arm.children:   # 网格顶点组
                if child.type != 'MESH':
                    continue
                vg = child.vertex_groups.get(vrm)
                if vg is not None:
                    vg.name = mmd
                    ren_groups.append(f"{child.name}:{vrm}→{mmd}")
        self.report["renamed_bones"] = len(ren_bones)
        self.report["renamed_groups"] = len(ren_groups)
        return self.report

    # ---------- 2. MMD 根链 + 腿 IK ----------
    def add_mmd_root(self):
        bpy.context.view_layer.objects.active = self.arm
        bpy.ops.object.mode_set(mode='EDIT')
        eb = self.arm.data.edit_bones

        def new(name, head, tail, parent=None):
            b = eb.new(name)
            b.head = Vector(head)
            b.tail = Vector(tail)
            b.use_deform = False
            if parent and parent in eb:
                b.parent = eb[parent]
            return b

        lower = eb.get("下半身")
        upper = eb.get("上半身")
        center_head = lower.head.copy() if lower else Vector((0, 0, 0.9))
        made = []
        # 幂等：已经建过就不要再建（否则会多出 全ての親.002 这种重复骨）
        if "全ての親" not in eb:
            root = new("全ての親", (0, 0, 0), (0, 0, 0.15))
            made.append(root.name)
        if "センター" not in eb:
            center = new("センター", center_head, center_head + Vector((0, 0, 0.12)),
                         parent="全ての親")
            made.append(center.name)
        for name in ("下半身", "上半身"):
            b = eb.get(name)
            if b is not None and b.parent is None:
                b.parent = eb.get("センター")
                b.use_connect = False

        # 腿 IK：左足ＩＫ / 右足ＩＫ（脚是 IK 链 2），左つま先ＩＫ / 右つま先ＩＫ（脚首）
        for side, ja in (("L", "左"), ("R", "右")):
            foot = eb.get(f"{ja}足首")
            toe = eb.get(f"{ja}つま先")
            if foot is None:
                continue
            if f"{ja}足ＩＫ" not in eb:
                ik = new(f"{ja}足ＩＫ", foot.head.copy(), foot.head + Vector((0, 0.12, 0)),
                         parent="全ての親")
                made.append(ik.name)
            if toe is not None and f"{ja}つま先ＩＫ" not in eb:
                tik = new(f"{ja}つま先ＩＫ", toe.head.copy(), toe.head + Vector((0, 0.10, 0)),
                          parent=f"{ja}足ＩＫ")
                made.append(tik.name)
        bpy.ops.object.mode_set(mode='OBJECT')

        # IK 约束（MMD 的腿用 IK 控制；骨链 2 段 = 足 + ひざ）
        pose = self.arm.pose.bones
        for side, ja in (("L", "左"), ("R", "右")):
            knee = pose.get(f"{ja}ひざ")
            ik_name = f"{ja}足ＩＫ"
            if knee is None or ik_name not in pose:
                continue
            c = knee.constraints.new('IK')
            c.name = "MMD_leg_ik"
            c.target = self.arm
            c.subtarget = ik_name
            c.chain_count = 2
            ankle = pose.get(f"{ja}足首")
            tik_name = f"{ja}つま先ＩＫ"
            if ankle is not None and tik_name in pose:
                c2 = ankle.constraints.new('IK')
                c2.name = "MMD_toe_ik"
                c2.target = self.arm
                c2.subtarget = tik_name
                c2.chain_count = 1
        self.report["added_bones"] = made
        self.report["bones"] = len(self.arm.data.bones)
        return self.report

    # ---------- 3. 去掉控制器骨（PMX 里只要标准骨） ----------
    def strip_controls(self):
        bpy.context.view_layer.objects.active = self.arm
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for pb in self.arm.pose.bones:
            for c in list(pb.constraints):
                if c.name.startswith("RP_"):
                    pb.constraints.remove(c)
        bpy.ops.object.mode_set(mode='EDIT')
        n = 0
        for eb in list(self.arm.data.edit_bones):
            if eb.name.startswith(("CTRL_", "IK_")):
                self.arm.data.edit_bones.remove(eb)
                n += 1
        bpy.ops.object.mode_set(mode='OBJECT')
        self.report["removed_controls"] = n
        self.report["bones_after_strip"] = len(self.arm.data.bones)
        return n

    # ---------- 4. 转 MMD 模型 + 导出 PMX ----------
    def convert_and_export(self, pmx_path=""):
        """转成 MMD 模型结构；pmx_path 非空才导出 PMX，为空则只转骨。

        MMD Tools 的 convert_to_mmd_model 在 5.2 里会崩（pose.bone_groups 已移除），
        所以自己搭层级：ROOT 空物体 ← 骨架 ← 网格，这正是 MMD Tools 认的结构。
        """
        bpy.context.view_layer.objects.active = self.arm
        bpy.ops.object.mode_set(mode='OBJECT')
        root = next((o for o in bpy.data.objects
                     if getattr(o, "mmd_type", "NONE") == 'ROOT'), None)
        if root is None:
            bpy.ops.mmd_tools.create_mmd_model_root_object(name_j="hero", name_e="hero", scale=1.0)
            root = next(o for o in bpy.data.objects if getattr(o, "mmd_type", "NONE") == 'ROOT')
            auto_arm = next((o for o in bpy.data.objects
                             if o.type == 'ARMATURE' and o is not self.arm), None)
            if auto_arm:
                bpy.data.objects.remove(auto_arm, do_unlink=True)
        self.arm.parent = root
        self.report["root"] = root.name
        self.report["standalone"] = _ensure_standalone()

        if not pmx_path:                       # 只转骨：不导出
            self.report["export"] = ""
            return self.report
        d = os.path.dirname(pmx_path)
        if d:
            os.makedirs(d, exist_ok=True)
        bpy.ops.object.select_all(action='DESELECT')
        root.select_set(True)
        bpy.context.view_layer.objects.active = root
        try:
            bpy.ops.mmd_tools.export_pmx(
                filepath=pmx_path, scale=12.5, sort_materials=True, sort_vertices='NONE',
                fix_bone_order=True, ik_angle_limits='EXPORT_ALL',
                normal_handling='PRESERVE_ALL_NORMALS',
                copy_textures_mode='SKIP_EXISTING', log_level='INFO')
            self.report["export"] = os.path.exists(pmx_path)
            if os.path.exists(pmx_path):
                self.report["size_kb"] = round(os.path.getsize(pmx_path) / 1024, 1)
        except Exception as exc:
            self.report["export"] = f"{type(exc).__name__}: {exc}"
        return self.report


def run(pmx_path="", armature_name="VRM_Rig", strip_controls=True):
    conv = MMDConverter(armature_name)
    conv.rename_to_mmd()
    conv.add_mmd_root()
    if strip_controls:
        conv.strip_controls()
        conv.add_mmd_root()          # 删控制器时 IK 骨保留了，重新挂一遍 IK 约束
    conv.convert_and_export(pmx_path)
    return conv.report


if __name__ == "__main__":
    import json
    print("MMD_MODEL " + json.dumps(run("_build/out/mmd/hero.pmx"), ensure_ascii=False))
