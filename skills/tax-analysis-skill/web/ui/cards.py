#!/usr/bin/env python3
"""Web 展示组件：来源标签、时效徽章、结果卡片、详情/工具/健康/引导片段。"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urlparse

from fasthtml.common import (
    A, Article, Aside, Button, Details, Div, Footer, Form, H2, H3, Header, Input,
    Label, Li, Main, Mark, Nav, Option, P, Pre, Section, Select, Small, Span,
    Strong, Summary, Table, Tbody, Td, Th, Thead, Tr, Ul,
)

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from scripts.core._common import canonical_status # noqa: E402

from web.config import catalog as C

_STATUS_LABELS = {
    "valid": "现行有效", "revised": "已修改", "repealed": "已废止",
    "not_yet_effective": "尚未生效", "unknown": "时效未标注",
}
# 依据层级：只认上游显式标注的规范层级，不凭来源或文号臆造。
_HIERARCHY_KEYS = ("effect_level", "lawType", "law_type", "effectLevel", "category", "doc_type")
_HIERARCHY_LABELS = {
    "法律": "法律", "行政法规": "行政法规", "司法解释": "司法解释",
    "国务院文件": "国务院文件", "税务部门规章": "部门规章", "部门规章": "部门规章",
    "税务规范性文件": "规范性文件", "规范性文件": "规范性文件",
    "财税文件": "财税文件", "其他文件": "其他文件",
    "有关法律问题和重大问题的决定（部分）": "法律（决定）",
}


def hierarchy_meta(row: dict) -> dict:
    """依据层级徽章：显式上游层级 → 实务参考 → 未标注（不臆造）。"""
    row = row if isinstance(row, dict) else {}
    for key in _HIERARCHY_KEYS:
        label = _HIERARCHY_LABELS.get(str(row.get(key) or "").strip())
        if label:
            return {"label": label}
    if str(row.get("source_type") or "") == "practice":
        return {"label": "实务参考（非法规）"}
    return {"label": "依据层级未标注"}


def _fmt_time(value) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return raw[:16]



def format_source_tag(source: str, fetched_at: str = ""):
    label = C.ALL_LABELS.get(source, "") or source or "未知来源"
    return Span(Span(f"来源：{label}", cls="source-name"), cls="source-tag")



def status_meta(value) -> dict:
    """时效徽章归口底座 canonical_status，与筛选口径及结果行状态同源。"""
    key = canonical_status(value)
    return {"key": key, "label": _STATUS_LABELS[key], "cls": f"status-{key}"}



def _safe_url(url) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    try:
        parsed = urlparse(text)
    except (ValueError, TypeError):
        return ""
    if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
        return text
    return ""



def _highlight_parts(text, keyword) -> list:
    raw = str(text or "")
    kw = str(keyword or "").strip()
    if not raw or not kw:
        return [raw] if raw else []
    low, klow = raw.lower(), kw.lower()
    parts: list = []
    pos = 0
    while True:
        hit = low.find(klow, pos)
        if hit < 0:
            break
        if hit > pos:
            parts.append(raw[pos:hit])
        parts.append(Mark(raw[hit:hit + len(kw)]))
        pos = hit + len(kw)
    if pos < len(raw):
        parts.append(raw[pos:])
    return parts or [raw]



def _row_title(row: dict) -> str:
    return str(row.get("title") or row.get("name") or "（无标题）")



def _row_url(row: dict) -> str:
    return str(row.get("url") or row.get("detailUrl") or row.get("detail_url") or "")



def _row_date(row: dict) -> str:
    return str(row.get("date") or row.get("publishDate") or row.get("publish_date")
               or row.get("publish_time") or "")



def _row_doc_no(row: dict) -> str:
    return str(row.get("doc_no") or row.get("doc_num") or row.get("doc_no_norm") or "")



def _row_snippet(row: dict) -> str:
    return str(row.get("snippet") or row.get("summary") or "")



def _row_status(row: dict):
    return row.get("status") or row.get("status_raw") or row.get("statusMark") or ""



def _row_publish(row: dict) -> str:
    for k in ("publishDate", "date", "gbrq", "publishedTimeStr", "writtendate", "公布日期"):
        if row.get(k):
            return str(row[k])[:10]
    return ""


def _row_effective(row: dict) -> str:
    for k in ("effective_date", "effectiveDate", "sxrq", "施行日期"):
        if row.get(k):
            return str(row[k])[:10]
    return ""


def _row_dept(row: dict) -> str:
    return str(row.get("department") or row.get("authority") or row.get("issuer")
               or row.get("source_name") or row.get("account") or "")



def _row_tier(row: dict) -> str:
    return str(row.get("authority_tier") or row.get("tier") or "")



def result_card(row: dict, idx: int, keyword: str = "", fetched_at: str = ""):
    row = row if isinstance(row, dict) else {}
    source = str(row.get("source") or "")
    raw_url = _row_url(row)
    safe_url = _safe_url(raw_url)
    tier = _row_tier(row) or C.SOURCE_TIERS.get(source, "")
    sm = status_meta(_row_status(row))
    title = _row_title(row)
    snippet = _row_snippet(row)
    doc_no, date, effective, dept = _row_doc_no(row), _row_publish(row), _row_effective(row), _row_dept(row)

    detail_params = {
        "source": source, "url": raw_url, "title": title, "doc_no": doc_no,
        "date": date, "status": str(row.get("status") or ""),
        "status_raw": str(row.get("status_raw") or ""), "tier": tier,
        "department": dept, "snippet": snippet,
        "publishDate": date, "effectiveDate": effective,
    }
    if keyword:
        detail_params["keyword"] = keyword
    detail_params["source"] = source
    original_href = "/original?" + urlencode(detail_params)

    from web.core.filters import is_official_interpretation
    verified_by = str(row.get("verified_by") or "").strip()
    hm = hierarchy_meta(row)
    head = Div(
        format_source_tag(source, fetched_at),
        Span(sm["label"], cls=f"badge {sm['cls']}"),
        Span(f"依据层级：{hm['label']}", cls="badge badge-level"),
        Span("官方解读", cls="badge badge-official")
        if is_official_interpretation(row) else None,
        Span(verified_by, cls="verified-note") if verified_by else None,
        cls="card-head",
    )
    title_parts = _highlight_parts(title, keyword)
    title_node = A(*title_parts, href=original_href,
                   **{"data-open-original": "1"}, cls="result-title")
    meta_bits = []
    if doc_no:
        meta_bits.append(Span(f"文号：{doc_no}", cls="meta-item"))
    if date:
        meta_bits.append(Span(f"公布：{date}", cls="meta-item"))
    if effective:
        meta_bits.append(Span(f"施行：{effective}", cls="meta-item"))
    if dept:
        meta_bits.append(Span(f"发布部门：{dept}", cls="meta-item"))
    meta = Div(*meta_bits, cls="result-meta") if meta_bits else None
    snippet_node = P(*_highlight_parts(snippet, keyword), cls="result-snippet") if snippet else None

    actions = []
    if safe_url:
        actions.append(A("原文", href=original_href,
                         **{"data-open-original": "1"}, cls="btn btn-link"))
    return Article(
        head,
        H3(title_node, cls="result-heading"),
        meta,
        snippet_node,
        Div(*actions, cls="card-actions"),
        id=f"result-card-{idx}", cls="result-card",
        **{"data-idx": str(idx), "data-order": str(idx), "data-source": source,
           "data-original": original_href,
           "data-doc-no": doc_no,
           "data-status": sm["key"],
           "data-hierarchy": hm["label"],
           "data-enrich-url": str(row.get("enrich_url") or "")},
    )


