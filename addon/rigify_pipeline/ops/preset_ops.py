# -*- coding: utf-8 -*-
"""ops/preset_ops.py —— 体型 / 捏脸整套预设的存、读、删。

预设存成 JSON，放在 Blender 的用户配置目录：

    %APPDATA%\\Blender Foundation\\Blender\\5.2\\config\\rigify_pipeline_presets\\<名字>.json

内容 = 全部滑条（身体 51 + 面部 47）+ 表型宏参数（性别/肌肉/体重/身高/年龄/人种/胸部），
所以读一次就能把整个角色外形还原。
"""

import json
import pathlib

import bpy
from mathutils import Vector

from .base import store
from . import phenotype_catalog as CAT

MACRO = ("gender", "muscle", "weight", "height", "age", "race", "cupsize")


def preset_dir():
    d = pathlib.Path(bpy.utils.user_resource('CONFIG', path='rigify_pipeline_presets', create=True))
    return d


def list_presets():
    return sorted(p.stem for p in preset_dir().glob("*.json"))


def snapshot(scene):
    data = {"_format": "rigify_pipeline/preset", "_version": 1}
    for key in MACRO:
        prop = "rp_model_" + key
        if hasattr(scene, prop):
            data[key] = getattr(scene, prop)
    for e in CAT.all_entries():
        prop = "rp_model_" + e["key"]
        if hasattr(scene, prop):
            data[e["key"]] = round(getattr(scene, prop), 4)
    return data


def bulge_state(scene=None):
    """收集手柄位置 + 膨胀修改器参数（存预设用）。"""
    handles = {}
    for ob in bpy.data.objects:
        if ob.type == 'EMPTY' and ob.name.startswith("RP_Bulge_center"):
            handles[ob.name] = [round(v, 4) for v in ob.location]
    mods = []
    for ob in (scene or bpy.context.scene).objects:
        if ob.type != 'MESH':
            continue
        for m in ob.modifiers:
            if m.type == 'DISPLACE' and "_band" in m.name and m.name.startswith("RP_Bulge_"):
                from . import shape_mod as _SM
                meta = _SM._registry()
                info = meta.get(m.name) or {}
                mods.append({"mesh": ob.name, "name": m.name,
                             "region": str(info.get("region", "legs")),
                             "side": str(info.get("side", "both")),
                             "amount": round(float(info.get("amount", 0.0)), 4),
                             "band": round(float(info.get("band", 0.15)), 4),
                             "strength": round(float(m.strength), 4)})
    return {"handles": handles, "modifiers": mods}


def restore_bulge(state, scene=None):
    """按预设里的手柄位置重建手柄，并按存下的强度重建修改器。"""
    if not state:
        return {"handles": 0, "modifiers": 0}
    from . import shape_mod as SM
    for name, loc in (state.get("handles") or {}).items():
        side = "both"
        if name.endswith("_L"):
            side = "L"
        elif name.endswith("_R"):
            side = "R"
        mesh = None
        for ob in (scene or bpy.context.scene).objects:
            if ob.type == 'MESH':
                mesh = ob
                break
        if mesh is None:
            continue
        ob = SM.center_object(mesh, create=True, side=side)
        if ob is not None:
            ob.location = loc
    n_mod = 0
    for item in (state.get("modifiers") or []):
        mesh = bpy.data.objects.get(item.get("mesh", ""))
        if mesh is None or mesh.type != 'MESH':
            continue
        rep = SM.add_bulge(mesh.name, item.get("region", "legs"), "full",
                           item.get("amount", 0.0), 0.0, 0,
                           use_center=True, band=item.get("band", 0.15),
                           side=item.get("side", "both"))
        if rep.get("ok"):
            n_mod += 1
    return {"handles": len(state.get("handles") or {}), "modifiers": n_mod}


def save_preset(name, scene=None):
    scene = scene or bpy.context.scene
    name = (name or "").strip()
    if not name:
        return {"ok": False, "error": "预设名不能为空"}
    data = snapshot(scene)
    try:
        data["_bulge"] = bulge_state(scene)
    except Exception:
        data["_bulge"] = {"handles": {}, "modifiers": []}
    path = preset_dir() / f"{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    thumb = render_thumb(name)
    bulge = data.get("_bulge") or {}
    return {"ok": True, "name": name, "path": str(path), "keys": len(data) - 3,
            "handles": len(bulge.get("handles") or {}),
            "bulge": len(bulge.get("modifiers") or []),
            "thumb": str(thumb) if thumb else None}


def load_preset(name, scene=None):
    scene = scene or bpy.context.scene
    path = preset_dir() / f"{name}.json"
    if not path.exists():
        return {"ok": False, "error": f"找不到预设 {name}"}
    data = json.loads(path.read_text(encoding="utf-8"))
    applied, skipped = 0, []
    for key, value in data.items():
        if key.startswith("_"):
            continue
        prop = "rp_model_" + key
        if not hasattr(scene, prop):
            skipped.append(key)
            continue
        try:
            if isinstance(value, str):          # 性别 / 人种是枚举
                setattr(scene, prop, value)
            else:
                setattr(scene, prop, max(0.0, min(1.0, float(value))))
            applied += 1
        except Exception:
            skipped.append(key)
    bulge_info = {"handles": 0, "modifiers": 0}
    try:
        bulge_info = restore_bulge(data.get("_bulge"), scene)
    except Exception:
        pass
    return {"ok": True, "name": name, "applied": applied, "skipped": skipped[:8],
            "keys": len(data) - 3, **bulge_info}


def delete_preset(name):
    path = preset_dir() / f"{name}.json"
    if not path.exists():
        return {"ok": False, "error": f"找不到预设 {name}"}
    path.unlink()
    return {"ok": True, "name": name}


# ---------------------------------------------------------------- 缩略图
def thumb_path(name):
    return preset_dir() / f"{name}.png"


def _thumbnail_camera(mesh):
    """在网格正前方放一个临时相机，返回 (相机对象, 需要恢复的设置 dict)。"""
    scene = bpy.context.scene
    mw = mesh.matrix_world
    coords = [mw @ Vector(c) for c in mesh.bound_box]
    cx = sum(c.x for c in coords) / 8
    cy = sum(c.y for c in coords) / 8
    cz = sum(c.z for c in coords) / 8
    height = max(c.z for c in coords) - min(c.z for c in coords)
    dist = max(0.8, height * 1.95)
    cam_data = bpy.data.cameras.new("_rp_thumb")
    cam_data.lens = 50
    cam = bpy.data.objects.new("_rp_thumb_cam", cam_data)
    scene.collection.objects.link(cam)
    cam.location = (cx, cy - dist, cz)
    cam.rotation_euler = (1.5708, 0.0, 0.0)          # 朝 +Y 看
    return cam


def render_thumb(name, mesh=None, size=256):
    """给预设渲染一张缩略图（成功返回路径，失败返回 None）。"""
    import math  # noqa: F401

    scene = bpy.context.scene
    mesh = mesh or next((o for o in scene.objects if o.type == 'MESH'), None)
    if mesh is None:
        return None
    cam = _thumbnail_camera(mesh)
    old = {
        "camera": scene.camera,
        "engine": scene.render.engine,
        "x": scene.render.resolution_x,
        "y": scene.render.resolution_y,
        "path": scene.render.filepath,
        "pct": scene.render.resolution_percentage,
        "film": scene.render.film_transparent,
    }
    light = None
    if not any(o.type == 'LIGHT' for o in scene.objects):
        ld = bpy.data.lights.new("_rp_thumb_l", 'SUN')
        ld.energy = 3.0
        light = bpy.data.objects.new("_rp_thumb_l", ld)
        scene.collection.objects.link(light)
        light.rotation_euler = (0.9, 0.2, 0.5)

    out = thumb_path(name)
    try:
        for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES"):
            try:
                scene.render.engine = engine
                break
            except TypeError:
                continue
        if scene.render.engine == 'CYCLES':
            scene.cycles.samples = 8
        scene.render.resolution_x = scene.render.resolution_y = size
        scene.render.resolution_percentage = 100
        scene.render.film_transparent = True
        scene.render.filepath = str(out)
        scene.camera = cam
        bpy.ops.render.render(write_still=True)
        return out if out.exists() else None
    except Exception as exc:
        print("[preset] 缩略图渲染失败:", type(exc).__name__, exc)
        return None
    finally:
        scene.camera = old["camera"]
        try:
            scene.render.engine = old["engine"]
        except Exception:
            pass
        scene.render.resolution_x = old["x"]
        scene.render.resolution_y = old["y"]
        scene.render.resolution_percentage = old["pct"]
        scene.render.film_transparent = old["film"]
        scene.render.filepath = old["path"]
        for o in (cam, light):
            if o is not None:
                bpy.data.objects.remove(o, do_unlink=True)


def thumb_image(name):
    """把预设缩略图当 Image 数据块返回（面板里 template_preview 用）。"""
    p = thumb_path(name)
    if not p.exists():
        return None
    img = bpy.data.images.get(p.name) or bpy.data.images.load(str(p), check_existing=True)
    try:
        img.preview_ensure()
    except Exception:
        pass
    return img


def _items(self, context):
    """枚举标识必须是 ASCII（中文标识会被 Blender 吃掉），所以用 __p0/__p1 指代。"""
    names = list_presets()
    if not names:
        return [("__none__", "（还没有预设）", "")]
    return [(f"__p{i}", n, "") for i, n in enumerate(names)]


def _resolve(identifier):
    """__p3 → 第 4 个预设的真实名字。"""
    if not identifier or identifier == "__none__":
        return None
    if identifier.startswith("__p"):
        try:
            idx = int(identifier[3:])
        except ValueError:
            return None
        names = list_presets()
        return names[idx] if 0 <= idx < len(names) else None
    return identifier


class RP_OT_preset_save(bpy.types.Operator):
    bl_idname = "rp.preset_save"
    bl_label = "保存体型预设"
    bl_description = "把当前所有体型 / 捏脸滑条存成一个 JSON 预设"
    bl_options = {'REGISTER'}

    name: bpy.props.StringProperty(name="预设名", default="")

    def execute(self, context):
        name = self.name or getattr(context.scene, "rp_preset_name", "")
        rep = save_preset(name, context.scene)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "保存失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"已保存预设 {rep['name']}（{rep['keys']} 项）")
        return {'FINISHED'}


class RP_OT_preset_load(bpy.types.Operator):
    bl_idname = "rp.preset_load"
    bl_label = "载入体型预设"
    bl_description = "把预设里的所有滑条写回当前场景"
    bl_options = {'REGISTER', 'UNDO'}

    name: bpy.props.EnumProperty(name="预设", items=_items)

    def execute(self, context):
        name = _resolve(self.name)
        if not name:
            self.report({'ERROR'}, "还没有任何预设")
            return {'CANCELLED'}
        rep = load_preset(name, context.scene)
        store(rep)
        if not rep.get("ok"):
            self.report({'ERROR'}, rep.get("error", "载入失败"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"已载入 {rep['name']}（{rep['applied']} 项）")
        return {'FINISHED'}


class RP_OT_preset_delete(bpy.types.Operator):
    bl_idname = "rp.preset_delete"
    bl_label = "删除体型预设"
    bl_description = "删掉磁盘上的这个预设文件"
    bl_options = {'REGISTER'}

    name: bpy.props.EnumProperty(name="预设", items=_items)

    def execute(self, context):
        name = _resolve(self.name)
        if not name:
            return {'CANCELLED'}
        rep = delete_preset(name)
        store(rep)
        self.report({'INFO'} if rep.get("ok") else {'ERROR'},
                    rep.get("error") or f"已删除 {rep['name']}")
        return {'FINISHED'} if rep.get("ok") else {'CANCELLED'}


def register_props():
    bpy.types.Scene.rp_preset_name = bpy.props.StringProperty(
        name="预设名", default="", description="保存时用的名字")


def unregister_props():
    if hasattr(bpy.types.Scene, "rp_preset_name"):
        del bpy.types.Scene.rp_preset_name


CLASSES = (RP_OT_preset_save, RP_OT_preset_load, RP_OT_preset_delete)
