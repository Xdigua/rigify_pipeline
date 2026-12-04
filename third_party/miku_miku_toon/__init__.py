bl_info = {
    "name": "MikuMikuToon",
    "author": "BVan / DEEPSEEK",
    "version": (4, 3, 4),
    "blender": (3, 6, 0),
    "location": "3D View > N Panel > MMT",
    "description": "Toon shading for MMD / FBX models: reads the native materials, one-click apply, outline, eye shadow, glow.",
    "category": "Material",
    "support": "COMMUNITY",
}

import json
import os
import time
import traceback

import bpy
import io

from . import mmt_compat
from . import mmt_cycles
from . import mmt_damage
from . import mmt_detail
from . import mmt_edge
from . import mmt_face_normal
from . import mmt_glow, mmt_glowsrc
from . import mmt_expression
from . import mmt_i18n
from . import mmt_integrity
from . import mmt_materials
from . import mmt_names
from . import mmt_outline
from . import mmt_progress
from . import mmt_seethrough
from . import mmt_watermark
from . import mmt_shading
from . import mmt_util


_VERSION = ".".join(str(part) for part in bl_info["version"])


LEGACY_CREDIT = "渲染 MikuMikuToon - BVan"
SUPPORT_URL = "https://ifdian.net/a/bvan01"


INTEGRITY = mmt_integrity.verify()


def report_integrity(report):
    if report["state"] == mmt_integrity.STATE_OK:
        print("[MikuMikuToon] integrity check passed: %s" % report["reason"])
        return
    bar = "=" * 70
    print(bar)
    print("[MikuMikuToon] [!] integrity check FAILED: %s" % report["state"])
    print("[MikuMikuToon]     reason: %s" % report["reason"])
    print("[MikuMikuToon]     when the check fails **the image gets damaged** (pixelated + crushed colour): this is the only setting, it cannot be relaxed.")
    print("[MikuMikuToon]     an official zip always ships %s; this copy is missing it or it does not match."
          % mmt_integrity.MANIFEST_REL)
    print("[MikuMikuToon]     changed the code yourself and want normal renders back: run tools/install_mmt_toon.py again, or repackage with tools/package_mmt_toon.py (both recompute the manifest).")
    print("[MikuMikuToon]     GPL v3 allows modification and redistribution; this only damages the image, it does not stop the render.")
    print(bar)


STAMP_TEXT = "MikuMikuToon - BVan"

#: 只留署名那一行，其余自动字段（文件名/日期/渲染时间/时间码/场景…）全部关掉。
STAMP_OFF_FIELDS = (
    "use_stamp_date", "use_stamp_time", "use_stamp_render_time", "use_stamp_frame",
    "use_stamp_frame_range", "use_stamp_memory", "use_stamp_hostname", "use_stamp_camera",
    "use_stamp_lens", "use_stamp_scene", "use_stamp_marker", "use_stamp_filename",
    "use_stamp_sequencer_strip", "use_stamp_labels",
)


#: 正常态水印：白字 18 号、固定 85% 透明、无底框（2.1 的样子）
CREDIT_ALPHA = 0.15
CREDIT_MODIFIED_TEXT = "未授权修改版 / UNAUTHORIZED MODIFIED COPY"
CREDIT_UNVERIFIED_TEXT = "未验证副本 / UNVERIFIED COPY"


def credit_note(report):
    """根据完整性状态选水印文字：正常用署名，异常用警告字样。"""
    state = (report or {}).get("state")
    if state == mmt_integrity.STATE_MODIFIED:
        return CREDIT_MODIFIED_TEXT
    if state and state != mmt_integrity.STATE_OK:
        return CREDIT_UNVERIFIED_TEXT
    return STAMP_TEXT


def credit_style(report):
    """2.1 的配色：正常白字 18 号 85% 透；异常红字 24 号不透明 + 黑底。"""
    state = (report or {}).get("state")
    if not state or state == mmt_integrity.STATE_OK:
        return {"stamp_font_size": 18,
                "stamp_foreground": (1.0, 1.0, 1.0, CREDIT_ALPHA),
                "stamp_background": (0.0, 0.0, 0.0, 0.0)}
    return {"stamp_font_size": 24,
            "stamp_foreground": (1.0, 0.30, 0.24, 1.0),
            "stamp_background": (0.0, 0.0, 0.0, 0.62)}


#: scene property holding the snapshot of the render stamp settings we overwrite,
#: so turning the toon off can put the artist's own stamp back untouched.
CREDIT_ARMED = "mmt_credit_armed"
CREDIT_SAVED = "mmt_credit_saved"

CREDIT_OWN_TEXT = (STAMP_TEXT, CREDIT_MODIFIED_TEXT, CREDIT_UNVERIFIED_TEXT)


def toon_active(scene):
    """Toon shading on: either the EEVEE shadow toon or the Cycles toon toggle."""
    if scene is None:
        return False
    return bool(getattr(scene, "mmt_shadow_toon", False)) or bool(getattr(scene, "mmt_cycles_toon", False))


def _credit_snapshot(render):
    saved = {}
    for name in ("use_stamp", "use_stamp_note", "stamp_note_text", "stamp_font_size"):
        if _has(render, name):
            saved[name] = getattr(render, name, None)
    for name in ("stamp_foreground", "stamp_background"):
        if _has(render, name):
            try:
                saved[name] = [float(part) for part in getattr(render, name)]
            except Exception:
                pass
    for name in STAMP_OFF_FIELDS:
        if _has(render, name):
            saved[name] = bool(getattr(render, name, False))
    return saved


def _credit_arm(target, render):
    """Remember what the scene looked like before the first stamp write."""
    if target.get(CREDIT_ARMED):
        return
    try:
        target[CREDIT_SAVED] = json.dumps(_credit_snapshot(render))
        target[CREDIT_ARMED] = True
    except Exception as error:
        print("[MikuMikuToon] credit snapshot skipped: %s" % error)


def _credit_value_is(render, name, value):
    current = getattr(render, name, None)
    if isinstance(value, (list, tuple)):
        try:
            here = [float(part) for part in current]
            want = [float(part) for part in value]
        except Exception:
            return False
        if len(here) != len(want):
            return False
        # colour sockets round-trip through float32, so compare with a tolerance
        return all(abs(a - b) <= 1e-4 for a, b in zip(here, want))
    if isinstance(value, float):
        try:
            return abs(float(current) - value) <= 1e-4
        except Exception:
            return current == value
    return current == value


def disarm_credit_stamp(target):
    """Take our stamp back out: the artist asked for a render without toon shading."""
    render = getattr(target, "render", None)
    if render is None:
        return False
    if not target.get(CREDIT_ARMED):
        # a file stamped by an older build has no snapshot to restore: just take our
        # own text back out so the render stops carrying the watermark.
        if getattr(render, "stamp_note_text", "") not in CREDIT_OWN_TEXT:
            return False
        changed = False
        if _has(render, "stamp_note_text") and getattr(render, "stamp_note_text", ""):
            changed = _set(render, "stamp_note_text", "") or changed
        if _has(render, "use_stamp_note") and getattr(render, "use_stamp_note", False):
            changed = _set(render, "use_stamp_note", False) or changed
        if getattr(render, "use_stamp", False):
            changed = _set(render, "use_stamp", False) or changed
        return changed
    saved = {}
    raw = target.get(CREDIT_SAVED)
    if isinstance(raw, str) and raw:
        try:
            saved = json.loads(raw) or {}
        except Exception:
            saved = {}
        if not isinstance(saved, dict):
            saved = {}
    changed = False
    for name in ("use_stamp", "use_stamp_note", "stamp_note_text", "stamp_font_size"):
        if not _has(render, name):
            continue
        want = saved.get(name, "" if name == "stamp_note_text" else False)
        if name == "stamp_note_text" and want in CREDIT_OWN_TEXT:
            want = ""
        if not _credit_value_is(render, name, want):
            changed = _set(render, name, want) or changed
    for name in ("stamp_foreground", "stamp_background"):
        want = saved.get(name)
        if want and _has(render, name) and not _credit_value_is(render, name, want):
            changed = _set(render, name, tuple(want)) or changed
    for name in STAMP_OFF_FIELDS:
        want = saved.get(name)
        if want and _has(render, name) and not getattr(render, name, False):
            _set(render, name, True)
    try:
        del target[CREDIT_ARMED]
        del target[CREDIT_SAVED]
    except Exception:
        pass
    return changed


def apply_credit_stamp(target, report=None):
    """把署名烧进画面——只在卡渲（Shadow Toon / Cycles Toon）打开时才有水印。"""
    render = getattr(target, "render", None)
    if render is None:
        return False
    if not toon_active(target):
        return disarm_credit_stamp(target)
    _credit_arm(target, render)
    changed = False
    note = credit_note(report)
    if _has(render, "stamp_note_text") and getattr(render, "stamp_note_text", "") != note:
        changed = _set(render, "stamp_note_text", note) or changed
    if _has(render, "use_stamp_note") and not getattr(render, "use_stamp_note", False):
        changed = _set(render, "use_stamp_note", True) or changed
    if not getattr(render, "use_stamp", False):
        changed = _set(render, "use_stamp", True) or changed
    for name, value in credit_style(report).items():
        if _has(render, name) and not _credit_value_is(render, name, value):
            changed = _set(render, name, value) or changed
    for name in STAMP_OFF_FIELDS:
        if _has(render, name) and getattr(render, name, False):
            _set(render, name, False)
    return changed


def clear_legacy_credit(target):
    render = getattr(target, "render", None)
    if render is None:
        return False
    if getattr(render, "stamp_note_text", "") != LEGACY_CREDIT:
        return False
    render.stamp_note_text = ""
    if _has(render, "use_stamp_note"):
        render.use_stamp_note = False
    if getattr(render, "use_stamp", False):
        render.use_stamp = False
    return True


BLENDER_VERSION = mmt_compat.BLENDER_VERSION


def _has(obj, name):
    try:
        return hasattr(obj, name)
    except Exception:
        return False


def _set(obj, name, value):
    try:
        setattr(obj, name, value)
        return True
    except Exception as error:
        print("[MikuMikuToon] failed to write %s (skipped): %s" % (name, error))
        return False


def _scene_value(name, fallback=None):
    scene = getattr(bpy.context, "scene", None)
    if scene is None:
        return fallback
    if hasattr(scene, name):
        return getattr(scene, name)
    try:
        register_extra_props()
        register_scene_props()
    except Exception as error:
        print("[MikuMikuToon] failed to repair scene property %s: %s" % (name, error))
    if hasattr(scene, name):
        print("[MikuMikuToon] repaired the missing scene property %s" % (name,))
        return getattr(scene, name)
    return fallback


def register_extra_props():
    _register_prop(bpy.types.Scene, "mmt_material_props",
                   bpy.props.PointerProperty(type=mmt_names.MMTMaterialProperties),
                   _REGISTERED_PROPS)
    _register_prop(bpy.types.Scene, "mmt_mode", bpy.props.EnumProperty(
        name="Mode",
        items=[("REPLACE_MODEL", "Replace [Model] Materials", ""),
               ("REPLACE_SINGLE", "Replace a Single [Material]", "")],
        default="REPLACE_MODEL"), _REGISTERED_PROPS)


def _prop(layout, holder, name, **kwargs):
    if not _has(holder, name) and not (hasattr(holder, "get") and name in holder):
        return False
    try:
        layout.prop(holder, name, **kwargs)
        return True
    except Exception as error:
        print("[MikuMikuToon] failed to draw control %s (skipping this row): %s" % (name, error))
        return False


def _is_rigidbody_helper(obj):
    """Skip MMD physics proxy meshes when auto-discovering character meshes."""
    parent = getattr(obj, "parent", None)
    if parent is not None and str(getattr(parent, "name", "")).lower() == "rigidbodies":
        return True
    mesh = getattr(obj, "data", None)
    if mesh is None or len(getattr(mesh, "polygons", ())) < 60:
        return True
    if not any(getattr(slot, "material", None) is not None for slot in getattr(obj, "material_slots", ())):
        return True
    return False


def _face_sdf_targets(context):
    """Selected mesh objects; real character meshes in the scene when nothing is selected."""
    selected = [obj for obj in (getattr(context, "selected_objects", None) or ())
                if getattr(obj, "type", None) == "MESH"]
    if selected:
        return selected
    scene = getattr(context, "scene", None)
    meshes = [obj for obj in (getattr(scene, "objects", None) or ())
              if getattr(obj, "type", None) == "MESH"]
    characters = [obj for obj in meshes if not _is_rigidbody_helper(obj)]
    return characters or meshes


def _face_sdf_baked(context):
    """True when any target mesh already carries a face SDF bake (module may be absent)."""
    try:
        from . import mmt_face_sdf
    except Exception:
        return False
    for obj in _face_sdf_targets(context):
        try:
            if mmt_face_sdf.has_bake(obj):
                return True
        except Exception as error:
            print("[MikuMikuToon] face SDF state check failed on %s: %s" % (obj.name, error))
    return False


def _face_sdf_push_mask(context):
    """Face SDF drives the Shadow Mask: set it to 1.0 on the scene prop or the shading group."""
    pushed = False
    scene = getattr(context, "scene", None)
    if scene is not None and hasattr(scene, "mmt_shadow_mask"):
        try:
            scene.mmt_shadow_mask = 1.0
            pushed = True
        except Exception as error:
            print("[MikuMikuToon] scene mmt_shadow_mask: %s" % error)
    try:
        from . import mmt_shading
        group = bpy.data.node_groups.get(getattr(mmt_shading, "SHADING_GROUP", ""))
        if group is not None:
            mmt_shading.ensure_shadow_mask(group)
            pushed = True
    except Exception as error:
        print("[MikuMikuToon] shadow mask port: %s" % error)
    return pushed


class MIKUMIKUTOON_PT_panel(bpy.types.Panel):
    bl_label = "MikuMikuToon Toon"
    bl_idname = "MIKUMIKUTOON_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'MMT'
    bl_order = 0

    def draw(self, context):

        try:
            _panel_body(self, context)
        except Exception as error:
            import traceback
            print("[MikuMikuToon] panel draw error (caught, the panel stays visible): %s" % error)
            traceback.print_exc()
            try:
                self.layout.label(text="MikuMikuToon: panel draw error, see the console", icon="ERROR")
            except Exception:
                pass


def credit_lines(context=None):
    """借物表正文：中 / 英 / 日 三套，只写「请注明渲染：渲染：BVan」。"""
    return (
        "\u8bf7\u5728\u501f\u7269\u8868\u6ce8\u660e\u6e32\u67d3\uff08\u5fc5\u987b\uff09\n"
        "\u6e32\u67d3\uff1aBVan\n"
        "\n"
        "Please credit the render:\n"
        "Render: BVan\n"
        "\n"
        "\u30ec\u30f3\u30c0\u30ea\u30f3\u30b0\u306e\u30af\u30ec\u30b8\u30c3\u30c8\u3092\u660e\u8a18\u3057\u3066\u304f\u3060\u3055\u3044\uff1a\n"
        "\u30ec\u30f3\u30c0\u30ea\u30f3\u30b0\uff1aBVan\n"
    )


CREDIT_BLOCKS = (
    ("zh", "\u8bf7\u5728\u501f\u7269\u8868\u6ce8\u660e\u6e32\u67d3\uff08\u5fc5\u987b\uff09\n\u6e32\u67d3\uff1aBVan\n"),
    ("en", "Please credit the render:\nRender: BVan\n"),
    ("ja", "\u30ec\u30f3\u30c0\u30ea\u30f3\u30b0\u306e\u30af\u30ec\u30b8\u30c3\u30c8\u3092\u660e\u8a18\u3057\u3066\u304f\u3060\u3055\u3044\uff1a\n\u30ec\u30f3\u30c0\u30ea\u30f3\u30b0\uff1aBVan\n"),
)


def ui_language():
    """\u754c\u9762\u8bed\u8a00\u7801\uff1azh / ja / \u5176\u4ed6\u4e00\u5f8b\u5f53 en\u3002"""
    try:
        code = str(bpy.context.preferences.view.language or "en_US").lower()
    except Exception:
        return "en"
    if code.startswith("zh"):
        return "zh"
    if code.startswith("ja"):
        return "ja"
    return "en"


def credit_lines_localized(context=None):
    """\u5f39\u7a97\u7528\uff1a\u53ea\u663e\u793a\u5f53\u524d\u754c\u9762\u8bed\u8a00\u90a3\u4e00\u5957\u3002"""
    wanted = ui_language()
    for code, block in CREDIT_BLOCKS:
        if code == wanted:
            return block
    return CREDIT_BLOCKS[1][1]


def credit_path(scene):
    render = getattr(scene, "render", None)
    if render is None:
        return ""
    try:
        path = bpy.path.abspath(render.filepath or "")
    except Exception:
        return ""
    if not path:
        return ""
    if path.endswith(("/", "\\")) or getattr(render, "is_movie_format", False):
        path = os.path.dirname(path.rstrip("/\\"))
    else:
        path = os.path.dirname(path)
    if not path:
        return ""
    return os.path.join(path, "借物表.txt")


def _credit_fallback_dir():
    """Where the credit table goes when the scene has no output folder yet."""
    for name in ("DESKTOP", "DOCUMENTS"):
        try:
            path = bpy.utils.user_resource(name)
        except Exception:
            path = ""
        if path and os.path.isdir(path):
            return path
    home = os.path.expanduser("~")
    return home if os.path.isdir(home) else ""


def write_credit(context=None):
    """把借物表写到渲染输出目录旁边；内容没变就不重写。"""
    if context is None:
        context = bpy.context
    scene = getattr(context, "scene", None) or bpy.context.scene
    target = credit_path(scene)
    if not target:
        return ""
    payload = credit_lines(context)
    try:
        if os.path.isfile(target):
            with io.open(target, encoding="utf-8") as handle:
                if handle.read() == payload:
                    return target
        directory = os.path.dirname(target)
        if directory and not os.path.isdir(directory):
            return ""
        with io.open(target, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        print("[MikuMikuToon] credit table written: %s" % target)
        return target
    except Exception as error:
        print("[MikuMikuToon] failed to write the credit table: %s" % error)
        return ""


def _credit_ready_banner(layout, context):
    """\u6e32\u67d3\u5b8c\u6210\u540e\u4e00\u76f4\u4eae\u7740\u7684\u6a2a\u5e45\uff0c\u6bd4\u5f39\u7a97\u96be\u9519\u8fc7\u3002"""
    scene = getattr(context, "scene", None)
    if scene is None or not scene.get("mmt_credit_ready"):
        return
    box = layout.box()
    box.alert = True
    box.label(text='Render finished - credit "Render: BVan"', icon="INFO")
    row = box.row(align=True)
    row.operator("mikumikutoon.copy_credit_short", text='Copy "Render: BVan"', icon="COPYDOWN")
    row.operator("mikumikutoon.credit_done", text='Copied', icon="CHECKMARK")


def _credit_box(layout, context):
    try:
        box = layout.box()
        row = box.row(align=True)
        row.scale_y = 1.3
        row.operator("mikumikutoon.copy_credit", text='Copy "Render: BVan"', icon="COPYDOWN")
        row.operator("mikumikutoon.save_credit", text="Save .txt", icon="FILE_TEXT")
    except Exception as error:
        print("[MikuMikuToon] failed to draw the credit box (skipped): %s" % error)


class MIKUMIKUTOON_OT_copy_credit(bpy.types.Operator):
    bl_idname = "mikumikutoon.copy_credit"
    bl_label = 'Copy "Render: BVan"'
    bl_description = "copy the render credit line to the clipboard"
    bl_options = {"REGISTER"}

    def execute(self, context):
        text = credit_short()
        try:
            context.window_manager.clipboard = text
        except Exception as error:
            self.report({"ERROR"}, "cannot write the clipboard: %s" % error)
            return {"CANCELLED"}
        scene = getattr(context, "scene", None)
        if scene is not None:
            scene["mmt_credit_ready"] = False
        self.report({"INFO"}, "credit table copied")
        return {"FINISHED"}


class MIKUMIKUTOON_OT_save_credit(bpy.types.Operator):
    bl_idname = "mikumikutoon.save_credit"
    bl_label = "Save Credit File"
    bl_description = "write the credit table next to the render output"
    bl_options = {"REGISTER"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        render = context.scene.render
        original = render.filepath
        target = ""
        try:
            if not original or not os.path.isdir(os.path.dirname(bpy.path.abspath(original)) or ""):
                folder = _credit_fallback_dir()
                if folder:
                    render.filepath = os.path.join(folder, "\u501f\u7269\u8868.txt")
            target = write_credit(context)
        finally:
            render.filepath = original
        if not target:
            try:
                context.window_manager.clipboard = credit_lines(context)
                self.report({"INFO"}, "no output folder yet - credits copied to the clipboard instead")
            except Exception as error:
                self.report({"WARNING"}, "credit table skipped: %s" % error)
            return {"FINISHED"}
        self.report({"INFO"}, "credit table written: %s" % target)
        return {"FINISHED"}

def _sequencer_warning(layout, context):
    try:
        strips = mmt_compat.sequencer_strips(context.scene)
    except Exception as error:
        print("[MikuMikuToon] failed to check the sequencer: %s" % error)
        return False
    if not strips:
        return False
    try:
        box = layout.box()
        try:
            box.alert = True
        except Exception:
            pass
        box.label(text="Renders go through the Video Sequencer (%d strips): the compositor is skipped,"
                       % len(strips), icon="ERROR")
        box.label(text="so glow does not show up in renders.")
        row = box.row(align=True)
        row.scale_y = 1.3
        row.operator("mikumikutoon.sequencer_off", text="Turn Off Sequencer", icon="CHECKMARK")
    except Exception as error:
        print("[MikuMikuToon] failed to draw the sequencer warning (skipped): %s" % error)
        return False
    return True


_DAMAGE_HEAL_DONE = False


def _heal_stale_damage(scene):
    global _DAMAGE_HEAL_DONE
    if _DAMAGE_HEAL_DONE or scene is None:
        return
    _DAMAGE_HEAL_DONE = True
    try:
        node = mmt_damage.find_node(scene)
    except Exception as error:
        print("[MikuMikuToon] cannot look for a damage node: %s" % error)
        return
    if node is None:
        return
    try:
        report = mmt_integrity.verify()
    except Exception as error:
        print("[MikuMikuToon] cannot verify the add-on: %s" % error)
        return
    if mmt_damage.should_damage(report):
        return
    try:
        print("[MikuMikuToon] image damage: %s" % mmt_damage.enforce(scene, report))
    except Exception as error:
        print("[MikuMikuToon] failed to remove the stale damage node: %s" % error)




class MIKUMIKUTOON_PT_others(bpy.types.Panel):
    """\u72ec\u7acb\u9879\uff1a\u8d5e\u52a9\u3001\u501f\u7269\u8868\u3001\u66f4\u65b0\u68c0\u67e5\u3002"""
    bl_label = "\u5176\u5b83 / Others"
    bl_idname = "MIKUMIKUTOON_PT_others"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'MMT'
    bl_order = 1
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        try:
            _others_body(self, context)
        except Exception as error:
            import traceback
            print("[MikuMikuToon] others panel draw error (caught, the panel stays visible): %s" % error)
            traceback.print_exc()


def _others_body(self, context):
    layout = self.layout
    _outdated_banner(layout)
    _credit_ready_banner(layout, context)

    support = layout.box()
    support.label(text="❤ Support", icon="FUND")
    support.label(text="Your support is what keeps this add-on updated and maintained.")
    button = support.row(align=True)
    button.scale_y = 1.6
    button.operator("mikumikutoon.support_page", text="❤ Open Afdian \u00b7 Support", icon="FUND")

    _credit_box(layout, context)
    update_box(layout, context)


def _fold(layout, scene, prop, label, icon='NONE'):
    """Clickable fold bar: box + a triangle-icon prop row (no 4.x-only API).

    Returns the inner box while the flag is on, None when it is folded away,
    so `if box is not None:` is the whole draw guard.
    """
    box = layout.box()
    opened = bool(getattr(scene, prop, False))
    row = box.row(align=True)
    row.scale_y = 1.25
    _prop(row, scene, prop, text=label,
          icon="TRIA_DOWN" if opened else "TRIA_RIGHT", emboss=False)
    return box if opened else None


def _panel_body(self, context):
    layout = self.layout
    _outdated_banner(layout)
    _credit_ready_banner(layout, context)
    try:
        _heal_stale_damage(getattr(context, "scene", None))
    except Exception as error:
        print("[MikuMikuToon] stale damage check failed: %s" % error)

    _sequencer_warning(layout, context)
    scene = context.scene

    quick = layout.box()
    quick.label(text="1. One click", icon='SHADERFX')
    button = quick.row()
    button.scale_y = 2.2
    button.operator("mikumikutoon.start_all", text="One-Click Toon", icon="PLAY")
    quick.label(text="select the model, press this once", icon="INFO")
    button = quick.row()
    button.scale_y = 1.4
    button.operator("mikumikutoon.restore_model",
                    text="Restore Original Model", icon="LOOP_BACK")
    quick.label(text="back to the raw model", icon="INFO")

    # first screen = one-click, restore, and the master switches only
    core = quick.box()
    core.label(text="Core switches", icon='PREFERENCES')
    _prop(core.row(align=True), scene, "mmt_auto_exposure",
          text="keep highlights from clipping")
    _prop(core.row(align=True), scene, "mmt_shadow_toon",
          text="Shadow Toon (EEVEE shadows)")
    _prop(core.row(align=True), scene, "mmt_cycles_toon", text="Cycles Toon")
    core.operator("mikumikutoon.cycles_overlap", text="Fix Cycles Overlaps",
                  icon='MOD_SOLIDIFY')
    if not bool(getattr(scene, "mmt_shadow_toon", False)):
        core.operator("mikumikutoon.bake_face_sdf",
                      text=mmt_i18n.text_of("Auto Bake & Use Face SDF"),
                      icon="MOD_REMESH")

    # the shadow rows stay out of the way until the master switch is on
    if bool(getattr(scene, "mmt_shadow_toon", False)):
        shadow = quick.box()
        shadow.label(text="Shadow Toon (EEVEE lights and shadows)", icon='LIGHT_SUN')
        _prop(shadow.row(align=True), scene, "mmt_shadow_color", text="Shadow Color")
        _prop(shadow.row(align=True), scene, "mmt_shadow_lit", text="Shadow Lit Color")
        _prop(shadow.row(align=True), scene, "mmt_shadow_threshold", text="Shadow Threshold")
        _prop(shadow.row(align=True), scene, "mmt_shadow_softness", text="Shadow Softness")
        _prop(shadow.row(align=True), scene, "mmt_shadow_sss", text="Shadow SSS (warm band)")
        _prop(shadow.row(align=True), scene, "mmt_shadow_face", text="Shadow on Face")
        sdf = shadow.row(align=True)
        sdf.operator("mikumikutoon.bake_face_sdf",
                     text=mmt_i18n.text_of("Auto Bake & Use Face SDF"),
                     icon="MOD_REMESH")
        if _face_sdf_baked(context):
            shadow.label(text=mmt_i18n.text_of(
                "baked - the toon shadow now follows the SDF mask"), icon='CHECKMARK')

    common = layout.box()
    common.label(text="2. Common", icon='PREFERENCES')

    eyes = _fold(common, scene, "mmt_ui_eye_open", "Eye-through Settings", 'HIDE_OFF')
    if eyes is not None:
        try:
            mmt_seethrough.draw_controls(eyes, context)
        except Exception as error:
            eyes.label(text="could not draw the eye-through controls: %s" % error, icon='ERROR')

    glow = _fold(common, scene, "mmt_ui_glow_open", "Glow Settings", 'LIGHT')
    if glow is not None:
        try:
            mmt_glow.draw_controls(glow, context)
        except Exception as error:
            glow.label(text="could not draw the glow controls: %s" % error, icon='ERROR')

    edge = _fold(common, scene, "mmt_ui_edge_open",
                 "Outline Settings (classic Solidify by default)", 'MOD_SOLIDIFY')
    if edge is not None:
        try:
            mmt_outline.draw_controls(edge, context)
        except Exception as error:
            edge.label(text="could not draw the outline controls: %s" % error, icon='ERROR')

    advanced = layout.box()
    opened = bool(getattr(scene, "mmt_advanced_open", False))
    row = advanced.row(align=True)
    row.scale_y = 1.2
    _prop(row, scene, "mmt_advanced_open", text="3. Advanced (only if you know why)",
          icon="TRIA_DOWN" if opened else "TRIA_RIGHT", emboss=False)
    if opened:
        toon_box = advanced.box()
        toon_box.label(text="Toon Shading", icon='SHADERFX')
        _prop(toon_box, scene, "mmt_mode", text="Toon Mode")
        row = toon_box.row(align=True)
        row.operator("mikumikutoon.one_click", text="Re-apply Toon Shading", icon="FILE_REFRESH")
        row = toon_box.row(align=True)
        _prop(row, scene, "mmt_contrast", text="Contrast")
        row = toon_box.row(align=True)
        if _sphere_materials(context):
            _prop(row, scene, "mmt_sphere_add", text="Additive Sphere Strength")
        else:
            # a slider that looks alive and changes nothing is worse than a greyed one
            row.enabled = False
            _prop(row, scene, "mmt_sphere_add", text="Additive Sphere Strength")
            toon_box.label(
                text="no MMD sphere map on the selected materials: additive sphere strength has nothing to drive",
                icon='INFO')
        row = toon_box.row(align=True)
        _prop(row, scene, "mmt_rim_light_mask", text="Rim Light Mask (EEVEE + Cycles)")
        row = toon_box.row(align=True)
        _prop(row, scene, "mmt_detail_normal", text="Detail Normal (hair / metal)")
        sub = row.row(align=True)
        sub.enabled = bool(getattr(scene, "mmt_detail_normal", False))
        _prop(sub, scene, "mmt_detail_strength", text="Strength")
        row.operator("mikumikutoon.set_detail", text="Apply", icon="CHECKMARK")
        row = toon_box.row(align=True)
        row.label(text="Detail Tuning")
        sub = row.row(align=True)
        sub.enabled = bool(getattr(scene, "mmt_detail_normal", False))
        _prop(sub, scene, "mmt_detail_scale", text="Scale")
        _prop(sub, scene, "mmt_detail_gain", text="Gain")
        row = toon_box.row(align=True)
        row.operator("mikumikutoon.set_eye_shadow", text="Set Eye Shadow", icon="HIDE_OFF")


        try:
            row = advanced.row(align=True)
            row.prop(scene, "mmt_hide_expression", text="Hide expression face layers")
            advanced.label(text="Faces \u989c2/\u989c3/\u989c4: on some models they cover the eye white; turn on and click one-click again",
                           icon="INFO")
            mmt_seethrough._names_section(advanced, context)
        except Exception as error:
            print("[MikuMikuToon] failed to draw the material name section: %s" % error)


# every long pass owns a real-time progress scope (status bar + progress bar)
mmt_materials.apply_edge_preview = mmt_progress.wrap(
    mmt_materials.apply_edge_preview, "Edge preview",
    lambda materials=(), thickness=0.08, colour=None, objects=(): len(list(materials or ())))
mmt_edge.create = mmt_progress.wrap(
    mmt_edge.create, "Edge preview",
    lambda objects=(), thickness=0.0: len(list(objects or ())))
mmt_outline.create = mmt_progress.wrap(
    mmt_outline.create, "Outline", lambda objects=(), **kwargs: len(list(objects or ())))
mmt_detail.apply_all = mmt_progress.wrap(
    mmt_detail.apply_all, "Detail texture",
    lambda materials=(), strength=1.0, enabled=True, scale=None, gain=None:
    len(list(materials or ())))


class MIKUMIKUTOON_OT_apply_look(bpy.types.Operator):
    bl_idname = "mikumikutoon.apply_look"
    bl_label = "Apply Look"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        done = []
        for call in (bpy.ops.mikumikutoon.set_contrast,
                     bpy.ops.mikumikutoon.set_edge_width,
                     bpy.ops.mikumikutoon.set_sphere_add):
            try:
                call("EXEC_DEFAULT")
                done.append(call.idname().split(".")[-1])
            except Exception as error:
                print("[MikuMikuToon] %s failed: %s" % (call.idname(), error))
        if done:
            self.report({"INFO"}, "applied: %s" % ", ".join(done))
            return {"FINISHED"}
        self.report({"ERROR"}, "nothing could be applied")
        return {"CANCELLED"}


class MIKUMIKUTOON_OT_apply_preset(bpy.types.Operator):
    bl_idname = "mikumikutoon.apply_preset"
    bl_label = "Apply Toon Preset"
    bl_options = {"REGISTER", "UNDO"}

    preset_index: bpy.props.IntProperty(default=0)

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        materials = mmt_util.target_materials(context)
        if not materials:
            self.report({"ERROR"}, mmt_util.no_material_reason(context))
            return {"CANCELLED"}
        report = []
        issues = []
        scene = context.scene
        detail = bool(getattr(scene, "mmt_detail_normal", False))
        strength = float(getattr(scene, "mmt_detail_strength", 1.0))
        detail_scale, detail_gain = mmt_detail.params(scene)
        done = 0
        mmt_progress.begin("Toon materials", len(materials))
        try:
            for index, mat in enumerate(materials):
                mmt_progress.label("Toon materials %d/%d  %s" % (index + 1, len(materials), mat.name))
                if mmt_materials.apply_preset(mat, self.preset_index,
                                              report=report, issues=issues):
                    done += 1
                mmt_progress.step(mat.name)
        finally:
            mmt_progress.end()
        name = mmt_shading.preset_names()[self.preset_index] \
            if 0 <= self.preset_index < len(mmt_shading.preset_names()) else "?"
        self.report({"INFO"}, "applied '%s': %d materials" % (name, done))
        try:
            mmt_expression.apply(context, materials)
        except Exception as error:
            print("[MikuMikuToon] expression hide skipped: %s" % error)

        wired, notes = mmt_detail.apply_all(materials, strength, enabled=detail,
                                           scale=detail_scale, gain=detail_gain)
        for line in notes:
            print("[MikuMikuToon] detail normal %s" % line)
        if detail:
            if wired:
                print("[MikuMikuToon] detail normal wired: %d materials (strength %.2f)" % (wired, strength))
            else:
                self.report({"WARNING"}, "detail normal is on but no hair or metal material was recognised, nothing was wired")
        for line in report:
            print("[MikuMikuToon]", line)
        if issues:
            shown = ", ".join(issues[:4]) + ("…" if len(issues) > 4 else "")
            self.report({"WARNING"},
                        "%d materials have no base texture on disk (%s), they will look washed out. Usual causes: the texture was packed into the .blend and the original file is gone, or the model folder was moved or renamed. Put the textures back, or keep the image inside the .blend, and click once more"
                        % (len(issues), shown))
        return {"FINISHED"}


def _outline_targets(targets, materials):
    mmd_materials, plain = [], []
    for mat in materials:
        if mat is None:
            continue
        (mmd_materials if mmt_util.is_mmd(mat) else plain).append(mat)
    plain_objects = []
    for obj in targets:
        used = [slot.material for slot in obj.material_slots if slot.material]
        if used and not any(mmt_util.is_mmd(mat) for mat in used):
            plain_objects.append(obj)
    return mmd_materials, plain, plain_objects


def _mesh_objects(context):
    pool = list(getattr(context, "selected_objects", None) or ())
    return [obj for obj in pool if getattr(obj, "type", "") == "MESH"]


def apply_outline(targets, materials, scale, colour, quiet=False):
    mmd_materials, _plain, plain_objects = _outline_targets(targets, materials)
    notes = []
    if mmd_materials:
        try:
            mmt_edge.create(targets)
        except Exception as error:
            notes.append("MMD edge preview failed (%s)" % error)
        mmt_materials.apply_edge_preview(mmd_materials, thickness=scale,
                                         colour=colour, objects=targets)
        notes.append("MMD Edge Preview")
    if plain_objects:
        added = mmt_outline.create(plain_objects, thickness=scale, colour=colour)
        notes.append("built outlines on %d meshes" % added)
    if not notes:
        notes.append("no material can be outlined")
    if not quiet:
        print("[MikuMikuToon] outline: %s (thickness %.3f)" % (", ".join(notes), scale))
    return ", ".join(notes)


def _error_text(error):
    text = str(error or "").strip()
    while text.startswith("Error:"):
        text = text[len("Error:"):].strip()
    return text


class MIKUMIKUTOON_OT_one_click(bpy.types.Operator):
    bl_idname = "mikumikutoon.one_click"
    bl_label = "Toon Shading"
    bl_description = ("one click: read the native MMD materials, apply the toon preset, build the MMD edge preview. A failing step is reported on its own and does not affect the others")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        from . import mmt_update
        mmt_update.enforce()
        mmt_compat.repair_engine(context.scene)
        try:
            fixed, substituted = mmt_util.repair_textures(mmt_util.target_materials(context))
            if fixed or substituted:
                print("[MikuMikuToon] textures: %d found again, %d replaced with neutral" % (fixed, substituted))
        except Exception as error:
            print("[MikuMikuToon] texture repair skipped: %s" % error)
        if not mmt_util.target_objects(context):
            self.report({"ERROR"}, mmt_util.no_material_reason(context))
            return {"CANCELLED"}
        try:
            mmt_expression.apply(context, mmt_util.target_materials(context))
        except Exception as error:
            print("[MikuMikuToon] expression hide skipped: %s" % error)

        try:
            snapshot_materials(mmt_util.target_materials(context))
        except Exception as error:
            print("[MikuMikuToon] restore point failed: %s" % error)
        try:
            matched = mmt_names.match_materials(context)
            if matched:
                print("[MikuMikuToon] material slots filled: %d name(s) recognised" % len(matched))
        except Exception as error:
            print("[MikuMikuToon] material match skipped: %s" % error)
        try:
            broken = mmt_materials.missing_images(context)
            if broken:
                print("[MikuMikuToon] %d texture image(s) are missing on disk (for example '%s') - those materials will show a flat colour" % (len(broken), broken[0].name))
        except Exception as error:
            print("[MikuMikuToon] missing image check skipped: %s" % error)
        steps = (
            ("Toon Shading", lambda: bpy.ops.mikumikutoon.apply_preset(preset_index=0)),
        )
        done, skipped = [], []
        for label, call in steps:
            try:
                result = call()
            except Exception as error:
                skipped.append("%s: %s" % (label, _error_text(error)))
                continue
            (done if "FINISHED" in result else skipped).append(label)
        if "Toon Shading" not in done:
            self.report({"ERROR"}, "toon shading failed: %s" % ", ".join(skipped))
            return {"CANCELLED"}

        targets = mmt_util.target_objects(context)
        edge_mats = mmt_util.target_materials(context) or [
            slot.material for obj in targets
            for slot in obj.material_slots if slot.material is not None]
        scene = context.scene

        dropped = sum(mmt_materials.drop_other_nodes(mat) for mat in edge_mats)
        print("[MikuMikuToon] removed %d non-toon nodes (only mmt_* and the output remain in the material tree)" % dropped)
        outline = apply_outline(targets, edge_mats, float(_scene_value("mmt_edge_scale", 0.08)),
                                mmt_util.edge_colour(scene))
        done.append(outline)

        try:
            scene.view_settings.view_transform = "Standard"
            scene.view_settings.look = "None"
            print("[MikuMikuToon] view transform -> Standard")
        except Exception as error:
            print("[MikuMikuToon] failed to set the view transform: %s" % error)





        if _scene_value("mmt_auto_exposure", False):
            try:
                value, why = mmt_materials.auto_exposure(scene)
                if value is not None:
                    self.report({"INFO"}, "auto exposure: %s" % why)
                    print("[MikuMikuToon] auto exposure: %s" % why)
            except Exception as error:
                print("[MikuMikuToon] auto exposure failed: %s" % error)


        try:
            if clear_legacy_credit(context.scene):
                print("[MikuMikuToon] cleared the credit stamp left by an older version")
        except Exception as error:
            print("[MikuMikuToon] failed to clear the old credit: %s" % error)
        message = "toon shading applied: %s" % ", ".join(done)
        if skipped:
            message += "; skipped %s" % ", ".join(skipped)
        scene = context.scene
        if getattr(scene, "camera", None) is None:
            message += "; there is no camera in the scene, so rendering will fail - add one first"
            self.report({"WARNING"}, message)
        self.report({"INFO"}, message)
        print("[MikuMikuToon] %s" % message)
        return {"FINISHED"}


class MIKUMIKUTOON_OT_set_eye_shadow(bpy.types.Operator):
    bl_idname = "mikumikutoon.set_eye_shadow"
    bl_label = "MMD Set Eye Shadow"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        targets = [slot.material for obj in mmt_util.target_objects(context)
                   for slot in obj.material_slots
                   if slot.material is not None
                   and mmt_materials.is_eye_shadow(slot.material)]
        if not targets:
            self.report({"WARNING"}, "no material with 'eye shadow' in its name was found")
            return {"CANCELLED"}
        for mat in targets:
            mmt_materials.set_eye_shadow(mat)
        self.report({"INFO"}, "eye shadow materials set: %d" % len(targets))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_cycles_overlap(bpy.types.Operator):
    bl_idname = "mikumikutoon.cycles_overlap"
    bl_label = "Fix Cycles Overlaps"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        window = context.window_manager
        started = time.time()
        window.progress_begin(0, 100)

        def progress(step, total, name):
            window.progress_update(100.0 * (step / total) if total else 100.0)
            if name and step % 25 == 0:
                print("[MikuMikuToon] overlap: %d/%d %s" % (step, total, name))

        try:
            pairs, objects, verts = mmt_cycles.drop_overlays(context, progress)
        finally:
            window.progress_end()
        if not pairs:
            self.report({"WARNING"}, "no stacked material (name + '+') was found")
            return {"CANCELLED"}
        self.report({"INFO"}, "overlaps: %d pair(s), %d object(s), %d vertex/vertices nudged in %.2fs"
                    % (pairs, objects, verts, time.time() - started))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_edge_preview_create(bpy.types.Operator):
    bl_idname = "mikumikutoon.edge_preview_create"
    bl_label = "MMD Edge Preview"

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        targets = _mesh_objects(context)
        if not targets:
            self.report({"ERROR"}, "select the meshes to outline in object mode")
            return {"CANCELLED"}
        materials = [slot.material for obj in targets for slot in obj.material_slots
                     if slot.material is not None]
        mmd_materials = [mat for mat in materials if mmt_util.is_mmd(mat)]
        if not mmd_materials:
            self.report({"ERROR"}, "the selected meshes contain no MMD model (the outline reads the MMD material edge colour)")
            return {"CANCELLED"}
        try:
            relaxed = mmt_edge.relax_normals()
            if relaxed:
                print("[MikuMikuToon] outline: dropped quality normals on %d modifier(s) (same look, cheaper)" % relaxed)
        except Exception as error:
            print("[MikuMikuToon] outline: could not relax the normals: %s" % error)
        added = mmt_edge.create(targets)
        mmt_materials.apply_edge_preview(mmd_materials, objects=targets)
        if not added:
            self.report({"INFO"}, "the selected meshes already have the edge preview")
            return {"CANCELLED"}
        self.report({"INFO"}, "edge preview added: %d meshes" % added)
        return {"FINISHED"}


class MIKUMIKUTOON_OT_edge_preview_clean(bpy.types.Operator):
    bl_idname = "mikumikutoon.edge_preview_clean"
    bl_label = "Remove Edge Preview"

    def execute(self, context):
        mmt_util.settle_object_mode(context)


        done = []
        removed = mmt_edge.remove(everywhere=True)
        if removed:
            done.append("MMD edge preview: %d" % removed)
        removed = mmt_outline.remove(everywhere=True)
        if removed:
            done.append("built outlines: %d" % removed)
        if not done:
            self.report({"WARNING"}, "the scene has no outline to remove (neither the MMD edge preview nor a built outline)")
            return {"CANCELLED"}
        self.report({"INFO"}, "removed: %s" % ", ".join(done))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_outline_rebuild(bpy.types.Operator):
    bl_idname = "mikumikutoon.outline_rebuild"
    bl_label = "Enable / Rebuild Outlines"
    bl_description = "Drop every outline hull on the selection and build it again with the current width and mode"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        try:
            result = mmt_outline.rebuild(context)
        except Exception:
            traceback.print_exc()
            self.report({"ERROR"}, "the outline rebuild raised, see the system console")
            return {"CANCELLED"}
        status = str(result.get("status") or "")
        if not int(result.get("hulls") or 0):
            self.report({"ERROR"}, status or "the outline did not build")
            return {"CANCELLED"}
        if str(result.get("status_kind") or "") == "ERROR":
            self.report({"ERROR"}, status)
            return {"FINISHED"}
        self.report({"INFO"}, status)
        return {"FINISHED"}


class MIKUMIKUTOON_OT_outline_remove_all(bpy.types.Operator):
    bl_idname = "mikumikutoon.outline_remove_all"
    bl_label = "Remove Outlines"
    bl_description = "Remove every outline in the file: the MMD edge preview and the built outlines"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        try:
            removed = mmt_outline.remove_all(getattr(context, "scene", None))
        except Exception:
            traceback.print_exc()
            self.report({"ERROR"}, "could not remove the outline, see the system console")
            return {"CANCELLED"}
        if not removed:
            self.report({"WARNING"}, "the scene has no outline to remove")
            return {"FINISHED"}
        self.report({"INFO"}, "outlines removed: %d" % removed)
        return {"FINISHED"}


class MIKUMIKUTOON_OT_add_glow(bpy.types.Operator):
    bl_idname = "mikumikutoon.add_glow"
    bl_label = "Add Glow"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        mmt_progress.begin("Glow", 2)
        mmt_progress.label("building the glow nodes")
        if not mmt_glow.insert_glow(context.scene):
            mmt_progress.end()
            self.report({"ERROR"}, "cannot build the compositor node tree")
            return {"CANCELLED"}
        mmt_progress.step("glow nodes")
        mmt_progress.label("measuring the glow strength")


        strength, why = mmt_glow.apply_strength(context.scene)
        mmt_progress.step("glow strength")
        mmt_progress.end()
        context.scene["mmt_glow_strength"] = strength
        context.scene["mmt_glow_note"] = why
        self.report({"INFO"},
                    "glow added (strength %.2f): %s; tune strength/threshold/size/aura/gain on the compositor node"
                    % (strength, why))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_glow_look(bpy.types.Operator):
    bl_idname = "mikumikutoon.glow_look"
    bl_label = "Apply Glow Preset"
    bl_options = {"REGISTER", "UNDO"}

    look: bpy.props.StringProperty(default="")

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        name = self.look or (mmt_glow.look_names() or [""])[0]
        tame = bool(_scene_value("mmt_glow_tame", True))
        ok, why = mmt_glow.apply_look(context.scene, name, tame=tame)
        if not ok:
            self.report({"ERROR"}, why)
            return {"CANCELLED"}
        try:
            context.scene["mmt_glow_look"] = name
        except Exception:
            pass
        self.report({"INFO"}, "glow preset applied: %s" % why)
        return {"FINISHED"}


class MIKUMIKUTOON_OT_remove_glow(bpy.types.Operator):
    bl_idname = "mikumikutoon.remove_glow"
    bl_label = "Remove Glow"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        if not mmt_glow.remove_glow(context.scene):
            self.report({"WARNING"}, "the scene has no glow node")
            return {"CANCELLED"}


        for name, value in (("mmt_glow_look", None),
                            ("mmt_glow_presets_open", False)):
            try:
                if name in context.scene:
                    del context.scene[name]
                elif hasattr(context.scene, name):
                    setattr(context.scene, name, value)
            except Exception as error:
                print("[MikuMikuToon] failed to clear %s: %s" % (name, error))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_sequencer_off(bpy.types.Operator):

    bl_idname = "mikumikutoon.sequencer_off"
    bl_label = "Turn Off Sequencer"
    bl_description = ("when the Video Sequencer is on and has strips, renders go through it and the compositor "
                      "(glow) is skipped; this turns that post-processing step off")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(mmt_compat.sequencer_strips(getattr(context, "scene", None)))

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        scene = context.scene
        strips = mmt_compat.sequencer_strips(scene)
        if not strips:
            self.report({"INFO"}, "the sequencer is not in the way")
            return {"CANCELLED"}
        scene.render.use_sequencer = False
        print("[MikuMikuToon] sequencer post-processing turned off (%d strips were in the way: %s); "
              "the compositor takes part in the render again" % (len(strips), ", ".join(strips)))
        self.report({"WARNING"},
                    "sequencer turned off (%d strips were in the way): renders go through the compositor again"
                    % len(strips))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_set_edge_width(bpy.types.Operator):
    bl_idname = "mikumikutoon.set_edge_width"
    bl_label = "Apply Outline Settings"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        scene = context.scene
        scale = float(_scene_value("mmt_edge_scale", 0.08))
        colour = mmt_util.edge_colour(scene)
        targets = mmt_util.target_objects(context)
        materials = mmt_util.target_materials(context) or [
            slot.material for obj in targets
            for slot in obj.material_slots if slot.material is not None]
        if not materials:
            self.report({"ERROR"}, mmt_util.no_material_reason(context))
            return {"CANCELLED"}
        apply_outline(targets, materials, scale, colour)
        self.report({"INFO"}, "outline re-applied: thickness %.2f | colour %s"
                    % (scale, "uniform %s" % (tuple(round(v, 3) for v in colour),)
                       if colour else "the model's own"))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_set_sphere_add(bpy.types.Operator):
    bl_idname = "mikumikutoon.set_sphere_add"
    bl_label = "Apply Additive Sphere Strength"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        value = float(_scene_value("mmt_sphere_add", 1.0))
        materials = mmt_util.target_materials(context) or [
            slot.material for obj in mmt_util.target_objects(context)
            for slot in obj.material_slots if slot.material is not None]
        if not materials:
            self.report({"ERROR"}, mmt_util.no_material_reason(context))
            return {"CANCELLED"}
        done = sum(1 for mat in materials
                   if mmt_util.set_sphere_strength(mat, value))
        self.report({"INFO"}, "additive sphere strength set to x%.2f: %d materials" % (value, done))
        print("[MikuMikuToon] additive sphere strength x%.2f applied to %d materials" % (value, done))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_set_contrast(bpy.types.Operator):
    bl_idname = "mikumikutoon.set_contrast"
    bl_label = "Apply Contrast"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        value = float(_scene_value("mmt_contrast", 0.35))
        materials = mmt_util.target_materials(context) or [
            slot.material for obj in mmt_util.target_objects(context)
            for slot in obj.material_slots if slot.material is not None]
        if not materials:
            self.report({"ERROR"}, mmt_util.no_material_reason(context))
            return {"CANCELLED"}
        done = stale = 0
        for mat in materials:
            tree = getattr(mat, "node_tree", None)
            node = tree.nodes.get("mmt_shading") if tree is not None else None
            if node is None:
                continue
            socket = node.inputs.get("Contrast")
            if socket is None:
                stale += 1
                continue
            socket.default_value = value
            done += 1
        if stale and not done:
            self.report({"WARNING"}, "these materials still use an old shading group: run One-Click Toon again to get the contrast knob")
        elif stale:
            self.report({"INFO"}, "contrast set to %.2f: %d materials (%d old groups need a One-Click Toon re-run)" % (value, done, stale))
        else:
            self.report({"INFO"}, "contrast set to %.2f: %d materials" % (value, done))
        print("[MikuMikuToon] contrast %.2f applied to %d materials (%d old groups skipped)" % (value, done, stale))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_set_detail(bpy.types.Operator):
    bl_idname = "mikumikutoon.set_detail"
    bl_label = "Apply Detail Normal"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        scene = context.scene
        on = bool(getattr(scene, "mmt_detail_normal", False))
        strength = float(getattr(scene, "mmt_detail_strength", 1.0))
        scale, gain = mmt_detail.params(scene)
        materials = mmt_util.target_materials(context) or [
            slot.material for obj in mmt_util.target_objects(context)
            for slot in obj.material_slots if slot.material is not None]
        if not materials:
            self.report({"ERROR"}, mmt_util.no_material_reason(context))
            return {"CANCELLED"}
        done, notes = mmt_detail.apply_all(materials, strength, enabled=on, scale=scale, gain=gain)
        for line in notes:
            print("[MikuMikuToon] detail normal %s" % line)
        if not on:
            self.report({"INFO"}, "detail normal is off: the links were removed and the generated image deleted")
        elif mmt_detail.neutral(scale, gain):
            self.report({"INFO"}, "detail normal is a no-op: scale or gain is 0")
        elif done:
            self.report({"INFO"}, "detail normal wired: %d materials (strength %.2f)" % (done, strength))
        else:
            self.report({"WARNING"}, "no hair or metal material recognised (by name and MMD sphere mode), nothing was wired")
        return {"FINISHED"}


class MIKUMIKUTOON_OT_selfcheck(bpy.types.Operator):
    bl_idname = "mikumikutoon.selfcheck"
    bl_label = "Print Self-Check Report"
    bl_description = ("checks whether the panel / operators / scene properties / render pre-handler are all present and prints the full report to the system console")
    bl_options = {"REGISTER"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        ok = report_registration(force=True)
        if ok:
            self.report({"INFO"}, "the self-check is all green; the full report was printed to the system console")
        else:
            self.report({"WARNING"},
                        "the self-check found problems; the full report was printed to the system console (Window -> Toggle System Console)")
        return {"FINISHED"}



BACKUP_PREFIX = "MMTBACKUP_"
BACKUP_PROP = "mmt_backup_material"
BACKUP_STATE = "mmt_backup_state"
RESTORE_KEY = "mmt_restore_list"


def snapshot_material(material):
    name = material.get(BACKUP_PROP)
    if name:
        return False
    try:
        copy = material.copy()
    except Exception:
        return False
    copy.name = BACKUP_PREFIX + material.name
    copy.use_fake_user = True
    material[BACKUP_PROP] = copy.name
    material[BACKUP_STATE] = getattr(material, "surface_render_method", "")
    return True


def snapshot_materials(materials):
    made = 0
    names = []
    for material in materials:
        if snapshot_material(material):
            made += 1
        backup = material.get(BACKUP_PROP)
        if backup:
            names.append(backup)
    scene = bpy.context.scene
    if scene is not None and "mmt_restore_view" not in scene.keys():
        scene["mmt_restore_view"] = scene.view_settings.view_transform
        scene["mmt_restore_exposure"] = scene.view_settings.exposure
    if scene is not None and names:
        merged = list(scene.get(RESTORE_KEY, []))
        for name in names:
            if name not in merged:
                merged.append(name)
        scene[RESTORE_KEY] = merged
    if made:
        print("[MikuMikuToon] restore point: %d materials saved" % made)
    return made


def restore_materials():
    restored = 0
    backups = [item for item in bpy.data.materials if item.name.startswith(BACKUP_PREFIX)]
    for backup in backups:
        original = bpy.data.materials.get(backup.name[len(BACKUP_PREFIX):])
        if original is None:
            continue
        try:
            tree = backup.node_tree.copy() if backup.use_nodes and backup.node_tree else None
            if tree is not None:
                original.node_tree = tree
            original.diffuse_color = tuple(backup.diffuse_color)
            original.use_backface_culling = backup.use_backface_culling
            original.use_transparency_overlap = backup.use_transparency_overlap
            state = original.get(BACKUP_STATE)
            if state:
                original.surface_render_method = state
            for key in (BACKUP_PROP, BACKUP_STATE):
                if key in original.keys():
                    del original[key]
            restored += 1
        except Exception as error:
            print("[MikuMikuToon] cannot restore %s: %s" % (original.name, error))
            continue
        try:
            bpy.data.materials.remove(backup)
        except Exception:
            pass
    print("[MikuMikuToon] restore: %d materials put back" % restored)
    return restored


PURGE_PREFIXES = ("MMTTOON_", "mmd_edge.", "MikuMikuToon_", "MMT_", "MikuMikuToon See Through")


def purge_unused(meshes=None):
    """Drop the toon-only datablocks a restore leaves behind (0 users, our prefixes)."""
    pool = list(meshes) if meshes is not None else list(bpy.data.meshes)
    for mesh_data in pool:
        for index in range(len(mesh_data.materials) - 1, -1, -1):
            material = mesh_data.materials[index]
            name = getattr(material, "name", "") if material is not None else ""
            if not name.startswith("mmd_edge."):
                continue
            if len(mesh_data.materials) <= 1:
                break
            mesh_data.materials.pop(index=index)
    removed = 0
    for collection in (bpy.data.materials, bpy.data.node_groups, bpy.data.meshes):
        for item in list(collection):
            if item.users:
                continue
            name = str(getattr(item, "name", "") or "")
            if not name.startswith(PURGE_PREFIXES):
                continue
            try:
                collection.remove(item)
                removed += 1
            except Exception:
                pass
    for material in list(bpy.data.materials):
        name = str(material.name)
        if not name.startswith("MMTTOON_"):
            continue
        if name[len("MMTTOON_"):] not in bpy.data.materials:
            # no restored twin took the name back - a user material that merely
            # happens to be called MMTTOON_* must never be deleted
            continue
        if material.use_fake_user:
            material.use_fake_user = False
        try:
            bpy.data.materials.remove(material, do_unlink=True)
            removed += 1
        except Exception:
            pass
    return removed


def purge_settled(meshes=None):
    """purge_unused until the counts stop dropping (restoring frees users in waves)"""
    total = 0
    for _round in range(3):
        dropped = purge_unused(meshes)
        total += dropped
        if not dropped:
            break
    return total


class MIKUMIKUTOON_OT_restore_model(bpy.types.Operator):
    bl_idname = "mikumikutoon.restore_model"
    bl_label = "Restore Original Model"
    bl_description = ("turn every MikuMikuToon effect off and put the materials back to how the "
                      "MMD model looked before the first one-click toon")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        restored = 0
        scene = context.scene
        missing = []
        orphans = []
        wanted = list(scene.get(RESTORE_KEY, [])) if scene is not None else []
        if not wanted:
            wanted = [item.name for item in bpy.data.materials
                      if item.name.startswith(BACKUP_PREFIX)]
        targets = mmt_util.target_objects(context)
        if targets and wanted:
            live = set()
            for obj in targets:
                for slot in obj.material_slots:
                    if slot.material is not None:
                        live.add(slot.material.name)
            wanted = [name for name in wanted if name[len(BACKUP_PREFIX):] in live]
        from . import mmt_progress
        scope = mmt_progress.begin("Restore original model", max(1, len(wanted)))
        for name in wanted:
            mmt_progress.step(name)
            backup = bpy.data.materials.get(name)
            if backup is None:
                if bpy.data.materials.get(name[len(BACKUP_PREFIX):]) is not None:
                    missing.append(name[len(BACKUP_PREFIX):])
                continue
            kept = name[len(BACKUP_PREFIX):]
            original = bpy.data.materials.get(kept)
            if original is None:
                orphans.append(kept)
                continue
            try:
                for obj in bpy.data.objects:
                    if obj.type != "MESH":
                        continue
                    for slot in obj.material_slots:
                        if slot.material == original:
                            slot.material = backup
                original.name = "MMTTOON_" + kept
                backup.name = kept
                backup.use_fake_user = True
                restored += 1
            except Exception as error:
                print("[MikuMikuToon] restore %s failed: %s" % (kept, error))
        mmt_progress.end()
        if scene is not None:
            if "mmt_restore_view" in scene.keys():
                scene.view_settings.view_transform = scene["mmt_restore_view"]
                del scene["mmt_restore_view"]
            if "mmt_restore_exposure" in scene.keys():
                scene.view_settings.exposure = scene["mmt_restore_exposure"]
                del scene["mmt_restore_exposure"]
            if RESTORE_KEY in scene.keys():
                del scene[RESTORE_KEY]
        done, skipped = [], []
        scope_targets = [obj for obj in context.selected_objects if obj.type == "MESH"]
        if not scope_targets and context.object is not None and context.object.type == "MESH":
            scope_targets = [context.object]
        for label, operator in (("Glow", "remove_glow"),
                                ("Eye-through", "see_through_off")):
            call = getattr(bpy.ops.mikumikutoon, operator, None)
            if call is None:
                skipped.append(label + " (missing)")
                continue
            try:
                result = call()
            except Exception as error:
                skipped.append("%s (%s)" % (label, error))
                continue
            (done if "FINISHED" in result else skipped).append(label)
        try:
            from . import mmt_edge
            if scope_targets:
                removed_edges = mmt_edge.remove(objects=scope_targets)
            else:
                removed_edges = mmt_edge.remove(everywhere=True)
        except Exception as error:
            skipped.append("Outline (%s)" % error)
        else:
            (done if removed_edges else skipped).append("Outline")
        try:
            normal_summary = mmt_face_normal.restore_summary()
        except Exception as error:
            skipped.append("Face normals (%s)" % error)
        else:
            if normal_summary["exact"]:
                done.append("Face normals on %d mesh(es)" % normal_summary["exact"])
            if normal_summary["cleared"]:
                self.report({"WARNING"},
                            "%d mesh(es) changed topology and could not be restored "
                            "exactly; their custom normals were cleared"
                            % normal_summary["cleared"])
                done.append("Face normals cleared on %d mesh(es) (topology changed)"
                            % normal_summary["cleared"])
            if normal_summary["failed"]:
                skipped.append("Face normals on %d mesh(es) (%s)"
                               % (normal_summary["failed"],
                                  ", ".join(normal_summary["failed_names"][:5])))
        try:
            from . import mmt_face_sdf
            removed_sdf = mmt_face_sdf.remove()
        except ImportError:
            removed_sdf = 0
        except Exception as error:
            skipped.append("Face SDF (%s: %s)" % (type(error).__name__, error))
        else:
            removed_count = 0
            if isinstance(removed_sdf, bool):
                removed_count = int(removed_sdf)
            elif isinstance(removed_sdf, int):
                removed_count = removed_sdf
            elif isinstance(removed_sdf, (list, tuple, set)):
                removed_count = len(removed_sdf)
            if removed_count:
                done.append("Face SDF on %d mesh(es)" % removed_count)
        try:
            from . import mmt_detail
            detail_reset = mmt_detail.reset(scene)
            if detail_reset["materials"] or detail_reset["images"]:
                done.append("Detail normal (%d node(s), %d map(s))"
                            % (detail_reset["materials"], detail_reset["images"]))
        except Exception as error:
            print("[MikuMikuToon] detail normal reset: %s" % error)
        scope_meshes = [obj.data for obj in scope_targets if obj.data is not None]
        owned = {obj.data.name for obj in bpy.data.objects if getattr(obj, "data", None) is not None}
        scope_meshes += [mesh_data for mesh_data in bpy.data.meshes if mesh_data.name not in owned]
        purged = purge_settled(scope_meshes or None)
        dropped_effects = mmt_compat.drop_empty_effects(context.scene)
        message = "restored %d materials" % restored
        if missing:
            shown = ", ".join(missing[:5])
            if len(missing) > 5:
                shown += ", ..."
            message += ("; %d material(s) have no restore point and stay toon: %s"
                        % (len(missing), shown))
        if purged:
            message += "; purged %d unused data block(s)" % purged
        if orphans:
            shown = ", ".join(orphans[:5])
            if len(orphans) > 5:
                shown += ", ..."
            message += ("; %d restore point(s) have no toon material left (renamed or deleted): %s"
                        % (len(orphans), shown))
        if done:
            message += "; turned off " + ", ".join(done)
        if skipped:
            message += "; skipped " + ", ".join(skipped)
        self.report({"INFO"}, message)
        print("[MikuMikuToon] " + message)
        return {"FINISHED"}


class MIKUMIKUTOON_OT_bake_face_sdf(bpy.types.Operator):
    bl_idname = "mikumikutoon.bake_face_sdf"
    bl_label = "Auto Bake & Use Face SDF"
    bl_description = ("auto-calibrate and bake a character-matched 9-angle Face SDF shadow mask, "
                      "enable toon shadows, and bind it immediately. Restore Original Model removes it")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if getattr(context, "mode", "OBJECT") != "OBJECT":
            return False
        return bool(_face_sdf_targets(context))

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        try:
            from . import mmt_face_sdf
        except Exception as error:
            self.report({"WARNING"}, mmt_i18n.text_of(
                "face SDF module is not available: %s: %s",
                type(error).__name__, error))
            return {"CANCELLED"}
        targets = _face_sdf_targets(context)
        if not targets:
            self.report({"WARNING"}, mmt_i18n.text_of(
                "no mesh object to bake: select a face mesh first"))
            return {"CANCELLED"}
        scene = getattr(context, "scene", None)
        # True one-click: enable Shadow Toon + Shadow on Face automatically so
        # the baked SDF takes effect immediately without hunting checkboxes.
        if scene is not None:
            for attr in ("mmt_shadow_toon", "mmt_shadow_face"):
                if hasattr(scene, attr) and not bool(getattr(scene, attr, False)):
                    try:
                        setattr(scene, attr, True)
                    except Exception:
                        pass
            try:
                mmt_shading.shadow_refresh(scene)
            except Exception as error:
                print("[MikuMikuToon] face SDF shadow_refresh: %s" % error)
        # If a target's face materials are not toon-shaded yet, convert them so
        # the SDF port exists and activates in one click on any character.
        for obj in targets:
            try:
                for mat in mmt_face_sdf._face_materials(obj, context):
                    if mmt_detail.group_node(mat) is None:
                        mmt_materials.apply_preset(mat, 0)
            except Exception as error:
                print("[MikuMikuToon] face SDF auto-toon on %s: %s" % (obj.name, error))
        try:
            result = mmt_face_sdf.bake_face_sdf(objects=tuple(targets))
        except Exception as error:
            self.report({"WARNING"}, mmt_i18n.text_of(
                "face SDF bake failed: %s: %s", type(error).__name__, error))
            return {"CANCELLED"}
        baked = 0
        if isinstance(result, dict):
            for key in ("baked", "count", "objects", "meshes"):
                value = result.get(key)
                if isinstance(value, bool):
                    continue
                if isinstance(value, int):
                    baked = value
                    break
                if isinstance(value, (list, tuple, set)):
                    baked = len(value)
                    break
        if not baked:
            for obj in targets:
                try:
                    if mmt_face_sdf.has_bake(obj):
                        baked += 1
                except Exception as error:
                    print("[MikuMikuToon] face SDF state check failed on %s: %s"
                          % (obj.name, error))
        applied = 0
        failures = []
        for obj in targets:
            try:
                if mmt_face_sdf.apply_to_face(obj):
                    applied += 1
            except Exception as error:
                failures.append("%s (%s: %s)" % (obj.name, type(error).__name__, error))
        mask_on = _face_sdf_push_mask(context)
        if scene is not None:
            try:
                mmt_shading.apply_face_mask(scene)
                mmt_shading._invalidate_light()
                mmt_shading._write_light(scene)
                mmt_shading.sync_face_sdf_ports()
            except Exception as error:
                print("[MikuMikuToon] face SDF sync: %s" % error)
        message = mmt_i18n.text_of(
            "baked face SDF on %d mesh(es), applied to %d, Shadow Mask = 1.0",
            baked, applied)
        if not mask_on:
            message += "; " + mmt_i18n.text_of(
                "the shadow node group is not built yet, run One-Click Toon first")
        self.report({"INFO"}, message)
        print("[MikuMikuToon] " + message)
        if failures:
            self.report({"WARNING"}, mmt_i18n.text_of(
                "face SDF could not be applied on %s", ", ".join(failures[:5])))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_start_all(bpy.types.Operator):
    bl_idname = "mikumikutoon.start_all"
    bl_label = "One-Click Toon"
    bl_description = ("the beginner button: toon shading with outline, shadow toon + auto-baked "
                      "Face SDF (hard edge, softness 0), eye-through, then glow. A failing step "
                      "is reported on its own and never cancels the others")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mmt_util.settle_object_mode(context)
        from . import mmt_update
        mmt_update.enforce()
        materials = mmt_util.target_materials(context)
        try:
            fixed, substituted = mmt_util.repair_textures(materials)
            if fixed or substituted:
                print("[MikuMikuToon] textures: %d found again, %d replaced with neutral" % (fixed, substituted))
        except Exception as error:
            print("[MikuMikuToon] texture repair skipped: %s" % error)
        if not mmt_util.target_objects(context):
            self.report({"ERROR"}, mmt_util.no_material_reason(context))
            return {"CANCELLED"}
        try:
            mmt_expression.apply(context, materials)
        except Exception as error:
            print("[MikuMikuToon] expression hide skipped: %s" % error)

        def _enable_shadow_and_sdf():
            scene = getattr(context, "scene", None)
            if scene is not None:
                if not bool(getattr(scene, "mmt_shadow_toon", False)):
                    try:
                        scene.mmt_shadow_softness = 0.0
                    except Exception:
                        pass
                for attr in ("mmt_shadow_toon", "mmt_shadow_face"):
                    try:
                        if not bool(getattr(scene, attr, False)):
                            setattr(scene, attr, True)
                    except Exception:
                        pass
            return bpy.ops.mikumikutoon.bake_face_sdf()

        steps = (
            ("Toon + Outline", lambda: bpy.ops.mikumikutoon.one_click()),
            ("Shadow + Face SDF", _enable_shadow_and_sdf),
            ("Eye-through", lambda: bpy.ops.mikumikutoon.see_through()),
            ("Glow", lambda: bpy.ops.mikumikutoon.add_glow()),
        )
        done, skipped = [], []
        for label, call in steps:
            try:
                result = call()
            except Exception as error:
                skipped.append("%s (%s)" % (label, error))
                print("[MikuMikuToon] %s failed: %s" % (label, error))
                continue
            (done if "FINISHED" in result else skipped).append(label)
        if "Toon + Outline" not in done:
            self.report({"ERROR"}, "one-click toon failed: %s" % ", ".join(skipped))
            return {"CANCELLED"}
        summary = "done: " + ", ".join(done)
        if skipped:
            summary += " | skipped: " + ", ".join(skipped)
        print("[MikuMikuToon] one-click toon -> %s" % summary)
        self.report({"INFO"}, summary)
        return {"FINISHED"}


class MIKUMIKUTOON_OT_credit_popup(bpy.types.Operator):
    bl_idname = "mikumikutoon.credit_popup"
    bl_label = "MikuMikuToon \u501f\u7269\u8868"
    bl_description = "Render finished - copy the credit lines"

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=520)

    def draw(self, context):
        layout = self.layout
        for line in credit_lines_localized(context).splitlines():
            layout.label(text=line)
        layout.separator()
        layout.label(text=credit_short())
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("mikumikutoon.copy_credit_short", text='Copy "Render: BVan"', icon="COPYDOWN")
        row.operator("mikumikutoon.credit_close", icon="CANCEL")

    def execute(self, context):
        return {"FINISHED"}


def credit_short():
    """\u5f39\u7a97\u91cc\u201c\u590d\u5236\u201d\u53ea\u62ff\u90a3\u4e00\u53e5\u7f72\u540d\u884c\uff08\u8ddf\u754c\u9762\u8bed\u8a00\uff09\u3002"""
    blocks = list(CREDIT_BLOCKS)
    index = {"zh": 0, "ja": 2}.get(ui_language(), 1)
    block = blocks[index] if 0 <= index < len(blocks) else blocks[0]
    lines = []
    for item in ([block] if isinstance(block, str) else block):
        lines.extend(str(item).splitlines())
    for line in lines:
        if "BVan" in line:
            return line.strip()
    return "Render: BVan"


class MIKUMIKUTOON_OT_copy_credit_short(bpy.types.Operator):
    bl_idname = "mikumikutoon.copy_credit_short"
    bl_label = "\u590d\u5236\u6e32\u67d3\uff1aBVan"
    bl_description = "copy the render credit line"

    def execute(self, context):
        text = credit_short()
        try:
            context.window_manager.clipboard = text
        except Exception as error:
            self.report({"ERROR"}, "cannot write the clipboard: %s" % error)
            return {"CANCELLED"}
        scene = getattr(context, "scene", None)
        if scene is not None:
            scene["mmt_credit_ready"] = False
        self.report({"INFO"}, "copied: %s" % text)
        return {"FINISHED"}


class MIKUMIKUTOON_OT_credit_done(bpy.types.Operator):
    bl_idname = "mikumikutoon.credit_done"
    bl_label = "\u5df2\u590d\u5236"

    def execute(self, context):
        scene = getattr(context, "scene", None)
        if scene is not None:
            scene["mmt_credit_ready"] = False
        return {"FINISHED"}


class MIKUMIKUTOON_OT_credit_close(bpy.types.Operator):
    bl_idname = "mikumikutoon.credit_close"
    bl_label = "\u5173\u95ed"

    def execute(self, context):
        return {"CANCELLED"}


def _popup_context():
    """\u627e\u4e00\u4e2a\u771f\u6b63\u80fd\u5f39\u7a97\u53e3\u7684\u4e0a\u4e0b\u6587\uff08timer \u91cc bpy.context \u5e38\u5e38\u6ca1\u6709 window\uff09\u3002"""
    window = getattr(bpy.context, "window", None)
    if window is None:
        windows = list(getattr(bpy.context.window_manager, "windows", []) or [])
        window = windows[0] if windows else None
    if window is None:
        return None
    screen = getattr(window, "screen", None)
    if screen is None:
        return None
    area = None
    for preferred in ("VIEW_3D", "IMAGE_EDITOR", "PROPERTIES"):
        for candidate in screen.areas:
            if candidate.type == preferred:
                area = candidate
                break
        if area is not None:
            break
    if area is None and screen.areas:
        area = screen.areas[0]
    region = None
    if area is not None:
        for candidate in area.regions:
            if candidate.type == "WINDOW":
                region = candidate
                break
    return {"window": window, "screen": screen, "area": area, "region": region}


def credit_popup_timer(*_args):
    """\u6e32\u67d3\u5b8c\u5f39\u501f\u7269\u8868\uff1b\u540e\u53f0\u6e32\u67d3\u4e0d\u5f39\u3002"""
    if bpy.app.background:
        return None
    holder = _popup_context()
    if holder is None:
        print("[MikuMikuToon] credit popup skipped: no window yet")
        return 1.0
    try:
        with bpy.context.temp_override(**holder):
            bpy.ops.mikumikutoon.credit_popup("INVOKE_DEFAULT")
    except Exception as error:
        print("[MikuMikuToon] credit popup skipped: %s" % error)
    return None


class MIKUMIKUTOON_OT_outdated_notice(bpy.types.Operator):
    bl_idname = "mikumikutoon.outdated_notice"
    bl_label = "MikuMikuToon \u9700\u8981\u66f4\u65b0"
    bl_description = "This build is retired - show the update notice"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=560)

    def execute(self, context):
        return {"FINISHED"}

    def draw(self, context):
        from . import mmt_update
        layout = self.layout
        layout.alert = True
        box = layout.box()
        box.alert = True
        note = mmt_update.message() or "MikuMikuToon is outdated"
        for line in note.splitlines() or [note]:
            box.label(text=line[:120], icon="ERROR")
        box = layout.box()
        box.label(text="\u5f53\u524d\u7248\u672c %s" % _VERSION)
        newest = mmt_update.latest()
        if newest:
            box.label(text="\u6700\u65b0\u7248\u672c %s" % ".".join(str(part) for part in newest))
        row = layout.row(align=True)
        row.scale_y = 1.4
        row.operator("mikumikutoon.open_update_page", text="\u6253\u5f00\u66f4\u65b0\u9875\u9762", icon="URL")
        layout.operator("mikumikutoon.clear_update_cache", text='Clear Update Cache', icon="FILE_REFRESH")


def _outdated_banner(layout):
    """Red strip at the top of every panel while this build is retired."""
    try:
        from . import mmt_update
        if mmt_update.minimum() is None:
            return
        row = layout.row()
        row.alert = True
        row.operator("mikumikutoon.outdated_notice", text='This build is outdated - the render will be damaged (click to see)', icon="ERROR")
    except Exception as error:
        print("[MikuMikuToon] outdated banner skipped: %s" % error)


class MIKUMIKUTOON_OT_support_page(bpy.types.Operator):
    bl_idname = "mikumikutoon.support_page"
    bl_label = "\u8d5e\u52a9\u652f\u6301"
    bl_description = "Open the Afdian page (https://ifdian.net/a/bvan01)"

    def execute(self, context):
        bpy.ops.wm.url_open(url=SUPPORT_URL)
        return {"FINISHED"}


class MIKUMIKUTOON_OT_check_update(bpy.types.Operator):
    bl_idname = "mikumikutoon.check_update"
    bl_label = "\u68c0\u67e5\u66f4\u65b0"
    bl_description = "Ask the web manifest for the newest version right now"

    def execute(self, context):
        from . import mmt_update
        try:
            data = mmt_update.check_now()
        except Exception as error:
            self.report({"ERROR"}, "version check failed: %s" % error)
            return {"CANCELLED"}
        newest = data.get("latest") or data.get("min_version") or "?"
        self.report({"INFO"}, "server says %s (%s)" % (newest, data.get("source", "?")))
        return {"FINISHED"}


class MIKUMIKUTOON_OT_open_update_page(bpy.types.Operator):
    bl_idname = "mikumikutoon.open_update_page"
    bl_label = "\u66f4\u65b0\u9875\u9762"
    bl_description = "Open the release page in a browser"

    def execute(self, context):
        from . import mmt_update
        bpy.ops.wm.url_open(url=mmt_update.ENDPOINT_PAGE)
        return {"FINISHED"}


class MIKUMIKUTOON_OT_clear_update_cache(bpy.types.Operator):
    bl_idname = "mikumikutoon.clear_update_cache"
    bl_label = "\u6e05\u9664\u66f4\u65b0\u7f13\u5b58"
    bl_description = "Delete the cached minimum version and ask the server again"

    def execute(self, context):
        from . import mmt_update
        removed = mmt_update.clear_cache()
        self.report({"INFO"}, "update cache cleared (%d file(s))" % removed)
        return {"FINISHED"}


def update_box(layout, context):
    """版本校验 + 强制更新。"""
    from . import mmt_update
    box = layout.box()
    newest = mmt_update.latest()
    line = box.row(align=True)
    line.label(text=mmt_i18n.text_of("Version %s", _VERSION), icon="INFO")
    line.label(text=mmt_i18n.text_of("Latest %s", ".".join(str(part) for part in newest) if newest else mmt_i18n.text_of("unknown")))
    row = box.row(align=True)
    row.scale_y = 1.2
    row.operator("mikumikutoon.check_update", text='Check for Updates', icon="URL")
    row.operator("mikumikutoon.open_update_page", text='Update Page', icon="WORLD")
    row.operator("mikumikutoon.clear_update_cache", text="", icon="FILE_REFRESH")


CLASSES = (
    MIKUMIKUTOON_OT_support_page,
    MIKUMIKUTOON_OT_outdated_notice,
    MIKUMIKUTOON_OT_check_update,
    MIKUMIKUTOON_OT_open_update_page,
    MIKUMIKUTOON_OT_clear_update_cache,

    MIKUMIKUTOON_OT_credit_popup,
    MIKUMIKUTOON_OT_credit_close,
    MIKUMIKUTOON_OT_credit_done,
    MIKUMIKUTOON_OT_copy_credit_short,

    MIKUMIKUTOON_OT_copy_credit,
    MIKUMIKUTOON_OT_save_credit,
    MIKUMIKUTOON_OT_restore_model,
    MIKUMIKUTOON_OT_bake_face_sdf,
    MIKUMIKUTOON_OT_start_all,
    MIKUMIKUTOON_OT_apply_look,
    MIKUMIKUTOON_OT_set_edge_width,
    MIKUMIKUTOON_OT_set_sphere_add,
    MIKUMIKUTOON_OT_set_contrast,
    MIKUMIKUTOON_OT_set_detail,
    MIKUMIKUTOON_OT_selfcheck,
    MIKUMIKUTOON_PT_panel,
    MIKUMIKUTOON_PT_others,
    MIKUMIKUTOON_OT_one_click,
    MIKUMIKUTOON_OT_apply_preset,
    MIKUMIKUTOON_OT_set_eye_shadow,
    MIKUMIKUTOON_OT_edge_preview_create,
    MIKUMIKUTOON_OT_edge_preview_clean,
    MIKUMIKUTOON_OT_outline_rebuild,
    MIKUMIKUTOON_OT_outline_remove_all,
    MIKUMIKUTOON_OT_add_glow,
    MIKUMIKUTOON_OT_glow_look,
    MIKUMIKUTOON_OT_remove_glow,
    MIKUMIKUTOON_OT_sequencer_off,
    MIKUMIKUTOON_OT_cycles_overlap,

    mmt_seethrough.MIKUMIKUTOON_OT_see_through,
    mmt_seethrough.MIKUMIKUTOON_OT_see_through_off,
)



def _compositor_tree(scene):
    tree = getattr(scene, "node_tree", None)
    if tree is None:
        tree = getattr(scene, "compositing_node_group", None)
    return tree


def _push_glow_tint(scene):
    """Sync legacy mmt_glow_color into mmt_glow_colour and the glow group Tint."""
    colour = getattr(scene, "mmt_glow_color", None)
    if colour is None or len(colour) < 3:
        return
    rgba = (float(colour[0]), float(colour[1]), float(colour[2]), 1.0)
    if not mmt_glowsrc._busy(scene) and hasattr(scene, "mmt_glow_colour"):
        mmt_glowsrc._guard(scene, lambda: setattr(scene, "mmt_glow_colour", rgba))
    tree = _compositor_tree(scene)
    if tree is None:
        return
    group = getattr(mmt_glow, "GLOW_PREFIX", "MMT_GLOW") + "_group"
    node = tree.nodes.get(group)
    if node is None:
        return
    socket = node.inputs.get("Tint")
    if socket is None or socket.is_linked:
        return
    try:
        socket.default_value = rgba
    except Exception:
        pass


def _push_glow_threshold(scene):
    tree = _compositor_tree(scene)
    if tree is not None:
        group = getattr(mmt_glow, "GLOW_PREFIX", "MMT_GLOW") + "_group"
        node = tree.nodes.get(group)
        if node is not None:
            socket = node.inputs.get("Threshold")
            if socket is not None and not socket.is_linked:
                try:
                    socket.default_value = float(getattr(scene, "mmt_glow_threshold", mmt_glow.GLOW_THRESHOLD))
                except Exception:
                    pass
    try:
        mmt_glow.sync_cycles_glow(scene)
    except Exception:
        pass

RIM_MASK_SOCKET = getattr(mmt_shading, "RIM_LIGHT_MASK", "Rim Light Mask")


def _shading_group_names():
    """EEVEE group + every Cycles group, read through getattr so a rename in the
    sibling modules cannot silently break the knob."""
    names = [getattr(mmt_shading, "SHADING_GROUP", "MikuMikuToon_Shading")]
    cycles_name = getattr(mmt_cycles, "GROUP_NAME", "MikuMikuToon_Cycles_Toon")
    if cycles_name not in names:
        names.append(cycles_name)
    for tree in bpy.data.node_groups:
        name = str(getattr(tree, "name", ""))
        if name.startswith("MikuMikuToon_Cycles") and name not in names:
            names.append(name)
    return names


def _push_rim_light_mask(scene, context=None):
    """write the knob into the EEVEE and the Cycles group: interface defaults
    (new group nodes inherit it) and the live nodes already in the materials."""
    value = float(getattr(scene, "mmt_rim_light_mask", 0.5))
    names = _shading_group_names()
    written = 0
    for name in names:
        group = bpy.data.node_groups.get(name)
        if group is None:
            continue
        for socket in mmt_compat.group_sockets(group, "INPUT"):
            if socket.name != RIM_MASK_SOCKET or not hasattr(socket, "default_value"):
                continue
            try:
                socket.default_value = value
                written += 1
            except Exception:
                pass
    for mat in bpy.data.materials:
        tree = getattr(mat, "node_tree", None)
        if tree is None:
            continue
        for node in tree.nodes:
            if node.bl_idname != "ShaderNodeGroup" or node.node_tree is None:
                continue
            if str(node.node_tree.name) not in names:
                continue
            socket = node.inputs.get(RIM_MASK_SOCKET)
            if socket is None or not hasattr(socket, "default_value"):
                continue
            try:
                socket.default_value = value
                written += 1
            except Exception:
                pass
    print("[MikuMikuToon] rim light mask %.2f -> %d socket(s) in %s"
          % (value, written, ", ".join(names)))
    # update callbacks must return None, so the count is only logged


def _toon_materials(context=None):
    context = context if context is not None else bpy.context
    return mmt_util.target_materials(context) or [
        slot.material for obj in mmt_util.target_objects(context)
        for slot in obj.material_slots if slot.material is not None]


def _sphere_materials(context=None):
    """Only the materials whose additive sphere layer can actually be driven:
    an MMD material with a sphere texture node that still has an image."""
    ready = []
    for mat in _toon_materials(context):
        if mat is None or not mmt_util.is_mmd(mat):
            continue
        tree = getattr(mat, "node_tree", None)
        node = tree.nodes.get(mmt_util.SPHERE_TEX) if tree is not None else None
        if node is not None and getattr(node, "image", None) is not None:
            ready.append(mat)
    return ready


def _contrast_changed(scene, context=None):
    """live contrast: the same socket write the Apply button used to run."""
    value = float(getattr(scene, "mmt_contrast", 0.35))
    done = 0
    for mat in _toon_materials(context):
        tree = getattr(mat, "node_tree", None)
        node = tree.nodes.get("mmt_shading") if tree is not None else None
        if node is None:
            continue
        socket = node.inputs.get("Contrast")
        if socket is None:
            continue
        try:
            socket.default_value = value
            done += 1
        except Exception:
            pass
    if done:
        print("[MikuMikuToon] contrast %.2f -> %d material(s)" % (value, done))


def _sphere_add_changed(scene, context=None):
    """live additive sphere strength: same call the Apply button used to run."""
    value = float(getattr(scene, "mmt_sphere_add", 1.0))
    done = sum(1 for mat in _toon_materials(context)
               if mmt_util.set_sphere_strength(mat, value))
    if done:
        print("[MikuMikuToon] additive sphere strength x%.2f -> %d material(s)" % (value, done))
    else:
        print("[MikuMikuToon] additive sphere strength x%.2f: no MMD sphere map on the "
              "selected materials, nothing to drive" % value)


SCENE_PROPS = (
    ("mmt_hide_expression", "Bool", dict(name="Hide expression layers", default=False, update=mmt_expression.toggled, description="hide the duplicate face layers (颜2/颜3/颜4) that can cover the eye white; off by default because some models keep the face skin there")),
    ("mmt_glow_color", "FloatVector", dict(name="Glow Colour", subtype="COLOR",
                                          size=4, min=0.0, max=1.0,
                                          default=mmt_glow.GLOW_TINT,
                                          update=lambda scene, context: _push_glow_tint(scene),
                                          description="colour the bloom is tinted with (white = keep the source colours)")),
    ("mmt_glow_threshold", "Float", dict(name="Glow Threshold", default=mmt_glow.GLOW_THRESHOLD,
                                        min=0.0, max=4.0, precision=3,
                                        update=lambda scene, context: _push_glow_threshold(scene))),
    ("mmt_edge_scale", "Float", dict(name="Outline Thickness", default=0.08,
                                    min=0.0005, max=1.0, precision=4,
                                    update=mmt_outline.width_changed,
                                    description="thickness of the MMD outline (inner shell)")),
    ("mmt_edge_adaptive", "Bool", dict(name="Adaptive Outline (Geometry Nodes)", default=False,
                                      update=mmt_outline.adaptive_changed,
                                      description="optional experimental switch: on = Geometry Nodes hull whose width follows camera distance and view angle; off (the default) = the classic Solidify shell")),
    ("mmt_edge_use_color", "Bool", dict(name="Use One Outline Colour", default=False, update=mmt_outline.colour_changed,
                                       description="off = each material keeps the edge_color that came with the model; on = all of them use the colour picked below")),
    ("mmt_edge_color", "FloatVector", dict(name="Outline Colour", subtype="COLOR", update=mmt_outline.colour_changed,
                                          size=3, min=0.0, max=1.0,
                                          default=(0.05, 0.05, 0.05))),


    ("mmt_glow_presets_open", "Bool", dict(name="game glow presets expanded", default=False)),

    ("mmt_glow_tame", "Bool", dict(name="per-model falloff", default=True, update=mmt_glow.tame_changed)),

    ("mmt_auto_exposure", "Bool", dict(name="per-model auto exposure", default=True)),

    ("mmt_contrast", "Float", dict(name="Contrast", default=0.35, min=0.0, max=1.0,
                                   update=_contrast_changed,
                                   description="how far the base colour is pushed towards its own square: 0 = flat MMD look, 0.35 = the default punch. does not read the light")),
    ("mmt_sphere_add", "Float", dict(name="Additive Sphere Strength", default=1.0,
                                    min=0.0, max=4.0, precision=2,
                                    update=_sphere_add_changed,
                                    description="strength of the MMD sphere mode 2 layer (additive: glitter / metal / rhinestone). 1.00 = the same as MMD")),
    ("mmt_rim_light_mask", "Float", dict(name="Rim Light Mask", default=0.5,
                                        min=0.0, max=1.0, precision=2,
                                        update=_push_rim_light_mask,
                                        description="how much of the back-light rim survives: written into both the EEVEE group (MikuMikuToon_Shading) and the Cycles group (MikuMikuToon_Cycles_Toon), 0.5 = the 4.2.0 default")),


    ("mmt_shadow_toon", "Bool", dict(name="Shadow Toon",
                                     description="Let EEVEE shadows darken the toon colours (EEVEE only, compositor off)",
                                     default=False,
                                     update=mmt_shading.shadow_toon_changed)),
    ("mmt_shadow_color", "FloatVector", dict(name="Shadow Color", subtype="COLOR",
                                            size=4, min=0.0, max=1.0,
                                            default=mmt_shading.SHADOW_DEFAULT_TINT,
                                            update=mmt_shading.shadow_color_changed,
                                            description="the colour the lit toon colours are multiplied by where the EEVEE shadow falls")),
    ("mmt_shadow_lit", "FloatVector", dict(name="Shadow Lit Color", subtype="COLOR",
                                           size=4, min=0.0, max=1.0,
                                           default=(1.0, 1.0, 1.0, 1.0),
                                           update=mmt_shading.shadow_color_changed,
                                           description="the colour the lit half is multiplied by: the two-tone pair is Shadow Color x Shadow Lit Color")),
    ("mmt_shadow_threshold", "Float", dict(name="Shadow Threshold", default=mmt_shading.SHADOW_THRESHOLD,
                                           min=0.0, max=1.0, precision=2,
                                           update=mmt_shading.shadow_threshold_changed,
                                           description="luma below this becomes shadow: lower = smaller shadow area, 0.45 = Genshin daylight (~55% lit)")),
    ("mmt_cycles_toon", "Bool", dict(name="Cycles Toon", default=False,
                                     update=mmt_cycles.toggle_changed,
                                     description="build the toon with Cycles-safe nodes (no Shader to RGB) so the plugin also renders under Cycles")),
    ("mmt_shadow_face", "Bool", dict(name="Shadow on Face", default=False,
                                     update=mmt_shading.shadow_face_changed,
                                     description="off = face materials ignore the EEVEE shadow (keeps the face clean, the Genshin way)")),
    ("mmt_shadow_softness", "Float", dict(name="Shadow Softness", default=mmt_shading.SHADOW_SOFTNESS,
                                          min=0.0, max=1.0, precision=3,
                                          update=mmt_shading.shadow_softness_changed,
                                          description="width of the shadow edge: 0 = razor hard (default), 1.0 = the widest edge (0.1 of the light range)")),
    ("mmt_shadow_sss", "Float", dict(name="Shadow SSS", default=mmt_shading.SHADOW_SSS_DEFAULT,
                                     min=0.0, max=1.0, precision=2,
                                     update=mmt_shading.shadow_sss_changed,
                                     description="warm sub-surface terminator band: lifts the saturation and turns the mid tone towards crimson (0 = the old linear midpoint)")),
    ("mmt_detail_normal", "Bool", dict(name="Detail Normal (hair / metal)", default=False,
                                      description="generate a detail normal map from the base texture and feed it into the additive layer only (flat colour areas are untouched). Off by default")),
    ("mmt_detail_strength", "Float", dict(name="Detail Normal Strength", default=1.0,
                                         min=0.0, max=4.0, precision=2,
                                         description="strength of the additive light in the detail normal layer")),
    ("mmt_detail_scale", "Float", dict(name="Detail Normal Scale", default=mmt_detail.DEFAULT_SCALE,
                                       min=mmt_detail.SCALE_MIN, max=mmt_detail.SCALE_MAX, precision=2,
                                       update=mmt_detail.params_changed,
                                       description="scales both gaussian sigmas of the generated detail normal: 0 = no-op (same as detail normal off), 1 = the 512/32 default, above 1 = coarser detail")),
    ("mmt_detail_gain", "Float", dict(name="Detail Normal Gain", default=mmt_detail.DEFAULT_GAIN,
                                      min=mmt_detail.GAIN_MIN, max=mmt_detail.GAIN_MAX, precision=2,
                                      update=mmt_detail.params_changed,
                                      description="scales the slope gain (1/0.02 = 50 at 1.0): 0 = no-op (flat normal), higher = sharper detail relief")),


    ("mmt_material_slots_open", "Bool", dict(name="material names expanded", default=False,
                                             description="expand the material name list (edit it directly if the detection was wrong)")),

    ("mmt_see_through", "Float", dict(name="See Through", default=mmt_seethrough.STRENGTH,
                                      min=0.0, max=1.0, precision=2,
                                      update=mmt_seethrough.setting_changed,
                                      description="how much the eyes and brows show through the hair: 0 = off, 1 = the hair is fully transparent over them")),
    ("mmt_see_fringe", "Float", dict(name="Fringe Shadow", default=mmt_seethrough.FRINGE,
                                     min=0.0, max=1.0, precision=2,
                                     update=mmt_seethrough.setting_changed,
                                     description="strength of the soft band along the fringe where the hair overlaps the face")),
    ("mmt_see_soft", "Float", dict(name="Softness", default=mmt_seethrough.SOFT,
                                   min=0.0, max=1.0, precision=2,
                                   update=mmt_seethrough.setting_changed,
                                   description="how much the eyes seen through the hair are blurred (0 = sharp, 1 = the softest)")),
    ("mmt_see_offset_y", "Float", dict(name="Fringe Offset Y", default=mmt_seethrough.YOFFSET,
                                       min=-60.0, max=60.0, precision=2,
                                       update=mmt_seethrough.setting_changed,
                                       description="how far the fringe shadow is shifted vertically (in depth-normalised units)")),
    ("mmt_see_offset_x", "Float", dict(name="Fringe Offset X", default=mmt_seethrough.XOFFSET,
                                       min=-60.0, max=60.0, precision=2,
                                       update=mmt_seethrough.setting_changed,
                                       description="how far the fringe shadow is shifted horizontally (in depth-normalised units)")),
    ("mmt_see_tint", "FloatVector", dict(name="Hair Shadow", subtype="COLOR", size=4,
                                         min=0.0, max=1.0, default=mmt_seethrough.TINT,
                                         update=mmt_seethrough.setting_changed,
                                         description="the colour the fringe shadow multiplies the image by")),
    ("mmt_see_preview", "Bool", dict(name="Live Preview", default=False,
                                     update=mmt_seethrough.preview_changed,
                                     description="run the compositor in the 3D view while you work (renders are not affected)")),    ("mmt_see_force_dither", "Bool", dict(name="Force opaque eyes", default=False, update=mmt_seethrough.dither_changed,
                                         description="some packs keep the eye materials blended and EEVEE writes no mask for blended surfaces, so the eye-through looks dead - turn this on and press Re-apply Eyes")),
    


    ("mmt_ui_eye_open", "Bool", dict(name="eye-through section expanded", default=False,
                                     description="UI only: the Eye-through section starts folded so the first screen stays short")),
    ("mmt_ui_glow_open", "Bool", dict(name="glow section expanded", default=False,
                                      description="UI only: the Glow section starts folded so the first screen stays short")),
    ("mmt_ui_edge_open", "Bool", dict(name="outline section expanded", default=False,
                                      description="UI only: the Outline section starts folded so the first screen stays short")),

    ("mmt_advanced_open", "Bool", dict(name="advanced settings expanded", default=False,
                                       description="expand the '5. Advanced' section of the panel")),
)


_REGISTERED_CLASSES = []
_REGISTERED_PROPS = []


def _class_exists(name):
    if getattr(bpy.types, name, None) is not None:
        return True
    for cls in _REGISTERED_CLASSES:
        if getattr(cls, "__name__", "") == name:
            return True
    return False


def _register_classes(classes, label, keep):
    done = 0
    for cls in classes:
        name = getattr(cls, "__name__", repr(cls))
        if _class_exists(name):
            continue
        try:
            bpy.utils.register_class(cls)
        except Exception as error:
            if "already registered" in str(error):


                continue
            print("[MikuMikuToon] failed to register %s (skipping this one, registering the rest): %s -> %s"
                  % (label, name, error))
            continue
        keep.append(cls)
        done += 1
    return done


def _forget_class(name):
    for index, known in enumerate(_REGISTERED_CLASSES):
        if getattr(known, "__name__", "") == name:
            del _REGISTERED_CLASSES[index]
            return True
    return False


def _unregister_classes(classes, label):
    for cls in reversed(list(classes)):
        name = getattr(cls, "__name__", repr(cls))
        if not _class_exists(name):
            continue
        try:
            bpy.utils.unregister_class(cls)
        except Exception as error:
            print("[MikuMikuToon] failed to unregister %s: %s -> %s" % (label, name, error))
        finally:
            _forget_class(name)


def _register_prop(holder, name, prop, keep):
    if hasattr(holder, name):
        return False
    try:
        setattr(holder, name, prop)
        keep.append((holder, name))
        return True
    except Exception as error:
        print("[MikuMikuToon] failed to register property %s: %s" % (name, error))
        return False


CHECK_PROPS = ("mmt_mode", "mmt_edge_scale", "mmt_auto_exposure",
               "mmt_detail_normal", "mmt_detail_strength",
               "mmt_detail_scale", "mmt_detail_gain",
               "mmt_material_slots_open", "mmt_advanced_open", "mmt_rim_light_mask",
                                       "mmt_shadow_toon", "mmt_shadow_color", "mmt_shadow_threshold", "mmt_shadow_softness", "mmt_shadow_sss", "mmt_shadow_face", "mmt_cycles_toon", 
                                        "mmt_glow_color")


def check_registration():
    missing = []
    detail = {}

    panel = getattr(bpy.types, "MIKUMIKUTOON_PT_panel", None)
    detail["panel class"] = panel is not None
    if panel is None:
        missing.append("the panel class MIKUMIKUTOON_PT_panel was not registered")
    else:
        detail["sidebar tab"] = getattr(panel, "bl_category", None)
        detail["space / region"] = "%s / %s" % (getattr(panel, "bl_space_type", "?"),
                                           getattr(panel, "bl_region_type", "?"))
        if not detail["sidebar tab"]:
            missing.append("the panel has no bl_category (it will not appear in any sidebar tab)")
        if detail["space / region"] != "VIEW_3D / UI":
            missing.append("the panel is not in the 3D view sidebar (it is in %s)"
                           % detail["space / region"])


    wanted_ops = ("one_click", "apply_preset", "set_edge_width", "set_eye_shadow",
                  "add_glow", "remove_glow", "glow_look", "set_sphere_add",
                  "set_detail", "cycles_overlap",
                  "material_match", "see_through", "see_through_off")
    ops = [op for op in wanted_ops if _has(bpy.ops.mikumikutoon, op)]
    detail["operator"] = ops
    detail["all operators present"] = len(ops) == len(wanted_ops)
    if "one_click" not in ops:
        missing.append("the operator mikumikutoon.one_click was not registered (the 'Toon Shading' button will not work)")


    props = [name for name in CHECK_PROPS if _has(bpy.types.Scene, name)]
    detail["scene property"] = props
    detail["all scene properties present"] = len(props) == len(CHECK_PROPS)
    for name in CHECK_PROPS:
        if name not in props:
            missing.append("the scene property %s was not registered (its row disappears from the panel)" % name)


    detail["material name property group"] = _has(bpy.types.Scene, "mmt_material_props")
    if not detail["material name property group"]:
        missing.append("the scene property mmt_material_props was not registered (the material name list will not work)")


    mounted = any(getattr(handler, "__name__", "") == "before_render"
                  for handler in bpy.app.handlers.render_pre)
    detail["render pre-handler"] = mounted
    if not mounted:
        missing.append("there is no before_render on render_pre (the damage and the light sync will not run)")

    return missing, detail


def report_registration(force=False):
    missing, detail = check_registration()
    line = "[MikuMikuToon] self-check: %s" % ("all green" if not missing else
                                        "%d items are wrong" % len(missing))
    if not missing and not force:
        print(line + "| panel in 3D view N -> %s" % (detail.get("sidebar tab") or "?"))
        return True

    print("=" * 68)
    print("[MikuMikuToon] self-check report (v%s)" % _VERSION)
    print("-" * 68)
    print("  Blender        : %s" % bpy.app.version_string)
    print("  add-on module  : %s" % __file__)
    print("  panel class    : %s" % ("present" if detail["panel class"] else "MISSING"))
    if detail.get("sidebar tab"):
        print("  sidebar tab    : %r (3D view -> N -> this tab)" % detail["sidebar tab"])
    print("  panel location : %s" % detail.get("space / region", "?"))
    print("  operators      : %s (%s)"
          % (", ".join(detail["operator"]) or "NONE AT ALL",
             "complete" if detail["all operators present"] else "INCOMPLETE"))
    print("  scene props    : %s (%s)"
          % (", ".join(detail["scene property"]) or "NONE AT ALL",
             "complete" if detail["all scene properties present"] else "INCOMPLETE"))
    print("  render pre     : %s" % ("attached" if detail["render pre-handler"] else "NOT ATTACHED"))
    if missing:
        print("-" * 68)
        print("  problems:")
        for item in missing:
            print("    * %s" % item)
        print("-" * 68)
        print("  what to do (try these in order):")
        print("    1) Preferences -> Add-ons -> disable MikuMikuToon and enable it again;")
        print("    2) if that does not help, restart Blender (a running Blender does not reload add-on code);")
        print("    3) check **above** this report for a 'failed to register' line - that line is the root cause;")
        print("    4) copy everything from the first [MikuMikuToon] line down to here and send it to the author.")
    else:
        print("-" * 68)
        print("  everything is fine. If you still cannot see the panel in the UI:")
        print("    * the panel is in the **3D view** sidebar: press N and look for '%s' in the tab column;"
              % (detail.get("sidebar tab") or "Toon"))
        print("    * sidebar tabs can be collapsed or hidden; right-click the tab column or look at the arrow at the top of the sidebar;")
        print("    * make sure the current window is a 3D view, not the shader or compositor editor.")
    print("=" * 68)
    return not missing


_SELFCHECK_SCHEDULED = False


def _selfcheck_timer():
    try:
        report_registration()
    except Exception as error:
        print("[MikuMikuToon] the self-check itself raised (this does not affect normal use): %s" % error)
    return None


def schedule_selfcheck(delay=1.0):
    global _SELFCHECK_SCHEDULED
    if _SELFCHECK_SCHEDULED:
        return
    try:


        bpy.app.timers.register(_selfcheck_timer, first_interval=delay,
                                persistent=True)
        _SELFCHECK_SCHEDULED = True
    except Exception as error:

        print("[MikuMikuToon] cannot schedule the delayed self-check (%s), running it right away instead" % error)
        report_registration()


def register_scene_props():
    for name, kind, options in SCENE_PROPS:
        maker = {"Float": bpy.props.FloatProperty,
                 "Bool": bpy.props.BoolProperty,
                 "String": bpy.props.StringProperty,
                 "FloatVector": bpy.props.FloatVectorProperty,
                "Pointer": bpy.props.PointerProperty}[kind]
        try:
            prop = maker(**options)
        except Exception as error:
            print("[MikuMikuToon] failed to build property %s: %s" % (name, error))
            continue
        _register_prop(bpy.types.Scene, name, prop, _REGISTERED_PROPS)


def unregister_scene_props():

    for holder, name in reversed(list(_REGISTERED_PROPS)):
        try:
            delattr(holder, name)
        except Exception:
            pass
    del _REGISTERED_PROPS[:]

    for name, _kind, _options in SCENE_PROPS:
        if hasattr(bpy.types.Scene, name):
            try:
                delattr(bpy.types.Scene, name)
            except Exception:
                pass


WATERMARK_TEXT = mmt_watermark.WATERMARK_TEXT
_WATERMARK_TRIES = 2


def _watermark_path(scene):
    render = scene.render
    if render.is_movie_format or render.filepath.endswith(("/", "\\")):
        try:
            path = bpy.path.abspath(render.frame_path(frame=scene.frame_current))
        except Exception:
            return ""
    else:
        path = bpy.path.abspath(render.filepath)
    if not path:
        return ""
    if not path.lower().endswith(".png"):
        if render.image_settings.file_format != "PNG":
            return ""
        if not path.lower().endswith(".png"):
            path = path + ".png"
    return path


_VIDEO_EXTS = {
    "MPEG4": ".mp4",
    "MKV": ".mkv",
    "WEBM": ".webm",
    "QUICKTIME": ".mov",
    "AVI": ".avi",
    "MPEG1": ".mpg",
    "MPEG2": ".mpeg",
    "OGG": ".ogv",
}


def _video_path(scene):
    render = scene.render
    if not render.is_movie_format:
        return ""
    path = bpy.path.abspath(render.filepath)
    extension = _VIDEO_EXTS.get(getattr(getattr(render, "ffmpeg", None), "format", ""), "")
    if extension and not path.lower().endswith(extension):
        path = path + extension
    return path


def _watermark_video(path, tries=_WATERMARK_TRIES):
    if not path or not os.path.isfile(path):
        print("[MikuMikuToon] watermark video skipped: %s is not a file" % (path or "<empty>"), flush=True)
        return False
    if not mmt_watermark.find_ffmpeg():
        return mmt_watermark.write_sidecar(path, WATERMARK_TEXT, "ffmpeg not found")
    for _attempt in range(max(1, tries)):
        if mmt_watermark.mark_video(path, WATERMARK_TEXT):
            return True
    return mmt_watermark.write_sidecar(path, WATERMARK_TEXT, "video marking failed")


def _watermark_apply(path, tries=_WATERMARK_TRIES):
    try:
        if not path:
            return None
        absolute = bpy.path.abspath(path)
        if not absolute:
            return None
        ok = mmt_watermark.mark_file(absolute, WATERMARK_TEXT)
        print("[MikuMikuToon] watermark: %s -> %s" % (absolute, "ok" if ok else "skipped"))
        if ok:
            return None
    except Exception:
        return None
    if tries > 1:
        return 0.4
    return None


def after_render_complete(scene, *_args):
    if not toon_active(scene):
        try:
            disarm_credit_stamp(scene)
        except Exception:
            pass
        try:
            scene["mmt_credit_ready"] = False
        except Exception:
            pass
        return
    try:
        if _is_animation(scene):
            write_credit(bpy.context)
    except Exception as error:
        print("[MikuMikuToon] credit table skipped: %s" % error)
    try:
        video = _video_path(scene)
        if video:
            _watermark_video(video)
    except Exception:
        pass
    try:
        scene["mmt_credit_ready"] = True
    except Exception:
        pass
    try:
        still = getattr(scene, "frame_start", 0) == getattr(scene, "frame_end", 0)
        if not bpy.app.background and still:
            bpy.app.timers.register(credit_popup_timer, first_interval=0.3)
    except Exception as error:
        print("[MikuMikuToon] credit popup not scheduled: %s" % error)


def _is_animation(scene):
    """动画渲染（帧范围不是单帧）：逐帧处理很容易把渲染卡住，只在单帧时做。"""
    try:
        return int(getattr(scene, "frame_start", 0)) != int(getattr(scene, "frame_end", 0))
    except Exception:
        return False


def after_render(scene, _depsgraph=None):
    if _is_animation(scene):
        return
    if not toon_active(scene):
        disarm_credit_stamp(scene)
        return
    try:
        _watermark_apply(_watermark_path(scene))
    except Exception:
        pass
    try:
        write_credit(bpy.context)
    except Exception as error:
        print("[MikuMikuToon] credit table skipped: %s" % error)


def _stamp_scenes():
    """注册期间 bpy.data 是 _RestrictData，这里先走当前场景。"""
    scene = getattr(bpy.context, "scene", None)
    if scene is not None:
        return [scene]
    try:
        return list(bpy.data.scenes)
    except Exception:
        return []


def arm_credit_stamp():
    """把署名直接写进每个场景的 render 设置。

    stamp 本来就存在 scene.render 里，只要这里写上，
    即使渲染前处理器没跑，保存时也会烧进图片。
    """
    armed = 0
    report = None
    try:
        report = mmt_integrity.verify()
    except Exception as error:
        print("[MikuMikuToon] credit stamp state unknown: %s" % error)
    for scene in _stamp_scenes():
        try:
            if apply_credit_stamp(scene, report) and toon_active(scene):
                armed += 1
        except Exception as error:
            print("[MikuMikuToon] credit stamp skipped on %s: %s" % (getattr(scene, "name", "?"), error))
    if armed:
        print("[MikuMikuToon] credit stamp armed on %d scene(s): %s" % (armed, credit_note(report)))
    return armed


def fix_engine_load(*_args):
    """Opening a file that another Blender version saved can leave an engine name this build rejects."""
    try:
        arm_credit_stamp()
    except Exception as error:
        print("[MikuMikuToon] credit stamp arm failed: %s" % error)
    try:
        for scene in bpy.data.scenes:
            mmt_compat.fix_engine(scene)
    except Exception as error:
        print("[MikuMikuToon] engine check skipped:", error)


if hasattr(bpy.app.handlers, "persistent"):
    fix_engine_load = bpy.app.handlers.persistent(fix_engine_load)



def _other_copy_active():
    mine = __package__ or ""
    for handler in bpy.app.handlers.render_pre:
        module = getattr(handler, "__module__", "") or ""
        if module.endswith("mmt_cycles") and not module.startswith(mine):
            return module
    return ""


def register():

    mmt_i18n.register(__name__)
    _register_classes(CLASSES, "class", _REGISTERED_CLASSES)

    _register_classes(mmt_names.CLASSES, "material names class", _REGISTERED_CLASSES)


    unregister_scene_props()
    register_extra_props()
    register_scene_props()
    mmt_glowsrc.register_props()
    from . import mmt_update
    mmt_update.start()

    other = _other_copy_active()
    if other:
        print("[MikuMikuToon] another copy is already running (%s) - the two will fight over the same materials; disable one of them" % other)
    bpy.app.handlers.load_post.append(mmt_shading.shadow_load_post)
    bpy.app.handlers.load_post.append(mmt_detail.detail_load_post)
    bpy.app.handlers.load_post.append(mmt_cycles.load_post)
    bpy.app.handlers.load_post.append(fix_engine_load)
    bpy.app.handlers.load_post.append(_engine_load_post)
    bpy.app.handlers.render_pre.append(mmt_cycles.render_pre)
    watch_events_start()
    for handler, bucket in (
            (before_render, bpy.app.handlers.render_pre),
            (after_render, bpy.app.handlers.render_post),
            (after_render_complete, bpy.app.handlers.render_complete)):
        if handler not in bucket:
            bucket.append(handler)

    bpy.app.timers.register(_watchdog_timer, first_interval=WATCH_INTERVAL, persistent=True)

    try:
        arm_credit_stamp()
    except Exception as error:
        print("[MikuMikuToon] credit stamp arm failed at register: %s" % error)
    if not bpy.app.timers.is_registered(arm_credit_stamp):
        bpy.app.timers.register(arm_credit_stamp, first_interval=0.2)

    report_integrity(INTEGRITY)
    report_registration()

    schedule_selfcheck()


def unregister():
    from . import mmt_update
    mmt_update.stop()
    mmt_i18n.unregister(__name__)
    try:
        mmt_glowsrc.unregister_props()
    except Exception:
        pass
    unregister_scene_props()
    _unregister_classes(CLASSES, "class")

    _unregister_classes(mmt_names.CLASSES, "material names class")
    del _REGISTERED_CLASSES[:]

    if bpy.app.timers.is_registered(mmt_shading.shadow_light_poll):
        bpy.app.timers.unregister(mmt_shading.shadow_light_poll)
    watch_events_stop()
    for handler in list(bpy.app.handlers.load_post):
        if handler is _engine_load_post:
            bpy.app.handlers.load_post.remove(handler)
    for handler in list(bpy.app.handlers.load_post):
        if handler is mmt_shading.shadow_load_post:
            bpy.app.handlers.load_post.remove(handler)
        if handler is mmt_cycles.load_post:
            bpy.app.handlers.load_post.remove(handler)
        if handler is mmt_detail.detail_load_post:
            bpy.app.handlers.load_post.remove(handler)
        if handler is fix_engine_load:
            bpy.app.handlers.load_post.remove(handler)
    for handler in list(bpy.app.handlers.render_pre):
        if handler is before_render:
            bpy.app.handlers.render_pre.remove(handler)
        if handler is mmt_cycles.render_pre:
            bpy.app.handlers.render_pre.remove(handler)
    for handler in list(bpy.app.handlers.render_post):
        if handler is after_render:
            bpy.app.handlers.render_post.remove(handler)
    for handler in list(bpy.app.handlers.render_complete):
        if handler is after_render_complete:
            bpy.app.handlers.render_complete.remove(handler)
    if bpy.app.timers.is_registered(_watchdog_timer):
        bpy.app.timers.unregister(_watchdog_timer)


_OFFMAIN_REPORTED = set()


def report_offmain_skip(target):
    try:
        report = mmt_integrity.verify()
    except Exception as error:
        print("[MikuMikuToon] the read-only pre-render check failed: %s" % error)
        return
    state = report["state"]
    if state in _OFFMAIN_REPORTED:
        return
    _OFFMAIN_REPORTED.add(state)
    print("[MikuMikuToon] the pre-render handler is running on the render job thread (GUI render, scene %s): it writes nothing at all this time (see mmt_compat.off_main_thread)."
          % getattr(target, "name", "?"))
    print("[MikuMikuToon]     the light is kept up to date by the depsgraph watch and the damage by the main-thread watchdog (one tick every %.2f s); integrity: %s (%s)" % (WATCH_INTERVAL, state, report["reason"]))


def _persistent(function):
    persistent = getattr(bpy.app.handlers, "persistent", None)
    if persistent is None:
        print("[MikuMikuToon] this Blender has no bpy.app.handlers.persistent; the pre-render handler does not survive a factory reset (opening the Toon panel re-attaches it)")
        return function
    return persistent(function)


#: Our own msgbus owner.  ``bpy.context.window_manager`` is a struct every other
#: add-on also subscribes on, so ``clear_by_owner`` on it would wipe their watches
#: together with ours.  A private sentinel keeps the subscription, and only that
#: subscription, ours to clear.
_WATCH_OWNER = object()

_WATCH_EVENTS = {"engine": False, "depsgraph": False, "owner": None}


def _engine_notify():
    """msgbus callback: ``RenderSettings.engine`` was written."""
    try:
        mmt_cycles.engine_changed()
    except Exception as error:
        print("[MikuMikuToon] engine watch failed: %s" % error)


def _subscribe_engine():
    """Watch ``RenderSettings.engine`` through msgbus (3.6+ has subscribe_rna)."""
    if _WATCH_EVENTS["engine"]:
        return True
    msgbus = getattr(bpy, "msgbus", None)
    if msgbus is None or not hasattr(msgbus, "subscribe_rna"):
        return False
    try:
        msgbus.subscribe_rna(key=(bpy.types.RenderSettings, "engine"),
                             owner=_WATCH_OWNER, args=(), notify=_engine_notify)
    except Exception as error:
        print("[MikuMikuToon] msgbus engine watch unavailable (%s); the 1.0 s timer stays as the fallback" % error)
        return False
    _WATCH_EVENTS["engine"] = True
    _WATCH_EVENTS["owner"] = _WATCH_OWNER
    return True


def _unsubscribe_engine():
    owner = _WATCH_EVENTS.get("owner")
    _WATCH_EVENTS["engine"] = False
    _WATCH_EVENTS["owner"] = None
    msgbus = getattr(bpy, "msgbus", None)
    if msgbus is None or owner is None:
        return
    try:
        msgbus.clear_by_owner(owner)
    except Exception:
        pass


@_persistent
def watch_light_pre(scene, depsgraph=None):
    """Pre-depsgraph live uniform push + World tag: 0-frame lag, zero recompile."""
    try:
        if scene is None or getattr(scene, "render", None) is None:
            return
        if _job_running("RENDER"):
            return
        mmt_shading.write_live_light_pre(scene)
    except Exception:
        pass


@_persistent
def watch_changes(scene, depsgraph=None):
    """Event driven replacement for the 0.5 s light timer and the 1.0 s engine timer.

    The depsgraph fires on every real edit, and both things the plugin used to
    poll for are visible in it: a LIGHT edit moves the cartoon terminator in the
    same frame, and an engine write retargets the toon group in the same frame.
    A scene standing still therefore wakes Python not at all.  Nothing here
    writes unless ``_write_light``'s own direction cache or the engine cache says
    something actually changed, so the handler cannot loop on its own output.
    """
    try:
        if scene is None or getattr(scene, "render", None) is None:
            return
        if _job_running("RENDER"):
            return
        if depsgraph is not None and mmt_shading.light_edit(depsgraph):
            # the T4 rim reads the same light vector, so this write is no longer
            # tied to Shadow Toon; the direction cache in _write_light() keeps an
            # edit that does not move the light from touching anything.
            mmt_shading._write_light(scene)
        mmt_cycles.engine_changed(scene)
    except Exception as error:
        print("[MikuMikuToon] change watch skipped: %s" % error)


def watch_events_start():
    """Install the event watches; register the old timers only where they are needed."""
    pre = getattr(bpy.app.handlers, "depsgraph_update_pre", None)
    if pre is not None and watch_light_pre not in pre:
        pre.append(watch_light_pre)
    handlers = getattr(bpy.app.handlers, "depsgraph_update_post", None)
    if handlers is not None:
        if watch_changes not in handlers:
            handlers.append(watch_changes)
        _WATCH_EVENTS["depsgraph"] = True
    else:
        print("[MikuMikuToon] this Blender has no depsgraph handler: the light falls back to the pre-render hook and the watchdog")
    if not _subscribe_engine():
        try:
            bpy.app.timers.register(mmt_cycles.engine_poll, first_interval=1.0, persistent=True)
        except Exception as error:
            print("[MikuMikuToon] failed to start the engine watcher: %s" % error)


def watch_events_stop():
    pre = getattr(bpy.app.handlers, "depsgraph_update_pre", None)
    if pre is not None:
        for handler in list(pre):
            if handler is watch_light_pre:
                pre.remove(handler)
    handlers = getattr(bpy.app.handlers, "depsgraph_update_post", None)
    if handlers is not None:
        for handler in list(handlers):
            if handler is watch_changes:
                handlers.remove(handler)
    _WATCH_EVENTS["depsgraph"] = False
    _unsubscribe_engine()
    for timer in (mmt_cycles.engine_poll, mmt_shading.shadow_light_poll):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)


@_persistent
def _engine_load_post(*_args):
    """msgbus subscriptions do not survive a file load: put the watch back.

    The stale subscription is dropped first, otherwise subscribing again would run
    ``engine_changed`` twice for every switch.  The fallback timer only stays when
    the subscription really failed.
    """
    _unsubscribe_engine()
    if _subscribe_engine():
        if bpy.app.timers.is_registered(mmt_cycles.engine_poll):
            bpy.app.timers.unregister(mmt_cycles.engine_poll)
        return
    if bpy.app.timers.is_registered(mmt_cycles.engine_poll):
        return
    try:
        bpy.app.timers.register(mmt_cycles.engine_poll, first_interval=1.0, persistent=True)
    except Exception as error:
        print("[MikuMikuToon] failed to restore the engine watcher: %s" % error)


@_persistent
def before_render(scene=None, *args, **kwargs):
    from . import mmt_update
    try:
        if __name__ not in bpy.context.preferences.addons:
            return
        target = scene if scene is not None else bpy.context.scene
        if target is None or getattr(target, "render", None) is None:
            print("[MikuMikuToon] pre-render handler skipped: no scene available (scene=%r)" % (target,))
            return


        try:
            strips = mmt_compat.sequencer_strips(target)
            if strips:
                print("[MikuMikuToon] this render goes through the Video Sequencer (%d strips: %s): "
                      "the compositor is skipped, so glow will not show up"
                      % (len(strips), ", ".join(strips)))
        except Exception as error:
            print("[MikuMikuToon] failed to check the sequencer before the render: %s" % error)


        if mmt_compat.off_main_thread():
            report_offmain_skip(target)
            return


        try:
            from . import mmt_shading
            mmt_shading.shadow_light_poll()
        except Exception as error:
            print("[MikuMikuToon] light sync before the render failed: %s" % error)
        report = mmt_integrity.verify()
        try:
            if apply_credit_stamp(target, report):
                print("[MikuMikuToon] credit stamp burned into the render: %s"
                      % credit_note(report))
        except Exception as error:
            print("[MikuMikuToon] failed to write the credit stamp: %s" % error)

        try:
            print("[MikuMikuToon] image damage: %s" % mmt_damage.enforce(target, report))
            try:
                outdated = mmt_update.minimum()
                if outdated is not None:
                    wanted_text = ".".join(str(part) for part in outdated)
                    print("[MikuMikuToon] %s" % mmt_damage.force(
                        target, "version %s is older than %s" % (_VERSION, wanted_text)))
            except Exception as error:
                print("[MikuMikuToon] version damage skipped: %s" % error)
        except Exception as error:
            print("[MikuMikuToon] damage handling failed: %s" % error)
        if report["state"] != mmt_integrity.STATE_OK:
            print("[MikuMikuToon]     reason: %s" % report["reason"])
    except Exception as error:
        print("[MikuMikuToon] pre-render handling failed: %s" % error)


#: Idle cadence of the integrity watchdog.  The light no longer lives in this
#: timer (the depsgraph watch writes it) and the manifest check does not need
#: sub-second resolution, so a still scene is allowed to sleep.
WATCH_INTERVAL = 2.0

#: Cadence while a render job is running, where the tick is cheap and useful.
WATCH_BUSY = 0.25

_WATCH = {"ticks": 0, "shadow": {}, "damage_state": None, "last_report": 0.0,
          "report": None, "verify_time": -1.0}


WATCH_VERIFY_GAP = 30.0


def _clock():
    return time.monotonic()


def _job_running(job_type):
    try:
        return bool(bpy.app.is_job_running(job_type))
    except Exception:
        return True


def _watchdog_report(message):
    import time
    now = time.monotonic()
    if now - _WATCH["last_report"] < 2.0:
        return
    _WATCH["last_report"] = now
    print(message)


def _watchdog_tick():
    if __name__ not in bpy.context.preferences.addons:
        return

    if _job_running("RENDER"):
        return
    scenes = [scene for scene in bpy.data.scenes
              if scene is not None and getattr(scene, "render", None) is not None]
    if not scenes:
        return
    _WATCH["ticks"] += 1

    for scene in scenes:


        try:
            if clear_legacy_credit(scene):
                _watchdog_report("[MikuMikuToon] watchdog: cleared the credit stamp left by an older version in scene %s"
                                 % scene.name)
        except Exception as error:
            print("[MikuMikuToon] watchdog: failed to clear the old credit: %s" % error)
        try:
            if not toon_active(scene) and disarm_credit_stamp(scene):
                _watchdog_report("[MikuMikuToon] watchdog: removed the credit stamp from scene %s (toon shading is off)"
                                 % scene.name)
        except Exception as error:
            print("[MikuMikuToon] watchdog: failed to remove the credit stamp: %s" % error)
    try:
        clock = _clock()
        cached = _WATCH.get("report")
        if cached is not None and clock - _WATCH.get("verify_time", -1.0) < WATCH_VERIFY_GAP:
            report = cached
        else:
            report = mmt_integrity.verify()
            _WATCH["report"] = report
            _WATCH["verify_time"] = clock
    except Exception as error:
        print("[MikuMikuToon] watchdog: the integrity check failed: %s" % error)
        return
    state = report["state"]
    changed = state != _WATCH["damage_state"]
    _WATCH["damage_state"] = state
    want = mmt_damage.should_damage(report)
    for scene in scenes:
        try:
            have = mmt_damage.find_node(scene) is not None
            if want == have and not changed:
                continue
            detail = mmt_damage.enforce(scene, report)
        except Exception as error:
            print("[MikuMikuToon] watchdog: damage handling failed: %s" % error)
            continue
        if changed:
            print("[MikuMikuToon] watchdog: %s" % detail)
    if changed and state != mmt_integrity.STATE_OK:
        print("[MikuMikuToon]     reason: %s" % report["reason"])


def _watchdog_timer():
    busy = True
    try:
        busy = _job_running("RENDER")
        _watchdog_tick()
    except Exception as error:
        print("[MikuMikuToon] the watchdog tick raised (it will retry on the next tick): %s" % error)
    return WATCH_BUSY if busy else WATCH_INTERVAL

