# -*- coding: utf-8 -*-
"""ops/face_rig.py —— 表情：按几何区域生成形态键 + 自定义属性驱动。

生成 4 个形态键（区域由头部包围盒推断，不依赖特定命名）：
    rp_blink_L / rp_blink_R  眨眼（眼周上下压）
    rp_mouth_open            张嘴（口部区域下移）
    rp_smile                 微笑（嘴角上扬外扩）

驱动：网格（或骨架）上的自定义属性 rp_blink / rp_mouth / rp_smile 控制对应键值，
在 Blender 里 K 这几个属性就能做表情动画，也能被引擎当作 shape key 动画导出。
"""
import bpy
from mathutils import Vector

from .base import store

KEY_BLINK_L = "rp_blink_L"
KEY_BLINK_R = "rp_blink_R"
KEY_MOUTH = "rp_mouth_open"
KEY_SMILE = "rp_smile"


def _head_region(mesh):
    co = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    zs = [c.z for c in co]
    z0, z1 = min(zs), max(zs)
    H = z1 - z0
    hz = z0 + 0.86 * H                     # 头部起点
    head = [(i, c) for i, c in enumerate(co) if c.z >= hz]
    if not head:
        return None
    return {"z0": z0, "z1": z1, "H": H, "hz": hz, "head": head}


def _ensure_basis(mesh):
    if mesh.data.shape_keys is None:
        mesh.shape_key_add(name="Basis", from_mix=False)
    return mesh.data.shape_keys.key_blocks["Basis"]


def _add_key(mesh, name, offsets):
    """按 {顶点索引: 位移} 建形态键。"""
    if name in mesh.data.shape_keys.key_blocks:
        kb = mesh.data.shape_keys.key_blocks[name]
    else:
        kb = mesh.shape_key_add(name=name, from_mix=False)
    for i, d in offsets.items():
        kb.data[i].co = mesh.data.vertices[i].co + d
    kb.slider_min, kb.slider_max = 0.0, 1.0
    return kb


def build_face_keys(mesh_name=None, blink_strength=0.012, mouth_drop=0.02, smile_lift=0.008):
    mesh = bpy.data.objects.get(mesh_name) if mesh_name else bpy.context.view_layer.objects.active
    if mesh is None or mesh.type != 'MESH':
        return {"ok": False, "error": "没选中网格"}
    reg = _head_region(mesh)
    if reg is None:
        return {"ok": False, "error": "找不到头部区域（模型太矮或不在世界原点附近）"}
    _ensure_basis(mesh)

    H, hz, head = reg["H"], reg["hz"], reg["head"]
    xs = [c.x for _i, c in head]
    cx = (min(xs) + max(xs)) * 0.5
    eye_z = hz + 0.055 * H                  # 眼睛大致高度
    mouth_z = hz + 0.02 * H

    blink = {"L": {}, "R": {}}
    mouth, smile = {}, {}
    for i, c in head:
        side = "L" if c.x >= cx else "R"
        # 眼周：眼睛高度上下 ±3% 身高、离中线 3%~9% 身高
        dx = abs(c.x - cx)
        if abs(c.z - eye_z) < 0.03 * H and 0.02 * H < dx < 0.10 * H:
            k = max(0.0, 1.0 - abs(c.z - eye_z) / (0.03 * H))
            blink[side][i] = Vector((0, 0, -blink_strength * k))
        # 口部：嘴高度 ±2.5%、中线 ±4%
        if abs(c.z - mouth_z) < 0.025 * H and dx < 0.045 * H:
            k = max(0.0, 1.0 - dx / (0.045 * H))
            mouth[i] = Vector((0, 0, -mouth_drop * k))
        # 嘴角：嘴高度附近、离中线 2.5%~5%
        if abs(c.z - mouth_z) < 0.03 * H and 0.02 * H < dx < 0.06 * H:
            smile[i] = Vector((0.004 * (1 if c.x >= cx else -1), 0,
                               smile_lift * (1 if c.x >= cx else 0.6)))

    made = []
    if blink["L"]:
        _add_key(mesh, KEY_BLINK_L, blink["L"]); made.append(KEY_BLINK_L)
    if blink["R"]:
        _add_key(mesh, KEY_BLINK_R, blink["R"]); made.append(KEY_BLINK_R)
    if mouth:
        _add_key(mesh, KEY_MOUTH, mouth); made.append(KEY_MOUTH)
    if smile:
        _add_key(mesh, KEY_SMILE, smile); made.append(KEY_SMILE)
    if not made:
        return {"ok": False, "error": "没找到眼/口区域顶点",
                "hint": "确认网格是按人体比例生成的（头在 z 顶部 14%）"}

    # 不再用 driver：Blender 默认 use_scripts_auto_execute=False，driver 不生效
    _init_props(mesh)
    drivers = 0
    return {"ok": True, "mesh": mesh.name, "keys": made, "drivers": drivers,
            "verts": {"eye": len(blink["L"]) + len(blink["R"]),
                      "mouth": len(mouth), "smile": len(smile)},
            "summary": f"{mesh.name}：生成 {len(made)} 个表情键，{drivers} 个驱动"}


def _init_props(mesh):
    for prop in ("rp_blink", "rp_mouth", "rp_smile"):
        if prop not in mesh.keys():
            mesh[prop] = 0.0
    return 3


def set_face(mesh, blink=0.0, mouth=0.0, smile=0.0, keyframe=False):
    """直接写形态键值（不依赖 driver）。"""
    sk = mesh.data.shape_keys
    if sk is None:
        return {"ok": False, "error": "没有形态键"}
    kv = {KEY_BLINK_L: blink, KEY_BLINK_R: blink, KEY_MOUTH: mouth, KEY_SMILE: smile}
    n = 0
    for name, v in kv.items():
        kb = sk.key_blocks.get(name)
        if kb is None:
            continue
        kb.value = max(0.0, min(1.0, float(v)))
        kb.keyframe_insert("value", frame=bpy.context.scene.frame_current) if keyframe else None
        n += 1
    mesh["rp_blink"] = blink
    mesh["rp_mouth"] = mouth
    mesh["rp_smile"] = smile
    if keyframe:
        for prop in ("rp_blink", "rp_mouth", "rp_smile"):
            mesh.keyframe_insert(f'["{prop}"]', frame=bpy.context.scene.frame_current)
    return {"ok": True, "mesh": mesh.name, "keys": n, "keyframed": bool(keyframe)}


def _add_drivers(mesh):
    n = 0
    props = {"rp_blink": (KEY_BLINK_L, KEY_BLINK_R), "rp_mouth": (KEY_MOUTH,),
             "rp_smile": (KEY_SMILE,)}
    for prop, keys in props.items():
        if prop not in mesh.keys():
            mesh[prop] = 0.0
        for kname in keys:
            kb = mesh.data.shape_keys.key_blocks.get(kname)
            if kb is None:
                continue
            kb.driver_remove("value")
            fc = kb.driver_add("value")
            drv = fc.driver
            drv.type = 'AVERAGE'
            for v in list(drv.variables):
                drv.variables.remove(v)
            var = drv.variables.new()
            var.name = prop
            var.type = 'SINGLE_PROP'
            var.targets[0].id_type = 'OBJECT'
            var.targets[0].id = mesh
            var.targets[0].data_path = f'["{prop}"]'
            n += 1
    return n


class RP_OT_face_keys(bpy.types.Operator):
    bl_idname = "rp.face_keys"
    bl_label = "建表情键"
    bl_description = "按头部区域生成 眨眼/张嘴/微笑 形态键，并接到 rp_blink / rp_mouth / rp_smile 驱动"
    bl_options = {'REGISTER', 'UNDO'}

    mesh_name: bpy.props.StringProperty(name="网格", default="")
    blink_strength: bpy.props.FloatProperty(name="眨眼幅度(m)", default=0.012, precision=4)
    mouth_drop: bpy.props.FloatProperty(name="张嘴幅度(m)", default=0.02, precision=4)
    smile_lift: bpy.props.FloatProperty(name="微笑幅度(m)", default=0.008, precision=4)

    def execute(self, context):
        rep = build_face_keys(self.mesh_name or None, self.blink_strength,
                              self.mouth_drop, self.smile_lift)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


class RP_OT_face_pose(bpy.types.Operator):
    bl_idname = "rp.face_pose"
    bl_label = "表情姿态"
    bl_description = "直接设置 rp_blink / rp_mouth / rp_smile 三个属性并插帧"
    bl_options = {'REGISTER', 'UNDO'}

    blink: bpy.props.FloatProperty(name="眨眼", default=0.0, min=0.0, max=1.0)
    mouth: bpy.props.FloatProperty(name="张嘴", default=0.0, min=0.0, max=1.0)
    smile: bpy.props.FloatProperty(name="微笑", default=0.0, min=0.0, max=1.0)
    keyframe: bpy.props.BoolProperty(name="插帧", default=False)

    def execute(self, context):
        mesh = context.view_layer.objects.active
        if mesh is None or mesh.type != 'MESH' or mesh.data.shape_keys is None:
            rep = {"ok": False, "error": "没选中带表情键的网格",
                   "hint": "先点「建表情键」"}
            store(rep); self.report({'ERROR'}, rep["error"]); return {'CANCELLED'}
        set_face(mesh, self.blink, self.mouth, self.smile, self.keyframe)
        rep = {"ok": True, "mesh": mesh.name,
               "blink": self.blink, "mouth": self.mouth, "smile": self.smile,
               "summary": f"{mesh.name}：眨眼 {self.blink:.2f} / 张嘴 {self.mouth:.2f} / 微笑 {self.smile:.2f}"}
        store(rep)
        self.report({'INFO'}, rep["summary"])
        return {'FINISHED'}


CLASSES = (RP_OT_face_keys, RP_OT_face_pose)

def register_props():
    S = bpy.types.Scene
    S.rp_face_blink = bpy.props.FloatProperty(name="眨眼", default=0.0, min=0.0, max=1.0)
    S.rp_face_mouth = bpy.props.FloatProperty(name="张嘴", default=0.0, min=0.0, max=1.0)
    S.rp_face_smile = bpy.props.FloatProperty(name="微笑", default=0.0, min=0.0, max=1.0)


def unregister_props():
    for n in ("rp_face_blink", "rp_face_mouth", "rp_face_smile"):
        if hasattr(bpy.types.Scene, n):
            delattr(bpy.types.Scene, n)
