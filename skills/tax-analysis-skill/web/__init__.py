"""Web 层门面。

按「配置 / 业务 / 表现」三层组织模块：
- ``web.config``：来源、工具、筛选与引导的唯一字面表（纯数据、零运行时耦合）；
- ``web.core``  ：表单校验、取数编排、结果筛选与归一（业务层，不碰表示层）；
- ``web.ui``    ：FastHTML 视图、卡片/面板、原文窗口、样式脚本（表现层，只组装片段）；
- 顶层入口 ``app.py`` / ``main.py`` / ``launcher.py`` / ``bootstrap.py`` 保持原路径不变。

本文件仅做统一导出，并通过下方 ``sys.modules`` 别名让
``web.catalog``、``web.formatter_parts`` 等旧 import 路径继续可解析，
外部测试与装配代码因此无需改动。
"""
import sys as _sys
import types as _types

from web.config import catalog
from web.core import service, filters, detail, guidance
from web.ui import views, original, formatter, cards, panels, style
from web.ui.blocks import detail as blocks_detail
from web.ui.blocks import filters as blocks_filters
from web.ui.blocks import results as blocks_results
from web.ui.blocks import tools as blocks_tools

__all__ = [
    "catalog", "service", "filters", "detail", "guidance",
    "views", "original", "formatter", "cards", "panels", "style",
    "blocks_detail", "blocks_filters", "blocks_results", "blocks_tools",
]


def _alias(name: str, module) -> None:
    _sys.modules[name] = module


# 旧顶层模块名 -> 现子包模块
_alias("web.catalog", catalog)
_alias("web.filters", filters)
_alias("web.formatter", formatter)
_alias("web.service", service)
_alias("web.views", views)
_alias("web.original", original)

# 旧子包 web.formatter_parts.{cards,panels,blocks.*} -> web.ui.*
_fp = _types.ModuleType("web.formatter_parts")
_fp_blocks = _types.ModuleType("web.formatter_parts.blocks")
_fp.cards = cards
_fp.panels = panels
_fp.blocks = _fp_blocks
_fp_blocks.results = blocks_results
_fp_blocks.detail = blocks_detail
_fp_blocks.tools = blocks_tools
_fp_blocks.filters = blocks_filters
_sys.modules["web.formatter_parts"] = _fp
_sys.modules["web.formatter_parts.blocks"] = _fp_blocks
_alias("web.formatter_parts.cards", cards)
_alias("web.formatter_parts.panels", panels)
_alias("web.formatter_parts.blocks.results", blocks_results)
_alias("web.formatter_parts.blocks.detail", blocks_detail)
_alias("web.formatter_parts.blocks.tools", blocks_tools)
_alias("web.formatter_parts.blocks.filters", blocks_filters)

# 旧子包 web.service_parts.{detail,guidance} -> web.core.*
_sp = _types.ModuleType("web.service_parts")
_sp.detail = detail
_sp.guidance = guidance
_sys.modules["web.service_parts"] = _sp
_alias("web.service_parts.detail", detail)
_alias("web.service_parts.guidance", guidance)

# 旧子包 web.views_parts.style -> web.ui.style
_vp = _types.ModuleType("web.views_parts")
_vp.style = style
_sys.modules["web.views_parts"] = _vp
_alias("web.views_parts.style", style)
