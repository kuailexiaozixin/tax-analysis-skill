#!/usr/bin/env python3
"""Web 视图域测试。"""
import re
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fakes import make_client, HX, fake_search_fetch, _write_out  # noqa: E402
from web import catalog as C, service  # noqa: E402
from web.ui import panels as formatter  # noqa: E402
from scripts.fetch.web_bridge import FetchResult # noqa: E402


def test_field_feedback_status_and_favicon_route_avoid_console_404():
    c = make_client()
    t = c.get("/").text
    assert 'rel="icon"' in t and "data:image/svg+xml" in t
    assert 'id="search-status"' in t
    assert "正在检索" in t and "search-loading" in t



def test_home_page_has_all_sections_controls_and_no_pico():
    c = make_client()
    r = c.get("/")
    assert r.status_code == 200
    t = r.text
    assert 'id="search-form"' in t and 'hx-post="/search"' in t
    assert 'name="keyword"' in t and 'id="search-btn"' in t
    for tax in C.QUICK_TAX_TYPES:
        assert 'data-quick-tax="' + tax + '"' in t
    assert 'id="filters"' in t and 'name="source"' in t and 'name="n"' not in t
    assert 'id="results"' in t
    assert 'id="guide-panel"' in t and 'name="nature"' in t
    assert t.index('id="guide-panel"') < t.index('id="results"')
    assert 'id="tools"' in t and 'data-tool-link=' in t
    for label, url in C.TOOL_LINKS:
        assert f'href="{url}"' in t and label in t
    assert "健康诊断" not in t and 'id="health-panel"' not in t
    assert C.DISCLAIMER in t
    assert "pico" not in t.lower()



def test_home_advanced_filters_toggle_collapsed_by_default():
    c = make_client()
    t = c.get("/").text
    toggle = re.search(r'<button[^>]*id="filters-toggle"[^>]*>', t)
    assert toggle, "缺少高级筛选展开/收起按钮"
    tag = toggle.group(0)
    assert 'type="button"' in tag and 'aria-controls="filters-wrap"' in tag
    assert 'aria-expanded="false"' in tag
    assert "展开高级筛选" in t and "收起高级筛选" in t
    wrap = re.search(r'<div[^>]*id="filters-wrap"[^>]*>', t)
    assert wrap and re.search(r'\shidden(?:[=\s>])', wrap.group(0)), "筛选容器默认应收起"
    assert 'id="filters"' in t



def test_nontraditional_methods_rejected_and_unknown_route_404():
    c = make_client()
    assert c.get("/search").status_code == 405
    assert c.get("/health").status_code == 404
    assert c.get("/does-not-exist").status_code == 404



def test_home_has_no_fake_tool_form_or_htmx_include_form():
    """工具只做官网外链，无站内假表单与 htmx 4 表单序列化脏字段。"""
    html = make_client().get("/").text
    assert 'name="name"' not in html
    assert 'id="tool-form"' not in html and 'hx-include="#tool-form"' not in html


def test_quick_tax_types_cover_all_statutory_taxes():
    """快捷税种列全我国 18 个法定税种；单一权威为 scripts.core.tax_types.TAX_TYPES。

    「税收征管」「税收优惠」是主题分类而非税种，不入快捷税种。"""
    from scripts.core.tax_types import TAX_TYPES
    assert C.QUICK_TAX_TYPES == tuple(
        k for k in TAX_TYPES if k not in ("税收征管", "税收优惠"))
    assert len(C.QUICK_TAX_TYPES) == 18
