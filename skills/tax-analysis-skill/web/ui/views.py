#!/usr/bin/env python3
"""页面布局与静态样式/脚本：只组装表示层片段，不直接访问取数脚本。"""
from __future__ import annotations

from fasthtml.common import (
    A, Button, Div, Footer, Form, H1, H2, H3, Header, Input, Label, Main, Nav, P, Section, Span,
)

from web.config import catalog as C
from web.ui import formatter
from web.ui.style import CSS, JS  # noqa: E402


def _results_placeholder():
    return Section(
        Header(H2("检索结果", cls="results-title"), P("等待检索", cls="results-scope"), cls="results-head"),
        P("输入关键词或点击快捷税种开始实时检索；所有结果均来自各源实时取证。", cls="notice"),
        P(C.DISCLAIMER, cls="disclaimer"),
        id="results", cls="card results-panel",
    )


def _tool_section():
    cards = []
    for key, spec in C.TOOLS.items():
        fields = []
        for field in spec.get("fields", []):
            form_name = field.get("form_name", field["name"])
            fid = "tool-" + form_name
            fields.append(Div(
                Label(field["label"], cls="field-label", **{"for": fid}),
                Input(type="text", id=fid, name=form_name, placeholder=field["label"],
                      cls="input", autocomplete="off"),
                cls="field",
            ))
        btn_text = "提交查询" if spec["mode"] == "query" else "打开页面"
        cards.append(Div(
            H3(spec["label"], cls="tool-name"),
            P(spec["desc"], cls="tool-desc"),
            *fields,
            Button(
                btn_text, type="button", cls="btn btn-primary tool-submit",
                **{"data-tool": key, "hx-post": "/tool/" + key, "hx-include": "#tool-form input",
                   "hx-target": "#tool-result", "hx-swap": "outerHTML",
                   "aria-label": spec["label"] + "：" + btn_text},
            ),
            cls="tool-card", **{"data-tool-card": key},
        ))
    return Section(
        Header(H2("业务工具", cls="section-title"),
               P("12366 咨询、发票查验、出口退税率与电子税务局公众查询，直连官方页面。", cls="section-desc"),
               cls="section-head"),
        Form(*cards, id="tool-form", cls="tool-form", **{"onsubmit": "return false;"}),
        Div("提交后在此显示工具结果。", id="tool-result", cls="card tool-result"),
        id="tools", cls="tools-section",
    )


def _health_placeholder():
    return Section(
        Header(
            H2("数据源健康诊断", cls="section-title"),
            Button("刷新诊断", type="button", id="health-refresh", cls="btn",
                   **{"hx-get": "/health-panel", "hx-target": "#health-panel",
                      "hx-swap": "outerHTML"}),
            cls="health-head",
        ),
        P("正在检查 9333 CDP 壳连通性与可用数据源；也可点击「刷新诊断」重新检查。", cls="health-message"),
        id="health-panel", cls="card health-panel",
        **{"hx-get": "/health-panel", "hx-trigger": "load",
           "hx-target": "#health-panel", "hx-swap": "outerHTML"},
    )


def home(keyword: str = "", results_node=None):
    results = results_node if results_node is not None else _results_placeholder()
    hero = Header(
        Div(H1("税法依据实时检索", cls="brand-title"),
            P("六源实时取证 · 结论 + 依据 + 限制条件 · 一切以官方原文为准", cls="brand-sub"),
            cls="brand"),
        Form(
            Div(
                Label("检索关键词", cls="sr-only", **{"for": "keyword"}),
                Input(type="search", name="keyword", id="keyword", value=str(keyword or ""),
                      placeholder="输入税法问题、法规名称或文号，如：留抵退税", cls="search-input",
                      autocomplete="off"),
                Button("搜索", type="submit", id="search-btn", cls="btn btn-primary btn-search"),
                cls="search-row",
            ),
            Div(Span("正在检索…", cls="htmx-indicator"),
                id="search-status", cls="search-status search-loading",
                role="status", **{"aria-live": "polite"}),
            Div(Span("快捷税种：", cls="quick-label"),
                *[Button(tax, type="button", cls="quick-tax", **{"data-quick-tax": tax})
                  for tax in C.QUICK_TAX_TYPES],
                cls="quick-taxes"),
            Div(
                Button(
                    Span("展开高级筛选", **{"data-filters-label": "1"}),
                    Span("▾", cls="filters-toggle-icon", **{"data-filters-icon": "1", "aria-hidden": "true"}),
                    type="button", id="filters-toggle", cls="filters-toggle",
                    **{"aria-expanded": "false", "aria-controls": "filters-wrap"},
                ),
                cls="filters-toggle-row",
            ),
            Div(formatter.filters_fragment({"mode": "aggregate"}),
                id="filters-wrap", cls="filters-wrap", hidden=True),
            id="search-form", cls="search-form", role="search",
            # htmx 4 默认 this:drop 会静默丢弃在途检索期间的新点击；改为 this:replace
            # 让用户随时切换快捷税种/重搜时立即中止旧请求并响应最新操作。
            **{"hx-post": "/search", "hx-target": "#results", "hx-swap": "outerHTML",
               "hx-sync": "this:replace"},
        ),
        Nav(
            A("检索结果", href="#results"),
            A("引导式提问", href="#guide-panel"),
            A("业务工具", href="#tools"),
            A("健康诊断", href="#health-panel"),
            cls="top-nav", **{"aria-label": "页面导航"},
        ),
        cls="hero",
    )
    return Div(
        hero,
        Main(
            results,
            Div(formatter.guide_panel(1), id="guide", cls="guide-section"),
            _tool_section(),
            _health_placeholder(),
            cls="main",
        ),
        Footer(P(C.DISCLAIMER, cls="footer-disclaimer"), cls="footer"),
        cls="app", **{"data-page": "home"},
    )


def fragment_page(node):
    return Div(
        Header(Div(H1("税法依据实时检索", cls="brand-title"), cls="brand"), cls="hero hero-slim"),
        Main(node, cls="main"),
        Footer(P(C.DISCLAIMER, cls="footer-disclaimer"), cls="footer"),
        cls="app", **{"data-page": "fragment"},
    )
