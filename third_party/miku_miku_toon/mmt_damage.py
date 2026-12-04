import bpy

from . import mmt_compat
from . import mmt_integrity


DAMAGE_GROUP = "MikuMikuToon_Integrity_Damage"
DAMAGE_NODE = "mmt_integrity_damage"

SOCKET_IMAGE = "Image"
SOCKET_FACTOR = "Damage"


MODE = "ALL"


PIXEL_SIZE = 64
STEPS = 3
SATURATION = 0.12
VALUE = 0.45


BAD_STATES = (mmt_integrity.STATE_MODIFIED, mmt_integrity.STATE_UNVERIFIED)


def should_damage(report):
    return (report or {}).get("state") in BAD_STATES


def factor_for(state):
    return 1.0 if state in BAD_STATES else 0.0


def _knob(node, candidates, value, label):
    for name in candidates:
        if mmt_compat.set_value(node, name, value):
            return True
    print("[MikuMikuToon] damage node %s: could not set \"%s\" (tried %s); this layer may not work"
          % (node.bl_idname, label, "/".join(candidates)))
    return False


def damage_group():
    group = bpy.data.node_groups.get(DAMAGE_GROUP)
    if group is not None:
        return group

    group = bpy.data.node_groups.new(DAMAGE_GROUP, "CompositorNodeTree")
    mmt_compat.tree_socket(group, SOCKET_IMAGE, "INPUT", "NodeSocketColor")
    mmt_compat.tree_socket(group, SOCKET_FACTOR, "INPUT", "NodeSocketFloat")
    mmt_compat.tree_socket(group, SOCKET_IMAGE, "OUTPUT", "NodeSocketColor")

    source = group.nodes.new("NodeGroupInput")
    source.location = (-400, 0)
    sink = group.nodes.new("NodeGroupOutput")
    sink.location = (400, 0)


    pixelate = mmt_compat.new_node(group.nodes, "CompositorNodePixelate")
    pixelate.name = "mmt_damage_pixelate"
    pixelate.location = (-180, 120)
    _knob(pixelate, ("pixel_size", "Size", "size", "Size"), PIXEL_SIZE, "Mosaic Size")

    posterize = mmt_compat.new_node(group.nodes, "CompositorNodePosterize")
    posterize.name = "mmt_damage_posterize"
    posterize.location = (0, 120)
    _knob(posterize, ("levels", "Steps", "Level", "Steps"), STEPS, "Levels")

    hue = mmt_compat.new_node(group.nodes, "CompositorNodeHueSat")
    hue.name = "mmt_damage_hue"
    hue.location = (180, 120)
    _knob(hue, ("color_saturation", "Saturation", "Saturation"), SATURATION, "Saturation")
    _knob(hue, ("color_value", "Value", "Value"), VALUE, "Value")

    mix, slot_a, slot_b, mix_out = mmt_compat.mix_node(group, "MIX", 0.0)
    mix.name = "mmt_damage_mix"
    mix.location = (0, -120)

    image_in = source.outputs[SOCKET_IMAGE]
    factor_in = source.outputs[SOCKET_FACTOR]
    image_out = sink.inputs[SOCKET_IMAGE]


    group.links.new(image_in, slot_a)
    group.links.new(image_in, mmt_compat.socket_like(
        pixelate, ("Color", "Image", "Image"), "RGBA"))
    group.links.new(
        mmt_compat.socket_like(pixelate, ("Color", "Image", "Image"), "RGBA", False),
        mmt_compat.socket_like(posterize, ("Image", "Image"), "RGBA"))
    group.links.new(
        mmt_compat.socket_like(posterize, ("Image", "Image"), "RGBA", False),
        mmt_compat.socket_like(hue, ("Image", "Image"), "RGBA"))
    group.links.new(
        mmt_compat.socket_like(hue, ("Image", "Image"), "RGBA", False), slot_b)
    group.links.new(mix_out, image_out)

    factor = mmt_compat.factor_socket(mix)
    if factor is None:
        print("[MikuMikuToon] damage node group: the mix node has no factor socket, so the damage stays fully applied (it is only wired up when the check fails anyway)")
    else:
        group.links.new(factor_in, factor)
    return group


def find_node(scene):
    tree = mmt_compat.existing_tree(scene)
    if tree is None:
        return None
    return next((node for node in tree.nodes if node.name == DAMAGE_NODE), None)


def set_factor(scene, factor):
    node = find_node(scene)
    if node is None:
        return factor <= 0.0
    socket = mmt_compat.socket_like(node, (SOCKET_FACTOR, "Factor", "Fac"), "VALUE")
    if socket is None:
        print("[MikuMikuToon] the damage group node has no \"%s\" input, cannot adjust it" % SOCKET_FACTOR)
        return False


    if getattr(socket, "type", "") not in ("VALUE", "INT"):
        print("[MikuMikuToon] the damage strength socket is of type %s, cannot write a number" % getattr(socket, "type", "?"))
        return False
    try:

        if float(socket.default_value) != float(factor):
            socket.default_value = float(factor)
        return True
    except Exception as error:
        print("[MikuMikuToon] setting the damage strength failed: %s" % error)
        return False


def _attach(scene, tree):
    sink = mmt_compat.find_sink(tree)
    target = mmt_compat.sink_input(sink) if sink is not None else None
    if target is None:
        return None, "the compositor has no output socket"

    node = find_node(scene)
    if node is None:
        node = tree.nodes.new("CompositorNodeGroup")
        node.name = DAMAGE_NODE
        node.label = "MikuMikuToon integrity damage"
        node.location = (200, -300)
    if getattr(node, "node_tree", None) is None:
        node.node_tree = damage_group()

    image_in = mmt_compat.socket_like(node, (SOCKET_IMAGE, "Image"), "RGBA")
    image_out = mmt_compat.socket_like(node, (SOCKET_IMAGE, "Image"), "RGBA", False)
    if image_in is None or image_out is None:
        return None, "the group node has no image socket"


    if any(link.from_socket == image_out for link in target.links):
        return node, None


    upstream = None
    if target.is_linked:
        upstream = mmt_compat.resolve_reroutes(target.links[0].from_socket)
    if upstream is None:
        upstream, _layers = mmt_compat.find_source(tree, sink)

    for link in list(target.links):
        tree.links.remove(link)
    if upstream is not None:
        tree.links.new(upstream, image_in)
    tree.links.new(image_out, target)
    return node, None


def enforce(scene, report):
    if not should_damage(report):
        state = (report or {}).get("state")
        if find_node(scene) is None:
            return "not damaged (%s)" % state
        if remove(scene):
            return "not damaged (%s); the previous damage node was removed and the wiring restored" % state
        return "not damaged (%s), but removing the damage node failed (see the error above)" % state

    group = damage_group()
    if group is None:
        return "damage failed: the node group could not be built"
    try:
        tree, api = mmt_compat.scene_tree(scene)
    except Exception as error:
        return "damage failed: cannot get the compositor tree (%s)" % error
    if tree is None:
        return "damage failed: cannot get the compositor tree"

    node, problem = _attach(scene, tree)
    if problem:
        return "damage failed: %s" % problem
    set_factor(scene, 1.0)
    return "the rendered image was damaged (%s, compositor %s)" % ((report or {}).get("state"), api)


def force(scene, reason=""):
    """Damage the next render regardless of the integrity report.

    Used by the version gate: an outdated build still renders, but the picture
    comes out damaged instead of clean, exactly like a broken package does.
    """
    if scene is None:
        return "damage skipped: no scene"
    group = damage_group()
    if group is None:
        return "damage failed: the node group could not be built"
    try:
        tree, api = mmt_compat.scene_tree(scene)
    except Exception as error:
        return "damage failed: cannot get the compositor tree (%s)" % error
    if tree is None:
        return "damage failed: cannot get the compositor tree"
    node, problem = _attach(scene, tree)
    if problem:
        return "damage failed: %s" % problem
    set_factor(scene, 1.0)
    return "the rendered image was damaged (%s)" % (reason or "forced")


def remove(scene):
    tree = mmt_compat.existing_tree(scene)
    if tree is None:
        return False
    node = find_node(scene)
    if node is None:
        return False
    upstream = None
    for link in tree.links:
        if link.to_node == node:
            upstream = link.from_socket
            break
    try:
        tree.nodes.remove(node)
    except Exception as error:
        print("[MikuMikuToon] removing the damage node failed: %s" % error)
        return False
    if upstream is None:
        return True
    sink = mmt_compat.find_sink(tree)
    target = mmt_compat.sink_input(sink) if sink is not None else None
    if target is None:
        return True
    try:
        for link in list(target.links):
            tree.links.remove(link)
        tree.links.new(upstream, target)
    except Exception as error:
        print("[MikuMikuToon] restoring the wiring failed: %s" % error)
    return True

