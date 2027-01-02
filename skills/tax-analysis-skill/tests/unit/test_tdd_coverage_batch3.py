#!/usr/bin/env python3
"""TDD 全覆盖补测批次三：纯 HTTP 快速通道、门禁运行器/浏览器层、mof/flk 源驱动。"""
import io
import json
import subprocess
import sys
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch import fast_http as fh  # noqa: E402
from scripts.quality import browser as qb  # noqa: E402
from scripts.quality import runner as qr  # noqa: E402
from search_source.flk import fetch as flk  # noqa: E402
from search_source.mof import fetch as mof  # noqa: E402


# ============================================================================
# scripts/fetch/fast_http.py
# ============================================================================

class FakeResp:
    def __init__(self, status=200, payload=None, text="", json_data=None):
        self.status_code = status
        self._payload = payload
        self.text = text
        self._json = json_data
        self.apparent_encoding = "utf-8"

    def json(self):
        if self._json is not None:
            return self._json
        return self._payload


def test_fast_http_request_retry_and_errors(monkeypatch):
    calls = []
    seq = [FakeResp(200, {"ok": 1})]

    def get(url, **kw):
        calls.append(("GET", url, kw))
        r = seq.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(fh.requests, "get", get)
    assert fh._request("GET", "https://x", params={"a": 1}) is not None
    assert calls[-1][0] == "GET" and calls[-1][1] == "https://x"

    # 5xx 重试一次仍失败 → RuntimeError
    monkeypatch.setattr(fh.requests, "get", lambda url, **kw: FakeResp(502))
    with pytest.raises(RuntimeError, match="HTTP 502"):
        fh._request("GET", "https://x")

    # accept_5xx：返回最后一次 5xx 响应
    r = fh._request("GET", "https://x", accept_5xx=True)
    assert r.status_code == 502

    # 网络异常一次后成功
    seq2 = [requests.ConnectionError("boom"), FakeResp(200, {"k": 1})]

    def get2(url, **kw):
        r = seq2.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(fh.requests, "get", get2)
    assert fh._request_json("GET", "https://x") == {"k": 1}

    # POST 路径
    posted = []

    def post(url, **kw):
        posted.append((url, kw))
        return FakeResp(200, {"p": 1})

    monkeypatch.setattr(fh.requests, "post", post)
    pr = fh._request("POST", "https://y", json={"b": 2})
    assert pr.status_code == 200 and posted and posted[0][1]["json"] == {"b": 2}

    # 预算已耗尽
    with pytest.raises(TimeoutError):
        fh._request("GET", "https://x", deadline=time.monotonic() - 1)


def test_fast_http_chinatax_concurrent_and_params():
    p = fh._params_for_chinatax("增值税", "税务部门规章",
                                {"sort": "relevance", "expiry": "valid",
                                 "date_from": "2024-01-01", "date_to": "2024-12-31",
                                 "scope": "title"})
    assert p["orderBy"] == "5" and p["xxgkAging"] == "全文有效"
    assert p["cwrqStart"] == "2024-01-01 00:00:00" and p["cwrqEnd"] == "2024-12-31 23:59:59"
    assert p["show"] == "title"
    p0 = fh._params_for_chinatax("kw", "法律", {})
    assert p0["orderBy"] == "5" and "xxgkAging" not in p0

    def fake_req(method, url, **kw):
        label = kw["params"]["label"]
        if label == "法律":
            return {"searchResultAll": {"searchTotal": [
                {"id": "1_2", "title": "A", "url": "https://a/1.htm", "cwrq": "2024-01-01"},
                {"id": "9_9", "title": "无链接", "url": ""},
            ]}}
        if label == "税务部门规章":
            return {"searchResultAll": {"searchTotal": [
                {"id": "1_3", "title": "重复", "url": "https://a/1.htm"},
                {"id": "2_4", "title": "B", "url": "https://a/2.htm"},
            ]}}
        return {"searchResultAll": {"searchTotal": []}}

    orig = fh._request_json
    fh._request_json = fake_req
    try:
        rows, src = fh._chinatax("kw", {})
    finally:
        fh._request_json = orig
    assert src == "chinatax"
    urls = [r["url"] for r in rows]
    assert urls.count("https://a/1.htm") == 1  # uid 去重
    assert "https://a/2.htm" in urls and "" not in urls


def test_fast_http_flk_ctaxnews_and_mof_parse():
    body = fh._flk_body("kw", {"scope": "fulltext", "expiry": "valid",
                              "date_from": "2024-01-01", "match": "exact", "sort": "date"})
    assert body["searchRange"] == 2 and body["sxx"] == ["3"] and body["searchType"] == 1
    assert body["gbrq"] == ["2024-01-01", "2099-12-31"]
    assert body["orderByParam"] == {"order": "-1", "sort": "gbrq"}
    assert fh._flk_body("kw", {})["searchRange"] == 1

    orig = fh._request_json
    fh._request_json = lambda m, u, **kw: {"rows": [
        {"bbbs": "b1", "title": "法规一", "sxx": "3"},
        {"bbbs": "b2", "title": "法规二", "sxx": "1"},
    ]}
    try:
        rows, src = fh._flk("kw", {})
    finally:
        fh._request_json = orig
    assert src == "flk" and len(rows) == 2 and rows[0]["status"] == "valid"

    orig = fh._request_json
    fh._request_json = lambda m, u, **kw: {"article": [
        {"articleid": "1", "title": "T1", "url": "https://t/1.html", "date": "2024-01-02"},
        {"articleid": "2", "title": "T2", "url": "https://t/1.html"},
        {"articleid": "3", "title": "T3", "url": ""},
        {"articleid": "4", "title": "T4", "url": "https://t/4.html"},
    ]}
    try:
        rows, src = fh._ctaxnews("kw", {})
    finally:
        fh._request_json = orig
    assert src == "ctaxnews" and [r["url"] for r in rows] == ["https://t/1.html", "https://t/4.html"]

    html = ('<a href="/t20240102_123.htm">财政部关于增值税的通知</a>'
            '<a href="https://search.mof.gov.cn/x/t20240102_1.htm">噪声</a>'
            '<a href="https://szs.mof.gov.cn/guanyuwomen/t20240102_2.htm">关于我们</a>'
            '<a href="https://szs.mof.gov.cn/zhengcefabu/t20240103_9.htm">短</a>'
            '<a href="https://szs.mof.gov.cn/zhengcefabu/t20240103_10.htm">关于明确增值税政策的公告</a>'
            '<a href="https://szs.mof.gov.cn/zhengcefabu/t20240103_10.htm">关于明确增值税政策的公告</a>')

    orig_req = fh._request
    fh._request = lambda method, url, **kw: FakeResp(200, text=html)
    try:
        rows, src = fh._mof("增值税", {})
    finally:
        fh._request = orig_req
    assert src == "mof"
    urls = [r["url"] for r in rows]
    assert any("t20240103_10.htm" in u for u in urls)
    assert not any("guanyuwomen" in u or "search.mof" in u for u in urls)
    assert len(urls) == len(set(urls))


def test_fast_http_fetch_source_and_run_http(monkeypatch):
    acq = []
    monkeypatch.setattr(fh.PC, "acquire", lambda site: acq.append(site) or True)
    monkeypatch.setattr(fh.PC, "cooldown_left", lambda site: 0)
    blocked = []
    monkeypatch.setattr(fh.PC, "mark_blocked", lambda site, code, sec: blocked.append((site, code, sec)))

    # 未知源
    assert fh.fetch_source("kw", "unknown", {}) == {}

    # 正常单源
    monkeypatch.setattr(fh, "_chinatax", lambda kw, f: ([{"url": "u", "uid": "u", "title": "kw"}], "chinatax"))
    monkeypatch.setattr(fh.QT, "term_fallback", lambda rows, kw, fn: rows)
    out = fh.fetch_source("kw", "chinatax", {})
    assert "chinatax" in out and acq == ["chinatax"]

    # 空结果 → {}
    monkeypatch.setattr(fh, "_chinatax", lambda kw, f: ([], "chinatax"))
    assert fh.fetch_source("kw", "chinatax", {}) == {}

    # flk 冷却
    monkeypatch.setattr(fh.PC, "cooldown_left", lambda site: 3.0)
    assert fh.fetch_source("kw", "flk", {}) == {}
    monkeypatch.setattr(fh.PC, "cooldown_left", lambda site: 0)

    # 节流拒绝
    monkeypatch.setattr(fh.PC, "acquire", lambda site: False)
    monkeypatch.setattr(fh, "_flk", lambda kw, f: ([{"url": "u"}], "flk"))
    assert fh.fetch_source("kw", "flk", {}) == {}

    # 异常 → 标记受阻并返回 {}
    monkeypatch.setattr(fh.PC, "acquire", lambda site: True)

    def boom(kw, f):
        raise RuntimeError("x")

    monkeypatch.setattr(fh, "_flk", boom)
    assert fh.fetch_source("kw", "flk", {}) == {}
    assert ("flk", "http_error", fh._TRANSIENT_COOLDOWN) in blocked


def test_fast_http_read_paths(monkeypatch):
    assert fh._body_from_html("<script>a</script><p>正文&nbsp;一</p><div>二</div>").count("\n") >= 1
    assert isinstance(fh.supports_http_read("chinatax"), bool)
    assert fh.supports_http_read("__nope__") is False
    assert fh.fetch_read("__nope__", "https://x") == ""

    # flk 详情树遍历
    orig_json, orig_req = fh._request_json, fh._request
    fh._request_json = lambda m, u, **kw: {"data": {"content": {
        "text": "第一条 总则", "children": [{"content": "第二条 细则"}, {"x": []}]}}}
    monkeypatch.setattr(fh.PC, "acquire", lambda site: True)
    try:
        body = fh.fetch_read("flk", "https://flk.npc.gov.cn/detail.html?id=abc")
    finally:
        fh._request_json = orig_json
    assert "第一条 总则" in body and "第二条 细则" in body

    fh._request_json = lambda m, u, **kw: {"data": {"content": None}}
    try:
        assert fh.fetch_read("flk", "https://flk.npc.gov.cn/detail2.html") == ""
    finally:
        fh._request_json = orig_json

    # 普通 HTML 正文
    long_text = "税收政策正文" * 40
    target = fh._HTTP_READ_SOURCES[0] if fh._HTTP_READ_SOURCES else "ctaxnews"
    if target != "flk":
        fh._request = lambda m, u, **kw: FakeResp(200, text=f"<p>{long_text}</p>")
        try:
            b = fh.fetch_read(target, "https://x/a.html")
        finally:
            fh._request = orig_req
        assert "税收政策正文" in b

        fh._request = lambda m, u, **kw: FakeResp(404, text="<p>404 页面不存在</p>")
        try:
            assert fh.fetch_read(target, "https://x/a.html") == ""
        finally:
            fh._request = orig_req

    # 异常路径
    fh._request = lambda m, u, **kw: (_ for _ in ()).throw(requests.Timeout("慢"))
    try:
        assert fh.fetch_read(target, "https://x/a.html") == ""
    finally:
        fh._request = orig_req


def test_fast_http_fetch_law(monkeypatch):
    monkeypatch.setattr(fh, "_run_http", lambda fn, kw, f=None, site="": (
        ([{"url": "u1", "title": "中华人民共和国增值税法"}], "chinatax") if fn is fh._chinatax
        else ([], "flk") if fn is fh._flk
        else (_ for _ in ()).throw(RuntimeError("boom"))))
    out = fh.fetch_law("增值税", {})
    # flk 应答 0 条占位空组；ctaxnews 请求异常不占位（仍属未取到）
    assert list(out) == ["chinatax", "flk"] and out["chinatax"][0]["url"] == "u1"


# ============================================================================
# scripts/quality/runner.py
# ============================================================================

def test_runner_layer_static_and_collected_count(monkeypatch, tmp_path):
    monkeypatch.setattr(qr.K, "run_all", lambda root: {"c1": []})
    assert qr.layer_static() is True
    monkeypatch.setattr(qr.K, "run_all", lambda root: {"c1": ["bad"]})
    assert qr.layer_static() is False

    monkeypatch.setattr(qr.subprocess, "run",
                        lambda *a, **kw: NS(stdout="123 tests collected in 0.1s\n"))
    assert qr._collected_test_count({}) == 123
    monkeypatch.setattr(qr.subprocess, "run", lambda *a, **kw: NS(stdout="no match"))
    assert qr._collected_test_count({}) == 0


def test_runner_layer_pytest(monkeypatch, tmp_path):
    monkeypatch.setattr(qr, "PYTEST_TMP", tmp_path)
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        if "--collect-only" in cmd:
            return NS(stdout="500 tests collected")
        return NS(stdout="500 passed in 0.1s\n", stderr="", returncode=0)

    monkeypatch.setattr(qr.subprocess, "run", fake_run)
    assert qr.layer_pytest() is True
    assert any("--collect-only" in c for c in calls)

    def fail_run(cmd, **kw):
        if "--collect-only" in cmd:
            return NS(stdout="500 tests collected")
        return NS(stdout="1 failed, 499 passed\nFAILED tests/x.py::test_a\n", stderr="", returncode=1)

    monkeypatch.setattr(qr.subprocess, "run", fail_run)
    assert qr.layer_pytest() is False


def test_runner_layer_live(monkeypatch):
    @contextmanager
    def fake_open(url, **kw):
        kind = url if isinstance(url, str) else url.full_url
        if kind.endswith("/health"):
            yield io.BytesIO(b'{"ok": true, "message": "ok"}')
        elif kind.endswith("/json/list"):
            yield io.BytesIO(b'[{"type": "page"}, {"type": "page"}]')
        else:
            raise OSError("unexpected " + kind)

    monkeypatch.setattr(qr.urllib.request, "urlopen", fake_open)

    agg = ('<div class="result-card"><a data-original="/original?u=1">原文</a></div>'
           '检索结果')
    detail = '<div class="orig-body">' + ("很长的正文" * 10) + '</div>'
    single = '<div class="result-card">x</div>'
    tool = '<div class="tool-result">ok</div>'
    responses = {
        "/search": agg,
    }

    def fake_get(path, timeout=120.0):
        if path == "/health":
            return '{"ok": true, "message": "ok"}'
        if path.startswith("/original"):
            return detail
        return ""

    posts = []

    def fake_post(path, data, timeout=180.0):
        posts.append((path, data))
        if path == "/tool/q12366":
            return tool
        if data.get("mode") == "single":
            return single
        return agg

    monkeypatch.setattr(qr, "_get", fake_get)
    monkeypatch.setattr(qr, "_post", fake_post)
    assert qr.layer_live() is True
    assert responses  # keep fixture referenced

    # 详情正文异常 → 失败
    monkeypatch.setattr(qr, "_get", lambda path, timeout=120.0:
                        '{"ok": false, "message": "down"}' if path == "/health"
                        else ('<div class="orig-body">短</div>' if path.startswith("/original") else ""))
    assert qr.layer_live() is False


def test_runner_post_get_and_ensure_cleanup(monkeypatch, tmp_path):
    @contextmanager
    def fake_open(req, timeout=0):
        yield io.BytesIO(b"pong")

    monkeypatch.setattr(qr.urllib.request, "urlopen", fake_open)
    assert qr._post("/x", {"a": 1}) == "pong"
    assert qr._get("/y", timeout=1) == "pong"

    # ensure_runtime：已有健康服务直接 True
    monkeypatch.setattr(qr, "_RUNTIME_PROFILE", tmp_path / "prof")
    monkeypatch.setattr(qr, "ACC", tmp_path)
    ok_opens = []

    @contextmanager
    def healthy(url, timeout=0):
        ok_opens.append(str(url))
        yield io.BytesIO(b'{"ok": true}')

    monkeypatch.setattr(qr.urllib.request, "urlopen", healthy)
    assert qr.ensure_runtime(timeout=0.01) is True
    monkeypatch.undo()

    # ensure_runtime：从头自举成功（首探失败 → Popen 拉起 → 轮询成功）
    monkeypatch.setattr(qr, "_RUNTIME_PROFILE", tmp_path / "prof")
    monkeypatch.setattr(qr, "ACC", tmp_path)
    state = {"n": 0, "spawned": False}

    @contextmanager
    def flaky(url, timeout=0):
        state["n"] += 1
        if state["n"] <= 2 or state["n"] > 3:
            if state["spawned"]:
                yield io.BytesIO(b'{"ok": true}')
                return
        raise OSError("down")

    class FakeProc:
        def __init__(self, *a, **kw):
            state["spawned"] = True
            self.pid = 999
            self.terminated = False

        def poll(self):
            return None

        def wait(self, timeout=None):
            return 0

        def terminate(self):
            self.terminated = True

        def kill(self):
            pass

    monkeypatch.setattr(qr.urllib.request, "urlopen", flaky)
    monkeypatch.setattr(qr.subprocess, "Popen", FakeProc)
    monkeypatch.setattr(qr.time, "sleep", lambda s: None)
    assert qr.ensure_runtime(timeout=1.0) is True
    assert qr._RUNTIME_PROC is not None

    # cleanup_runtime：无进程 → True
    qr._RUNTIME_PROC = None
    assert qr.cleanup_runtime() is True

    # cleanup_runtime：已退出进程 → True
    qr._RUNTIME_PROC = NS(poll=lambda: 0)
    assert qr.cleanup_runtime() is True

    # cleanup_runtime：运行中 → 枚举窗口后等待超时 → terminate
    class HangProc:
        def __init__(self):
            self.terminated = False
            self.pid = 99999999
            self.calls = 0

        def poll(self):
            return None

        def wait(self, timeout=None):
            self.calls += 1
            if self.calls == 1:
                raise subprocess.TimeoutExpired("x", timeout)
            return 0

        def terminate(self):
            self.terminated = True

        def kill(self):
            pass

    hp = HangProc()
    qr._RUNTIME_PROC = hp
    qr.cleanup_runtime()
    assert hp.terminated is True


# ============================================================================
# scripts/quality/browser.py
# ============================================================================

def test_browser_run_playwright_and_layer_browser(monkeypatch, tmp_path):
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        return NS(stdout='{"checks": []}', stderr="warn", returncode=1)

    monkeypatch.setattr(qb.shutil, "which", lambda name: "/fake/playwright-cli")
    monkeypatch.setattr(qb.subprocess, "run", fake_run)
    out = qb._run_playwright(["open", "--browser", "msedge", "http://x"])
    assert "/fake/playwright-cli" in seen[0] and "warn" in out

    monkeypatch.setattr(qb, "ACC", tmp_path)
    monkeypatch.setattr(qb, "_run_playwright", lambda args: "### Result\n{\"ok\":1}\n### End")
    assert qb.layer_browser() is False  # 脚本缺失

    for name in ("01_home_keyboard_toggle_aggregate.js",
                 "02_results_detail_links_copy_scroll.js",
                 "03_filters_single_source_search.js",
                 "04_all_controls_real_clicks.js"):
        (tmp_path / name).write_text("// script", encoding="utf-8")

    good = {"bodyLen": 100, "readErr": 0, "checks": list(range(20)),
            "consoleErrors": [], "localBad": []}
    monkeypatch.setattr(qb, "_run_playwright", lambda args: (
        "Error: boom" if args[0] == "open" else
        "### Result\n" + json.dumps(good) + "\n### End"))
    assert qb.layer_browser() is False  # open 阶段报错直接失败
    for name in ("result_01.json", "result_02.json", "result_03.json", "result_04.json"):
        assert not (tmp_path / name).exists()

    monkeypatch.setattr(qb, "_run_playwright", lambda args: (
        "### Result\n{\"ok\": true}\n### End" if args[0] == "open" else
        "### Result\n" + json.dumps(good) + "\n### End"))
    assert qb.layer_browser() is True
    for name in ("result_01.json", "result_02.json", "result_03.json", "result_04.json"):
        assert (tmp_path / name).exists()


def test_browser_layer_close(monkeypatch, tmp_path):
    monkeypatch.setattr(qb, "ACC", tmp_path)

    class FakeProc:
        pid = 99999999
        returncode = 1

        def __init__(self, *a, **kw):
            pass

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            return self.returncode

        def terminate(self):
            pass

        def kill(self):
            pass

    monkeypatch.setattr(qb.subprocess, "Popen", FakeProc)
    assert qb.layer_close() is False
    assert (tmp_path / "result_close.log").exists()


# ============================================================================
# search_source/mof/fetch.py
# ============================================================================

class FakeEng:
    def __init__(self, nav=None, ev=None):
        self.log = []
        self._nav = nav if nav is not None else [200]
        self._ev = ev

    def navigate(self, url, wait_ms=0, wait_until="commit"):
        self.log.append(("nav", url, wait_ms))
        v = self._nav.pop(0) if len(self._nav) > 1 else self._nav[0]
        return v

    def wait(self, ms):
        self.log.append(("wait", ms))

    def evaluate(self, js, arg=None):
        self.log.append(("eval", js[:24], arg))
        if self._ev:
            return self._ev(js, arg)
        return {}


def test_mof_resolve_channels_and_goto(monkeypatch):
    assert mof.resolve_channels(None)[0] == mof.CHANNELS
    assert mof.resolve_channels("szs") == ({"税政司": "231440"}, "税政司")
    assert mof.resolve_channels("gss") == ({"关税司": "230825"}, "关税司")
    assert mof.resolve_channels("all")[1].startswith("全部")
    with pytest.raises(ValueError, match="未知司局"):
        mof.resolve_channels("不存在")

    eng = FakeEng(nav=[502, 200])
    monkeypatch.setattr(mof, "eng", eng)
    ok, err = mof._goto_page("https://x", wait_ms=50)
    assert ok is True and err == ""
    waits = [x[1] for x in eng.log if x[0] == "wait"]
    assert 1200 in waits

    eng2 = FakeEng(nav=[404])
    monkeypatch.setattr(mof, "eng", eng2)
    ok, err = mof._goto_page("https://x", wait_ms=0)
    assert ok is False and err == "HTTP 404"
    assert len([x for x in eng2.log if x[0] == "nav"]) == 1

    eng3 = FakeEng(nav=[0, 0, 0])
    monkeypatch.setattr(mof, "eng", eng3)
    ok, err = mof._goto_page("https://x", wait_ms=0, retries=1)
    assert ok is False and err == "none"


def test_mof_search_driver_all_modes(monkeypatch):
    def ev(js, arg):
        if js is mof._INP_PAGE_EXTRACT:
            pg = arg["p"]
            return {"rows": [{"title": f"增值税通知{pg}", "url": f"https://szs.mof.gov.cn/t2024010{pg}_1.htm",
                              "snippet": "摘"}],
                    "totalText": "结果约 10 个", "total": 10, "hasNext": pg < 2}
        if js is mof._INP_NORM:
            return [{"title": r["title"], "url": r["url"], "channel": r["channel"],
                     "date": "2024-01-01"} for r in arg]
        return {}

    eng = FakeEng(nav=[200], ev=ev)
    monkeypatch.setattr(mof, "eng", eng)
    monkeypatch.setattr(mof, "_goto_page", lambda *a, **kw: (True, ""))
    d = mof._search_driver("search", "增值税", 5, {"税政司": "231440"}, "税政司", 1, 3)
    assert d["status"] == "ok" and d["returned"] >= 1
    assert d["candidates"] == len(d["rows"])
    assert any(w["code"] == "total_approx" for w in d["warnings"])

    # doc 模式：命中筛选
    def ev_doc(js, arg):
        if js is mof._INP_PAGE_EXTRACT:
            return {"rows": [{"title": "增值税法", "url": "https://szs.mof.gov.cn/t20240101_1.htm", "snippet": ""},
                             {"title": "其他", "url": "https://szs.mof.gov.cn/t20240101_2.htm", "snippet": ""}],
                    "totalText": "", "total": None, "hasNext": False}
        if js is mof._INP_NORM:
            return [{"title": r["title"], "url": r["url"]} for r in arg]
        return {}

    monkeypatch.setattr(mof, "eng", FakeEng(nav=[200], ev=ev_doc))
    d2 = mof._search_driver("doc", "增值税法", 40, {"税政司": "231440"}, "税政司", 1, 1)
    assert d2["matched"] == 1 and d2["doc_number"] == "增值税法"

    # doc 无命中告警
    d3 = mof._search_driver("doc", "不存在", 40, {"税政司": "231440"}, "税政司", 1, 1)
    assert any(w["code"] == "doc_exact_miss" for w in d3["warnings"])

    # 导航失败 → network_error
    monkeypatch.setattr(mof, "_goto_page", lambda *a, **kw: (False, "HTTP 502"))
    d4 = mof._search_driver("search", "增值税", 5, {"税政司": "231440"}, "税政司", 1, 1)
    assert d4["status"] == "network_error" and d4["errors"][0]["code"] == "http_error"

    # 空结果 → empty_confirmed
    monkeypatch.setattr(mof, "_goto_page", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(mof, "eng", FakeEng(nav=[200], ev=lambda js, arg: (
        {"rows": [], "totalText": "", "total": None, "hasNext": False}
        if js is mof._INP_PAGE_EXTRACT else [])))
    d5 = mof._search_driver("search", "增值税", 5, {"税政司": "231440"}, "税政司", 1, 1)
    assert d5["status"] == "empty_confirmed" and d5["confirmed_empty"] is True

    # evaluate 首次异常后重试成功
    state = {"n": 0}

    def ev_flaky(js, arg):
        if js is mof._INP_PAGE_EXTRACT:
            state["n"] += 1
            if state["n"] == 1:
                raise RuntimeError("context destroyed")
            return {"rows": [{"title": "增值税", "url": "https://szs.mof.gov.cn/t20240101_1.htm", "snippet": ""}],
                    "totalText": "", "total": None, "hasNext": False}
        return [{"title": "增值税", "url": "u"}]

    monkeypatch.setattr(mof, "eng", FakeEng(nav=[200], ev=ev_flaky))
    d6 = mof._search_driver("search", "增值税", 5, {"税政司": "231440"}, "税政司", 1, 1)
    assert d6["status"] == "ok"

    # 重试仍失败 → page_failed
    def ev_boom(js, arg):
        if js is mof._INP_PAGE_EXTRACT:
            raise RuntimeError("boom")
        return []

    monkeypatch.setattr(mof, "eng", FakeEng(nav=[200], ev=ev_boom))
    d7 = mof._search_driver("search", "增值税", 5, {"税政司": "231440"}, "税政司", 1, 1)
    assert d7["status"] == "network_error"
    assert d7["errors"][0]["code"] == "page_failed"


def test_mof_list_and_read_drivers(monkeypatch):
    def ev_list(js, arg):
        if js is mof._INP_LIST:
            return {"rawRows": [{"title": "文章", "url": "https://szs.mof.gov.cn/t20240101_1.htm", "snippet": ""}]}
        return [{"title": "文章", "url": "https://szs.mof.gov.cn/t20240101_1.htm"}]

    monkeypatch.setattr(mof, "_goto_page", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(mof, "eng", FakeEng(nav=[200], ev=ev_list))
    d = mof._list_driver("https://szs.mof.gov.cn/")
    assert d["status"] == "ok" and d["count"] == 1

    monkeypatch.setattr(mof, "eng", FakeEng(nav=[200], ev=lambda js, arg: (
        {"rawRows": []} if js is mof._INP_LIST else [])))
    d0 = mof._list_driver("https://szs.mof.gov.cn/")
    assert d0["status"] == "empty_confirmed"
    assert d0["warnings"][0]["code"] == "no_links_matched"

    monkeypatch.setattr(mof, "_goto_page", lambda *a, **kw: (False, "HTTP 500"))
    dl = mof._list_driver("https://szs.mof.gov.cn/")
    assert dl["status"] == "network_error"

    # read 模式
    def ev_read(js, arg):
        return {"title": "关于增值税的公告", "metas": {
            "ArticleTitle": "关于增值税的公告", "PubDate": "2024-1-5", "ContentSource": "税政司",
            "Keywords": "增值税;公告；税政", "Description": "d"},
            "body": "正文" * 200, "full_length": 400, "doc_no": "财政部 税务总局公告2024年第1号",
            "attachments": [{"name": "附件.pdf", "url": "https://szs.mof.gov.cn/a.pdf", "type": "pdf"}]}

    monkeypatch.setattr(mof, "_goto_page", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(mof, "eng", FakeEng(nav=[200], ev=ev_read))
    dr = mof._read_driver("https://szs.mof.gov.cn/t20240105_1.htm", 1000)
    assert dr["status"] == "ok" and dr["date"] == "2024-01-05"
    assert dr["keywords"] == ["增值税", "公告", "税政"]
    assert dr["content_level"] == "full_text"

    # 空正文但有附件 → partial
    monkeypatch.setattr(mof, "eng", FakeEng(nav=[200], ev=lambda js, arg: {
        "title": "t", "metas": {}, "body": "", "full_length": 0, "doc_no": "",
        "attachments": [{"name": "a.pdf", "url": "u", "type": "pdf"}]}))
    dr2 = mof._read_driver("https://x/t20240105_1.htm", 1000)
    assert dr2["status"] == "partial" and dr2["content_level"] == "skeleton_only"

    # 空正文无附件 → parse_error
    monkeypatch.setattr(mof, "eng", FakeEng(nav=[200], ev=lambda js, arg: {
        "title": "t", "metas": {}, "body": "", "full_length": 0, "doc_no": "", "attachments": []}))
    dr3 = mof._read_driver("https://x/t20240105_1.htm", 1000)
    assert dr3["status"] == "parse_error" and dr3["errors"][0]["code"] == "empty_body"

    # 导航失败
    monkeypatch.setattr(mof, "_goto_page", lambda *a, **kw: (False, "HTTP 502"))
    dr4 = mof._read_driver("https://x/t20240105_1.htm", 1000)
    assert dr4["status"] == "network_error"


# ============================================================================
# search_source/flk/fetch.py
# ============================================================================

def _make_docx(paras):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        xml = ('<?xml version="1.0" encoding="UTF-8"?>'
               '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
               + "".join(f'<w:p><w:r><w:t>{p}</w:t></w:r></w:p>' for p in paras)
               + '</w:body></w:document>')
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_flk_body_preview_fallback():
    b = flk.build_search_body("增值税", True, 2, 20, "现行有效", 1, True, "2024-01-01", "2024-12-31", "date")
    assert b["searchType"] == 1 and b["sxx"] == ["3"] and b["searchRange"] == 2
    assert b["gbrq"] == ["2024-01-01", "2024-12-31"]
    assert b["orderByParam"] == {"order": "-1", "sort": "gbrq"}
    b2 = flk.build_search_body("kw", False, 1, 10, "", 1, False, "", "", "relevance")
    assert b2["sxx"] == [] and b2["gbrq"] == [] and b2["orderByParam"]["order"] == ""

    pv = flk.derive_preview("第一条 总则\n第二条 细则\n第三条 附则")
    assert pv["article_count"] == 3 and pv["numbering_pattern"] == "chinese"
    pv2 = flk.derive_preview("第1条 甲\n第2条 乙")
    assert pv2["numbering_pattern"] == "arabic"
    assert flk.derive_preview("")["numbering_pattern"] == "unknown"

    assert flk.need_fulltext_fallback({"rows": []}) is True
    assert flk.need_fulltext_fallback({"rows": [1]}) is False
    assert flk.need_fulltext_fallback({"rows": [], "apiError": "x"}) is False


def test_flk_docx_and_download_helpers(monkeypatch, tmp_path):
    raw = _make_docx(["第一条 为了规范增值税", "第二条 应税交易"])
    assert flk._parse_docx(raw) == ["第一条 为了规范增值税", "第二条 应税交易"]
    assert flk._parse_docx(b"not a zip") == []

    @contextmanager
    def fake_open(req, timeout=0):
        yield io.BytesIO(raw)

    monkeypatch.setattr(flk.urllib.request, "urlopen", fake_open)
    assert flk._download_docx("https://x/docx") == raw
    assert flk._download_docx("") == b""
    monkeypatch.setattr(flk.urllib.request, "urlopen",
                        lambda *a, **kw: (_ for _ in ()).throw(OSError("down")))
    assert flk._download_docx("https://x/docx") == b""

    assert flk._download_filename("关于《增值税法》的/说明*?", "ff808081abcdef1234", "docx").endswith(".docx")
    assert "ff808081" in flk._download_filename("标题", "ff808081abcdef1234", "pdf")

    assert flk._extract_bbbs("https://flk.npc.gov.cn/detail.html?id=abc123") == "abc123"
    assert flk._extract_bbbs("ff8080812345678901") == "ff8080812345678901"
    assert flk._extract_bbbs("plain") == "plain"

    eng = FakeEng(ev=lambda js, arg: "https://signed/docx")
    monkeypatch.setattr(flk, "eng", eng)
    assert flk._signed_url("bb", "docx") == "https://signed/docx"

    # _download_driver：成功落盘
    monkeypatch.setattr(flk, "eng", FakeEng(nav=[200], ev=lambda js, arg: (
        {"meta": {"title": "增值税法"}} if js is flk._INP_DETAIL else "")))
    monkeypatch.setattr(flk, "_signed_url", lambda bbbs, fmt: "https://signed/x")
    monkeypatch.setattr(flk, "_download_docx", lambda url: raw)
    out_file = tmp_path / "law.docx"
    d = flk._download_driver("https://flk.npc.gov.cn/detail.html?id=ff808081", "docx", str(out_file))
    assert d["status"] == "ok" and out_file.read_bytes() == raw and d["bytes"] == len(raw)

    # 无字节流 → upstream_bug
    monkeypatch.setattr(flk, "_download_docx", lambda url: b"")
    d2 = flk._download_driver("https://flk.npc.gov.cn/detail.html?id=ff808081", "docx", str(out_file))
    assert d2["status"] == "upstream_bug"


def test_flk_search_driver_and_fallback(monkeypatch):
    def ev(js, arg):
        rng = arg["body"]["searchRange"]
        if rng == 2:
            return {"mode": "search", "total": 2, "rows": [
                {"bbbs": "b1", "title": "增值税法", "sxx": "3", "gbrq": "2024-01-01"}]}
        return {"mode": "search", "total": 0, "rows": []}

    eng = FakeEng(nav=[200], ev=ev)
    monkeypatch.setattr(flk, "eng", eng)
    d = flk._search_driver("增值税", False, 1, 20, pages=1, fulltext_fallback=True)
    assert d.get("search_range") == 2 and d["rows"][0]["title"] == "增值税法"
    assert any(w["code"] == "fulltext_fallback" for w in d["warnings"])
    assert any(x[0] == "nav" and "search?title=" in x[1] for x in eng.log)

    # 兜底也无结果 → fulltext_fallback_exhausted
    monkeypatch.setattr(flk, "eng", FakeEng(nav=[200],
                        ev=lambda js, arg: {"mode": "search", "total": 0, "rows": []}))
    d2 = flk._search_driver("增值税", False, 1, 20, pages=1, fulltext_fallback=True)
    assert d2["fulltext_fallback_exhausted"] is True

    # 不需要兜底时直接返回标题结果
    monkeypatch.setattr(flk, "eng", FakeEng(nav=[200], ev=lambda js, arg: {
        "mode": "search", "total": 1, "rows": [{"bbbs": "b1", "title": "增值税法", "sxx": "3"}]}))
    d3 = flk._search_driver("增值税", False, 1, 20)
    assert len(d3["rows"]) == 1 and "search_range" not in d3


def test_flk_read_driver_paths(monkeypatch):
    raw = _make_docx(["第一条 " + "正文" * 120])
    got = {"mode": "read", "meta": {"title": "增值税法"}, "ossFile": {
        "ossWordPath": "https://oss/a.docx", "ossPdfPath": "https://oss/a.pdf"},
        "content": [{"c": "第一条"}, {"c": ""}], "contentTextLen": 0,
        "docxUrl": "https://signed/a.docx", "contentTreeNodes": 2, "related": []}
    monkeypatch.setattr(flk, "eng", FakeEng(nav=[200], ev=lambda js, arg: got))
    monkeypatch.setattr(flk, "_download_docx", lambda url: raw)
    d = flk._read_driver("https://flk.npc.gov.cn/detail.html?id=ff808081abcdef", 12000)
    assert d["status"] == "ok" and d["content_source"] == "official_docx"
    assert d["content_level"] == "full_text" and d["body"].startswith("第一条")

    # 树正文足够长 → 不再取 docx
    long_text = "条文内容" * 60
    got2 = {**got, "content": [{"c": long_text}], "contentTextLen": len(long_text)}
    monkeypatch.setattr(flk, "eng", FakeEng(nav=[200], ev=lambda js, arg: got2))
    d2 = flk._read_driver("https://flk.npc.gov.cn/detail.html?id=ff808081abcdef", 12000)
    assert d2["content_source"] == "content_tree" and d2["content_level"] == "full_text"

    # 骨架且 docx 取不到 → skeleton_only
    got3 = {**got, "content": [{"c": "第一条"}], "contentTextLen": 3}
    monkeypatch.setattr(flk, "eng", FakeEng(nav=[200], ev=lambda js, arg: got3))
    monkeypatch.setattr(flk, "_download_docx", lambda url: b"")
    d3 = flk._read_driver("https://flk.npc.gov.cn/detail.html?id=ff808081abcdef", 12000)
    assert d3["content_level"] == "skeleton_only" and "diagnosis" in d3

    # apiError → parse_error
    monkeypatch.setattr(flk, "eng", FakeEng(nav=[200], ev=lambda js, arg: {"apiError": "系统异常"}))
    d4 = flk._read_driver("https://flk.npc.gov.cn/detail.html?id=ff808081abcdef", 12000)
    assert d4["status"] == "parse_error" and d4["diagnosis"] == "系统异常"

    # 空正文且无文档 → empty / upstream_bug
    got5 = {**got, "content": [], "contentTextLen": 0, "meta": {"title": "法"}}
    monkeypatch.setattr(flk, "eng", FakeEng(nav=[200], ev=lambda js, arg: got5))
    d5 = flk._read_driver("bbbs", 12000)
    assert d5["content_level"] == "empty" and d5["status"] == "upstream_bug"
