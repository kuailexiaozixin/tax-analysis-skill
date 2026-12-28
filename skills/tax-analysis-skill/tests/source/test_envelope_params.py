#!/usr/bin/env python3
"""输出信封收敛 + 检索参数放开的契约测试。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "search_source"))
sys.path.insert(0, str(ROOT))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


flk = _load("flk_ep", ROOT / "search_source" / "flk" / "fetch.py")
C = _load("common_ep", ROOT / "scripts" / "core" / "_common.py")


# ── §3.1 信封收敛 ──
def test_finalize_unified_schema():
    """finalize 补全统一信封字段：schema_version/fetched_at/status/rows/provenance/source。"""
    data = {"rows": [{"title": "法"}], "status": "ok"}
    C.finalize(data, "flk", "search")
    for k in ("schema_version", "fetched_at", "status", "source", "authority_tier", "provenance", "returned", "ok"):
        assert k in data, f"缺字段 {k}"
    assert data["source"] == "flk"
    assert data["returned"] == 1


# ── §3.2 flk 参数放开 ──
def test_build_body_fulltext():
    """--fulltext 直接 searchRange=2（不经两阶段）。"""
    b = flk.build_search_body("增值税", False, 1, 20, fulltext=True)
    assert b["searchRange"] == 2


def test_build_body_date_range():
    """--from/--to 写入 gbrq 公布日期区间。"""
    b = flk.build_search_body("增值税", False, 1, 20, date_from="2024-01-01", date_to="2024-12-31")
    assert b["gbrq"] == ["2024-01-01", "2024-12-31"]


def test_build_body_single_side_date_pairs_upper_bound():
    """单边 --from/--to 补全成对区间，避免站点报系统异常。"""
    b1 = flk.build_search_body("增值税", False, 1, 20, date_from="2024-01-01")
    assert b1["gbrq"] == ["2024-01-01", "2099-12-31"]
    b2 = flk.build_search_body("增值税", False, 1, 20, date_to="2024-12-31")
    assert b2["gbrq"] == ["1900-01-01", "2024-12-31"]


def test_build_body_default_unchanged():
    """默认参数不变：searchRange=1、gbrq 空。"""
    b = flk.build_search_body("增值税", False, 1, 20)
    assert b["searchRange"] == 1 and b["gbrq"] == []


def test_preview_derivation():
    """条文预览：从正文派生条文数、编号制式、前若干条（纯派生）。"""
    body = "第一条 为了规范增值税\n第二条 纳税人包括\n第三条 税率"
    pv = flk.derive_preview(body)
    assert pv["article_count"] == 3
    assert pv["numbering_pattern"] == "chinese"
    assert len(pv["first_articles"]) == 3


def test_preview_numbering_arabic_and_unknown():
    """编号制式区分中文、阿拉伯与无条文。"""
    ar = flk.derive_preview("第1条 总则\n第2条 纳税义务")
    assert ar["numbering_pattern"] == "arabic" and ar["article_count"] == 2
    un = flk.derive_preview("本法规无分条正文")
    assert un["numbering_pattern"] == "unknown" and un["article_count"] == 0


def test_build_body_sort():
    """--sort 参数化 orderByParam：date=日期降序、relevance=相关度。"""
    b_date = flk.build_search_body("增值税", False, 1, 20, sort="date")
    assert b_date["orderByParam"] == {"order": "-1", "sort": "gbrq"}
    b_rel = flk.build_search_body("增值税", False, 1, 20, sort="relevance")
    assert b_rel["orderByParam"] == {"order": "", "sort": ""}
    assert flk.build_search_body("增值税", False, 1, 20)["orderByParam"] == b_date["orderByParam"]
