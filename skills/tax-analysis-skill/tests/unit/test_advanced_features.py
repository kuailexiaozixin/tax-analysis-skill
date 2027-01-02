#!/usr/bin/env python3
"""结构化阅读、放宽检索、官方解读与高级筛选真功能契约。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from fastcore.xml import to_xml
from scripts.fetch import fast_http as FH
from scripts.aggregate import structured_text as ST
from web.config import catalog as C
from web.core import filters as F
from web.ui import original, views
from web.ui.blocks import results as R
from web.ui.cards import result_card


def test_structured_text_split_toc_and_highlight():
    body = ("第一章 总则\n第一条 为了规范税收征收管理，制定本法律。\n"
            "继续说明立法目的。\n第二条 纳税人应当依法纳税。\n")
    sections = ST.split_articles(body)
    assert [s["no"] for s in sections] == ["第一章", "第一条", "第二条"]
    assert "继续说明立法目的" in sections[1]["text"]
    toc = ST.article_toc(sections)
    assert len(toc) == 3 and toc[1]["anchor"] == sections[1]["anchor"]
    marked = ST.highlight_text("增值税 <script> 税率", "增值税 税率")
    assert "<mark>增值税</mark>" in marked and "<mark>税率</mark>" in marked
    assert "&lt;script&gt;" in marked and "<script>" not in marked


def test_original_page_has_toc_anchors_and_highlight():
    html = to_xml(original.original_page({
        "title": "中华人民共和国增值税法", "source": "flk",
        "body": "第一条 在中华人民共和国境内销售货物应当缴纳增值税。\n第二条 税率依照本法规定。",
    }, keyword="增值税"))
    assert "条号目录" in html and 'href="#sec-1"' in html
    assert "<mark>增值税</mark>" in html and 'id="sec-1"' in html


def test_scope_fulltext_drives_flk_search_range():
    body_title = FH._flk_body("增值税", {"scope": "title"})
    body_full = FH._flk_body("增值税", {"scope": "fulltext"})
    assert body_title["searchRange"] == 1 and body_full["searchRange"] == 2


def test_match_exact_differs_from_fuzzy():
    rows = [{"title": "增值税小规模纳税人减免增值税政策"}]
    assert F.apply_filters(rows, {"match": "fuzzy"}, "增值税 小规模") == rows
    assert F.apply_filters(rows, {"match": "exact"}, "增值税 小规模") == []
    assert F.apply_filters(rows, {"match": "exact"}, "增值税小规模") == rows


def test_official_interpretation_badge_not_filter():
    official = {"source": "chinatax", "title": "国家税务总局关于增值税政策的解读",
                "url": "https://fgk.chinatax.gov.cn/a.html", "column": "政策解读"}
    mof = {"source": "mof", "title": "增值税政策解读",
           "url": "https://www.mof.gov.cn/zhengwuxinxi/zhengcejiedu/t2024.htm"}
    practice = {"source": "shui5", "title": "增值税政策解读",
                "url": "https://www.shui5.cn/a.html"}
    assert F.is_official_interpretation(official) is True
    assert F.is_official_interpretation(mof) is True
    assert F.is_official_interpretation(practice) is False
    # 仅作 badge（卡片与原文窗口），不作高级筛选项
    assert "official_interpretation" not in C.COMMON_FILTERS
    assert F.apply_filters([official, practice], {}) == [official, practice]
    assert "官方解读" in to_xml(result_card(official, 0))
    assert "官方解读" not in to_xml(result_card(practice, 1))
    assert 'class="badge badge-official"' in to_xml(original.original_page(
        {**official, "body": "第一条 解读内容。"}))
    assert 'class="badge badge-official"' not in to_xml(original.original_page(
        {**practice, "body": "第一条 解读内容。"}))
    assert FH._params_for_chinatax("增值税", "", {})["column"] == ""


def test_original_window_reuses_precreated_window():
    import webview
    from web.ui.original import Api
    seen = {}
    class FakeWindow:
        closed = False
        title = ""
        def load_url(self, url): seen["url"] = url
        def show(self): seen["shown"] = True
    monkeypatch_cw = webview.create_window
    try:
        webview.create_window = lambda *a, **kw: (_ for _ in ()).throw(AssertionError("不得在点击回调中新建窗口"))
        api = Api(base_url="http://127.0.0.1:8765")
        api._window = FakeWindow()
        assert api.open_original("/original?title=解读", webview.token) is True
        assert seen["url"].startswith("http://127.0.0.1:8765/original")
        assert seen["shown"] is True
    finally:
        webview.create_window = monkeypatch_cw


def test_fast_outcome_all_zero_yields_to_slow_chain():
    """全源 0 命中（含占位空组）不再出 empty 态，让位慢链路聚合。"""
    from web.core import service as S
    out = S._fast_outcome({"mode": "aggregate", "keyword": "测试", "filters": {}},
                          {"chinatax": []})
    assert out is None
    # 部分源有行：正常出结果，0 条源以「0 条」占位标签展示
    o2 = S._fast_outcome({"mode": "aggregate", "keyword": "测试", "filters": {}},
                         {"chinatax": [{"url": "u1", "source": "chinatax"}], "flk": []})
    assert o2["kind"] == "results" and o2["source_summary"].get("flk") == 0


def test_relax_buttons_only_on_empty_title_search():
    outcome = {"kind": "empty", "mode": "aggregate", "keyword": "测试",
               "raw_filters": {"scope": "title", "date_from": "2024-01-01"}}
    html = to_xml(R.results_panel(outcome))
    assert "全文检索" in html and "放宽日期" in html
    assert "fulltext" in html and "hx-vals" in html
    # 默认不放宽：普通结果面板无放宽按钮
    ok = {"kind": "results", "mode": "aggregate", "keyword": "测试", "rows": [],
          "raw_filters": {"scope": "title"}}
    assert "全文检索" not in to_xml(R.results_panel(ok))


def test_incremental_merge_ignores_date_sort_and_uses_relevance_order():
    """增量合并统一走聚合层 sort_rows：Web 无日期排序，date 参数不改变顺序，日期翻转不影响结果。"""
    import web.app as APP
    rows = [
        {"source": "flk", "title": "增值税旧法", "date": "2024-12-25", "url": "https://a/2"},
        {"source": "flk", "title": "中华人民共和国增值税法", "date": "2018-01-01", "url": "https://a/1"},
    ]
    expect = ["中华人民共和国增值税法", "增值税旧法"]
    assert [r["title"] for r in APP._sort_merged(rows, "增值税")] == expect
    flipped = [dict(r, date=("2018-01-01" if r["date"] == "2024-12-25" else "2024-12-25"))
               for r in rows]
    assert [r["title"] for r in APP._sort_merged(flipped, "增值税")] == expect
