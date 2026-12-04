import contextlib
import os

import bpy

from . import mmt_compat
from . import mmt_layout, mmt_glowsrc
from . import mmt_progress as _progress

GLOW_GROUP = "MikuMikuToon_Glow"
GLOW_PREFIX = "MMT_GLOW"

SCENE_TREE_FLAG = mmt_compat.TREE_FLAG

GLOW_STRENGTH = 0.55
GLOW_THRESHOLD = 0.80
GLOW_KNEE = 0.18
GLOW_PRE_GAIN = 3.2
GLOW_WIDE_SIZE = 9
GLOW_MID_SIZE = 5
GLOW_CORE_SIZE = 2
GLOW_CORE_RATIO = 0.20
GLOW_MID_RATIO = 0.52
GLOW_CLAMP_MAX = 4.5
GLOW_SATURATION = 1.05
GLOW_TINT = (1.0, 0.985, 0.94, 1.0)

GLOW_QUALITY = "MEDIUM"
GLOW_MODE = "BLOOM"


GLOW_CANVAS = 1.0

SCENE_DEVICE_FLAG = "mikumikutoon_glow_device"

GLOW_AURA_SPREAD = 7.0
GLOW_AURA_WEIGHT = 0.25
GLOW_AURA_FLOOR = 0.25
GLOW_AURA_TINT = (0.98, 0.96, 1.0, 1.0)

GLOW_HALO_TARGET = 0.06
GLOW_STRENGTH_MIN = 0.03
GLOW_STRENGTH_MAX = 0.80
GLOW_LOOK_FACTOR = 2.0
GLOW_LOOK_MIN = 0.05

GLOW_MEASURE_RES = 192


EXPOSURE_MEASURE_RES = 128
EXPOSURE_MEASURE_SAMPLES = 4

PROBE_SAMPLES = 8
EXPOSURE_TRIGGER = 0.25
EXPOSURE_STOP = 0.03
EXPOSURE_STEP = 0.05
EXPOSURE_FLOOR = 0.35
EXPOSURE_ROUNDS = 4
GLOW_MEASURE_MARGIN = 2
GLOW_ITERATIONS = 3


STRUCTURAL_NODES = {"CompositorNodeRLayers", "CompositorNodeComposite",
                    "NodeGroupOutput", "NodeGroupInput", "NodeReroute",
                    "CompositorNodeViewer", "CompositorNodeOutputFile"}


def _glare_node(nodes, label, size, location):
    node = nodes.new("CompositorNodeGlare")
    node.name = "%s_%s" % (GLOW_PREFIX, label)
    node.label = label
    node.location = location


    mmt_compat.set_value(node, "glare_type", GLOW_MODE)
    for socket_name, value in (("Type", GLOW_MODE.title()),
                               ("Quality", GLOW_QUALITY.title()),
                               ("Threshold", 0.0), ("Smoothness", 0.15),
                               ("Clamp", True), ("Maximum", GLOW_CLAMP_MAX),
                               ("Strength", 1.0),
                               ("Saturation", GLOW_SATURATION),
                               ("Tint", (1.0, 1.0, 1.0, 1.0)),
                               ("Size", float(size) / 9.0)):
        socket = node.inputs.get(socket_name)
        if socket is None:
            continue
        try:
            socket.default_value = value
        except Exception as error:
            print("[MikuMikuToon] cannot set the Glare socket %s: %s" % (socket_name, error))
    mmt_compat.set_value(node, "quality", GLOW_QUALITY)
    mmt_compat.set_value(node, "mix", 0.0)
    mmt_compat.set_value(node, "threshold", 0.0)
    mmt_compat.set_value(node, "size", int(size))
    mmt_compat.set_value(node, "Type", GLOW_MODE)
    mmt_compat.set_value(node, "Quality", GLOW_QUALITY)


    for name, value in (("Threshold", 0.0), ("Smoothness", 0.15),
                        ("Clamp", True), ("Maximum", GLOW_CLAMP_MAX),
                        ("Saturation", GLOW_SATURATION), ("Strength", 1.0), ("Fade", 1.0),
                        ("Color Modulation", 0.25)):
        if mmt_compat.has(node, name):
            mmt_compat.set_value(node, name, value)
    tint = mmt_compat.socket_in(node, "Tint", "RGBA")
    if tint is not None:
        tint.default_value = (1.0, 1.0, 1.0, 1.0)
    return node


def _scale_node(nodes, label, title, location, factor):
    node = nodes.new("CompositorNodeScale")
    node.name = "%s_%s" % (GLOW_PREFIX, label)
    node.label = title
    node.location = location
    if mmt_compat.has(node, "space"):
        mmt_compat.set_value(node, "space", "RELATIVE")
    else:
        menu = node.inputs.get("Type")
        for candidate in ("RELATIVE", "Relative"):
            try:
                menu.default_value = candidate
                break
            except Exception:
                continue
    for name in ("X", "Y"):
        socket = node.inputs.get(name)
        if socket is None:
            continue
        try:
            socket.default_value = float(factor)
        except Exception as error:
            print("[MikuMikuToon] cannot set the Scale node %s: %s" % (name, error))
    return node


def _duplicate_sockets(group):
    try:
        if hasattr(group, "interface"):
            names = [item.name for item in group.interface.items_tree]
        else:
            names = [socket.name for socket in list(group.inputs) + list(group.outputs)]
    except Exception:
        return False
    return len(names) != len(set(names))


def glow_group():
    group = bpy.data.node_groups.get(GLOW_GROUP)

    if (group is not None and len(group.nodes)
            and group.nodes.get("%s_soft" % GLOW_PREFIX) is not None
            and group.nodes.get("%s_genshin_pyramid" % GLOW_PREFIX) is not None
            and group.nodes.get("%s_hdr_boost" % GLOW_PREFIX) is not None
            and not _duplicate_sockets(group)):
        return group
    existing_in = set()
    existing_out = set()
    if group is not None:
        for node in list(group.nodes):
            group.nodes.remove(node)
        if _duplicate_sockets(group):
            for side in ("INPUT", "OUTPUT"):
                try:
                    mmt_compat.clear_group_sockets(group, side)
                except Exception as error:
                    log("cannot clear the glow group sockets (%s): %s" % (side, error))
        else:
            existing_in = {s.name for s in mmt_compat.group_sockets(group, "INPUT")}
            existing_out = {s.name for s in mmt_compat.group_sockets(group, "OUTPUT")}
    if group is None:
        group = bpy.data.node_groups.new(GLOW_GROUP, "CompositorNodeTree")
    for name, kind in (("Image", "NodeSocketColor"), ("Emission", "NodeSocketColor"),
                       ("Strength", "NodeSocketFloat"), ("Threshold", "NodeSocketFloat"),
                       ("Size", "NodeSocketFloat"), ("Aura", "NodeSocketFloat"),
                       ("Gain", "NodeSocketFloat"), ("Tint", "NodeSocketColor"),
                       ("Brightness", "NodeSocketFloat")):
        if name not in existing_in:
            mmt_compat.add_group_socket(group, name, "INPUT", kind)
    if "Glow" not in existing_out:
        mmt_compat.add_group_socket(group, "Glow", "OUTPUT", "NodeSocketColor")
    defaults = {"Strength": GLOW_STRENGTH, "Threshold": GLOW_THRESHOLD,
                "Size": float(GLOW_WIDE_SIZE), "Aura": GLOW_AURA_WEIGHT,
                "Gain": 1.0, "Brightness": 1.0}
    for socket in mmt_compat.group_sockets(group, "INPUT"):
        if socket.name in defaults and hasattr(socket, "default_value"):
            socket.default_value = defaults[socket.name]
        elif socket.name == "Tint" and hasattr(socket, "default_value"):
            socket.default_value = (1.0, 1.0, 1.0, 1.0)

    nodes, links = group.nodes, group.links
    source = nodes.new("NodeGroupInput")
    source.location = (-1000, 0)
    sink = nodes.new("NodeGroupOutput")
    sink.location = (900, 0)


    small = GLOW_CANVAS < 0.999
    small_image = small_emit = canvas_up = None
    if small:
        small_image = _scale_node(nodes, "canvas_dn", "canvas downsample", (-1000, -460),
                                  GLOW_CANVAS)
        links.new(source.outputs["Image"], small_image.inputs["Image"])
        small_emit = _scale_node(nodes, "canvas_emit", "emission downsample", (-1000, -620),
                                 GLOW_CANVAS)
        links.new(source.outputs["Emission"], small_emit.inputs["Image"])
        canvas_up = _scale_node(nodes, "canvas_up", "glow upsample", (620, -460),
                                1.0 / GLOW_CANVAS)
    image_in = small_image.outputs["Image"] if small else source.outputs["Image"]
    emit_in = small_emit.outputs["Image"] if small else source.outputs["Emission"]


    gain_fill = mmt_compat.new_node(nodes, "CompositorNodeCombineColor", "ShaderNodeCombineColor")
    gain_fill.name = "%s_gain_color" % GLOW_PREFIX
    gain_fill.label = "Gain"
    gain_fill.location = (-820, 900)
    if mmt_compat.has(gain_fill, "mode"):
        try:
            gain_fill.mode = "RGB"
        except Exception:
            pass

    channels = [gain_fill.inputs.get(name) for name in ("Red", "Green", "Blue")]
    if any(item is None for item in channels):
        channels = [socket for socket in gain_fill.inputs if socket.type == "VALUE"][:3]
    for socket in channels:
        if socket is not None:
            links.new(source.outputs["Gain"], socket)
    gained, gained_a, gained_b, gained_out = mmt_compat.mix_node(group, "MULTIPLY", 1.0)
    gained.name = "%s_gain" % GLOW_PREFIX
    gained.label = "Emission x Gain"
    gained.location = (-620, 880)
    links.new(emit_in, gained_a)
    fill_out = mmt_compat.socket_out(gain_fill)
    if fill_out is None:
        raise RuntimeError("no usable Combine Color node in the compositor")
    links.new(fill_out, gained_b)


    # Genshin Impact / Unity URP Bloom prefilter:
    # br = max(R, G, B) -> quadratic soft-knee -> RGB * (max(soft, br - T) / max(br, 1e-4))
    # Using MaxRGB (not Rec.709 luma) keeps vivid blue/pink/gold anime highlights
    # glowing with full saturation while skin & dark shadows stay clean.
    def _gmath(label, operation, value=None, location=(-820, -320)):
        node = mmt_compat.new_node(nodes, "CompositorNodeMath", "ShaderNodeMath")
        node.name = "%s_%s" % (GLOW_PREFIX, label)
        node.label = label
        node.operation = operation
        node.location = location
        if value is not None and len(node.inputs) > 1:
            node.inputs[1].default_value = value
        return node

    sep_br = mmt_compat.new_node(nodes, "CompositorNodeSeparateColor", "ShaderNodeSeparateColor")
    sep_br.name = "%s_maxrgb_sep" % GLOW_PREFIX
    sep_br.label = "MaxRGB separate"
    sep_br.location = (-1080, -320)
    if mmt_compat.has(sep_br, "mode"):
        try:
            sep_br.mode = "RGB"
        except Exception:
            pass
    sep_in = mmt_compat.socket_in(sep_br, "Image") or mmt_compat.socket_in(sep_br, "Color") or sep_br.inputs[0]
    links.new(image_in, sep_in)
    br_rg = _gmath("maxrgb_rg", "MAXIMUM", location=(-940, -320))
    links.new(sep_br.outputs[0], br_rg.inputs[0])
    links.new(sep_br.outputs[1], br_rg.inputs[1])
    br_max = _gmath("maxrgb", "MAXIMUM", location=(-800, -320))
    links.new(br_rg.outputs[0], br_max.inputs[0])
    links.new(sep_br.outputs[2], br_max.inputs[1])
    luma_out = br_max.outputs[0]

    # Exact Unity URP quadratic soft-knee:
    # rq = clamp(br - (T - knee), 0, 2*knee); soft = (0.25/knee) * rq^2; contrib = max(soft, br - T)
    knee_lo = _gmath("knee_lo", "SUBTRACT", GLOW_KNEE, (-780, -480))
    links.new(source.outputs["Threshold"], knee_lo.inputs[0])

    rq_raw = _gmath("knee_rq_raw", "SUBTRACT", location=(-620, -480))
    links.new(luma_out, rq_raw.inputs[0])
    links.new(knee_lo.outputs[0], rq_raw.inputs[1])
    rq_pos = _gmath("knee_rq_pos", "MAXIMUM", 0.0, (-480, -480))
    links.new(rq_raw.outputs[0], rq_pos.inputs[0])
    rq_cap = _gmath("knee_rq_cap", "MINIMUM", 2.0 * GLOW_KNEE, (-340, -480))
    links.new(rq_pos.outputs[0], rq_cap.inputs[0])

    soft_sq = _gmath("knee_sq", "MULTIPLY", location=(-200, -480))
    links.new(rq_cap.outputs[0], soft_sq.inputs[0])
    links.new(rq_cap.outputs[0], soft_sq.inputs[1])
    soft_part = _gmath("knee_part", "MULTIPLY", 0.25 / max(GLOW_KNEE, 1e-4), (-60, -480))
    links.new(soft_sq.outputs[0], soft_part.inputs[0])

    hard_raw = _gmath("hard_raw", "SUBTRACT", location=(-620, -320))
    links.new(luma_out, hard_raw.inputs[0])
    links.new(source.outputs["Threshold"], hard_raw.inputs[1])

    contrib = _gmath("contrib", "MAXIMUM", location=(-60, -320))
    links.new(soft_part.outputs[0], contrib.inputs[0])
    links.new(hard_raw.outputs[0], contrib.inputs[1])

    safe_luma = _gmath("safe_luma", "MAXIMUM", 1e-4, (-200, -200))
    links.new(luma_out, safe_luma.inputs[0])
    ratio = _gmath("luma_ratio", "DIVIDE", location=(80, -320))
    links.new(contrib.outputs[0], ratio.inputs[0])
    links.new(safe_luma.outputs[0], ratio.inputs[1])
    ratio_boost = _gmath("hdr_boost", "MULTIPLY", GLOW_PRE_GAIN, (160, -320))
    links.new(ratio.outputs[0], ratio_boost.inputs[0])
    ratio_cap = _gmath("luma_ratio_cap", "MINIMUM", 6.0, (260, -320))
    links.new(ratio_boost.outputs[0], ratio_cap.inputs[0])

    ratio_fill = mmt_compat.new_node(nodes, "CompositorNodeCombineColor", "ShaderNodeCombineColor")
    ratio_fill.name = "%s_ratio_color" % GLOW_PREFIX
    ratio_fill.label = "Extract Scale"
    ratio_fill.location = (320, -320)
    if mmt_compat.has(ratio_fill, "mode"):
        try:
            ratio_fill.mode = "RGB"
        except Exception:
            pass
    r_ch = [ratio_fill.inputs.get(name) for name in ("Red", "Green", "Blue")]
    if any(item is None for item in r_ch):
        r_ch = [socket for socket in ratio_fill.inputs if socket.type == "VALUE"][:3]
    for socket in r_ch:
        if socket is not None:
            links.new(ratio_cap.outputs[0], socket)

    floor, floor_a, floor_b, floor_out = mmt_compat.mix_node(group, "MULTIPLY", 1.0)
    floor.name = "%s_luma_extract" % GLOW_PREFIX
    floor.label = "RGB x Genshin soft-knee"
    floor.location = (460, -320)
    links.new(image_in, floor_a)
    links.new(mmt_compat.socket_out(ratio_fill), floor_b)

    src, src_a, src_b, src_out = mmt_compat.mix_node(group, "ADD", 1.0)
    src.name = "%s_source" % GLOW_PREFIX
    src.label = "emission x gain + highlight"
    src.location = (-420, -180)
    links.new(floor_out, src_a)
    links.new(gained_out, src_b)


    tinted_src, tinted_a, tinted_b, tinted_out = mmt_compat.mix_node(group, "MULTIPLY", 1.0)
    tinted_src.name = "%s_tint" % GLOW_PREFIX
    tinted_src.label = "glow colour"
    tinted_src.location = (-300, -180)
    links.new(src_out, tinted_a)
    links.new(source.outputs["Tint"], tinted_b)

    bright_fill = mmt_compat.new_node(nodes, "CompositorNodeCombineColor", "ShaderNodeCombineColor")
    bright_fill.name = "%s_brightness" % GLOW_PREFIX
    bright_fill.label = "Brightness"
    bright_fill.location = (-480, -120)
    if mmt_compat.has(bright_fill, "mode"):
        try:
            bright_fill.mode = "RGB"
        except Exception:
            pass
    bright_channels = [bright_fill.inputs.get(name) for name in ("Red", "Green", "Blue")]
    if any(item is None for item in bright_channels):
        bright_channels = [socket for socket in bright_fill.inputs if socket.type == "VALUE"][:3]
    for socket in bright_channels:
        if socket is not None:
            links.new(source.outputs["Brightness"], socket)

    brightened, bright_a, bright_b, bright_out = mmt_compat.mix_node(group, "MULTIPLY", 1.0)
    brightened.name = "%s_brighten" % GLOW_PREFIX
    brightened.label = "glow brightness"
    brightened.location = (-160, -180)
    links.new(tinted_out, bright_a)
    links.new(bright_fill.outputs[0], bright_b)
    src_out = bright_out

    # True 3-scale Genshin GPU Bloom pyramid (Tight Core + Mid Halo + Wide Veil)
    # 100% hardware BLOOM — zero CPU Blur, silky scatter & tight jewel core.
    scale = mmt_compat.new_node(nodes, "CompositorNodeMath", "ShaderNodeMath")
    scale.name = "%s_size" % GLOW_PREFIX
    scale.label = "wide size (Size / 9)"
    scale.operation = "MULTIPLY"
    scale.location = (-820, 320)
    scale.inputs[1].default_value = 1.0 / 9.0
    links.new(source.outputs["Size"], scale.inputs[0])

    scale_mid = mmt_compat.new_node(nodes, "CompositorNodeMath", "ShaderNodeMath")
    scale_mid.name = "%s_mid_size" % GLOW_PREFIX
    scale_mid.label = "mid size (0.52)"
    scale_mid.operation = "MULTIPLY"
    scale_mid.location = (-820, 160)
    scale_mid.inputs[1].default_value = GLOW_MID_RATIO / 9.0
    links.new(source.outputs["Size"], scale_mid.inputs[0])

    scale_core = mmt_compat.new_node(nodes, "CompositorNodeMath", "ShaderNodeMath")
    scale_core.name = "%s_core_size" % GLOW_PREFIX
    scale_core.label = "core size (0.20)"
    scale_core.operation = "MULTIPLY"
    scale_core.location = (-820, 0)
    scale_core.inputs[1].default_value = GLOW_CORE_RATIO / 9.0
    links.new(source.outputs["Size"], scale_core.inputs[0])

    wide = _glare_node(nodes, "wide", GLOW_WIDE_SIZE, (-620, 340))
    mid = _glare_node(nodes, "mid", GLOW_MID_SIZE, (-620, 160))
    core = _glare_node(nodes, "core", GLOW_CORE_SIZE, (-620, -20))
    for node, size_src in ((wide, scale), (mid, scale_mid), (core, scale_core)):
        links.new(src_out, node.inputs["Image"])
        size_sock = mmt_compat.socket_in(node, "Size", "VALUE")
        if size_sock is not None:
            links.new(size_src.outputs[0], size_sock)

    wide_out = mmt_compat.socket_like(wide, ("Glare", "Image"), "RGBA", False)
    mid_out = mmt_compat.socket_like(mid, ("Glare", "Image"), "RGBA", False)
    core_out = mmt_compat.socket_like(core, ("Glare", "Image"), "RGBA", False)

    # Energy-balanced Genshin scatter blend: 58% tight core + 42% silky mid halo,
    # then wide atmospheric veil scaled by (0.30 + Aura) for dreamy sun-kissed spread.
    inner, inner_a, inner_b, inner_out = mmt_compat.mix_node(group, "MIX", 0.42)
    inner.name = "%s_genshin_pyramid" % GLOW_PREFIX
    inner.label = "core + mid pyramid"
    inner.location = (-360, 80)
    links.new(core_out, inner_a)
    links.new(mid_out, inner_b)

    veil_w = _gmath("veil_weight", "ADD", 0.30, (-360, 340))
    links.new(source.outputs["Aura"], veil_w.inputs[0])

    glow_mix, glow_a, glow_b, glow_out = mmt_compat.mix_node(group, "ADD", 0.48)
    glow_mix.name = "%s_aura_mix" % GLOW_PREFIX
    glow_mix.label = "+ wide atmospheric veil"
    glow_mix.location = (-120, 220)
    links.new(inner_out, glow_a)
    links.new(wide_out, glow_b)
    weight = mmt_compat.factor_socket(glow_mix)
    if weight is None:
        weight = glow_mix.inputs[0]
    links.new(veil_w.outputs[0], weight)

    bleach = nodes.new("CompositorNodeHueSat")
    bleach.name = "%s_bleach" % GLOW_PREFIX
    bleach.label = "Genshin pastel chroma"
    bleach.location = (160, 220)
    bleach.inputs["Saturation"].default_value = 1.04
    bleach.inputs["Fac"].default_value = 1.0
    links.new(glow_out, bleach.inputs["Image"])
    if small:
        links.new(canvas_up.inputs["Image"], bleach.outputs["Image"])
        glow_final = canvas_up.outputs["Image"]
    else:
        glow_final = bleach.outputs["Image"]

    # Highlight soft-shoulder: clamp(1 - 0.82 * Image, 0.08, 1.0)
    # Radiates strong luminous Genshin halo into the air & colored edges while
    # rolling off gently near 1.0 so Standard view transform never clips flat white.
    room_scale, rs_a, rs_b, rs_out = mmt_compat.mix_node(group, "MULTIPLY", 1.0)
    room_scale.name = "%s_room_scale" % GLOW_PREFIX
    room_scale.label = "0.82 x image"
    room_scale.location = (180, -120)
    links.new(source.outputs["Image"], rs_a)
    rs_b.default_value = (0.82, 0.82, 0.82, 1.0)

    room, room_a, room_b, room_out = mmt_compat.mix_node(group, "SUBTRACT", 1.0)
    room.name = "%s_room" % GLOW_PREFIX
    room.label = "1 - 0.82*image"
    room.location = (360, -120)
    if mmt_compat.has(room, "use_clamp"):
        room.use_clamp = True
    elif mmt_compat.has(room, "clamp_result"):
        room.clamp_result = True
    room_a.default_value = (1.0, 1.0, 1.0, 1.0)
    links.new(mmt_compat.socket_out(room_scale) or rs_out, room_b)

    room_floor, rf_a, rf_b, rf_out = mmt_compat.mix_node(group, "LIGHTEN", 1.0)
    room_floor.name = "%s_room_floor" % GLOW_PREFIX
    room_floor.label = "floor 0.08"
    room_floor.location = (520, -120)
    links.new(mmt_compat.socket_out(room) or room_out, rf_a)
    rf_b.default_value = (0.08, 0.08, 0.08, 1.0)

    soft, soft_a, soft_b, soft_out = mmt_compat.mix_node(group, "MULTIPLY", 1.0)
    soft.name = "%s_soft" % GLOW_PREFIX
    soft.label = "glow x shoulder"
    soft.location = (700, -120)
    links.new(mmt_compat.socket_out(room_floor) or rf_out, soft_a)
    links.new(glow_final, soft_b)

    add, add_a, add_b, add_out = mmt_compat.mix_node(group, "ADD", GLOW_STRENGTH)
    add.name = "%s_add" % GLOW_PREFIX
    add.label = "added to the image"
    add.location = (700, 0)

    links.new(source.outputs["Image"], add_a)
    links.new(mmt_compat.socket_out(soft) or soft_out, add_b)
    strength = mmt_compat.factor_socket(add)
    if strength is None:
        strength = add.inputs[0]
    links.new(source.outputs["Strength"], strength)
    links.new(add_out, sink.inputs["Glow"])
    _layout_glow_group(group)
    return group


def _layout_glow_group(group):
    """Arrange MikuMikuToon_Glow into 3 clean left-to-right framed stages."""
    nodes = group.nodes
    # Remove any unnamed stale frames so re-layout is idempotent.
    for n in list(nodes):
        if n.bl_idname == "NodeFrame":
            for child in nodes:
                if child.parent == n:
                    child.parent = None
            nodes.remove(n)

    by_name = {n.name: n for n in nodes}

    def _put(suffix, x, y):
        n = by_name.get("%s_%s" % (GLOW_PREFIX, suffix))
        if n is not None:
            n.location = (x, y)
        return n

    src = next((n for n in nodes if n.bl_idname == "NodeGroupInput"), None)
    snk = next((n for n in nodes if n.bl_idname == "NodeGroupOutput"), None)
    if src is not None:
        src.location = (-1680, 140)

    # Stage 1: URP MaxRGB Soft-Knee Prefilter + Emission Gain + Pre-Blur Tint
    s1_nodes = [n for n in (
        _put("canvas_emit", -1420, 480),
        _put("gain_color", -1220, 560),
        _put("gain", -1000, 480),
        _put("canvas_dn", -1420, 120),
        _put("maxrgb_sep", -1220, 120),
        _put("maxrgb_rg", -1020, 180),
        _put("maxrgb", -820, 180),
        _put("knee_lo", -1020, -140),
        _put("knee_rq_raw", -820, -140),
        _put("knee_rq_pos", -620, -140),
        _put("knee_rq_cap", -420, -140),
        _put("knee_sq", -220, -140),
        _put("knee_part", -20, -140),
        _put("hard_raw", -620, 180),
        _put("safe_luma", -620, 20),
        _put("contrib", 180, 120),
        _put("luma_ratio", 380, 120),
        _put("hdr_boost", 380, -40),
        _put("luma_ratio_cap", 580, 120),
        _put("ratio_color", 760, 120),
        _put("luma_extract", 940, 120),
        _put("source", 1140, 240),
        _put("tint", 1340, 240),
        _put("brightness", 1340, 40),
        _put("brighten", 1540, 180),
    ) if n is not None]
    mmt_layout.frame(group, "1. 亮部提取 URP MaxRGB 软膝 + 自发光",
                     s1_nodes, mmt_layout.FRAME_COLOR_BASE, name="MMT_Glow_F1")

    # Stage 2: 3-level bloom pyramid (Core / Mid / Wide)
    s2_nodes = [n for n in (
        _put("core_size", 1820, 440),
        _put("mid_size", 1820, 200),
        _put("size", 1820, -40),
        _put("veil_weight", 1820, -240),
        _put("core", 2040, 440),
        _put("mid", 2040, 200),
        _put("wide", 2040, -40),
        _put("genshin_pyramid", 2280, 320),
        _put("aura_mix", 2500, 160),
    ) if n is not None]
    mmt_layout.frame(group, "2. 三级模糊金字塔 Core / Mid / Wide",
                     s2_nodes, mmt_layout.FRAME_COLOR_SHADOW, name="MMT_Glow_F2")

    # Stage 3: Pastel Chroma & Highlight Shoulder Output
    s3_nodes = [n for n in (
        _put("bleach", 2780, 240),
        _put("canvas_up", 2980, 240),
        _put("room_scale", 2780, -60),
        _put("room", 2980, -60),
        _put("room_floor", 3180, -60),
        _put("soft", 3380, 100),
        _put("add", 3580, 120),
    ) if n is not None]
    mmt_layout.frame(group, "3. 色彩润色、防过曝柔肩与输出",
                     s3_nodes, mmt_layout.FRAME_COLOR_OUT, name="MMT_Glow_F3")
    if snk is not None:
        snk.location = (3840, 120)


def _read_png(path):
    import numpy as np

    image = bpy.data.images.load(os.path.abspath(path), check_existing=False)
    buffer = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(buffer)
    shape = tuple(image.size)
    bpy.data.images.remove(image)
    return buffer.reshape(shape[1], shape[0], 4)


def _dilate(mask, rounds):
    import numpy as np

    grown = mask.copy()
    for _ in range(int(rounds)):
        shifted = np.zeros_like(grown)
        shifted[1:, :] |= grown[:-1, :]
        shifted[:-1, :] |= grown[1:, :]
        shifted[:, 1:] |= grown[:, :-1]
        shifted[:, :-1] |= grown[:, 1:]
        grown = shifted
    return grown


def _suspend_handler():
    removed = [handler for handler in bpy.app.handlers.render_pre
               if getattr(handler, "__name__", "") == "before_render"]
    for handler in removed:
        bpy.app.handlers.render_pre.remove(handler)
    return removed


def _resume_handler(handlers):
    for handler in handlers or ():
        if handler not in bpy.app.handlers.render_pre:
            bpy.app.handlers.render_pre.append(handler)


def _probe_samples(scene, samples):
    eevee = getattr(scene, "eevee", None)
    if eevee is None:
        return None
    for name in ("taa_render_samples", "taa_samples"):
        if not hasattr(eevee, name):
            continue
        before = getattr(eevee, name)
        try:
            setattr(eevee, name, samples)
        except Exception:
            return None
        return name, before
    return None


def _restore_samples(scene, saved):
    if not saved:
        return
    eevee = getattr(scene, "eevee", None)
    if eevee is None:
        return
    try:
        setattr(eevee, saved[0], saved[1])
    except Exception:
        pass


@contextlib.contextmanager
def probe_render(scene, prefix, film_transparent=None, resolution=GLOW_MEASURE_RES,
                 samples=None):
    import shutil
    import tempfile

    render = scene.render
    saved = {name: getattr(render, name, None)
             for name in ("resolution_x", "resolution_y", "resolution_percentage",
                          "filepath", "use_stamp", "film_transparent")}
    saved_format = render.image_settings.file_format
    saved_samples = _probe_samples(scene, PROBE_SAMPLES if samples is None else samples)
    width = int(saved["resolution_x"] or 1920)
    height = int(saved["resolution_y"] or 1080)
    ratio = float(width) / float(height or 1)
    if ratio >= 1.0:
        small = (resolution, max(8, int(round(resolution / ratio))))
    else:
        small = (max(8, int(round(resolution * ratio))), resolution)
    handlers = _suspend_handler()
    folder = tempfile.mkdtemp(prefix=prefix)

    def shoot(name):
        path = os.path.join(folder, "%s.png" % name)
        render.filepath = path
        bpy.ops.render.render(write_still=True)
        return _read_png(path)

    try:
        render.resolution_x, render.resolution_y = small
        render.resolution_percentage = 100
        render.use_stamp = False
        render.image_settings.file_format = "PNG"
        if film_transparent is not None:
            render.film_transparent = film_transparent
        yield shoot
    finally:
        _restore_samples(scene, saved_samples)
        for name, value in saved.items():
            if value is None:
                continue
            try:
                setattr(render, name, value)
            except Exception:
                pass
        render.image_settings.file_format = saved_format
        _resume_handler(handlers)
        shutil.rmtree(folder, ignore_errors=True)


def measure_halo(scene, node, cache=None):
    sock = node.inputs.get("Strength") if node is not None else None
    if sock is None:
        return None, None, "the glow group has no strength input"
    if getattr(scene, "camera", None) is None:
        return None, None, "no camera in the scene, cannot measure the glow (strength left at default)"
    strength = float(sock.default_value)
    off = (cache or {}).get("off")
    on = None
    try:
        with probe_render(scene, "mikumikutoon_glow_",
                          film_transparent=True) as shoot:
            for tag, value in (("off", 0.0), ("on", strength)):
                if tag == "off" and off is not None:
                    continue
                sock.default_value = value
                frame = shoot(tag)
                if tag == "off":
                    off = frame
                    if cache is not None:
                        cache["off"] = frame
                else:
                    on = frame
    except Exception as error:
        return None, None, "glow measurement failed (%s); strength kept at %s" % (error, round(strength, 3))
    finally:
        sock.default_value = strength

    if off is None or on is None:
        return None, None, "glow measurement failed (no image rendered)"
    lit = on[:, :, :3].mean(axis=2)


    body = off[:, :, 3] > 0.9
    if not body.any():
        return None, None, "no character in frame while measuring the glow (camera framing?), strength kept at %s" % round(strength, 3)
    halo = _dilate(body, GLOW_MEASURE_MARGIN) & ~body & (lit > 0.02)
    count = int(halo.sum())
    if count < 12:
        return None, None, "no glow found outside the silhouette (only %d pixels), strength kept at %s" % (
            count, round(strength, 3))
    mean = float(lit[halo].mean())
    per_unit = mean / max(strength, 1e-4)
    return mean, per_unit, "%d pixels outside the silhouette; at strength %.2f the lift is %.3f (%.2f per unit)" % (
        count, strength, mean, per_unit)


def _frame_camera(scene, objects):
    import math

    from mathutils import Vector

    points = []
    for obj in objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        for corner in obj.bound_box:
            points.append(obj.matrix_world @ Vector(corner))
    if not points:
        return None
    low = Vector((min(p.x for p in points), min(p.y for p in points),
                  min(p.z for p in points)))
    high = Vector((max(p.x for p in points), max(p.y for p in points),
                   max(p.z for p in points)))
    size = max(high.x - low.x, high.y - low.y, high.z - low.z, 1e-3)
    data = bpy.data.cameras.new("mmt_exposure_cam")
    data.type = "ORTHO"
    data.ortho_scale = size * 1.05
    cam = bpy.data.objects.new("mmt_exposure_cam", data)
    scene.collection.objects.link(cam)
    centre = (low + high) / 2.0
    cam.location = Vector((centre.x, low.y - size * 2.5, centre.z))
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    return cam


def measure_blown(scene, objects=None, resolution=GLOW_MEASURE_RES, alpha_min=0.9,
                  samples=None):
    cam = None
    saved_camera = getattr(scene, "camera", None)
    if objects:
        cam = _frame_camera(scene, objects)
        if cam is not None:
            scene.camera = cam
    if getattr(scene, "camera", None) is None:
        return None, "no camera in the scene, cannot measure the exposure"
    pixels = None
    try:
        with probe_render(scene, "mikumikutoon_exp_", film_transparent=True,
                          resolution=resolution, samples=samples) as shoot:
            pixels = shoot("probe")
    except Exception as error:
        return None, "exposure measurement failed: %s" % error
    finally:
        if cam is not None:
            try:
                scene.camera = saved_camera
                camera_data = cam.data
                bpy.data.objects.remove(cam, do_unlink=True)
                bpy.data.cameras.remove(camera_data, do_unlink=True)
            except Exception:
                pass
    if pixels is None:
        return None, "exposure measurement failed (no image rendered)"
    body = pixels[:, :, 3] > alpha_min
    if not body.any():
        return None, "no character in frame (camera framing?)"
    peak = pixels[:, :, :3].max(axis=2)
    return float((peak[body] >= 0.97).mean()), "the character covers %d pixels" % int(body.sum())


def apply_strength(scene):
    state, _api, node = glow_state(scene)
    if not state or node is None:
        return GLOW_STRENGTH, "no glow node in the scene (strength left at default)"
    sock = node.inputs.get("Strength")
    if sock is None:
        return GLOW_STRENGTH, "the glow group is out of date (no strength input)"
    if float(sock.default_value) <= 0.001:
        sock.default_value = GLOW_STRENGTH
    floor = max(float(sock.default_value), GLOW_STRENGTH_MIN)
    cache = {}
    why = "not measured"
    for round_index in range(GLOW_ITERATIONS):
        _progress.label("Glow strength %d/%d" % (round_index + 1, GLOW_ITERATIONS))
        mean, per_unit, why = measure_halo(scene, node, cache)
        if mean is None:
            return float(sock.default_value), why
        if mean >= GLOW_HALO_TARGET * 0.92:
            break
        want = float(sock.default_value) * (GLOW_HALO_TARGET / max(mean, 1e-3))
        want = min(max(want, floor), GLOW_STRENGTH_MAX)
        if abs(want - float(sock.default_value)) < 0.01:
            break
        sock.default_value = want
    strength = min(max(float(sock.default_value), GLOW_STRENGTH_MIN), GLOW_STRENGTH_MAX)
    sock.default_value = strength
    return strength, "%s => strength %.2f (target: %.2f outside the silhouette, default %.2f)" % (
        why, strength, GLOW_HALO_TARGET, GLOW_STRENGTH)


def _source(tree, sink):
    return mmt_compat.find_source(tree, sink)


def _emit_socket(layers):
    for name in ("Emit", "Emission"):
        socket = mmt_compat.socket_out(layers, name)
        if socket is not None:
            return socket
    return None


def _glow_nodes(tree):
    return [node for node in tree.nodes if node.name.startswith(GLOW_PREFIX)]


LOOKS = (
    ("Genshin Glow", {
        "Strength": 0.55, "Threshold": 0.80, "Size": 9.0,
        "Aura": 0.25, "Gain": 1.00,
        "Tint": (1.00, 0.985, 0.94, 1.0),
        "Saturation": 1.04, "CoreMidMix": 0.42,
    }),
    ("Zenless Glow", {
        "Strength": 0.72, "Threshold": 0.85, "Size": 4.5,
        "Aura": 0.02, "Gain": 1.60,
        "Tint": (0.97, 0.99, 1.00, 1.0),
        "Saturation": 1.22, "CoreMidMix": 0.18,
    }),
    ("Endfield Glow", {
        "Strength": 0.50, "Threshold": 0.76, "Size": 9.0,
        "Aura": 0.36, "Gain": 1.35,
        "Tint": (0.87, 0.94, 1.00, 1.0),
        "Saturation": 0.85, "CoreMidMix": 0.68,
    }),
)


def look_names():
    return [name for name, _ in LOOKS]


def look_values(name):
    for label, values in LOOKS:
        if label == name:
            return dict(values)
    return None


def apply_look(scene, name, add_if_missing=True, tame=True):
    values = look_values(name)
    if values is None:
        return False, "no such glow preset: %s" % name
    present, _api, node = glow_state(scene)
    if (not present and add_if_missing) or (
            present and node is not None and node.node_tree is not None
            and node.node_tree.nodes.get("%s_hdr_boost" % GLOW_PREFIX) is None):
        if not insert_glow(scene):
            return False, "cannot build the compositor node tree"
        present, _api, node = glow_state(scene)
    if not present or node is None:
        return False, "no glow in the scene (click Add Glow first)"

    requested = float(values.get("Strength", GLOW_STRENGTH))
    used, note = requested, ""
    if tame and requested > GLOW_LOOK_MIN:
        try:
            base, why = apply_strength(scene)
            cap = min(GLOW_STRENGTH_MAX, base * GLOW_LOOK_FACTOR)
            if requested > cap:
                used = max(GLOW_LOOK_MIN, cap)
                note = ("tamed to %.2f for this model (auto %.2f x %.1f; original %.2f)"
                        % (used, base, GLOW_LOOK_FACTOR, requested))
        except Exception as error:
            note = "could not tame it for this model (%s); using the original %.2f" % (error, requested)

    written = []
    for socket_name in ("Strength", "Threshold", "Size", "Aura", "Gain", "Tint"):
        if socket_name not in values:
            continue
        socket = node.inputs.get(socket_name)
        if socket is None:
            continue
        value = values[socket_name]
        try:
            if socket_name == "Tint":
                socket.default_value = tuple(float(c) for c in value)
            else:
                socket.default_value = float(used if socket_name == "Strength" else value)
            written.append(socket_name)
        except Exception as error:
            return False, "failed to write %s: %s" % (socket_name, error)

    # Apply per-game pyramid balance & chroma inside the glow group
    group = getattr(node, "node_tree", None)
    if group is not None:
        if "Saturation" in values:
            bleach = group.nodes.get("%s_bleach" % GLOW_PREFIX)
            if bleach is not None and "Saturation" in bleach.inputs:
                try:
                    bleach.inputs["Saturation"].default_value = float(values["Saturation"])
                except Exception:
                    pass
        if "CoreMidMix" in values:
            pyr = group.nodes.get("%s_genshin_pyramid" % GLOW_PREFIX)
            fac = mmt_compat.factor_socket(pyr) if pyr is not None else None
            if fac is not None:
                try:
                    fac.default_value = float(values["CoreMidMix"])
                except Exception:
                    pass

    if "Threshold" in values and hasattr(scene, "mmt_glow_threshold"):
        try:
            scene.mmt_glow_threshold = float(values["Threshold"])
        except Exception:
            pass
    if "Tint" in values:
        tint_val = tuple(float(c) for c in values["Tint"])
        for prop_name in ("mmt_glow_colour", "mmt_glow_color"):
            if hasattr(scene, prop_name):
                try:
                    cur = getattr(scene, prop_name)
                    setattr(scene, prop_name, tint_val[:len(cur)] if hasattr(cur, "__len__") else tint_val[:3])
                except Exception:
                    pass
    scene["mmt_glow_look"] = name
    scene["mmt_glow_note"] = "applied '%s': %s%s" % (
        name, ", ".join("%s %.2f" % (k, values[k]) for k in ("Strength", "Threshold", "Size",
                                                            "Aura", "Gain")
                        if k in values),
        ("　" + note) if note else "")
    return True, "%s（%s%s）" % (name, ", ".join(written),
                                ("；" + note) if note else "")


def glow_state(scene):
    tree = mmt_compat.existing_tree(scene)
    api = mmt_compat.TREE_API
    if tree is None:
        return False, api, None

    node = next((n for n in _glow_nodes(tree)
                 if n.bl_idname == "CompositorNodeGroup"
                 and n.name == "%s_group" % GLOW_PREFIX), None)
    return node is not None, api, node


def _fast_compositor(scene):
    render = getattr(scene, "render", None)
    if render is None or not hasattr(render, "compositor_device"):
        return None
    try:
        if render.compositor_device == "CPU":
            scene[SCENE_DEVICE_FLAG] = "CPU"
            render.compositor_device = "GPU"
            return "GPU"
    except Exception as error:

        print("[MikuMikuToon] switching the compositor to GPU failed (the image is unaffected): %s" % (error,))
    return None


def _restore_compositor(scene):
    saved = scene.get(SCENE_DEVICE_FLAG)
    if saved is None:
        return
    render = getattr(scene, "render", None)
    try:
        if render is not None and hasattr(render, "compositor_device"):
            render.compositor_device = saved
    except Exception:
        pass
    mmt_compat.forget_key(scene, SCENE_DEVICE_FLAG)


def _wire_viewer(tree, upstream):
    viewer = next((item for item in tree.nodes
                   if item.bl_idname == "CompositorNodeViewer"), None)
    if viewer is None:
        return False
    viewer_in = mmt_compat.socket_in(viewer, "Image") or viewer.inputs[0]
    if viewer_in is None:
        return False
    for link in list(viewer_in.links):
        tree.links.remove(link)
    tree.links.new(upstream, viewer_in)
    return True


def _cycles_glow_strength(scene):
    strength = float(scene.get("mmt_glow_strength", GLOW_STRENGTH))
    try:
        from . import mmt_glowsrc
        bright = float(getattr(scene, mmt_glowsrc.PROP_BRIGHT, 1.0))
    except Exception:
        bright = 1.0
    return max(0.0, min(1.0, strength * bright))


def sync_cycles_glow(scene):
    """push the glow panel values onto the Cycles Glare setup"""
    tree = mmt_compat.existing_tree(scene)
    if tree is None:
        return False
    keep = tree.nodes.get("%s_keep" % GLOW_PREFIX)
    glare = tree.nodes.get("%s_group" % GLOW_PREFIX)
    if keep is None or glare is None or glare.bl_idname != "CompositorNodeGlare":
        return False
    factor = None
    for socket in getattr(keep, "inputs", ()):
        if (getattr(socket, "name", "") == "Factor"
                and getattr(socket, "type", "") == "VALUE"
                and not getattr(socket, "is_linked", False)):
            factor = socket
            break
    if factor is None:
        try:
            factor = keep.inputs[0]
        except Exception:
            return False
    try:
        factor.default_value = _cycles_glow_strength(scene)
    except Exception:
        return False
    return True


def _cycles_engine(scene):
    engine = str(getattr(getattr(scene, "render", None), "engine", "") or "")
    return "CYCLES" in engine.upper()


def insert_cycles_glow(scene, tree, sink):
    """A plain Glare glow: the EEVEE group needs an Emission pass and AOVs that
    Cycles feeds differently, and on Cycles it outputs a grey, unreadable image."""
    node = tree.nodes.new("CompositorNodeGlare")
    node.name = "%s_group" % GLOW_PREFIX
    node.label = "MikuMikuToon Glow"
    node.location = (60, 0)
    for value in ("FOG_GLOW", "BLOOM"):
        try:
            node.glare_type = value
            break
        except Exception:
            continue
    for attribute, value in (("quality", "MEDIUM"), ("threshold", GLOW_THRESHOLD),
                             ("size", 8), ("mix", 0.0), ("iterations", 3)):
        try:
            setattr(node, attribute, value)
        except Exception:
            pass
    keep, keep_a, keep_b, keep_out = mmt_compat.mix_node(
        tree, "ADD", _cycles_glow_strength(scene))
    keep.name = "%s_keep" % GLOW_PREFIX
    keep.label = "MikuMikuToon Glow Strength"
    keep.location = (240, 0)
    target = mmt_compat.sink_input(sink)
    # feed the glow from what already fed the composite instead of dropping it:
    # with Eyes (see through) wired ahead of the glow, a fresh render layer here
    # silently threw the eye masks away and the eyes stopped showing through
    # the fringe in Cycles.
    upstream = None
    for link in target.links:
        if not link.from_node.name.startswith(GLOW_PREFIX):
            upstream = link.from_socket
            break
    for link in list(target.links):
        tree.links.remove(link)
    if upstream is not None:
        source = upstream
    else:
        layers = tree.nodes.new("CompositorNodeRLayers")
        layers.name = "%s_layers" % GLOW_PREFIX
        layers.label = "MikuMikuToon Glow Source"
        layers.location = (-200, 0)
        source = mmt_compat.socket_out(layers, "Image")
    tree.links.new(source, node.inputs["Image"])
    tree.links.new(source, keep_a)
    tree.links.new(node.outputs["Image"], keep_b)
    tree.links.new(keep_out, target)
    _wire_viewer(tree, keep_out)
    try:
        scene.render.use_compositing = True
    except Exception:
        pass
    try:
        mmt_glowsrc.apply_values(scene, node)
    except Exception:
        pass
    return True


def insert_glow(scene):
    tree, api = mmt_compat.scene_tree(scene)
    sink = mmt_compat.find_sink(tree)
    target = mmt_compat.sink_input(sink)
    if target is None:
        return False
    remove_glow(scene, keep_tree=True)
    if _cycles_engine(scene):
        # The EEVEE glow group needs the emission pass and AOVs; on Cycles a
        # plain Glare node over the render layer gives the same halo.
        return insert_cycles_glow(scene, tree, sink)
    source, layers = _source(tree, sink)


    for layer in scene.view_layers:
        if hasattr(layer, "use_pass_emit"):
            layer.use_pass_emit = True
    context_layer = getattr(bpy.context, "view_layer", None)
    if context_layer is not None and hasattr(context_layer, "use_pass_emit"):
        context_layer.use_pass_emit = True

    try:
        scene.render.use_compositing = True
    except Exception:
        pass

    _fast_compositor(scene)

    node = tree.nodes.new("CompositorNodeGroup")
    node.name = "%s_group" % GLOW_PREFIX
    node.label = "MikuMikuToon Glow"
    node.node_tree = glow_group()
    node.location = (60, 0)
    for link in list(target.links):
        tree.links.remove(link)
    tree.links.new(source, node.inputs["Image"])
    # #1 Source separation: do NOT feed the full beauty Image into Emission
    # (that bypassed Threshold and washed out skin/shadows). Emission stays
    # black unless explicitly driven by an HDR/emissive pass, while Image goes
    # through the luminance soft-knee extractor inside MikuMikuToon_Glow.
    emit_sock = node.inputs.get("Emission")
    if emit_sock is not None:
        try:
            emit_sock.default_value = (0.0, 0.0, 0.0, 1.0)
        except Exception:
            pass
    thr_sock = node.inputs.get("Threshold")
    if thr_sock is not None and not thr_sock.is_linked:
        try:
            thr_sock.default_value = float(getattr(scene, "mmt_glow_threshold", GLOW_THRESHOLD))
        except Exception:
            pass
    tree.links.new(node.outputs["Glow"], target)
    _wire_viewer(tree, node.outputs["Glow"])

    # 3.6.12: back to the 3.6.10 coverage rule. The render layer already feeds
    # Emission (see above), which gives the soft wide halo. 3.6.11 replaced it
    # with a per material constant colour AOV plate, which glared into a small
    # hard over-exposed blob ("a sun") while forcing BLENDED materials opaque.
    # remove_glow() -> mmt_glowsrc.restore_blends() already heals the blends that
    # 3.6.11 wrote into saved files, so nothing else is needed here.

    try:
        mmt_glowsrc.apply_values(scene, node)
    except Exception as error:
        print("[MikuMikuToon] glow source control unavailable (%s); the glow itself still works" % (error,))
    if not scene.get("mmt_glow_look"):
        try:
            scene["mmt_glow_look"] = "Genshin Glow"
        except Exception:
            pass
    return True


def remove_glow(scene, keep_tree=False):
    try:
        mmt_glowsrc.restore_blends()
    except Exception:
        pass
    tree = mmt_compat.existing_tree(scene)
    if tree is None:
        return False
    api = mmt_compat.TREE_API
    nodes = _glow_nodes(tree)
    if not nodes:
        return False
    group = next((n for n in nodes if n.bl_idname == "CompositorNodeGroup"), None)
    source = None
    if group is not None:

        for name in ("Image", "Image"):
            socket = mmt_compat.socket_in(group, name, "RGBA")
            if socket is not None and socket.is_linked:
                source = socket.links[0].from_socket
                break
        if source is None:
            print("[MikuMikuToon] the glow group image input has nothing connected; removing the glow no longer guesses the upstream (the render layer is left as is)")
    if group is None:
        # the Cycles glow is a plain Glare node; its upstream sits on the keep
        # mix, and without this the removal replaced whatever was composited
        # before the glow (e.g. the Eyes group) with a bare render layer.
        keep = next((n for n in nodes if n.name == "%s_keep" % GLOW_PREFIX), None)
        if keep is not None:
            for link in list(keep.inputs[1].links):
                if not link.from_node.name.startswith(GLOW_PREFIX):
                    source = link.from_socket
                    break
    sink = mmt_compat.find_sink(tree)
    target = mmt_compat.sink_input(sink)
    if target is not None:
        ours = any(link.from_node in nodes or (link.from_node.name or "").startswith(GLOW_PREFIX)
                   for link in target.links)
        if ours:
            for link in list(target.links):
                tree.links.remove(link)
            if source is not None:
                tree.links.new(source, target)
            else:
                layers = tree.nodes.new("CompositorNodeRLayers")
                layers.location = (-200, 0)
                tree.links.new(mmt_compat.socket_out(layers, "Image"), target)
            if source is not None:
                _wire_viewer(tree, source)
        elif source is not None:
            # a node of the user sat after the glow: keep it, just feed it again
            healed = 0
            for node in tree.nodes:
                if node is sink or node in nodes:
                    continue
                if node.bl_idname in STRUCTURAL_NODES:
                    continue
                for socket in node.inputs:
                    if getattr(socket, "type", "") == "RGBA" and not socket.is_linked:
                        tree.links.new(source, socket)
                        healed += 1
                        break
                if healed:
                    break
            if healed:
                print("[MikuMikuToon] kept the compositor node after the glow and fed it from the render again")
    for node in nodes:
        tree.nodes.remove(node)

    untouched = all(node.bl_idname in STRUCTURAL_NODES for node in tree.nodes)
    if not keep_tree:
        _restore_compositor(scene)
    if not keep_tree and untouched and scene.get(SCENE_TREE_FLAG):
        mmt_compat.drop_tree(scene, tree)
    return True



def draw_controls(layout, context):
    import bpy
    from . import mmt_glowsrc, mmt_i18n
    scene = context.scene
    state = glow_state(scene)
    has_glow = bool(state[0])
    row = layout.row(align=True)
    if has_glow:
        row.operator("mikumikutoon.remove_glow", text="Remove Glow", icon='TRASH')
    else:
        row.scale_y = 1.3
        row.operator("mikumikutoon.add_glow", text="Add Glow", icon="LIGHT")
    if not has_glow:
        layout.row(align=True).label(text="press 'Add Glow' to make highlights bloom", icon="INFO")
        return
    opened = bool(getattr(scene, "mmt_glow_presets_open", False))
    row = layout.row(align=True)
    row.prop(scene, "mmt_glow_presets_open", text="Game Glow Presets",
             icon="TRIA_DOWN" if opened else "TRIA_RIGHT", emboss=False)
    current = scene.get("mmt_glow_look")
    if current:
        row.label(text="Current: %s" % current, icon="CHECKMARK")
    if opened:
        inner = layout.box()
        row = inner.row(align=True)
        row.scale_y = 1.4
        for name in look_names():
            row.operator("mikumikutoon.glow_look", text=name).look = name
        inner.prop(scene, "mmt_glow_tame", text="Per-model falloff (recommended)")
        for name, values in LOOKS:
            inner.label(text="%s: strength %.2f | threshold %.2f | size %.0f | aura %.2f | gain %.0f"
                        % (name, values["Strength"], values["Threshold"], values["Size"],
                           values["Aura"], values["Gain"]))
    try:
        mmt_glowsrc.draw(layout)
        mmt_i18n.draw_hint(layout)
    except Exception as error:
        print("%s failed to draw the glow colour section (skipped): %s" % (mmt_glowsrc.PREFIX, error))


def tame_changed(self, context):
    """re-apply the last glow look so the falloff switch takes effect at once"""
    scene = getattr(context, "scene", None) if context is not None else None
    if scene is None:
        return
    try:
        name = str(scene.get("mmt_glow_look", "") or "")
    except Exception:
        name = ""
    if not name:
        return
    try:
        ok, why = apply_look(scene, name, tame=bool(getattr(scene, "mmt_glow_tame", True)))
    except Exception as error:
        print("[MikuMikuToon] glow falloff refresh failed: %s" % error)
        return
    if not ok:
        print("[MikuMikuToon] glow falloff refresh skipped: %s" % why)


