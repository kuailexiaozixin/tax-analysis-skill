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



def detail_panel(info: dict):
    info = info if isinstance(info, dict) else {}
    source = str(info.get("source") or "")
    title = str(info.get("title") or "（无标题）")
    doc_no = str(info.get("doc_no") or "")
    date = str(info.get("date") or "")
    department = str(info.get("department") or "")
    snippet = str(info.get("snippet") or "")
    status_val = info.get("status") or info.get("status_raw") or ""
    sm = status_meta(status_val)
    tier = str(info.get("tier") or C.SOURCE_TIERS.get(source, ""))
    raw_url = str(info.get("url") or "")
    safe_url = _safe_url(raw_url)
    read_ok = bool(info.get("read_ok"))
    body_text = str(info.get("body") or "")
    read_message = str(info.get("read_message") or "")
    fetched_at = info.get("fetched_at") or ""

    header = Div(
        H2(title, cls="detail-title"),
        Button("← 返回检索结果", type="button", cls="btn btn-close",
               **{"data-close-detail": "1", "aria-label": "返回检索结果"}),
        cls="detail-head",
    )
    tags = Div(
        format_source_tag(source, fetched_at),
        Span(sm["label"], cls=f"badge {sm['cls']}"),
        cls="detail-tags",
    )
    meta_bits = []
    if doc_no:
        meta_bits.append(Span(f"文号：{doc_no}", cls="meta-item"))
    if date:
        meta_bits.append(Span(f"日期：{date}", cls="meta-item"))
    if department:
        meta_bits.append(Span(f"机关：{department}", cls="meta-item"))
    meta = Div(*meta_bits, cls="result-meta") if meta_bits else None

    tabs = Nav(
        Button("结论", type="button", cls="detail-tab is-active",
               **{"data-detail-tab": "conclusion"}),
        Button("政策依据", type="button", cls="detail-tab",
               **{"data-detail-tab": "basis"}),
        Button("限制与风险", type="button", cls="detail-tab",
               **{"data-detail-tab": "risk"}),
        Button("原文正文", type="button", cls="detail-tab",
               **{"data-detail-tab": "text"}),
        cls="detail-tabs",
    )

    raw_note = str(info.get("status_raw") or "").strip()
    conclusion = Div(
        H3("结论", cls="detail-section-title"),
        P(f"当前时效：{sm['label']}" + (f"（原始标注：{raw_note}）" if raw_note else ""),
          cls="detail-status"),
        P(f"来源：{C.ALL_LABELS.get(source, source or '未知来源')}。",
          cls="detail-origin"),
        P("本页仅呈现实时检索到的依据线索；请结合问题性质、适用主体、期间与地域，"
          "对照官方原文逐条核对后形成结论。", cls="detail-conclusion-note"),
        id="detail-pane-conclusion", cls="detail-tab-panel is-active",
        **{"data-detail-panel": "conclusion"},
    )
    basis_bits = [H3("政策依据", cls="detail-section-title"),
                  P(f"标题：{title}", cls="detail-basis-line")]
    if doc_no:
        basis_bits.append(P(f"文号：{doc_no}", cls="detail-basis-line"))
    if date:
        basis_bits.append(P(f"日期：{date}", cls="detail-basis-line"))
    if department:
        basis_bits.append(P(f"发布机关：{department}", cls="detail-basis-line"))
    if snippet:
        basis_bits.append(P(f"摘要：{snippet}", cls="detail-basis-snippet"))
    if safe_url:
        basis_bits.append(P(f"原文地址：{safe_url}", cls="detail-link-row"))
    basis = Div(*basis_bits, id="detail-pane-basis", cls="detail-tab-panel",
                **{"data-detail-panel": "basis"})
    risk = Div(
        H3("限制与风险", cls="detail-section-title"),
        Ul(
            Li("本页只呈现实时检索到的公开依据，不替代主管机关口径或专业意见。"),
            Li("适用条件、例外与期间以现行原文为准；已废止、已修改或尚未生效的依据不得直接作为现行依据。"),
            Li("若原文正文读取失败、内容不完整或存在时效疑问，请打开官方原文逐条核对。"),
        ),
        id="detail-pane-risk", cls="detail-tab-panel", **{"data-detail-panel": "risk"},
    )
    text_bits = [H3("原文正文", cls="detail-section-title")]
    if read_ok and body_text.strip():
        paragraphs = [P(line, cls="detail-body-paragraph")
                      for line in body_text.splitlines() if line.strip()]
        text_bits.append(Div(*paragraphs, cls="detail-body"))
    else:
        text_bits.append(P(read_message or "未能读取原文正文，请打开官方原文核对。",
                           cls="notice notice-error"))
    if safe_url:
        text_bits.append(P(f"原文地址：{safe_url}", cls="detail-link-row"))
    else:
        text_bits.append(P("链接无效，无法打开官方原文。", cls="notice"))
    text_pane = Div(*text_bits, id="detail-pane-text", cls="detail-tab-panel",
                    **{"data-detail-panel": "text"})

    return Section(
        header, tags, meta, tabs, conclusion, basis, risk, text_pane,
        P(C.DISCLAIMER, cls="disclaimer"),
        id="detail-panel", cls="card detail-panel",
        **{"data-source": source},
    )



