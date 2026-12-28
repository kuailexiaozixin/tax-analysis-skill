#!/usr/bin/env python3
"""统一筛选：结果层按范围/匹配/时效/税种/文种/文号/日期筛选，纯派生、全源一致。

排序不在本层：单源由源端 --sort（scripts.core.ranking.SORT_CHOICES，不含日期）决定，
聚合由 scripts.aggregate.aggregator.sort_rows 统一排序；本层只保序、不消费 sort。

地域件不作结果层筛选：广东省税务局（local_tax）已作独立备用源由取数层直接取数，
结果层不另设省份筛选，也不按省名做文本匹配（会误删标题/摘要不含省名的合法地方件）。"""
from __future__ import annotations

import re

from scripts.aggregate import classify as _TT
from scripts.core._common import SOURCES as _SOURCES, canonical_status, clean_date
from scripts.aggregate.aggregator import field


def _date(row: dict) -> str:
    return clean_date(field(row, "date", "publishDate", "publishedTimeStr", "gbrq", "日期"),
                      require_full=True)


def _text(row: dict) -> str:
    return " ".join(field(row, k) for k in (
        "title", "snippet", "summary", "department", "authority", "doc_no", "doc_num"))


def _doc_no(row: dict) -> str:
    return field(row, "doc_no", "doc_num", "document_number")


def _doc_type(row: dict) -> str:
    return field(row, "label", "category", "effect_level", "law_type", "type")


_OFFICIAL_MARK = re.compile(r"政策解读|解读|答记者问|政策问答")
_OFFICIAL_SOURCES = tuple(k for k, v in _SOURCES.items() if v.official_interpretation)


def is_official_interpretation(row: dict) -> bool:
    """官方解读：仅真实官方渠道（总局/财政部/法规库）且显式解读标记，不引入搜索引擎抓取。"""
    if str(row.get("source") or "") not in _OFFICIAL_SOURCES:
        return False
    if str(row.get("column") or "") == "政策解读":
        return True
    if str(row.get("source") or "") == "mof" and "zhengcejiedu" in str(row.get("url") or ""):
        return True
    text = " ".join(str(row.get(k) or "") for k in ("title", "url", "column", "label", "source_type"))
    return bool(_OFFICIAL_MARK.search(text))


def apply_filters(rows, filters: dict | None, keyword: str = "") -> list[dict]:
    f = filters or {}
    kw = str(keyword or "").strip()
    scope = f.get("scope") or ""
    match = f.get("match") or ""
    expiry = f.get("expiry") or ""
    tax_type = f.get("tax_type") or ""
    doc_type = f.get("doc_type") or ""
    doc_no_type = f.get("doc_no_type") or ""
    date_from = f.get("date_from") or ""
    date_to = f.get("date_to") or ""
    terms = [t for t in re.split(r"\s+", kw) if t]

    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        hay = (str(row.get("title") or "") if scope == "title" else _text(row))
        if kw and (match or scope == "title"):
            hit = (kw.lower() in hay.lower()) if match == "exact" else all(t.lower() in hay.lower() for t in terms)
            if not hit:
                continue
        if expiry and canonical_status(field(row, "status") or field(row, "status_raw")) != expiry:
            continue
        if tax_type:
            aliases = _TT.TAX_TYPES.get(tax_type, {}).get("aliases", [tax_type])
            if not any(a in _text(row) for a in aliases):
                continue
        if doc_type and doc_type not in _doc_type(row):
            continue
        if doc_no_type and doc_no_type not in _doc_no(row):
            continue
        d = _date(row)
        if date_from and (not d or d < date_from):
            continue
        if date_to and (not d or d > date_to):
            continue
        out.append(row)
    return out
