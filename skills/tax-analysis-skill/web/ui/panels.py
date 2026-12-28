#!/usr/bin/env python3
"""Web 展示面板：按视图块组织，本模块统一转发。"""
from web.ui.blocks.results import _tax_note, _source_summary, _failed_sources, results_panel
from web.ui.blocks.detail import detail_panel
from web.ui.blocks.tools import _render_rows_table, tool_result_panel
from web.ui.blocks.filters import _select_attrs, filters_fragment, _guide_actions, guide_panel
