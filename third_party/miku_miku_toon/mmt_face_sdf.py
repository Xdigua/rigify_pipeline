"""Face SDF - nine art-drawn lit masks rasterised into an exact 2D distance field.

The anime face terminator is not a lighting computation, it is a drawing: an
artist paints, for a handful of light angles, where the face is still lit.  This
module does the same thing analytically and turns the drawing into a texture the
shader can read with two texture fetches.

Pipeline (all pure NumPy, no render engine, no bake operator):

1. **canonical face frame.**  ``front`` comes from
   ``mmt_face_normal.front_of`` (the eye material when there is one);
   ``right = right_of(front)`` is the character's own right hand and ``up =
   normalize(cross(front, right))``.  Every face vertex is mapped to
   ``u`` in ``[-1, +1]`` (``0`` on the symmetry midline, normalised by the face
   half width, ``+u`` = character's right) and ``v`` in ``[-1, +1]`` (eye line
   ``+0.20``, chin bottom ``-1.00``, forehead top ``+1.00``).  The depth of the
   vertices along ``front`` is kept as a helper ``d``: the nose bridge columns
   (``|u| < 0.14``, ``-0.35 < v < 0.20``) are compared with the cheeks and the
   extra height is used to place and scale the nose shadow.
2. **nine lit masks** ``M_0 .. M_8`` on a ``256 x 256`` canonical front grid, one
   per light angle ``0, 22.5, ... 180`` degrees with the light coming from
   ``+u``.  Each mask is built from a parametric terminator profile
   ``u >= b_k(v)`` (control points interpolated per scanline, so the boundary is
   never a straight vertical line), a triangular nose shadow whose apex is the
   nose tip, and, for the third and fourth frame, a lit cheek island inside the
   shadow.  A soft gaussian plus a 0.5 threshold keeps the curves continuous;
   the frames are then intersected cumulatively so ``M_{k+1} <= M_k`` holds by
   construction (the nesting is the prerequisite for the distance interpolation
   below and is asserted).
3. **exact signed distance.**  Felzenszwalb-Huttenlocher 1D parabola transform
   (two 1D passes, per-row vectors, pure NumPy) gives the exact Euclidean
   distance of every pixel to the nearest pixel of the other class;
   ``SDF_k = dist(outside) - dist(inside)`` is positive inside ``M_k``.
4. **interpolation into one monotone threshold map.**  A pixel that is lit at
   frame ``k`` and dark at frame ``k + 1`` gets
   ``t = SDF_k / (SDF_k - SDF_{k+1})`` (0 on the ``M_k`` boundary, 1 on the
   ``M_{k+1}`` one) and ``T = (k + t) / 8``; a pixel that is lit at all nine
   angles is ``1.0``, one that is dark at all of them is ``0.0``.  ``T`` is the
   light direction angle in units of pi: ``T = 0`` means the light is dead ahead,
   ``T = 0.5`` the side, ``T = 1`` behind.  ``T`` is then made exactly
   antisymmetric (``T(u) + T(-u) == 1``) so that the two halves of the map are
   complementary; ``T_G(u, v) = T_R(-u, v)`` is a strict horizontal mirror.
5. **reprojection.**  The canonical ``(u, v)`` of every face triangle corner is
   rasterised through the model's own active UV into a ``512 x 512`` square
   (barycentric, ``uv % 1``), ``T_R`` and ``T_G`` are bilinearly sampled there,
   the colour is grown 4 px past the island, and the result is
   ``mmt_face_sdf_<object>``: RGBA, ``Non-Color``, packed.  The model's UVs are
   never touched.

An official ``_FaceLightmap`` (a Genshin-style model with the second UV set) can
be bound instead of baking: ``mmt_face_sdf_image`` on the object or the scene,
see ``external_image``.  A bake is then skipped and the external image is wired
in as it is.

Every node / socket touch goes through ``mmt_compat``; there is no timer, no
handler and no render engine branch anywhere in this module.
"""

import math
import time

import bpy
from mathutils import Vector

from . import mmt_compat
from . import mmt_detail
from . import mmt_face_normal
from . import mmt_layout

try:  # numpy ships with Blender, but never let a missing one break the addon
    import numpy as _np
except Exception:  # pragma: no cover - Blender always ships numpy
    _np = None


# ------------------------------------------------------------------ constants
ANGLES = 9                          # 0, 22.5, ... 180 degrees, light from +u
STEPS = ANGLES - 1                  # bands between the frames; T runs k/8 .. 8/8
GRID = 384                          # the art masks are drawn on this square
SDF_SIZE = 1024                     # the reprojected float32 RGBA map
SMOOTH_SIGMA = 1.2                  # gaussian on each mask before the 0.5 cut
EDGE_PIXELS = 2.0                   # width of the lit-ness ramp of one frame
FIELD_SIGMA = 2.0                   # gaussian on T: melts the last pixel steps
V_EYE = 0.20                        # v of the eye line
V_CHIN = -1.0                       # v of the chin bottom
V_TOP = 1.0                         # v of the forehead top
NOSE_HALF_U = 0.14                  # the nose bridge columns, |u| < this
NOSE_V = (-0.35, 0.20)              # the nose bridge rows, in v
IMG_PREFIX = "mmt_face_sdf_"
NODE_PREFIX = "mmt_face_sdf"
PORT = "Face SDF"
FLAG_PORT = "Use Face SDF"
FLAG_PREV = "mmt_face_sdf_flag_prev"
FLAG_OURS = "mmt_face_sdf_flag"
EXT_IMAGE = "mmt_face_sdf_image"
EPS = 1e-9
SEAM_EPS = 1e-6                     # a UV on 1.0 is kept just inside the island
_FAR = 1.0e6                        # EDT stand-in for "no feature in this row"
_DIST_CAP = 1.0e3                   # clamp: a far pixel must not poison the ratio

#: diagnostics of the last bake: pixels the nesting cut removed
LAST_TRIM = 0

_NOTES = set()


def _note_once(key, text):
    """Print a reason once per key: a scene with many faces must not spam."""
    if key in _NOTES:
        return
    _NOTES.add(key)
    print("[MikuMikuToon] face SDF: %s" % text)


# ------------------------------------------------------------------ direction
def _unit(value):
    array = _np.asarray(value, dtype=_np.float64).reshape(-1)
    length = float(_np.sqrt((array * array).sum()))
    if not math.isfinite(length) or length < 1e-9:
        return None
    return array / length


def right_of(front):
    """The character's own right hand for the direction *front* the face looks in.

    ``front`` is levelled first (models are Z up), then
    ``right = normalize(cross((0, 0, 1), front))`` - the convention the shading
    group's ``Head Right`` socket uses.  For the MMD rest pose
    (``front = (0, -1, 0)``) that is ``(1, 0, 0)``: lighting from ``+right``
    lights the character's right cheek and leaves the left one in shadow.
    """
    level = _np.asarray(front, dtype=_np.float64).reshape(-1).copy()
    if level.size < 3:
        level = _np.array(mmt_face_normal.FRONT_FALLBACK, dtype=_np.float64)
    level[2] = 0.0
    ahead = _unit(level)
    if ahead is None:
        ahead = _unit(mmt_face_normal.FRONT_FALLBACK)
    side = _unit(_np.cross((0.0, 0.0, 1.0), ahead))
    if side is None:
        side = _unit((1.0, 0.0, 0.0))
    return side


# -------------------------------------------------------------------- scoping
def _as_object(item):
    if isinstance(item, str):
        return bpy.data.objects.get(item)
    return item


def _mesh(obj):
    data = getattr(obj, "data", None)
    if data is None:
        return None
    if getattr(data, "polygons", None) is None:
        return None
    if getattr(data, "uv_layers", None) is None:
        return None
    return data


def _mesh_objects(objects):
    picked = [obj for obj in (_as_object(item) for item in objects) if _mesh(obj) is not None]
    if picked:
        return picked
    if objects:
        return picked
    context = bpy.context
    try:
        from . import mmt_util
        picked = [obj for obj in mmt_util.target_objects(context) if _mesh(obj) is not None]
    except Exception:
        picked = []
    if picked:
        return picked
    return [obj for obj in bpy.data.objects if _mesh(obj) is not None]


_EXTRA_FACE_HINTS = ("face", "head", "skin_face", "顔", "颜", "脸", "臉")
_NON_FACE_HINTS = ("目", "瞳", "眉", "睫", "口", "舌", "齿", "歯", "髪", "发",
                   "hair", "eye", "lash", "brow", "mouth", "tooth", "teeth",
                   "tongue", "mmd_edge")


def _is_non_face_name(name):
    low = str(name or "").lower()
    if low.startswith("mmd_edge.") or low == "mmt_outline":
        return True
    return any(hint in low for hint in _NON_FACE_HINTS)


def _face_names(context, obj):
    names = set()
    try:
        names = set(mmt_face_normal.face_materials(context, [obj]))
    except Exception:
        from . import mmt_shading
        names = set(mmt_face_normal._material_names([obj], mmt_shading.FACE_SHADOW_HINTS))
    if names:
        return names
    mesh = _mesh(obj)
    if mesh is None:
        return names
    # Fallback for VRoid / Genshin / FBX / custom anime models whose face slot
    # uses English or mixed naming.
    for slot in getattr(obj, "material_slots", ()):
        mat = getattr(slot, "material", None)
        if mat is None or _is_non_face_name(mat.name):
            continue
        low = mat.name.lower()
        if any(hint in low for hint in _EXTRA_FACE_HINTS):
            names.add(mat.name)
    if names:
        return names
    # Last resort ONLY when the user explicitly selected this mesh: pick the
    # largest non-edge material so custom head meshes work in one click.
    selected = set(getattr(context, "selected_objects", None) or ()) if context is not None else set()
    if obj in selected and len(mesh.polygons):
        counts = {}
        mats = [getattr(slot, "material", None) for slot in getattr(obj, "material_slots", ())]
        slot_ids = _np.empty(len(mesh.polygons), dtype=_np.int32)
        mesh.polygons.foreach_get("material_index", slot_ids)
        for idx, count in zip(*_np.unique(slot_ids, return_counts=True)):
            i = int(idx)
            if 0 <= i < len(mats) and mats[i] is not None and not _is_non_face_name(mats[i].name):
                counts[mats[i].name] = int(count)
        if counts:
            names.add(max(counts, key=counts.get))
    return names


def _face_front(mesh, slots, face_points, eyes):
    """True outward facing direction of the face island in mesh space.

    Recessed eyeballs (e.g. MMD models where the eyeball sits behind the nose
    and front cheek mean) can invert ``eyes.mean() - face.mean()`` by 180 deg.
    Area-weighted face polygon normals point cleanly out of every open anime
    face mesh; closed test spheres whose normals sum near zero fall back to
    ``mmt_face_normal.front_of``.
    """
    if _np is not None and mesh is not None and slots and len(mesh.polygons):
        try:
            total = len(mesh.polygons)
            slot_ids = _np.empty(total, dtype=_np.int32)
            mesh.polygons.foreach_get("material_index", slot_ids)
            mask = _np.isin(slot_ids, list(slots))
            if bool(mask.any()):
                normals = _np.empty(total * 3, dtype=_np.float32)
                mesh.polygons.foreach_get("normal", normals)
                normals = normals.reshape(-1, 3)[mask]
                areas = _np.empty(total, dtype=_np.float32)
                mesh.polygons.foreach_get("area", areas)
                areas = areas[mask]
                area_sum = float(areas.sum())
                if area_sum > 1e-9:
                    avg = (normals * areas[:, None]).sum(axis=0)
                    horiz = _np.array((float(avg[0]), float(avg[1]), 0.0), dtype=_np.float64)
                    length = float(_np.linalg.norm(horiz))
                    if length > 0.15 * area_sum:
                        return (horiz / length).astype(_np.float32)
        except Exception:
            pass
    return mmt_face_normal.front_of(face_points, eyes)


def _eye_points(mesh, context, obj):
    """Positions of the eye polygons: they tell the face which way it looks."""
    try:
        names = set(mmt_face_normal.eye_materials(context, [obj]))
        slots = mmt_face_normal._slots(mesh, names)
        flags = mmt_face_normal._loop_flags(mesh, slots) if slots else None
        if flags is None or not bool(flags.any()):
            return None
        loop_verts = mmt_face_normal._loop_vertices(mesh)
        points = mmt_face_normal._vertex_points(mesh)
        return mmt_face_normal._subset(points, loop_verts, flags)
    except Exception:
        return None


_SCLERA_HINTS = ("白目", "白眼", "眼白", "sclera", "eyewhite", "eye_white", "eye white")


def _eye_socket_points(mesh, context, obj):
    """Positions of the full eye opening (iris + sclera / 白目).

    Using only the iris under-estimates the lower eyelid rim because the sclera
    sits below the iris; including sclera polygons ensures the under-eye cheek
    light island is anchored right below the visible lower eyelid, never tucked
    behind ``白目``.
    """
    try:
        names = set(mmt_face_normal.eye_materials(context, [obj]))
        for slot in getattr(obj, "material_slots", ()):
            mat = getattr(slot, "material", None)
            if mat is None:
                continue
            low = mat.name.lower()
            if any(h in low for h in _SCLERA_HINTS):
                names.add(mat.name)
        slots = mmt_face_normal._slots(mesh, names)
        flags = mmt_face_normal._loop_flags(mesh, slots) if slots else None
        if flags is None or not bool(flags.any()):
            return _eye_points(mesh, context, obj)
        loop_verts = mmt_face_normal._loop_vertices(mesh)
        points = mmt_face_normal._vertex_points(mesh)
        return mmt_face_normal._subset(points, loop_verts, flags)
    except Exception:
        return _eye_points(mesh, context, obj)


def _face_triangles(mesh, slots):
    """Loop index triples (fan triangulation) of the polygons that use *slots*."""
    total = len(mesh.polygons)
    if not total:
        return None
    starts = _np.empty(total, dtype=_np.int32)
    mesh.polygons.foreach_get("loop_start", starts)
    counts = _np.empty(total, dtype=_np.int32)
    mesh.polygons.foreach_get("loop_total", counts)
    mats = _np.empty(total, dtype=_np.int32)
    mesh.polygons.foreach_get("material_index", mats)
    triples = []
    for index in range(total):
        count = int(counts[index])
        if count < 3 or int(mats[index]) not in slots:
            continue
        start = int(starts[index])
        for corner in range(1, count - 1):
            triples.append((start, start + corner, start + corner + 1))
    if not triples:
        return None
    return _np.array(triples, dtype=_np.int32)


def _loop_data(mesh):
    """(vertex index per loop, uv per loop) of the active UV map."""
    count = len(mesh.loops)
    if not count:
        return None, None
    loop_verts = _np.empty(count, dtype=_np.int32)
    mesh.loops.foreach_get("vertex_index", loop_verts)
    layer = getattr(mesh.uv_layers, "active", None)
    if layer is None:
        return loop_verts, None
    flat = _np.empty(count * 2, dtype=_np.float32)
    layer.data.foreach_get("uv", flat)
    return loop_verts, flat.reshape(-1, 2)


# -------------------------------------------------------- canonical face frame
def _canonical(points, face_points, eyes, front=None):
    """Map every vertex to the canonical ``(u, v)`` face square.

    ``u = ((p - centre) . right) / half_width`` with ``u = 0`` on the symmetry
    midline (the eye midpoint when there is one), ``v`` piecewise linear in the
    face height so that the eye line is ``V_EYE``, the chin bottom ``V_CHIN`` and
    the forehead top ``V_TOP``.  Also returns the nose helper: the depth profile
    of the midline columns against the cheeks, which places the nose shadow.

    Returns ``{"uv": (n, 2), "front": (3,), "nose_v": float, "prominence": float,
    "depth": (n,), "eye_u": float, "aspect": float}``.
    """
    front = mmt_face_normal.front_of(face_points, eyes) if front is None else _np.asarray(front, dtype=_np.float32)
    side = right_of(front)
    up = _unit(_np.cross(front, side))
    if up is None:
        up = _np.array((0.0, 0.0, 1.0))
    centre = face_points.mean(axis=0)
    face_offset = face_points - centre
    heights = face_offset @ up
    h_top = float(heights.max())
    h_bot = float(heights.min())
    nose_v = 0.0
    prominence = 0.0
    eye_u = 0.40
    if eyes is not None and len(eyes):
        eye_arr = _np.asarray(eyes, dtype=_np.float64)
        eye_mid = eye_arr.mean(axis=0)
        centre = centre + side * float((eye_mid - centre) @ side)
        h_eye = float((eye_mid - centre) @ up)
    else:
        eye_arr = None
        h_eye = h_top - 0.32 * (h_top - h_bot)
    face_offset = face_points - centre
    heights = face_offset @ up
    half_width = float(_np.abs(face_offset @ side).max())
    if not math.isfinite(half_width) or half_width < 1e-6:
        half_width = 1.0
    if eye_arr is not None and len(eye_arr):
        eu = _np.abs(((eye_arr - centre) @ side) / half_width)
        med = float(_np.median(eu))
        if 0.15 <= med <= 0.78:
            eye_u = med
    span_up = max(h_top - h_eye, 1e-6)
    span_down = max(h_eye - h_bot, 1e-6)
    offset = points - centre
    u = (offset @ side) / half_width
    h = offset @ up
    v = _np.where(h >= h_eye,
                  V_EYE + (V_TOP - V_EYE) * (h - h_eye) / span_up,
                  V_EYE + (V_EYE - V_CHIN) * (h - h_eye) / span_down)
    # nose helper: measure strictly on *face_points* so bangs/hair/accessories
    # protruding in front of the forehead cannot pull nose_v upward.
    depth = offset @ front
    f_u = (face_offset @ side) / half_width
    f_v = _np.where(heights >= h_eye,
                    V_EYE + (V_TOP - V_EYE) * (heights - h_eye) / span_up,
                    V_EYE + (V_EYE - V_CHIN) * (heights - h_eye) / span_down)
    f_depth = face_offset @ front
    cheek = (_np.abs(f_u) > 0.30) & (_np.abs(f_u) < 0.80)
    reference = float(_np.median(f_depth[cheek])) if bool(cheek.any()) else float(_np.median(f_depth))
    bridge = (_np.abs(f_u) < NOSE_HALF_U) & (f_v > -0.42) & (f_v < V_EYE - 0.04)
    if int(bridge.sum()) >= 6:
        rows = f_v[bridge]
        bumps = f_depth[bridge] - reference
        bins = _np.linspace(-0.42, V_EYE - 0.04, 21)
        centres = 0.5 * (bins[:-1] + bins[1:])
        means = _np.array([float(bumps[(rows >= bins[i]) & (rows < bins[i + 1])].mean())
                           if bool(((rows >= bins[i]) & (rows < bins[i + 1])).any()) else -1e9
                           for i in range(len(centres))])
        valid = means > -1e8
        if bool(valid.any()):
            peak = int(_np.argmax(means))
            nose_v = float(min(0.05, max(-0.34, centres[peak])))
            prominence = max(0.0, float(means[peak] - _np.median(means[valid])) / max(half_width, 1e-6))
    eye_v_bot = 0.02
    if eye_arr is not None and len(eye_arr):
        eh = (eye_arr - centre) @ up
        ev = _np.where(eh >= h_eye,
                       V_EYE + (V_TOP - V_EYE) * (eh - h_eye) / span_up,
                       V_EYE + (V_EYE - V_CHIN) * (eh - h_eye) / span_down)
        eb = float(_np.percentile(ev, 8))
        if -0.14 <= eb <= 0.18:
            eye_v_bot = eb
    aspect = max(0.5, min(2.2, 0.5 * (h_top - h_bot) / half_width))
    return {"uv": _np.stack((u, v), axis=1), "front": front,
            "nose_v": nose_v, "prominence": prominence,
            "depth": (depth - reference) / half_width,
            "eye_u": eye_u, "eye_v_bot": eye_v_bot, "aspect": aspect}


# ----------------------------------------------------------------- art masks
def _blur(mask, sigma):
    try:
        return _np.asarray(mmt_detail._gauss(mask.astype(_np.float64), float(sigma)),
                           dtype=_np.float64)
    except Exception:
        return mask.astype(_np.float64)


def _upsample_grid(small, target):
    """Fast bilinear resample of a 2D array to ``(target, target)``."""
    h, w = small.shape
    if h == target and w == target:
        return small.astype(_np.float64, copy=False)
    gy = _np.linspace(0.0, h - 1, target, dtype=_np.float64)
    gx = _np.linspace(0.0, w - 1, target, dtype=_np.float64)
    y0 = _np.floor(gy).astype(_np.int64)
    x0 = _np.floor(gx).astype(_np.int64)
    y1 = _np.minimum(y0 + 1, h - 1)
    x1 = _np.minimum(x0 + 1, w - 1)
    fy = (gy - y0)[:, None]
    fx = (gx - x0)[None, :]
    top = small[y0[:, None], x0[None, :]] * (1.0 - fx) + small[y0[:, None], x1[None, :]] * fx
    bot = small[y1[:, None], x0[None, :]] * (1.0 - fx) + small[y1[:, None], x1[None, :]] * fx
    return top * (1.0 - fy) + bot * fy


def _face_silhouette(face_uv, axis):
    """Smooth horizontal half-width contour u_edge(v) measured from the 3D face."""
    bins = _np.linspace(-1.0, 1.0, 13, dtype=_np.float64)
    centres = 0.5 * (bins[:-1] + bins[1:])
    widths = _np.full(len(centres), 0.78, dtype=_np.float64)
    abs_u = _np.abs(face_uv[:, 0])
    fv = face_uv[:, 1]
    for i in range(len(centres)):
        band = (fv >= bins[i] - 0.06) & (fv <= bins[i + 1] + 0.06)
        if int(band.sum()) >= 4:
            widths[i] = float(_np.percentile(abs_u[band], 98))
    # Gentle 3-tap smooth so a stray ear/hair vertex cannot notch the contour.
    padded = _np.pad(widths, (1, 1), mode="edge")
    widths = 0.25 * padded[:-2] + 0.50 * padded[1:-1] + 0.25 * padded[2:]
    widths = _np.clip(widths, 0.28, 1.05)
    return _np.clip(_np.interp(axis, centres, widths), 0.28, 1.05)


def _poly_mask(u, v, pts):
    """Vectorised even-odd polygon rasteriser on 2D arrays ``u`` and ``v``."""
    inside = _np.zeros(u.shape, dtype=bool)
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        dy = y2 - y1
        if abs(dy) < 1e-12:
            continue
        cond = ((y1 > v) != (y2 > v)) & (u < (x2 - x1) * (v - y1) / dy + x1)
        inside ^= cond
    return inside


def character_field(tri_v, frame):
    """Exact 9-frame Genshin-grade piecewise-EDT anime SDF calibrated to THIS character.

    Anchors the sculpted anime terminator curves, diagonal nose-wing shadow
    channel, nose-bridge kink, and detached under-eye triangular cheek light
    island to the character's measured 3D face landmarks (silhouette contour
    ``u_edge(v)``, eye spacing ``eye_u``, eye bottom ``eye_v_bot``, real 3D
    nose-tip height ``nose_v``, and nose prominence), then interpolates across
    all 8 angular bands with exact 2D Felzenszwalb-Huttenlocher EDT.
    """
    if _np is None:
        return None
    work = 192
    ax = (_np.arange(work, dtype=_np.float64) + 0.5) * (2.0 / work) - 1.0
    u_raw = _np.broadcast_to(ax[None, :], (work, work))

    uv_all = frame["uv"]
    face_vidx = _np.unique(tri_v.ravel()) if tri_v is not None and len(tri_v) else _np.arange(len(uv_all))
    face_uv = uv_all[face_vidx]
    # Measure visible front-face half-width (exclude ears & back-of-head wrap
    # behind the jaw/side-bangs so cheek island & chin shadow land on the
    # visible front face instead of hiding behind the side hair).
    depth_all = frame.get("depth")
    if depth_all is not None and len(face_vidx) >= 16:
        f_depth = depth_all[face_vidx]
        front_keep = f_depth >= float(_np.percentile(f_depth, 24))
        vis_uv = face_uv[front_keep] if int(front_keep.sum()) >= 12 else face_uv
    else:
        vis_uv = face_uv
    u_edge = _face_silhouette(vis_uv, ax)[:, None]
    front_span = float(_np.percentile(_np.abs(vis_uv[:, 0]), 90)) if len(vis_uv) >= 12 else 0.76
    front_span = max(0.62, min(0.84, front_span))
    u_scale = _np.clip((0.48 + 0.52 * u_edge) * front_span, 0.42, 0.86)
    u = _np.clip(u_raw / u_scale, -1.50, 1.50)

    eye_u = float(max(0.28, min(0.56, frame.get("eye_u", 0.40)))) / max(front_span, 0.64)
    eye_u = float(max(0.36, min(0.64, eye_u)))
    nv = float(max(-0.34, min(0.02, frame.get("nose_v", -0.16))))
    eb = float(max(-0.10, min(0.18, frame.get("eye_v_bot", 0.02))))
    if eb <= nv + 0.08:
        eb = min(0.20, nv + 0.16)
    prom = float(max(0.0, min(0.45, frame.get("prominence", 0.14))))
    widen = float(max(0.94, min(1.12, 0.96 + 0.42 * prom)))

    # Map character vertical axis -> canonical landmark frame (nose=-0.16, eye_bot=+0.02).
    knots_in = _np.array([-1.0, max(-0.88, nv - 0.34), nv, eb, 0.45, 1.0], dtype=_np.float64)
    knots_ref = _np.array([-1.0, -0.50, -0.16, 0.02, 0.45, 1.0], dtype=_np.float64)
    vr_col = _np.interp(ax, knots_in, knots_ref)
    vr = _np.broadcast_to(vr_col[:, None], (work, work))

    # Authentic Genshin 9-frame SDF calibrated to the visible front face AND
    # aligned across the chin->neck seam:
    # - Because the neck cylinder has ~0.55x the face's physical radius and
    #   tilts slightly downward under the chin, locking the chin knots
    #   (sv=-1.0..-0.74) onto the projected neck terminator eliminates the jump
    #   where the neck darkened 20 deg ahead of the chin.
    # - The cheekbone light island sits cleanly on the visible open cheek below
    #   the eye (vr=-0.28, isl_u=-0.46 in front-face u, NOT tucked behind the
    #   side hair or buried in the lower eyelid), paired with a sculpted anime
    #   forehead sweep and sharp brow/nose-bridge kink.
    isl_u = -max(0.36, min(0.50, eye_u * 0.82))
    isl_v = -0.28

    sv = _np.array([-1.00, -0.74, -0.48, -0.26, -0.10,  0.06,  0.24,  0.56,  1.00])
    curves = {
        # k=1 (25 deg, T=0.14): slim outer rim; chin begins tracking neck cleanly
        1: _np.array([-0.82, -0.84, -0.88, -0.90, -0.88, -0.86, -0.88, -0.92, -0.96]),
        # k=2 (50 deg, T=0.28): chin (-0.42) meets neck shadow under chin; cheek bright
        2: _np.array([-0.42, -0.48, -0.56, -0.60, -0.56, -0.50, -0.58, -0.66, -0.72]),
        # k=3 (75 deg, T=0.42): chin (-0.20) meets neck; brow kinks in; cheek lobe bright
        3: _np.array([-0.20, -0.24, -0.30, -0.36, -0.24, -0.14, -0.26, -0.38, -0.46]),
        # k=4 (94 deg, T=0.52): iconic 90° Genshin S-curve + nose kink + detached cheek island
        4: _np.array([-0.02, -0.04, -0.06, -0.10,  0.00,  0.08, -0.06, -0.18, -0.26]),
        # k=5 (115 deg, T=0.64): chin (+0.26) tracks neck; cheek island shrinks to crisp diamond
        5: _np.array([ 0.26,  0.22,  0.16,  0.12,  0.16,  0.22,  0.12,  0.02, -0.04]),
        # k=6 (133 deg, T=0.74): sleek backlit crescent aligned with neck
        6: _np.array([ 0.52,  0.48,  0.42,  0.36,  0.36,  0.38,  0.34,  0.28,  0.24]),
        # k=7 (155 deg, T=0.86): crisp thin rim matching neck edge
        7: _np.array([ 0.78,  0.74,  0.68,  0.62,  0.60,  0.62,  0.60,  0.58,  0.56]),
    }

    def _cheek_island(su, sv_r, shift_u=0.0):
        du = (u - (isl_u + shift_u)) / max(0.02, su)
        dv = (vr - isl_v) / max(0.02, sv_r)
        dv_tilt = dv + 0.22 * du
        return (du * du + dv_tilt * dv_tilt) < 1.0

    def _nose_drop(left_ext, right_ext, top_ext, bot_ext, slant=0.22):
        v_lo = -0.18 - bot_ext
        v_hi = -0.18 + top_ext
        in_v = (vr >= v_lo) & (vr <= v_hi)
        t = _np.clip((vr - v_lo) / max(1e-6, v_hi - v_lo), 0.0, 1.0)
        env = _np.sin(t * _np.pi) ** 0.72
        u_right = right_ext - slant * 0.30 * t
        u_left = u_right - left_ext * widen * env - slant * t * 0.42
        return in_v & (u >= u_left) & (u <= u_right)

    masks = [_np.ones((work, work), dtype=bool)]
    for k in range(1, STEPS):
        b = _np.interp(vr_col, sv, curves[k])[:, None]
        lit = u >= b
        if k == 1:
            lit = lit & ~_nose_drop(0.11, 0.01, 0.07, 0.05, slant=0.10)
        elif k == 2:
            lit = lit & ~_nose_drop(0.16, 0.02, 0.12, 0.07, slant=0.18)
        elif k == 3:
            lit = lit & ~_nose_drop(0.24, 0.02, 0.19, 0.09, slant=0.28)
            lit = lit | _cheek_island(0.28, 0.135, shift_u=-0.02)
        elif k == 4:
            lit = lit & ~_nose_drop(0.26, 0.03, 0.22, 0.10, slant=0.30)
            lit = lit | _cheek_island(0.24, 0.115, shift_u=-0.03)
        elif k == 5:
            lit = lit | _cheek_island(0.15, 0.072, shift_u=-0.04)
        lit = _blur(lit, 1.35) >= 0.5
        lit = lit & masks[-1]
        masks.append(lit)
    masks.append(_np.zeros((work, work), dtype=bool))

    # Exact piecewise Euclidean SDF interpolation at Genshin's calibrated angle thresholds.
    frame_t = (0.00, 0.14, 0.28, 0.42, 0.52, 0.64, 0.74, 0.86, 1.00)
    d_in = [None] + [_edt_2d(~masks[k]) for k in range(1, STEPS)] + [None]
    d_out = [None] + [_edt_2d(masks[k]) for k in range(1, STEPS)] + [None]
    small = _np.zeros((work, work), dtype=_np.float64)
    b0 = masks[0] & ~masks[1]
    if bool(b0.any()):
        ed = _np.maximum(0.0, (u_raw + 1.0) * (work * 0.5))
        small[b0] = frame_t[0] + (ed[b0] / _np.maximum(ed[b0] + d_out[1][b0], 1e-6)) * (frame_t[1] - frame_t[0])
    for k in range(1, STEPS - 1):
        band = masks[k] & ~masks[k + 1]
        if bool(band.any()):
            dk = d_in[k][band]
            dk1 = d_out[k + 1][band]
            small[band] = frame_t[k] + (dk / _np.maximum(dk + dk1, 1e-6)) * (frame_t[k + 1] - frame_t[k])
    b7 = masks[STEPS - 1]
    if bool(b7.any()):
        ed = _np.maximum(0.0, (1.0 - u_raw) * (work * 0.5))
        small[b7] = frame_t[STEPS - 1] + (d_in[STEPS - 1][b7] / _np.maximum(d_in[STEPS - 1][b7] + ed[b7], 1e-6)) * (1.0 - frame_t[STEPS - 1])

    small = _blur(small, 1.1)
    field = _upsample_grid(small, GRID)
    return _np.clip(field, 0.01, 0.99)


# ------------------------------------------------------------ distance field
def _dt_1d(values):
    """Squared Euclidean 1D distance transform along the last axis (Felzenszwalb).

    ``min_q ((i - q)^2 + f[q])`` for every ``i`` in one pass, vectorised over the
    rows so the whole 2D transform costs two Python loops of ``GRID`` steps.
    """
    grid = _np.asarray(values, dtype=_np.float64)
    single = grid.ndim == 1
    if single:
        grid = grid[None, :]
    rows, length = grid.shape
    where = _np.arange(rows)
    sites = _np.zeros((rows, length), dtype=_np.int64)   # v: the site stack
    bounds = _np.empty((rows, length), dtype=_np.float64)  # z: the crossings
    bounds[:, 0] = -_np.inf
    bounds[:, 1:] = _np.inf
    stack = _np.zeros(rows, dtype=_np.int64)   # carried across q, per row
    squared = _np.arange(length, dtype=_np.float64) ** 2
    for q in range(1, length):
        column = grid[:, q] + squared[q]
        crossing = _np.zeros(rows, dtype=_np.float64)
        while True:
            top = sites[where, stack]
            crossing = (column - (grid[where, top] + squared[top])) \
                / (2.0 * q - 2.0 * top)
            lower = crossing <= bounds[where, stack]
            if not lower.any():
                break
            stack = _np.where(lower, _np.maximum(stack - 1, 0), stack)
        stack = stack + 1
        sites[where, stack] = q
        bounds[where, stack] = crossing
        bounds[where, _np.minimum(stack + 1, length - 1)] = _np.inf
    out = _np.empty((rows, length), dtype=_np.float64)
    winner = _np.zeros(rows, dtype=_np.int64)
    for q in range(length):
        while True:
            ahead = _np.minimum(winner + 1, length - 1)
            step = (winner < length - 1) & (bounds[where, ahead] <= q)
            if not step.any():
                break
            winner = _np.where(step, ahead, winner)
        centre = sites[where, winner]
        out[:, q] = (q - centre) ** 2 + grid[where, centre]
    return out[0] if single else out


def _edt_2d(mask):
    """Exact Euclidean distance (pixels) from every pixel to the nearest True one."""
    source = _np.where(mask, 0.0, _FAR)
    along_rows = _dt_1d(source)
    along_cols = _dt_1d(along_rows.T).T
    return _np.minimum(_np.sqrt(_np.maximum(along_cols, 0.0)), _DIST_CAP)


def signed_distance(mask):
    """``dist(outside) - dist(inside)``: positive inside *mask*, in pixels."""
    return _edt_2d(~mask) - _edt_2d(mask)


def threshold_field(masks):
    """The continuous ``T_R`` map out of the nine nested masks.

    The shader lights a pixel when ``acos(dot)/pi >= T``, so ``T`` is the light
    angle (0 = grazing, 1 = fully opposite) at which the terminator passes over
    it.  Between frame ``k`` and ``k + 1`` the exact crossing fraction is
    ``t_k = SDF_k / (SDF_k - SDF_{k+1})`` and the value is ``(k + t_k) / STEPS``
    inside ``[k / STEPS, (k + 1) / STEPS]``; that piecewise form puts a visible
    step wherever two neighbouring pixels fall into different bands (the frame
    boundaries of the drawn art are up to half the range apart), which is
    exactly the staircase the shader must not see.  Summing the *soft* lit-ness
    of every frame is the integral of the same interpolation - identical in the
    middle of a band, continuous at the band edges - so ``T`` is the mean of the
    eight ``clip(0.5 + 0.5 * SDF_k / EDGE_PIXELS)`` ramps, blurred just enough
    to melt the last pixel steps.  A pixel lit at every angle is 1, one dark at
    every angle is 0.  The result is made exactly antisymmetric -
    ``T(u) + T(-u) == 1`` - which is the property the shader relies on when the
    light crosses the midline, and it is monotone in ``u`` because every ramp is.
    """
    if _np is None or not masks:
        return None
    total = _np.zeros((GRID, GRID), dtype=_np.float64)
    for k in range(1, ANGLES):
        total += _np.clip(0.5 + 0.5 * signed_distance(masks[k]) / EDGE_PIXELS, 0.0, 1.0)
    field = total / float(STEPS)
    field = _np.asarray(_blur(field, FIELD_SIGMA), dtype=_np.float64)
    field = 0.5 * field + 0.5 * (1.0 - field[:, ::-1])
    return _np.clip(field, 0.0, 1.0)


# ------------------------------------------------------------------ rasterise
def _spread(mask, steps):
    """Grow a boolean mask by *steps* pixels (4-neighbour), no wrapping."""
    grown = mask.copy()
    for _round in range(max(0, int(steps))):
        wider = grown.copy()
        wider[1:, :] |= grown[:-1, :]
        wider[:-1, :] |= grown[1:, :]
        wider[:, 1:] |= grown[:, :-1]
        wider[:, :-1] |= grown[:, 1:]
        grown = wider
    return grown


def _wrap_uv(uv):
    """Wrap UVs to ``[0, 1)`` without tearing an island that ends exactly on 1.0."""
    values = _np.array(uv, dtype=_np.float64, copy=True)
    values[values >= 1.0 - SEAM_EPS] = 1.0 - SEAM_EPS
    return values % 1.0


def _sample(field, u, v):
    """Bilinear read of *field* at canonical ``(u, v)`` (``u``/``v`` any shape)."""
    last = GRID - 1
    gx = _np.clip((_np.asarray(u, dtype=_np.float64) + 1.0) * (0.5 * last), 0.0, last)
    gy = _np.clip((_np.asarray(v, dtype=_np.float64) + 1.0) * (0.5 * last), 0.0, last)
    x0 = _np.floor(gx).astype(_np.int64)
    y0 = _np.floor(gy).astype(_np.int64)
    x1 = _np.minimum(x0 + 1, last)
    y1 = _np.minimum(y0 + 1, last)
    fx = gx - x0
    fy = gy - y0
    lower = field[y0, x0] * (1.0 - fx) + field[y0, x1] * fx
    upper = field[y1, x0] * (1.0 - fx) + field[y1, x1] * fx
    return lower * (1.0 - fy) + upper * fy


def _reproject(uvs, canon, size, dilate=4):
    """Rasterise ``canon`` through *uvs* and sample T there.

    Returns ``(red, green, coverage, skipped)`` or None when no pixel is covered.
    The canonical coordinates are interpolated barycentrically over each UV
    triangle, so the map follows the model's own unwrap; ``green`` is the strict
    horizontal mirror of ``red`` (``T_G(u) = T_R(-u)``).
    """
    u_field = _np.zeros((size, size), dtype=_np.float64)
    v_field = _np.zeros((size, size), dtype=_np.float64)
    mask = _np.zeros((size, size), dtype=bool)
    skipped = 0
    slack = -1e-6                       # shared edges must not drop a pixel row
    for index in range(len(uvs)):
        triangle = uvs[index]
        if float(triangle.max()) >= 1.0 - SEAM_EPS:
            triangle = _np.where(triangle >= 1.0 - SEAM_EPS, 1.0 - SEAM_EPS, triangle)
        low = triangle.min(axis=0)
        high = triangle.max(axis=0)
        if float(high[0] - low[0]) > 0.5 or float(high[1] - low[1]) > 0.5:
            skipped += 1
            continue
        x0 = max(0, int(math.floor(float(low[0]) * size)) - 1)
        x1 = min(size - 1, int(math.floor(float(high[0]) * size)) + 1)
        y0 = max(0, int(math.floor(float(low[1]) * size)) - 1)
        y1 = min(size - 1, int(math.floor(float(high[1]) * size)) + 1)
        if x1 < x0 or y1 < y0:
            continue
        ax = float(triangle[0][0]) * size
        ay = float(triangle[0][1]) * size
        bx = float(triangle[1][0]) * size
        by = float(triangle[1][1]) * size
        cx = float(triangle[2][0]) * size
        cy = float(triangle[2][1]) * size
        area = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(area) < 1e-9:
            continue
        xs = _np.arange(x0, x1 + 1, dtype=_np.float64) + 0.5
        ys = _np.arange(y0, y1 + 1, dtype=_np.float64) + 0.5
        span_x = xs[None, :] - cx
        span_y = ys[:, None] - cy
        w0 = ((by - cy) * span_x + (cx - bx) * span_y) / area
        w1 = ((cy - ay) * span_x + (ax - cx) * span_y) / area
        w2 = 1.0 - w0 - w1
        inside = (w0 >= slack) & (w1 >= slack) & (w2 >= slack)
        if not bool(inside.any()):
            continue
        rows, cols = _np.nonzero(inside)
        b0 = w0[inside]
        b1 = w1[inside]
        b2 = w2[inside]
        corners = canon[index]
        u_field[y0:y1 + 1, x0:x1 + 1][rows, cols] = \
            b0 * corners[0][0] + b1 * corners[1][0] + b2 * corners[2][0]
        v_field[y0:y1 + 1, x0:x1 + 1][rows, cols] = \
            b0 * corners[0][1] + b1 * corners[1][1] + b2 * corners[2][1]
        mask[y0:y1 + 1, x0:x1 + 1][rows, cols] = True
    return u_field, v_field, mask, skipped


def _shade(uvs, canon, field, size, dilate):
    """``(red, green, coverage, skipped)`` of one face island, or None."""
    u_field, v_field, mask, skipped = _reproject(uvs, canon, size, dilate)
    if not bool(mask.any()):
        return None
    # Fill enclosed interior UV holes (e.g. cut-out eye sockets / mouth openings)
    # smoothly without ever expanding outside the face UV island's outer boundary.
    enclosed = (
        _np.maximum.accumulate(mask, axis=1)
        & _np.maximum.accumulate(mask[:, ::-1], axis=1)[:, ::-1]
        & _np.maximum.accumulate(mask, axis=0)
        & _np.maximum.accumulate(mask[::-1, :], axis=0)[::-1, :]
    )
    holes = enclosed & ~mask
    solid = mask
    if bool(holes.any()):
        uf = u_field.copy()
        vf = v_field.copy()
        known = mask.copy()
        for sigma in (4.0, 12.0, 24.0):
            rem = holes & ~known
            if not bool(rem.any()):
                break
            w = _blur(known.astype(_np.float64), sigma)
            hit = rem & (w > 1e-4)
            if bool(hit.any()):
                uf[hit] = _blur(uf * known, sigma)[hit] / w[hit]
                vf[hit] = _blur(vf * known, sigma)[hit] / w[hit]
                known = known | hit
        u_field = uf
        v_field = vf
        solid = mask | (holes & known)
    red_field = _sample(field, u_field, v_field)
    green_field = _sample(field[:, ::-1], u_field, v_field)
    smooth = max(1.5, size / 512.0 * 1.6)
    weight = _blur(solid, smooth)
    usable = weight > 1e-6
    red_map = _np.where(usable, _blur(red_field * solid, smooth) / _np.where(usable, weight, 1.0), 0.0)
    green_map = _np.where(usable, _blur(green_field * solid, smooth) / _np.where(usable, weight, 1.0), 0.0)
    keep = (_spread(solid, dilate) & usable) | solid
    red_map = _np.clip(_np.where(keep, red_map, 0.0), 0.0, 1.0)
    green_map = _np.clip(_np.where(keep, green_map, 0.0), 0.0, 1.0)
    return red_map, green_map, mask & usable, skipped


# ----------------------------------- 4-layer Catmull-Rom spline analytical SDF
_SPLINE_FIELD_RES = 320
_SPLINE_FIELD_CACHE = None

# Canonical vertical knots in Blender bottom-up [0, 1] UV space
# (chin=0.220, nose=0.444, eye_mid=0.532, forehead=0.70..0.93).
_MAIN_V_KNOTS = (
    0.18, 0.22, 0.26, 0.30, 0.34, 0.38, 0.42, 0.46, 0.50,
    0.54, 0.58, 0.63, 0.69, 0.75, 0.82, 0.89, 0.96,
)

# Layer A: 20 strictly-monotonic sculptural anime head terminator curves
# directly in canonical [0, 1] UV u(v); key = cosine-law threshold T_gi.
_MAIN_CURVE_TABLE = (
    (0.0000, (0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200, 0.0200)),
    (0.0109, (0.4200, 0.3791, 0.3087, 0.2510, 0.2031, 0.1621, 0.1386, 0.1190, 0.1093, 0.1034, 0.0966, 0.0829, 0.0878, 0.1259, 0.1709, 0.2239, 0.2850)),
    (0.0364, (0.4550, 0.4421, 0.3796, 0.3307, 0.2896, 0.2554, 0.2280, 0.2134, 0.1977, 0.1889, 0.1850, 0.1753, 0.1792, 0.1899, 0.2046, 0.2244, 0.2880)),
    (0.0760, (0.4780, 0.4723, 0.4153, 0.3735, 0.3369, 0.3078, 0.2838, 0.2715, 0.2598, 0.2492, 0.2437, 0.2363, 0.2295, 0.2265, 0.2222, 0.2249, 0.2910)),
    (0.1284, (0.4830, 0.4747, 0.4207, 0.3839, 0.3517, 0.3262, 0.3047, 0.2930, 0.2842, 0.2735, 0.2676, 0.2617, 0.2568, 0.2520, 0.2490, 0.2568, 0.3050)),
    (0.1786, (0.4900, 0.4815, 0.4277, 0.3954, 0.3671, 0.3466, 0.3270, 0.3153, 0.3114, 0.3045, 0.2997, 0.2977, 0.2967, 0.2948, 0.2938, 0.2957, 0.3350)),
    (0.2204, (0.4980, 0.4986, 0.4391, 0.4078, 0.3814, 0.3609, 0.3433, 0.3335, 0.3326, 0.3365, 0.3433, 0.3511, 0.3638, 0.3726, 0.3824, 0.3961, 0.4123)),
    (0.2653, (0.5000, 0.5001, 0.4816, 0.4708, 0.4610, 0.4894, 0.4980, 0.4940, 0.4560, 0.4180, 0.4434, 0.4434, 0.4386, 0.4376, 0.4366, 0.4434, 0.4640)),
    (0.3127, (0.5010, 0.5007, 0.4900, 0.4911, 0.4926, 0.4967, 0.4993, 0.4950, 0.4872, 0.4768, 0.4795, 0.4730, 0.4662, 0.4616, 0.4593, 0.4652, 0.4706)),
    (0.3706, (0.5015, 0.5012, 0.4935, 0.4943, 0.4962, 0.4989, 0.5001, 0.4958, 0.4918, 0.4880, 0.4846, 0.4782, 0.4704, 0.4661, 0.4642, 0.4699, 0.4752)),
    (0.4304, (0.5020, 0.5019, 0.4978, 0.4989, 0.5003, 0.5003, 0.5010, 0.4981, 0.4974, 0.4969, 0.4954, 0.4905, 0.4846, 0.4798, 0.4827, 0.4875, 0.4916)),
    (0.5000, (0.5045, 0.5043, 0.5033, 0.5046, 0.5072, 0.5086, 0.5035, 0.5004, 0.5004, 0.5003, 0.5000, 0.4998, 0.4993, 0.4990, 0.4990, 0.4993, 0.5007)),
    (0.5609, (0.5140, 0.5181, 0.5269, 0.5367, 0.5396, 0.5269, 0.5090, 0.5056, 0.5171, 0.5494, 0.5611, 0.5582, 0.5484, 0.5396, 0.5308, 0.5191, 0.5060)),
    (0.6294, (0.5400, 0.5527, 0.5714, 0.5883, 0.6029, 0.6131, 0.6229, 0.6261, 0.6329, 0.6376, 0.6310, 0.6173, 0.6046, 0.5948, 0.5762, 0.5499, 0.5186)),
    (0.7034, (0.5450, 0.5553, 0.5747, 0.5948, 0.6121, 0.6248, 0.6357, 0.6426, 0.6488, 0.6522, 0.6504, 0.6416, 0.6299, 0.6191, 0.6025, 0.5761, 0.5546)),
    (0.7796, (0.5490, 0.5580, 0.5783, 0.6018, 0.6221, 0.6371, 0.6495, 0.6602, 0.6646, 0.6666, 0.6685, 0.6665, 0.6567, 0.6440, 0.6303, 0.6039, 0.5661)),
    (0.8536, (0.5680, 0.5785, 0.5969, 0.6302, 0.6585, 0.6810, 0.7015, 0.7123, 0.7211, 0.7269, 0.7279, 0.7230, 0.7084, 0.6898, 0.6663, 0.6292, 0.5680)),
    (0.9240, (0.6250, 0.6444, 0.6311, 0.6741, 0.7093, 0.7396, 0.7611, 0.7768, 0.7895, 0.7963, 0.7973, 0.7895, 0.7729, 0.7474, 0.7142, 0.6653, 0.5982)),
    (0.9755, (0.6350, 0.6449, 0.6928, 0.7378, 0.7710, 0.8033, 0.8316, 0.8541, 0.8649, 0.8698, 0.8668, 0.8502, 0.8326, 0.8072, 0.7691, 0.7134, 0.5987)),
    (1.0000, (0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800, 0.9800)),
)

# Layer B: Under-eye curved cheek wing light island (shadowed side u < 0.485,
# right beneath the lower eyelid v=[0.429..0.510], vanishing cleanly ~103.8 deg).
_CHEEK_WING_RINGS = (
    (0.3127, ((0.3490, 0.4721), (0.3724, 0.4438), (0.3832, 0.4330), (0.3939, 0.4291),
              (0.4106, 0.4418), (0.4194, 0.4526), (0.4360, 0.4741), (0.4555, 0.4995),
              (0.4575, 0.5044), (0.4203, 0.5103), (0.4018, 0.5083), (0.3812, 0.5034),
              (0.3607, 0.4995), (0.3421, 0.4848))),
    (0.3706, ((0.3490, 0.4731), (0.3617, 0.4565), (0.3812, 0.4350), (0.3939, 0.4301),
              (0.4057, 0.4399), (0.4194, 0.4555), (0.4311, 0.4731), (0.4438, 0.4956),
              (0.4409, 0.5073), (0.4154, 0.5083), (0.3978, 0.5064), (0.3783, 0.5024),
              (0.3568, 0.4976), (0.3441, 0.4927))),
    (0.4477, ((0.3490, 0.4751), (0.3675, 0.4506), (0.3763, 0.4409), (0.3803, 0.4370),
              (0.3998, 0.4467), (0.4096, 0.4585), (0.4213, 0.4761), (0.4330, 0.4946),
              (0.4311, 0.5073), (0.4086, 0.5064), (0.3920, 0.5044), (0.3744, 0.5005),
              (0.3558, 0.4966), (0.3431, 0.4858))),
    (0.5174, ((0.3539, 0.4751), (0.3646, 0.4594), (0.3783, 0.4477), (0.3881, 0.4438),
              (0.3969, 0.4497), (0.4047, 0.4585), (0.4164, 0.4751), (0.4233, 0.4907),
              (0.4213, 0.4995), (0.4037, 0.5015), (0.3900, 0.4995), (0.3754, 0.4966),
              (0.3597, 0.4936), (0.3500, 0.4839))),
    (0.5696, ((0.3597, 0.4780), (0.3656, 0.4702), (0.3724, 0.4643), (0.3851, 0.4594),
              (0.3881, 0.4614), (0.3978, 0.4721), (0.4027, 0.4800), (0.4066, 0.4907),
              (0.4047, 0.4936), (0.3920, 0.4966), (0.3842, 0.4976), (0.3734, 0.4956),
              (0.3636, 0.4927), (0.3578, 0.4897))),
    (0.6040, ((0.3656, 0.4839), (0.3666, 0.4809), (0.3685, 0.4800), (0.3734, 0.4800),
              (0.3744, 0.4809), (0.3763, 0.4829), (0.3773, 0.4848), (0.3793, 0.4888),
              (0.3803, 0.4936), (0.3773, 0.4927), (0.3724, 0.4917), (0.3715, 0.4907),
              (0.3695, 0.4897), (0.3666, 0.4868))),
)
_CHEEK_WING_SEED = (0.3729, 0.4873)
_CHEEK_WING_PEAK = 0.6196

# Layer C: Razor-slim curved anime nose-wing shadow (shadowed side u < 0.502,
# crisp narrow comma at 12..45 deg, flaring seamlessly into 60 deg main sweep).
_NOSE_SHADOW_RINGS = (
    (0.2576, ((0.4047, 0.4047), (0.4047, 0.3715), (0.4194, 0.3646), (0.4477, 0.3646),
              (0.4800, 0.3675), (0.4878, 0.3851), (0.4936, 0.4027), (0.4966, 0.4350),
              (0.4936, 0.4604), (0.4848, 0.4927), (0.4673, 0.4897), (0.4409, 0.4643),
              (0.4194, 0.4370), (0.4145, 0.4213))),
    (0.2204, ((0.4448, 0.4418), (0.4545, 0.4233), (0.4633, 0.4125), (0.4790, 0.3988),
              (0.4868, 0.4027), (0.4936, 0.4213), (0.4946, 0.4350), (0.4946, 0.4467),
              (0.4917, 0.4614), (0.4868, 0.4819), (0.4848, 0.4868), (0.4633, 0.4721),
              (0.4565, 0.4633), (0.4448, 0.4457))),
    (0.1654, ((0.4536, 0.4409), (0.4575, 0.4311), (0.4682, 0.4174), (0.4819, 0.4057),
              (0.4888, 0.4076), (0.4936, 0.4233), (0.4936, 0.4350), (0.4927, 0.4457),
              (0.4907, 0.4555), (0.4858, 0.4721), (0.4819, 0.4790), (0.4682, 0.4682),
              (0.4604, 0.4565), (0.4536, 0.4438))),
    (0.0955, ((0.4585, 0.4350), (0.4624, 0.4262), (0.4702, 0.4164), (0.4819, 0.4066),
              (0.4888, 0.4086), (0.4927, 0.4223), (0.4927, 0.4330), (0.4917, 0.4409),
              (0.4897, 0.4506), (0.4868, 0.4663), (0.4790, 0.4721), (0.4702, 0.4604),
              (0.4633, 0.4506), (0.4585, 0.4399))),
    (0.0364, ((0.4624, 0.4360), (0.4663, 0.4252), (0.4721, 0.4174), (0.4829, 0.4086),
              (0.4888, 0.4106), (0.4927, 0.4233), (0.4927, 0.4321), (0.4917, 0.4379),
              (0.4897, 0.4477), (0.4878, 0.4614), (0.4839, 0.4673), (0.4721, 0.4565),
              (0.4673, 0.4487), (0.4624, 0.4370))),
    (0.0076, ((0.4692, 0.4321), (0.4712, 0.4272), (0.4770, 0.4184), (0.4878, 0.4106),
              (0.4888, 0.4125), (0.4917, 0.4242), (0.4917, 0.4321), (0.4917, 0.4360),
              (0.4897, 0.4438), (0.4878, 0.4575), (0.4819, 0.4624), (0.4761, 0.4526),
              (0.4721, 0.4457), (0.4682, 0.4350))),
)
_NOSE_SHADOW_SEED = (0.4817, 0.4354)

# Layer D: Detached vertical lit nose-bridge highlight (lit side u > 0.500,
# cleanly separated from lit cheek at 105..165 deg by a crisp shadow valley).
_NOSE_GLINT_RINGS = (
    (0.6040, ((0.5073, 0.4448), (0.5103, 0.4282), (0.5249, 0.4106), (0.5337, 0.4164),
              (0.5474, 0.4311), (0.5552, 0.4477), (0.5562, 0.4536), (0.5464, 0.4761),
              (0.5337, 0.4956), (0.5210, 0.4995), (0.5132, 0.4761), (0.5093, 0.4614))),
    (0.6873, ((0.5093, 0.4457), (0.5112, 0.4321), (0.5191, 0.4154), (0.5288, 0.4194),
              (0.5396, 0.4350), (0.5445, 0.4497), (0.5455, 0.4545), (0.5396, 0.4712),
              (0.5298, 0.4907), (0.5200, 0.4907), (0.5142, 0.4702), (0.5103, 0.4555))),
    (0.7796, ((0.5103, 0.4457), (0.5122, 0.4340), (0.5191, 0.4184), (0.5288, 0.4223),
              (0.5376, 0.4370), (0.5425, 0.4516), (0.5415, 0.4585), (0.5376, 0.4692),
              (0.5298, 0.4858), (0.5210, 0.4868), (0.5152, 0.4673), (0.5112, 0.4516))),
    (0.8716, ((0.5112, 0.4438), (0.5132, 0.4350), (0.5191, 0.4203), (0.5249, 0.4223),
              (0.5308, 0.4360), (0.5327, 0.4418), (0.5347, 0.4516), (0.5318, 0.4604),
              (0.5249, 0.4741), (0.5181, 0.4770), (0.5132, 0.4604), (0.5112, 0.4497))),
    (0.9532, ((0.5112, 0.4457), (0.5122, 0.4379), (0.5171, 0.4262), (0.5239, 0.4272),
              (0.5279, 0.4389), (0.5298, 0.4467), (0.5298, 0.4516), (0.5279, 0.4585),
              (0.5220, 0.4721), (0.5210, 0.4741), (0.5132, 0.4585), (0.5122, 0.4516))),
    (0.9924, ((0.5122, 0.4457), (0.5132, 0.4389), (0.5171, 0.4291), (0.5220, 0.4301),
              (0.5259, 0.4399), (0.5279, 0.4467), (0.5279, 0.4526), (0.5269, 0.4585),
              (0.5210, 0.4702), (0.5171, 0.4721), (0.5142, 0.4575), (0.5122, 0.4497))),
)
_NOSE_GLINT_SEED = (0.5198, 0.4491)


def _smoothstep(edge0, edge1, x):
    t = _np.clip((x - edge0) / max(edge1 - edge0, EPS), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _pchip_eval(xk, yk, xq):
    """Monotone piecewise cubic Hermite interpolation (Fritsch-Carlson)."""
    xk = _np.asarray(xk, dtype=_np.float64)
    yk = _np.asarray(yk, dtype=_np.float64)
    n = len(xk)
    h = _np.diff(xk)
    delta = _np.diff(yk) / h
    d = _np.zeros(n, dtype=_np.float64)
    for i in range(1, n - 1):
        if delta[i - 1] * delta[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            d[i] = (w1 + w2) / (w1 / delta[i - 1] + w2 / delta[i])
    d[0] = ((2.0 * h[0] + h[1]) * delta[0] - h[0] * delta[1]) / (h[0] + h[1])
    if d[0] * delta[0] <= 0.0:
        d[0] = 0.0
    elif delta[0] * delta[1] < 0.0 and abs(d[0]) > abs(3.0 * delta[0]):
        d[0] = 3.0 * delta[0]
    d[-1] = ((2.0 * h[-1] + h[-2]) * delta[-1] - h[-1] * delta[-2]) / (h[-1] + h[-2])
    if d[-1] * delta[-1] <= 0.0:
        d[-1] = 0.0
    elif delta[-1] * delta[-2] < 0.0 and abs(d[-1]) > abs(3.0 * delta[-1]):
        d[-1] = 3.0 * delta[-1]
    xq_c = _np.clip(xq, xk[0], xk[-1])
    idx = _np.clip(_np.searchsorted(xk, xq_c, side="right") - 1, 0, n - 2)
    hi = h[idx]
    t = (xq_c - xk[idx]) / hi
    t2 = t * t
    t3 = t2 * t
    return ((2.0 * t3 - 3.0 * t2 + 1.0) * yk[idx]
            + (t3 - 2.0 * t2 + t) * hi * d[idx]
            + (-2.0 * t3 + 3.0 * t2) * yk[idx + 1]
            + (t3 - t2) * hi * d[idx + 1])


def _catmull_rom_closed(pts, samples_per_seg=6):
    """Subdivide a closed 2D polygon into a smooth Catmull-Rom spline polyline."""
    pts = _np.asarray(pts, dtype=_np.float64)
    n = len(pts)
    t = _np.linspace(0.0, 1.0, samples_per_seg, endpoint=False)[:, None]
    t2 = t * t
    t3 = t2 * t
    out = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        seg = 0.5 * ((2.0 * p1)
                     + (-p0 + p2) * t
                     + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                     + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3)
        out.append(seg)
    return _np.vstack(out)


def _poly_sdf_2d(U, V, poly, closed=True):
    """Exact 2D signed distance from grid ``(U, V)`` to an open or closed polyline."""
    px = U.ravel()
    py = V.ravel()
    n = len(poly)
    m = n if closed else n - 1
    d2 = _np.full(px.shape, _np.inf, dtype=_np.float64)
    inside = _np.zeros(px.shape, dtype=bool)
    for i in range(m):
        x0, y0 = float(poly[i, 0]), float(poly[i, 1])
        x1, y1 = float(poly[(i + 1) % n, 0]), float(poly[(i + 1) % n, 1])
        ex, ey = x1 - x0, y1 - y0
        denom = ex * ex + ey * ey
        if denom < 1e-12:
            continue
        wx, wy = px - x0, py - y0
        t = _np.clip((wx * ex + wy * ey) / denom, 0.0, 1.0)
        dx, dy = wx - ex * t, wy - ey * t
        d2 = _np.minimum(d2, dx * dx + dy * dy)
        if closed:
            cross = ((y0 > py) != (y1 > py)) & (px < (x1 - x0) * (py - y0) / (y1 - y0 + 1e-15) + x0)
            inside ^= cross
    dist = _np.sqrt(d2).reshape(U.shape)
    if closed:
        return _np.where(inside.reshape(U.shape), -dist, dist)
    return dist


def _morph_closed_rings(U, V, rings, seed, core_val, outside_val, ascending=True):
    """Exact distance-morphed scalar field between nested closed Catmull-Rom rings."""
    sdfs = [_poly_sdf_2d(U, V, _catmull_rom_closed(pts, 5), closed=True) for _t, pts in rings]
    ts = [float(t) for t, _pts in rings]
    field = _np.full(U.shape, float(outside_val), dtype=_np.float64)
    for i in range(len(rings) - 1):
        da, db = sdfs[i], sdfs[i + 1]
        ta, tb = ts[i], ts[i + 1]
        band = (da <= 0.0) & (db > 0.0)
        if bool(band.any()):
            wa = -da[band]
            wb = db[band]
            frac = wa / _np.maximum(wa + wb, 1e-9)
            field[band] = ta + frac * (tb - ta)
    d_last = sdfs[-1]
    inner = d_last <= 0.0
    if bool(inner.any()):
        d_seed = _np.hypot(U[inner] - float(seed[0]), V[inner] - float(seed[1]))
        frac = (-d_last[inner]) / _np.maximum(-d_last[inner] + d_seed, 1e-9)
        field[inner] = ts[-1] + frac * (float(core_val) - ts[-1])
    d_out = sdfs[0]
    outer = d_out > 0.0
    if bool(outer.any()):
        if ascending:
            field[outer] = _np.maximum(float(outside_val), ts[0] - 4.5 * d_out[outer])
        else:
            field[outer] = _np.minimum(float(outside_val), ts[0] + 4.5 * d_out[outer])
    return _np.clip(field, 0.0, 1.0)


def _canonical_spline_field(res=_SPLINE_FIELD_RES):
    """Build and cache the 4-layer exact analytical Catmull-Rom spline SDF field.

    Grid coordinates span canonical Blender-UV ``u in [0, 1]`` (0.5 = nose/chin
    midline) and ``v in [0, 1]`` (0.220 = chin, 0.444 = nose tip, 0.532 = eye
    center).  Values are stored in cosine-threshold space ``S_gi in [0, 1]``
    where ``T_gi = (1 - cos(theta)) / 2``; the baker converts to MMT's
    ``acos/pi`` space via exact bijection after high-precision bilinear lookup.
    """
    global _SPLINE_FIELD_CACHE
    if _SPLINE_FIELD_CACHE is not None and _SPLINE_FIELD_CACHE.shape == (res, res):
        return _SPLINE_FIELD_CACHE

    u_ax = _np.linspace(0.0, 1.0, res, dtype=_np.float64)
    v_ax = _np.linspace(0.0, 1.0, res, dtype=_np.float64)
    U, V = _np.meshgrid(u_ax, v_ax)

    # Layer A: 20 strictly-monotonic PCHIP main face terminator contours
    main_ts = _np.array([float(row[0]) for row in _MAIN_CURVE_TABLE], dtype=_np.float64)
    curves_eval = _np.array(
        [_pchip_eval(_MAIN_V_KNOTS, row[1], v_ax) for row in _MAIN_CURVE_TABLE],
        dtype=_np.float64,
    )
    for i in range(1, len(main_ts)):
        curves_eval[i] = _np.maximum(curves_eval[i], curves_eval[i - 1] + 1e-4)

    S_main = _np.zeros((res, res), dtype=_np.float64)
    for row_i in range(res):
        S_main[row_i] = _np.interp(u_ax, curves_eval[:, row_i], main_ts)

    # Layer B: Under-eye cheek wing light island (shadowed side)
    S_cheek = _morph_closed_rings(
        U, V, _CHEEK_WING_RINGS, _CHEEK_WING_SEED,
        core_val=_CHEEK_WING_PEAK, outside_val=0.0, ascending=True,
    )
    # Layer C: Razor-slim curved nose-wing shadow (shadowed side)
    S_nose = _morph_closed_rings(
        U, V, _NOSE_SHADOW_RINGS, _NOSE_SHADOW_SEED,
        core_val=0.0, outside_val=1.0, ascending=False,
    )
    # Layer D: Detached vertical lit nose-bridge highlight (lit side)
    S_glint = _morph_closed_rings(
        U, V, _NOSE_GLINT_RINGS, _NOSE_GLINT_SEED,
        core_val=1.0, outside_val=0.0, ascending=True,
    )

    # Topological composition with strict midline gating:
    # 1) carve nose-wing shadow strictly on shadowed side (u < 0.502),
    # 2) union curved under-eye cheek wing on shadowed cheek (u < 0.485),
    # 3) union detached lit nose-bridge highlight strictly on lit side (u > 0.500).
    S_gi = _np.where(U < 0.502, _np.minimum(S_main, S_nose), S_main)
    S_gi = _np.where(U < 0.485, _np.maximum(S_gi, S_cheek), S_gi)
    S_gi = _np.where(U > 0.500, _np.maximum(S_gi, S_glint), S_gi)
    S_gi = _np.clip(_blur(S_gi, 0.35), 0.0, 1.0).astype(_np.float32)

    _SPLINE_FIELD_CACHE = S_gi
    return S_gi


def _sample_spline_field(field, u_canon, v_canon):
    """Bilinearly sample the cached canonical spline SDF at ``(u_canon, v_canon)``."""
    res = field.shape[0]
    fx = _np.clip(u_canon, 0.0, 1.0) * float(res - 1)
    fy = _np.clip(v_canon, 0.0, 1.0) * float(res - 1)
    x0 = _np.floor(fx).astype(_np.int32)
    y0 = _np.floor(fy).astype(_np.int32)
    x1 = _np.minimum(x0 + 1, res - 1)
    y1 = _np.minimum(y0 + 1, res - 1)
    wx = fx - x0
    wy = fy - y0
    v00 = field[y0, x0]
    v10 = field[y0, x1]
    v01 = field[y1, x0]
    v11 = field[y1, x1]
    top = v00 * (1.0 - wx) + v10 * wx
    bot = v01 * (1.0 - wx) + v11 * wx
    return top * (1.0 - wy) + bot * wy


def _vertex_normals(mesh, count):
    """Return mesh vertex normals ``(N, 3)`` or ``None`` if unavailable."""
    try:
        buf = _np.empty(count * 3, dtype=_np.float32)
        mesh.vertices.foreach_get("normal", buf)
        return buf.reshape(count, 3)
    except Exception:
        return None


def _analytical_frame(mesh, points, face_vidx, eyes, front):
    """Build a skull-centered cylindrical head frame + exact anatomical landmarks.

    Projects any 3D anime face mesh directly into canonical ``(u_canon, v_canon)``
    in ``[0, 1] x [0, 1]`` without relying on the mesh's own UV layout:
    - ``u_canon`` uses skull-centered cylindrical azimuth (axis at
      ``y_nose - 2.18 * rx``), auto-scaled by each model's visible front-to-side
      azimuth ``phi_max`` so chin, jaw, cheek, eye, and forehead align to the
      official anime face unwrap (~0.5% error, zero ear/back-of-head folding).
    - ``v_canon`` piecewise-aligns chin (0.220), 3D nose tip (0.444), and full
      eye-opening center including sclera ``白目`` (0.532), continuing smoothly
      at the anatomical slope above the eyes so tall hidden skull domes under
      bangs never shift eyebrows or compress the midface.
    """
    front = _np.asarray(front, dtype=_np.float64)
    side = _np.asarray(right_of(front), dtype=_np.float64)
    up = _np.cross(front, side)
    up_len = float(_np.linalg.norm(up))
    up = up / up_len if up_len > EPS else _np.array((0.0, 0.0, 1.0), dtype=_np.float64)

    face_pts = points[face_vidx]
    f_x_raw = face_pts @ side
    f_y_raw = face_pts @ front
    f_z_raw = face_pts @ up

    cx = float(0.5 * (_np.percentile(f_x_raw, 1.0) + _np.percentile(f_x_raw, 99.0)))
    z_chin = float(_np.percentile(f_z_raw, 0.2))
    z_top = float(_np.percentile(f_z_raw, 99.8))
    z_span = max(z_top - z_chin, 1e-5)

    fx = f_x_raw - cx
    fy = f_y_raw
    fz = f_z_raw

    vnorms = _vertex_normals(mesh, len(points))
    if vnorms is not None:
        f_ndotf = vnorms[face_vidx].astype(_np.float64) @ front
    else:
        f_ndotf = _np.ones(len(face_vidx), dtype=_np.float64)

    rx = float(_np.percentile(_np.abs(fx), 99.0))
    rx = max(rx, 1e-4)

    # Full eye opening (iris + sclera / 白目), filtered to face head-box
    valid_eyes = None
    if eyes is not None and len(eyes) >= 4:
        ez_all = eyes @ up
        ex_all = (eyes @ side) - cx
        in_head = ((ez_all >= z_chin + 0.12 * z_span)
                   & (ez_all <= z_top - 0.04 * z_span)
                   & (_np.abs(ex_all) <= 1.15 * rx))
        if int(in_head.sum()) >= 4:
            valid_eyes = eyes[in_head]

    if valid_eyes is not None:
        ez = valid_eyes @ up
        z_eye_bot = float(_np.percentile(ez, 5.0))
        z_eye_top = float(_np.percentile(ez, 95.0))
        z_eye_mid = float(_np.median(ez))
        if z_eye_top - z_eye_bot < 0.06 * z_span:
            z_eye_bot = z_eye_mid - 0.09 * z_span
            z_eye_top = z_eye_mid + 0.09 * z_span
    else:
        z_eye_mid = z_chin + 0.44 * z_span
        z_eye_bot = z_eye_mid - 0.09 * z_span
        z_eye_top = z_eye_mid + 0.09 * z_span

    h_eye = max(z_eye_mid - z_chin, 0.22 * z_span)

    # Protruding 3D nose tip along front axis near midline below eyes
    nose_cand = ((_np.abs(fx) < 0.16 * rx)
                 & (fz > z_chin + 0.20 * z_span)
                 & (fz < z_eye_mid))
    if int(nose_cand.sum()) >= 3:
        ni = int(_np.argmax(fy[nose_cand]))
        y_nose = float(fy[nose_cand][ni])
        z_nose = float(fz[nose_cand][ni])
        z_nose = float(_np.clip(z_nose, z_chin + 0.52 * h_eye, z_eye_mid - 0.12 * h_eye))
    else:
        y_nose = float(_np.percentile(fy, 98.0))
        z_nose = z_chin + 0.70 * h_eye

    # Skull-centered cylindrical axis (behind the front face mask)
    fy_cyl = y_nose - 2.18 * rx
    f_phi = _np.arctan2(fx, fy - fy_cyl)
    front_side = f_ndotf > -0.15
    if int(front_side.sum()) >= 20:
        phi_max = float(_np.clip(_np.percentile(_np.abs(f_phi[front_side]), 99.2), 0.45, 1.45))
    else:
        phi_max = 0.85

    # Anatomical piecewise Z -> canonical V (chin=0.220, nose=0.450, eye_mid=0.546)
    # Above eye_mid, use the slightly gentler upper-head slope (0.275 / h_eye)
    # matching spherical forehead projection regardless of hidden skull dome height.
    v_slope_top = 0.275 / h_eye
    z_under = z_chin - (0.220 - 0.040) / max((0.450 - 0.220) / max(z_nose - z_chin, 1e-5), 1e-5)
    z_crown = z_eye_mid + (0.940 - 0.546) / v_slope_top
    z_knots = _np.array((z_under, z_chin, z_nose, z_eye_mid, z_crown), dtype=_np.float64)
    v_knots = _np.array((0.040, 0.220, 0.450, 0.546, 0.940), dtype=_np.float64)

    return {
        "front": front,
        "side": side,
        "up": up,
        "cx": cx,
        "fy_cyl": fy_cyl,
        "phi_max": phi_max,
        "z_knots": z_knots,
        "v_knots": v_knots,
    }


def _eval_anime_sdf(u_canon, v_canon):
    """Sample the 4-layer Catmull-Rom spline SDF and map to MMT ``acos/pi``."""
    field = _canonical_spline_field(_SPLINE_FIELD_RES)
    s_gi = _sample_spline_field(field, u_canon, v_canon)
    s_gi = _np.where(u_canon < 0.015, 0.0, _np.where(u_canon > 0.985, 1.0, s_gi))
    s_gi = _np.clip(s_gi, 0.0, 1.0)
    # Exact bijection from Genshin (1 - cos(theta))/2 to MMT acos(dot)/pi
    return _np.arccos(_np.clip(1.0 - 2.0 * s_gi, -1.0, 1.0)) / math.pi


def _bleed_rg(red, green, covered, steps):
    """Expand valid SDF values outward across UV seams via 8-neighbor averaging."""
    if steps <= 0:
        return red, green, covered
    size = red.shape[0]
    cov = covered.copy()
    for _ in range(steps):
        r_acc = _np.zeros_like(red)
        g_acc = _np.zeros_like(green)
        cnt = _np.zeros((size, size), dtype=_np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                sy0, sy1 = max(0, -dy), size - max(0, dy)
                dy0, dy1 = max(0, dy), size - max(0, -dy)
                sx0, sx1 = max(0, -dx), size - max(0, dx)
                dx0, dx1 = max(0, dx), size - max(0, -dx)
                m = cov[sy0:sy1, sx0:sx1]
                r_acc[dy0:dy1, dx0:dx1] += _np.where(m, red[sy0:sy1, sx0:sx1], 0.0)
                g_acc[dy0:dy1, dx0:dx1] += _np.where(m, green[sy0:sy1, sx0:sx1], 0.0)
                cnt[dy0:dy1, dx0:dx1] += m
        grow = (~cov) & (cnt > 0.0)
        if not bool(grow.any()):
            break
        red[grow] = r_acc[grow] / cnt[grow]
        green[grow] = g_acc[grow] / cnt[grow]
        cov[grow] = True
    return red, green, cov


def _bake_analytical_uv(uvs, tri_vi, points, aframe, size, dilate):
    """Rasterise 3D ``(rel_x, rel_y, z)`` directly to UV pixels and evaluate SDF.

    Front-facing triangles are painted after back-facing triangles (sorted by
    increasing front depth), so overlapping hidden-mouth or inner-ear UVs can
    never overwrite the visible skin.  Enclosed interior UV holes (cut-out eye
    or mouth sockets) are smoothly filled before spline sampling so Cubic
    filtering near eyelids never reads black.
    """
    front = aframe["front"]
    side = aframe["side"]
    up = aframe["up"]
    cx = aframe["cx"]
    fy_cyl = aframe["fy_cyl"]
    phi_max = aframe["phi_max"]
    z_knots = aframe["z_knots"]
    v_knots = aframe["v_knots"]

    all_rx = ((points @ side) - cx).astype(_np.float32)
    all_ry = ((points @ front) - fy_cyl).astype(_np.float32)
    all_z = (points @ up).astype(_np.float32)

    p0 = points[tri_vi[:, 0]]
    p1 = points[tri_vi[:, 1]]
    p2 = points[tri_vi[:, 2]]
    fn = _np.cross(p1 - p0, p2 - p0)
    tri_ndotf = fn @ front
    tri_depth = (p0 @ front + p1 @ front + p2 @ front) / 3.0
    order = _np.lexsort((tri_depth, tri_ndotf > 0.0))

    scale = float(size - 1)
    xs_all = uvs[:, :, 0] * scale
    ys_all = uvs[:, :, 1] * scale
    seam_limit = 0.5 * float(size)

    buf_rx = _np.zeros((size, size), dtype=_np.float32)
    buf_ry = _np.zeros((size, size), dtype=_np.float32)
    buf_z = _np.zeros((size, size), dtype=_np.float32)
    mask = _np.zeros((size, size), dtype=bool)
    front_written = _np.zeros((size, size), dtype=bool)
    skipped = 0

    for idx in order:
        u0, u1, u2 = float(xs_all[idx, 0]), float(xs_all[idx, 1]), float(xs_all[idx, 2])
        v0, v1, v2 = float(ys_all[idx, 0]), float(ys_all[idx, 1]), float(ys_all[idx, 2])
        if (max(abs(u0 - u1), abs(u1 - u2), abs(u2 - u0)) > seam_limit
                or max(abs(v0 - v1), abs(v1 - v2), abs(v2 - v0)) > seam_limit):
            skipped += 1
            continue
        x0 = max(0, int(math.floor(min(u0, u1, u2))))
        x1 = min(size - 1, int(math.ceil(max(u0, u1, u2))))
        y0 = max(0, int(math.floor(min(v0, v1, v2))))
        y1 = min(size - 1, int(math.ceil(max(v0, v1, v2))))
        if x1 < x0 or y1 < y0:
            continue
        area = (v1 - v2) * (u0 - u2) + (u2 - u1) * (v0 - v2)
        if abs(area) < 1e-6:
            continue
        gx = _np.arange(x0, x1 + 1, dtype=_np.float32)[None, :]
        gy = _np.arange(y0, y1 + 1, dtype=_np.float32)[:, None]
        w0 = ((v1 - v2) * (gx - u2) + (u2 - u1) * (gy - v2)) / area
        w1 = ((v2 - v0) * (gx - u2) + (u0 - u2) * (gy - v2)) / area
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not bool(inside.any()):
            continue
        is_front = bool(tri_ndotf[idx] > 0.0)
        sub_mask = mask[y0:y1 + 1, x0:x1 + 1]
        sub_fw = front_written[y0:y1 + 1, x0:x1 + 1]
        write_m = inside if is_front else (inside & ~sub_fw)
        if not bool(write_m.any()):
            continue
        i0, i1, i2 = int(tri_vi[idx, 0]), int(tri_vi[idx, 1]), int(tri_vi[idx, 2])
        buf_rx[y0:y1 + 1, x0:x1 + 1][write_m] = (
            w0 * all_rx[i0] + w1 * all_rx[i1] + w2 * all_rx[i2])[write_m]
        buf_ry[y0:y1 + 1, x0:x1 + 1][write_m] = (
            w0 * all_ry[i0] + w1 * all_ry[i1] + w2 * all_ry[i2])[write_m]
        buf_z[y0:y1 + 1, x0:x1 + 1][write_m] = (
            w0 * all_z[i0] + w1 * all_z[i1] + w2 * all_z[i2])[write_m]
        sub_mask[write_m] = True
        if is_front:
            sub_fw[write_m] = True

    if not bool(mask.any()):
        return None

    # Smoothly fill enclosed interior UV holes (cut-out eye / mouth sockets)
    enclosed = (
        _np.maximum.accumulate(mask, axis=1)
        & _np.maximum.accumulate(mask[:, ::-1], axis=1)[:, ::-1]
        & _np.maximum.accumulate(mask, axis=0)
        & _np.maximum.accumulate(mask[::-1, :], axis=0)[::-1, :]
    )
    holes = enclosed & ~mask
    solid = mask
    if bool(holes.any()):
        frx = buf_rx.astype(_np.float64)
        fry = buf_ry.astype(_np.float64)
        fz = buf_z.astype(_np.float64)
        known = mask.copy()
        for sigma in (4.0, 12.0, 24.0):
            rem = holes & ~known
            if not bool(rem.any()):
                break
            w = _blur(known.astype(_np.float64), sigma)
            hit = rem & (w > 1e-4)
            if bool(hit.any()):
                frx[hit] = _blur(frx * known, sigma)[hit] / w[hit]
                fry[hit] = _blur(fry * known, sigma)[hit] / w[hit]
                fz[hit] = _blur(fz * known, sigma)[hit] / w[hit]
                known = known | hit
        buf_rx = frx.astype(_np.float32)
        buf_ry = fry.astype(_np.float32)
        buf_z = fz.astype(_np.float32)
        solid = mask | (holes & known)

    # Project directly to canonical Blender-UV (u_canon, v_canon) via skull-centered
    # cylindrical azimuth + piecewise landmark height, then sample 4-layer spline SDF.
    red_map = _np.zeros((size, size), dtype=_np.float32)
    green_map = _np.zeros((size, size), dtype=_np.float32)
    c_rx = buf_rx[solid].astype(_np.float64)
    c_ry = buf_ry[solid].astype(_np.float64)
    c_z = buf_z[solid].astype(_np.float64)

    phi = _np.arctan2(c_rx, c_ry)
    u_canon = _np.clip(0.5 + 0.456 * (phi / max(phi_max, 1e-4)), 0.0, 1.0)
    # Match the spherical elevation rise of a cylindrical/spherical face unwrap
    # across the cheeks (+0.012 at mid-cheek, 0 at midline & upper forehead) so
    # the under-eye cheek wing sits at the exact 1:1 height below the eyelid.
    v_lin = _np.interp(c_z, z_knots, v_knots)
    cheek_band = _smoothstep(0.24, 0.40, v_lin) * (1.0 - _smoothstep(0.56, 0.78, v_lin))
    v_canon = _np.clip(v_lin + 0.080 * _np.abs(u_canon - 0.5) * cheek_band, 0.0, 1.0)

    red_map[solid] = _eval_anime_sdf(u_canon, v_canon).astype(_np.float32)
    green_map[solid] = _eval_anime_sdf(1.0 - u_canon, v_canon).astype(_np.float32)

    bleed_steps = max(int(dilate), 6)
    red_map, green_map, _cov = _bleed_rg(red_map, green_map, solid, bleed_steps)
    red_map = _np.clip(red_map, 0.0, 1.0)
    green_map = _np.clip(green_map, 0.0, 1.0)
    return red_map, green_map, mask, skipped


# --------------------------------------------------------------------- images
def image_name(obj):
    return IMG_PREFIX + str(getattr(obj, "name", obj))


def _image_for(obj, size):
    name = image_name(obj)
    image = bpy.data.images.get(name)
    if image is not None:
        try:
            current = tuple(int(value) for value in image.size)
        except Exception:
            current = ()
        is_float = bool(getattr(image, "is_float", False))
        if current != (size, size) or not is_float:
            try:
                bpy.data.images.remove(image)
            except Exception:
                pass
            image = None
    if image is None:
        try:
            image = bpy.data.images.new(name, size, size, alpha=True,
                                        float_buffer=True, is_data=True)
        except TypeError:
            try:
                image = bpy.data.images.new(name, size, size, alpha=True,
                                            float_buffer=True)
            except TypeError:
                image = bpy.data.images.new(name, size, size, alpha=True)
        except Exception as error:
            _note_once("new-image:" + name, "cannot create the image %r (%s)" % (name, error))
            return None
    return image


def _fill_image(image, red, green, size):
    try:
        image.colorspace_settings.name = "Non-Color"
    except Exception as error:
        _note_once("colorspace:" + image.name,
                   "cannot set the color space of %r (%s)" % (image.name, error))
    buffer = _np.zeros((size, size, 4), dtype=_np.float32)
    buffer[:, :, 0] = red
    buffer[:, :, 1] = green
    buffer[:, :, 3] = 1.0
    try:
        image.pixels.foreach_set(buffer.ravel())
        image.update()
    except Exception as error:
        _note_once("pixels:" + image.name, "cannot write the pixels of %r (%s)" % (image.name, error))
        return False
    try:
        image.pack()
    except Exception as error:
        _note_once("pack:" + image.name, "cannot pack %r (%s)" % (image.name, error))
        return False
    return True


HEAD_BONE_PROP = "mmt_head_bone_name"
HEAD_LOCAL_FRONT = "mmt_head_local_front"


def _head_bone_for(obj=None):
    """Find the head bone of *obj*'s own armature first, then scene fallback."""
    try:
        from . import mmt_shading
        armature = None
        if obj is not None:
            finder = getattr(obj, "find_armature", None)
            if callable(finder):
                armature = finder()
            if armature is None and getattr(getattr(obj, "parent", None), "type", "") == "ARMATURE":
                armature = obj.parent
        if armature is not None and getattr(armature, "pose", None) is not None:
            hints = getattr(mmt_shading, "HEAD_BONE_HINTS", ("頭", "head"))
            for bone in armature.pose.bones:
                low = bone.name.lower()
                if any(hint in low for hint in hints):
                    return armature, bone
        return mmt_shading._head_bone()
    except Exception:
        return None


def _store_head_orientation(obj, front):
    """Remember the rest-pose face front on the rig (or on the mesh object).

    ``front`` is in the mesh's own space.  The shading module reads the stored
    vector instead of guessing an axis -- guessing ``matrix.col[2]`` is what
    mirrored the 4.3.0 shadow.  The bone form is ``bone.matrix_local`` (rest,
    armature space), so a posed head still gets ``pose_bone.matrix @ local``.
    """
    try:
        source = Vector(tuple(float(value) for value in
                              _np.asarray(front, dtype=_np.float64).reshape(-1)[:3]))
        world = obj.matrix_world.to_3x3() @ source
        found = _head_bone_for(obj)
        if found is not None:
            armature, pose_bone = found
            armature_space = armature.matrix_world.to_3x3().inverted() @ world
            local = pose_bone.bone.matrix_local.to_3x3().inverted() @ armature_space
            armature[HEAD_BONE_PROP] = pose_bone.name
            armature[HEAD_LOCAL_FRONT] = tuple(float(value) for value in local)
            return True
        local = obj.matrix_world.to_3x3().inverted() @ world
        obj[HEAD_LOCAL_FRONT] = tuple(float(value) for value in local)
        return True
    except Exception as error:
        print("[MikuMikuToon] face SDF: cannot store the head orientation (%s)" % error)
        return False


def _clear_head_orientation(obj):
    """drop the two stored head-frame keys; returns how many were there."""
    removed = 0
    for key in (HEAD_BONE_PROP, HEAD_LOCAL_FRONT):
        try:
            if key in obj.keys():
                del obj[key]
                removed += 1
        except Exception:
            pass
    return removed


_FRONT_CACHE = {}


def head_front_hint(obj):
    """World-space front of *obj*'s face island, read from the mesh itself.

    Only used when a file has no stored ``mmt_head_local_front`` (a bake stores
    one).  Cached per object and topology: the depsgraph write calls the head
    frame several times a second, and re-reading every loop each time is waste.
    """
    mesh = _mesh(obj)
    if mesh is None or _np is None:
        return None
    key = (str(getattr(obj, "name", "")), len(mesh.polygons), len(mesh.vertices))
    if key in _FRONT_CACHE:
        return _FRONT_CACHE[key]
    hint = None
    try:
        names = _face_names(bpy.context, obj)
        slots = mmt_face_normal._slots(mesh, names) if names else set()
        triples = _face_triangles(mesh, slots) if slots else None
        points = mmt_face_normal._vertex_points(mesh)
        if triples is not None and points is not None and len(points):
            loop_verts = mmt_face_normal._loop_vertices(mesh)
            face_points = points[_np.unique(loop_verts[triples].ravel())]
            eyes = _eye_points(mesh, bpy.context, obj)
            front = _face_front(mesh, slots, face_points, eyes)
            world = obj.matrix_world.to_3x3() @ Vector(tuple(
                float(value) for value in _np.asarray(front, dtype=_np.float64)))
            level = _unit((float(world[0]), float(world[1]), 0.0))
            if level is not None:
                hint = (float(level[0]), float(level[1]), 0.0)
    except Exception as error:
        print("[MikuMikuToon] face SDF: cannot read the face front of %s (%s)"
              % (getattr(obj, "name", "?"), error))
    _FRONT_CACHE[key] = hint
    return hint


# ---------------------------------------------------------------- one object
def _bake_one(obj, context, size, dilate):
    """(image name, reason) of one object; exactly one of the two is set."""
    mesh = _mesh(obj)
    if mesh is None or not len(mesh.polygons):
        return None, None                  # not a mesh / nothing to shade
    names = _face_names(context, obj)
    slots = mmt_face_normal._slots(mesh, names) if names else set()
    if not slots:
        return None, None                  # no face on this object: silent by design
    triples = _face_triangles(mesh, slots)
    if triples is None:
        return None, "no face polygons"
    loop_verts, uv = _loop_data(mesh)
    if uv is None:
        return None, "no active UV layer"
    points = mmt_face_normal._vertex_points(mesh)
    if points is None or not len(points):
        return None, "no vertices"
    face_vidx = _np.unique(loop_verts[triples].ravel())
    face_points = points[face_vidx]
    if not len(face_points):
        return None, "empty face island"
    eyes = _eye_points(mesh, context, obj)
    eye_socket = _eye_socket_points(mesh, context, obj)
    front = _face_front(mesh, slots, face_points, eyes)
    aframe = _analytical_frame(mesh, points, face_vidx, eye_socket, front)
    # Rasterise every face-family material slot (including face trims/overlays
    # such as 颜饰 whose UV sits outside the main face) so no trim slot samples
    # 0.0 black and paints a dark bar under the eyes.
    apply_names = {m.name for m in _face_materials(obj, context)}
    extra_slots = mmt_face_normal._slots(mesh, apply_names) if apply_names else set()
    all_slots = slots | extra_slots
    bake_triples = _face_triangles(mesh, all_slots) if all_slots != slots else triples
    if bake_triples is None:
        bake_triples = triples
    shaded = _bake_analytical_uv(
        _wrap_uv(uv)[bake_triples],
        loop_verts[bake_triples],
        points,
        aframe,
        size,
        dilate,
    )
    if shaded is None:
        return None, "no UV pixel covered"
    red, green, _coverage, _skipped = shaded
    image = _image_for(obj, size)
    if image is None:
        return None, "image creation failed"
    if not _fill_image(image, red, green, size):
        return None, "image write failed"
    _store_head_orientation(obj, aframe["front"])
    _FRONT_CACHE.clear()
    return image.name, None


# ------------------------------------------------------------------ public API
def bake_face_sdf(objects=(), size=SDF_SIZE, dilate=4):
    """Bake the 9-angle SDF face map of every face in *objects*.

    Returns ``{"objects": [names], "images": [names], "baked": n}``; a scene
    without a face material returns ``baked = 0`` and never raises.
    """
    report = {"objects": [], "images": [], "baked": 0}
    if _np is None:
        _note_once("numpy", "numpy is missing, the face SDF bake is a no-op")
        return report
    size = max(8, min(4096, int(size)))
    dilate = max(0, int(dilate))
    context = bpy.context
    mark = time.perf_counter()
    for obj in _mesh_objects(objects):
        name, reason = _bake_one(obj, context, size, dilate)
        if name is not None:
            report["objects"].append(str(getattr(obj, "name", "")))
            report["images"].append(name)
            report["baked"] += 1
        elif reason:
            _note_once("skip:" + str(getattr(obj, "name", "?")),
                       "%s skipped: %s" % (getattr(obj, "name", "?"), reason))
    elapsed = (time.perf_counter() - mark) * 1000.0
    print("[MikuMikuToon] face SDF: baked %d map%s in %.0f ms "
          "(%d px, %d-angle SDF, %d px trimmed by the nesting cut)"
          % (report["baked"], "" if report["baked"] == 1 else "s", elapsed,
             size, ANGLES, LAST_TRIM))
    return report


def _materials_of(obj):
    materials, seen = [], set()
    for slot in getattr(obj, "material_slots", ()):
        material = getattr(slot, "material", None)
        if material is None or material.name in seen:
            continue
        seen.add(material.name)
        materials.append(material)
    return materials


def _face_materials(obj, context=None):
    materials = _materials_of(obj)
    try:
        names = set(_face_names(context or bpy.context, obj))
    except Exception:
        names = set()
    # Also include face overlay/trim materials (e.g. 颜+, 颜饰, Face_Blush) so
    # they receive the same Face SDF instead of casting a conflicting N.L shadow.
    for mat in materials:
        if mat.name in names or _is_non_face_name(mat.name):
            continue
        low = mat.name.lower()
        if any(hint in low for hint in _EXTRA_FACE_HINTS):
            names.add(mat.name)
    picked = [material for material in materials if material.name in names]
    return picked or materials


def _pack_flag(socket):
    kind = str(getattr(socket, "type", "") or "")
    value = getattr(socket, "default_value", 0.0)
    if kind == "BOOLEAN":
        return "b:%d" % (1 if value else 0)
    if kind == "INT":
        return "i:%d" % int(value)
    return "f:%s" % repr(float(value))


def _write_flag(socket, value):
    kind = str(getattr(socket, "type", "") or "")
    try:
        if kind == "BOOLEAN":
            socket.default_value = bool(value)
        elif kind == "INT":
            socket.default_value = int(value)
        else:
            socket.default_value = float(value)
        return True
    except Exception:
        return False


def _set_flag(material, node, value):
    """``Use Face SDF`` = 1.0: the group socket when Agent B added it, else the material property."""
    socket = mmt_compat.gn_input(node, FLAG_PORT) if node is not None else None
    if socket is not None:
        if FLAG_PREV not in material.keys():
            try:
                material[FLAG_PREV] = _pack_flag(socket)
            except Exception:
                pass
        _write_flag(socket, value)
        return True
    try:
        material[FLAG_PORT] = float(value)
        material[FLAG_OURS] = 1
    except Exception:
        return False
    return True


def _restore_flag(material, node):
    text = None
    try:
        if FLAG_PREV in material.keys():
            text = str(material[FLAG_PREV])
            del material[FLAG_PREV]
    except Exception:
        text = None
    if text is not None:
        socket = mmt_compat.gn_input(node, FLAG_PORT) if node is not None else None
        if socket is not None:
            tag, _, payload = text.partition(":")
            try:
                if tag == "b":
                    socket.default_value = payload.strip() == "1"
                elif tag == "i":
                    socket.default_value = int(float(payload))
                else:
                    socket.default_value = float(payload)
            except Exception:
                pass
    try:
        if bool(material.get(FLAG_OURS)):
            if FLAG_PORT in material.keys():
                del material[FLAG_PORT]
            del material[FLAG_OURS]
    except Exception:
        pass


def _world_head_axes(obj):
    """(forward, right) in world horizontal space for one character mesh."""
    try:
        forward = head_front_hint(obj)
        if forward is None:
            return None, None
        side = right_of(forward)
        return (float(forward[0]), float(forward[1]), 0.0), (float(side[0]), float(side[1]), 0.0)
    except Exception:
        return None, None


def apply_to_face(obj):
    """Wire the baked SDF map into the toon group's ``Face SDF`` port and switch it on.

    Existing ``mmt_face_sdf`` nodes on the face material are replaced cleanly so
    re-baking never leaves duplicate nodes behind.
    """
    image = bpy.data.images.get(image_name(obj))
    label = "Face SDF (baked)"
    if image is None or not int(image.size[0] or 0):
        print("[MikuMikuToon] face SDF: %s has no baked map - run the bake first"
              % getattr(obj, "name", "?"))
        return False
    forward, right = _world_head_axes(obj)
    wired = 0
    for material in _face_materials(obj):
        tree = getattr(material, "node_tree", None)
        if tree is None:
            continue
        node = mmt_detail.group_node(material)
        if node is None:
            _note_once("group:" + material.name,
                       "material %r is not toon shaded (no MikuMikuToon shading group)"
                       % material.name)
            continue
        socket = mmt_compat.gn_input(node, PORT)
        if socket is None:
            _note_once("port:" + material.name,
                       "material %r: the shading group has no %r input - update the shading group first"
                       % (material.name, PORT))
            continue
        _strip_material(material)
        uv = mmt_compat.gn_node(tree.nodes, "ShaderNodeTexCoord")
        texture = mmt_compat.gn_node(tree.nodes, "ShaderNodeTexImage")
        if uv is None or texture is None:
            _note_once("nodes:" + material.name,
                       "material %r: this build cannot create the texture nodes" % material.name)
            continue
        uv.name = NODE_PREFIX + "_uv"
        uv.label = "Face SDF UV"
        uv.location = (-1240, -640)
        texture.name = NODE_PREFIX
        texture.label = label
        texture.location = (-920, -640)
        try:
            texture.image = image
            texture.extension = "EXTEND"
            texture.interpolation = "Cubic"
        except Exception:
            pass
        vector = mmt_compat.socket_in(texture, "Vector")
        coordinates = mmt_compat.socket_out(uv, "UV", kind=None)
        colour = mmt_compat.socket_out(texture, "Color", kind=None)
        if vector is not None and coordinates is not None:
            tree.links.new(coordinates, vector)
        if colour is not None:
            tree.links.new(colour, socket)
        if forward is not None and right is not None:
            for port_name, vec in (("Head Forward", forward), ("Head Right", right)):
                port = mmt_compat.gn_input(node, port_name)
                if port is not None and hasattr(port, "default_value"):
                    try:
                        port.default_value = vec
                    except Exception:
                        pass
        _set_flag(material, node, 1.0)
        mmt_layout.arrange_material(tree)
        wired += 1
    if not wired:
        _note_once("unwired:" + str(getattr(obj, "name", "?")),
                   "%s: nothing to wire the map into" % getattr(obj, "name", "?"))
        return False
    return True


def _strip_material(material):
    """(links, nodes) removed from one material; never raises."""
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return 0, 0
    links = 0
    node = mmt_detail.group_node(material)
    socket = mmt_compat.gn_input(node, PORT) if node is not None else None
    if socket is not None:
        for link in list(getattr(socket, "links", ())):
            try:
                tree.links.remove(link)
                links += 1
            except Exception:
                pass
    _restore_flag(material, node)
    dead = [item for item in tree.nodes
            if str(getattr(item, "name", "")).startswith(NODE_PREFIX)]
    for item in dead:
        try:
            tree.nodes.remove(item)
        except Exception:
            pass
    return links, len(dead)


def remove(objects=()):
    """Drop every trace of a bake: images, wiring, ``Use Face SDF``, custom props.

    Lossless and safe when there is nothing to remove - it only touches what a
    bake created, plus the ``mmt_face_sdf_image`` binding on the objects it is
    asked about (and on the scene when every object is meant).  Returns the
    number of images deleted.
    """
    if _np is None:
        return 0
    targets = _mesh_objects(objects) if objects else None
    if targets is None:
        targets = [obj for obj in bpy.data.objects if _mesh(obj) is not None]
    images = 0
    names = set()
    for obj in targets:
        names.add(image_name(obj))
        _clear_head_orientation(obj)
        for material in _face_materials(obj):
            _strip_material(material)
    for obj in bpy.data.objects:
        if getattr(obj, "type", "") == "ARMATURE":
            _clear_head_orientation(obj)
    for name in list(names):
        while True:
            image = bpy.data.images.get(name)
            if image is None:
                break
            try:
                bpy.data.images.remove(image)
                images += 1
            except Exception:
                break
    _FRONT_CACHE.clear()
    if not objects:
        for image in [item for item in bpy.data.images
                      if str(getattr(item, "name", "")).startswith(IMG_PREFIX)
                      and not getattr(item, "users", 0)]:
            try:
                bpy.data.images.remove(image)
                images += 1
            except Exception:
                pass
    return images


def has_bake(obj):
    """True when *obj* has a baked face SDF image."""
    if _np is None:
        return False
    image = bpy.data.images.get(image_name(obj))
    if image is None:
        return False
    try:
        return int(image.size[0]) > 0 and int(image.size[1]) > 0
    except Exception:
        return False
