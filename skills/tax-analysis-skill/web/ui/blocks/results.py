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



def _tax_note(tax: dict | None):
    if not tax or not isinstance(tax, dict):
        return None
    bits = [Span("税种归一：", cls="tax-label"), Strong(str(tax.get("type") or ""))]
    alias = str(tax.get("matched_alias") or "")
    if alias:
        bits.append(Span(f"（命中别名：{alias}）", cls="tax-alias"))
    parent = str(tax.get("parent_law") or "")
    if parent:
        bits.append(Span(f" · 母法参考：{parent}", cls="tax-parent"))
    return Div(*bits, cls="tax-norm")



def _source_summary(outcome: dict):
    """源标签：默认聚合展示全部，点击某一源只显示该源结果。"""
    summary = outcome.get("source_summary") if isinstance(outcome.get("source_summary"), dict) else {}
    items = [Button("全部", type="button", cls="source-chip is-active",
                    **{"data-filter-source": "all"})]
    if summary:
        for src, count in summary.items():
            label = C.ALL_LABELS.get(src, src)
            items.append(Button(f"{label}：{count} 条", type="button", cls="source-chip",
                                **{"data-filter-source": src}))
    else:
        for src in outcome.get("ok_sources") or []:
            items.append(Button(C.ALL_LABELS.get(src, src), type="button", cls="source-chip",
                                **{"data-filter-source": src}))
    return Div(Span("来源命中：", cls="summary-label"), *items, cls="source-summary")



def _failed_sources(outcome: dict, job: str = ""):
    failed = outcome.get("failed_sources") or []
    if not failed:
        return None
    buttons = []
    for src in failed:
        label = C.ALL_LABELS.get(src, src)
        if job:
            buttons.append(Button(
                f"{label} · 重试该源", type="button", cls="source-chip source-chip-failed",
                **{"data-retry-source": src, "hx-post": "/retry-source",
                   "hx-vals": json.dumps({"job": job, "source": src}, ensure_ascii=False),
                   "hx-target": "#results", "hx-swap": "none"},
            ))
        else:
            buttons.append(Span(label, cls="source-chip source-chip-failed"))
    return Div(Span("未取到：", cls="summary-label"), *buttons, cls="failed-sources")



def _summary_block(outcome: dict, job: str = "", *, empty: bool = False,
                   pending: list[str] | None = None):
    """计数与源标签独立容器：逐源增量到达时仅 OOB 更新此处，不重建结果列表。"""
    total = int(outcome.get("total") or len(outcome.get("rows") or []))
    message = str(outcome.get("message") or "")
    diagnosis = str(outcome.get("diagnosis") or "")
    bits = [P(f"未检索到匹配结果（0 条）。{message}".strip() if empty else f"共 {total} 条",
              cls="notice" if empty else "results-count")]
    src_node = _source_summary(outcome)
    if src_node is not None:
        bits.append(src_node)
    fail_node = _failed_sources(outcome, job)
    if fail_node is not None:
        bits.append(fail_node)
    pending_nodes = [Span(f"{C.ALL_LABELS.get(s, s)}：检索中…", cls="source-chip")
                     for s in (pending or [])]
    if pending_nodes:
        bits.append(Div(Span("取数中：", cls="summary-label"), *pending_nodes, cls="failed-sources"))
    if message and not empty:
        bits.append(P(message, cls="notice"))
    if diagnosis:
        bits.append(P(f"诊断：{diagnosis}", cls="diagnosis"))
    return Div(*bits, id="results-summary")



def results_list_fragment(rows: list[dict], start_index: int = 0,
                           keyword: str = "", fetched_at: str = "", indices=None):
    """逐源增量卡片片段：按后端稳定排序位次给定 data-order，供 OOB beforeend 追加。"""
    return Div(*[result_card(row, (indices[i] if indices else start_index + i),
                             keyword=keyword, fetched_at=fetched_at)
                 for i, row in enumerate(rows)])



def results_panel(outcome: dict, job: str = ""):
    outcome = outcome if isinstance(outcome, dict) else {}
    kind = outcome.get("kind") or "results"
    mode_label = outcome.get("mode_label") or C.MODE_LABELS.get(outcome.get("mode"), "")
    keyword = str(outcome.get("keyword") or "")
    fetched_at = outcome.get("fetched_at") or ""
    rows = outcome.get("rows") if isinstance(outcome.get("rows"), list) else []
    message = str(outcome.get("message") or "")
    diagnosis = str(outcome.get("diagnosis") or "")

    if kind in ("error", "validation_error"):
        heading = "输入有误" if kind == "validation_error" else "检索未完成"
    elif kind == "empty":
        heading = "未检索到匹配结果"
    else:
        heading = "检索结果"

    head_bits = [H2(heading, cls="results-title")]
    scope = " · ".join(x for x in (mode_label, outcome.get("source_label") or "", keyword) if x)
    if scope:
        head_bits.append(P(scope, cls="results-scope"))
    header = Header(*head_bits, cls="results-head")

    body: list = [header]
    tax_node = _tax_note(outcome.get("tax"))
    if tax_node is not None:
        body.append(tax_node)

    if kind == "results":
        body.append(_summary_block(outcome, job))
        if rows:
            body.append(Div(
                *[result_card(row, i, keyword=keyword, fetched_at=fetched_at)
                  for i, row in enumerate(rows)],
                id="results-list", cls="results-list", **{"data-page-size": "10"},
            ))
            body.append(Nav(id="results-pager", cls="results-pager",
                            **{"aria-label": "结果分页"}))
    elif kind == "empty":
        body.append(_summary_block(outcome, job, empty=True))
        raw = outcome.get("raw_filters") or {}
        relax = []
        if raw.get("scope") != "fulltext":
            relax.append(Button(
                "全文检索", type="button", cls="btn btn-ghost",
                **{"hx-post": "/search",
                   "hx-include": "#search-form input, #search-form select",
                   "hx-vals": json.dumps({"scope": "fulltext"}, ensure_ascii=False),
                   "hx-target": "#results", "hx-swap": "outerHTML"},
            ))
        if raw.get("date_from") or raw.get("date_to"):
            relax.append(Button(
                "放宽日期", type="button", cls="btn btn-ghost",
                **{"hx-post": "/search",
                   "hx-include": "#search-form input, #search-form select",
                   "hx-vals": json.dumps({"date_from": "", "date_to": ""}, ensure_ascii=False),
                   "hx-target": "#results", "hx-swap": "outerHTML"},
            ))
        if relax:
            body.append(Div(Span("放宽检索：", cls="summary-label"), *relax,
                            cls="relax-row"))
        if diagnosis:
            body.append(P(f"诊断：{diagnosis}", cls="diagnosis"))
    else:
        if message:
            body.append(P(message, cls="notice notice-error"))
        if diagnosis:
            body.append(P(f"诊断：{diagnosis}", cls="diagnosis"))
        fail_node = _failed_sources(outcome)
        if fail_node is not None:
            body.append(fail_node)
        if kind == "error" and outcome.get("retry"):
            body.append(Div(
                Button("重试搜索", type="button", id="search-retry", cls="btn btn-retry",
                       **{"hx-post": "/search", "hx-include": "#search-form input, #search-form select",
                          "hx-target": "#results", "hx-swap": "outerHTML"}),
                cls="retry-row",
            ))

    body.append(P(C.DISCLAIMER, cls="disclaimer"))
    return Section(*body, id="results", cls="card results-panel")



