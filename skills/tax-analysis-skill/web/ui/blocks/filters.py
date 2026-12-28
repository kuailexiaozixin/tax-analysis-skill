#!/usr/bin/env python3
"""Web 展示组件：来源标签、时效徽章、结果卡片、详情/工具/健康/引导片段。"""
from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import urlencode, urlparse

from fasthtml.common import (
    A, Article, Aside, Button, Details, Div, Footer, Form, H2, H3, Header, Input,
    Label, Li, Main, Mark, Nav, Option, P, Pre, Section, Select, Small, Span,
    Strong, Summary, Table, Tbody, Td, Th, Thead, Tr, Ul,
)

from web.config import catalog as C
from web.ui.cards import (
    _fmt_time, _highlight_parts, _row_date, _row_dept, _row_doc_no,
    _row_snippet, _row_status, _row_tier, _row_title, _row_url, _safe_url,
    result_card, format_source_tag, status_meta,
)



def _select_attrs():
    return {"hx-get": "/filters", "hx-target": "#filters", "hx-swap": "outerHTML",
            "hx-include": "#search-form input, #search-form select"}



def filters_fragment(values: dict):
    values = values if isinstance(values, dict) else {}
    raw_mode = str(values.get("mode") or "").strip()
    source = str(values.get("source") or "").strip()
    # 页面数据源下拉直接提交 source=single:<源>（无 mode 字段），
    # 面板层与 service.parse_search_form 保持同一归一规则，否则单源专属筛选不渲染。
    if source.startswith("single:"):
        source = source.split(":", 1)[1]
        if not raw_mode:
            raw_mode = "single"
    if raw_mode not in ("aggregate", "single"):
        raw_mode = "aggregate"
    mode = raw_mode
    if mode == "single" and source not in C.SOURCE_LABELS:
        source = next(iter(C.SOURCE_LABELS))

    source_select = Select(
        *[Option(label, value=("aggregate" if key == "aggregate" else "single:" + key),
                 selected="selected" if (mode == "aggregate" and key == "aggregate")
                 or (mode == "single" and source == key) else None)
          for key, label in C.COMMON_FILTERS["source"]["options"]],
        id="filter-source", name="source", cls="input", **_select_attrs(),
    )
    children = [
        Div(Label("数据源", cls="field-label", **{"for": "filter-source"}), source_select, cls="field"),
    ]
    # 统一筛选：范围、匹配、时效、排序、税种、文种、文号类型、日期（数据源已在上列）
    # 排序选项按源解析：单源若在 FILTER_SPECS 声明 sort（三源 --sort 按官方支持口径：
    # ctaxnews relevance+date / shui5/wechat relevance；chinatax / flk 按站点支持），
    # 公共区直接渲染源规格选项，避免出现源不支持或已移除的日期选项；源专属区不再重复渲染。
    sort_spec = None
    if mode == "single":
        sort_spec = next((s for s in C.FILTER_SPECS.get(source, []) if s["name"] == "sort"), None)
    for key in ("scope", "match", "expiry", "sort", "tax_type", "doc_type", "doc_no_type"):
        spec = sort_spec if (key == "sort" and sort_spec is not None) else C.COMMON_FILTERS[key]
        current = str(values.get(key) or "")
        fid = "filter-" + key
        control = Select(
            *[Option(opt_label, value=opt_value,
                     selected="selected" if opt_value == current else None)
              for opt_value, opt_label in spec["options"]],
            id=fid, name=key, cls="input",
        )
        children.append(Div(Label(spec["label"], cls="field-label", **{"for": fid}),
                            control, cls="field"))
    for key in ("date_from", "date_to"):
        fid = "filter-" + key
        children.append(Div(Label("起始日期" if key == "date_from" else "截止日期",
                                  cls="field-label", **{"for": fid}),
                            Input(type="date", id=fid, name=key,
                                  value=str(values.get(key) or ""), cls="input"),
                            cls="field"))
    if mode == "single":
        common_names = {"scope", "match", "expiry", "sort", "source", "date_from", "date_to"}
        for spec in C.FILTER_SPECS.get(source, []):
            if spec["name"] in common_names:
                continue
            current = str(values.get(spec["name"]) or "")
            fid = "filter-" + spec["name"]
            if spec["kind"] == "select":
                control = Select(
                    *[Option(opt_label, value=opt_value,
                             selected="selected" if opt_value == current else None)
                      for opt_value, opt_label in spec["options"]],
                    id=fid, name=spec["name"], cls="input",
                )
            elif spec["kind"] == "date":
                control = Input(type="date", id=fid, name=spec["name"], value=current, cls="input")
            else:
                control = Input(type="number", id=fid, name=spec["name"], value=current,
                                min=str(spec.get("min", 1)), max=str(spec.get("max", 100000)),
                                cls="input")
            children.append(Div(Label(spec["label"], cls="field-label", **{"for": fid}),
                                control, cls="field"))
    return Div(*children, id="filters", cls="filters")



def _guide_actions(*buttons):
    return Div(*buttons, cls="guide-actions")



def guide_panel(step, nature: str = "", keyword: str = ""):
    try:
        step = int(step)
    except (TypeError, ValueError):
        step = 1
    if step not in (1, 2, 3):
        step = 1
    valid_natures = {item["value"] for item in C.GUIDE_NATURES}
    if nature not in valid_natures:
        nature = "norm_text" if step in (2, 3) else ""
    plan = C.GUIDE_PLANS.get(nature, C.GUIDE_PLANS["norm_text"])
    keyword_value = (keyword or "").strip() or "增值税"
    nature_label = next((item["label"] for item in C.GUIDE_NATURES if item["value"] == nature), "")
    head = Header(
        H2("引导式提问", cls="guide-title"),
        Small(f"第 {step} / 3 步 · 判定问题性质与检索方向", cls="guide-step"),
        cls="guide-head",
    )
    if step == 1:
        radios = []
        selected = nature or "norm_text"
        for item in C.GUIDE_NATURES:
            radios.append(Label(
                Input(type="radio", name="nature", value=item["value"],
                      checked="checked" if item["value"] == selected else None),
                Span(item["label"], cls="radio-label"),
                Small(item["hint"], cls="radio-hint"),
                cls="radio-card",
            ))
        form = Form(
            Input(type="hidden", name="step", value="2"),
            Div(*radios, cls="radio-grid"),
            _guide_actions(Button("下一步", type="submit", cls="btn btn-primary")),
            id="guide-form", cls="guide-form",
            **{"hx-get": "/guide", "hx-target": "#guide-panel", "hx-swap": "outerHTML"},
        )
        return Section(head, form, id="guide-panel", cls="card guide-panel")
    if step == 2:
        form = Form(
            Input(type="hidden", name="step", value="3"),
            Input(type="hidden", name="nature", value=nature),
            Div(Label("检索关键词（可附文号或主题词）", cls="field-label"),
                Input(type="text", name="keyword", value=keyword_value, cls="input"),
                cls="field"),
            P(f"{nature_label}：{plan['hint']}", cls="guide-hint"),
            _guide_actions(
                Button("上一步", type="button", cls="btn btn-ghost",
                       **{"hx-get": "/guide?step=1", "hx-target": "#guide-panel",
                          "hx-swap": "outerHTML"}),
                Button("下一步", type="submit", cls="btn btn-primary"),
            ),
            id="guide-form", cls="guide-form",
            **{"hx-get": "/guide", "hx-target": "#guide-panel", "hx-swap": "outerHTML"},
        )
        return Section(head, form, id="guide-panel", cls="card guide-panel")
    # step 3
    back_href = "/guide?" + urlencode({"step": 2, "nature": nature, "keyword": keyword_value})
    back_btn = Button(
        "上一步", type="button", cls="btn btn-ghost",
        **{"hx-get": back_href, "hx-target": "#guide-panel", "hx-swap": "outerHTML"},
    )
    summary = Div(
        P(f"问题性质：{nature_label}", cls="guide-summary-line"),
        P(f"检索目标：{plan['label']}", cls="guide-target"),
        P(plan["hint"], cls="guide-hint"),
        cls="guide-summary",
    )
    if plan.get("mode") == "tool":
        tool = plan.get("tool") or "qrefund"
        form = Form(
            Input(type="hidden", name="nature", value=nature),
            Div(Label("商品代码", cls="field-label"),
                Input(type="text", name="code", value=keyword_value, cls="input"),
                cls="field"),
            Div(Label("商品名称（可选）", cls="field-label"),
                Input(type="text", name="name", value="", cls="input"),
                cls="field"),
            _guide_actions(
                back_btn,
                Button("生成搜索", type="submit", cls="btn btn-primary"),
            ),
            id="guide-form", cls="guide-form",
            **{"hx-post": f"/tool/{tool}", "hx-target": "#tool-result",
               "hx-swap": "outerHTML"},
        )
        return Section(head, summary, form, id="guide-panel", cls="card guide-panel")
    hidden = [
        Input(type="hidden", name="nature", value=nature),
        Input(type="hidden", name="mode", value=plan.get("mode", "aggregate")),
        Input(type="hidden", name="keyword", value=keyword_value),
    ]
    if plan.get("source"):
        hidden.append(Input(type="hidden", name="source", value=plan["source"]))
    form = Form(
        *hidden,
        _guide_actions(
            back_btn,
            Button("生成搜索", type="submit", cls="btn btn-primary"),
        ),
        id="guide-form", cls="guide-form",
        **{"hx-post": "/guide/apply", "hx-target": "#results", "hx-swap": "outerHTML"},
    )
    return Section(head, summary, form, id="guide-panel", cls="card guide-panel")


