#!/usr/bin/env python3
"""高级筛选项结果层契约（apply_filters 全维度矩阵 + 组合 + 边界 + 变异自检）。

覆盖 COMMON_FILTERS 在结果层真正消费的每个筛选项：
scope / match / expiry / sort / tax_type / doc_type / doc_no_type / date_from / date_to。
每个维度独立最小行集合、精确断言；末条为变异自检（时效未归一即被拦截）。
地域件不按省名做结果层筛选，见 test_common_filters。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from web import catalog as C
from web import filters as F


def test_every_result_layer_filter_option_is_defined():
    """结果层可执行的每个筛选项都须在 COMMON_FILTERS 定义且带 options（契约单一源）。"""
    result_layer = ("scope", "match", "expiry", "sort", "tax_type", "doc_type", "doc_no_type")
    for key in result_layer:
        spec = C.COMMON_FILTERS.get(key)
        assert spec is not None, f"COMMON_FILTERS 缺少 {key}"
        assert spec.get("options"), f"{key} 无 options"
    # 日期由 date_from/date_to 两键承载，COMMON_FILTERS 以 kind=date_range 的 "date" 登记
    assert C.COMMON_FILTERS["date"]["kind"] == "date_range"


def _scope_rows():
    return [
        {"title": "增值税留抵退税办法", "snippet": "进项税额"},
        {"title": "进项税额抵扣", "snippet": "留抵退税"},
    ]


def test_scope_title_vs_fulltext():
    rows = _scope_rows()
    assert [r["title"] for r in F.apply_filters(rows, {"scope": "title", "match": "fuzzy"}, "留抵退税")] == ["增值税留抵退税办法"]
    assert [r["title"] for r in F.apply_filters(rows, {"scope": "fulltext", "match": "fuzzy"}, "留抵退税")] == ["增值税留抵退税办法", "进项税额抵扣"]


def _match_rows():
    return [
        {"title": "增值税 个人所得税 综合所得", "snippet": ""},
        {"title": "增值税 专用发票", "snippet": ""},
        {"title": "其他文件", "snippet": "个人所得税"},
    ]


def test_match_fuzzy_requires_all_terms():
    """fuzzy：关键词按空格分词，全部词元须同时出现（AND）。"""
    assert [r["title"] for r in F.apply_filters(_match_rows(), {"match": "fuzzy"}, "增值税 个人所得税")] == ["增值税 个人所得税 综合所得"]


def test_match_exact_is_whole_string_substring():
    """exact：整串（含空格）作为子串匹配拼接文本。"""
    out = F.apply_filters(_match_rows(), {"match": "exact"}, "个人所得税")
    assert [r["title"] for r in out] == ["增值税 个人所得税 综合所得", "其他文件"]


def test_match_unlimited_keeps_all_rows():
    """match 为空（不限）：不做词元过滤，全部保留。"""
    assert len(F.apply_filters(_match_rows(), {}, "个人所得税")) == 3


def _expiry_rows():
    return [
        {"title": "A", "status": "现行有效"},
        {"title": "B", "status": "已修改"},
        {"title": "C", "status": "全文废止"},
        {"title": "D", "status": "尚未生效"},
        {"title": "E", "status": ""},
    ]


def test_expiry_five_buckets_are_disjoint():
    rows = _expiry_rows()
    assert [r["title"] for r in F.apply_filters(rows, {"expiry": "valid"})] == ["A"]
    assert [r["title"] for r in F.apply_filters(rows, {"expiry": "revised"})] == ["B"]
    assert [r["title"] for r in F.apply_filters(rows, {"expiry": "repealed"})] == ["C"]
    assert [r["title"] for r in F.apply_filters(rows, {"expiry": "not_yet_effective"})] == ["D"]
    # 未标注时效的行归 unknown 桶；"全部"（expiry 空）保留所有行
    assert [r["title"] for r in F.apply_filters(rows, {"expiry": "unknown"})] == ["E"]
    assert len(F.apply_filters(rows, {})) == 5


def _date_rows():
    return [
        {"title": "old", "date": "2020-01-01"},
        {"title": "new", "date": "2026-01-01"},
        {"title": "mid", "date": "2023-01-01"},
    ]


def test_sort_layer_is_not_consumed_by_result_filters():
    """结果层不消费 sort：date 与 relevance 均保持输入序，日期排序已从 Web 全层移除。"""
    assert [r["title"] for r in F.apply_filters(_date_rows(), {"sort": "date"})] == ["old", "new", "mid"]
    assert [r["title"] for r in F.apply_filters(_date_rows(), {"sort": "relevance"})] == ["old", "new", "mid"]


def test_tax_type_alias_hit_and_miss():
    rows = [
        {"title": "增值税 专用发票 抵扣", "tax_type": "增值税"},
        {"title": "企业所得税 汇算", "tax_type": "企业所得税"},
        {"title": "关税 进出口", "tax_type": "关税"},
    ]
    assert len(F.apply_filters(rows, {"tax_type": "增值税"})) == 1
    # 未登记税种：无别名命中 → 空
    assert F.apply_filters(rows, {"tax_type": "不存在的税"}) == []


def test_doc_type_substring_on_label():
    rows = [
        {"title": "x", "label": "法律"},
        {"title": "y", "label": "税务规范性文件"},
        {"title": "z", "law_type": "行政法规"},
    ]
    assert [r["title"] for r in F.apply_filters(rows, {"doc_type": "法律"})] == ["x"]
    # 子串命中「税务规范性文件」
    assert [r["title"] for r in F.apply_filters(rows, {"doc_type": "规范性文件"})] == ["y"]


def test_doc_no_type_substring_on_doc_no():
    rows = [
        {"title": "a", "doc_no": "主席令第41号"},
        {"title": "b", "doc_no": "财税〔2016〕36号"},
        {"title": "c", "doc_no": "国家税务总局公告2024年第1号"},
    ]
    assert [r["title"] for r in F.apply_filters(rows, {"doc_no_type": "财税"})] == ["b"]
    assert [r["title"] for r in F.apply_filters(rows, {"doc_no_type": "公告"})] == ["c"]


def test_date_range_inclusive_and_missing_date_dropped():
    rows = _date_rows()
    # 默认 sort=relevance：保持输入顺序（输入序 old,new,mid）；日期区间为闭区间（含端点）
    assert [r["title"] for r in F.apply_filters(rows, {"date_from": "2023-01-01"})] == ["new", "mid"]
    assert [r["title"] for r in F.apply_filters(rows, {"date_to": "2023-01-01"})] == ["old", "mid"]
    assert [r["title"] for r in F.apply_filters(rows, {"date_from": "2021-01-01", "date_to": "2024-01-01"})] == ["mid"]
    # 缺日期行在任一日期筛选下被剔除（不猜测、不默认）
    assert F.apply_filters([{"title": "nd"}], {"date_from": "2020-01-01"}) == []
    assert F.apply_filters([{"title": "nd"}], {"date_to": "2026-01-01"}) == []


def test_filters_combine_as_conjunction():
    """多筛选项 AND 叠加：任一维度不满足即剔除。"""
    rows = [
        {"title": "增值税法", "doc_no": "主席令第41号", "label": "法律", "tax_type": "增值税",
         "status": "现行有效", "date": "2024-12-25"},
        {"title": "增值税公告", "doc_no": "国家税务总局公告2024年第1号", "label": "税务规范性文件",
         "tax_type": "增值税", "status": "已修改", "date": "2024-01-01"},
    ]
    out = F.apply_filters(rows, {"tax_type": "增值税", "doc_type": "法律", "expiry": "valid", "date_from": "2024-06-01"})
    assert [r["title"] for r in out] == ["增值税法"]


def test_non_dict_rows_skipped_and_empty_filters_keep_all():
    rows = ["not-a-dict", None, {"title": "ok"}]
    assert [r["title"] for r in F.apply_filters(rows, {})] == ["ok"]


def test_mutation_expiry_not_normalized_is_caught():
    """变异自检：若 expiry 未按 canonical_status 跨源归一，中文「有效」与英文「valid」将落不同桶而漏召。"""
    rows = [{"title": "cn", "status": "有效"}, {"title": "en", "status": "valid"}]
    out = F.apply_filters(rows, {"expiry": "valid"})
    assert [r["title"] for r in out] == ["cn", "en"], "时效须跨源归一后再筛，不得按字面区分中英文"
