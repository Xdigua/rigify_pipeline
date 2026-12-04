import bpy, sys
from ... import ClassManager
from ...services import LogService
from ...services import UiService
from ...services import ObjectService
from ..abstractpanel import Abstract_Panel
from ... import BUILD_INFO, VERSION

_LOG = LogService.get_logger("ui.systempanel")

class MPFB_PT_System_Panel(Abstract_Panel):
    bl_label = "系统与资源"
    bl_category = UiService.get_value("DEVELOPERCATEGORY")
    bl_order = 100

    def _system_info(self, context, scene, layout):
        box = self._create_box(layout, "系统信息", "TOOL_SETTINGS")
        box.label(text="构建信息：%s" % str(BUILD_INFO))
        box.label(text="Blender 版本：%s" % str(bpy.app.version))
        pyver = [sys.version_info[0], sys.version_info[1], sys.version_info[2]]
        box.label(text="Python 版本：%s" % str(pyver))

    def draw(self, context):
        _LOG.enter()
        layout = self.layout
        scene = context.scene
        self._system_info(context, scene, layout)

ClassManager.add_class(MPFB_PT_System_Panel)
