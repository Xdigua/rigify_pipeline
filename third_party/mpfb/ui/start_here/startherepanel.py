"""This file contains the start here panel."""

from ... import ClassManager
from ... import get_preference
from ...services import LogService
from ...services import UiService
from ..abstractpanel import Abstract_Panel
from ..systemassets import get_system_assets_status, STATUS_OK
from ..weburls import URL_DOCUMENTATION, URL_FAQ, URL_FORUM, URL_ISSUE_TRACKER, URL_SYSTEM_ASSETS
from ..weburls import URL_GETTING_STARTED_GUIDE, URL_GETTING_STARTED_VIDEO, URL_VIDEO_CHANNEL, URL_ASSET_PACKS

_LOG = LogService.get_logger("start_here.startherepanel")

class MPFB_PT_Start_Here_Panel(Abstract_Panel):
    """UI with a short introduction for users who are new to MPFB."""
    bl_label = "从这里开始"
    bl_category = UiService.get_value("MODELCATEGORY")
    bl_options = set()  # Abstract_Panel sets DEFAULT_CLOSED, but this panel should be open
    bl_order = 0

    @classmethod
    def poll(cls, context):
        # This runs on every redraw, so keep it cheap and never let it raise. If the preference
        # cannot be read for some reason, show the panel rather than hide it.
        try:
            show_panel = get_preference("mpfb_show_start_here")
        except Exception as exception:  # pylint: disable=W0703
            _LOG.debug("Could not read the start here preference", exception)
            return True
        return show_panel is None or bool(show_panel)

    def _url(self, layout, label, url):
        weblink = layout.operator("mpfb.web_resource", text=label)
        weblink.url = url

    def _what_this_is(self, layout):
        box = self.create_box(layout, "关于：")
        box.label(text="MPFB 是一款人体角色")
        box.label(text="建模工具。角色和")
        box.label(text="资产均可免费使用，")
        box.label(text="包括商业用途。")
        box.label(text="")
        box.label(text="下面的按钮会打开")
        box.label(text="网页浏览器并访问某个")
        box.label(text="地址。如果浏览器没有")
        box.label(text="显示，请确认它没有")
        box.label(text="被最小化。")

    def _first_step(self, layout):
        box = self.create_box(layout, "第一步")
        box.operator("mpfb.create_random_human", text="Create random human")
        box.operator("mpfb.create_human", text="Create default human")
        box.label(text="全部选项见下方")
        box.label(text="\"New human\" below.")

    def _tutorials(self, layout):
        box = self.create_box(layout, "指南与文档：")
        self._url(box, "Getting started guide", URL_GETTING_STARTED_GUIDE)
        self._url(box, "Getting started video tutorial", URL_GETTING_STARTED_VIDEO)
        self._url(box, "Video tutorial channel", URL_VIDEO_CHANNEL)
        self._url(box, "Documentation", URL_DOCUMENTATION)
        self._url(box, "FAQ", URL_FAQ)

    def _assets(self, layout):
        box = self.create_box(layout, "获取资产：")
        self._url(box, "All asset packs", URL_ASSET_PACKS)

    def _dismiss(self, layout):
        box = self.create_box(layout, "忽略：")
        box.operator("mpfb.dismiss_start_here")
        box.label(text="要恢复它，请见 Blender")
        box.label(text="偏好设置 -> 插件 -> MPFB。")

    def _asset_library(self, layout):
        status = get_system_assets_status()

        if status == STATUS_OK:
            return

        box = self.create_box(layout, "系统资产：")

        box.label(text="系统中的")
        box.label(text="资产包似乎未")
        box.label(text="安装。你大概想")
        box.label(text="先下载")
        box.label(text="并安装它，再")
        box.label(text="继续。")

        self._url(box, "Get system assets", URL_SYSTEM_ASSETS)
        box.operator("mpfb.load_pack", text="Install pack from zip")

    def _getting_help(self, layout):
        box = self.create_box(layout, "获取帮助：")
        self._url(box, "Visit the forum", URL_FORUM)
        self._url(box, "Open a ticket", URL_ISSUE_TRACKER)

    def draw(self, context):
        _LOG.enter()
        layout = self.layout

        self._what_this_is(layout)
        self._asset_library(layout)
        self._assets(layout)
        self._first_step(layout)
        self._tutorials(layout)
        self._getting_help(layout)
        self._dismiss(layout)

ClassManager.add_class(MPFB_PT_Start_Here_Panel)
