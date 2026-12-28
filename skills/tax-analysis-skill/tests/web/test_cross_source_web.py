#!/usr/bin/env python3
"""Web 层同文补齐与按需详情页补充契约。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from starlette.testclient import TestClient
import web.app as APP
from scripts.aggregate import cross_source as CS
from web import service as S


def test_meta_enrich_endpoint_returns_explicit_fields(monkeypatch):
    import web.app as APP
    c = TestClient(APP.create_app())
    url = "https://www.ctaxnews.com.cn/law/2023-01/10/content_1015506.html"
    monkeypatch.setattr(CS, "fetch_ctaxnews_detail", lambda u: {
        "status_raw": "全文有效", "status": "valid",
        "effective_date": "2023-01-01", "publish_date": "2023-01-09"})
    r = c.get("/meta/enrich", params={"url": url, "card": "result-card-3"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "valid" and j["effective_date"] == "2023-01-01"
    assert j["verified_by"] == "经中国税务报同文核对"


def test_meta_enrich_rejects_non_ctaxnews_url(monkeypatch):
    calls = []
    monkeypatch.setattr(CS, "fetch_ctaxnews_detail", lambda u: calls.append(u) or {})
    c = TestClient(APP.create_app())
    r = c.get("/meta/enrich", params={"url": "https://evil.example.com/a", "card": "result-card-1"})
    assert r.status_code == 200 and r.json() == {}
    assert not calls


def test_js_on_demand_enrich_hook():
    from web import views
    assert '/meta/enrich?url=' in views.JS
    assert 'applyMetaEnrich' in views.JS
    assert "data-enrich-url" in views.JS


def test_background_enrichment_updates_existing_card_without_changing_count(monkeypatch):
    import re
    c = TestClient(APP.create_app())
    req = {"mode": "aggregate", "keyword": "增值税", "source": "", "filters": {}}
    chinatax = {"source": "chinatax", "title": "关于增值税小规模纳税人减免增值税政策的公告",
                "doc_no": "财政部 税务总局公告2023年第19号", "status": "unknown", "status_raw": "",
                "date": "2023-08-01", "url": "https://fgk.chinatax.gov.cn/zcfgk/c102416/c5210457/content.html"}
    law = S._outcome(req, kind="results", ok=True, status="ok", rows=[chinatax], total=1,
                     ok_sources=["chinatax"], failed_sources=[], source_summary={"chinatax": 1})
    job = APP._new_job(law, {"keyword": "增值税", "mode": "aggregate"})
    monkeypatch.setattr(APP.cross_source, "build_enrichments", lambda rows, **kw: {
        CS.doc_key(chinatax): {"status": "revised", "status_raw": "条款失效",
                               "effective_date": "", "verified_by": "经税屋同文核对", "status_source": "shui5"}})
    APP._JOBS[job]["enrichments"] = {CS.doc_key(chinatax): {
        "status": "revised", "status_raw": "条款失效", "effective_date": "",
        "verified_by": "经税屋同文核对", "status_source": "shui5"}}
    APP._JOBS[job]["enrich_done"].set()
    r = c.get("/search/source", params={"job": job, "source": "enrich"})
    assert r.status_code == 200
    assert 'hx-swap-oob="outerHTML"' in r.text
    assert "经税屋同文核对" in r.text
    assert "共 1 条" in r.text
    APP._JOBS.clear()
