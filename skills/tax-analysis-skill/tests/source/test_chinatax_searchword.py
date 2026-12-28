#!/usr/bin/env python3
"""总局 search5 检索参数契约：关键词必须用 searchWord，keyword 会被上游忽略。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "search_source" / "chinatax"))
import js_templates as T


def test_search_uses_searchword_not_keyword():
    assert "searchWord: cfg.kw" in T._INP_SEARCH
    assert "URLSearchParams({siteCode: cfg.siteCode, keyword:" not in T._INP_SEARCH


def test_doc_lookup_uses_searchword():
    assert "searchWord: ''" in T._INP_DOC
