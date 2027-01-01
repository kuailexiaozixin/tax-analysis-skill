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



def _render_rows_table(rows) -> list:
    nodes = []
    for table in rows or []:
        table_rows = table.get("rows") if isinstance(table, dict) else table
        if not isinstance(table_rows, list):
            continue
        nodes.append(Div(*[Div(str(cell), cls="tool-row") for cell in table_rows],
                         cls="tool-table"))
    return nodes



_MAX_TOOL_ROWS = 20


def _render_record_rows(rows, total: int) -> list:
    """统一信封 rows（字典行）渲染：列名表头 + 前 N 行 + 总数提示，防大结果撑爆页面。"""
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        return []
    cols = [k for k in rows[0] if k not in ("uid", "source", "authority_tier")]
    lines = [" | ".join(cols)] + [
        " | ".join(str(r.get(c, "")) for c in cols) for r in rows[:_MAX_TOOL_ROWS]]
    note = f"共 {total} 条" + (f"，显示前 {_MAX_TOOL_ROWS} 条" if total > _MAX_TOOL_ROWS else "")
    return [Div(*[Div(line, cls="tool-row") for line in lines], cls="tool-table"),
            P(note, cls="tool-note")]


def tool_result_panel(out: dict):
    out = out if isinstance(out, dict) else {}
    tool = str(out.get("tool") or "")
    label = str(out.get("label") or C.ALL_LABELS.get(tool, tool or "业务工具"))
    ok = bool(out.get("ok"))
    data = out.get("data") if isinstance(out.get("data"), dict) else {}
    message = str(out.get("message") or "")
    fetched_at = out.get("fetched_at") or ""

    header = Header(
        H3(f"{label} · 查询结果", cls="tool-title"),
        format_source_tag(tool or "chinatax", fetched_at),
        cls="tool-head",
    )
    body: list = [header]
    if ok:
        title = str(data.get("title") or "")
        if title:
            body.append(P(f"页面：{title}", cls="tool-page-title"))
        filled = data.get("filled")
        if isinstance(filled, list) and filled:
            body.append(P("已填字段：" + "、".join(str(x) for x in filled), cls="tool-filled"))
        result_text = str(data.get("resultText") or "")
        if result_text:
            body.append(Div(*[P(line, cls="tool-result-line")
                              for line in result_text.splitlines() if line.strip()],
                            cls="tool-result-text"))
        tables = data.get("tables")
        if isinstance(tables, list) and tables:
            body.extend(_render_rows_table(tables))
        body.extend(_render_record_rows(
            data.get("rows"), int(data.get("site_total") or data.get("returned") or len(data.get("rows") or []))))
        note = str(data.get("note") or "")
        if note:
            body.append(P(note, cls="tool-note"))
        diagnosis = str(data.get("diagnosis") or "")
        if diagnosis:
            body.append(P(f"提示：{diagnosis}", cls="tool-diagnosis"))
        inputs = data.get("inputs")
        if isinstance(inputs, list) and inputs:
            body.append(P(f"页面表单要素：{len(inputs)} 项", cls="tool-inputs-count"))
        url = _safe_url(data.get("url"))
        if url:
            body.append(P(A("打开工具页面", href=url, target="_blank",
                            rel="noopener noreferrer", cls="btn btn-link"),
                          cls="tool-link-row"))
    else:
        body.append(P(message or "工具调用失败。", cls="notice notice-error"))
        retryable = bool(out.get("retry")) or str(out.get("status") or "") in (
            "shell_unavailable", "timeout", "network_error", "upstream_bug",
            "parse_error", "partial",
        )
        if retryable:
            body.append(Div(
                Button("重试工具", type="button", id="tool-retry", cls="btn btn-retry",
                       **{"hx-post": f"/tool/{tool}", "hx-include": "#tool-form input",
                          "hx-target": "#tool-result", "hx-swap": "outerHTML"}),
                cls="retry-row",
            ))
    if data:
        body.append(Details(Summary("原始回执"),
                            Pre(json.dumps(data, ensure_ascii=False, indent=2)),
                            cls="raw-receipt"))
    body.append(P(C.DISCLAIMER, cls="disclaimer"))
    return Div(*body, id="tool-result", cls="card tool-result")



