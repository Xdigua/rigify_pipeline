# -*- coding: utf-8 -*-
"""ops 子包：所有 Operator 的注册入口。"""

import bpy

from . import base, weight_step, face_ops, preview_ops, preset_ops, chain, chain_weights, build_rig, model_sources, jointfix, corrective, core, dispatch, doctor, preflight_op, jiggle, material, mmd, physics, project, region, smooth, spine, symmetry, viewtools, vrm, white_model  # noqa: F401
from .jiggle import CLASSES as JIGGLE
from .material import CLASSES as MATERIAL
from .physics import CLASSES as PHYSICS
from .region import CLASSES as REGION
from .smooth import CLASSES as SMOOTH
from .spine import CLASSES as SPINE
from .symmetry import CLASSES as SYMMETRY
from .mmd import CLASSES as MMD
from .corrective import CLASSES as CORRECTIVE
from .core import CLASSES as CORE
from .dispatch import CLASSES as DISPATCH
from .doctor import CLASSES as DOCTOR
from .build_rig import CLASSES as BUILDRIG
from .ik_controls import CLASSES as IKCTL
from .rig_standard import CLASSES as MIXPAR
from .rig_prep import CLASSES as RIGPREP
from .rig_pose import CLASSES as RIGPOSE
from .rig_link import CLASSES as RIG_LINK
from .rig_from_mesh import CLASSES as RIG_FROM_MESH
from .rig_twist import CLASSES as RIGTWIST
from .rigify_layer import CLASSES as RIGIFY
from .model_sources import CLASSES as MODELSRC
from .asset_lib import CLASSES as ASSETLIB
from .garment import CLASSES as GARMENT
from .native_physics import CLASSES as NATIVEPHYS
from .face_rig import CLASSES as FACERIG
from .control_vis import CLASSES as CTRLVIS
from .finger_pose import CLASSES as FINGER
from .env_check import CLASSES as ENVCHK
from .face_targets import CLASSES as FACETGT
from .weight_prune import CLASSES as WPRUNE
from .jointfix import CLASSES as JOINTFIX
from .preflight_op import CLASSES as PREFLIGHT
from .project import CLASSES as PROJECT
from .viewtools import CLASSES as VIEWTOOLS
from .vrm import CLASSES as VRM
from .weight_step import CLASSES as WEIGHTSTEP
from .face_ops import CLASSES as FACEOPS
from .white_model import CLASSES as WHITE
from .preview_ops import CLASSES as PREVIEW
from .preset_ops import CLASSES as PRESET
from .chain import CLASSES as CHAIN
from .chain_weights import CLASSES as CHAINW
from .shape_mod import CLASSES as SHAPEMOD
from .bulge_template import CLASSES as BULGETPL

CLASSES = FACETGT + ENVCHK + FINGER + WPRUNE + CTRLVIS + GARMENT + NATIVEPHYS + FACERIG + ASSETLIB + RIG_LINK + RIG_FROM_MESH + RIGPOSE + RIGTWIST + RIGIFY + RIGPREP + MIXPAR + IKCTL + WEIGHTSTEP + FACEOPS + PREVIEW + PRESET + CHAIN + CHAINW + SHAPEMOD + BULGETPL + BUILDRIG + MODELSRC + JOINTFIX + CORRECTIVE + CORE + PREFLIGHT + DOCTOR + JIGGLE + VIEWTOOLS + MATERIAL + PHYSICS + REGION + SMOOTH + SPINE + SYMMETRY + MMD + WHITE + PROJECT + VRM + DISPATCH


def _purge_legacy():
    """清掉"已从 CLASSES 移除、但仍注册在 bpy.types 里"的旧算子。

    背景：unregister 走的也是 CLASSES，一旦某个算子从 CLASSES 里删掉，
    它就会永远留在 bpy.types 里（面板不显示，但 MCP 仍能调用）——
    这就是"部位主控+映射去掉了却还能被调用"的原因。
    """
    keep = {c.__name__ for c in CLASSES}
    for name in [n for n in vars(bpy.types) if n.startswith("RP_OT_")]:
        if name in keep:
            continue
        cls = getattr(bpy.types, name, None)
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass


def register():
    _purge_legacy()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    for mod in ("viewtools", "build_rig", "vrm", "core", "weight_step", "physics", "asset_lib", "face_rig", "native_physics", "garment",
                "preset_ops", "chain_weights", "chain", "shape_mod", "bulge_template",
                "ik_controls", "rig_standard", "rig_prep", "rig_pose", "rig_link", "finger_pose", "env_check", "rig_link", "jiggle"):
        try:
            mod_obj = __import__(f"{__name__}.{mod}", fromlist=["register_props"])
            mod_obj.register_props()
        except Exception:
            pass


def unregister():
    for mod in ("core", "vrm", "build_rig", "viewtools", "physics", "preset_ops",
            "shape_mod", "bulge_template", "chain_weights", "chain",
            "ik_controls", "rig_standard", "rig_prep", "rig_pose", "rig_link", "finger_pose", "env_check", "rig_link", "jiggle"):
        try:
            mod_obj = __import__(f"{__name__}.{mod}", fromlist=["unregister_props"])
            mod_obj.unregister_props()
        except Exception:
            pass
    for cls in reversed(CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass

