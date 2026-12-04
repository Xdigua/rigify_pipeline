"""File containing main UI for makepose"""

import bpy
from .... import ClassManager
from ....services import LogService
from ....services import ObjectService
from ....services import UiService
from ...abstractpanel import Abstract_Panel
from ..makepose import MakePoseProperties

_LOG = LogService.get_logger("makepose.makeposepanel")

class MPFB_PT_MakePose_Panel(Abstract_Panel):
    """MakePose main panel."""

    bl_label = "制作姿态"
    bl_category = UiService.get_value("RIGCATEGORY")
    bl_options = {'DEFAULT_CLOSED'}
    bl_parent_id = "MPFB_PT_Create_Panel"

    def _general_settings(self, scene, layout):
        box = self._create_box(layout, "常规设置", "TOOL_SETTINGS")
        props = ["roottrans", "iktrans", "fktrans", "overwrite"]
        MakePoseProperties.draw_properties(scene, box, props)
        #box.operator('mpfb.save_pose')

    def _save_pose(self, scene, layout):
        box = self._create_box(layout, "保存姿态", "TOOL_SETTINGS")
        props = ["name", "pose_type"]
        MakePoseProperties.draw_properties(scene, box, props)
        box.operator('mpfb.save_pose')

    def _save_animation(self, scene, layout):
        box = self._create_box(layout, "保存动画", "TOOL_SETTINGS")
        #props = ["name", "pose_type", "roottrans", "iktrans", "fktrans", "overwrite"]
        #MakePoseProperties.draw_properties(scene, box, props)
        box.operator('mpfb.save_animation')

    def _load_animation(self, scene, layout):
        box = self._create_box(layout, "加载动画", "TOOL_SETTINGS")
        #props = ["name", "pose_type", "roottrans", "iktrans", "fktrans", "overwrite"]
        #MakePoseProperties.draw_properties(scene, box, props)
        box.operator('mpfb.load_animation')


#===============================================================================
#     def _initialize_pose(self, blender_object, layout):
#         box = self._create_box(layout, "初始化", "TOOL_SETTINGS")
#         props = ["name"]
#         MakePoseObjectProperties.draw_properties(blender_object, box, props)
#         box.operator('mpfb.create_makepose_pose')
#         box.operator('mpfb.import_makepose_pose')
#
#
#     def _symmetrize_pose(self, scene, layout):
#         box = self._create_box(layout, "对称化", "TOOL_SETTINGS")
#         box.operator('mpfb.symmetrize_makepose_left')
#         box.operator('mpfb.symmetrize_makepose_right')
#
#     def _debug_pose(self, scene, layout):
#         box = self._create_box(layout, "调试", "TOOL_SETTINGS")
#         box.operator('mpfb.print_makepose_pose')
#===============================================================================

    def draw(self, context):
        _LOG.enter()
        layout = self.layout
        scene = context.scene

        blender_object = context.active_object
        if blender_object is None:
            return

        object_type = ObjectService.get_object_type(blender_object)

        if object_type != "Skeleton":
            return

        self._general_settings(scene, layout)
        self._save_pose(scene, layout)
        self._save_animation(scene, layout)
        self._load_animation(scene, layout)

ClassManager.add_class(MPFB_PT_MakePose_Panel)

