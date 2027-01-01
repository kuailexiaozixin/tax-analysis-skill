#!/usr/bin/env python3
"""Web 视图域测试。"""
import re
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fakes import make_client, HX, fake_search_fetch, _write_out  # noqa: E402
from web import catalog as C, formatter, service  # noqa: E402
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
    assert 'id="tool-form"' in t and 'id="tool-result"' in t
    for tool in C.TOOLS:
        assert 'data-tool="' + tool + '"' in t
    assert 'id="health-panel"' in t and 'id="health-refresh"' in t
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
    assert c.get("/tool/qrefund").status_code == 405
    assert c.get("/does-not-exist").status_code == 404



def test_tool_form_has_no_input_named_name():
    """htmx 4 下 input[name=name] 会遮蔽 form.name，导致 hx-include 发出
    name="[object HTMLInputElement]" 的脏字段；表单字段不得叫 name。"""
    html = make_client().get("/").text
    assert 'name="name"' not in html, "#tool-form 存在 name=name 的 input，会触发 htmx 4 表单序列化缺陷"
    assert 'hx-include="#tool-form"' not in html, "直接 include form 元素会被 htmx 4 序列化成 undefined 脏字段"


def test_quick_tax_types_cover_all_statutory_taxes():
    """快捷税种列全我国 18 个法定税种；单一权威为 scripts.core.tax_types.TAX_TYPES。

    「税收征管」「税收优惠」是主题分类而非税种，不入快捷税种。"""
    from scripts.core.tax_types import TAX_TYPES
    assert C.QUICK_TAX_TYPES == tuple(
        k for k in TAX_TYPES if k not in ("税收征管", "税收优惠"))
    assert len(C.QUICK_TAX_TYPES) == 18
