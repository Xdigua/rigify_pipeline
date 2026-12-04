"""Rigify rig sub-panel: add meta rig and generate rigify rig (recommended workflow)."""

import os
from .... import ClassManager
from ....services import LogService
from ....services import RigService
from ....services import UiService
from ....services import ObjectService
from ....services import SceneConfigSet
from ....services import SystemService
from ...abstractpanel import Abstract_Panel

_LOG = LogService.get_logger("rigifyrig.rigifyrigpanel")

_LOC = os.path.dirname(__file__)
RIGIFY_RIG_PROPERTIES_DIR = os.path.join(_LOC, "properties")
RIGIFY_RIG_PROPERTIES = SceneConfigSet.from_definitions_in_json_directory(RIGIFY_RIG_PROPERTIES_DIR, prefix="ADR_")


class MPFB_PT_Rigify_Rig_Panel(Abstract_Panel):
    """Add a rigify meta rig and then generate the final rigify rig from it."""

    bl_label = "Rigify 骨架"
    bl_category = UiService.get_value("MODELCATEGORY")
    bl_parent_id = "MPFB_PT_Rig_Panel"
    bl_options = {'DEFAULT_CLOSED'}

    def _rigify_not_enabled(self, layout):
        box = self.create_box(layout, "Rigify 未启用")
        box.label(text="请在")
        box.label(text="Blender 偏好设置 > 插件")
        box.label(text="启用 Rigify 插件以使用此工作流。")

    def _add_rigify_rig(self, scene, layout):
        props = [
            "rigify_rig",
            "import_weights_rigify",
            "name",
            "auto_generate",
            "meta_rig_action"
            ]
        RIGIFY_RIG_PROPERTIES.draw_properties(scene, layout, props)
        layout.operator('mpfb.add_rigify_rig')

    def _generate_rigify_rig(self, scene, layout):
        box = self.create_box(layout, "生成 Rigify 骨架")
        props = [
            "name",
            "meta_rig_action",
            ]
        RIGIFY_RIG_PROPERTIES.draw_properties(scene, box, props)
        box.operator('mpfb.generate_rigify_rig')

    def draw(self, context):
        _LOG.enter()
        layout = self.layout
        scene = context.scene

        if not SystemService.check_for_rigify():
            self._rigify_not_enabled(layout)
            return

        if context.active_object is None:
            _LOG.debug("There is no active object")
            return

        armature_object = ObjectService.find_object_of_type_amongst_nearest_relatives(context.active_object, "Skeleton")
        _LOG.debug("Armature object", armature_object)

        if not armature_object:
            self._add_rigify_rig(scene, layout)
            return

        if ObjectService.object_is_any_skeleton(context.active_object):
            rig_type = RigService.identify_rig(context.active_object)
            if rig_type and rig_type.startswith("rigify."):
                self._generate_rigify_rig(scene, layout)
                return

        layout.label(text="当前状态下不适用。")


ClassManager.add_class(MPFB_PT_Rigify_Rig_Panel)
