#!/usr/bin/env python3
"""Web 视图域测试。"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fakes import make_client, HX, fake_search_fetch, _write_out  # noqa: E402
from web import catalog as C, service  # noqa: E402
from web.ui import panels as formatter  # noqa: E402
from scripts.fetch.web_bridge import FetchResult # noqa: E402


def test_aggregate_search_htmx_returns_fragment_not_full_page(monkeypatch):
    from web.core import service as S
    monkeypatch.setattr(S, "fast_law_from_form", lambda form: None)
    calls = {}

    def fake_fetch_all(keyword, sources=None, n=10, timeout=120):
        calls.update(keyword=keyword, sources=sources, n=n, timeout=timeout)
        return {
            "mode": "aggregate", "keyword": keyword, "total": 1,
            "rows": [{
                "source": "chinatax", "authority_tier": "T1", "title": "关于增值税若干事项的公告",
                "doc_no": "公告2026年第1号", "date": "2026-01-05", "status": "现行有效",
                "department": "国家税务总局", "snippet": "增值税征管事项。",
                "url": "https://www.chinatax.gov.cn/a.html",
            }],
            "ok_sources": ["chinatax", "flk"], "failed_sources": ["wechat"],
            "source_summary": {"chinatax": 1, "flk": 2},
        }

    monkeypatch.setattr(service.aggregator, "fetch_all", fake_fetch_all)
    c = make_client()
    r = c.post("/search", data={"keyword": "留抵退税", "mode": "aggregate", "n": "10"}, headers=HX)
    assert r.status_code == 200
    t = r.text
    assert "<html" not in t.lower()
    assert 'id="results"' in t and "共 1 条" in t
    assert "关于增值税若干事项的公告" in t
    assert "税种归一" in t and "增值税" in t and "留抵退税" in t
    assert C.DISCLAIMER in t and "实时取证" not in t
    assert calls["keyword"] == "留抵退税" and calls["n"] == 10 and "local_tax" not in (calls["sources"] or [])



def test_search_without_htmx_renders_full_page_with_results(monkeypatch):
    monkeypatch.setattr(service.aggregator, "fetch_all", lambda *a, **kw: {
        "mode": "aggregate", "keyword": "增值税", "total": 1,
        "rows": [{"source": "flk", "title": "中华人民共和国增值税法",
                  "url": "https://flk.npc.gov.cn/detail2.html?id=abc", "status": "valid"}],
        "ok_sources": ["flk"], "failed_sources": [], "source_summary": {"flk": 1},
    })
    c = make_client()
    r = c.post("/search", data={"keyword": "增值税", "mode": "aggregate", "n": "10"})
    assert r.status_code == 200
    assert "<html" in r.text.lower()
    assert "中华人民共和国增值税法" in r.text and 'id="results"' in r.text



def test_search_validation_error_has_no_retry(monkeypatch):
    called = []
    monkeypatch.setattr(service.aggregator, "fetch_all", lambda *a, **kw: called.append(1))
    c = make_client()
    r = c.post("/search", data={"keyword": "   "}, headers=HX)
    assert r.status_code == 200
    assert "请输入检索关键词" in r.text
    assert 'id="search-retry"' not in r.text
    assert called == []



def test_single_source_search_maps_filters_and_missing_source(monkeypatch):
    from web.core import service as S
    monkeypatch.setattr(S, "fast_law_from_form", lambda form: None)
    calls = {}
    monkeypatch.setattr(service.web_bridge, "fetch", fake_search_fetch(calls))
    c = make_client()
    r = c.post("/search", data={
        "keyword": "增值税", "mode": "single", "source": "flk",
        "status": "现行有效", "sort": "relevance",
        "date_from": "2024-01-01", "date_to": "2024-12-31",
    }, headers=HX)
    assert r.status_code == 200
    assert calls["src"] == "flk" and calls["mode"] == "search"
    assert calls["args"] == ("增值税", "--status", "现行有效", "--sort", "relevance",
                             "--from", "2024-01-01", "--to", "2024-12-31")
    assert "中华人民共和国增值税法" in r.text
    assert "国家法律法规数据库" in r.text
    assert "现行有效" in r.text and "2026-12-23 10:30" not in r.text

    r2 = c.post("/search", data={"keyword": "增值税", "mode": "single", "source": "flk",
                                 "status": "随便"}, headers=HX)
    assert "筛选" in r2.text and 'id="search-retry"' not in r2.text

    monkeypatch.setattr(service.aggregator, "fetch_all", lambda *a, **kw: {
        "mode": "aggregate", "keyword": "增值税", "total": 1,
        "rows": [{"source": "chinatax", "title": "关于增值税若干事项的公告",
                  "url": "https://www.chinatax.gov.cn/a.html", "status": "现行有效"}],
        "ok_sources": ["chinatax"], "failed_sources": [], "source_summary": {"chinatax": 1},
    })
    r3 = c.post("/search", data={"keyword": "增值税", "mode": "aggregate",
                                 "source": "aggregate"}, headers=HX)
    assert "若干事项的公告" in r3.text and "<mark>增值税</mark>" in r3.text
    assert "国家税务总局" in r3.text



def test_shell_unavailable_shows_friendly_notice_and_retry(monkeypatch):
    def dead(src, mode, *args, out=None, timeout=120, **kw):
        return FetchResult(src, mode, 10, {"status": "shell_unavailable"})

    monkeypatch.setattr(service.web_bridge, "fetch", dead)
    c = make_client()
    r = c.post("/search", data={"keyword": "增值税", "mode": "single", "source": "chinatax"},
               headers=HX)
    assert r.status_code == 200
    assert "数据源未连接" in r.text and "启动.bat" in r.text
    assert 'id="search-retry"' in r.text and 'hx-include="#search-form input, #search-form select"' in r.text
    assert 'hx-include="#search-form"' not in r.text



def test_empty_confirmed_result_panel(monkeypatch):
    def empty(src, mode, *args, out=None, timeout=120, **kw):
        _write_out(out, {"status": "empty_confirmed", "ok": True, "rows": []})
        return FetchResult(src, mode, 0, {"status": "empty_confirmed"})

    monkeypatch.setattr(service.web_bridge, "fetch", empty)
    c = make_client()
    r = c.post("/search", data={"keyword": "不存在", "mode": "single", "source": "flk"},
               headers=HX)
    assert "未检索到" in r.text and "0 条" in r.text



def test_search_sort_route_rejects_date_and_passes_three_source_sort(monkeypatch):
    """路由层：聚合/单源均拒绝日期排序；三源单源把 --sort 透传到取数 CLI。
    ctaxnews 官方透传 &sort=date（路由放行），shui5/wechat 仅 relevance。"""
    from web.core import service as S
    monkeypatch.setattr(S, "fast_law_from_form", lambda form: None)
    calls = {}
    monkeypatch.setattr(service.web_bridge, "fetch", fake_search_fetch(calls))
    c = make_client()
    r_bad = c.post("/search", data={"keyword": "增值税", "mode": "aggregate", "sort": "date"},
                   headers=HX)
    assert "排序" in r_bad.text and "无效" in r_bad.text
    r = c.post("/search", data={"keyword": "增值税", "mode": "single", "source": "wechat",
                                "sort": "relevance"}, headers=HX)
    assert r.status_code == 200
    assert calls["src"] == "wechat" and calls["args"] == ("增值税", "--sort", "relevance")
    r2 = c.post("/search", data={"keyword": "增值税", "mode": "single", "source": "ctaxnews",
                                 "sort": "date"}, headers=HX)
    assert r2.status_code == 200
    assert calls["src"] == "ctaxnews" and calls["args"] == ("增值税", "--sort", "date")


def test_filters_endpoint_aggregate_and_single_source_variants():
    c = make_client()
    agg = c.get("/filters?mode=aggregate", headers=HX)
    assert agg.status_code == 200 and "<html" not in agg.text.lower()
    assert 'id="filters"' in agg.text and 'name="source"' in agg.text
    assert 'name="scope"' in agg.text and 'name="province"' not in agg.text
    # 条数控件已移除（装饰输入），不得再渲染 name="n"
    assert 'name="n"' not in agg.text

    flk = c.get("/filters?mode=single&source=flk&status=现行有效&sort=relevance"
                "&date_from=2024-01-01&date_to=2024-12-31", headers=HX)
    assert flk.status_code == 200
    for name in ("source", "status", "sort", "date_from", "date_to"):
        assert 'name="' + name + '"' in flk.text
    assert 'value="现行有效"' in flk.text and 'value="relevance"' in flk.text
    assert 'name="n"' not in flk.text

    wechat = c.get("/filters?mode=single&source=wechat", headers=HX)
    assert 'name="time_filter"' in wechat.text and 'name="channel"' in wechat.text
    chinatax = c.get("/filters?mode=single&source=chinatax", headers=HX)
    assert 'name="aging"' in chinatax.text and 'name="date_from"' in chinatax.text


def test_filters_endpoint_browser_source_select_values_render_single_controls():
    """真实浏览器只提交 source=single:flk（无 mode 字段），路由须返回单源筛选并保持选中。"""
    c = make_client()
    r = c.get("/filters?source=single:flk&status=现行有效&sort=relevance", headers=HX)
    assert r.status_code == 200 and "<html" not in r.text.lower()
    for name in ("source", "status", "sort", "date_from", "date_to"):
        assert 'name="' + name + '"' in r.text, name
    norm = r.text.replace(' selected="selected"', ' selected')
    assert 'value="single:flk" selected' in norm
    assert 'value="aggregate" selected' not in norm
    assert 'name="n"' not in r.text



def test_detail_endpoint_reads_content_and_escapes_untrusted(monkeypatch):
    calls = {}

    def fake(src, mode, *args, out=None, timeout=120, **kw):
        calls.update(src=src, mode=mode, args=args)
        _write_out(out, {
            "status": "ok", "ok": True, "meta": {"title": "中华人民共和国增值税法"},
            "content": [
                {"level": 1, "t": "第一章 总则", "c": "<script>alert(1)</script> 第一条 在境内销售货物。"},
                {"level": 1, "t": "第二章", "c": "第二条 增值税税率。"},
            ],
        })
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(service.web_bridge, "fetch", fake)
    c = make_client()
    r = c.get("/detail", params={
        "source": "flk", "url": "https://flk.npc.gov.cn/detail2.html?id=x",
        "title": "中华人民共和国增值税法", "doc_no": "主席令第四十一号", "status": "valid",
    }, headers=HX)
    assert r.status_code == 200
    assert "<html" not in r.text.lower()
    assert calls["mode"] == "read" and calls["args"] == ("https://flk.npc.gov.cn/detail2.html?id=x",)
    t = r.text
    assert 'id="detail-panel"' in t and "中华人民共和国增值税法" in t
    for tab in ("结论", "政策依据", "限制与风险", "原文正文"):
        assert tab in t
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in t
    assert "<script>alert(1)</script>" not in t
    assert C.DISCLAIMER in t

    bad = c.get("/detail", params={"source": "flk", "url": "javascript:alert(1)",
                                   "title": "x"}, headers=HX)
    assert bad.status_code == 200 and "无效" in bad.text
    assert "javascript:alert(1)" not in bad.text.replace("链接无效", "")



def test_detail_endpoint_without_body_shows_failure_message(monkeypatch):
    def dead(src, mode, *args, out=None, timeout=120, **kw):
        return FetchResult(src, mode, 10, {"status": "shell_unavailable"})

    monkeypatch.setattr(service.web_bridge, "fetch", dead)
    c = make_client()
    r = c.get("/detail", params={"source": "chinatax", "url": "https://www.chinatax.gov.cn/a",
                                 "title": "关于增值税的通知"}, headers=HX)
    assert r.status_code == 200
    assert "数据源未连接" in r.text and "原文地址" in r.text





def test_source_summary_matches_visible_rows(monkeypatch):
    """源标签计数与点击后实际可见卡片数一致（以去重后主记录为准）。"""
    import sys
    sys.path.insert(0, str(ROOT))
    from web import service as S

    def fake_fetch_all(keyword, sources=None, timeout=120):
        return {"mode": "aggregate", "keyword": keyword, "rows": [
            {"source": "chinatax", "title": "A1", "authority_tier": "T1"},
            {"source": "wechat", "title": "B1", "authority_tier": "T4"},
            {"source": "wechat", "title": "B2", "authority_tier": "T4"},
        ], "ok_sources": ["chinatax", "wechat"], "failed_sources": [],
                "source_summary": {"chinatax": 70, "wechat": 50}, "total": 3}
    monkeypatch.setattr(S.aggregator, "fetch_all", fake_fetch_all)
    out = S.search_from_form({"keyword": "离岸信托", "mode": "aggregate"})
    assert out["source_summary"] == {"chinatax": 1, "wechat": 2}
    assert out["total"] == 3
