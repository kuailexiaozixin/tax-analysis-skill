#!/usr/bin/env python3
"""税务总局检索主接口失败时的栏目清单兜底契约。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "search_source"))
sys.path.insert(0, str(ROOT))
_spec = importlib.util.spec_from_file_location(
    "chinatax_fetch", ROOT / "search_source" / "chinatax" / "fetch.py")
F = importlib.util.module_from_spec(_spec)
sys.modules["chinatax_fetch"] = F
_spec.loader.exec_module(F)


def test_fallback_channels_configured():
    """兜底频道已配置且为稳定哈希 ID。"""
    assert len(F.FALLBACK_CHANNELS) >= 3
    for name, cid in F.FALLBACK_CHANNELS.items():
        assert isinstance(name, str) and name
        assert len(cid) == 32 and all(c in "0123456789abcdef" for c in cid)


def test_should_fallback_only_on_retryable_network_error():
    """仅主接口可重试网络错误触发兜底；正常/空结果不触发。"""
    assert F._should_fallback({"status": "network_error", "errors": [{"retryable": True}]}) is True
    assert F._should_fallback({"status": "network_error", "errors": [{"retryable": False}]}) is False
    assert F._should_fallback({"status": "ok", "rows": [{"title": "x"}]}) is False
    assert F._should_fallback({"status": "empty_confirmed", "rows": []}) is False


def test_merge_fallback_marks_provenance():
    """兜底结果并入主结果后去重，并在 provenance 标注 fallback 来源。"""
    primary = {"status": "ok", "rows": [{"uid": "chinatax:1", "title": "增值税暂行条例"}],
               "provenance": {"endpoint": "search5"}}
    fallback = {"status": "ok", "rows": [
        {"uid": "chinatax:1", "title": "增值税暂行条例"},  # 重复，应去重
        {"uid": "chinatax:2", "title": "增值税专用发票规定"}]}
    merged = F._merge_fallback(primary, fallback)
    assert len(merged["rows"]) == 2
    assert {r["uid"] for r in merged["rows"]} == {"chinatax:1", "chinatax:2"}
    assert merged["provenance"]["fallback"] is True
    assert any(w.get("code") == "fallback_used" for w in merged["warnings"])
