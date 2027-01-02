#!/usr/bin/env python3
"""高级筛选项校验层契约：parse_search_form 白名单校验 + 单源 FILTER_SPECS CLI 参数映射。

关注点：筛选值从表单进入 service 时的合法性边界（白名单/日期格式/数值范围/区间先后），
以及单源模式下各源专属筛选如何按 catalog.FILTER_SPECS 的 flag 映射为 CLI 透传参数
（顺序、flag 名、数值归一）。结果层行为见 test_filter_matrix，面板渲染见 test_filter_panels。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from web import catalog as C
from web import service as S


# ── 公共筛选白名单边界 ──

def test_common_filter_options_rejected_when_out_of_whitelist():
    _, err = S.parse_search_form({"keyword": "增值税", "mode": "aggregate", "expiry": "非法时效"})
    assert "时效" in err
    _, err2 = S.parse_search_form({"keyword": "增值税", "mode": "aggregate", "doc_type": "不存在的文种"})
    assert "文种" in err2
    _, err3 = S.parse_search_form({"keyword": "增值税", "mode": "aggregate", "doc_no_type": "不存在前缀"})
    assert "文号" in err3
    _, err4 = S.parse_search_form({"keyword": "增值税", "mode": "aggregate", "match": "非法匹配"})
    assert "匹配" in err4


def test_common_filter_options_accepted_and_collected():
    req, err = S.parse_search_form({
        "keyword": "增值税", "mode": "aggregate",
        "scope": "title", "match": "fuzzy", "expiry": "valid",
        "sort": "relevance", "tax_type": "增值税", "doc_type": "法律", "doc_no_type": "财税",
    })
    assert err == ""
    for key in ("scope", "match", "expiry", "sort", "tax_type", "doc_type", "doc_no_type"):
        assert key in req["filters"], key


def test_aggregate_sort_accepts_only_relevance_without_date():
    req, err = S.parse_search_form({"keyword": "增值税", "mode": "aggregate", "sort": "relevance"})
    assert err == "" and req["filters"]["sort"] == "relevance"
    for bad in ("date", "date_asc", "reads"):
        req2, err2 = S.parse_search_form({"keyword": "增值税", "mode": "aggregate", "sort": bad})
        assert req2 is None and "排序" in err2, bad


def test_date_format_must_be_iso_and_range_consistent():
    _, err = S.parse_search_form({"keyword": "增值税", "mode": "aggregate", "date_from": "2024/01/01"})
    assert "日期格式无效" in err
    _, err2 = S.parse_search_form({"keyword": "增值税", "mode": "aggregate",
                                   "date_from": "2024-01-01", "date_to": "2023-01-01"})
    assert "起始日期不能晚于截止日期" in err2


# ── 单源专属筛选映射 ──

def _req(mode="single", source="chinatax", **kw):
    req, err = S.parse_search_form({"keyword": "增值税", "mode": mode, "source": source, **kw})
    assert err == "", err
    return req


def test_chinatax_filters_map_to_cli_flags_in_spec_order():
    req = _req(source="chinatax", aging="全文有效", sort="relevance",
               date_from="2024-01-01", date_to="2024-12-31")
    assert S._filter_args(req) == ["--aging", "全文有效", "--sort", "relevance",
                                   "--date-from", "2024-01-01", "--date-to", "2024-12-31"]
    labels = S._filter_labels(req)
    assert labels["时效"] == "全文有效" and labels["排序"] == "相关度" and labels["起始日期"] == "2024-01-01"


def test_single_source_option_whitelist_enforced():
    req, err = S.parse_search_form({"keyword": "增值税", "mode": "single", "source": "chinatax",
                                    "aging": "非法时效"})
    assert req is None and "时效" in err


def test_flk_status_and_flags_map():
    req = _req(source="flk", status="现行有效", sort="relevance",
               date_from="2024-01-01", date_to="2024-12-31")
    assert S._filter_args(req) == ["--status", "现行有效", "--sort", "relevance",
                                   "--from", "2024-01-01", "--to", "2024-12-31"]


def test_wechat_channel_and_time_filter_map():
    req = _req(source="wechat", channel="yuanbao", time_filter="1m")
    assert S._filter_args(req) == ["--channel", "yuanbao", "--time-filter", "1m"]
    req2, err2 = S.parse_search_form({"keyword": "x", "mode": "single", "source": "wechat",
                                      "time_filter": "非法区间"})
    assert req2 is None and "时间范围" in err2


def test_mof_channel_whitelist_and_labels():
    req = _req(source="mof", channel="gss")
    assert S._filter_args(req) == ["--channel", "gss"]
    assert S._filter_labels(req) == {"栏目": "关税司"}


def test_ctaxnews_number_filter_bounds_enforced():
    req, err = S.parse_search_form({"keyword": "增值税", "mode": "single", "source": "ctaxnews",
                                    "max_len": "abc"})
    assert req is None and "整数" in err
    req2, err2 = S.parse_search_form({"keyword": "增值税", "mode": "single", "source": "ctaxnews",
                                      "max_len": "10"})  # 低于 min=50
    assert req2 is None and "超出允许范围" in err2
    req3, err3 = S.parse_search_form({"keyword": "增值税", "mode": "single", "source": "ctaxnews",
                                      "max_len": "100"})
    assert err3 == "" and S._filter_args(req3) == ["--max-len", "100"]
    req4, err4 = S.parse_search_form({"keyword": "增值税", "mode": "single", "source": "ctaxnews",
                                      "max_len": "99999"})  # 高于 max=5000
    assert req4 is None and "超出允许范围" in err4


def test_three_sources_expose_ranking_sort_choices_via_cli_flag():
    """三源 --sort 按官方支持口径：ctaxnews relevance+date（官方 sort=date 透传）、
    shui5/wechat 仅 relevance（官方搜索接口无排序参数）；互动指标档已移除。"""
    from scripts.core.ranking import SORT_CHOICES
    for source in ("ctaxnews", "shui5", "wechat"):
        for value in SORT_CHOICES:
            req = _req(source=source, sort=value)
            assert req["filters"]["sort"] == value
            assert S._filter_args(req) == ["--sort", value], (source, value)
            assert S._filter_labels(req)["排序"] == "相关度", (source, value)
        if source in ("ctaxnews", "wechat"):
            req = _req(source=source, sort="date")
            assert req["filters"]["sort"] == "date"
            assert S._filter_args(req) == ["--sort", "date"]
            assert S._filter_labels(req)["排序"] in ("发布日期↓", "发布时间↓")
        else:
            bad, err = S.parse_search_form({"keyword": "增值税", "mode": "single",
                                            "source": source, "sort": "date"})
            assert bad is None and "排序" in err, source
        for bad_value in ("reads", "shares", "favorites", "likes", "loves", "date_asc"):
            bad, err = S.parse_search_form({"keyword": "增值税", "mode": "single",
                                            "source": source, "sort": bad_value})
            assert bad is None and "排序" in err, (source, bad_value)


def test_chinatax_and_flk_native_sort_never_offers_date():
    for source in ("chinatax", "flk"):
        for bad in ("date", "date_asc"):
            req, err = S.parse_search_form({"keyword": "增值税", "mode": "single",
                                            "source": source, "sort": bad})
            assert req is None and "排序" in err, (source, bad)
    req = _req(source="chinatax", sort="category")
    assert S._filter_args(req) == ["--sort", "category"]
    req = _req(source="flk", sort="relevance")
    assert S._filter_args(req) == ["--sort", "relevance"]


def test_shui5_without_filters_passes_no_extra_cli_args():
    req = _req(source="shui5")
    assert S._filter_args(req) == []


def test_aggregate_mode_ignores_source_specific_filters():
    """聚合模式只消费 COMMON_FILTERS，源专属筛选（如 flk status）不得进入参数。"""
    req, err = S.parse_search_form({"keyword": "增值税", "mode": "aggregate", "status": "现行有效"})
    assert err == ""
    assert "status" not in req["filters"]


def test_unknown_source_rejected_in_single_mode():
    _, err = S.parse_search_form({"keyword": "增值税", "mode": "single", "source": "nosuchsource"})
    assert "数据源无效" in err
