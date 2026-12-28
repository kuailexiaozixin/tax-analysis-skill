#!/usr/bin/env python3
"""多词检索词回退：整串 0 命中时逐词补查，仅保留所有词共现的行。

上游各站对空格串的分词支持不一，直接整串查询会把「离岸信托 个人所得税」
这类多主题检索误判为空；逐词补查并以共现过滤，可在不灌入无关命中的前提下
找回真实结果。
"""
from __future__ import annotations

import concurrent.futures
import re

_TEXT_KEYS = ("title", "snippet", "summary", "doc_no", "doc_num", "document_number",
              "content_text", "body", "abstract")


def query_terms(keyword: str) -> list[str]:
    return [t for t in re.split(r"\s+", str(keyword or "").strip()) if t]


def _row_text(row: dict) -> str:
    return " ".join(str(row.get(k) or "") for k in _TEXT_KEYS).lower()


def cooccur_rows(rows: list[dict], terms: list[str]) -> list[dict]:
    """仅保留所有检索词都在行文本中共现的记录；单词直接返回。"""
    if len(terms) < 2:
        return list(rows)
    return [r for r in rows if all(t.lower() in _row_text(r) for t in terms)]


def dedup_rows(rows: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in rows:
        key = str(r.get("uid") or r.get("url") or r.get("title") or "")
        if key and key not in seen:
            seen.add(key)
            out.append(r)
    return out


def term_fallback(rows: list[dict], keyword: str, query_fn) -> list[dict]:
    """整串 0 命中且含多个词时并发逐词补查，合并去重后按共现过滤。"""
    terms = query_terms(keyword)
    if rows or len(terms) < 2:
        return rows
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(terms)) as pool:
        parts = list(pool.map(query_fn, terms))
    return cooccur_rows(dedup_rows([r for part in parts for r in part]), terms)
