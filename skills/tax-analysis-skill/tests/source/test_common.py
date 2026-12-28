#!/usr/bin/env python3
"""统一信封与状态映射的契约测试。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "search_source"))
from scripts.core import _common as C


def test_clean_date_formats():
    assert C.clean_date("2026-12-14") == "2026-12-14"
    assert C.clean_date("2026/12/14") == "2026-12-14"
    assert C.clean_date("2026年12月14日") == "2026-12-14"
    assert C.clean_date("20261214") == "2026-12-14"
    assert C.clean_date("2026-1-4") == "2026-01-04"
    assert C.clean_date("") == ""
    assert C.clean_date(None) == ""


def test_canonical_status_five_states():
    assert C.canonical_status("现行有效") == "valid"
    assert C.canonical_status("全文废止") == "repealed"
    assert C.canonical_status("条款失效") == "revised"
    assert C.canonical_status("尚未生效") == "not_yet_effective"
    # 已归一英文规范值再次归一须保持稳定（与旧 classify.canonical_status 行为对齐）
    for canonical in C.CANONICAL_STATUSES:
        if canonical != "unknown":
            assert C.canonical_status(canonical) == canonical
    assert C.canonical_status("") == "unknown"
    assert C.canonical_status("某种未知标注") == "unknown"


def test_status_exit_meaning_consistent():
    assert set(C.STATUS_EXIT) == set(C.STATUS_MEANING)
    assert C.STATUS_EXIT["ok"] == 0
    assert C.STATUS_EXIT["empty_confirmed"] == 0
    assert C.STATUS_EXIT["shell_unavailable"] == 10
    assert C.STATUS_EXIT["needs_human"] == C.STATUS_EXIT["blocked_antibot"] == 4


def test_finalize_envelope():
    data = {"rows": [{"title": "a"}, {"title": "b"}], "status": "ok"}
    code = C.finalize(data, "testsrc", "search")
    assert code == 0
    assert data["source"] == "testsrc"
    assert data["mode"] == "search"
    assert data["schema_version"] == C.SCHEMA_VERSION
    assert data["returned"] == 2
    assert "fetched_at" in data
