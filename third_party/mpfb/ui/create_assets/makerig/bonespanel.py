"""File containing bones UI for makerig"""

import bpy
from .... import ClassManager
from ....services import LogService
from ....services import ObjectService
from ....services import UiService
from ...abstractpanel import Abstract_Panel

_LOG = LogService.get_logger("makerig.bonespanel")

class MPFB_PT_MakeRigBones_Panel(Abstract_Panel):
    """MakeRig bones panel."""

    bl_label = "管理骨骼"
    bl_category = UiService.get_value("RIGCATEGORY")
    bl_options = {'DEFAULT_CLOSED'}
    bl_parent_id = "MPFB_PT_MakeRig_Panel"

    def _adjust_bone(self, context, scene, layout):
        box = self._create_box(layout, "移动头/末端", "TOOL_SETTINGS")

        basemesh = None
        armature = None

        if not context.active_object or context.active_object.type != "ARMATURE":
            box.label(text="需要把骨架设为活动对象")
            return

        armature = context.active_object
        basemesh = ObjectService.find_object_of_type_amongst_nearest_relatives(armature, "Basemesh")

        if not basemesh:
            selected = ObjectService.get_selected_objects(exclude_non_mh_objects=True, exclude_armature_objects=True)
            for obj in selected:
                if ObjectService.object_is_basemesh(obj):
                    basemesh = obj

        if not basemesh:
            box.label(text="也要选择基础网格")
            return

        if armature.mode != "EDIT":
            box.label(text="仅限编辑模式")
            return

        if len(context.selected_bones) != 1:
            box.label(text="请只选择一根骨骼")
            return

        props = ["head_cube", "tail_cube"]
        from ..makerig import MakeRigProperties
        MakeRigProperties.draw_properties(scene, box, props)
        box.operator('mpfb.move_bone_to_cube')

    def draw(self, context):
        _LOG.enter()
        layout = self.layout
        scene = context.scene

        self._adjust_bone(context, scene, layout)

ClassManager.add_class(MPFB_PT_MakeRigBones_Panel)

