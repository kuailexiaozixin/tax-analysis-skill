"""Web 层门面：统一导出 config / core / ui 三层模块，供入口与测试直接取用。"""
from web.config import catalog
from web.core import detail, filters, guidance, service
from web.ui import cards, original, panels, style, views
from web.ui.blocks import detail as blocks_detail
from web.ui.blocks import filters as blocks_filters
from web.ui.blocks import results as blocks_results

__all__ = [
    "catalog", "service", "filters", "detail", "guidance",
    "views", "original", "cards", "panels", "style",
    "blocks_detail", "blocks_filters", "blocks_results",
]
