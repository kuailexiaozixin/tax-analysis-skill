#!/usr/bin/env python3
"""统一筛选契约：范围/匹配/时效/排序/数据源/日期（结果层不另设省份筛选，地域件由 local_tax 独立源取数）。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from web import catalog as C
from web import filters as F


def _rows():
    return [
        {"source": "flk", "title": "中华人民共和国增值税法", "snippet": "销售货物",
         "date": "2024-12-25", "status": "valid", "department": "全国人大常委会", "authority_tier": "T1"},
        {"source": "chinatax", "title": "国家税务总局广东省税务局关于增值税的公告",
         "snippet": "进项税额", "date": "2023-06-01", "status": "revised",
         "department": "国家税务总局广东省税务局", "authority_tier": "T1"},
        {"source": "shui5", "title": "增值税实务解读", "snippet": "案例",
         "date": "2022-01-01", "status": "repealed", "department": "江苏税务", "authority_tier": "T4"},
    ]


def test_seven_filter_groups_defined():
    for key in ("scope", "match", "expiry", "sort", "source", "date_from", "date_to"):
        assert key in C.COMMON_FILTERS or key in ("date_from", "date_to")
    # 结果层不另设省份筛选：地域件由 local_tax 独立备用源取数，面板不渲染省份控件
    assert "province" not in C.COMMON_FILTERS


def test_scope_title_vs_fulltext():
    rows = _rows()
    assert len(F.apply_filters(rows, {"scope": "title", "match": "fuzzy"}, "进项税额")) == 0
    assert len(F.apply_filters(rows, {"scope": "fulltext", "match": "fuzzy"}, "进项税额")) == 1


def test_match_fuzzy_vs_exact():
    rows = _rows()
    assert len(F.apply_filters(rows, {"match": "exact"}, "增值税")) == 3
    assert len(F.apply_filters(rows, {"match": "exact"}, "增值税法 销售货物")) == 1
    assert len(F.apply_filters(rows, {"match": "exact"}, "增值税法 不存在")) == 0


def test_expiry_and_date():
    rows = _rows()
    assert len(F.apply_filters(rows, {"expiry": "valid"}, "增值税")) == 1
    assert len(F.apply_filters(rows, {"expiry": "repealed"}, "增值税")) == 1
    assert len(F.apply_filters(rows, {"date_from": "2024-01-01"}, "增值税")) == 1
    assert len(F.apply_filters(rows, {"date_to": "2022-12-31"}, "增值税")) == 1


def test_local_tax_rows_not_text_filtered_by_province():
    """local_tax 地方件带 province 字段但标题/摘要不含省名；结果层不另设省份筛选，
    任何行都不得被按省名文本误删（对标实证：旧省份文本匹配曾把广东 50 条地方件砍到 1 条）。"""
    rows = [
        {"source": "local_tax", "province": "guangdong", "title": "企业所得税年度汇算清缴办理指引",
         "snippet": "企业应于年度终了后进行汇算清缴，多退少补。", "date": "2026-01-10"},
        {"source": "local_tax", "province": "guangdong", "title": "关于跨境支付代扣代缴企业所得税的公告",
         "snippet": "非居民企业来源于境内所得由支付方代扣代缴。", "date": "2026-02-11"},
    ]
    out = F.apply_filters(rows, {}, "企业所得税")
    assert len(out) == 2, [r["title"] for r in out]


def test_result_layer_keeps_input_order_for_any_sort_value():
    """结果层不承担排序：任意 sort 值（含历史 date）都保持输入顺序，排序归源端/聚合层。"""
    rows = _rows()
    for value in ("relevance", "date", "reads"):
        out = F.apply_filters(rows, {"sort": value}, "增值税")
        assert [r["source"] for r in out] == ["flk", "chinatax", "shui5"], value


def test_common_sort_options_exclude_date():
    assert [v for v, _ in C.COMMON_FILTERS["sort"]["options"]] == ["relevance"]
