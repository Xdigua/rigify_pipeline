import colorsys
import math
import traceback
import os

import bpy
from mathutils import Vector

from . import mmt_compat
from . import mmt_layout


SHADING_GROUP = "MikuMikuToon_Shading"

#: T4: how much the rim follows the key light instead of a plain Fresnel ring.
#: 0.0 keeps the 4.1.5 look bit for bit, 1.0 leaves the rim only on the lit side.
RIM_LIGHT_MASK = "Rim Light Mask"
#: runtime vector socket the rim copies the key light direction from.  It is a
#: socket of its own instead of ``Shadow Light Position`` so the rim works with
#: Shadow Toon off, and so an EEVEE group still looks socket-less to code that
#: expects the shadow chain to add its socket (tests/test_t1_event_driven.py).
RIM_LIGHT_DIRECTION = "Rim Light Direction"
RIM_DIRECTION_LOW = 0.35
RIM_DIRECTION_HIGH = 0.75
#: T5: how hard the terminator band is pushed towards a warm
#: sub-surface look. 0.0 keeps the flat 4.1.5 linear midpoint.
SHADOW_SSS = "Shadow SSS"
SHADOW_SSS_DEFAULT = 0.25
SHADOW_SSS_SATURATION = 0.45
SHADOW_SSS_HUE_SHIFT = 0.05
# Legacy fill sockets from 4.2-4.3.2 are still tolerated in _runtime_inputs()
# so opening an existing .blend does not retire its shading group.
_LEGACY_FILL_INPUTS = ("Fill Position", "Fill Color", "Fill Weight")
# Live GPU uniform attribute names: updating world[LIVE_*] pushes the active
# multi-light rig (up to 3 real lights, with #4+ aggregated into slot 3) to
# every EEVEE and Cycles material without dirtying node trees or triggering
# shader recompilation (~30-40x faster when dragging any light).
LIVE_LIGHT_ATTR = "mmt_live_light"
LIVE_LIGHT2_ATTR = "mmt_live_light2"
LIVE_LIGHT3_ATTR = "mmt_live_light3"
LIVE_LIGHT1_COL_ATTR = "mmt_live_light1_col"
LIVE_LIGHT2_COL_ATTR = "mmt_live_light2_col"
LIVE_LIGHT3_COL_ATTR = "mmt_live_light3_col"
LIVE_LIGHT_WEIGHTS_ATTR = "mmt_live_light_w"
LIVE_ALL_ATTRS = (
    LIVE_LIGHT_ATTR, LIVE_LIGHT2_ATTR, LIVE_LIGHT3_ATTR,
    LIVE_LIGHT1_COL_ATTR, LIVE_LIGHT2_COL_ATTR, LIVE_LIGHT3_COL_ATTR,
    LIVE_LIGHT_WEIGHTS_ATTR,
)
LIVE_SHADOW_MARKER = "Shadow Toon Live Light Attr"
LIVE_MULTI_MARKER = "Shadow Toon Multi L2 Attr"
LIVE_RIM_MARKER = "Rim Live Light Attr"
LIVE_CYCLES_MARKER = "Cycles Live Light Attr"
LIVE_CYCLES_MULTI_MARKER = "Cycles Multi L2 Attr"
SHADOW_MID = "Shadow Toon Mid"

#: Face SDF (Agent B): the anime face shadow comes from a signed distance field
#: instead of the geometric N.L.  Four optional ports, appended and defaulted so
#: an old .blend keeps its look: ``Use Face SDF`` 0.0 makes the MIX in the chain
#: an exact identity, so the 4.1.5 terminator is untouched until it is raised.
FACE_SDF = "Face SDF"
FACE_SDF_USE = "Use Face SDF"
HEAD_FORWARD = "Head Forward"
HEAD_RIGHT = "Head Right"
#: every node this chain owns starts with this, so a rebuilt chain can drop them
FACE_SDF_PREFIX = "Face SDF"
#: half width of the SDF terminator at Softness = 0 (~1.5px subpixel AA so a
#: hard cel edge stays crisp without screen-pixel staircasing); dragging
#: Shadow Softness > 0 smoothly widens the gradient via FACE_SDF_SOFTNESS_SCALE.
FACE_SDF_HALF = 0.0012
FACE_SDF_SOFTNESS_SCALE = 0.16
FACE_SDF_SSS_LOW = 0.0003
FACE_SDF_SSS_HIGH = 0.0036
FACE_SDF_DEFAULTS = (
    (FACE_SDF, "NodeSocketColor", (1.0, 1.0, 1.0, 1.0)),
    (FACE_SDF_USE, "NodeSocketFloat", 0.0),
    (HEAD_FORWARD, "NodeSocketVector", (0.0, -1.0, 0.0)),
    (HEAD_RIGHT, "NodeSocketVector", (1.0, 0.0, 0.0)),
)
#: bone names that stand for the head, matched loosely (case and affixes)
HEAD_BONE_HINTS = ("head", "\u982d", "\u5934")


INPUTS = (
    ("Base Color", "NodeSocketColor", (1.0, 1.0, 1.0, 1.0)),
    ("Hue", "NodeSocketColor", (1.0, 0.97, 0.93, 1.0)),
    ("Brightness", "NodeSocketFloat", 1.0),
    ("Specular Color", "NodeSocketColor", (1.0, 1.0, 1.0, 1.0)),
    ("Specular Strength", "NodeSocketFloat", 0.25),
    ("Specular Sharpness", "NodeSocketFloat", 0.55),
    ("Outline Color", "NodeSocketColor", (1.0, 0.88, 0.78, 1.0)),
    ("Outline Width", "NodeSocketFloat", 0.30),
    ("Outline Strength", "NodeSocketFloat", 0.0),
    ("Alpha", "NodeSocketFloat", 1.0),
    ("Base Alpha", "NodeSocketFloat", 1.0),

    ("Detail Normal", "NodeSocketVector", (0.0, 0.0, 1.0)),
    ("Detail Strength", "NodeSocketFloat", 0.0),
    ("Detail Sharpness", "NodeSocketFloat", 1.6),
    ("Detail Color", "NodeSocketColor", (1.0, 1.0, 1.0, 1.0)),


    ("Contrast", "NodeSocketFloat", 0.0),


    # appended, never inserted: the interface identifiers are handed out in
    # creation order, so a socket added in the middle renumbers every socket
    # after it and an old .blend would read Alpha's user value into Base Alpha.
    ("Rim Light Mask", "NodeSocketFloat", 0.5),

    # T5: appended, never inserted (interface identifiers are handed
    # out in creation order).
    # T5: appended, never inserted (interface identifiers are handed
    # out in creation order).
    (SHADOW_SSS, "NodeSocketFloat", SHADOW_SSS_DEFAULT),
    # Face SDF: appended last for the very same reason.  They are also added in
    # place by ensure_face_sdf_inputs(), so a live group gains them without a
    # rebuild and keeps every value the user tuned.
) + FACE_SDF_DEFAULTS

OUTPUTS = (
    ("Shading", "NodeSocketShader"),
    ("Color", "NodeSocketColor"),
)


LAYOUT = {

    "Group Inputs": (-1500, 800),
    "Group Outputs": (760, 380),

    "Brightness": (-1280, 800),
    "x Brightness": (-1060, 800),
    "x Hue": (-840, 800),
    "Contrast": (-620, 800),

    "Specular Edge": (-1280, 600),
    "Specular Sharpness": (-1060, 600),
    "x Specular Strength": (-840, 600),

    "Add Specular": (-620, 400),
    "Add Detail Normal": (-400, 400),
    "Main Shading": (-180, 400),

    "Geometry": (-1500, 140),
    "Detail Normal x View": (-1280, 140),
    "|N·V|": (-1060, 140),
    "1 - |N·V|": (-840, 140),
    "Detail Sharpness": (-620, 140),
    "x Detail Strength": (-400, 140),

    "Outline Edge": (-1280, -120),
    "1 - Outline Width": (-1060, -120),
    "Outline Width": (-620, -120),
    "x Outline Strength": (-400, -120),
    "Outline Light": (-180, -120),

    "Outline Mix": (40, 300),
    "Transparent": (40, 100),
    "Alpha Mix": (260, 300),
    "Transparent 2": (260, 60),
    "Base Alpha Mix": (480, 300),
}


PRESETS = (
    ("Toon Shading", {
        "Sphere Strength": 0.30,
        "Hue": (1.00, 0.99, 0.97, 1.0),
        "Brightness": 1.05,
        "Contrast": 0.35,
        "Specular Strength": 0.0,
        "Outline Color": (1.00, 0.88, 0.78, 1.0),
        "Outline Strength": 0.0,
    }),
    ("Cool", {
        "Sphere Strength": 0.30,
        "Hue": (0.97, 0.99, 1.03, 1.0),
        "Brightness": 1.05,
        "Contrast": 0.35,
        "Specular Strength": 0.0,
        "Outline Color": (0.82, 0.90, 1.00, 1.0),
        "Outline Strength": 0.0,
    }),
    ("Warm Night", {
        "Sphere Strength": 0.30,
        "Hue": (1.06, 0.97, 0.86, 1.0),
        "Brightness": 0.95,
        "Contrast": 0.35,
        "Specular Strength": 0.0,
        "Outline Color": (1.00, 0.74, 0.48, 1.0),
        "Outline Strength": 0.60,
    }),
)


def preset_names():
    return [name for name, _ in PRESETS]

def preset_values(index):
    if not 0 <= index < len(PRESETS):
        return "", {}
    name, values = PRESETS[index]
    return name, values


def _color_inputs(node):
    return [socket for socket in node.inputs if socket.type == "RGBA"]


def _color_output(node):
    return next((socket for socket in node.outputs if socket.type == "RGBA"),
                node.outputs[0])


def _factor_input(node):
    return next((socket for socket in node.inputs
                 if socket.name in {"Factor", "Fac"} and socket.type == "VALUE"),
                None)


def mix(nodes, blend_type, factor=1.0, label="", location=(0, 0)):
    node = nodes.new("ShaderNodeMix")
    node.data_type = "RGBA"
    node.blend_type = blend_type
    node.label = label
    node.location = location
    fac = _factor_input(node)
    if fac is not None:
        fac.default_value = float(factor)
    colors = _color_inputs(node)
    return (node, fac, colors[0] if colors else None,
            colors[1] if len(colors) > 1 else None, _color_output(node))


def math_node(nodes, operation, value=None, label="", location=(0, 0),
              clamp=False):
    node = nodes.new("ShaderNodeMath")
    node.operation = operation
    node.label = label
    node.location = location
    node.use_clamp = clamp
    if value is not None and len(node.inputs) > 1:
        node.inputs[1].default_value = float(value)
    return node


def combine(nodes, location, label=""):
    node = nodes.new("ShaderNodeCombineColor")
    node.mode = "RGB"
    node.location = location
    node.label = label
    return node


def ramp(nodes, location, elements, label=""):
    node = nodes.new("ShaderNodeValToRGB")
    node.location = location
    node.label = label
    color_ramp = node.color_ramp
    while len(color_ramp.elements) > 1:
        color_ramp.elements.remove(color_ramp.elements[-1])
    color_ramp.elements[0].position = elements[0][0]
    color_ramp.elements[0].color = elements[0][1]
    for position, color in elements[1:]:
        element = color_ramp.elements.new(position)
        element.color = color
    return node


def fresnel(nodes, ior, location, label=""):
    node = nodes.new("ShaderNodeFresnel")
    node.location = location
    node.label = label
    node.inputs["IOR"].default_value = ior
    return node


def soft_step(nodes, value_socket, centre_socket, width_socket, location,
              label=""):
    links = nodes.id_data.links
    width = math_node(nodes, "MAXIMUM", 0.02, "%s Width" % label,
                      (location[0] - 180, location[1] - 160))
    links.new(width_socket, width.inputs[0])
    offset = math_node(nodes, "SUBTRACT", None, "%s Offset" % label,
                       (location[0] - 180, location[1]))
    links.new(value_socket, offset.inputs[0])
    links.new(centre_socket, offset.inputs[1])
    step = math_node(nodes, "DIVIDE", None, label, location, clamp=True)
    links.new(offset.outputs[0], step.inputs[0])
    links.new(width.outputs[0], step.inputs[1])
    return step


def _set_hsv(node):
    if hasattr(node, "mode"):
        try:
            node.mode = "HSV"
        except Exception:
            pass


def shadow_sss_chain(nodes, links, sss, dark, lit, location, label=SHADOW_MID):
    """T5: midpoint colour -> HSV lift, the exact maths ``mid_colour()`` runs.

    Saturation becomes ``min(1, S * (1 + 0.45 * sss))`` and the hue rotates by
    ``0.05 * sss`` towards warm crimson.  ``sss`` is a socket (the ``Shadow SSS``
    group input), so both engines keep the band live while the value moves.
    """
    lx, ly = location
    base, _fac, low, high, out = mix(nodes, "MIX", 0.5, label, (lx, ly))
    for socket, value in ((low, dark), (high, lit)):
        if hasattr(value, "is_output"):
            links.new(value, socket)
        else:
            socket.default_value = value
    split = mmt_compat.new_node(nodes, "ShaderNodeSeparateColor", "ShaderNodeSeparateHSV")
    split.label = label + " HSV"
    split.location = (lx + 220, ly)
    _set_hsv(split)
    links.new(out, split.inputs[0])
    hue, sat, value = split.outputs[0], split.outputs[1], split.outputs[2]

    lift = math_node(nodes, "MULTIPLY", None, label + " Saturation Lift",
                     (lx + 420, ly - 140))
    links.new(sss, lift.inputs[0])
    lift.inputs[1].default_value = SHADOW_SSS_SATURATION

    boosted = math_node(nodes, "MULTIPLY_ADD", None, label + " Saturation",
                        (lx + 620, ly - 140))
    links.new(sat, boosted.inputs[0])
    links.new(lift.outputs[0], boosted.inputs[1])
    links.new(sat, boosted.inputs[2])

    clamped = math_node(nodes, "MINIMUM", None, label + " Saturation Clamp",
                        (lx + 820, ly - 140))
    links.new(boosted.outputs[0], clamped.inputs[0])
    clamped.inputs[1].default_value = 1.0

    shift = math_node(nodes, "MULTIPLY", None, label + " Hue Lift",
                      (lx + 420, ly - 320))
    links.new(sss, shift.inputs[0])
    shift.inputs[1].default_value = SHADOW_SSS_HUE_SHIFT

    turned = math_node(nodes, "ADD", None, label + " Hue", (lx + 620, ly - 320))
    links.new(hue, turned.inputs[0])
    links.new(shift.outputs[0], turned.inputs[1])

    wrapped = math_node(nodes, "WRAP", None, label + " Hue Wrap",
                        (lx + 820, ly - 320))
    links.new(turned.outputs[0], wrapped.inputs[0])
    wrapped.inputs[1].default_value = 1.0
    wrapped.inputs[2].default_value = 0.0

    combine = mmt_compat.new_node(nodes, "ShaderNodeCombineColor", "ShaderNodeCombineHSV")
    combine.label = label + " Colour"
    combine.location = (lx + 1040, ly)
    _set_hsv(combine)
    links.new(wrapped.outputs[0], combine.inputs[0])
    links.new(clamped.outputs[0], combine.inputs[1])
    links.new(value, combine.inputs[2])
    return combine.outputs[0]


DATA_DIR = "MikuMikuToonData"


def _input_names(group):
    return {socket.name for socket in mmt_compat.group_sockets(group, "INPUT")}


def _static_inputs():
    return {name for name, _kind, _default in INPUTS}


def _runtime_inputs():
    """sockets ``build_shadow_chain()`` adds at runtime.

    They are legal on the group but must NOT be required: a group is built bare
    and only gains them when a shadow chain is built.  Leaving them out of the
    allowed set made the next ``shading_group()`` call read a freshly built chain
    as a stale group -- it renamed the live group aside and rebuilt a bare one,
    dropping the chain and the light socket with it.
    """
    return {SHADOW_MASK_SOCKET, SHADOW_WARMTH_SOCKET, SHADOW_LIGHT_POSITION, RIM_LIGHT_DIRECTION} | set(_LEGACY_FILL_INPUTS)


def stale_group(group):
    if group is None:
        return False
    present = _input_names(group)
    if _static_inputs() - present:
        return True
    return bool(present - (_static_inputs() | _runtime_inputs()))


def _retire(group):
    _invalidate_light()
    present = _input_names(group)
    missing = sorted(_static_inputs() - present)
    extra = sorted(present - (_static_inputs() | _runtime_inputs()))
    try:
        group.use_fake_user = False
    except Exception:
        pass
    group.name = SHADING_GROUP + "_old"
    print("[MikuMikuToon] the toon group is from an older version (missing %s | extra %s); renaming it aside and rebuilding a new group"
          % ("、".join(missing) or "none", "、".join(extra) or "none"))


def _interface_values(group):
    """defaults a rebuild must carry over (red line 3: never lose a tuned value)"""
    values = {}
    for socket in mmt_compat.group_sockets(group, "INPUT"):
        try:
            value = socket.default_value
        except Exception:
            continue
        values[socket.name] = tuple(value) if hasattr(value, "__len__") else float(value)
    return values


def _restore_values(group, values):
    for socket in mmt_compat.group_sockets(group, "INPUT"):
        if socket.name not in values:
            continue
        try:
            socket.default_value = values[socket.name]
        except Exception:
            pass


def _repoint(old, new):
    """material group nodes keep pointing at the retired tree unless they follow"""
    moved = 0
    for material in bpy.data.materials:
        tree = getattr(material, "node_tree", None)
        if tree is None:
            continue
        for node in tree.nodes:
            if node.bl_idname == "ShaderNodeGroup" and node.node_tree is old:
                node.node_tree = new
                moved += 1
    return moved


def shading_group():
    group = bpy.data.node_groups.get(SHADING_GROUP)
    if group is not None and len(group.nodes):
        # Face SDF: add the four ports in place *before* the staleness test, or
        # an older group would read as stale and be retired (losing its shadow
        # chain) instead of migrated.
        ensure_face_sdf_inputs(group)
    if group is not None and len(group.nodes) and stale_group(group):
        # a group from an older version is rebuilt, not patched: the rim gate is
        # a whole node chain, not one socket.  The interface defaults survive the
        # rebuild and the material nodes are moved onto the new group, so a user
        # who opened an old .blend keeps every value they tuned.
        values = _interface_values(group)
        _retire(group)
        rebuilt = build_shading_group()
        if rebuilt is not None:
            _restore_values(rebuilt, values)
            _repoint(group, rebuilt)
            if group.users == 0:
                try:
                    bpy.data.node_groups.remove(group)
                except Exception:
                    pass
            # a rebuilt group is bare: with Shadow Toon on, the shadow chain and
            # the two runtime ports it owns must come back immediately, or an
            # old .blend loses Shadow Mask / Shadow Light Position on first load.
            scene = getattr(bpy.context, "scene", None)
            if scene is not None and bool(getattr(scene, "mmt_shadow_toon", False)):
                shadow_refresh(scene)
        group = rebuilt
    if group is not None and len(group.nodes):
        if not is_modular_group(group):
            upgrade_modular_group(group, getattr(bpy.context, "scene", None))
        return group
    return build_shading_group()


# -------------------------------------------- Modular Sub-NodeGroups (4.3.4+)
SUB_PREFIX = "MMT_Sub_"
SUB_LIVE_LIGHT = "MMT_Sub_LiveLight"
SUB_BASE_COLOR = "MMT_Sub_BaseColor"
SUB_RIM_LIGHT = "MMT_Sub_RimLight"
SUB_FACE_SDF = "MMT_Sub_FaceSDF"
SUB_EXTRA_LIGHT = "MMT_Sub_ExtraLight"
SUB_MULTI_LIGHT = "MMT_Sub_MultiLight"
SUB_SHADOW_TINT = "MMT_Sub_ShadowTint"
SUB_TOON_SHADOW = "MMT_Sub_ToonShadow"

MODULAR_BASE_NODE = "MMT_Base_Color_Stage"
MODULAR_SHADOW_NODE = "MMT_Toon_Shadow_Stage"
MODULAR_RIM_NODE = "MMT_Rim_Light_Stage"


def _set_socket_default(socket, value):
    if socket is None or value is None or not hasattr(socket, "default_value"):
        return
    try:
        socket.default_value = value
    except Exception:
        pass


def _build_sub_group(name, inputs, outputs, builder, rebuild=False):
    """Create or reuse a clean framed MMT_Sub_* shader node group."""
    group = bpy.data.node_groups.get(name)
    if group is not None and len(group.nodes) and not rebuild:
        present_in = {s.name for s in mmt_compat.group_sockets(group, "INPUT")}
        present_out = {s.name for s in mmt_compat.group_sockets(group, "OUTPUT")}
        want_in = {item[0] for item in inputs}
        want_out = {item[0] for item in outputs}
        if want_in <= present_in and want_out <= present_out:
            return group
    if group is None:
        group = bpy.data.node_groups.new(name, "ShaderNodeTree")
    else:
        group.nodes.clear()
    present_in = {s.name for s in mmt_compat.group_sockets(group, "INPUT")}
    for sname, skind, default in inputs:
        if sname not in present_in:
            mmt_compat.add_group_socket(group, sname, "INPUT", skind)
        sock = next((s for s in mmt_compat.group_sockets(group, "INPUT")
                     if s.name == sname), None)
        _set_socket_default(sock, default)
    present_out = {s.name for s in mmt_compat.group_sockets(group, "OUTPUT")}
    for sname, skind in outputs:
        if sname not in present_out:
            mmt_compat.add_group_socket(group, sname, "OUTPUT", skind)
    builder(group)
    return group


def _mix_vector(tree, fac_sock, vec_a, vec_b, label, location):
    """Pick between *vec_a* (fac=0) and *vec_b* (fac=1) with runtime probing."""
    nodes, links = tree.nodes, tree.links
    lx, ly = location
    node = mmt_compat.gn_node(nodes, "ShaderNodeMix")
    if node is not None and hasattr(node, "data_type"):
        try:
            node.data_type = "VECTOR"
            node.label = label
            node.location = location
            fac = next((s for s in node.inputs if s.enabled and s.type == "VALUE"), None)
            vecs = [s for s in node.inputs if s.enabled and s.type == "VECTOR"]
            out = next((s for s in node.outputs if s.enabled and s.type == "VECTOR"), None)
            if fac is not None and len(vecs) >= 2 and out is not None:
                links.new(fac_sock, fac)
                links.new(vec_a, vecs[0])
                links.new(vec_b, vecs[1])
                return [node], out
        except Exception:
            pass
        nodes.remove(node)
    # Portable fallback for Blender builds without ShaderNodeMix VECTOR mode.
    inv = math_node(nodes, "SUBTRACT", None, label + " Inv", (lx, ly - 90))
    inv.inputs[0].default_value = 1.0
    links.new(fac_sock, inv.inputs[1])
    sa = nodes.new("ShaderNodeVectorMath")
    sa.operation = "SCALE"
    sa.label = label + " A"
    sa.location = (lx + 160, ly - 90)
    links.new(vec_a, sa.inputs[0])
    links.new(inv.outputs[0], sa.inputs["Scale"])
    sb = nodes.new("ShaderNodeVectorMath")
    sb.operation = "SCALE"
    sb.label = label + " B"
    sb.location = (lx + 160, ly + 60)
    links.new(vec_b, sb.inputs[0])
    links.new(fac_sock, sb.inputs["Scale"])
    add = nodes.new("ShaderNodeVectorMath")
    add.operation = "ADD"
    add.label = label
    add.location = (lx + 340, ly)
    links.new(sa.outputs["Vector"], add.inputs[0])
    links.new(sb.outputs["Vector"], add.inputs[1])
    return [inv, sa, sb, add], add.outputs["Vector"]


def _clamp_float(nodes, links, value_sock, lo, hi, label, location):
    """Clamp *value_sock* to [lo, hi] using ShaderNodeClamp when available."""
    node = mmt_compat.gn_node(nodes, "ShaderNodeClamp")
    if node is not None:
        node.label = label
        node.location = location
        try:
            node.clamp_type = "MINMAX"
        except Exception:
            pass
        links.new(value_sock, node.inputs[0])
        node.inputs[1].default_value = float(lo)
        node.inputs[2].default_value = float(hi)
        return [node], node.outputs[0]
    lx, ly = location
    c_lo = math_node(nodes, "MAXIMUM", lo, label + " Lo", (lx, ly))
    links.new(value_sock, c_lo.inputs[0])
    c_hi = math_node(nodes, "MINIMUM", hi, label + " Hi", (lx + 160, ly))
    links.new(c_lo.outputs[0], c_hi.inputs[0])
    return [c_lo, c_hi], c_hi.outputs[0]


def _hsv_shift_node(nodes, links, color_sock, sss_sock, label, location):
    """Apply T5 warm SSS shift: Hue +0.05*sss, Sat *(1+0.45*sss) in 3 nodes."""
    lx, ly = location
    hsv = mmt_compat.gn_node(nodes, "ShaderNodeHueSaturation")
    if hsv is not None:
        hue = math_node(nodes, "MULTIPLY_ADD", SHADOW_SSS_HUE_SHIFT,
                        label + " Hue", (lx, ly + 70))
        hue.inputs[2].default_value = 0.5
        links.new(sss_sock, hue.inputs[0])

        sat = math_node(nodes, "MULTIPLY_ADD", SHADOW_SSS_SATURATION,
                        label + " Sat", (lx, ly - 90))
        sat.inputs[2].default_value = 1.0
        links.new(sss_sock, sat.inputs[0])

        hsv.label = label + " Colour"
        hsv.location = (lx + 210, ly)
        hsv.inputs["Value"].default_value = 1.0
        hsv.inputs["Fac"].default_value = 1.0
        links.new(hue.outputs[0], hsv.inputs["Hue"])
        links.new(sat.outputs[0], hsv.inputs["Saturation"])
        links.new(color_sock, hsv.inputs["Color"])
        return [hue, sat, hsv], hsv.outputs[0]
    # Fallback to explicit HSV chain if Hue/Saturation node is absent.
    out = shadow_sss_chain(nodes, links, sss_sock, color_sock, color_sock, location, label)
    return [], out


def sub_live_light_group(rebuild=False):
    """Shared 4-node helper: live VIEW_LAYER main light with port fallback."""
    def _build(group):
        nodes, links = group.nodes, group.links
        src = nodes.new("NodeGroupInput")
        src.location = (-560, 0)
        out = nodes.new("NodeGroupOutput")
        out.location = (460, 0)
        attr_node, attr_out = mmt_compat.live_vector_node(
            group, LIVE_LIGHT_ATTR, LIVE_SHADOW_MARKER, (-340, 120))
        if attr_node is None or attr_out is None:
            links.new(src.outputs["Fallback Light"], out.inputs["Light Position"])
            return
        length = nodes.new("ShaderNodeVectorMath")
        length.operation = "LENGTH"
        length.label = "Live Light Length"
        length.location = (-140, 120)
        links.new(attr_out, length.inputs[0])

        flag = math_node(nodes, "GREATER_THAN", 0.001, "Has Live Light", (40, 120))
        links.new(length.outputs["Value"], flag.inputs[0])

        pick_nodes, picked = _mix_vector(
            group, flag.outputs[0], src.outputs["Fallback Light"], attr_out,
            "Select Live Light", (220, 40))
        links.new(picked, out.inputs["Light Position"])
        mmt_layout.frame(group, "实时主光 (GPU Uniform / 端口回退)",
                         [attr_node, length, flag] + pick_nodes,
                         color=mmt_layout.FRAME_LIGHT)

    return _build_sub_group(
        SUB_LIVE_LIGHT,
        (("Fallback Light", "NodeSocketVector", (0.0, 300.0, -400.0)),),
        (("Light Position", "NodeSocketVector"),),
        _build,
        rebuild=rebuild,
    )


def sub_base_color_group(rebuild=False):
    """Stage 1: Base Color x Brightness x Hue x Contrast + Specular + Detail Normal."""
    def _build(group):
        nodes, links = group.nodes, group.links
        src = nodes.new("NodeGroupInput")
        src.location = (-920, 40)
        out = nodes.new("NodeGroupOutput")
        out.location = (880, 180)

        # Frame 1: Base brightness / hue / contrast
        level = combine(nodes, (-640, 260), "Brightness RGB")
        for ch in ("Red", "Green", "Blue"):
            links.new(src.outputs["Brightness"], level.inputs[ch])
        bright, _, ba, bb, bright_out = mix(nodes, "MULTIPLY", 1.0, "x Brightness", (-420, 260))
        links.new(src.outputs["Base Color"], ba)
        links.new(level.outputs["Color"], bb)

        tinted, _, ta, tb, tint_out = mix(nodes, "MULTIPLY", 1.0, "x Hue", (-200, 260))
        links.new(bright_out, ta)
        links.new(src.outputs["Hue"], tb)

        contrast, cfac, ca, cb, contrast_out = mix(nodes, "MULTIPLY", 1.0, "Contrast", (20, 260))
        links.new(tint_out, ca)
        links.new(tint_out, cb)
        links.new(src.outputs["Contrast"], cfac)
        mmt_layout.frame(group, "① 基础明暗与色相", [level, bright, tinted, contrast],
                         color=mmt_layout.FRAME_COLOR)

        # Frame 2: Specular highlight
        spec_bsdf = nodes.new("ShaderNodeBsdfDiffuse")
        spec_bsdf.label = "Specular Light"
        spec_bsdf.location = (-640, -60)
        spec_rgb = nodes.new("ShaderNodeShaderToRGB")
        spec_rgb.label = "Specular to RGB"
        spec_rgb.location = (-440, -60)
        spec_bw = nodes.new("ShaderNodeRGBToBW")
        spec_bw.label = "Specular Luma"
        spec_bw.location = (-240, -60)
        links.new(spec_bsdf.outputs[0], spec_rgb.inputs[0])
        links.new(spec_rgb.outputs["Color"], spec_bw.inputs[0])
        spec_pow = math_node(nodes, "POWER", 0.55, "Specular Sharpness", (-40, -60), clamp=True)
        links.new(spec_bw.outputs[0], spec_pow.inputs[0])
        links.new(src.outputs["Specular Sharpness"], spec_pow.inputs[1])
        spec_mul = math_node(nodes, "MULTIPLY", None, "x Specular Strength", (160, -60), clamp=True)
        links.new(spec_pow.outputs[0], spec_mul.inputs[0])
        links.new(src.outputs["Specular Strength"], spec_mul.inputs[1])

        lit, lit_fac, lit_a, lit_b, lit_out = mix(nodes, "ADD", 0.0, "Add Specular", (380, 180))
        links.new(contrast_out, lit_a)
        links.new(src.outputs["Specular Color"], lit_b)
        links.new(spec_mul.outputs[0], lit_fac)
        mmt_layout.frame(group, "② 高光叠加 Specular",
                         [spec_bsdf, spec_rgb, spec_bw, spec_pow, spec_mul, lit],
                         color=mmt_layout.FRAME_LIGHT)

        # Frame 3: Detail normal view highlight
        geo = nodes.new("ShaderNodeNewGeometry")
        geo.location = (-640, -340)
        ddot = nodes.new("ShaderNodeVectorMath")
        ddot.operation = "DOT_PRODUCT"
        ddot.label = "Detail Normal · View"
        ddot.location = (-440, -340)
        links.new(src.outputs["Detail Normal"], ddot.inputs[0])
        links.new(geo.outputs["Incoming"], ddot.inputs[1])
        dabs = math_node(nodes, "ABSOLUTE", None, "|N·V|", (-240, -340))
        links.new(ddot.outputs["Value"], dabs.inputs[0])
        dface = math_node(nodes, "SUBTRACT", None, "1 - |N·V|", (-60, -340))
        dface.inputs[0].default_value = 1.0
        links.new(dabs.outputs[0], dface.inputs[1])
        dpow = math_node(nodes, "POWER", None, "Detail Sharpness", (120, -340), clamp=True)
        links.new(dface.outputs[0], dpow.inputs[0])
        links.new(src.outputs["Detail Sharpness"], dpow.inputs[1])
        dmul = math_node(nodes, "MULTIPLY", None, "x Detail Strength", (320, -340), clamp=True)
        links.new(dpow.outputs[0], dmul.inputs[0])
        links.new(src.outputs["Detail Strength"], dmul.inputs[1])

        detailed, dfac, da, db, detailed_out = mix(
            nodes, "ADD", 0.0, "Add Detail Normal", (620, 180))
        links.new(lit_out, da)
        links.new(src.outputs["Detail Color"], db)
        links.new(dmul.outputs[0], dfac)
        mmt_layout.frame(group, "③ 法线细节 Detail Normal",
                         [geo, ddot, dabs, dface, dpow, dmul, detailed],
                         color=mmt_layout.FRAME_MULTI)

        links.new(detailed_out, out.inputs["Color"])

    return _build_sub_group(
        SUB_BASE_COLOR,
        (
            ("Base Color", "NodeSocketColor", (0.8, 0.8, 0.8, 1.0)),
            ("Hue", "NodeSocketColor", (1.0, 0.99, 0.97, 1.0)),
            ("Brightness", "NodeSocketFloat", 1.05),
            ("Contrast", "NodeSocketFloat", 0.35),
            ("Specular Color", "NodeSocketColor", (0.0, 0.0, 0.0, 1.0)),
            ("Specular Sharpness", "NodeSocketFloat", 0.55),
            ("Specular Strength", "NodeSocketFloat", 0.0),
            ("Detail Color", "NodeSocketColor", (0.0, 0.0, 0.0, 1.0)),
            ("Detail Normal", "NodeSocketVector", (0.0, 0.0, 1.0)),
            ("Detail Sharpness", "NodeSocketFloat", 1.6),
            ("Detail Strength", "NodeSocketFloat", 0.0),
        ),
        (("Color", "NodeSocketColor"),),
        _build,
        rebuild=rebuild,
    )


def sub_rim_light_group(rebuild=False):
    """Stage 3: Fresnel outline rim gated by key-light half-Lambert direction."""
    live_grp = sub_live_light_group(rebuild=rebuild)

    def _build(group):
        nodes, links = group.nodes, group.links
        src = nodes.new("NodeGroupInput")
        src.location = (-960, 0)
        out = nodes.new("NodeGroupOutput")
        out.location = (760, 20)

        # Frame 1: Fresnel outline silhouette
        edge = fresnel(nodes, 2.0, (-660, 220), "Outline Edge")
        start = math_node(nodes, "SUBTRACT", None, "1 - Outline Width", (-660, 40))
        start.inputs[0].default_value = 1.0
        links.new(src.outputs["Outline Width"], start.inputs[1])
        width = math_node(nodes, "MAXIMUM", 0.02, "Width Floor", (-460, 40))
        links.new(src.outputs["Outline Width"], width.inputs[0])
        offset = math_node(nodes, "SUBTRACT", None, "Edge Offset", (-460, 220))
        links.new(edge.outputs["Fac"], offset.inputs[0])
        links.new(start.outputs[0], offset.inputs[1])
        shape = math_node(nodes, "DIVIDE", None, "Outline Width", (-260, 160), clamp=True)
        links.new(offset.outputs[0], shape.inputs[0])
        links.new(width.outputs[0], shape.inputs[1])
        level = math_node(nodes, "MULTIPLY", None, "x Outline Strength", (-60, 160), clamp=True)
        links.new(shape.outputs[0], level.inputs[0])
        links.new(src.outputs["Outline Strength"], level.inputs[1])
        mmt_layout.frame(group, "① 菲涅尔轮廓边缘",
                         [edge, start, width, offset, shape, level],
                         color=mmt_layout.FRAME_RIM)

        # Frame 2: Light-direction gate (1 - (1 - dir) * mask == Mix(mask, 1.0, dir))
        live = nodes.new("ShaderNodeGroup")
        live.node_tree = live_grp
        live.label = LIVE_RIM_MARKER
        live.location = (-660, -240)
        links.new(src.outputs[RIM_LIGHT_DIRECTION], live.inputs["Fallback Light"])

        geo = nodes.new("ShaderNodeNewGeometry")
        geo.location = (-660, -400)
        lvec = nodes.new("ShaderNodeVectorMath")
        lvec.operation = "SUBTRACT"
        lvec.label = "Rim Light Vector"
        lvec.location = (-440, -240)
        links.new(live.outputs["Light Position"], lvec.inputs[0])
        links.new(geo.outputs["Position"], lvec.inputs[1])

        lunit = nodes.new("ShaderNodeVectorMath")
        lunit.operation = "NORMALIZE"
        lunit.label = "Rim Light Unit"
        lunit.location = (-260, -240)
        links.new(lvec.outputs["Vector"], lunit.inputs[0])

        ldot = nodes.new("ShaderNodeVectorMath")
        ldot.operation = "DOT_PRODUCT"
        ldot.label = "Rim Light Dot"
        ldot.location = (-80, -240)
        links.new(lunit.outputs["Vector"], ldot.inputs[0])
        links.new(geo.outputs["Normal"], ldot.inputs[1])

        lwrap = math_node(nodes, "MULTIPLY_ADD", 0.5, "Rim Light Wrap", (100, -240))
        lwrap.inputs[2].default_value = 0.5
        links.new(ldot.outputs["Value"], lwrap.inputs[0])

        ldir = nodes.new("ShaderNodeMapRange")
        ldir.label = "Rim Light Direction"
        ldir.location = (280, -240)
        ldir.data_type = "FLOAT"
        ldir.interpolation_type = "SMOOTHSTEP"
        ldir.clamp = True
        ldir.inputs[1].default_value = RIM_DIRECTION_LOW
        ldir.inputs[2].default_value = RIM_DIRECTION_HIGH
        ldir.inputs[3].default_value = 0.0
        ldir.inputs[4].default_value = 1.0
        links.new(lwrap.outputs[0], ldir.inputs[0])

        gate_mix = mix_float(group, "Rim Light Gate", (480, -200), factor=0.0)
        gate_node, gfac, ga, gb, gate_out = gate_mix
        ga.default_value = 1.0
        links.new(src.outputs[RIM_LIGHT_MASK], gfac)
        links.new(ldir.outputs[0], gb)
        mmt_layout.frame(group, "② 逆光方向门控",
                         [live, geo, lvec, lunit, ldot, lwrap, ldir, gate_node],
                         color=mmt_layout.FRAME_LIGHT)

        gated = math_node(nodes, "MULTIPLY", None, "x Rim Light Gate", (520, 120), clamp=True)
        links.new(level.outputs[0], gated.inputs[0])
        links.new(gate_out, gated.inputs[1])

        rim_emit = nodes.new("ShaderNodeEmission")
        rim_emit.label = "Outline Light"
        rim_emit.location = (520, -40)
        rim_emit.inputs["Strength"].default_value = 1.0
        links.new(src.outputs["Outline Color"], rim_emit.inputs["Color"])

        links.new(gated.outputs[0], out.inputs["Rim Factor"])
        links.new(rim_emit.outputs["Emission"], out.inputs["Rim Shader"])

    return _build_sub_group(
        SUB_RIM_LIGHT,
        (
            ("Outline Color", "NodeSocketColor", (1.0, 0.88, 0.78, 1.0)),
            ("Outline Width", "NodeSocketFloat", 0.35),
            ("Outline Strength", "NodeSocketFloat", 0.0),
            (RIM_LIGHT_MASK, "NodeSocketFloat", 0.5),
            (RIM_LIGHT_DIRECTION, "NodeSocketVector", (0.0, 300.0, -400.0)),
        ),
        (
            ("Rim Factor", "NodeSocketFloat"),
            ("Rim Shader", "NodeSocketShader"),
        ),
        _build,
        rebuild=rebuild,
    )


def sub_face_sdf_group(rebuild=False):
    """Reusable Face SDF evaluator shared by Main Light, L2, L3, and Cycles."""
    def _build(group):
        nodes, links = group.nodes, group.links
        src = nodes.new("NodeGroupInput")
        src.location = (-1040, 0)
        out = nodes.new("NodeGroupOutput")
        out.location = (1060, 20)

        # Frame 1: Horizontal projection + R/G cheek channel selection
        flat = nodes.new("ShaderNodeVectorMath")
        flat.operation = "MULTIPLY"
        flat.label = "Horizontal XY"
        flat.location = (-780, 200)
        flat.inputs[1].default_value = (1.0, 1.0, 0.0)
        links.new(src.outputs["Light Vector"], flat.inputs[0])

        lxy = nodes.new("ShaderNodeVectorMath")
        lxy.operation = "NORMALIZE"
        lxy.label = "Face SDF Light Unit"
        lxy.location = (-600, 200)
        links.new(flat.outputs["Vector"], lxy.inputs[0])

        rdot = nodes.new("ShaderNodeVectorMath")
        rdot.operation = "DOT_PRODUCT"
        rdot.label = "Face SDF Right Dot"
        rdot.location = (-400, 260)
        links.new(src.outputs[HEAD_RIGHT], rdot.inputs[0])
        links.new(lxy.outputs["Vector"], rdot.inputs[1])

        side = math_node(nodes, "GREATER_THAN", 0.0, "Face SDF Side", (-200, 260))
        links.new(rdot.outputs["Value"], side.inputs[0])

        channels = mmt_compat.new_node(nodes, "ShaderNodeSeparateColor", "ShaderNodeSeparateRGB")
        channels.label = "Face SDF Channels"
        channels.location = (-200, 80)
        links.new(src.outputs[FACE_SDF], channels.inputs[0])

        pick = mix_float(group, "Face SDF Pick", (20, 200))
        pick_node, pfac, pa, pb, chosen = pick
        links.new(side.outputs[0], pfac)
        links.new(mmt_compat.gn_output(channels, "Green"), pa)
        links.new(mmt_compat.gn_output(channels, "Red"), pb)
        mmt_layout.frame(group, "① 左右面通道选择",
                         [flat, lxy, rdot, side, channels, pick_node],
                         color=mmt_layout.FRAME_SDF)

        # Frame 2: Azimuth acos/pi threshold + elevation bias
        fdot = nodes.new("ShaderNodeVectorMath")
        fdot.operation = "DOT_PRODUCT"
        fdot.label = "Face SDF Forward Dot"
        fdot.location = (-400, -140)
        links.new(src.outputs[HEAD_FORWARD], fdot.inputs[0])
        links.new(lxy.outputs["Vector"], fdot.inputs[1])

        cl_nodes, clamped = _clamp_float(
            nodes, links, fdot.outputs["Value"], -1.0, 1.0, "Clamp Dot", (-220, -140))
        angle = math_node(nodes, "ARCCOSINE", None, "Face SDF Angle", (-20, -140))
        links.new(clamped, angle.inputs[0])

        thr = math_node(nodes, "DIVIDE", math.pi, "Face SDF Threshold", (160, -140), clamp=True)
        links.new(angle.outputs[0], thr.inputs[0])

        shifted = math_node(nodes, "ADD", 0.0, "Face SDF Threshold Shift", (340, -140))
        links.new(thr.outputs[0], shifted.inputs[0])
        links.new(src.outputs["Threshold Shift"], shifted.inputs[1])

        z_sep = nodes.new("ShaderNodeSeparateXYZ")
        z_sep.label = "Elev Z"
        z_sep.location = (-220, -340)
        links.new(src.outputs["Light Unit"], z_sep.inputs[0])

        z_abs = math_node(nodes, "ABSOLUTE", None, "|L.z|", (-20, -340))
        links.new(z_sep.outputs["Z"], z_abs.inputs[0])

        z_bias = nodes.new("ShaderNodeMapRange")
        z_bias.label = "Elev Bias"
        z_bias.location = (160, -340)
        z_bias.data_type = "FLOAT"
        z_bias.interpolation_type = "LINEAR"
        z_bias.clamp = True
        z_bias.inputs[1].default_value = 0.78
        z_bias.inputs[2].default_value = 1.0
        z_bias.inputs[3].default_value = 0.0
        z_bias.inputs[4].default_value = 0.22 * 0.65
        links.new(z_abs.outputs[0], z_bias.inputs[0])

        eff = math_node(nodes, "ADD", None, "Eff Threshold", (520, -220), clamp=True)
        links.new(shifted.outputs[0], eff.inputs[0])
        links.new(z_bias.outputs[0], eff.inputs[1])
        mmt_layout.frame(group, "② 夹角与仰角阈值",
                         [fdot] + cl_nodes + [angle, thr, shifted, z_sep, z_abs, z_bias, eff],
                         color=mmt_layout.FRAME_LIGHT)

        # Frame 3: Hard cel edge & warm SSS edge masks
        lo = math_node(nodes, "SUBTRACT", None, "Face SDF Low", (680, 140))
        links.new(eff.outputs[0], lo.inputs[0])
        links.new(src.outputs["Edge Half"], lo.inputs[1])
        hi = math_node(nodes, "ADD", None, "Face SDF High", (680, -20))
        links.new(eff.outputs[0], hi.inputs[0])
        links.new(src.outputs["Edge Half"], hi.inputs[1])

        mask = nodes.new("ShaderNodeMapRange")
        mask.label = "Face SDF Mask"
        mask.location = (860, 140)
        mask.data_type = "FLOAT"
        mask.interpolation_type = "SMOOTHSTEP"
        mask.clamp = True
        links.new(chosen, mask.inputs[0])
        links.new(lo.outputs[0], mask.inputs[1])
        links.new(hi.outputs[0], mask.inputs[2])
        mask.inputs[3].default_value = 0.0
        mask.inputs[4].default_value = 1.0

        sss_lo = math_node(nodes, "ADD", None, "Face SDF SSS Low", (680, -180))
        links.new(eff.outputs[0], sss_lo.inputs[0])
        links.new(src.outputs["SSS Low"], sss_lo.inputs[1])
        sss_hi = math_node(nodes, "ADD", None, "Face SDF SSS High", (680, -340))
        links.new(eff.outputs[0], sss_hi.inputs[0])
        links.new(src.outputs["SSS High"], sss_hi.inputs[1])

        sss_mask = nodes.new("ShaderNodeMapRange")
        sss_mask.label = "Face SDF SSS Mask"
        sss_mask.location = (860, -180)
        sss_mask.data_type = "FLOAT"
        sss_mask.interpolation_type = "SMOOTHSTEP"
        sss_mask.clamp = True
        links.new(chosen, sss_mask.inputs[0])
        links.new(sss_lo.outputs[0], sss_mask.inputs[1])
        links.new(sss_hi.outputs[0], sss_mask.inputs[2])
        sss_mask.inputs[3].default_value = 0.0
        sss_mask.inputs[4].default_value = 1.0
        mmt_layout.frame(group, "③ 硬边界与暖色 SSS",
                         [lo, hi, mask, sss_lo, sss_hi, sss_mask],
                         color=mmt_layout.FRAME_OUTPUT)

        links.new(mask.outputs[0], out.inputs["Mask"])
        links.new(sss_mask.outputs[0], out.inputs["SSS Mask"])

    return _build_sub_group(
        SUB_FACE_SDF,
        (
            ("Light Vector", "NodeSocketVector", (0.0, -1.0, 0.0)),
            ("Light Unit", "NodeSocketVector", (0.0, -1.0, 0.0)),
            (FACE_SDF, "NodeSocketColor", (0.5, 0.5, 0.5, 1.0)),
            (HEAD_FORWARD, "NodeSocketVector", (0.0, -1.0, 0.0)),
            (HEAD_RIGHT, "NodeSocketVector", (1.0, 0.0, 0.0)),
            ("Threshold Shift", "NodeSocketFloat", 0.0),
            ("Edge Half", "NodeSocketFloat", FACE_SDF_HALF),
            ("SSS Low", "NodeSocketFloat", FACE_SDF_SSS_LOW),
            ("SSS High", "NodeSocketFloat", FACE_SDF_SSS_HIGH),
        ),
        (
            ("Mask", "NodeSocketFloat"),
            ("SSS Mask", "NodeSocketFloat"),
        ),
        _build,
        rebuild=rebuild,
    )


def sub_extra_light_group(rebuild=False):
    """Reusable single extra-light (L2 / L3) N.L + Face SDF evaluator."""
    sdf_grp = sub_face_sdf_group(rebuild=rebuild)

    def _build(group):
        nodes, links = group.nodes, group.links
        src = nodes.new("NodeGroupInput")
        src.location = (-860, 0)
        out = nodes.new("NodeGroupOutput")
        out.location = (760, 40)

        # Frame 1: Geometric N.L step
        geo = nodes.new("ShaderNodeNewGeometry")
        geo.location = (-620, 140)
        lvec = nodes.new("ShaderNodeVectorMath")
        lvec.operation = "SUBTRACT"
        lvec.label = "Light Vector"
        lvec.location = (-420, 200)
        links.new(src.outputs["Light Position"], lvec.inputs[0])
        links.new(geo.outputs["Position"], lvec.inputs[1])

        lunit = nodes.new("ShaderNodeVectorMath")
        lunit.operation = "NORMALIZE"
        lunit.label = "Light Unit"
        lunit.location = (-240, 200)
        links.new(lvec.outputs["Vector"], lunit.inputs[0])

        dot = nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        dot.label = "N · L"
        dot.location = (-60, 200)
        links.new(geo.outputs["Normal"], dot.inputs[0])
        links.new(lunit.outputs["Vector"], dot.inputs[1])

        wrap = math_node(nodes, "MULTIPLY_ADD", 0.5, "Half Lambert", (120, 200))
        wrap.inputs[2].default_value = 0.5
        links.new(dot.outputs["Value"], wrap.inputs[0])

        step = nodes.new("ShaderNodeMapRange")
        step.label = "Extra Light Step"
        step.location = (300, 200)
        step.data_type = "FLOAT"
        step.interpolation_type = "SMOOTHSTEP"
        step.clamp = True
        links.new(wrap.outputs[0], step.inputs[0])
        links.new(src.outputs["Threshold Low"], step.inputs[1])
        links.new(src.outputs["Threshold High"], step.inputs[2])
        step.inputs[3].default_value = 0.0
        step.inputs[4].default_value = 1.0
        mmt_layout.frame(group, "① 补光 N·L 明暗",
                         [geo, lvec, lunit, dot, wrap, step],
                         color=mmt_layout.FRAME_LIGHT)

        # Frame 2: Reuse MMT_Sub_FaceSDF & weight
        sdf = nodes.new("ShaderNodeGroup")
        sdf.node_tree = sdf_grp
        sdf.label = "Face SDF"
        sdf.location = (40, -140)
        links.new(lvec.outputs["Vector"], sdf.inputs["Light Vector"])
        links.new(lunit.outputs["Vector"], sdf.inputs["Light Unit"])
        links.new(src.outputs[FACE_SDF], sdf.inputs[FACE_SDF])
        links.new(src.outputs[HEAD_FORWARD], sdf.inputs[HEAD_FORWARD])
        links.new(src.outputs[HEAD_RIGHT], sdf.inputs[HEAD_RIGHT])
        links.new(src.outputs["SDF Shift"], sdf.inputs["Threshold Shift"])
        links.new(src.outputs["SDF Half"], sdf.inputs["Edge Half"])

        pick = mix_float(group, "Use Face SDF", (340, -80))
        pick_node, pfac, pa, pb, picked = pick
        links.new(src.outputs[FACE_SDF_USE], pfac)
        links.new(step.outputs[0], pa)
        links.new(sdf.outputs["Mask"], pb)

        weighted = math_node(nodes, "MULTIPLY", None, "x Light Weight", (540, 40))
        links.new(picked, weighted.inputs[0])
        links.new(src.outputs["Weight"], weighted.inputs[1])
        mmt_layout.frame(group, "② 面部 SDF 切换与加权",
                         [sdf, pick_node, weighted],
                         color=mmt_layout.FRAME_SDF)

        links.new(weighted.outputs[0], out.inputs["Lit Weight"])

    return _build_sub_group(
        SUB_EXTRA_LIGHT,
        (
            ("Light Position", "NodeSocketVector", (0.0, 0.0, 0.0)),
            ("Weight", "NodeSocketFloat", 0.0),
            (FACE_SDF_USE, "NodeSocketFloat", 0.0),
            (FACE_SDF, "NodeSocketColor", (0.5, 0.5, 0.5, 1.0)),
            (HEAD_FORWARD, "NodeSocketVector", (0.0, -1.0, 0.0)),
            (HEAD_RIGHT, "NodeSocketVector", (1.0, 0.0, 0.0)),
            ("Threshold Low", "NodeSocketFloat", SHADOW_THRESHOLD - 0.0005),
            ("Threshold High", "NodeSocketFloat", SHADOW_THRESHOLD + 0.0005),
            ("SDF Shift", "NodeSocketFloat", 0.0),
            ("SDF Half", "NodeSocketFloat", FACE_SDF_HALF),
        ),
        (("Lit Weight", "NodeSocketFloat"),),
        _build,
        rebuild=rebuild,
    )


def sub_multi_light_group(rebuild=False):
    """Multi-light GPU uniform combiner (L2 + L3 + 3-light color tint)."""
    extra_grp = sub_extra_light_group(rebuild=rebuild)

    def _build(group):
        nodes, links = group.nodes, group.links
        src = nodes.new("NodeGroupInput")
        src.location = (-1040, 0)
        out = nodes.new("NodeGroupOutput")
        out.location = (1060, 0)

        if not _live_attr_supported():
            out.inputs["Extra Lit"].default_value = 0.0
            out.inputs["Light Tint"].default_value = (1.0, 1.0, 1.0, 1.0)
            return

        # Frame 1: VIEW_LAYER GPU Uniform attributes
        w_node, w_vec = mmt_compat.live_vector_node(
            group, LIVE_LIGHT_WEIGHTS_ATTR, "Shadow Toon Multi Weights", (-780, 280))
        c1_node, c1_vec = mmt_compat.live_vector_node(
            group, LIVE_LIGHT1_COL_ATTR, "Light 1 Color", (-780, 140))
        l2_node, l2_vec = mmt_compat.live_vector_node(
            group, LIVE_LIGHT2_ATTR, LIVE_MULTI_MARKER, (-780, 0))
        c2_node, c2_vec = mmt_compat.live_vector_node(
            group, LIVE_LIGHT2_COL_ATTR, "Light 2 Color", (-780, -140))
        l3_node, l3_vec = mmt_compat.live_vector_node(
            group, LIVE_LIGHT3_ATTR, "Light 3 Pos", (-780, -280))
        c3_node, c3_vec = mmt_compat.live_vector_node(
            group, LIVE_LIGHT3_COL_ATTR, "Light 3 Color", (-780, -420))

        w_sep = nodes.new("ShaderNodeSeparateXYZ")
        w_sep.label = "Weights (w2, w3, live)"
        w_sep.location = (-560, 280)
        links.new(w_vec, w_sep.inputs[0])

        live_flag = math_node(nodes, "GREATER_THAN", 0.5, "Multi Live Flag", (-360, 320))
        links.new(w_sep.outputs["Z"], live_flag.inputs[0])
        mmt_layout.frame(group, "① 实时多光源属性 (VIEW_LAYER)",
                         [w_node, c1_node, l2_node, c2_node, l3_node, c3_node, w_sep, live_flag],
                         color=mmt_layout.FRAME_MULTI)

        # Frame 2: Reuse MMT_Sub_ExtraLight for L2 and L3
        def _extra(label, lpos, weight, y):
            node = nodes.new("ShaderNodeGroup")
            node.node_tree = extra_grp
            node.label = label
            node.location = (-140, y)
            links.new(lpos, node.inputs["Light Position"])
            links.new(weight, node.inputs["Weight"])
            for sname in (FACE_SDF_USE, FACE_SDF, HEAD_FORWARD, HEAD_RIGHT,
                          "Threshold Low", "Threshold High", "SDF Shift", "SDF Half"):
                links.new(src.outputs[sname], node.inputs[sname])
            return node

        l2_eval = _extra("补光 L2", l2_vec, w_sep.outputs["X"], 100)
        l3_eval = _extra("补光 L3", l3_vec, w_sep.outputs["Y"], -220)

        extra_raw = math_node(nodes, "ADD", None, "L2 + L3", (120, 40))
        links.new(l2_eval.outputs["Lit Weight"], extra_raw.inputs[0])
        links.new(l3_eval.outputs["Lit Weight"], extra_raw.inputs[1])

        extra_cap = math_node(nodes, "MINIMUM", 1.0, "Extra Lit", (300, 140))
        links.new(extra_raw.outputs[0], extra_cap.inputs[0])
        mmt_layout.frame(group, "② 补光 L2 / L3 求值",
                         [l2_eval, l3_eval, extra_raw, extra_cap],
                         color=mmt_layout.FRAME_LIGHT)

        # Frame 3: Weighted 3-light color average
        cs1 = nodes.new("ShaderNodeVectorMath")
        cs1.operation = "SCALE"
        cs1.label = "C1 × w1"
        cs1.location = (120, -140)
        links.new(c1_vec, cs1.inputs[0])
        links.new(src.outputs["Primary Lit"], cs1.inputs["Scale"])

        cs2 = nodes.new("ShaderNodeVectorMath")
        cs2.operation = "SCALE"
        cs2.label = "C2 × w2"
        cs2.location = (120, -280)
        links.new(c2_vec, cs2.inputs[0])
        links.new(l2_eval.outputs["Lit Weight"], cs2.inputs["Scale"])

        cs3 = nodes.new("ShaderNodeVectorMath")
        cs3.operation = "SCALE"
        cs3.label = "C3 × w3"
        cs3.location = (120, -420)
        links.new(c3_vec, cs3.inputs[0])
        links.new(l3_eval.outputs["Lit Weight"], cs3.inputs["Scale"])

        c12 = nodes.new("ShaderNodeVectorMath")
        c12.operation = "ADD"
        c12.label = "C1 + C2"
        c12.location = (300, -200)
        links.new(cs1.outputs["Vector"], c12.inputs[0])
        links.new(cs2.outputs["Vector"], c12.inputs[1])

        c123 = nodes.new("ShaderNodeVectorMath")
        c123.operation = "ADD"
        c123.label = "C1 + C2 + C3"
        c123.location = (480, -240)
        links.new(c12.outputs["Vector"], c123.inputs[0])
        links.new(cs3.outputs["Vector"], c123.inputs[1])

        wsum = math_node(nodes, "ADD", None, "Weight Sum", (300, -40))
        links.new(src.outputs["Primary Lit"], wsum.inputs[0])
        links.new(extra_raw.outputs[0], wsum.inputs[1])

        wsafe = math_node(nodes, "MAXIMUM", 0.0001, "Safe Sum", (480, -40))
        links.new(wsum.outputs[0], wsafe.inputs[0])
        invw = math_node(nodes, "DIVIDE", None, "1 / Sum", (640, -40))
        invw.inputs[0].default_value = 1.0
        links.new(wsafe.outputs[0], invw.inputs[1])

        avg = nodes.new("ShaderNodeVectorMath")
        avg.operation = "SCALE"
        avg.label = "Average Light Color"
        avg.location = (640, -220)
        links.new(c123.outputs["Vector"], avg.inputs[0])
        links.new(invw.outputs[0], avg.inputs["Scale"])

        tot_lit = math_node(nodes, "MINIMUM", 1.0, "Total Lit", (480, 120))
        links.new(wsum.outputs[0], tot_lit.inputs[0])

        tint_fac = math_node(nodes, "MULTIPLY", None, "Tint Factor", (640, 120), clamp=True)
        links.new(live_flag.outputs[0], tint_fac.inputs[0])
        links.new(tot_lit.outputs[0], tint_fac.inputs[1])

        tint_mix, tfac, ta, tb, tint_out = mix(nodes, "MIX", 0.0, "Light Tint", (840, -40))
        ta.default_value = (1.0, 1.0, 1.0, 1.0)
        links.new(tint_fac.outputs[0], tfac)
        links.new(avg.outputs["Vector"], tb)
        mmt_layout.frame(group, "③ 三光源色彩加权",
                         [cs1, cs2, cs3, c12, c123, wsum, wsafe, invw, avg,
                          tot_lit, tint_fac, tint_mix],
                         color=mmt_layout.FRAME_COLOR)

        links.new(extra_cap.outputs[0], out.inputs["Extra Lit"])
        links.new(tint_out, out.inputs["Light Tint"])

    return _build_sub_group(
        SUB_MULTI_LIGHT,
        (
            ("Primary Lit", "NodeSocketFloat", 1.0),
            (FACE_SDF_USE, "NodeSocketFloat", 0.0),
            (FACE_SDF, "NodeSocketColor", (0.5, 0.5, 0.5, 1.0)),
            (HEAD_FORWARD, "NodeSocketVector", (0.0, -1.0, 0.0)),
            (HEAD_RIGHT, "NodeSocketVector", (1.0, 0.0, 0.0)),
            ("Threshold Low", "NodeSocketFloat", SHADOW_THRESHOLD - 0.0005),
            ("Threshold High", "NodeSocketFloat", SHADOW_THRESHOLD + 0.0005),
            ("SDF Shift", "NodeSocketFloat", 0.0),
            ("SDF Half", "NodeSocketFloat", FACE_SDF_HALF),
        ),
        (
            ("Extra Lit", "NodeSocketFloat"),
            ("Light Tint", "NodeSocketColor"),
        ),
        _build,
        rebuild=rebuild,
    )


def sub_shadow_tint_group(tint=None, scene=None, rebuild=False):
    """3-Band Genshin Shadow Tint: Skin Warmth + Warm SSS Mid-Band + Shadow Mask."""
    dark = tint if tint is not None else (_scene_tint(scene) if scene is not None else SHADOW_DEFAULT_TINT)
    lit = _scene_lit(scene) if scene is not None else SHADOW_DEFAULT_LIT

    def _build(group):
        nodes, links = group.nodes, group.links
        src = nodes.new("NodeGroupInput")
        src.location = (-860, 0)
        out = nodes.new("NodeGroupOutput")
        out.location = (740, 80)

        # Frame 1: Skin warm shadow & SSS warm mid-band color
        skin_mix, sfac, sa, sb, dark_out = mix(nodes, "MIX", 0.0, SHADOW_SKIN_MIX, (-580, 200))
        sa.default_value = dark
        sb.default_value = _skin_tint(dark)
        links.new(src.outputs[SHADOW_WARMTH_SOCKET], sfac)

        mid_base, _, ma, mb, mid_raw = mix(nodes, "MIX", 0.5, SHADOW_MID, (-360, -20))
        links.new(dark_out, ma)
        mb.default_value = lit

        hsv_nodes, mid_out = _hsv_shift_node(
            nodes, links, mid_raw, src.outputs[SHADOW_SSS], SHADOW_MID, (-140, -20))
        mmt_layout.frame(group, "① 皮肤暖影与 SSS 过渡色",
                         [skin_mix, mid_base] + hsv_nodes,
                         color=mmt_layout.FRAME_RIM)

        # Frame 2: Shadow Mask gate (Mix(mask, 1.0, step)) + 3-band blend
        m1 = mix_float(group, SHADOW_MASK_THREE, (80, 260))
        m1_node, m1_fac, m1_a, m1_b, f1 = m1
        m1_a.default_value = 1.0
        links.new(src.outputs[SHADOW_MASK_SOCKET], m1_fac)
        links.new(src.outputs["Step Low"], m1_b)

        m2 = mix_float(group, SHADOW_MASK_SIX, (280, 260))
        m2_node, m2_fac, m2_a, m2_b, f2 = m2
        m2_a.default_value = 1.0
        links.new(src.outputs[SHADOW_MASK_SOCKET], m2_fac)
        links.new(src.outputs["Step High"], m2_b)

        b1, b1_fac, b1_a, b1_b, b1_out = mix(nodes, "MIX", 0.0, SHADOW_BAND_ONE, (280, 40))
        links.new(f1, b1_fac)
        links.new(dark_out, b1_a)
        links.new(mid_out, b1_b)

        b2, b2_fac, b2_a, b2_b, b2_out = mix(nodes, "MIX", 0.0, SHADOW_BAND_TWO, (500, 80))
        links.new(f2, b2_fac)
        links.new(b1_out, b2_a)
        b2_b.default_value = lit
        mmt_layout.frame(group, "② 三段阴影混合与遮罩",
                         [m1_node, m2_node, b1, b2],
                         color=mmt_layout.FRAME_OUTPUT)

        links.new(b2_out, out.inputs["Shadow Tint"])

    return _build_sub_group(
        SUB_SHADOW_TINT,
        (
            ("Step Low", "NodeSocketFloat", 1.0),
            ("Step High", "NodeSocketFloat", 1.0),
            (SHADOW_MASK_SOCKET, "NodeSocketFloat", 1.0),
            (SHADOW_WARMTH_SOCKET, "NodeSocketFloat", 0.0),
            (SHADOW_SSS, "NodeSocketFloat", SHADOW_SSS_DEFAULT),
        ),
        (("Shadow Tint", "NodeSocketColor"),),
        _build,
        rebuild=rebuild,
    )


def sub_toon_shadow_group(tint=None, scene=None, rebuild=False):
    """Stage 2: Complete modular Toon Shadow (Main N.L + Face SDF + Multi-Light + Tint)."""
    live_grp = sub_live_light_group(rebuild=rebuild)
    sdf_grp = sub_face_sdf_group(rebuild=rebuild)
    multi_grp = sub_multi_light_group(rebuild=rebuild)
    tint_grp = sub_shadow_tint_group(tint=tint, scene=scene, rebuild=rebuild)

    threshold = _scene_threshold(scene) if scene is not None else SHADOW_THRESHOLD
    soft = _scene_softness(scene) if scene is not None else SHADOW_SOFTNESS
    half = max(0.0005, soft * SHADOW_SOFTNESS_SCALE)
    sdf_shift = threshold - SHADOW_THRESHOLD
    sdf_half = FACE_SDF_HALF + soft * FACE_SDF_SOFTNESS_SCALE

    def _build(group):
        nodes, links = group.nodes, group.links
        src = nodes.new("NodeGroupInput")
        src.location = (-1080, 0)
        out = nodes.new("NodeGroupOutput")
        out.location = (1100, 120)

        # Frame 1: Main light N.L + Face SDF switch
        live = nodes.new("ShaderNodeGroup")
        live.node_tree = live_grp
        live.label = "主光源位置"
        live.location = (-820, 260)
        links.new(src.outputs[SHADOW_LIGHT_POSITION], live.inputs["Fallback Light"])

        geo = nodes.new("ShaderNodeNewGeometry")
        geo.label = SHADOW_NORMAL
        geo.location = (-820, 60)

        lvec = nodes.new("ShaderNodeVectorMath")
        lvec.operation = "SUBTRACT"
        lvec.label = SHADOW_LIGHT_VECTOR
        lvec.location = (-580, 240)
        links.new(live.outputs["Light Position"], lvec.inputs[0])
        links.new(geo.outputs["Position"], lvec.inputs[1])

        lunit = nodes.new("ShaderNodeVectorMath")
        lunit.operation = "NORMALIZE"
        lunit.label = SHADOW_LIGHT_UNIT
        lunit.location = (-400, 240)
        links.new(lvec.outputs["Vector"], lunit.inputs[0])

        dot = nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        dot.label = SHADOW_DOT
        dot.location = (-220, 240)
        links.new(geo.outputs["Normal"], dot.inputs[0])
        links.new(lunit.outputs["Vector"], dot.inputs[1])

        wrap = math_node(nodes, "MULTIPLY_ADD", 0.5, SHADOW_WRAP, (-40, 240))
        wrap.inputs[2].default_value = 0.5
        links.new(dot.outputs["Value"], wrap.inputs[0])

        step = nodes.new("ShaderNodeMapRange")
        step.label = SHADOW_STEP
        step.location = (140, 320)
        step.data_type = "FLOAT"
        step.interpolation_type = "SMOOTHSTEP"
        step.clamp = True
        step.inputs[1].default_value = threshold - half
        step.inputs[2].default_value = threshold + half
        links.new(wrap.outputs[0], step.inputs[0])

        step_h = nodes.new("ShaderNodeMapRange")
        step_h.label = SHADOW_STEP_HIGH
        step_h.location = (140, 100)
        step_h.data_type = "FLOAT"
        step_h.interpolation_type = "SMOOTHSTEP"
        step_h.clamp = True
        step_h.inputs[1].default_value = threshold + SHADOW_BAND_GAP - half
        step_h.inputs[2].default_value = threshold + SHADOW_BAND_GAP + half
        links.new(wrap.outputs[0], step_h.inputs[0])

        sdf = nodes.new("ShaderNodeGroup")
        sdf.node_tree = sdf_grp
        sdf.label = "面部 SDF 阴影"
        sdf.location = (-220, -140)
        links.new(lvec.outputs["Vector"], sdf.inputs["Light Vector"])
        links.new(lunit.outputs["Vector"], sdf.inputs["Light Unit"])
        links.new(src.outputs[FACE_SDF], sdf.inputs[FACE_SDF])
        links.new(src.outputs[HEAD_FORWARD], sdf.inputs[HEAD_FORWARD])
        links.new(src.outputs[HEAD_RIGHT], sdf.inputs[HEAD_RIGHT])
        sdf.inputs["Threshold Shift"].default_value = sdf_shift
        sdf.inputs["Edge Half"].default_value = sdf_half
        sdf.inputs["SSS Low"].default_value = sdf_half * 0.25
        sdf.inputs["SSS High"].default_value = sdf_half * 3.0

        sm_lo = mix_float(group, FACE_SDF_PREFIX + " Smooth Step", (360, 260))
        sm_lo_n, lo_fac, lo_a, lo_b, step_lo = sm_lo
        links.new(src.outputs[FACE_SDF_USE], lo_fac)
        links.new(step.outputs[0], lo_a)
        links.new(sdf.outputs["Mask"], lo_b)

        sm_hi = mix_float(group, FACE_SDF_PREFIX + " Smooth High", (360, 60))
        sm_hi_n, hi_fac, hi_a, hi_b, step_hi = sm_hi
        links.new(src.outputs[FACE_SDF_USE], hi_fac)
        links.new(step_h.outputs[0], hi_a)
        links.new(sdf.outputs["SSS Mask"], hi_b)

        mmt_layout.frame(group, "① 主光源明暗 (N·L / 面部 SDF)",
                         [live, geo, lvec, lunit, dot, wrap, step, step_h,
                          sdf, sm_lo_n, sm_hi_n],
                         color=mmt_layout.FRAME_LIGHT)

        # Frame 2: Multi-light (L2 + L3 + 3-light color tint)
        multi = nodes.new("ShaderNodeGroup")
        multi.node_tree = multi_grp
        multi.label = "多光源叠加 (L2/L3)"
        multi.location = (360, -240)
        links.new(step_lo, multi.inputs["Primary Lit"])
        links.new(src.outputs[FACE_SDF_USE], multi.inputs[FACE_SDF_USE])
        links.new(src.outputs[FACE_SDF], multi.inputs[FACE_SDF])
        links.new(src.outputs[HEAD_FORWARD], multi.inputs[HEAD_FORWARD])
        links.new(src.outputs[HEAD_RIGHT], multi.inputs[HEAD_RIGHT])
        multi.inputs["Threshold Low"].default_value = threshold - half
        multi.inputs["Threshold High"].default_value = threshold + half
        multi.inputs["SDF Shift"].default_value = sdf_shift
        multi.inputs["SDF Half"].default_value = sdf_half

        add_lo = math_node(nodes, "ADD", None, "Shadow Toon Multi Step", (600, 240), clamp=True)
        links.new(step_lo, add_lo.inputs[0])
        links.new(multi.outputs["Extra Lit"], add_lo.inputs[1])

        add_hi = math_node(nodes, "ADD", None, "Shadow Toon Multi High", (600, 60), clamp=True)
        links.new(step_hi, add_hi.inputs[0])
        links.new(multi.outputs["Extra Lit"], add_hi.inputs[1])
        mmt_layout.frame(group, "② 多光源叠加", [multi, add_lo, add_hi],
                         color=mmt_layout.FRAME_MULTI)

        # Frame 3: 3-Band shadow tint & base color multiply
        stint = nodes.new("ShaderNodeGroup")
        stint.node_tree = tint_grp
        stint.label = "三段阴影染色"
        stint.location = (780, 120)
        links.new(add_lo.outputs[0], stint.inputs["Step Low"])
        links.new(add_hi.outputs[0], stint.inputs["Step High"])
        links.new(src.outputs[SHADOW_MASK_SOCKET], stint.inputs[SHADOW_MASK_SOCKET])
        links.new(src.outputs[SHADOW_WARMTH_SOCKET], stint.inputs[SHADOW_WARMTH_SOCKET])
        links.new(src.outputs[SHADOW_SSS], stint.inputs[SHADOW_SSS])

        ltint, _, lta, ltb, ltint_out = mix(
            nodes, "MULTIPLY", 1.0, "Shadow Toon Multi Tint", (780, -140))
        links.new(stint.outputs["Shadow Tint"], lta)
        links.new(multi.outputs["Light Tint"], ltb)

        mult, _, ma, mb, final_out = mix(
            nodes, "MULTIPLY", 1.0, SHADOW_MULTIPLY, (940, 120))
        links.new(src.outputs["Color"], ma)
        links.new(ltint_out, mb)
        mmt_layout.frame(group, "③ 三段阴影着色输出", [stint, ltint, mult],
                         color=mmt_layout.FRAME_OUTPUT)

        links.new(final_out, out.inputs["Color"])

    return _build_sub_group(
        SUB_TOON_SHADOW,
        (
            ("Color", "NodeSocketColor", (1.0, 1.0, 1.0, 1.0)),
            (SHADOW_LIGHT_POSITION, "NodeSocketVector", (0.0, 300.0, -400.0)),
            (SHADOW_MASK_SOCKET, "NodeSocketFloat", 1.0),
            (SHADOW_WARMTH_SOCKET, "NodeSocketFloat", 0.0),
            (SHADOW_SSS, "NodeSocketFloat", SHADOW_SSS_DEFAULT),
            (FACE_SDF, "NodeSocketColor", (0.5, 0.5, 0.5, 1.0)),
            (FACE_SDF_USE, "NodeSocketFloat", 0.0),
            (HEAD_FORWARD, "NodeSocketVector", (0.0, -1.0, 0.0)),
            (HEAD_RIGHT, "NodeSocketVector", (1.0, 0.0, 0.0)),
        ),
        (("Color", "NodeSocketColor"),),
        _build,
        rebuild=rebuild,
    )


def is_modular_group(group):
    """True when *group* uses the clean 9-node modular MMT_Sub_* architecture."""
    if group is None:
        return False
    return group.nodes.get(MODULAR_BASE_NODE) is not None


def _populate_modular_shading(group):
    """Populate *group* with the clean 9-node top-level MMT shading pipeline."""
    base_grp = sub_base_color_group()
    rim_grp = sub_rim_light_group()
    nodes, links = group.nodes, group.links
    nodes.clear()

    source = nodes.new("NodeGroupInput")
    source.location = (-880, 0)
    sink = nodes.new("NodeGroupOutput")
    sink.location = (860, 60)

    # 1. Base Color stage
    base = nodes.new("ShaderNodeGroup")
    base.name = MODULAR_BASE_NODE
    base.label = "1. 基础调色 Base Color"
    base.node_tree = base_grp
    base.location = (-560, 200)
    for sname in ("Base Color", "Hue", "Brightness", "Contrast",
                  "Specular Color", "Specular Sharpness", "Specular Strength",
                  "Detail Color", "Detail Normal", "Detail Sharpness", "Detail Strength"):
        if sname in source.outputs and sname in base.inputs:
            links.new(source.outputs[sname], base.inputs[sname])

    # 3. Rim Light stage (stage 2 Toon Shadow inserts cleanly between base & main)
    rim = nodes.new("ShaderNodeGroup")
    rim.name = MODULAR_RIM_NODE
    rim.label = "3. 逆光边缘光 Rim Light"
    rim.node_tree = rim_grp
    rim.location = (-220, -160)
    for sname in ("Outline Color", "Outline Width", "Outline Strength",
                  RIM_LIGHT_MASK, RIM_LIGHT_DIRECTION):
        if sname in source.outputs and sname in rim.inputs:
            links.new(source.outputs[sname], rim.inputs[sname])

    # 4. Pure Emission=1.0 + Rim Mix + Single Combined Alpha Mix
    main_shader = nodes.new("ShaderNodeEmission")
    main_shader.location = (120, 200)
    main_shader.label = "Main Shading"
    main_shader.inputs["Strength"].default_value = 1.0
    links.new(base.outputs["Color"], main_shader.inputs["Color"])

    alpha_mul = math_node(nodes, "MULTIPLY", None, "Alpha Combine", (120, -140), clamp=True)
    links.new(source.outputs["Alpha"], alpha_mul.inputs[0])
    links.new(source.outputs["Base Alpha"], alpha_mul.inputs[1])

    rim_mix = nodes.new("ShaderNodeMixShader")
    rim_mix.label = "4. 混合轮廓光"
    rim_mix.location = (360, 120)
    links.new(rim.outputs["Rim Factor"], rim_mix.inputs["Fac"])
    links.new(main_shader.outputs["Emission"], rim_mix.inputs[1])
    links.new(rim.outputs["Rim Shader"], rim_mix.inputs[2])

    clear = nodes.new("ShaderNodeBsdfTransparent")
    clear.label = "Transparent"
    clear.location = (360, -100)

    alpha_mix = nodes.new("ShaderNodeMixShader")
    alpha_mix.label = "5. 透明混合"
    alpha_mix.location = (600, 60)
    links.new(alpha_mul.outputs[0], alpha_mix.inputs["Fac"])
    links.new(clear.outputs["BSDF"], alpha_mix.inputs[1])
    links.new(rim_mix.outputs["Shader"], alpha_mix.inputs[2])

    mmt_layout.frame(group, "最终着色与透明输出 (纯 Emission=1.0)",
                     [main_shader, alpha_mul, rim_mix, clear, alpha_mix],
                     color=mmt_layout.FRAME_OUTPUT)

    links.new(alpha_mix.outputs["Shader"], sink.inputs["Shading"])
    links.new(base.outputs["Color"], sink.inputs["Color"])
    return group


def upgrade_modular_group(group, scene=None):
    """Upgrade a legacy 190-node flat MikuMikuToon_Shading in-place safely.

    Never clears ``group.interface``, preserving every existing material link
    and tuned socket default (Red Line #3).
    """
    if group is None or group.name != SHADING_GROUP:
        return False
    if is_modular_group(group):
        return False
    ensure_face_sdf_inputs(group)
    if RIM_LIGHT_DIRECTION not in _input_names(group):
        mmt_compat.add_group_socket(group, RIM_LIGHT_DIRECTION, "INPUT",
                                    "NodeSocketVector")
    had_shadow = (_shadow_labelled(group, SHADOW_MULTIPLY) is not None
                  or (scene is not None and bool(getattr(scene, "mmt_shadow_toon", False))))
    _populate_modular_shading(group)
    if had_shadow:
        build_shadow_chain(group, tint=_scene_tint(scene) if scene is not None else None)
    return True


def build_shading_group():
    group = bpy.data.node_groups.get(SHADING_GROUP)
    if group is not None and len(group.nodes):
        ensure_face_sdf_inputs(group)
        if not is_modular_group(group):
            upgrade_modular_group(group, getattr(bpy.context, "scene", None))
        return group
    for stale in [item for item in bpy.data.node_groups
                  if item.name.startswith(SHADING_GROUP + "_old") and item.users == 0]:
        try:
            bpy.data.node_groups.remove(stale)
        except Exception:
            pass
    if group is None:
        group = bpy.data.node_groups.new(SHADING_GROUP, "ShaderNodeTree")
    for name, kind, _ in INPUTS:
        mmt_compat.add_group_socket(group, name, "INPUT", kind)
    for name, kind in OUTPUTS:
        mmt_compat.add_group_socket(group, name, "OUTPUT", kind)
    for socket in mmt_compat.group_sockets(group, "INPUT"):
        for name, _kind, default in INPUTS:
            if socket.name == name and hasattr(socket, "default_value"):
                socket.default_value = default
    for socket in mmt_compat.group_sockets(group, "INPUT"):
        if socket.name == SHADOW_SSS and hasattr(socket, "default_value"):
            socket.default_value = _scene_sss(getattr(bpy.context, "scene", None))

    if RIM_LIGHT_DIRECTION not in _input_names(group):
        mmt_compat.add_group_socket(group, RIM_LIGHT_DIRECTION, "INPUT",
                                    "NodeSocketVector")
    for socket in mmt_compat.group_sockets(group, "INPUT"):
        if socket.name == RIM_LIGHT_DIRECTION and hasattr(socket, "default_value"):
            try:
                socket.default_value = _light_position(getattr(bpy.context, "scene", None))
            except Exception:
                socket.default_value = (0.0, 300.0, -400.0)

    _populate_modular_shading(group)
    return group


def apply_preset(group_node, values):
    for name, value in values.items():
        socket = group_node.inputs.get(name)
        if socket is None:
            continue
        try:
            if socket.type == "RGBA":
                socket.default_value = tuple(value)
            elif socket.type in ("VALUE", "INT"):
                socket.default_value = float(value)
            else:


                print("[MikuMikuToon] preset entry %s maps to a socket of type %s, skipped" % (name, socket.type))
        except Exception as error:
            print("[MikuMikuToon] cannot write preset entry %s: %s" % (name, error))




# ---------------------------------------------------------------- Shadow Toon
SHADOW_DIFFUSE = "Shadow Toon Diffuse"
SHADOW_TO_RGB = "Shadow Toon Light"
SHADOW_LUMA = "Shadow Toon Luma"
SHADOW_STEP = "Shadow Toon Step"
SHADOW_STEP_HIGH = "Shadow Toon Step High"
SHADOW_BAND_ONE = "Shadow Toon Band 1"
SHADOW_BAND_TWO = "Shadow Toon Band 2"
SHADOW_MASK_FOUR = "Shadow Toon Mask 4"
SHADOW_MASK_FIVE = "Shadow Toon Mask 5"
SHADOW_MASK_SIX = "Shadow Toon Mask 6"
SHADOW_BAND_GAP = 0.020
SHADOW_MIX = "Shadow Toon Mix"
SHADOW_MULTIPLY = "Shadow Toon Multiply"
SHADOW_SKIN_MIX = "Shadow Toon Skin Mix"
# Genshin daylight ramp palette (linear RGB):
# - Clothes / white fabric / metal: clean airy cool sky-lavender (never brown/muddy)
# - Skin & face (Shadow Warmth = 1.0): luminous warm peach-coral (R > G > B, never purple)
# - Hair (Shadow Warmth = 0.28): soft balanced periwinkle-lavender
SHADOW_DEFAULT_TINT = (0.58, 0.62, 0.78, 1.0)
SHADOW_SKIN_TINT = (0.76, 0.56, 0.50, 1.0)
SHADOW_OLD_TINT = (0.62, 0.60, 0.78, 1.0)
SHADOW_PREV_TINTS = (SHADOW_OLD_TINT, (0.54, 0.41, 0.44, 1.0))
SHADOW_MID_POS = 0.5
SHADOW_DEFAULT_LIT = (1.0, 1.0, 1.0, 1.0)
SHADOW_THRESHOLD = 0.45
SHADOW_SOFTNESS = 0.0
SHADOW_SOFTNESS_SCALE = 0.05
SHADOW_LABEL_PREFIX = "Shadow Toon"
SHADOW_MASK_SOCKET = "Shadow Mask"
SHADOW_WARMTH_SOCKET = "Shadow Warmth"
SHADOW_MASK_ONE = "Shadow Toon Mask 1"
SHADOW_MASK_TWO = "Shadow Toon Mask 2"
SHADOW_MASK_THREE = "Shadow Toon Mask 3"

FACE_SHADOW_HINTS = ("顔", "颜", "臉", "脸", "face", "kao")
SKIN_SHADOW_HINTS = ("肌", "肤", "膚", "skin", "hada", "neck", "脖", "颈", "頸")
_BODY_SKIN_HINTS = ("体", "體", "body")
_CLOTH_EXCLUDE_HINTS = ("衣", "服", "裙", "裤", "褲", "袖", "领", "領", "鞋", "袜", "襪",
                        "金属", "金屬", "饰", "飾", "cloth", "dress", "suit", "armor", "metal")
HAIR_SHADOW_HINTS = ("髪", "髮", "发", "hair")
EYE_SHADOW_HINTS = ("瞳", "目", "白目", "星目", "目光", "口舌", "齿", "齒",
                    "eye", "pupil", "iris", "tongue", "teeth", "tooth", "ひとみ")
_SHADOW_SOURCE = {}


def _shadow_sockets(tree):
    return mmt_compat.group_sockets(tree, "INPUT")


def ensure_shadow_mask(tree):
    socket = next((s for s in _shadow_sockets(tree) if s.name == SHADOW_MASK_SOCKET), None)
    if socket is None:
        mmt_compat.add_group_socket(tree, SHADOW_MASK_SOCKET, "INPUT", "NodeSocketFloat")
        socket = next((s for s in _shadow_sockets(tree) if s.name == SHADOW_MASK_SOCKET), None)
        if socket is not None:
            socket.default_value = 1.0
        _invalidate_light()
    group = tree
    for mat in bpy.data.materials:
        mat_tree = getattr(mat, "node_tree", None)
        if mat_tree is None:
            continue
        for node in mat_tree.nodes:
            if node.bl_idname != "ShaderNodeGroup" or node.node_tree is not group:
                continue
            if SHADOW_MASK_SOCKET in node.inputs:
                node.inputs[SHADOW_MASK_SOCKET].default_value = 1.0
    return socket


def _shadow_group_input(tree):
    return next((node for node in tree.nodes if node.bl_idname == "NodeGroupInput"), None)


def _shadow_math(tree, operation, label, location, first=1.0):
    node = tree.nodes.new("ShaderNodeMath")
    node.operation = operation
    node.label = label
    node.location = location
    node.use_clamp = False
    node.inputs[0].default_value = first
    return node


def ensure_shadow_light(tree):
    """input socket that carries the light position into the N.L shadow chain.
    a sun is expressed as position = direction * 500, so one chain serves every light type."""
    names = [socket.name for socket in mmt_compat.group_sockets(tree, "INPUT")]
    if SHADOW_LIGHT_POSITION not in names:
        mmt_compat.add_group_socket(tree, SHADOW_LIGHT_POSITION, "INPUT", "NodeSocketVector")
        # a brand-new socket reads (0, 0, 0); with the old direction still cached
        # _write_light() would return early and the terminator would never move.
        _invalidate_light()
    return True


def ensure_face_sdf_inputs(group):
    """the four Face SDF ports, added in place on a live group (idempotent).

    A group from before this port block must gain them *without* a rebuild:
    ``stale_group()`` would otherwise retire a live tree and take the shadow
    chain -- and every value the user tuned on it -- with it.
    """
    if group is None:
        return False
    present = {socket.name for socket in mmt_compat.group_sockets(group, "INPUT")}
    for name, kind, default in FACE_SDF_DEFAULTS:
        if name in present:
            continue
        mmt_compat.add_group_socket(group, name, "INPUT", kind)
        socket = next((item for item in mmt_compat.group_sockets(group, "INPUT")
                       if item.name == name), None)
        if socket is not None:
            try:
                socket.default_value = default
            except Exception:
                pass
    return True


def mix_float(tree, label, location=(0, 0), factor=0.0):
    """scalar MIX (fac 0.0 -> A exactly), the blend the SDF mask rides in on."""
    nodes = tree.nodes
    node = mmt_compat.gn_node(nodes, "ShaderNodeMix", "ShaderNodeMixRGB")
    if node is None:
        return None
    node.label = label
    node.location = location
    node.blend_type = "MIX"
    if node.bl_idname == "ShaderNodeMixRGB":
        node.inputs[0].default_value = float(factor)
        return node, node.inputs[0], node.inputs[1], node.inputs[2], node.outputs[0]
    node.data_type = "FLOAT"
    fac = mmt_compat.socket_in(node, "Factor", "VALUE")
    first = mmt_compat.socket_in(node, "A", "VALUE")
    second = mmt_compat.socket_in(node, "B", "VALUE")
    out = mmt_compat.gn_output(node, "Result", kind="FLOAT")
    if fac is None or first is None or second is None or out is None:
        return None
    fac.default_value = float(factor)
    return node, fac, first, second, out


def _holder_output(node):
    """the socket a labelled holder exposes: Vector for CombineXYZ, Value else."""
    if node is None:
        return None
    if node.bl_idname == "ShaderNodeCombineXYZ":
        out = mmt_compat.gn_output(node, "Vector", kind="VECTOR")
    else:
        out = mmt_compat.gn_output(node, "Value", kind="VALUE")
    return out if out is not None else node.outputs[0]


def _holder_linked(node):
    out = _holder_output(node)
    return bool(out is not None and out.links)


def _holder_read(node):
    """the value a labelled holder carries: 3 floats for VECTOR, 1 for VALUE."""
    if node is None:
        return None
    if node.bl_idname == "ShaderNodeCombineXYZ":
        values = []
        for name in ("X", "Y", "Z"):
            socket = mmt_compat.gn_input(node, name, kind="VALUE")
            values.append(float(socket.default_value) if socket is not None else 0.0)
        return tuple(values)
    out = _holder_output(node)
    return float(out.default_value) if out is not None else None


def _holder_write(node, value):
    """set a holder value.

    VECTOR holders are ``ShaderNodeCombineXYZ``: a ``ShaderNodeRGB`` treats a
    negative component as an out-of-range colour and clamps it, which turned
    ``Head Forward (0,-1,0)`` into ``(0,0,0)`` and mirrored every shadow that
    reads it (4.3.0 bug).
    """
    if node is None:
        return False
    if node.bl_idname == "ShaderNodeCombineXYZ":
        try:
            items = [float(item) for item in list(value)[:3]]
        except TypeError:
            items = [float(value)] * 3
        while len(items) < 3:
            items.append(0.0)
        ok = True
        for name, item in zip(("X", "Y", "Z"), items):
            socket = mmt_compat.gn_input(node, name, kind="VALUE")
            if socket is None:
                ok = False
                continue
            try:
                socket.default_value = item
            except Exception:
                ok = False
        return ok
    out = _holder_output(node)
    if out is None:
        return False
    try:
        out.default_value = float(value)
    except Exception:
        return False
    return True


def _face_sdf_holder(tree, name, kind, default):
    """a labelled node inside a material tree that carries one port value.

    VECTOR values live on a ``ShaderNodeCombineXYZ``.  A holder saved by 4.3.0
    as a ``ShaderNodeRGB`` is migrated in place, links included, so an existing
    material keeps working and gains the correct sign.
    """
    label = "Face SDF Port " + name
    wanted = "ShaderNodeValue" if kind == "VALUE" else "ShaderNodeCombineXYZ"
    node = next((item for item in tree.nodes if item.label == label), None)
    migrated = False
    if node is not None and node.bl_idname != wanted:
        fresh = mmt_compat.gn_node(tree.nodes, wanted)
        if fresh is not None:
            old_output = node.outputs[0]
            fresh.label = label
            fresh.name = label
            fresh.location = node.location
            if node.bl_idname == "ShaderNodeRGB" and wanted == "ShaderNodeCombineXYZ":
                try:
                    _holder_write(fresh, tuple(old_output.default_value)[:3])
                except Exception:
                    pass
            new_output = _holder_output(fresh)
            for link in list(old_output.links):
                try:
                    tree.links.new(new_output, link.to_socket)
                except Exception:
                    pass
            tree.nodes.remove(node)
            node = fresh
            migrated = True
    if node is None:
        node = mmt_compat.gn_node(tree.nodes, wanted)
        if node is None:
            return None
        node.label = label
        node.name = label
        _holder_write(node, default)
        return _holder_output(node)
    if not migrated and not _holder_linked(node):
        _holder_write(node, default)
    return _holder_output(node)


def _face_sdf_chain_port(tree, source, name, kind):
    """a socket the mask chain may link to for port *name*.

    Inside a group the port is an output of NodeGroupInput and links straight.
    A material holds it on the ShaderNodeGroup, whose *input* cannot be used as
    a link source, so take the socket the user linked into it when there is one
    and otherwise park the value in a labelled holder node that
    ``sync_face_sdf_ports()`` keeps in step with the port.
    """
    outputs = getattr(source, "outputs", None)
    if outputs is not None and getattr(source, "bl_idname", "") == "NodeGroupInput":
        return outputs.get(name)
    inputs = getattr(source, "inputs", None)
    sock = inputs.get(name) if inputs is not None else None
    if sock is None:
        return None
    if sock.links:
        return sock.links[0].from_socket
    if kind == "VALUE":
        try:
            amount = float(sock.default_value)
        except Exception:
            amount = 0.0
        return _face_sdf_holder(tree, name, kind, amount)
    try:
        default = tuple(sock.default_value)
    except Exception:
        default = (1.0, 1.0, 1.0)
    return _face_sdf_holder(tree, name, kind, default[:3])


def sync_face_sdf_ports():
    """carry the port values of every material group node into its mask chain.

    Called from ``_write_light()`` (the head frame moves with the skeleton) and
    by the acceptance test, never on a timer.
    """
    for mat in bpy.data.materials:
        tree = getattr(mat, "node_tree", None)
        if tree is None:
            continue
        for node in tree.nodes:
            if node.bl_idname != "ShaderNodeGroup":
                continue
            inputs = getattr(node, "inputs", None)
            if inputs is None:
                continue
            for name in (HEAD_FORWARD, HEAD_RIGHT):
                holder = next((item for item in tree.nodes
                               if item.label == "Face SDF Port " + name), None)
                sock = inputs.get(name)
                if holder is None or sock is None or sock.links:
                    continue
                _holder_write(holder, tuple(sock.default_value))
            holder = next((item for item in tree.nodes
                           if item.label == "Face SDF Port " + FACE_SDF_USE), None)
            sock = inputs.get(FACE_SDF_USE)
            if holder is not None and sock is not None and not sock.links:
                _holder_write(holder, float(sock.default_value))
        # 4.3.2: the light holder is NOT mirrored from the shadow vector here.
        # _write_light() owns it; copying the vector's build-time default back
        # into it used to freeze the mask at (0,-0.243,0.97) no matter where the
        # key light actually pointed.


def _face_sdf_port(source, name):
    """the socket called *name* on a group node (an input) or a group input node.

    Inside a group the ports are outputs of the NodeGroupInput; a material
    reaches them as the inputs of its ShaderNodeGroup instance, so ask both.
    """
    for holder in (getattr(source, "inputs", None), getattr(source, "outputs", None)):
        if holder is None:
            continue
        try:
            sock = holder.get(name)
        except Exception:
            sock = None
        if sock is not None:
            return sock
    return None


def face_sdf_mask(tree, source, location=(0, 0)):
    """anime face shadow out of the SDF, as a lit-ness signal (0 dark, 1 lit).

    1. the key light ``L`` (Shadow Light Position, else Light Position) is
       flattened onto the head plane and normalized -> ``L_xy``;
    2. ``dot(Head Right, L_xy) > 0`` picks the SDF's Red channel, else Green --
       no UV mirroring, the head frame does the flip;
    3. ``threshold = acos(clamp(dot(Head Forward, L_xy))) / pi`` -- the original
       anime angle, so 0 deg -> 0.0, 90 deg -> 0.5, 180 deg -> 1.0;
    4. a SMOOTHSTEP MapRange over ``threshold -+ FACE_SDF_HALF``.

    Returns None -- and the caller keeps its plain N.L chain -- when the tree has
    no group input or the group carries no Face SDF ports.
    """
    if source is None:
        return None
    sdf = _face_sdf_chain_port(tree, source, FACE_SDF, "COLOR")
    forward = _face_sdf_chain_port(tree, source, HEAD_FORWARD, "VECTOR")
    right = _face_sdf_chain_port(tree, source, HEAD_RIGHT, "VECTOR")
    light = None
    # Use the surface-to-light vector (live_light - Geometry.Position) so point
    # lights near the character and characters moved off the world origin stay
    # 100% angle-synced with body N.L shadows (for SUN 500*dir - P == 500*dir).
    vector = (_shadow_labelled(tree, SHADOW_LIGHT_VECTOR)
              or _shadow_labelled(tree, "Light Vector"))
    unit_3d = (_shadow_labelled(tree, SHADOW_LIGHT_UNIT)
               or _shadow_labelled(tree, "Light Unit"))
    if vector is not None and vector.outputs:
        light = vector.outputs[0]
    if light is None:
        light = _face_sdf_chain_port(tree, source, SHADOW_LIGHT_POSITION, "VECTOR")
    if light is None:
        light = _face_sdf_chain_port(tree, source, "Light Position", "VECTOR")
    if light is None:
        # a tree with no group source at all (a bare material chain) falls back
        # to the holder that _write_light() writes in every tree
        light = _face_sdf_holder(tree, "Light Position", "VECTOR",
                                 (0.0, 300.0, -400.0))
    if any(item is None for item in (sdf, forward, right, light)):
        return None
    nodes, links = tree.nodes, tree.links
    lx, ly = location
    split = mmt_compat.gn_node(nodes, "ShaderNodeSeparateXYZ")
    flat = mmt_compat.gn_node(nodes, "ShaderNodeCombineXYZ")
    unit = mmt_compat.gn_node(nodes, "ShaderNodeVectorMath")
    right_dot = mmt_compat.gn_node(nodes, "ShaderNodeVectorMath")
    front_dot = mmt_compat.gn_node(nodes, "ShaderNodeVectorMath")
    channels = mmt_compat.gn_node(nodes, "ShaderNodeSeparateColor",
                                  "ShaderNodeSeparateRGB")
    mask = mmt_compat.gn_node(nodes, "ShaderNodeMapRange")
    if any(item is None for item in (split, flat, unit, right_dot, front_dot,
                                     channels, mask)):
        return None

    split.label = "Face SDF Light Split"
    split.location = (lx, ly)
    links.new(light, split.inputs[0])
    flat.label = "Face SDF Light XY"
    flat.location = (lx + 140, ly)
    links.new(split.outputs["X"], flat.inputs["X"])
    links.new(split.outputs["Y"], flat.inputs["Y"])
    flat.inputs["Z"].default_value = 0.0
    unit.operation = "NORMALIZE"
    unit.label = "Face SDF Light Unit"
    unit.location = (lx + 280, ly)
    links.new(flat.outputs["Vector"], unit.inputs[0])

    right_dot.operation = "DOT_PRODUCT"
    right_dot.label = "Face SDF Right Dot"
    right_dot.location = (lx + 420, ly)
    links.new(right, right_dot.inputs[0])
    links.new(unit.outputs["Vector"], right_dot.inputs[1])
    side = math_node(nodes, "GREATER_THAN", 0.0, "Face SDF Side", (lx + 560, ly))
    links.new(right_dot.outputs["Value"], side.inputs[0])

    channels.label = "Face SDF Channels"
    channels.location = (lx + 420, ly - 200)
    if hasattr(channels, "mode"):
        try:
            channels.mode = "RGB"
        except Exception:
            pass
    links.new(sdf, channels.inputs[0])
    red = mmt_compat.gn_output(channels, "Red")
    green = mmt_compat.gn_output(channels, "Green")
    pick = mix_float(tree, "Face SDF Pick", (lx + 720, ly - 240))
    if pick is None or red is None or green is None:
        return None
    _pick_node, pick_fac, pick_a, pick_b, chosen = pick
    links.new(side.outputs[0], pick_fac)
    links.new(green, pick_a)
    links.new(red, pick_b)

    front_dot.operation = "DOT_PRODUCT"
    front_dot.label = "Face SDF Forward Dot"
    front_dot.location = (lx + 420, ly - 400)
    links.new(forward, front_dot.inputs[0])
    links.new(unit.outputs["Vector"], front_dot.inputs[1])
    # ``threshold = acos(dot(Head Forward, L_xy)) / pi`` -- the original anime
    # number: 0 deg (light dead ahead) -> 0.0, 90 deg (side) -> 0.5, 180 deg
    # (behind) -> 1.0.  The dot is clamped with two Math nodes instead of the
    # ARCCOSINE clamp flag: ``use_clamp`` clamps the *output* of acos, which
    # would cut 90 deg down to 1.0 and lose the whole second half.
    clamp_low = math_node(nodes, "MAXIMUM", -1.0, "Face SDF Clamp Low",
                          (lx + 560, ly - 400))
    links.new(front_dot.outputs["Value"], clamp_low.inputs[0])
    clamp_high = math_node(nodes, "MINIMUM", 1.0, "Face SDF Clamp High",
                           (lx + 690, ly - 400))
    links.new(clamp_low.outputs[0], clamp_high.inputs[0])
    angle = math_node(nodes, "ARCCOSINE", None, "Face SDF Angle",
                      (lx + 820, ly - 400))
    links.new(clamp_high.outputs[0], angle.inputs[0])
    threshold = math_node(nodes, "DIVIDE", math.pi, "Face SDF Threshold",
                          (lx + 950, ly - 400), clamp=True)
    links.new(angle.outputs[0], threshold.inputs[0])
    # Link Face SDF directly with the scene Shadow Threshold slider
    # (delta = mmt_shadow_threshold - SHADOW_THRESHOLD, 0.0 at default 0.45)
    # and with 3D light elevation |L_unit.z| so overhead/low lights darken the
    # face in sync with body N.L instead of leaving the face glowing brightly.
    thresh_shift = math_node(nodes, "ADD", 0.0, "Face SDF Threshold Shift",
                             (lx + 1040, ly - 400))
    links.new(threshold.outputs[0], thresh_shift.inputs[0])
    eff_thresh = math_node(nodes, "ADD", 0.0, "Face SDF Eff Threshold",
                           (lx + 1130, ly - 400), clamp=True)
    links.new(thresh_shift.outputs[0], eff_thresh.inputs[0])
    if unit_3d is not None and unit_3d.outputs:
        z_split = mmt_compat.gn_node(nodes, "ShaderNodeSeparateXYZ")
        if z_split is not None:
            z_split.label = "Face SDF Elev Split"
            z_split.location = (lx + 560, ly - 560)
            links.new(unit_3d.outputs[0], z_split.inputs[0])
            z_abs = math_node(nodes, "ABSOLUTE", None, "Face SDF Elev Abs",
                              (lx + 690, ly - 560))
            links.new(z_split.outputs["Z"], z_abs.inputs[0])
            z_over = math_node(nodes, "SUBTRACT", 0.78, "Face SDF Elev Over",
                               (lx + 820, ly - 560))
            links.new(z_abs.outputs[0], z_over.inputs[0])
            z_pos = math_node(nodes, "MAXIMUM", 0.0, "Face SDF Elev Pos",
                              (lx + 950, ly - 560))
            links.new(z_over.outputs[0], z_pos.inputs[0])
            z_bias = math_node(nodes, "MULTIPLY", 0.65, "Face SDF Elev Bias",
                               (lx + 1040, ly - 560))
            links.new(z_pos.outputs[0], z_bias.inputs[0])
            links.new(z_bias.outputs[0], eff_thresh.inputs[1])

    low = math_node(nodes, "SUBTRACT", None, "Face SDF Low", (lx + 1230, ly - 400))
    links.new(eff_thresh.outputs[0], low.inputs[0])
    low.inputs[1].default_value = FACE_SDF_HALF
    high = math_node(nodes, "ADD", None, "Face SDF High", (lx + 1370, ly - 400))
    links.new(eff_thresh.outputs[0], high.inputs[0])
    high.inputs[1].default_value = FACE_SDF_HALF

    mask.data_type = "FLOAT"
    mask.interpolation_type = "SMOOTHSTEP"
    mask.clamp = True
    mask.label = "Face SDF Mask"
    mask.location = (lx + 1530, ly - 240)
    links.new(chosen, mask.inputs[0])
    links.new(low.outputs[0], mask.inputs[1])
    links.new(high.outputs[0], mask.inputs[2])
    mask.inputs[3].default_value = 0.0
    mask.inputs[4].default_value = 1.0

    # Delicate warm SSS rim right on the lit edge of the SDF terminator.
    sss_low = math_node(nodes, "ADD", FACE_SDF_SSS_LOW, "Face SDF SSS Low", (lx + 1230, ly - 540))
    links.new(eff_thresh.outputs[0], sss_low.inputs[0])
    sss_high = math_node(nodes, "ADD", FACE_SDF_SSS_HIGH, "Face SDF SSS High", (lx + 1370, ly - 540))
    links.new(eff_thresh.outputs[0], sss_high.inputs[0])
    sss_mask = mmt_compat.gn_node(nodes, "ShaderNodeMapRange")
    if sss_mask is not None:
        sss_mask.data_type = "FLOAT"
        sss_mask.interpolation_type = "SMOOTHSTEP"
        sss_mask.clamp = True
        sss_mask.label = "Face SDF SSS Mask"
        sss_mask.location = (lx + 1530, ly - 440)
        links.new(chosen, sss_mask.inputs[0])
        links.new(sss_low.outputs[0], sss_mask.inputs[1])
        links.new(sss_high.outputs[0], sss_mask.inputs[2])
        sss_mask.inputs[3].default_value = 0.0
        sss_mask.inputs[4].default_value = 1.0
    return mask.outputs[0]


def _face_sdf_formula_ready(group):
    """True when *group* carries the acos threshold + Shadow Threshold & elev sync."""
    node = _shadow_labelled(group, FACE_SDF_PREFIX + " Angle")
    if node is None or getattr(node, "bl_idname", "") != "ShaderNodeMath":
        return False
    if str(getattr(node, "operation", "")) != "ARCCOSINE":
        return False
    return _shadow_labelled(group, FACE_SDF_PREFIX + " Threshold Shift") is not None


def _face_sdf_source(tree):
    """the node whose sockets carry the Face SDF ports.

    A real material keeps them on its ShaderNodeGroup instance (there is no
    NodeGroupInput in a material tree), so prefer that node and fall back to a
    bare group tree's input node -- which is what the unit tests build.
    """
    for node in tree.nodes:
        if node.bl_idname != "ShaderNodeGroup":
            continue
        inputs = getattr(node, "inputs", None)
        if inputs is None:
            continue
        if inputs.get(HEAD_RIGHT) is None or inputs.get(FACE_SDF) is None:
            continue
        return node
    return _shadow_group_input(tree)


def face_sdf_signal(tree, source, signal, location=(0, 0)):
    """blend *signal* (the chain's N.L lit-ness) with the SDF mask.

    ``Fac`` is ``Use Face SDF``, whose default 0.0 makes the MIX an exact
    identity, so a material that never touches the port keeps the 4.1.5
    terminator; the mask only takes over when the slider is raised.
    """
    if source is None:
        return signal
    use = _face_sdf_chain_port(tree, source, FACE_SDF_USE, "VALUE")
    if use is None:
        return signal
    mask = face_sdf_mask(tree, source, (location[0], location[1] - 260))
    if mask is None:
        return signal
    blended = mix_float(tree, "Face SDF Mix", location)
    if blended is None:
        return signal
    _node, fac, first, second, out = blended
    tree.links.new(signal, first)
    tree.links.new(mask, second)
    if use is not None:
        tree.links.new(use, fac)
    else:
        port = _face_sdf_port(source, FACE_SDF_USE)
        if port is not None:
            try:
                fac.default_value = float(port.default_value)
            except Exception:
                pass
    return out


def _horizontal(vector):
    """unit vector on the XY plane; None when the input has no heading."""
    x, y = float(vector[0]), float(vector[1])
    length = math.hypot(x, y)
    if length < 1e-6:
        return None
    return (x / length, y / length, 0.0)


def _right_of(forward):
    """the character's own right for *forward*: ``mmt_face_sdf.right_of``.

    ``normalize(cross((0, 0, 1), forward))`` -- for a head that looks down -Y
    that is ``(1, 0, 0)``, the direction the baked R channel lights ("lighting
    from +right lights the character's right cheek").  Right is derived from
    forward so the node chain and the bake stay on one convention whichever
    way a rig points its head; a head bone whose forward is degenerate falls
    back to the mesh's axes instead of inventing a right vector.
    """
    if forward is None:
        return None
    return _horizontal((-forward[1], forward[0], 0.0))


def _head_bone_name(name):
    text = str(name or "")
    lowered = text.lower()
    return any(hint in lowered for hint in HEAD_BONE_HINTS)


def _head_bone():
    """the pose bone that stands for the head; the shortest name wins."""
    found = None
    for obj in bpy.data.objects:
        if getattr(obj, "type", "") != "ARMATURE":
            continue
        pose = getattr(obj, "pose", None)
        bones = getattr(pose, "bones", None) if pose is not None else None
        if not bones:
            continue
        for bone in bones:
            if not _head_bone_name(bone.name):
                continue
            if found is None or len(bone.name) < len(found[1].name):
                found = (obj, bone)
    return found


def _first_mesh(scene):
    """the first mesh object of *scene* (direct objects, then all_objects)."""
    if scene is None:
        return None
    for obj in getattr(scene, "objects", ()) or ():
        if getattr(obj, "type", "") == "MESH":
            return obj
    for obj in getattr(getattr(scene, "collection", None), "all_objects", ()) or ():
        if getattr(obj, "type", "") == "MESH":
            return obj
    return None


def _stored_local_front(obj):
    try:
        raw = obj.get("mmt_head_local_front")
    except Exception:
        return None
    if raw is None:
        return None
    try:
        values = [float(value) for value in raw]
    except Exception:
        return None
    if len(values) < 3:
        return None
    return (values[0], values[1], values[2])


def _stored_head():
    """(kind, object, bone, local_front) of a stored bake frame, or None."""
    for obj in bpy.data.objects:
        local = _stored_local_front(obj)
        if local is None:
            continue
        if getattr(obj, "type", "") == "ARMATURE":
            name = str(obj.get("mmt_head_bone_name", "") or "")
            bones = getattr(getattr(obj, "pose", None), "bones", None)
            if not name or bones is None or name not in bones:
                continue
            return "bone", obj, bones[name], local
        if getattr(obj, "type", "") == "MESH":
            return "object", obj, None, local
    return None


def _pick_forward(candidate, reference):
    """choose between *candidate* and its opposite; never invent a direction.

    MMD rigs rest facing -Y, so with no mesh hint the candidate pointing down
    -Y wins.  A mesh face hint (``mmt_face_sdf.head_front_hint``) wins over
    that default, which keeps a head modelled facing the other way correct.
    The selector can only flip 180 degrees: it never tilts or rescales the axis.
    """
    if candidate is None:
        return None
    if reference is not None:
        facing = (float(candidate[0]) * float(reference[0])
                  + float(candidate[1]) * float(reference[1]))
        if facing < 0.0:
            return (-candidate[0], -candidate[1], 0.0)
        return candidate
    if float(candidate[1]) > 0.0:
        return (-candidate[0], -candidate[1], 0.0)
    return candidate


def _mesh_front_hint(scene):
    """world-space face front of the scene's mesh, from ``mmt_face_sdf``."""
    mesh_obj = _first_mesh(scene)
    if mesh_obj is None:
        return None
    try:
        from . import mmt_face_sdf
        return mmt_face_sdf.head_front_hint(mesh_obj)
    except Exception as error:
        print("[MikuMikuToon] cannot read the mesh face front: %s" % error)
        return None


def _head_frame(scene):
    """(forward, right, source): the head's horizontal axes, world space.

    The bake is the truth.  ``mmt_face_sdf.bake_face_sdf()`` stores the rest
    face front on the armature (``mmt_head_bone_name`` + ``mmt_head_local_front``)
    or, without a rig, on the mesh object; the frame is then
    ``arm.matrix_world @ pose_bone.matrix @ local_front``.  A bone's
    ``matrix.col[2]`` is its local Z (up, or an arbitrary roll axis), never its
    facing -- reading it is what mirrored the 4.3.0 shadow.

    Without a stored front nothing is guessed blindly.  The bone's own +Y is
    the single forward candidate; its sign is chosen against the mesh face
    front (or the MMD rest -Y when there is no face to read), and
    ``right = normalize(cross(+Z, forward))``.  The object path does the same
    with its matrix Y and the same selector.  Returns None -- leaving the
    ports untouched -- when neither exists.
    """
    stored = _stored_head()
    if stored is not None:
        kind, owner, bone, local = stored
        basis = owner.matrix_world.to_3x3()
        if kind == "bone":
            forward = _horizontal(basis @ bone.matrix.to_3x3() @ Vector(local))
            source = "stored-bone:%s" % bone.name
        else:
            forward = _horizontal(basis @ Vector(local))
            source = "stored-object:%s" % owner.name
        right = _right_of(forward)
        if forward is not None and right is not None:
            return forward, right, source
    reference = _mesh_front_hint(scene)
    bone = _head_bone()
    if bone is not None:
        armature, pose_bone = bone
        try:
            matrix = armature.matrix_world @ pose_bone.matrix
            forward = _pick_forward(_horizontal(matrix.col[1][:3]), reference)
        except Exception:
            forward = None
        right = _right_of(forward)
        if forward is not None and right is not None:
            return forward, right, "bone:%s" % pose_bone.name
    fallback = _first_mesh(scene)
    if fallback is not None:
        if reference is not None:
            forward = tuple(reference)
        else:
            forward = _pick_forward(_horizontal(fallback.matrix_world.col[1][:3]), None)
        right = _right_of(forward)
        if forward is not None and right is not None:
            return forward, right, "object:%s" % fallback.name
    return None


_LIVE_ATTR_CAP = {"checked": False, "ok": False}


def _live_attr_supported():
    """Runtime probe for ShaderNodeAttribute(VIEW_LAYER) support (no version check)."""
    if _LIVE_ATTR_CAP["checked"]:
        return _LIVE_ATTR_CAP["ok"]
    prop = getattr(getattr(bpy.types, "ShaderNodeAttribute", None), "bl_rna", None)
    prop = prop.properties.get("attribute_type") if prop is not None else None
    modes = ({item.identifier for item in prop.enum_items}
             if prop is not None else set())
    _LIVE_ATTR_CAP["checked"] = True
    _LIVE_ATTR_CAP["ok"] = "VIEW_LAYER" in modes
    return _LIVE_ATTR_CAP["ok"]


def _live_or_port(tree, port_socket, attr_name, prefix, location=(0, 0)):
    """Select live VIEW_LAYER scene vector when present (length > 1e-3), else port.

    Uses pure VectorMath SCALE + ADD so it works identically on Blender 3.6-5.3
    without any ShaderNodeMix socket-index variance.
    """
    attr_node, attr_out = mmt_compat.live_vector_node(
        tree, attr_name, prefix + " Attr", location)
    if attr_node is None or attr_out is None:
        return port_socket
    nodes, links = tree.nodes, tree.links
    lx, ly = location

    length = nodes.new("ShaderNodeVectorMath")
    length.operation = "LENGTH"
    length.label = prefix + " Len"
    length.location = (lx + 150, ly + 80)
    links.new(attr_out, length.inputs[0])

    has_live = math_node(nodes, "GREATER_THAN", None, prefix + " Flag",
                         (lx + 300, ly + 80))
    has_live.inputs[1].default_value = 0.001
    links.new(length.outputs["Value"], has_live.inputs[0])

    inv = math_node(nodes, "SUBTRACT", None, prefix + " Fallback",
                    (lx + 300, ly - 60))
    inv.inputs[0].default_value = 1.0
    links.new(has_live.outputs[0], inv.inputs[1])

    live_scaled = nodes.new("ShaderNodeVectorMath")
    live_scaled.operation = "SCALE"
    live_scaled.label = prefix + " Live"
    live_scaled.location = (lx + 450, ly + 80)
    links.new(attr_out, live_scaled.inputs[0])
    links.new(has_live.outputs[0], live_scaled.inputs["Scale"])

    port_scaled = nodes.new("ShaderNodeVectorMath")
    port_scaled.operation = "SCALE"
    port_scaled.label = prefix + " Port"
    port_scaled.location = (lx + 450, ly - 60)
    links.new(port_socket, port_scaled.inputs[0])
    links.new(inv.outputs[0], port_scaled.inputs["Scale"])

    picked = nodes.new("ShaderNodeVectorMath")
    picked.operation = "ADD"
    picked.label = prefix + " Pick"
    picked.location = (lx + 610, ly)
    links.new(live_scaled.outputs["Vector"], picked.inputs[0])
    links.new(port_scaled.outputs["Vector"], picked.inputs[1])
    return picked.outputs["Vector"]


def _ensure_live_rim(group):
    """Upgrade an existing bare shading group in-place so Rim reads the live uniform."""
    if group is None or not _live_attr_supported():
        return False
    if _shadow_labelled(group, LIVE_RIM_MARKER) is not None:
        return False
    rim_vec = _shadow_labelled(group, "Rim Light Vector")
    source = _shadow_group_input(group)
    if rim_vec is None or source is None or RIM_LIGHT_DIRECTION not in source.outputs:
        return False
    rim_src = _live_or_port(group, source.outputs[RIM_LIGHT_DIRECTION],
                            LIVE_LIGHT_ATTR, "Rim Live Light", (-1960, -420))
    for link in list(rim_vec.inputs[0].links):
        group.links.remove(link)
    group.links.new(rim_src, rim_vec.inputs[0])
    return True


def _live_uniforms_ready():
    """True when active toon groups read live multi-light GPU uniforms."""
    if not _live_attr_supported():
        return False
    found = False
    for name, marker, multi_marker in (
            (SHADING_GROUP, LIVE_SHADOW_MARKER, LIVE_MULTI_MARKER),
            ("MikuMikuToon_Cycles_Toon", LIVE_CYCLES_MARKER, LIVE_CYCLES_MULTI_MARKER)):
        group = bpy.data.node_groups.get(name)
        if group is None:
            continue
        found = True
        if name == SHADING_GROUP:
            if _shadow_labelled(group, SHADOW_LIGHT_VECTOR) is not None:
                if (_shadow_labelled(group, marker) is None
                        or _shadow_labelled(group, multi_marker) is None):
                    return False
            if _shadow_labelled(group, "Rim Light Vector") is not None:
                if _shadow_labelled(group, LIVE_RIM_MARKER) is None:
                    return False
        else:
            if (_shadow_labelled(group, marker) is None
                    or _shadow_labelled(group, multi_marker) is None):
                return False
    return found


def _face_sdf_eval_dir(tree, light_vec, forward, right, red, green, prefix, location,
                       light_unit=None):
    """Evaluate the baked Face SDF for one arbitrary light vector socket.

    Reuses the tree's existing Face SDF Channels / Head Forward / Head Right
    sockets so extra lights add zero extra texture reads.
    """
    nodes, links = tree.nodes, tree.links
    lx, ly = location
    split = mmt_compat.gn_node(nodes, "ShaderNodeSeparateXYZ")
    flat = mmt_compat.gn_node(nodes, "ShaderNodeCombineXYZ")
    unit = mmt_compat.gn_node(nodes, "ShaderNodeVectorMath")
    r_dot = mmt_compat.gn_node(nodes, "ShaderNodeVectorMath")
    f_dot = mmt_compat.gn_node(nodes, "ShaderNodeVectorMath")
    mask = mmt_compat.gn_node(nodes, "ShaderNodeMapRange")
    if any(n is None for n in (split, flat, unit, r_dot, f_dot, mask)):
        return None
    split.label = prefix + " Split"
    split.location = (lx, ly)
    links.new(light_vec, split.inputs[0])

    flat.label = prefix + " XY"
    flat.location = (lx + 130, ly)
    links.new(split.outputs["X"], flat.inputs["X"])
    links.new(split.outputs["Y"], flat.inputs["Y"])
    flat.inputs["Z"].default_value = 0.0

    unit.operation = "NORMALIZE"
    unit.label = prefix + " Unit"
    unit.location = (lx + 260, ly)
    links.new(flat.outputs["Vector"], unit.inputs[0])

    r_dot.operation = "DOT_PRODUCT"
    r_dot.label = prefix + " RDot"
    r_dot.location = (lx + 390, ly)
    links.new(right, r_dot.inputs[0])
    links.new(unit.outputs["Vector"], r_dot.inputs[1])

    side = math_node(nodes, "GREATER_THAN", 0.0, prefix + " Side", (lx + 520, ly))
    links.new(r_dot.outputs["Value"], side.inputs[0])

    pick = mix_float(tree, prefix + " Pick", (lx + 650, ly))
    if pick is None:
        return None
    _pn, p_fac, p_a, p_b, chosen = pick
    links.new(side.outputs[0], p_fac)
    links.new(green, p_a)
    links.new(red, p_b)

    f_dot.operation = "DOT_PRODUCT"
    f_dot.label = prefix + " FDot"
    f_dot.location = (lx + 390, ly - 150)
    links.new(forward, f_dot.inputs[0])
    links.new(unit.outputs["Vector"], f_dot.inputs[1])

    cl_lo = math_node(nodes, "MAXIMUM", -1.0, prefix + " CLo", (lx + 520, ly - 150))
    links.new(f_dot.outputs["Value"], cl_lo.inputs[0])
    cl_hi = math_node(nodes, "MINIMUM", 1.0, prefix + " CHi", (lx + 640, ly - 150))
    links.new(cl_lo.outputs[0], cl_hi.inputs[0])
    ang = math_node(nodes, "ARCCOSINE", None, prefix + " Ang", (lx + 760, ly - 150))
    links.new(cl_hi.outputs[0], ang.inputs[0])
    thr = math_node(nodes, "DIVIDE", math.pi, prefix + " Thr", (lx + 880, ly - 150), clamp=True)
    links.new(ang.outputs[0], thr.inputs[0])
    shift = math_node(nodes, "ADD", 0.0, prefix + " Shift", (lx + 960, ly - 150))
    links.new(thr.outputs[0], shift.inputs[0])
    eff = math_node(nodes, "ADD", 0.0, prefix + " Eff", (lx + 1040, ly - 150), clamp=True)
    links.new(shift.outputs[0], eff.inputs[0])
    if light_unit is not None:
        z_split = mmt_compat.gn_node(nodes, "ShaderNodeSeparateXYZ")
        if z_split is not None:
            z_split.label = prefix + " ZSplit"
            z_split.location = (lx + 520, ly - 280)
            links.new(light_unit, z_split.inputs[0])
            z_abs = math_node(nodes, "ABSOLUTE", None, prefix + " ZAbs", (lx + 640, ly - 280))
            links.new(z_split.outputs["Z"], z_abs.inputs[0])
            z_over = math_node(nodes, "SUBTRACT", 0.78, prefix + " ZOver", (lx + 760, ly - 280))
            links.new(z_abs.outputs[0], z_over.inputs[0])
            z_pos = math_node(nodes, "MAXIMUM", 0.0, prefix + " ZPos", (lx + 880, ly - 280))
            links.new(z_over.outputs[0], z_pos.inputs[0])
            z_bias = math_node(nodes, "MULTIPLY", 0.65, prefix + " ZBias", (lx + 960, ly - 280))
            links.new(z_pos.outputs[0], z_bias.inputs[0])
            links.new(z_bias.outputs[0], eff.inputs[1])
    lo = math_node(nodes, "SUBTRACT", FACE_SDF_HALF, prefix + " Low", (lx + 1140, ly - 150))
    links.new(eff.outputs[0], lo.inputs[0])
    hi = math_node(nodes, "ADD", FACE_SDF_HALF, prefix + " High", (lx + 1260, ly - 150))
    links.new(eff.outputs[0], hi.inputs[0])

    mask.data_type = "FLOAT"
    mask.interpolation_type = "SMOOTHSTEP"
    mask.clamp = True
    mask.label = prefix + " Mask"
    mask.location = (lx + 1400, ly - 60)
    links.new(chosen, mask.inputs[0])
    links.new(lo.outputs[0], mask.inputs[1])
    links.new(hi.outputs[0], mask.inputs[2])
    mask.inputs[3].default_value = 0.0
    mask.inputs[4].default_value = 1.0
    return mask.outputs[0]


def multi_light_nodes(tree, geometry, primary_lit, sdf_use=None,
                      threshold=SHADOW_THRESHOLD, half=0.005,
                      prefix="Shadow Toon Multi", location=(0, -1100)):
    """Build GPU multi-light contribution nodes (L2 + L3 + 3-light color tint).

    Returns ``(extra_lit_socket, tint_color_socket)`` or ``(None, None)`` when
    ``ShaderNodeAttribute(VIEW_LAYER)`` is unavailable on this Blender build.
    When only 1 white light exists (or in headless tests without live uniforms),
    ``extra_lit = 0.0`` and ``tint_color = (1, 1, 1)`` — exact 1.0 identity.
    """
    if not _live_attr_supported():
        return None, None
    nodes, links = tree.nodes, tree.links
    lx, ly = location

    w_node, w_vec = mmt_compat.live_vector_node(
        tree, LIVE_LIGHT_WEIGHTS_ATTR, prefix + " Weights", (lx, ly))
    c1_node, c1_vec = mmt_compat.live_vector_node(
        tree, LIVE_LIGHT1_COL_ATTR, prefix + " C1 Attr", (lx, ly - 120))
    l2_node, l2_vec = mmt_compat.live_vector_node(
        tree, LIVE_LIGHT2_ATTR, prefix + " L2 Attr", (lx, ly - 240))
    c2_node, c2_vec = mmt_compat.live_vector_node(
        tree, LIVE_LIGHT2_COL_ATTR, prefix + " C2 Attr", (lx, ly - 360))
    l3_node, l3_vec = mmt_compat.live_vector_node(
        tree, LIVE_LIGHT3_ATTR, prefix + " L3 Attr", (lx, ly - 480))
    c3_node, c3_vec = mmt_compat.live_vector_node(
        tree, LIVE_LIGHT3_COL_ATTR, prefix + " C3 Attr", (lx, ly - 600))
    w_split = mmt_compat.gn_node(nodes, "ShaderNodeSeparateXYZ")
    if any(x is None for x in (w_vec, c1_vec, l2_vec, c2_vec, l3_vec, c3_vec, w_split)):
        return None, None
    w_split.label = prefix + " WSplit"
    w_split.location = (lx + 180, ly)
    links.new(w_vec, w_split.inputs[0])
    w2_sock = w_split.outputs["X"]
    w3_sock = w_split.outputs["Y"]
    live_flag = math_node(nodes, "GREATER_THAN", 0.5, prefix + " LiveFlag", (lx + 340, ly))
    links.new(w_split.outputs["Z"], live_flag.inputs[0])

    # Reuse Face SDF sockets if present so L2 and L3 also drive crisp Face SDF shadows.
    sdf_ch = _shadow_labelled(tree, "Face SDF Channels")
    sdf_r = mmt_compat.gn_output(sdf_ch, "Red") if sdf_ch is not None else None
    sdf_g = mmt_compat.gn_output(sdf_ch, "Green") if sdf_ch is not None else None
    sdf_fdot = _shadow_labelled(tree, "Face SDF Forward Dot")
    sdf_rdot = _shadow_labelled(tree, "Face SDF Right Dot")
    sdf_fwd = (sdf_fdot.inputs[0].links[0].from_socket
               if sdf_fdot is not None and sdf_fdot.inputs[0].links else None)
    sdf_right = (sdf_rdot.inputs[0].links[0].from_socket
                 if sdf_rdot is not None and sdf_rdot.inputs[0].links else None)
    can_sdf = (sdf_use is not None and sdf_r is not None and sdf_g is not None
               and sdf_fwd is not None and sdf_right is not None)

    def _one_extra(light_pos_sock, weight_sock, tag, row_y):
        sub = nodes.new("ShaderNodeVectorMath")
        sub.operation = "SUBTRACT"
        sub.label = prefix + " " + tag + " Vec"
        sub.location = (lx + 200, row_y)
        links.new(light_pos_sock, sub.inputs[0])
        links.new(geometry.outputs["Position"], sub.inputs[1])

        unit = nodes.new("ShaderNodeVectorMath")
        unit.operation = "NORMALIZE"
        unit.label = prefix + " " + tag + " Unit"
        unit.location = (lx + 360, row_y)
        links.new(sub.outputs["Vector"], unit.inputs[0])

        dot = nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        dot.label = prefix + " " + tag + " Dot"
        dot.location = (lx + 520, row_y)
        links.new(geometry.outputs["Normal"], dot.inputs[0])
        links.new(unit.outputs["Vector"], dot.inputs[1])

        wrap = math_node(nodes, "MULTIPLY_ADD", None, prefix + " " + tag + " Wrap",
                         (lx + 680, row_y))
        wrap.inputs[1].default_value = 0.5
        wrap.inputs[2].default_value = 0.5
        links.new(dot.outputs["Value"], wrap.inputs[0])

        st = nodes.new("ShaderNodeMapRange")
        st.label = prefix + " " + tag + " Step"
        st.location = (lx + 840, row_y)
        st.clamp = True
        st.data_type = "FLOAT"
        st.interpolation_type = "SMOOTHSTEP"
        st.inputs[1].default_value = threshold - half
        st.inputs[2].default_value = threshold + half
        st.inputs[3].default_value = 0.0
        st.inputs[4].default_value = 1.0
        links.new(wrap.outputs[0], st.inputs[0])
        lit_sock = st.outputs[0]

        if can_sdf:
            sdf_k = _face_sdf_eval_dir(
                tree, sub.outputs["Vector"], sdf_fwd, sdf_right, sdf_r, sdf_g,
                prefix + " " + tag + " SDF", (lx + 200, row_y - 220),
                light_unit=unit.outputs["Vector"])
            if sdf_k is not None:
                blend = mix_float(tree, prefix + " " + tag + " FaceMix", (lx + 1020, row_y))
                if blend is not None:
                    _bn, bf, ba, bb, bo = blend
                    links.new(sdf_use, bf)
                    links.new(lit_sock, ba)
                    links.new(sdf_k, bb)
                    lit_sock = bo

        weighted = math_node(nodes, "MULTIPLY", None, prefix + " " + tag + " W",
                             (lx + 1180, row_y))
        links.new(lit_sock, weighted.inputs[0])
        links.new(weight_sock, weighted.inputs[1])
        return weighted.outputs[0]

    u2 = _one_extra(l2_vec, w2_sock, "L2", ly - 240)
    u3 = _one_extra(l3_vec, w3_sock, "L3", ly - 640)

    extra_raw = math_node(nodes, "ADD", None, prefix + " ExtraRaw", (lx + 1320, ly - 320))
    links.new(u2, extra_raw.inputs[0])
    links.new(u3, extra_raw.inputs[1])
    extra = math_node(nodes, "MINIMUM", 1.0, prefix + " Extra", (lx + 1440, ly - 320))
    links.new(extra_raw.outputs[0], extra.inputs[0])

    # Weighted RGB light tint: (C1*u1 + C2*u2 + C3*u3) / max(u1+u2+u3, 1e-4)
    # Uses unclamped u1+u2+u3 as denominator so overlapping lights stay a true
    # convex colour blend and never over-brighten.
    cs1 = nodes.new("ShaderNodeVectorMath")
    cs1.operation = "SCALE"
    cs1.label = prefix + " CS1"
    cs1.location = (lx + 1360, ly - 100)
    links.new(c1_vec, cs1.inputs[0])
    links.new(primary_lit, cs1.inputs["Scale"])

    cs2 = nodes.new("ShaderNodeVectorMath")
    cs2.operation = "SCALE"
    cs2.label = prefix + " CS2"
    cs2.location = (lx + 1360, ly - 480)
    links.new(c2_vec, cs2.inputs[0])
    links.new(u2, cs2.inputs["Scale"])

    cs3 = nodes.new("ShaderNodeVectorMath")
    cs3.operation = "SCALE"
    cs3.label = prefix + " CS3"
    cs3.location = (lx + 1360, ly - 640)
    links.new(c3_vec, cs3.inputs[0])
    links.new(u3, cs3.inputs["Scale"])

    c12 = nodes.new("ShaderNodeVectorMath")
    c12.operation = "ADD"
    c12.label = prefix + " C12"
    c12.location = (lx + 1520, ly - 240)
    links.new(cs1.outputs["Vector"], c12.inputs[0])
    links.new(cs2.outputs["Vector"], c12.inputs[1])

    c123 = nodes.new("ShaderNodeVectorMath")
    c123.operation = "ADD"
    c123.label = prefix + " C123"
    c123.location = (lx + 1680, ly - 320)
    links.new(c12.outputs["Vector"], c123.inputs[0])
    links.new(cs3.outputs["Vector"], c123.inputs[1])

    wsum_raw = math_node(nodes, "ADD", None, prefix + " WSum", (lx + 1520, ly - 100))
    links.new(primary_lit, wsum_raw.inputs[0])
    links.new(extra_raw.outputs[0], wsum_raw.inputs[1])

    wsum_safe = math_node(nodes, "MAXIMUM", 1e-4, prefix + " WSafe", (lx + 1680, ly - 100))
    links.new(wsum_raw.outputs[0], wsum_safe.inputs[0])

    inv_w = math_node(nodes, "DIVIDE", None, prefix + " InvW", (lx + 1840, ly - 100))
    inv_w.inputs[0].default_value = 1.0
    links.new(wsum_safe.outputs[0], inv_w.inputs[1])

    avg_c = nodes.new("ShaderNodeVectorMath")
    avg_c.operation = "SCALE"
    avg_c.label = prefix + " AvgCol"
    avg_c.location = (lx + 1840, ly - 320)
    links.new(c123.outputs["Vector"], avg_c.inputs[0])
    links.new(inv_w.outputs[0], avg_c.inputs["Scale"])

    tot_lit = math_node(nodes, "MINIMUM", 1.0, prefix + " TotLit", (lx + 1680, ly + 40))
    links.new(wsum_raw.outputs[0], tot_lit.inputs[0])

    tint_fac = math_node(nodes, "MULTIPLY", None, prefix + " TintFac", (lx + 1840, ly + 40))
    links.new(live_flag.outputs[0], tint_fac.inputs[0])
    links.new(tot_lit.outputs[0], tint_fac.inputs[1])

    _tn, t_fac, t_a, t_b, tint_out = mix(
        nodes, "MIX", 0.0, prefix + " TintMix", (lx + 2020, ly - 160))
    t_a.default_value = (1.0, 1.0, 1.0, 1.0)
    links.new(tint_fac.outputs[0], t_fac)
    links.new(avg_c.outputs["Vector"], t_b)

    return extra.outputs[0], tint_out


_CACHED_LIGHT = {"scene": None, "names": (), "count": -1, "center": None}
_CACHED_HEAD = {"frame": None}


def _subject_center(scene):
    """Cached approximate world centre of the main character mesh for irradiance."""
    if scene is None:
        return (0.0, 0.0, 1.0)
    try:
        scene_key = scene.as_pointer()
        count = len(scene.objects)
    except Exception:
        return (0.0, 0.0, 1.0)
    if (_CACHED_LIGHT.get("scene") == scene_key
            and _CACHED_LIGHT.get("count") == count
            and _CACHED_LIGHT.get("center") is not None):
        return _CACHED_LIGHT["center"]
    best = None
    best_score = -1
    for obj in scene.objects:
        if getattr(obj, "type", "") != "MESH" or getattr(obj, "data", None) is None:
            continue
        if getattr(obj, "hide_viewport", False) and getattr(obj, "hide_render", False):
            continue
        mesh = obj.data
        nverts = len(getattr(mesh, "vertices", ()))
        if nverts < 50:
            continue
        has_face = any(
            any((h in m.name.lower()) if h.isascii() else (h in m.name)
                for h in FACE_SHADOW_HINTS)
            for m in getattr(mesh, "materials", ()) if m is not None
        )
        score = nverts + (1_000_000 if has_face else 0)
        if score > best_score:
            best_score = score
            best = obj
    center = (0.0, 0.0, 1.0)
    if best is not None:
        try:
            from mathutils import Vector
            pts = [best.matrix_world @ Vector(corner) for corner in best.bound_box]
            avg = sum(pts, Vector((0.0, 0.0, 0.0))) / max(len(pts), 1)
            center = (float(avg.x), float(avg.y), float(avg.z))
        except Exception:
            center = (0.0, 0.0, 1.0)
    _CACHED_LIGHT["center"] = center
    return center


def _scene_lights(scene):
    """Cached list of LIGHT objects in *scene* (refreshed only when object count changes)."""
    if scene is None:
        return []
    try:
        scene_key = scene.as_pointer()
        count = len(scene.objects)
    except Exception:
        scene_key = None
        count = -1
    if (_CACHED_LIGHT.get("scene") == scene_key
            and _CACHED_LIGHT.get("count") == count
            and _CACHED_LIGHT.get("names") is not None):
        lights = []
        valid = True
        for name in _CACHED_LIGHT["names"]:
            obj = scene.objects.get(name)
            if obj is None or obj.type != "LIGHT" or getattr(obj, "data", None) is None:
                valid = False
                break
            lights.append(obj)
        if valid:
            return lights
    try:
        lights = [obj for obj in scene.objects
                  if obj.type == "LIGHT" and getattr(obj, "data", None) is not None]
    except Exception:
        lights = []
    _CACHED_LIGHT["scene"] = scene_key
    _CACHED_LIGHT["count"] = count
    _CACHED_LIGHT["names"] = tuple(obj.name for obj in lights)
    return lights


def _light_visible(obj, for_render=False):
    try:
        if for_render:
            return not bool(getattr(obj, "hide_render", False))
        if bool(getattr(obj, "hide_viewport", False)):
            return False
        hide_get = getattr(obj, "hide_get", None)
        if callable(hide_get) and hide_get():
            return False
    except Exception:
        pass
    return True


def _light_norm_colour(data):
    """Return normalized linear RGB hue (max channel = 1.0) and luminance."""
    try:
        col = getattr(data, "color", (1.0, 1.0, 1.0))
        r, g, b = max(0.0, float(col[0])), max(0.0, float(col[1])), max(0.0, float(col[2]))
    except Exception:
        return (1.0, 1.0, 1.0), 1.0
    peak = max(r, g, b)
    if peak <= 1e-6:
        return (1.0, 1.0, 1.0), 0.0
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return (r / peak, g / peak, b / peak), luma


def _light_axis_z(obj, raw):
    """Local +Z axis in world space (light emits along -Z for SUN/AREA/SPOT)."""
    if raw:
        mode = getattr(obj, "rotation_mode", "XYZ")
        if mode == "QUATERNION":
            mat = obj.rotation_quaternion.to_matrix()
        elif mode == "AXIS_ANGLE":
            mat = obj.matrix_world.to_3x3()
        else:
            mat = obj.rotation_euler.to_matrix()
        return mat.col[2]
    return obj.matrix_world.to_3x3().col[2]


def _light_entry(obj, center, prefer_raw=False):
    """(irradiance_W_m2, pos_tuple, dir_tuple, norm_colour) for one active light."""
    data = getattr(obj, "data", None)
    if data is None:
        return None
    energy = float(getattr(data, "energy", 0.0) or 0.0)
    if energy <= 1e-6:
        return None
    col, luma = _light_norm_colour(data)
    if luma <= 1e-6:
        return None
    raw = prefer_raw and obj.parent is None and not getattr(obj, "constraints", ())
    ltype = str(getattr(data, "type", "POINT") or "POINT")
    if ltype == "SUN":
        z_col = _light_axis_z(obj, raw)
        dx, dy, dz = -float(z_col[0]), -float(z_col[1]), -float(z_col[2])
        ln = (dx * dx + dy * dy + dz * dz) ** 0.5
        if ln <= 1e-6:
            return None
        dx, dy, dz = dx / ln, dy / ln, dz / ln
        pos = (dx * 500.0, dy * 500.0, dz * 500.0)
        return (energy * luma, pos, (dx, dy, dz), col)

    spot = obj.location if raw else obj.matrix_world.translation
    px, py, pz = float(spot[0]), float(spot[1]), float(spot[2])
    vx, vy, vz = px - center[0], py - center[1], pz - center[2]
    d2 = vx * vx + vy * vy + vz * vz
    dist = d2 ** 0.5
    if dist > 1e-6:
        dx, dy, dz = vx / dist, vy / dist, vz / dist
    else:
        dx, dy, dz = 0.0, 0.0, 1.0
    factor = 1.0
    if ltype in ("SPOT", "AREA"):
        z_col = _light_axis_z(obj, raw)
        # Light shines along -Z; direction from light to subject is (-dx, -dy, -dz).
        # dot(light_to_subject, emit_dir) = dot((-dx,-dy,-dz), (-zx,-zy,-zz)) = dx*zx+dy*zy+dz*zz
        z_ln = (float(z_col[0]) ** 2 + float(z_col[1]) ** 2 + float(z_col[2]) ** 2) ** 0.5
        if z_ln > 1e-6:
            cos_a = (dx * float(z_col[0]) + dy * float(z_col[1]) + dz * float(z_col[2])) / z_ln
            if ltype == "AREA":
                factor = max(0.15, min(1.0, cos_a))
            else:
                half_angle = 0.5 * float(getattr(data, "spot_size", math.pi * 0.5) or math.pi * 0.5)
                blend = float(getattr(data, "spot_blend", 0.15) or 0.0)
                cos_out = math.cos(half_angle)
                cos_in = math.cos(half_angle * max(0.0, 1.0 - blend))
                if cos_a <= cos_out:
                    factor = 0.0
                elif cos_in > cos_out + 1e-4:
                    factor = max(0.0, min(1.0, (cos_a - cos_out) / (cos_in - cos_out)))
    if factor <= 1e-5:
        return None
    irrad = (energy * luma * factor) / (4.0 * math.pi * max(d2, 0.25))
    return (irrad, (px, py, pz), (dx, dy, dz), col)


def _collect_lights(scene, prefer_raw=False, for_render=False):
    """Rank every active visible light by physical irradiance at the character.

    Returns ``(l1_pos, l2_pos, l3_pos, c1, c2, c3, (w2, w3, 1.0))``.
    When 1 light exists, ``w2 = w3 = 0`` (exact single-light invariance).
    Lights #4+ are aggregated into slot 3 by irradiance-weighted direction/color.
    """
    default = ((0.0, 300.0, -400.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0),
               (1.0, 1.0, 1.0), (1.0, 1.0, 1.0), (1.0, 1.0, 1.0),
               (0.0, 0.0, 1.0))
    if scene is None:
        return default
    lights = _scene_lights(scene)
    if not lights:
        return default
    center = _subject_center(scene)
    ranked = []
    for obj in lights:
        if not _light_visible(obj, for_render=for_render):
            continue
        entry = _light_entry(obj, center, prefer_raw=prefer_raw)
        if entry is not None:
            ranked.append(entry)
    if not ranked:
        return default
    ranked.sort(key=lambda item: item[0], reverse=True)
    e1, p1, _d1, c1 = ranked[0]
    e1_safe = max(e1, 1e-6)
    p2, c2, w2 = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), 0.0
    p3, c3, w3 = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), 0.0
    if len(ranked) >= 2:
        e2, p2, _d2, c2 = ranked[1]
        w2 = max(0.0, min(1.0, e2 / e1_safe))
    if len(ranked) == 3:
        e3, p3, _d3, c3 = ranked[2]
        w3 = max(0.0, min(1.0, e3 / e1_safe))
    elif len(ranked) > 3:
        # Aggregate #3..#N by irradiance so scenes with 4+ lights all contribute.
        tail = ranked[2:]
        e_sum = sum(item[0] for item in tail)
        sx = sum(item[0] * item[2][0] for item in tail)
        sy = sum(item[0] * item[2][1] for item in tail)
        sz = sum(item[0] * item[2][2] for item in tail)
        sn = (sx * sx + sy * sy + sz * sz) ** 0.5
        if sn > 1e-6:
            p3 = (center[0] + sx / sn * 500.0,
                  center[1] + sy / sn * 500.0,
                  center[2] + sz / sn * 500.0)
        else:
            p3 = tail[0][1]
        cr = sum(item[0] * item[3][0] for item in tail) / max(e_sum, 1e-6)
        cg = sum(item[0] * item[3][1] for item in tail) / max(e_sum, 1e-6)
        cb = sum(item[0] * item[3][2] for item in tail) / max(e_sum, 1e-6)
        peak = max(cr, cg, cb, 1e-6)
        c3 = (cr / peak, cg / peak, cb / peak)
        w3 = max(0.0, min(1.0, e_sum / e1_safe))
    return (p1, p2, p3, c1, c2, c3, (w2, w3, 1.0))


def _primary_light(scene):
    """Strongest active visible LIGHT in *scene* (backward-compatible helper)."""
    if scene is None:
        return None
    lights = _scene_lights(scene)
    if not lights:
        return None
    center = _subject_center(scene)
    best_obj = None
    best_e = -1.0
    for obj in lights:
        if not _light_visible(obj, for_render=False):
            continue
        entry = _light_entry(obj, center, prefer_raw=False)
        if entry is not None and entry[0] > best_e:
            best_e = entry[0]
            best_obj = obj
    return best_obj if best_obj is not None else lights[0]


def _light_pos_from_obj(obj, prefer_raw=False):
    if obj is None or getattr(obj, "data", None) is None:
        return (0.0, 300.0, -400.0)
    raw = prefer_raw and obj.parent is None and not getattr(obj, "constraints", ())
    if getattr(obj.data, "type", "") == "SUN":
        column = _light_axis_z(obj, raw)
        direction = (-column[0], -column[1], -column[2])
        length = (direction[0] ** 2 + direction[1] ** 2 + direction[2] ** 2) ** 0.5
        if length > 1e-6:
            return (direction[0] / length * 500.0,
                    direction[1] / length * 500.0,
                    direction[2] / length * 500.0)
        return (0.0, 300.0, -400.0)
    spot = obj.location if raw else obj.matrix_world.translation
    return (float(spot[0]), float(spot[1]), float(spot[2]))


def _light_position(scene):
    """Primary light world point (from the active multi-light rig)."""
    return _collect_lights(scene, prefer_raw=False)[0]


def _same_vec(a, b, tol=1e-5):
    if a is None or b is None:
        return False
    try:
        return (abs(a[0] - b[0]) <= tol
                and abs(a[1] - b[1]) <= tol
                and abs(a[2] - b[2]) <= tol)
    except Exception:
        return False


def _same_rig(a, b, tol=1e-5):
    if a is None or b is None or len(a) != len(b):
        return False
    return all(_same_vec(x, y, tol) for x, y in zip(a, b))


_FLUSH_SCHEDULED = {"pending": False}


def _flush_live_timer():
    """One-shot 0s timer to flush a post-depsgraph uniform tag outside post-handler."""
    _FLUSH_SCHEDULED["pending"] = False
    try:
        scene = getattr(bpy.context, "scene", None)
        if scene is None:
            return None
        world = getattr(scene, "world", None)
        if world is not None and LIVE_LIGHT_ATTR in world:
            world.update_tag()
        elif LIVE_LIGHT_ATTR in scene:
            scene.update_tag()
        if getattr(bpy.context, "view_layer", None) is not None:
            bpy.context.view_layer.update()
        wm = getattr(bpy.context, "window_manager", None)
        for win in getattr(wm, "windows", ()) if wm is not None else ():
            screen = getattr(win, "screen", None)
            for area in getattr(screen, "areas", ()) if screen is not None else ():
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    except Exception:
        pass
    return None


def _schedule_live_flush():
    if bpy.app.background or _FLUSH_SCHEDULED["pending"]:
        return
    try:
        _FLUSH_SCHEDULED["pending"] = True
        bpy.app.timers.register(_flush_live_timer, first_interval=0.0)
    except Exception:
        _FLUSH_SCHEDULED["pending"] = False


def write_live_light_pre(scene):
    """Push the full multi-light rig + tag World *before* depsgraph eval (0-frame lag).

    Handles ANY light moving, rotating, changing energy/color/spot, or being
    hidden/added/removed — all in ONE World uniform update (~34 ms draw, zero
    shader recompile).
    """
    if scene is None or bpy.app.background:
        return False
    live_rig = _collect_lights(scene, prefer_raw=True, for_render=False)
    if _same_rig(_SHADOW_LIGHT_DIR.get("live_rig"), live_rig):
        return False
    if _push_live_rig(scene, live_rig, tag=True):
        _SHADOW_LIGHT_DIR["live_rig"] = live_rig
        _SHADOW_LIGHT_DIR["live"] = live_rig[0]
        return True
    return False


def _push_live_rig(scene, live_rig, tag=True):
    """Write all 7 multi-light uniform vectors to World (preferred) or Scene."""
    if scene is None or not _live_attr_supported():
        return False
    pairs = tuple(zip(LIVE_ALL_ATTRS, live_rig))
    world = getattr(scene, "world", None)
    if world is not None:
        try:
            for attr, val in pairs:
                if attr in scene:
                    del scene[attr]
                world[attr] = val
            if tag:
                world.update_tag()
            return True
        except Exception:
            pass
    try:
        for attr, val in pairs:
            scene[attr] = val
        if tag:
            scene.update_tag()
        return True
    except Exception:
        return False


def _push_live_uniform(scene, direction, tag=True):
    """Single-vector wrapper kept for backward compatibility."""
    rig = (direction, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0),
           (1.0, 1.0, 1.0), (1.0, 1.0, 1.0), (1.0, 1.0, 1.0),
           (0.0, 0.0, 1.0))
    return _push_live_rig(scene, rig, tag=tag)


def _unit_direction(value):
    """normalised direction of a light vector, for the Face SDF dot products."""
    try:
        vector = [float(value[0]), float(value[1]), float(value[2])]
    except (TypeError, ValueError, IndexError):
        return (0.0, 0.0, -1.0)
    length = (vector[0] ** 2 + vector[1] ** 2 + vector[2] ** 2) ** 0.5
    if length <= 1e-9:
        return (0.0, 0.0, -1.0)
    return (vector[0] / length, vector[1] / length, vector[2] / length)


def _write_light(scene):
    """Sync the active multi-light rig to GPU uniforms (GUI) and ports (headless/legacy).

    In interactive GUI mode when groups carry the VIEW_LAYER multi-light nodes,
    ``write_live_light_pre`` pushes all active lights into ``world[...]`` +
    ``world.update_tag()`` before depsgraph eval (~34 ms draw, zero shader
    recompile).  If a constrained/parented light or render-visibility change
    differs after eval, this writes the exact rig and schedules a 0 s flush.
    """
    live_rig = _collect_lights(scene, prefer_raw=False, for_render=False)
    direction = live_rig[0]
    fast_live = (not bpy.app.background) and _live_uniforms_ready()
    need_frame = (not fast_live) or _SHADOW_LIGHT_DIR.get("head_dirty", True) or (_CACHED_HEAD["frame"] is None)
    if need_frame:
        try:
            frame = _head_frame(scene)
        except Exception as error:
            frame = None
            print("[MikuMikuToon] cannot read the head frame: %s" % error)
        _CACHED_HEAD["frame"] = frame
        _SHADOW_LIGHT_DIR["head_dirty"] = False
    else:
        frame = _CACHED_HEAD["frame"]
    rig = (live_rig,
           tuple(value for pair in (frame[:2] if frame else ()) for value in pair))
    prev_live_rig = _SHADOW_LIGHT_DIR.get("live_rig")
    prev_frame = _SHADOW_LIGHT_DIR.get("frame")
    if _SHADOW_LIGHT_DIR.get("rig") == rig and _same_rig(prev_live_rig, live_rig):
        return direction
    _SHADOW_LIGHT_DIR["rig"] = rig
    _SHADOW_LIGHT_DIR["dir"] = direction
    _SHADOW_LIGHT_DIR["frame"] = rig[1]

    pre_matched = _same_rig(prev_live_rig, live_rig)
    if not pre_matched:
        _push_live_rig(scene, live_rig, tag=fast_live)
        _SHADOW_LIGHT_DIR["live_rig"] = live_rig
        _SHADOW_LIGHT_DIR["live"] = direction
        if fast_live:
            _schedule_live_flush()

    if fast_live:
        # Only touch materials if the head bone actually rotated, and only
        # materials that actually have Face SDF enabled (typically 1 material).
        if frame is not None and rig[1] != prev_frame:
            for mat in bpy.data.materials:
                tree = getattr(mat, "node_tree", None)
                if tree is None:
                    continue
                for node in tree.nodes:
                    if node.bl_idname != "ShaderNodeGroup" or node.node_tree is None:
                        continue
                    use_sock = node.inputs.get(FACE_SDF_USE)
                    if use_sock is None or float(getattr(use_sock, "default_value", 0.0)) <= 1e-4:
                        continue
                    for name, value in ((HEAD_FORWARD, frame[0]),
                                        (HEAD_RIGHT, frame[1])):
                        sock = node.inputs.get(name)
                        if sock is not None:
                            try:
                                sock.default_value = value
                            except Exception:
                                pass
        return direction

    for mat in bpy.data.materials:
        tree = getattr(mat, "node_tree", None)
        if tree is None:
            continue
        for node in tree.nodes:
            if node.bl_idname == "ShaderNodeGroup" and node.node_tree is not None:
                socket = node.inputs.get(SHADOW_LIGHT_POSITION)
                if socket is not None:
                    socket.default_value = direction
                # T4: the rim keeps its own copy of the same direction, so it
                # still works while Shadow Toon is off.
                rim = node.inputs.get(RIM_LIGHT_DIRECTION)
                if rim is not None:
                    rim.default_value = direction
                if frame is not None:
                    for name, value in ((HEAD_FORWARD, frame[0]),
                                        (HEAD_RIGHT, frame[1])):
                        sock = node.inputs.get(name)
                        if sock is not None:
                            try:
                                sock.default_value = value
                            except Exception:
                                pass
                    # the material's own mask chain reads labelled holders, not
                    # the group node's inputs (an input cannot feed a link)
                    for place, value in (("Face SDF Port " + HEAD_FORWARD, frame[0]),
                                         ("Face SDF Port " + HEAD_RIGHT, frame[1])):
                        holder = next((item for item in tree.nodes
                                       if item.label == place), None)
                        if holder is not None and not _holder_linked(holder):
                            _holder_write(holder, value)
    unit = _unit_direction(direction)
    for place in _shadow_trees():
        for holder in place.nodes:
            if holder.bl_idname != "ShaderNodeCombineXYZ":
                continue
            if holder.label == "Face SDF Port Light Position":
                _holder_write(holder, unit)
            elif holder.label == "Face SDF Port " + HEAD_FORWARD and frame is not None:
                _holder_write(holder, frame[0])
            elif holder.label == "Face SDF Port " + HEAD_RIGHT and frame is not None:
                _holder_write(holder, frame[1])
    for name in (SHADING_GROUP, "MikuMikuToon_Cycles_Toon"):
        group = bpy.data.node_groups.get(name)
        if group is not None:
            try:
                group.update_tag()
            except Exception:
                pass
    for mat in bpy.data.materials:
        tree = getattr(mat, "node_tree", None)
        if tree is None:
            continue
        for node in tree.nodes:
            if node.bl_idname != "ShaderNodeGroup" or node.node_tree is None:
                continue
            if node.node_tree.name != "MikuMikuToon_Cycles_Toon":
                continue
            socket = node.inputs.get("Light Position")
            if socket is not None:
                socket.default_value = direction
    # a material created after this write has to inherit the same direction, so
    # the group interface keeps it as well (that is where new nodes read it from)
    interface = {
        SHADING_GROUP: {SHADOW_LIGHT_POSITION: direction, RIM_LIGHT_DIRECTION: direction},
        "MikuMikuToon_Cycles_Toon": {"Light Position": direction},
    }
    if frame is not None:
        # both groups carry the same two ports, so one write feeds EEVEE and
        # Cycles; a material created later inherits it from the interface.
        for name in (SHADING_GROUP, "MikuMikuToon_Cycles_Toon"):
            interface[name][HEAD_FORWARD] = frame[0]
            interface[name][HEAD_RIGHT] = frame[1]
    for name, wanted in interface.items():
        group = bpy.data.node_groups.get(name)
        if group is None:
            continue
        for socket in mmt_compat.group_sockets(group, "INPUT"):
            if socket.name not in wanted or not hasattr(socket, "default_value"):
                continue
            try:
                socket.default_value = wanted[socket.name]
            except Exception:
                pass
    return direction


def _skin_tint(dark):
    """Derive Genshin warm peach-coral skin shadow from the scene's master shadow tint.

    At default daylight ``(0.58, 0.62, 0.78)`` this returns ``SHADOW_SKIN_TINT``
    ``(0.76, 0.56, 0.50)``; darkening or tinting ``Shadow Color`` (night/sunset)
    scales the skin shadow proportionally so the whole character stays cohesive.
    """
    r, g, b = float(dark[0]), float(dark[1]), float(dark[2])
    ref_y = (0.2126 * SHADOW_DEFAULT_TINT[0]
             + 0.7152 * SHADOW_DEFAULT_TINT[1]
             + 0.0722 * SHADOW_DEFAULT_TINT[2])
    cur_y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    scale = max(0.0, min(1.35, cur_y / max(1e-4, ref_y)))
    # Blend 85% scaled Genshin warm peach + 15% user tint so custom night/sunset hues carry through
    sr = min(1.0, SHADOW_SKIN_TINT[0] * scale)
    sg = min(1.0, SHADOW_SKIN_TINT[1] * scale)
    sb = min(1.0, SHADOW_SKIN_TINT[2] * scale)
    return (0.85 * sr + 0.15 * r,
            0.85 * sg + 0.15 * g,
            0.85 * sb + 0.15 * b,
            1.0)


def material_shadow_warmth(material):
    """Genshin material ramp warmth: 1.0 skin/face/neck, 0.28 hair, 0.0 clothes/metal."""
    name = getattr(material, "name", "") or ""
    lowered = name.lower()
    if any((hint in lowered) if hint.isascii() else (hint in name)
           for hint in FACE_SHADOW_HINTS + SKIN_SHADOW_HINTS):
        return 1.0
    is_cloth = any((hint in lowered) if hint.isascii() else (hint in name)
                   for hint in _CLOTH_EXCLUDE_HINTS)
    if not is_cloth and any((hint in lowered) if hint.isascii() else (hint in name)
                            for hint in _BODY_SKIN_HINTS):
        return 1.0
    if any((hint in lowered) if hint.isascii() else (hint in name)
           for hint in HAIR_SHADOW_HINTS):
        return 0.28
    # Fallback: MMD models often tag skin/neck materials with skin.bmp or 体.png
    tree = getattr(material, "node_tree", None)
    if tree is not None and not is_cloth:
        for node in tree.nodes:
            if getattr(node, "type", "") == "TEX_IMAGE":
                img = getattr(node, "image", None)
                iname = (getattr(img, "name", "") or "")
                ilow = iname.lower()
                if ("skin" in ilow or "face" in ilow or "body" in ilow
                        or "肌" in iname or "体" in iname or "體" in iname):
                    return 1.0
    return 0.0


def material_shadow_tint(material, dark):
    """Per-material shadow colour for Cycles (matches EEVEE's Shadow Warmth blend)."""
    warmth = material_shadow_warmth(material)
    if warmth <= 1e-4:
        return (float(dark[0]), float(dark[1]), float(dark[2]), 1.0)
    skin = _skin_tint(dark)
    return tuple(float(dark[i]) * (1.0 - warmth) + float(skin[i]) * warmth for i in range(3)) + (1.0,)


def ensure_shadow_warmth(tree):
    """Runtime Float port selecting cool cloth (0.0) vs warm Genshin skin (1.0) shadow."""
    socket = next((s for s in _shadow_sockets(tree) if s.name == SHADOW_WARMTH_SOCKET), None)
    if socket is None:
        mmt_compat.add_group_socket(tree, SHADOW_WARMTH_SOCKET, "INPUT", "NodeSocketFloat")
        socket = next((s for s in _shadow_sockets(tree) if s.name == SHADOW_WARMTH_SOCKET), None)
        if socket is not None:
            try:
                socket.default_value = 0.0
            except Exception:
                pass
            for attr, val in (("min_value", 0.0), ("max_value", 1.0)):
                try:
                    setattr(socket, attr, val)
                except Exception:
                    pass
        _invalidate_light()
    return socket


def apply_face_mask(scene):
    """mask 0 = the material ignores the EEVEE shadow; also syncs per-material Shadow Warmth."""
    face_on = bool(getattr(scene, "mmt_shadow_face", False))
    group = bpy.data.node_groups.get(SHADING_GROUP)
    if group is None:
        return False
    for mat in bpy.data.materials:
        tree = getattr(mat, "node_tree", None)
        if tree is None:
            continue
        warmth = material_shadow_warmth(mat)
        for node in tree.nodes:
            if node.bl_idname != "ShaderNodeGroup" or node.node_tree is not group:
                continue
            if SHADOW_WARMTH_SOCKET in node.inputs and not node.inputs[SHADOW_WARMTH_SOCKET].links:
                try:
                    node.inputs[SHADOW_WARMTH_SOCKET].default_value = warmth
                except Exception:
                    pass
            if SHADOW_MASK_SOCKET not in node.inputs:
                continue
            lowered = mat.name.lower()
            eye = any((hint in lowered) if hint.isascii() else (hint in mat.name)
                      for hint in EYE_SHADOW_HINTS)
            skip = any((hint in lowered) if hint.isascii() else (hint in mat.name)
                       for hint in FACE_SHADOW_HINTS)
            if eye:
                node.inputs[SHADOW_MASK_SOCKET].default_value = 0.0
            else:
                node.inputs[SHADOW_MASK_SOCKET].default_value = 0.0 if (skip and not face_on) else 1.0
    return True


def _shadow_labelled(tree, label, _seen=None):
    if tree is None:
        return None
    for node in tree.nodes:
        if node.label == label:
            return node
    if _seen is None:
        _seen = set()
    ptr = tree.as_pointer()
    if ptr in _seen:
        return None
    _seen.add(ptr)
    for node in tree.nodes:
        if node.bl_idname != "ShaderNodeGroup":
            continue
        sub = getattr(node, "node_tree", None)
        if sub is None or not str(getattr(sub, "name", "")).startswith(SUB_PREFIX):
            continue
        found = _shadow_labelled(sub, label, _seen)
        if found is not None:
            return found
    return None


def _shadow_main(tree):
    return next((node for node in tree.nodes if node.label == "Main Shading"), None)


def _shadow_source(tree):
    base = tree.nodes.get(MODULAR_BASE_NODE)
    if base is not None:
        return base
    node = next((n for n in tree.nodes if n.label == "Add Detail Normal"), None)
    if node is not None:
        return node
    return _SHADOW_SOURCE.get(tree.name)


SHADOW_LEGACY = ("Shadow Toon Ramp",)
SHADOW_NORMAL = "Shadow Toon Geometry"
SHADOW_DOT = "Shadow Toon Light Dot"
SHADOW_WRAP = "Shadow Toon Light Wrap"
SHADOW_LIGHT_SOCKET = "Shadow Light"
SHADOW_LIGHT_POSITION = "Shadow Light Position"
SHADOW_LIGHT_VECTOR = "Shadow Toon Light Vector"
SHADOW_LIGHT_UNIT = "Shadow Toon Light Unit"
SHADOW_GRADIENT = "Shadow Toon Gradient"
_SHADOW_LIGHT_DIR = {"dir": None}


def _invalidate_light():
    """forget the cached light rig: the chain or the socket it lives on changed"""
    _SHADOW_LIGHT_DIR["dir"] = None
    _SHADOW_LIGHT_DIR["rig"] = None
    _SHADOW_LIGHT_DIR["live"] = None
    _SHADOW_LIGHT_DIR["live_rig"] = None
    _SHADOW_LIGHT_DIR["frame"] = None
    _SHADOW_LIGHT_DIR["head_dirty"] = True
    _CACHED_LIGHT["scene"] = None
    _CACHED_LIGHT["names"] = ()
    _CACHED_LIGHT["count"] = -1
    _CACHED_LIGHT["center"] = None
    _CACHED_HEAD["frame"] = None


def _shadow_nodes(tree):
    labels = (SHADOW_DIFFUSE, SHADOW_TO_RGB, SHADOW_LUMA, SHADOW_STEP,
              SHADOW_MIX, SHADOW_MULTIPLY) + SHADOW_LEGACY
    return [node for node in tree.nodes
            if node.name == MODULAR_SHADOW_NODE
            or node.label in labels or node.label.startswith(SHADOW_LABEL_PREFIX)
            or node.label.startswith("Fill ")
            or node.label.startswith(FACE_SDF_PREFIX)]


def _shadow_relink(tree, main):
    source = _shadow_source(tree)
    if main is None or source is None:
        return False
    for link in list(main.inputs["Color"].links):
        tree.links.remove(link)
    tree.links.new(_color_output(source), main.inputs["Color"])
    return True


def _build_modular_shadow_stage(tree, main, source, tint=None):
    """Insert ONE clean MMT_Sub_ToonShadow stage between Base Color & Main Shading."""
    scene = getattr(bpy.context, "scene", None)
    ensure_shadow_light(tree)
    ensure_shadow_mask(tree)
    ensure_shadow_warmth(tree)
    ensure_face_sdf_inputs(tree)
    group_input = _shadow_group_input(tree)

    shadow_grp = sub_toon_shadow_group(tint=tint, scene=scene)
    stage = tree.nodes.new("ShaderNodeGroup")
    stage.name = MODULAR_SHADOW_NODE
    stage.label = "2. 卡通阴影 Toon Shadow"
    stage.node_tree = shadow_grp
    stage.location = (-220, 200)

    tree.links.new(_color_output(source), stage.inputs["Color"])
    if group_input is not None:
        for sname in (SHADOW_LIGHT_POSITION, SHADOW_MASK_SOCKET,
                      SHADOW_WARMTH_SOCKET, SHADOW_SSS,
                      FACE_SDF, FACE_SDF_USE, HEAD_FORWARD, HEAD_RIGHT):
            if sname in group_input.outputs and sname in stage.inputs:
                tree.links.new(group_input.outputs[sname], stage.inputs[sname])

    for link in list(main.inputs["Color"].links):
        tree.links.remove(link)
    tree.links.new(stage.outputs["Color"], main.inputs["Color"])

    if scene is not None:
        _write_step(scene, tree)
        _sync_sdf_edge(tree, scene)
        shadow_color_changed(scene)
        _write_light(scene)
        apply_face_mask(scene)
    return True


def build_shadow_chain(tree, location=(0, -260), tint=None):
    """Diffuse light -> hard step (no gradient) -> tint multiply."""
    if _shadow_nodes(tree):
        drop_shadow_chain(tree)
    main = _shadow_main(tree)
    if main is None:
        return False
    source = _shadow_source(tree)
    if source is None:
        return False
    _SHADOW_SOURCE[tree.name] = source
    if is_modular_group(tree):
        return _build_modular_shadow_stage(tree, main, source, tint=tint)
    lx, ly = location

    geometry = tree.nodes.new("ShaderNodeNewGeometry")
    geometry.label = SHADOW_NORMAL
    geometry.location = (lx, ly - 260)

    dot = tree.nodes.new("ShaderNodeVectorMath")
    dot.label = SHADOW_DOT
    dot.operation = "DOT_PRODUCT"
    dot.location = (lx + 200, ly - 260)

    wrap = tree.nodes.new("ShaderNodeMath")
    wrap.label = SHADOW_WRAP
    wrap.operation = "MULTIPLY_ADD"
    wrap.inputs[1].default_value = 0.5
    wrap.inputs[2].default_value = 0.5
    wrap.location = (lx + 400, ly - 260)

    scene = getattr(bpy.context, "scene", None)
    threshold = _scene_threshold(scene) if scene is not None else SHADOW_THRESHOLD
    soft = _scene_softness(scene) if scene is not None else SHADOW_SOFTNESS
    half = max(0.0005, soft * SHADOW_SOFTNESS_SCALE)
    step = tree.nodes.new("ShaderNodeMapRange")
    step.label = SHADOW_STEP
    step.location = (lx + 580, ly - 260)
    step.clamp = True
    step.data_type = "FLOAT"
    step.interpolation_type = "SMOOTHSTEP"
    step.inputs[1].default_value = threshold - half
    step.inputs[2].default_value = threshold + half
    step.inputs[3].default_value = 0.0
    step.inputs[4].default_value = 1.0

    # second boundary: the lit band starts a little higher than the shadow band
    high = tree.nodes.new("ShaderNodeMapRange")
    high.label = SHADOW_STEP_HIGH
    high.location = (lx + 580, ly - 400)
    high.clamp = True
    high.data_type = "FLOAT"
    high.interpolation_type = "SMOOTHSTEP"
    high.inputs[1].default_value = threshold + SHADOW_BAND_GAP - half
    high.inputs[2].default_value = threshold + SHADOW_BAND_GAP + half
    high.inputs[3].default_value = 0.0
    high.inputs[4].default_value = 1.0

    # three flat anime bands: shadow -> band -> lit, each boundary softened by Softness
    dark = tint if tint is not None else SHADOW_DEFAULT_TINT
    lit = _scene_lit(scene) if scene is not None else SHADOW_DEFAULT_LIT
    ensure_shadow_warmth(tree)
    group_input = _shadow_group_input(tree)
    warmth_source = group_input.outputs.get(SHADOW_WARMTH_SOCKET) if group_input is not None else None
    skin_mix, skin_fac, skin_a, skin_b, dark_out = mix(
        tree.nodes, "MIX", 0.0, SHADOW_SKIN_MIX, (lx + 580, ly - 540))
    skin_a.default_value = dark
    skin_b.default_value = _skin_tint(dark)
    if warmth_source is not None:
        tree.links.new(warmth_source, skin_fac)

    band_one, fac_one, one_a, one_b, band_out = mix(
        tree.nodes, "MIX", 0.0, SHADOW_BAND_ONE, (lx + 780, ly - 200))
    one_a.default_value = dark
    tree.links.new(dark_out, one_a)
    band_two, fac_two, two_a, two_b, toon_out = mix(
        tree.nodes, "MIX", 0.0, SHADOW_BAND_TWO, (lx + 1000, ly - 200))
    tree.links.new(band_out, two_a)
    two_b.default_value = lit
    # T5: the mid tone is computed in the group instead of baked, so the
    # Shadow SSS port stays live on every material sharing this group.
    sss_source = group_input.outputs.get(SHADOW_SSS) if group_input is not None else None
    if sss_source is not None:
        tree.links.new(shadow_sss_chain(tree.nodes, tree.links, sss_source,
                                        dark_out, lit, (lx + 780, ly - 400)), one_b)
    else:
        one_b.default_value = _scene_mid(scene)

    mult, _fac2, colour_in, shade_in, out = mix(
        tree.nodes, "MULTIPLY", 1.0, SHADOW_MULTIPLY, (lx + 1220, ly - 260))

    vector = tree.nodes.new("ShaderNodeVectorMath")
    vector.label = SHADOW_LIGHT_VECTOR
    vector.operation = "SUBTRACT"
    vector.location = (lx + 20, ly - 360)

    unit = tree.nodes.new("ShaderNodeVectorMath")
    unit.label = SHADOW_LIGHT_UNIT
    unit.operation = "NORMALIZE"
    unit.location = (lx + 110, ly - 360)

    tree.links.new(geometry.outputs["Normal"], dot.inputs[0])
    ensure_shadow_light(tree)
    light_source = _shadow_group_input(tree)
    if light_source is not None and SHADOW_LIGHT_POSITION in light_source.outputs:
        live_light = _live_or_port(tree, light_source.outputs[SHADOW_LIGHT_POSITION],
                                   LIVE_LIGHT_ATTR, "Shadow Toon Live Light",
                                   (lx - 660, ly - 360))
        tree.links.new(live_light, vector.inputs[0])
        tree.links.new(geometry.outputs["Position"], vector.inputs[1])
        tree.links.new(vector.outputs["Vector"], unit.inputs[0])
        tree.links.new(unit.outputs["Vector"], dot.inputs[1])
    else:
        dot.inputs[1].default_value = (0.0, 0.6, -0.8)
    tree.links.new(dot.outputs["Value"], wrap.inputs[0])
    # Face SDF: the same mask the Cycles group builds replaces the geometric
    # N.L once Use Face SDF leaves 0.0; at 0.0 the MIX is an exact identity, so
    # a material that never touches the port keeps the 4.1.5 terminator.
    signal = wrap.outputs[0]
    try:
        signal = face_sdf_signal(tree, _face_sdf_source(tree), signal,
                                 (lx + 40, ly - 760))
    except Exception as error:
        signal = wrap.outputs[0]
        # never swallow it silently: a broken chain must be visible in the log
        print("[MikuMikuToon] the Face SDF chain was skipped: %s" % error)
        traceback.print_exc()
    tree.links.new(signal, step.inputs[0])
    tree.links.new(signal, high.inputs[0])
    shade_signal = None

    # Bypass Shadow Toon Step's 0.001 razor re-binarisation when Use Face SDF
    # is active so the face keeps Face SDF Mask's smooth anti-aliased edge and
    # delicate SSS halo even at Softness = 0.0.
    step_out = step.outputs[0]
    high_out = high.outputs[0]
    sdf_src = _face_sdf_source(tree)
    sdf_use = _face_sdf_chain_port(tree, sdf_src, FACE_SDF_USE, "VALUE") if sdf_src is not None else None
    sdf_mask_node = _shadow_labelled(tree, FACE_SDF_PREFIX + " Mask")
    sdf_sss_node = _shadow_labelled(tree, FACE_SDF_PREFIX + " SSS Mask")
    if sdf_use is not None and sdf_mask_node is not None:
        sm_step = mix_float(tree, FACE_SDF_PREFIX + " Smooth Step", (lx + 650, ly - 320))
        if sm_step is not None:
            _n, s_fac, s_a, s_b, s_out = sm_step
            tree.links.new(sdf_use, s_fac)
            tree.links.new(step.outputs[0], s_a)
            tree.links.new(sdf_mask_node.outputs[0], s_b)
            step_out = s_out
    if sdf_use is not None and sdf_sss_node is not None:
        sm_high = mix_float(tree, FACE_SDF_PREFIX + " Smooth High", (lx + 650, ly - 460))
        if sm_high is not None:
            _n, h_fac, h_a, h_b, h_out = sm_high
            tree.links.new(sdf_use, h_fac)
            tree.links.new(high.outputs[0], h_a)
            tree.links.new(sdf_sss_node.outputs[0], h_b)
            high_out = h_out

    # Multi-light GPU contribution (L2 + L3 + 3-light color tint, 0 extra cost
    # and exact identity when only 1 white light exists).
    extra_lit, light_tint = multi_light_nodes(
        tree, geometry, step_out, sdf_use=sdf_use,
        threshold=threshold, half=half,
        prefix="Shadow Toon Multi", location=(lx - 200, ly - 1220))
    if extra_lit is not None:
        add_step = _shadow_math(tree, "ADD", "Shadow Toon Multi Step", (lx + 680, ly - 240))
        add_step.use_clamp = True
        tree.links.new(step_out, add_step.inputs[0])
        tree.links.new(extra_lit, add_step.inputs[1])
        step_out = add_step.outputs[0]

        add_high = _shadow_math(tree, "ADD", "Shadow Toon Multi High", (lx + 680, ly - 380))
        add_high.use_clamp = True
        tree.links.new(high_out, add_high.inputs[0])
        tree.links.new(extra_lit, add_high.inputs[1])
        high_out = add_high.outputs[0]

    mask = ensure_shadow_mask(tree)
    source_node = _shadow_group_input(tree)
    if mask is not None and source_node is not None and SHADOW_MASK_SOCKET in source_node.outputs:
        inv = _shadow_math(tree, "SUBTRACT", SHADOW_MASK_ONE, (lx + 700, ly - 420), 1.0)
        mul = _shadow_math(tree, "MULTIPLY", SHADOW_MASK_TWO, (lx + 860, ly - 420), 1.0)
        fade = _shadow_math(tree, "SUBTRACT", SHADOW_MASK_THREE, (lx + 1020, ly - 420), 1.0)
        tree.links.new(step_out, inv.inputs[1])
        tree.links.new(inv.outputs[0], mul.inputs[0])
        tree.links.new(source_node.outputs[SHADOW_MASK_SOCKET], mul.inputs[1])
        tree.links.new(mul.outputs[0], fade.inputs[1])
        tree.links.new(fade.outputs[0], fac_one)
        inv2 = _shadow_math(tree, "SUBTRACT", SHADOW_MASK_FOUR, (lx + 700, ly - 520), 1.0)
        mul2 = _shadow_math(tree, "MULTIPLY", SHADOW_MASK_FIVE, (lx + 860, ly - 520), 1.0)
        fade2 = _shadow_math(tree, "SUBTRACT", SHADOW_MASK_SIX, (lx + 1020, ly - 520), 1.0)
        tree.links.new(high_out, inv2.inputs[1])
        tree.links.new(inv2.outputs[0], mul2.inputs[0])
        tree.links.new(source_node.outputs[SHADOW_MASK_SOCKET], mul2.inputs[1])
        tree.links.new(mul2.outputs[0], fade2.inputs[1])
        tree.links.new(fade2.outputs[0], fac_two)
    else:
        tree.links.new(step_out, fac_one)
        tree.links.new(high_out, fac_two)

    if light_tint is not None:
        _tm, _tf, tm_a, tm_b, tinted = mix(
            tree.nodes, "MULTIPLY", 1.0, "Shadow Toon Multi Tint", (lx + 1120, ly - 200))
        tree.links.new(toon_out, tm_a)
        tree.links.new(light_tint, tm_b)
        toon_out = tinted

    tree.links.new(toon_out, shade_in)
    tree.links.new(_color_output(source), colour_in)
    for link in list(main.inputs["Color"].links):
        tree.links.remove(link)
    tree.links.new(out, main.inputs["Color"])
    if scene is not None:
        _write_light(scene)
        apply_face_mask(scene)
    return True


def drop_shadow_chain(tree):
    nodes = _shadow_nodes(tree)
    if not nodes:
        return False
    _invalidate_light()
    main = _shadow_main(tree)
    for node in nodes:
        tree.nodes.remove(node)
    _shadow_relink(tree, main)
    return True


def light_edit(depsgraph):
    """True when this depsgraph update carries a light or head-rig edit."""
    hit = False
    for update in getattr(depsgraph, "updates", ()) or ():
        try:
            ident = getattr(update, "id", None)
        except Exception:
            continue
        if isinstance(ident, bpy.types.Light):
            return True
        if isinstance(ident, bpy.types.Object):
            kind = getattr(ident, "type", "")
            if kind == "LIGHT":
                return True
            if kind == "ARMATURE" and ident.get("mmt_head_local_front") is not None:
                _SHADOW_LIGHT_DIR["head_dirty"] = True
                hit = True
    return hit


def shadow_light_poll():
    """Fallback tick: only used when the depsgraph watch cannot be installed,
    and from the pre-render hook.  A normal Blender syncs the light from the
    depsgraph event (see ``light_edit``) and never runs this.

    It runs whether or not Shadow Toon is on: the T4 rim reads the same light
    vector, so a scene with the shadow chain off still has to hand the key light
    direction to the group.
    """
    try:
        scene = getattr(bpy.context, "scene", None)
        if scene is not None:
            _write_light(scene)
    except Exception:
        pass
    return 0.5


def _scene_tint(scene):
    colour = getattr(scene, "mmt_shadow_color", None)
    if colour is None or len(colour) < 3:
        return SHADOW_DEFAULT_TINT
    return (colour[0], colour[1], colour[2], 1.0)


def push_glow_tint(scene):
    """Respect the user's chosen glow tint instead of hijacking it with shadow colour."""
    try:
        from . import mmt_glow
    except Exception:
        return False
    tree = getattr(scene, "node_tree", None)
    if tree is None:
        tree = getattr(scene, "compositing_node_group", None)
    if tree is None:
        return False
    node = tree.nodes.get(getattr(mmt_glow, "GLOW_PREFIX", "MMT_GLOW") + "_group")
    if node is None:
        return False
    socket = node.inputs.get("Tint")
    if socket is None or socket.is_linked:
        return False
    colour = getattr(scene, "mmt_glow_colour", None)
    if colour is None or len(colour) < 3:
        colour = getattr(scene, "mmt_glow_color", None)
    if colour is None or len(colour) < 3:
        colour = getattr(mmt_glow, "GLOW_TINT", (1.0, 0.99, 0.96, 1.0))
    try:
        socket.default_value = (float(colour[0]), float(colour[1]), float(colour[2]), 1.0)
    except Exception:
        return False
    return True


def _migrate_defaults(scene):
    """Upgrade untouched legacy shadow defaults to the Genshin daylight palette."""
    if scene is None:
        return
    value = getattr(scene, "mmt_shadow_color", None)
    if value is not None and len(value) >= 3:
        if any(max(abs(value[i] - prev[i]) for i in range(3)) <= 0.004
               for prev in SHADOW_PREV_TINTS):
            try:
                scene.mmt_shadow_color = SHADOW_DEFAULT_TINT
            except Exception:
                pass
    see_tint = getattr(scene, "mmt_see_tint", None)
    if see_tint is not None and len(see_tint) >= 3 \
            and max(abs(see_tint[i] - (1.0, 0.5, 0.5)[i]) for i in range(3)) <= 0.004:
        try:
            scene.mmt_see_tint = (0.84, 0.64, 0.58, 1.0)
        except Exception:
            pass


def _scene_sss(scene):
    """T5: the warm band amount, clamped and safe against NaN / missing data."""
    value = getattr(scene, "mmt_shadow_sss", None)
    if value is None:
        return SHADOW_SSS_DEFAULT
    try:
        value = float(value)
    except (TypeError, ValueError):
        return SHADOW_SSS_DEFAULT
    if not math.isfinite(value):
        return SHADOW_SSS_DEFAULT
    return max(0.0, min(1.0, value))


def mid_colour(dark, lit, sss):
    """T5: the terminator band colour, the user facing T5 formula.

    sss = 0 is the 4.1.5 linear midpoint bit for bit; above that the HSV
    saturation is lifted and the hue rotated towards warm crimson, exactly the
    maths ``shadow_sss_chain()`` runs inside the node tree.
    """
    try:
        sss = float(sss)
    except (TypeError, ValueError):
        sss = 0.0
    if not math.isfinite(sss):
        sss = 0.0
    sss = max(0.0, min(1.0, sss))
    middle = ((dark[0] + lit[0]) * 0.5,
              (dark[1] + lit[1]) * 0.5,
              (dark[2] + lit[2]) * 0.5)
    if sss <= 0.0:
        return middle + (1.0,)
    hue, sat, value = colorsys.rgb_to_hsv(*middle)
    sat = min(1.0, sat * (1.0 + SHADOW_SSS_SATURATION * sss))
    hue = (hue + SHADOW_SSS_HUE_SHIFT * sss) % 1.0
    red, green, blue = colorsys.hsv_to_rgb(hue, sat, value)
    return (red, green, blue, 1.0)


def _scene_mid(scene):
    """the band colour is derived, never picked: half way between the shadow and
    the lit colour, lifted towards warm skin by Shadow SSS (0 = the 4.1.5 flat
    midpoint)."""
    dark = _scene_tint(scene) if scene is not None else SHADOW_DEFAULT_TINT
    lit = _scene_lit(scene) if scene is not None else SHADOW_DEFAULT_LIT
    return mid_colour(dark, lit, _scene_sss(scene))


def _write_sss(scene):
    """push the scene SSS amount onto both group interfaces and every material
    group node, so a material created earlier follows the slider too."""
    value = _scene_sss(scene)
    for material in bpy.data.materials:
        tree = getattr(material, "node_tree", None)
        if tree is None:
            continue
        for node in tree.nodes:
            if node.bl_idname != "ShaderNodeGroup" or node.node_tree is None:
                continue
            socket = node.inputs.get(SHADOW_SSS)
            if socket is not None:
                try:
                    socket.default_value = value
                except Exception:
                    pass
    for group in bpy.data.node_groups:
        for socket in mmt_compat.group_sockets(group, "INPUT"):
            if socket.name != SHADOW_SSS or not hasattr(socket, "default_value"):
                continue
            try:
                socket.default_value = value
            except Exception:
                pass
    return value


def shadow_sss_changed(scene, context=None):
    _write_sss(scene)
    push_glow_tint(scene)
    _sync_cycles_group(scene)
    if context is not None and getattr(context, "view_layer", None) is not None:
        context.view_layer.update()


def _gradient_ready(group):
    """both band mixes must exist, otherwise the group predates the three-band look."""
    return (_shadow_labelled(group, SHADOW_BAND_ONE) is not None
            and _shadow_labelled(group, SHADOW_BAND_TWO) is not None
            and _shadow_labelled(group, SHADOW_STEP_HIGH) is not None)


def _scene_lit(scene):
    """the colour the lit half of the terminator is multiplied by (white = untouched)."""
    colour = getattr(scene, "mmt_shadow_lit", None)
    if colour is None or len(colour) < 3:
        return SHADOW_DEFAULT_LIT
    return (colour[0], colour[1], colour[2], 1.0)


def shadow_color_changed(scene, context=None):
    tint = _scene_tint(scene)
    skin = _skin_tint(tint)
    lit = _scene_lit(scene)
    mid = _scene_mid(scene)
    for group in bpy.data.node_groups:
        if getattr(group, "bl_idname", "") != "ShaderNodeTree":
            continue
        skin_mix = _shadow_labelled(group, SHADOW_SKIN_MIX)
        if skin_mix is not None:
            colours = _color_inputs(skin_mix)
            if len(colours) > 1:
                colours[0].default_value = tint
                colours[1].default_value = skin
        one = _shadow_labelled(group, SHADOW_BAND_ONE)
        two = _shadow_labelled(group, SHADOW_BAND_TWO)
        if one is not None:
            colours = _color_inputs(one)
            if len(colours) > 1:
                colours[0].default_value = tint
                colours[1].default_value = mid
        if two is not None:
            colours = _color_inputs(two)
            if len(colours) > 1:
                colours[1].default_value = lit
        middle = _shadow_labelled(group, SHADOW_MID)
        if middle is not None:
            colours = _color_inputs(middle)
            if len(colours) > 1:
                colours[0].default_value = tint
                colours[1].default_value = lit
    push_glow_tint(scene)
    _sync_cycles_group(scene)


def _scene_threshold(scene):
    value = getattr(scene, "mmt_shadow_threshold", None)
    if value is None:
        return SHADOW_THRESHOLD
    return max(0.0, min(1.0, float(value)))


def _scene_softness(scene):
    value = getattr(scene, "mmt_shadow_softness", None)
    if value is None:
        return SHADOW_SOFTNESS
    return max(0.0, min(float(value), 1.0))


def _write_step(scene, group):
    half = max(0.0005, _scene_softness(scene) * SHADOW_SOFTNESS_SCALE)
    value = _scene_threshold(scene)
    done = False
    for label, offset in ((SHADOW_STEP, 0.0),
                          (SHADOW_STEP_HIGH, SHADOW_BAND_GAP),
                          ("Shadow Toon Multi L2 Step", 0.0),
                          ("Shadow Toon Multi L3 Step", 0.0),
                          ("Cycles Multi L2 Step", 0.0),
                          ("Cycles Multi L3 Step", 0.0)):
        node = _shadow_labelled(group, label)
        if node is None or node.bl_idname != "ShaderNodeMapRange":
            continue
        node.inputs[1].default_value = value + offset - half
        node.inputs[2].default_value = value + offset + half
        done = True
    for gap_label in ("Band Low Gap", "Band High Gap"):
        node = _shadow_labelled(group, gap_label)
        if node is not None and node.bl_idname == "ShaderNodeMath" and len(node.inputs) > 1:
            node.inputs[1].default_value = SHADOW_BAND_GAP
            done = True
    sdf_shift = value - SHADOW_THRESHOLD
    for shift_label in (FACE_SDF_PREFIX + " Threshold Shift",
                        "Shadow Toon Multi L2 SDF Shift",
                        "Shadow Toon Multi L3 SDF Shift",
                        "Cycles Multi L2 SDF Shift",
                        "Cycles Multi L3 SDF Shift"):
        node = _shadow_labelled(group, shift_label)
        if node is not None and node.bl_idname == "ShaderNodeMath" and len(node.inputs) > 1:
            if not node.inputs[1].is_linked:
                node.inputs[1].default_value = sdf_shift
                done = True
    # Sync modular MMT_Sub_FaceSDF & MMT_Sub_MultiLight instance sockets
    sub_trees = [group]
    if group.name == SHADING_GROUP:
        toon_sub = bpy.data.node_groups.get(SUB_TOON_SHADOW)
        if toon_sub is not None:
            sub_trees.append(toon_sub)
    for st in sub_trees:
        for node in st.nodes:
            if node.bl_idname != "ShaderNodeGroup" or node.node_tree is None:
                continue
            tname = node.node_tree.name
            if tname == SUB_FACE_SDF:
                if "Threshold Shift" in node.inputs and not node.inputs["Threshold Shift"].is_linked:
                    node.inputs["Threshold Shift"].default_value = sdf_shift
                    done = True
            elif tname == SUB_MULTI_LIGHT:
                for sname, sval in (("Threshold Low", value - half),
                                    ("Threshold High", value + half),
                                    ("SDF Shift", sdf_shift)):
                    if sname in node.inputs and not node.inputs[sname].is_linked:
                        node.inputs[sname].default_value = sval
                        done = True
    return done


def shadow_threshold_changed(scene, context=None):
    for group in bpy.data.node_groups:
        if getattr(group, "bl_idname", "") != "ShaderNodeTree":
            continue
        _write_step(scene, group)
        _sync_sdf_edge(group, scene)
    if scene is not None:
        # T9: under Cycles the ramp lives in the toon group's Band Low/High
        # ports, so the same knob must push them too; otherwise the slider is
        # dead on the Cycles side and the two engines' bands drift apart.
        _sync_cycles_group(scene)


def shadow_softness_changed(scene, context=None):
    shadow_threshold_changed(scene, context)


def shadow_face_changed(scene, context=None):
    apply_face_mask(scene)
    if context is not None and getattr(context, "view_layer", None) is not None:
        context.view_layer.update()


def _set_shadow_maps(scene, enable):
    """the toon shadow comes from N.L, not from EEVEE shadow maps: switching the maps off
    is what removes the acne and the staircase edge (both are artefacts of the map).
    raytracing is deliberately left alone: forcing it on made the viewport crawl."""
    eevee = getattr(scene, "eevee", None)
    if eevee is None or not hasattr(eevee, "use_shadows"):
        return False
    eevee.use_shadows = not bool(enable)
    return True


def _sync_cycles_group(scene):
    """keep the Cycles toon band in step with the shadow colours and threshold"""
    try:
        from . import mmt_cycles
        if mmt_cycles.uses_cycles(scene):
            mmt_cycles.sync_scene(scene)
    except Exception as error:
        print("[MikuMikuToon] cycles toon sync skipped: %s" % (error,))


def _cycles_toon_here(scene):
    """T9: True when the Cycles toon group is the thing on screen."""
    try:
        from . import mmt_cycles
    except Exception:
        return False
    engine = str(getattr(getattr(scene, "render", None), "engine", ""))
    return (engine.startswith("CYCLES")
            and bool(getattr(scene, "mmt_cycles_toon", False))
            and mmt_cycles.uses_cycles(scene))


def _shadow_trees():
    """every node tree that can carry a toon shadow chain.

    The chain lives in the toon *group* under Cycles and directly in the
    *material* tree under EEVEE, so both have to be visited or an old EEVEE
    material would keep the 4.3.1 threshold for ever.
    """
    seen = set()
    trees = []
    for group in list(bpy.data.node_groups) + [getattr(material, "node_tree", None)
                                               for material in bpy.data.materials]:
        if group is None or getattr(group, "bl_idname", "") != "ShaderNodeTree":
            continue
        pointer = group.as_pointer()
        if pointer in seen:
            continue
        seen.add(pointer)
        trees.append(group)
    return trees


def _sync_sdf_edge(group, scene=None):
    """Keep Face SDF transition synced with Shadow Softness (0 = hard cel edge)."""
    soft = _scene_softness(scene) if scene is not None else 0.0
    half = FACE_SDF_HALF + soft * FACE_SDF_SOFTNESS_SCALE
    sss_low = half * 0.25
    sss_high = half * 3.0
    for lbl, val in ((FACE_SDF_PREFIX + " Low", half),
                     (FACE_SDF_PREFIX + " High", half),
                     (FACE_SDF_PREFIX + " SSS Low", sss_low),
                     (FACE_SDF_PREFIX + " SSS High", sss_high),
                     ("Shadow Toon Multi L2 SDF Low", half),
                     ("Shadow Toon Multi L2 SDF High", half),
                     ("Shadow Toon Multi L3 SDF Low", half),
                     ("Shadow Toon Multi L3 SDF High", half),
                     ("Cycles Multi L2 SDF Low", half),
                     ("Cycles Multi L2 SDF High", half),
                     ("Cycles Multi L3 SDF Low", half),
                     ("Cycles Multi L3 SDF High", half),
                     ("Face SDF Elev Over", 0.78),
                     ("Face SDF Elev Bias", 0.65),
                     ("Shadow Toon Multi L2 SDF ZOver", 0.78),
                     ("Shadow Toon Multi L2 SDF ZBias", 0.65),
                     ("Shadow Toon Multi L3 SDF ZOver", 0.78),
                     ("Shadow Toon Multi L3 SDF ZBias", 0.65),
                     ("Cycles Multi L2 SDF ZOver", 0.78),
                     ("Cycles Multi L2 SDF ZBias", 0.65),
                     ("Cycles Multi L3 SDF ZOver", 0.78),
                     ("Cycles Multi L3 SDF ZBias", 0.65)):
        node = _shadow_labelled(group, lbl)
        if node is not None and len(node.inputs) > 1 and not node.inputs[1].is_linked:
            try:
                node.inputs[1].default_value = float(val)
            except Exception:
                pass
    # Sync modular MMT_Sub_FaceSDF & MMT_Sub_MultiLight instance sockets
    sub_trees = [group]
    if group.name == SHADING_GROUP:
        toon_sub = bpy.data.node_groups.get(SUB_TOON_SHADOW)
        if toon_sub is not None:
            sub_trees.append(toon_sub)
    for st in sub_trees:
        for node in st.nodes:
            if node.bl_idname != "ShaderNodeGroup" or node.node_tree is None:
                continue
            tname = node.node_tree.name
            if tname == SUB_FACE_SDF:
                for sname, sval in (("Edge Half", half),
                                    ("SSS Low", sss_low),
                                    ("SSS High", sss_high)):
                    if sname in node.inputs and not node.inputs[sname].is_linked:
                        node.inputs[sname].default_value = float(sval)
            elif tname == SUB_MULTI_LIGHT:
                if "SDF Half" in node.inputs and not node.inputs["SDF Half"].is_linked:
                    node.inputs["SDF Half"].default_value = float(half)


def shadow_refresh(scene, context=None):
    _migrate_defaults(scene)
    """Rebuild (or strip) the shadow chain so old ramp chains cannot survive a file load."""
    if scene is None:
        return False
    enable = bool(getattr(scene, "mmt_shadow_toon", False))
    if _cycles_toon_here(scene):
        # T9: under Cycles the band chain lives in the toon group, so a switch
        # only has to push the port, never touch the EEVEE chains.
        _write_light(scene)
        _sync_cycles_group(scene)
        return False
    if enable and not str(scene.render.engine).startswith("BLENDER_EEVEE"):
        return False
    _set_shadow_maps(scene, enable)
    changed = False
    main_group = bpy.data.node_groups.get(SHADING_GROUP)
    if main_group is not None and len(main_group.nodes) and not is_modular_group(main_group):
        changed = upgrade_modular_group(main_group, scene) or changed
    for group in _shadow_trees():
        if _shadow_main(group) is None:
            continue
        if enable:
            _ensure_live_rim(group)
            step = _shadow_labelled(group, SHADOW_STEP)
            need_live = (_live_attr_supported()
                         and (_shadow_labelled(group, LIVE_SHADOW_MARKER) is None
                              or _shadow_labelled(group, LIVE_MULTI_MARKER) is None))
            legacy = (_shadow_labelled(group, SHADOW_LEGACY[0]) is not None
                      or step is None
                      or step.bl_idname != "ShaderNodeMapRange"
                      or _shadow_labelled(group, SHADOW_DOT) is None
                      or _shadow_labelled(group, SHADOW_LIGHT_UNIT) is None
                      or not _gradient_ready(group))
            if (legacy or need_live or _shadow_labelled(group, SHADOW_MULTIPLY) is None
                    or _shadow_labelled(group, SHADOW_SKIN_MIX) is None
                    or _shadow_labelled(group, "Fill Add") is not None
                    or _shadow_labelled(group, FACE_SDF_PREFIX + " Mask") is None
                    or _shadow_labelled(group, FACE_SDF_PREFIX + " Smooth Step") is None
                    or not _face_sdf_formula_ready(group)):
                # 4.3.2: never leave a group stripped.  Drop, then rebuild, but
                # if the rebuild raises or returns nothing, say so loudly instead
                # of silently shipping a material with no shadow at all -- that
                # failure used to be invisible until the next file load.
                dropped = False
                built = None
                try:
                    dropped = drop_shadow_chain(group)
                    built = build_shadow_chain(group, tint=_scene_tint(scene))
                except Exception:
                    import traceback
                    traceback.print_exc()
                    built = None
                if not built:
                    print("[mmt] shadow chain rebuild failed on %r; ports kept"
                          % getattr(group, "name", "?"))
                changed = bool(built) or bool(dropped) or changed
            _write_step(scene, group)
            _sync_sdf_edge(group, scene)
        else:
            changed = drop_shadow_chain(group) or changed
    _write_sss(scene)
    _write_light(scene)
    apply_face_mask(scene)
    push_glow_tint(scene)
    _sync_cycles_group(scene)
    return changed


@getattr(bpy.app.handlers, "persistent", lambda function: function)
def shadow_load_post(*args):
    try:
        scene = bpy.context.scene
    except Exception:
        return
    shadow_refresh(scene)


def shadow_toon_changed(scene, context=None):
    _migrate_defaults(scene)
    enable = bool(getattr(scene, "mmt_shadow_toon", False))
    if _cycles_toon_here(scene):
        # T9: the Cycles switch is a port, not a chain rebuild.
        _sync_cycles_group(scene)
        _write_light(scene)
        if context is not None and getattr(context, "view_layer", None) is not None:
            context.view_layer.update()
        return
    if enable and not str(scene.render.engine).startswith("BLENDER_EEVEE"):
        scene.mmt_shadow_toon = False
        return
    _set_shadow_maps(scene, enable)
    for group in _shadow_trees():
        if _shadow_main(group) is None:
            continue
        if enable:
            _ensure_live_rim(group)
            step = _shadow_labelled(group, SHADOW_STEP)
            need_live = (_live_attr_supported()
                         and (_shadow_labelled(group, LIVE_SHADOW_MARKER) is None
                              or _shadow_labelled(group, LIVE_MULTI_MARKER) is None))
            stale = (step is not None and step.bl_idname != "ShaderNodeMapRange") \
                or _shadow_labelled(group, SHADOW_DOT) is None \
                or _shadow_labelled(group, SHADOW_LIGHT_UNIT) is None \
                or not _gradient_ready(group) \
                or need_live
            if stale:
                drop_shadow_chain(group)
            if (stale or not _shadow_labelled(group, SHADOW_MULTIPLY)
                    or _shadow_labelled(group, SHADOW_SKIN_MIX) is None
                    or _shadow_labelled(group, "Fill Add") is not None
                    or _shadow_labelled(group, FACE_SDF_PREFIX + " Mask") is None
                    or _shadow_labelled(group, FACE_SDF_PREFIX + " Smooth Step") is None
                    or not _face_sdf_formula_ready(group)):
                if (_shadow_labelled(group, SHADOW_SKIN_MIX) is None
                        or _shadow_labelled(group, "Fill Add") is not None
                        or _shadow_labelled(group, FACE_SDF_PREFIX + " Mask") is None
                        or _shadow_labelled(group, FACE_SDF_PREFIX + " Smooth Step") is None
                        or not _face_sdf_formula_ready(group)):
                    # drop legacy fill or pre-SDF nodes once before rebuilding
                    drop_shadow_chain(group)
                build_shadow_chain(group, tint=_scene_tint(scene))
        else:
            drop_shadow_chain(group)
    _write_sss(scene)
    _write_light(scene)
    apply_face_mask(scene)
    push_glow_tint(scene)
    if context is not None and getattr(context, "view_layer", None) is not None:
        context.view_layer.update()
