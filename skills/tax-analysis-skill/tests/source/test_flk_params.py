#!/usr/bin/env python3
"""flk 检索参数：时效筛选与全文回退的请求体构造契约。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "search_source"))
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("flk_fetch", ROOT / "search_source" / "flk" / "fetch.py")
F = importlib.util.module_from_spec(spec)
sys.modules["flk_fetch"] = F
spec.loader.exec_module(F)


def test_status_code_map():
    assert F.STATUS_CODE_MAP["现行有效"] == "3"
    assert F.STATUS_CODE_MAP["已废止"] == "1"
    assert F.STATUS_CODE_MAP["已修改"] == "2"
    assert F.STATUS_CODE_MAP["尚未生效"] == "4"


def test_build_body_default_all_status():
    body = F.build_search_body("增值税", exact=False, page=1, size=20, status="", search_range=1)
    assert body["sxx"] == []
    assert body["searchRange"] == 1
    assert body["searchContent"] == "增值税"
    assert body["searchType"] == 2  # 模糊


def test_build_body_status_filter():
    body = F.build_search_body("增值税", False, 1, 20, status="现行有效", search_range=1)
    assert body["sxx"] == ["3"]


def test_build_body_exact_and_fulltext():
    body = F.build_search_body("增值税法", True, 1, 20, "", search_range=2)
    assert body["searchType"] == 1  # 精确
    assert body["searchRange"] == 2  # 全文


def test_need_fulltext_fallback():
    assert F.need_fulltext_fallback({"total": 0, "rows": []}) is True
    assert F.need_fulltext_fallback({"total": 5, "rows": []}) is True  # 静默零
    assert F.need_fulltext_fallback({"total": 8, "rows": [1]}) is False
