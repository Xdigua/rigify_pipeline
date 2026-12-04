"""This file contains the asset settings panel."""

from .... import ClassManager
from ....services import LogService
from ....services import LocationService
from ....services import UiService
from ....services import AssetService
from ....services import SceneConfigSet
from ...abstractpanel import Abstract_Panel
import os, bpy

_LOG = LogService.get_logger("assetlibrary.assetsettingspanel")

_LOC = os.path.dirname(__file__)
ASSET_SETTINGS_PROPERTIES_DIR = os.path.join(_LOC, "properties")
ASSET_SETTINGS_PROPERTIES = SceneConfigSet.from_definitions_in_json_directory(ASSET_SETTINGS_PROPERTIES_DIR, prefix="ASLS_")

_CURRENT_SECOND_ROOT = None

ASSET_PACK_STATUS = {
    "status": None
    }

class MPFB_PT_Asset_Settings_Panel(Abstract_Panel):
    """Settings for loading asset files."""

    bl_label = "库设置"
    bl_category = UiService.get_value("CLOTHESCATEGORY")
    bl_options = {'DEFAULT_CLOSED'}
    bl_parent_id = "MPFB_PT_Assets_Panel"

    def _draw_mhclo(self, scene, layout):
        box = layout.box()
        box.label(text="服装、身体部位与代理")
        ASSET_SETTINGS_PROPERTIES.draw_properties(scene, box, [
            "fit_to_body",
            "mask_base_mesh",
            "delete_group",
            "specific_delete_group",
            "set_up_rigging",
            "interpolate_weights",
            "import_subrig",
            "import_weights",
            "add_subdiv_modifier",
            "subdiv_levels",
            "makeclothes_metadata"
            ])

    def _draw_materials(self, scene, layout):
        box = layout.box()
        box.label(text="材质")
        ASSET_SETTINGS_PROPERTIES.draw_properties(scene, box, [
            "skin_type",
            "clothes_type",
            "eyes_type",
            "material_instances"
            ])

    def _advanced(self, scene, layout):
        box = layout.box()
        box.label(text="高级")
        ASSET_SETTINGS_PROPERTIES.draw_properties(scene, box, ["override_bake_check"])

    def _second_root(self, scene, layout):
        box = layout.box()
        box.label(text="资产根目录")
        ASSET_SETTINGS_PROPERTIES.draw_properties(scene, box, ["second_root"])

    def _assets(self, scene, layout):
        box = layout.box()
        box.label(text="安装资产")
        ASSET_SETTINGS_PROPERTIES.draw_properties(scene, box, ["check_zip"])
        if ASSET_PACK_STATUS["status"] is not None:
            box.label(text="发现错误：")
            if ASSET_PACK_STATUS["status"] == "MACOS":
                box.label(text="资产包中含有 MACOS")
                box.label(text="元数据，这强烈")
                box.label(text="表明它已被")
                box.label(text="Safari 损坏。")
                box.label(text="关闭 Safari 的")
                box.label(text="自动解包和/或")
                box.label(text="自动打开 ZIP，然后")
                box.label(text="重新下载资产包 ZIP。")
            if ASSET_PACK_STATUS["status"] == "STRUCTURE":
                box.label(text="发现了一个类似")
                box.label(text="资产包名称的东西，位于")
                box.label(text="此 ZIP 的根目录。")
                box.label(text="是不是重新打包时")
                box.label(text="多套了")
                box.label(text="一层目录？")
            if ASSET_PACK_STATUS["status"] == "NO_PACKS":
                box.label(text="此 ZIP 的根目录下没有")
                box.label(text="packs 目录。")
                box.label(text="因此它很可能")
                box.label(text="不是一个有效的")
                box.label(text="资产包。")
            if "INVALID_ZIP" in ASSET_PACK_STATUS["status"]:
                box.label(text="损坏的 ZIP 文件无法")
                box.label(text="打开。")
            if ASSET_PACK_STATUS["status"] == "UNKNOWN":
                box.label(text="ZIP 文件出现了")
                box.label(text="无法预料的问题。")
            if ASSET_PACK_STATUS["status"] == "FIX_FAILED":
                box.label(text="无法自动修复")
                box.label(text="ZIP 结构。未在任何")
                box.label(text="预期位置找到")
                box.label(text="packs 目录。")
            if ASSET_PACK_STATUS["status"].startswith("FIX_ERROR"):
                box.label(text="尝试修复 ZIP 时")
                box.label(text="发生错误。")
        box.operator("mpfb.load_pack")
        box.operator("mpfb.install_target")

    def draw(self, context):
        _LOG.enter()
        layout = self.layout
        scene = context.scene
        self._draw_materials(scene, layout)
        self._draw_mhclo(scene, layout)
        self._assets(scene, layout)
        self._second_root(scene, layout)

        global _CURRENT_SECOND_ROOT

        if _CURRENT_SECOND_ROOT is None:
            _CURRENT_SECOND_ROOT = LocationService.get_second_root()

        sr = ASSET_SETTINGS_PROPERTIES.get_value("second_root", entity_reference=bpy.context.scene)
        if sr != _CURRENT_SECOND_ROOT:
            _LOG.debug("Second root changed", sr)
            AssetService.update_all_asset_lists()
            _CURRENT_SECOND_ROOT = sr

        self._advanced(scene, layout)

ClassManager.add_class(MPFB_PT_Asset_Settings_Panel)

