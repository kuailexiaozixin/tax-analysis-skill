#!/usr/bin/env python3
"""离线排序评测四指标的回归夹具（三源「增值税」实测形态抽象，零网络）。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.core.ranking import dedup_title_date, rank_rows  # noqa: E402
from tests.eval.eval_source_ranking import (  # noqa: E402
    duplicate_rate, evaluate, tier_monotonicity, title_hit_rate_at_n,
    truncation_loss_at_n,
)


def _ctaxnews_upstream_rows():
    """按审查记录的实测形态：标题不命中排第 5、重复稿混入前十、日期非单调。"""
    data = [
        ("国家税务总局关于增值税一般纳税人登记管理办法的公告", "2026-12-12"),
        ("物流企业：享受优惠，莫忽视这3个税务风险点", "2026-12-23"),
        ("增值税留抵退税政策解读", "2026-12-20"),
        ("土地增值税清算管理规程", "2026-12-21"),
        ("增值税留抵退税政策解读", "2026-12-20"),
        ("增值税问答（一）", "2026-12-18"),
        ("物流企业：享受优惠，莫忽视这3个税务风险点", "2026-12-23"),
        ("增值税发票开具指引", "2026-12-15"),
        ("增值税小规模纳税人减免政策", "2026-12-14"),
        ("物流企业税务风险提示", "2026-12-22"),
        ("增值税申报表填写说明", "2026-12-11"),
        ("企业所得税年度汇算清缴", "2026-12-24"),
    ]
    return [{"title": t, "date": d, "snippet": "", "url": f"u{i}"} for i, (t, d) in enumerate(data)]


def _shui5_upstream_rows():
    return [
        {"title": "河南省税务局12366热线2026年11月热点问题", "date": "2026-12-23", "snippet": ""},
        {"title": "增值税政策解读", "date": "2026-12-20", "snippet": ""},
        {"title": "土地增值税清算有关事项", "date": "2026-12-22", "snippet": ""},
        {"title": "增值税问答", "date": "2026-12-25", "snippet": ""},
        {"title": "增值税发票管理", "date": "2026-12-19", "snippet": ""},
        {"title": "某省税务局社保费缴费提示", "date": "2026-12-24", "snippet": ""},
    ]


def _wechat_upstream_rows():
    """搜狗/元宝日期乱序形态。"""
    return [
        {"title": "增值税政策解读", "date": "2026-12-25", "account": "国家税务总局", "summary": ""},
        {"title": "增值税问答", "date": "2026-12-26", "account": "某实务号", "summary": ""},
        {"title": "土地增值税清算", "date": "2026-12-24", "account": "第一财经", "summary": ""},
        {"title": "物流企业税务风险点", "date": "2026-12-26", "account": "国家税务总局", "summary": ""},
        {"title": "增值税发票热点", "date": "2026-12-20", "account": "某实务号", "summary": ""},
    ]


def _assert_improvement(before, after, keyword, n=5):
    assert title_hit_rate_at_n(after, keyword, n) >= title_hit_rate_at_n(before, keyword, n)
    assert truncation_loss_at_n(after, keyword, n)["dropped_title_hits"] <= \
        truncation_loss_at_n(before, keyword, n)["dropped_title_hits"]
    assert duplicate_rate(after) <= duplicate_rate(before)
    rep = evaluate(before, after, keyword, n)
    assert rep["after"][f"title_hit_rate@{n}"] >= rep["before"][f"title_hit_rate@{n}"]


def test_ctaxnews_ranking_metrics():
    before = _ctaxnews_upstream_rows()
    after = rank_rows(dedup_title_date(before), "增值税")
    _assert_improvement(before, after, "增值税", 5)
    assert duplicate_rate(after) == 0.0
    assert title_hit_rate_at_n(after, "增值税", 5) == 1.0
    assert truncation_loss_at_n(after, "增值税", 5) == {"dropped": 5, "dropped_title_hits": 2}


def test_shui5_ranking_metrics():
    before = _shui5_upstream_rows()
    after = rank_rows(before, "增值税")
    _assert_improvement(before, after, "增值税", 3)
    assert title_hit_rate_at_n(after, "增值税", 3) == 1.0
    assert tier_monotonicity(after, "增值税") == 0


def test_wechat_ranking_metrics_and_date_order():
    before = _wechat_upstream_rows()
    after = rank_rows(before, "增值税")
    _assert_improvement(before, after, "增值税", 4)
    assert title_hit_rate_at_n(after, "增值税", 4) == 1.0
    assert tier_monotonicity(after, "增值税") == 0
