import re

import bpy
from bpy.props import StringProperty

from . import mmt_compat
from . import mmt_util

TAG = "[MikuMikuToon]"


TRANSPARENT_SOCKETS = ("Transp", "\u900f\u660e", "\u900f\u904e", "Transparent")


BASE_NAMES = {
    "face_mat": ("颜", "顏", "顔", "脸", "臉", "面", "面1", "面2", "face", "Face", "Face_"),
    "fohair_mat": ("前发", "前髪", "前髮", "刘海", "MI_Bangs", "HMI_Bangs"),
    "hair_mat": ("发", "发1", "金发", "毛", "髪", "髪1", "髮", "髮1", "头发",
                 "Hair", "Hair_Bangs"),
    "eye_mat": ("目", "眼睛", "眼", "瞳", "眼睛eye", "EYE", "Eye", "eye", "Face_Eye"),
    "brow_mat": ("眉睫", "眉毛", "眉", "眉目", "Face_eyebrow", "Face_Eyebrow"),
    "lash_mat": ("睫毛", "睫眉", "睫", "Face_eyelash", "Face_Eyelash"),
}


EDGE_SOURCES = {
    "hair_edge_mat": "hair_mat",
    "fohair_edge_mat": "fohair_mat",
}

SUFFIXES = ("", ".001", ".002", ".003")

SLOT_ORDER = ("face_mat", "hair_mat", "fohair_mat", "eye_mat", "brow_mat",
              "lash_mat", "hair_edge_mat", "fohair_edge_mat")

SLOT_LABELS = {
    "face_mat": "Face Material",
    "hair_mat": "Hair Material",
    "fohair_mat": "Front Hair Material",
    "eye_mat": "Eye Material",
    "brow_mat": "Eyebrow Material",
    "lash_mat": "Eyelash Material",
    "hair_edge_mat": "Hair Outline",
    "fohair_edge_mat": "Front Hair Outline",
}


BLEND_GROUPS = ("fohair_mat", "hair_mat", "hair_edge_mat", "fohair_edge_mat")


FUZZY_RULES = {
    "fohair_mat": ("前髪", "前发", "前髮", "刘海", "bangs", "fringe"),
    "hair_mat": ("髪", "发", "髮", "hair", "头毛", "毛"),
    "lash_mat": ("睫毛", "eyelash", "lash", "睫"),
    "brow_mat": ("眉毛", "eyebrow", "brow", "眉"),
    "eye_mat": ("eye", "iris", "pupil", "瞳", "目", "眼"),
    "face_mat": ("颜", "顏", "顔", "脸", "臉", "face", "面"),
}


FUZZY_BLOCK = {
    "eye_mat": ("影", "shadow", "high", "星", "cover", "mask", "under"),
}


def log(*parts):
    print(TAG, " ".join(str(part) for part in parts))


def _expand(names, prefix=""):
    return {"%s%s%s" % (prefix, name, suffix)
            for name in names for suffix in SUFFIXES}


def _build_tables():
    tables = {key: _expand(names) for key, names in BASE_NAMES.items()}
    for key, source in EDGE_SOURCES.items():
        tables[key] = _expand(BASE_NAMES[source], prefix="mmd_edge.")
    return tables


TABLES = _build_tables()


_LISTENERS = []


def add_listener(callback):
    if callback not in _LISTENERS:
        _LISTENERS.append(callback)


def _slot_changed(store, context):
    if context is None:
        return
    for callback in list(_LISTENERS):
        try:
            callback(context)
        except Exception as error:
            log("a material-name listener failed: %s" % error)


class MMTMaterialProperties(bpy.types.PropertyGroup):

    face_mat: StringProperty(name=SLOT_LABELS["face_mat"], update=_slot_changed)
    hair_mat: StringProperty(name=SLOT_LABELS["hair_mat"], update=_slot_changed)
    fohair_mat: StringProperty(name=SLOT_LABELS["fohair_mat"], update=_slot_changed)
    eye_mat: StringProperty(name=SLOT_LABELS["eye_mat"], update=_slot_changed)
    brow_mat: StringProperty(name=SLOT_LABELS["brow_mat"], update=_slot_changed)
    lash_mat: StringProperty(name=SLOT_LABELS["lash_mat"], update=_slot_changed)
    hair_edge_mat: StringProperty(name=SLOT_LABELS["hair_edge_mat"], update=_slot_changed)
    fohair_edge_mat: StringProperty(name=SLOT_LABELS["fohair_edge_mat"], update=_slot_changed)


def props(context):
    return getattr(context.scene, "mmt_material_props", None)


SUFFIX_PATTERNS = (r"\s+\(\d+\)$", r"\s+\uff08\d+\uff09$", r"\.\d{3}$")


def stem(name):
    """Drop the suffixes Blender adds to a duplicate name (``目`` -> ``目 (1)`` / ``目.001``)."""
    text = (name or "").strip()
    for _round in range(4):
        changed = False
        for pattern in SUFFIX_PATTERNS:
            trimmed = re.sub(pattern, "", text)
            if trimmed != text:
                text = trimmed.strip()
                changed = True
        if not changed:
            break
    return text


def material_of(name):
    exact = bpy.data.materials.get(name) if name else None
    if exact is not None or not name:
        return exact
    wanted = stem(name)
    if not wanted or _is_outline(name):
        return None
    exact_stem = None
    prefix_hit = None
    for material in bpy.data.materials:
        if _is_outline(material.name):
            continue
        current = stem(material.name)
        if current == wanted:
            exact_stem = material
            break
        if prefix_hit is None and current.startswith(wanted):
            prefix_hit = material
    return exact_stem if exact_stem is not None else prefix_hit


def target_meshes(context):
    seen, unique = set(), []
    for obj in mmt_util.target_objects(context):
        if obj.name in seen:
            continue
        seen.add(obj.name)
        unique.append(obj)
    return unique


def material_names(meshes):
    names = set()
    for obj in meshes:
        for slot in obj.material_slots:
            if slot.material is not None:
                names.add(slot.material.name)
    return names


def _normalised(name):
    text = re.sub("[\(\uff08]\\d+[\)\uff09]", "", name.lower())
    if text.startswith("mmd_edge.") or text.startswith("mmd_edge_"):
        text = text.split(".", 1)[-1]
    for token in ("_", "-", " ", ".", "+", "　"):
        text = text.replace(token, "")
    return text


def _is_outline(name):
    return name.lower().startswith("mmd_edge.") or name.lower().startswith("mmd_edge_")


def _fuzzy_find(names, key, taken=()):
    words = FUZZY_RULES.get(key, ())
    blocked = FUZZY_BLOCK.get(key, ())
    best = ""
    best_score = None
    for name in sorted(names):
        if name in taken or _is_outline(name):
            continue
        text = _normalised(name)
        for order, word in enumerate(words):
            if word.lower() not in text:
                continue
            if any(bad.lower() in text for bad in blocked):
                continue

            score = (order, 0 if text == word.lower() else 1, len(text), len(name))
            if best_score is None or score < best_score:
                best, best_score = name, score
            break
    return best


def match_materials(context, meshes=None):
    store = props(context)
    if store is None:
        return []
    meshes = target_meshes(context) if meshes is None else meshes
    names = material_names(meshes)
    changed = False
    taken = set()
    for key in SLOT_ORDER:
        table = TABLES.get(key, ())
        found = ""
        for name in sorted(names):
            if name in table:
                found = name
                break
        if not found and key in FUZZY_RULES:
            found = _fuzzy_find(names, key, taken)
        if not found:

            source = key.replace("_edge_mat", "_mat")
            if key.endswith("_edge_mat") and getattr(store, source, ""):
                candidate = "mmd_edge." + getattr(store, source, "")
                if candidate in names:
                    found = candidate
        if found:
            taken.add(found)
        if getattr(store, key, "") != found:
            setattr(store, key, found)
            changed = True
    if changed:
        log("material names recognised:", [key for key in SLOT_ORDER if getattr(store, key, "")])
    return [key for key in SLOT_ORDER if getattr(store, key, "")]


def ensure_aov(layer, name, data_type):
    for item in layer.aovs:
        if item.name == name:
            if item.type == data_type:
                return item
            layer.aovs.remove(item)
            break
    item = layer.aovs.add()
    item.name = name
    item.type = data_type
    return item


def aov_spot(tree, row=0):
    output = next((node for node in tree.nodes
                   if node.bl_idname == "ShaderNodeOutputMaterial"), None)
    if output is not None:
        return (output.location.x, output.location.y - 240.0 - 110.0 * row)
    others = [node for node in tree.nodes if node.bl_idname != "ShaderNodeOutputAOV"]
    if not others:
        return (120.0, -240.0 - 110.0 * row)
    right = max(node.location.x + node.width for node in others)
    return (right + 60.0, -240.0 - 110.0 * row)


def write_aov(mat, aov_name, colour=None, value=None, row=0):
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return None
    tree = mat.node_tree
    for node in list(tree.nodes):
        if node.bl_idname == "ShaderNodeOutputAOV" and node.aov_name == aov_name:
            tree.nodes.remove(node)
    node = tree.nodes.new("ShaderNodeOutputAOV")
    node.aov_name = aov_name
    node.name = "AOV_%s" % aov_name
    node.location = aov_spot(tree, row)
    if colour is not None and "Color" in node.inputs:
        node.inputs["Color"].default_value = colour
    if value is not None and "Value" in node.inputs:
        node.inputs["Value"].default_value = value
    return node


def transparency_socket(layers):
    for name in TRANSPARENT_SOCKETS:
        socket = mmt_compat.socket_out(layers, name)
        if socket is not None:
            return socket
    return None


class MIKUMIKUTOON_OT_material_match(bpy.types.Operator):

    bl_idname = "mikumikutoon.material_match"
    bl_label = "Re-detect Materials"
    bl_description = "guess the face / hair / eye / brow / lash materials by name on the selected model"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(target_meshes(context))

    def execute(self, context):
        found = match_materials(context)
        if not found:
            self.report({"WARNING"}, "no material recognised (the material names are not the usual MMD ones)")
            return {"CANCELLED"}
        self.report({"INFO"}, "recognised: %s" % ", ".join(found))
        return {"FINISHED"}


CLASSES = (MMTMaterialProperties, MIKUMIKUTOON_OT_material_match)

