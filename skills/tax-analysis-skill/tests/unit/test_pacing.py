#!/usr/bin/env python3
"""反反爬机制生效性契约：最小间隔、冷却、风控字面、失败退避、后台链与零磁盘。"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from scripts.fetch import pacing as PC
from scripts.fetch import fast_http as FH
import requests
from web.core import service as S
import web.app as APP
from starlette.testclient import TestClient


def _reset(site: str):
    PC.mark_ok(site)
    with PC._lock:
        PC._last_at.pop(site, None)


def test_pacing_is_memory_only_and_no_disk_paths():
    src = (ROOT / "scripts" / "fetch" / "pacing.py").read_text(encoding="utf-8")
    for forbidden in ("open(", "Path(", "tempfile", "json.dump", "sqlite", "os.mkdir"):
        assert forbidden not in src


def test_min_interval_enforced_between_consecutive_acquire(monkeypatch):
    monkeypatch.setitem(PC.MIN_INTERVAL, "flk", 0.12)
    _reset("flk")
    assert PC.acquire("flk", timeout=1.0) is True
    t0 = time.monotonic()
    assert PC.acquire("flk", timeout=1.0) is True
    assert time.monotonic() - t0 >= 0.10
    _reset("flk")


def test_cooldown_blocks_then_expires(monkeypatch):
    monkeypatch.setitem(PC.COOLDOWN, "flk", 0.12)
    _reset("flk")
    PC.mark_blocked("flk", "429")
    assert PC.cooldown_left("flk") > 0
    assert PC.acquire("flk", timeout=0.5) is False
    time.sleep(0.15)
    assert PC.cooldown_left("flk") == 0
    assert PC.acquire("flk", timeout=0.5) is True
    _reset("flk")


def test_challenge_marks_all_waf_sites_positive_and_negative():
    assert PC.is_challenge("flk", "系统异常") is True
    assert PC.is_challenge("flk", "正常标题") is False
    assert PC.is_challenge("flk", status=429) is True
    assert PC.is_challenge("shui5", "arg1=abc; renderData") is True
    assert PC.is_challenge("shui5", "普通文章标题") is False
    assert PC.is_challenge("wechat", "/antispider/") is True
    assert PC.is_challenge("wechat", "appmsgcaptcha") is True
    assert PC.is_challenge("wechat", "正常公众号文章") is False


def test_fast_http_skips_cooled_source_without_request(monkeypatch):
    calls = []
    monkeypatch.setattr(FH, "_flk", lambda *a, **kw: (calls.append(1) or ([], "flk")))
    _reset("flk")
    PC.mark_blocked("flk", "429", 10.0)
    assert FH.fetch_source("增值税", "flk") == {}
    assert calls == []
    _reset("flk")


def test_http_failure_triggers_cooldown_and_skips_next_attempt(monkeypatch):
    calls = []

    def boom(*a, **kw):
        calls.append(1)
        raise requests.ConnectionError("blocked")

    monkeypatch.setattr(FH, "_flk", boom)
    _reset("flk")
    assert FH.fetch_source("增值税", "flk") == {}
    assert PC.cooldown_left("flk") > 0
    assert FH.fetch_source("增值税", "flk") == {}
    assert len(calls) == 1  # 第二次被冷却直接拦下，未打上游
    _reset("flk")


def test_background_chain_skips_cooled_cdp_source(monkeypatch):
    """后台链对已冷却的 shui5 不发起 CDP 取数；wechat 走纯 HTTP 照常取数。"""
    seen = []
    law = S._outcome({"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}},
                     kind="results", ok=True, status="ok",
                     rows=[{"source": "flk", "title": "增值税法", "url": "https://a/1"}],
                     total=1, ok_sources=["flk"], source_summary={"flk": 1})

    def fake_fast_law(form):
        return law

    def fake_mof(form, source="mof"):
        seen.append(source)
        return None

    def fake_cdp(form, source, timeout=15):
        seen.append(source)
        return None

    monkeypatch.setattr(S, "fast_law_from_form", fake_fast_law)
    monkeypatch.setattr(S, "fast_background_from_form", fake_mof)
    monkeypatch.setattr(S, "fast_source_from_form", fake_cdp)
    monkeypatch.setattr(APP.cross_source, "build_enrichments", lambda *a, **kw: {})
    _reset("shui5")
    _reset("wechat")
    PC.mark_blocked("shui5", "arg1", 10.0)
    c = TestClient(APP.create_app())
    r = c.post("/search", data={"keyword": "测试", "mode": "aggregate"},
               headers={"HX-Request": "true"})
    assert r.status_code == 200
    job = APP._LATEST_JOB
    for src in APP.SOURCE_CHAIN:
        APP._JOBS[job]["events"][src][0].wait(timeout=5)
    assert "mof" in seen and "wechat" in seen
    assert "shui5" not in seen  # 仅冷却源被跳过，其余源照常取数
    _reset("shui5")
    _reset("wechat")
    APP._JOBS.clear()


def test_http_read_disabled_for_waf_sources():
    assert FH.fetch_read("shui5", "https://www.shui5.cn/article/1.html") == ""
    assert FH.fetch_read("wechat", "https://mp.weixin.qq.com/s/x") == ""


def test_http_read_rejects_error_pages(monkeypatch):
    class R:
        status_code = 404
        text = "404 Not Found"
        apparent_encoding = "utf-8"
    monkeypatch.setattr(FH.requests, "get", lambda *a, **kw: R())
    assert FH.fetch_read("chinatax", "https://www.chinatax.gov.cn/a") == ""


def test_fetch_detail_uses_http_first_for_non_waf_and_cdp_for_waf(monkeypatch):
    calls = []
    monkeypatch.setattr(FH, "fetch_read", lambda src, url: (
        calls.append(("http", src)) or ("第一条 测试用例正文内容" * 10)))
    monkeypatch.setattr(S.web_bridge, "fetch", lambda *a, **kw: (
        calls.append(("cdp", a[0])) or S.web_bridge.FetchResult(a[0], "read", 0, {"status": "ok", "rows": []})))
    info = S.fetch_detail("chinatax", "https://www.chinatax.gov.cn/a.html", {"title": "T"})
    assert info["read_ok"] is True and calls == [("http", "chinatax")]
    calls.clear()
    monkeypatch.setattr(FH, "fetch_read", lambda src, url: (calls.append(("http", src)) or ""))
    S.fetch_detail("shui5", "https://www.shui5.cn/article/1.html", {"title": "T"})
    assert all(kind != "http" for kind, _ in calls)
    assert ("cdp", "shui5") in calls


