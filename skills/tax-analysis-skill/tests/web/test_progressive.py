#!/usr/bin/env python3
"""分类型渐进式检索契约：法律法规优先返回，实务解读后台补全。"""
import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from scripts.aggregate import aggregator as A
from web import service as S
from fastcore.xml import to_xml


def test_source_groups_partition_all_sources():
    assert set(A.LAW_SOURCES) == {"chinatax", "mof", "flk", "local_tax"}
    assert set(A.PRACTICE_SOURCES) == {"ctaxnews", "shui5", "wechat"}
    assert not (set(A.LAW_SOURCES) & set(A.PRACTICE_SOURCES))


def test_fetch_group_only_calls_assigned_sources(monkeypatch):
    seen = []
    def fake_fetch(src, mode, *args, out=None, timeout=120):
        seen.append(src)
        Path(out).write_text('{"rows":[{"source":"%s","title":"T"}]}' % src, encoding="utf-8")
        return None
    monkeypatch.setattr(A, "fetch", fake_fetch)
    r = A.fetch_group("测试", list(A.LAW_SOURCES))
    assert set(seen) == set(A.LAW_SOURCES)
    assert set(r["source_summary"]) == set(A.LAW_SOURCES)


def test_search_from_form_group_selects_sources(monkeypatch):
    seen = []
    def fake_fetch_group(keyword, sources=None, timeout=120):
        seen.append(sources)
        return {"mode": "aggregate", "keyword": keyword, "rows": [], "ok_sources": [],
                "failed_sources": [], "source_summary": {}, "total": 0}
    monkeypatch.setattr(S.aggregator, "fetch_group", fake_fetch_group)
    S.search_from_form({"keyword": "测试", "mode": "aggregate"}, group="law")
    S.search_from_form({"keyword": "测试", "mode": "aggregate"}, group="practice")
    assert set(seen[0]) == set(A.LAW_SOURCES)
    assert set(seen[1]) == set(A.PRACTICE_SOURCES)


def test_search_post_emits_practice_slot_inside_results(monkeypatch):
    from starlette.testclient import TestClient
    import web.app as APP
    c = TestClient(APP.create_app())
    law = S._outcome({"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}},
                     kind="results", ok=True, status="ok", rows=[], total=0,
                     ok_sources=["chinatax"], failed_sources=[], source_summary={})
    monkeypatch.setattr(APP.service, "fast_law_from_form", lambda form: law)
    monkeypatch.setattr(APP.service, "search_from_form", lambda form, group=None: law)
    class NoThread:
        def __init__(self, *a, **kw):
            pass
        def start(self):
            pass
    monkeypatch.setattr(APP.threading, "Thread", NoThread)
    monkeypatch.setattr(APP, "_LATEST_JOB", "", raising=False)
    APP._JOBS.clear()
    r = c.post("/search", data={"keyword": "测试", "mode": "aggregate"},
               headers={"HX-Request": "true"})
    assert r.status_code == 200
    assert 'id="practice-slot"' in r.text
    assert "/search/practice?" in r.text and "job=" in r.text and "keyword=" in r.text
    # 实务补全占位必须位于 #results 内部：新检索整体换出 #results 时旧占位随之移除
    start = r.text.index('id="results"')
    end = r.text.index("</section>", start)
    assert start < r.text.index('id="practice-slot"') < end
    APP._JOBS.clear()


def test_search_post_single_source_select_does_not_start_progressive(monkeypatch):
    from starlette.testclient import TestClient
    from scripts.fetch.web_bridge import FetchResult
    import web.app as APP
    calls = []
    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        calls.append((src, mode, args))
        Path(out).write_text(json.dumps({
            "status": "ok", "ok": True, "source": src, "fetched_at": "2026-12-23T10:30:00+08:00",
            "rows": [{"title": "中华人民共和国增值税法", "doc_no": "主席令第四十一号",
                      "date": "2024-12-25", "status": "valid", "department": "全国人大常委会",
                      "url": "https://flk.npc.gov.cn/detail2.html?id=abc"}],
        }, ensure_ascii=False), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})
    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    monkeypatch.setattr(S.aggregator, "fetch_all",
                        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("single search must not aggregate")))
    monkeypatch.setattr(APP, "_LATEST_JOB", "", raising=False)
    APP._JOBS.clear()
    c = TestClient(APP.create_app())
    r = c.post("/search", data={"keyword": "增值税", "source": "single:flk"},
               headers={"HX-Request": "true"})
    assert r.status_code == 200
    assert 'id="practice-slot"' not in r.text
    assert "中华人民共和国增值税法" in r.text and "单源精查" in r.text
    assert len(calls) == 1 and calls[0][0] == "flk" and calls[0][1] == "search"
    time.sleep(0.35)
    assert len(calls) == 1, f"单源检索被后台重复取数：{calls}"
    assert not APP._JOBS


def test_practice_endpoint_ignores_stale_job(monkeypatch):
    from starlette.testclient import TestClient
    import web.app as APP
    c = TestClient(APP.create_app())
    req = {"mode": "aggregate", "keyword": "旧词", "source": "", "filters": {}}
    law = S._outcome(req, kind="results", ok=True, status="ok", rows=[], total=0,
                     ok_sources=["flk"], failed_sources=[], source_summary={})
    ev1, ev2 = threading.Event(), threading.Event()
    APP._JOBS.clear()
    APP._JOBS["job-old"] = (ev1, None, law)
    APP._JOBS["job-new"] = (ev2, None, law)
    monkeypatch.setattr(APP, "_LATEST_JOB", "job-new", raising=False)
    ev1.set()
    r = c.get("/search/practice", params={"job": "job-old", "keyword": "旧词"})
    assert r.status_code == 200
    assert r.text == ""
    assert "hx-swap-oob" not in r.text
    APP._JOBS.clear()


def test_practice_merge_promotes_empty_law_with_practice_rows(monkeypatch):
    from starlette.testclient import TestClient
    import web.app as APP
    c = TestClient(APP.create_app())
    req = {"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}}
    row = {"source": "wechat", "authority_tier": "T4", "title": "增值税实务解读",
           "date": "2026-01-05", "url": "http://mp.weixin.qq.com/s?signature=A"}
    law = S._outcome(req, kind="empty", ok=True, status="empty_confirmed",
                     message="各数据源已明确返回 0 条结果。", ok_sources=["flk"],
                     failed_sources=[], source_summary={"flk": 0})
    practice = S._outcome(req, kind="results", ok=True, status="ok", rows=[row], total=1,
                          ok_sources=["wechat"], failed_sources=[], source_summary={"wechat": 1})
    ev = threading.Event()
    ev.set()
    APP._JOBS.clear()
    APP._JOBS["job-mix"] = (ev, practice, law)
    monkeypatch.setattr(APP, "_LATEST_JOB", "job-mix", raising=False)
    r = c.get("/search/practice", params={"job": "job-mix", "keyword": "测试"})
    assert r.status_code == 200 and "hx-swap-oob" in r.text
    assert "result-card" in r.text and "共 1 条" in r.text
    assert "未检索到匹配结果" not in r.text
    APP._JOBS.clear()


def test_search_aggregate_labels_zero_hit_sources(monkeypatch):
    """上游应答 0 条的源在「来源命中」里占位显示 0 条，而不是标签消失。"""
    monkeypatch.setattr(S.aggregator, "fetch_all", lambda kw, sources=None, timeout=120: {
        "mode": "aggregate", "keyword": kw, "rows": [],
        "ok_sources": ["chinatax", "ctaxnews"], "failed_sources": [],
        "source_summary": {"chinatax": 0, "ctaxnews": 0}, "total": 0})
    out = S.search_from_form({"keyword": "消费税征收环节", "mode": "aggregate"})
    assert out["source_summary"].get("ctaxnews") == 0
    assert out["source_summary"].get("chinatax") == 0
