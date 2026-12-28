#!/usr/bin/env python3
"""chinatax 排序参数：--sort 映射为 search5 的 orderBy 码值。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "search_source"))
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("ct", ROOT / "search_source" / "chinatax" / "fetch.py")
F = importlib.util.module_from_spec(spec)
sys.modules["ct"] = F
spec.loader.exec_module(F)


def test_sort_orderby_map():
    # 码值来自 search5 实测：1 日期降序 / 3 日期升序 / 2 按类别 / 5 相关度。
    assert F.SORT_ORDERBY == {"date": "1", "date_asc": "3", "category": "2", "relevance": "5"}


def test_orderby_in_js_is_parameterized():
    js = F._INP_SEARCH
    assert "cfg.orderBy" in js
    assert "orderBy: '1'" not in js
