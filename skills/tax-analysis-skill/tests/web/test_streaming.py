#!/usr/bin/env python3
"""逐源流式渐进检索契约：增量到达、稳定排序、筛选贯通、慢源超时与重试。"""
import re
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from scripts.fetch import fast_http as FH
from web import service as S
import web.app as APP
from web.ui import style, views
from starlette.testclient import TestClient


def _row(source, title, url=""):
    return {"source": source, "authority_tier": "T1" if source in ("chinatax", "flk", "mof") else "T4",
            "title": title, "date": "2026-01-01", "url": url or ("https://example.com/" + source + title)}


def test_chinatax_file_labels_and_timeout_budget():
    """首屏 chinatax 覆盖 CDP 七标签全量候选集，单源上界放宽至 1.5 s。"""
    assert FH._TIMEOUT >= 1.5
    assert len(FH.CHINATAX_LABELS) == 7
    assert "税务规范性文件" in FH.CHINATAX_LABELS and "财税文件" in FH.CHINATAX_LABELS


def test_chinatax_and_flk_pass_source_filters(monkeypatch):
    """筛选参数贯通首屏，与后台 CDP 的源端参数一致。"""
    seen = []

    def fake_get(url, params=None, headers=None, timeout=None):
        seen.append(("get", dict(params or {})))
        class R:
            status_code = 200
            def json(self):
                return {"searchResultAll": {"total": 0, "searchTotal": []}}
        return R()

    def fake_post(url, json=None, headers=None, timeout=None):
        seen.append(("post", dict(json or {})))
        class R:
            status_code = 200
            def json(self):
                return {"rows": []}
        return R()

    monkeypatch.setattr(FH.requests, "get", fake_get)
    monkeypatch.setattr(FH.requests, "post", fake_post)
    from scripts.fetch import pacing as PC
    PC.mark_ok("flk")  # 清其它测试遗留的冷却，避免 flk 被静默跳过后断言空请求列表
    f = {"expiry": "valid", "date_from": "2024-01-01", "date_to": "2025-12-31",
         "scope": "title", "sort": "date"}
    FH.fetch_law("增值税", filters=f)
    pms = [p for kind, p in seen if kind == "get" and "siteCode" in p]
    body = [p for kind, p in seen if kind == "post"]
    assert pms and all(p.get("xxgkAging") == "全文有效" for p in pms)
    assert pms and all(p.get("cwrqStart") == "2024-01-01 00:00:00" for p in pms)
    assert pms and all(p.get("cwrqEnd") == "2025-12-31 23:59:59" for p in pms)
    assert pms and all(p.get("show") == "title" for p in pms)
    assert pms and all(p.get("orderBy") == "1" for p in pms)
    assert body and body[0]["sxx"] == ["3"]
    assert body and body[0]["gbrq"] == ["2024-01-01", "2025-12-31"]


def test_chinatax_retries_once_within_timeout_budget(monkeypatch):
    """重试在 1.5 s 同一预算内完成，不叠乘为 3 s。"""
    import requests
    calls = []

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append((params.get("label"), timeout))
        if len(calls) <= 2:
            raise requests.RequestException("jitter")
        class R:
            status_code = 200
            def json(self):
                return {"searchResultAll": {"total": 1, "searchTotal": [
                    {"id": "1", "title": "公告", "url": "https://fgk.chinatax.gov.cn/a.html", "xxgk_aging": "全文有效"}]}}
        return R()

    monkeypatch.setattr(FH.requests, "get", fake_get)
    t0 = time.monotonic()
    rows, src = FH._chinatax("增值税")
    assert src == "chinatax" and len(rows) >= 1
    assert len(calls) > len(FH.CHINATAX_LABELS)
    assert all(t and t <= FH._TIMEOUT for _, t in calls)


def test_fast_law_from_form_passes_filters(monkeypatch):
    captured = {}

    def fake_fetch_law_status(keyword, filters=None):
        captured["filters"] = filters
        return {"flk": [_row("flk", "中华人民共和国增值税法")]}, []

    monkeypatch.setattr(FH, "fetch_law_status", fake_fetch_law_status)
    S.fast_law_from_form({"keyword": "增值税", "mode": "aggregate", "expiry": "valid"})
    assert captured["filters"].get("expiry") == "valid"


def test_jobs_ttl_prune():
    APP._JOBS.clear()
    now = time.time()
    APP._JOBS["stale"] = {"created": now - APP.JOB_TTL - 10}
    APP._JOBS["fresh"] = {"created": now}
    APP._prune_jobs()
    assert "stale" not in APP._JOBS and "fresh" in APP._JOBS
    APP._JOBS.clear()


def test_practice_endpoint_emits_incremental_delta_not_full_replace(monkeypatch):
    """补全以 beforeend 追加卡片 + OOB 摘要，不整体重建 #results。"""
    from web.ui.blocks import results as R
    c = TestClient(APP.create_app())
    law = S._outcome({"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}},
                     kind="results", ok=True, status="ok", rows=[_row("flk", "增值税法")],
                     total=1, ok_sources=["flk"], failed_sources=[], source_summary={"flk": 1})
    mof = S._outcome({"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}},
                     kind="results", ok=True, status="ok", rows=[_row("mof", "财政部公告")],
                     total=1, ok_sources=["mof"], failed_sources=[], source_summary={"mof": 1})
    job = APP._new_job(law, {"keyword": "测试", "mode": "aggregate"})
    APP._set_source_outcome(job, "mof", mof)
    monkeypatch.setattr(APP.service, "fast_background_from_form", lambda form: mof)
    monkeypatch.setattr(APP.service, "search_from_form", lambda form, group=None, timeout=120: law)
    r = c.get("/search/practice", params={"job": job, "keyword": "测试"})
    assert r.status_code == 200
    assert 'hx-swap-oob="beforeend:#results-list"' in r.text
    assert 'id="results-summary" hx-swap-oob="true"' in r.text
    assert 'hx-swap-oob="true"' not in r.text.split('id="results"')[0] if 'id="results"' in r.text else True
    assert "财政部公告" in r.text
    assert "/search/source?" in r.text and "source=shui5" in r.text
    APP._JOBS.clear()


def test_source_endpoint_streams_next_source(monkeypatch):
    c = TestClient(APP.create_app())
    law = S._outcome({"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}},
                     kind="results", ok=True, status="ok", rows=[_row("flk", "增值税法")],
                     total=1, ok_sources=["flk"], failed_sources=[], source_summary={"flk": 1})
    job = APP._new_job(law, {"keyword": "测试", "mode": "aggregate"})
    shui5 = S._outcome({"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}},
                       kind="results", ok=True, status="ok", rows=[_row("shui5", "税屋解读")],
                       total=1, ok_sources=["shui5"], failed_sources=[], source_summary={"shui5": 1})
    APP._set_source_outcome(job, "shui5", shui5)
    r = c.get("/search/source", params={"job": job, "source": "shui5"})
    assert r.status_code == 200
    assert "税屋解读" in r.text
    assert 'hx-swap-oob="beforeend:#results-list"' in r.text
    assert "source=wechat" in r.text
    APP._JOBS.clear()


def test_failed_source_has_real_retry_button_and_retry_recovers(monkeypatch):
    c = TestClient(APP.create_app())
    law = S._outcome({"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}},
                     kind="results", ok=True, status="ok", rows=[_row("flk", "增值税法")],
                     total=1, ok_sources=["flk"], failed_sources=[], source_summary={"flk": 1})
    job = APP._new_job(law, {"keyword": "测试", "mode": "aggregate"})
    APP._set_source_outcome(job, "wechat", None)
    r = c.get("/search/source", params={"job": job, "source": "wechat"})
    assert r.status_code == 200
    assert "重试该源" in r.text and 'data-retry-source="wechat"' in r.text
    assert 'hx-post="/retry-source"' in r.text
    recovered = S._outcome({"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}},
                           kind="results", ok=True, status="ok", rows=[_row("wechat", "公众号解读")],
                           total=1, ok_sources=["wechat"], failed_sources=[], source_summary={"wechat": 1})
    monkeypatch.setattr(APP.service, "fast_source_from_form",
                        lambda form, source, timeout=15: recovered)
    r2 = c.post("/retry-source", data={"job": job, "source": "wechat"})
    assert r2.status_code == 200
    assert "公众号解读" in r2.text
    assert "未取到" not in r2.text
    APP._JOBS.clear()


def test_incremental_delta_keeps_dom_count_equal_to_summary(monkeypatch):
    """跨源同文合并后 OOB 删除被替代旧卡，DOM 卡片数与摘要严格一致。"""
    c = TestClient(APP.create_app())
    req = {"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}}
    # 首屏两条同文不同源，后台到达权威层主记录后 merge_rows 合并为一条
    law = S._outcome(req, kind="results", ok=True, status="ok", rows=[
        _row("flk", "关于增值税征收管理办法", "https://example.com/a1"),
        _row("chinatax", "关于增值税征收管理办法", "https://example.com/a2"),
    ], total=2, ok_sources=["flk", "chinatax"], source_summary={"flk": 1, "chinatax": 1})
    job = APP._new_job(law, {"keyword": "测试", "mode": "aggregate"})
    mof = S._outcome(req, kind="results", ok=True, status="ok",
                     rows=[_row("mof", "关于增值税征收管理办法", "https://example.com/a3")],
                     total=1, ok_sources=["mof"], source_summary={"mof": 1})
    APP._set_source_outcome(job, "mof", mof)
    monkeypatch.setattr(APP.service, "fast_background_from_form", lambda form: mof)
    r = c.get("/search/practice", params={"job": job, "keyword": "测试"})
    assert r.status_code == 200
    assert 'hx-swap-oob="delete"' in r.text
    summary = int(re.search(r"共 (\d+) 条", r.text).group(1))
    added = len(re.findall(r'data-order="(\d+)"', r.text))
    deleted = len(re.findall(r'hx-swap-oob="delete"', r.text))
    assert 2 - deleted + added == summary
    APP._JOBS.clear()


def test_card_order_and_js_preserve_filter_state():
    from fastcore.xml import to_xml
    from web.ui.cards import result_card
    html = to_xml(result_card(_row("flk", "增值税法"), 7))
    assert 'data-order="7"' in html
    assert "state.source = 'all'; state.page = 1; renderResults();" not in views.JS
    assert "data-order" in views.JS
    assert "htmx:after:swap" in views.JS


def test_retry_source_accepts_law_sources(monkeypatch):
    """「重试该源」对首屏法律源（如 flk 静默失败）也开放，成功后移除失败标签。"""
    c = TestClient(APP.create_app())
    law = S._outcome({"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}},
                     kind="results", ok=True, status="ok", rows=[_row("chinatax", "增值税法")],
                     total=1, ok_sources=["chinatax"], failed_sources=["flk"],
                     source_summary={"chinatax": 1})
    assert "flk" in APP.RETRY_SOURCES
    job = APP._new_job(law, {"keyword": "测试", "mode": "aggregate"})
    recovered = S._outcome({"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}},
                           kind="results", ok=True, status="ok",
                           rows=[_row("flk", "中华人民共和国增值税法")],
                           total=1, ok_sources=["flk"], source_summary={"flk": 1})
    monkeypatch.setattr(APP.service, "fast_source_from_form",
                        lambda form, source, timeout=15: recovered)
    r = c.post("/retry-source", data={"job": job, "source": "flk"})
    assert r.status_code == 200
    assert "中华人民共和国增值税法" in r.text
    assert "未取到" not in r.text
    APP._JOBS.clear()


def test_source_timeouts_wechat_gets_wider_budget():
    """微信公众号走元宝纯 HTTP 通道（含短接冷却重发），须单独放宽到 30 s 以上，避免误判「未取到」。"""
    assert APP.SOURCE_TIMEOUTS["wechat"] >= 30.0
    assert APP.SOURCE_TIMEOUTS["shui5"] >= 60.0 + 3.0
    assert 4.0 <= APP.SOURCE_TIMEOUTS["mof"] <= 6.0


def test_fast_law_failed_sources_rendered_on_first_screen(monkeypatch):
    """首屏结果面板直接渲染法律源失败标签与重试按钮，flk 失败不再不可见。"""
    c = TestClient(APP.create_app())

    def fake_status(keyword, filters=None):
        return ({"chinatax": [_row("chinatax", "中华人民共和国增值税法")]}, ["flk"])

    monkeypatch.setattr(FH, "fetch_law_status", fake_status)
    r = c.post("/search", data={"keyword": "增值税", "mode": "aggregate"})
    assert r.status_code == 200
    assert "未取到" in r.text and 'data-retry-source="flk"' in r.text
    assert 'hx-post="/retry-source"' in r.text
    APP._JOBS.clear()
