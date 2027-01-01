#!/usr/bin/env python3
"""TDD 全覆盖补测批次二：CDP 引擎与 Windows 窗口隐藏底座。

用可控假页面/假 user32 验证真实控制流（页级自愈、重试、响应捕获、窗口差集），
不依赖在线 CDP 壳。
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch import _engine as eng  # noqa: E402
from scripts.fetch import _winhide as wh  # noqa: E402


class TargetClosedError(RuntimeError):
    pass


class FakeLoc:
    def __init__(self, log, fail=False):
        self.log, self.fail = log, fail

    @property
    def first(self):
        return self

    def fill(self, val, timeout=0):
        self.log.append(("fill", val, timeout))
        if self.fail:
            raise TargetClosedError("closed")

    def click(self, timeout=0):
        self.log.append(("click", timeout))
        if self.fail:
            raise TargetClosedError("closed")


class FakePage:
    def __init__(self, *, fail_goto=0, fail_eval=0, eval_result=None, closed=False):
        self.log = []
        self.fail_goto, self.fail_eval = fail_goto, fail_eval
        self.eval_result = eval_result
        self._closed = closed
        self.context = self
        self.pages = [self]
        self.handlers = []

    def is_closed(self):
        return self._closed

    def goto(self, url, wait_until="", timeout=0):
        self.log.append(("goto", url, wait_until))
        if self.fail_goto > 0:
            self.fail_goto -= 1
            raise TargetClosedError("Target page, context or browser has been closed")
        return type("Resp", (), {"status": 200})()

    def wait_for_timeout(self, ms):
        self.log.append(("wait", ms))

    def wait_for_load_state(self, state, timeout=0):
        self.log.append(("load", state, timeout))

    def locator(self, sel):
        self.log.append(("locator", sel))
        return FakeLoc(self.log, fail=self.fail_eval > 0)

    @property
    def keyboard(self):
        return self

    def press(self, key):
        self.log.append(("press", key))

    def evaluate(self, js, *args):
        self.log.append(("evaluate", js[:20], args))
        if self.fail_eval > 0:
            self.fail_eval -= 1
            raise TargetClosedError("Target closed")
        return self.eval_result if self.eval_result is not None else {"ok": True}

    def on(self, event, handler):
        self.handlers.append((event, handler))

    def off(self, event, handler):
        self.handlers.remove((event, handler))


def _patch_page(monkeypatch, fake):
    state = {"n": 0}

    def get_page():
        if state["n"] == 0:
            state["n"] += 1
            return fake
        return fake

    monkeypatch.setattr(eng, "page", get_page)
    return fake


def test_is_page_lost_and_endpoint(monkeypatch):
    assert eng._is_page_lost(TargetClosedError("closed")) is True
    assert eng._is_page_lost(RuntimeError("Execution context was destroyed")) is True
    assert eng._is_page_lost(RuntimeError("target page, context or browser has been closed")) is True
    assert eng._is_page_lost(ValueError("other")) is False
    monkeypatch.setattr(eng.Config, "cdp_endpoint", lambda: "http://127.0.0.1:9999")
    assert eng._endpoint() == "http://127.0.0.1:9999"


def test_check_handshake_unreachable(monkeypatch):
    monkeypatch.setattr(eng, "_shell_reachable", lambda: False)
    ok, msg = eng.check_handshake(0.1)
    assert ok is False and "壳未就绪" in msg


def test_navigate_retries_once_on_page_lost(monkeypatch):
    fake = FakePage(fail_goto=1)
    _patch_page(monkeypatch, fake)
    monkeypatch.setattr(eng, "_worker", None)
    assert eng.navigate("https://x", wait_ms=50, wait_until="commit") == 200
    assert len([x for x in fake.log if x[0] == "goto"]) == 2
    assert ("wait", 50) in fake.log


def test_navigate_non_page_error_returns_zero(monkeypatch):
    fake = FakePage()
    _patch_page(monkeypatch, fake)
    monkeypatch.setitem = None

    def bad_goto(url, **kw):
        raise ValueError("bad url")

    fake.goto = bad_goto
    assert eng.navigate("https://x", wait_ms=0) == 0


def test_drivers_fill_click_press_wait_and_failures(monkeypatch):
    fake = FakePage(fail_eval=2)
    _patch_page(monkeypatch, fake)
    assert eng.fill(".a", "123") is False
    assert eng.click(".b") is False
    eng.press("Enter")
    eng.wait(100)
    fake.fail_eval = 0
    assert eng.fill(".a", "123") is True
    assert eng.click(".b") is True
    assert ("press", "Enter") in fake.log
    assert ("wait", 100) in fake.log


def test_evaluate_retries_once_and_evaluate_on(monkeypatch):
    fake = FakePage(fail_eval=1, eval_result={"rows": [1, 2]})
    _patch_page(monkeypatch, fake)
    assert eng.evaluate("() => 1", {"a": 1}) == {"rows": [1, 2]}
    assert len([x for x in fake.log if x[0] == "evaluate"]) == 2
    assert eng.evaluate_on(fake, "() => 2", 3) == {"rows": [1, 2]}
    assert eng.evaluate_on(fake, "() => 3") == {"rows": [1, 2]}


def test_run_inpage_open_page_read_body(monkeypatch):
    fake = FakePage(eval_result={"title": "T", "body": "正文"})
    _patch_page(monkeypatch, fake)
    assert eng.run_inpage("https://x", "async cfg => 1", {"k": 1}, wait_ms=10) == {"title": "T", "body": "正文"}
    assert ("goto", "https://x", "commit") in fake.log
    assert eng.open_page(url="https://x", wait=10) == {"title": "T", "body": "正文"}
    assert eng.read_body(url="https://x", max_len=500, wait=10) == {"title": "T", "body": "正文"}
    assert eng.last_page() is fake
    assert eng.settle_load(100, 10) is fake
    assert ("load", "load", 100) in fake.log


def test_ensure_pages_reuses_existing_worker_and_creates_missing(monkeypatch):
    anchor = FakePage()
    worker = FakePage()
    worker.evaluate = lambda js, *a: 1 if "__tax_worker" in js else True
    ctx = type("Ctx", (), {"pages": [anchor, worker],
                           "new_page": lambda self: (_ for _ in ()).throw(AssertionError("should reuse"))})()
    browser = type("Browser", (), {"contexts": [ctx]})()
    monkeypatch.setattr(eng, "_connect", lambda timeout=20.0: browser)
    monkeypatch.setattr(eng, "_anchor", None)
    monkeypatch.setattr(eng, "_worker", None)
    assert eng._ensure_pages() is worker
    assert eng._anchor is anchor

    # 无 worker 时新建并隐藏新窗口
    created = FakePage()
    ctx2 = type("Ctx2", (), {"pages": [anchor], "new_page": lambda self: created})()
    browser2 = type("Browser2", (), {"contexts": [ctx2]})()
    monkeypatch.setattr(eng, "_connect", lambda timeout=20.0: browser2)
    monkeypatch.setattr(eng, "_anchor", anchor)
    monkeypatch.setattr(eng, "_worker", None)
    hidden = []
    monkeypatch.setattr(eng, "visible_hwnds", lambda: set())
    monkeypatch.setattr(eng, "hide_new", lambda before: hidden.append(before) or 1)
    assert eng._ensure_pages() is created
    assert hidden == [set()]


def test_ensure_pages_no_context_raises(monkeypatch):
    monkeypatch.setattr(eng, "_connect", lambda timeout=20.0: type("B", (), {"contexts": []})())
    with pytest.raises(eng.ShellNotReady, match="无浏览器上下文"):
        eng._ensure_pages()


def test_page_resets_connection_on_runtime_error(monkeypatch):
    def bad_ensure():
        raise ValueError("context destroyed")

    monkeypatch.setattr(eng, "_ensure_pages", bad_ensure)
    with pytest.raises(eng.ShellNotReady, match="取数页不可用"):
        eng.page()
    assert eng._browser is None and eng._anchor is None and eng._worker is None


def test_response_capture_filters_and_bounds(monkeypatch):
    fake = FakePage()
    _patch_page(monkeypatch, fake)
    with eng.capture(r"api", max_items=2, max_body=20) as cap:
        assert len(fake.handlers) == 1
        handler = fake.handlers[0][1]
        handler(type("R", (), {"request": type("Q", (), {"method": "OPTIONS"})(), "url": "https://x/api", "status": 200})())
        handler(type("R", (), {"request": type("Q", (), {"method": "GET"})(),
                               "url": "https://x/static", "status": 200})())
        from types import SimpleNamespace as NS
        for i in range(4):
            handler(NS(
                request=NS(method="GET"),
                url=f"https://x/api/{i}", status=200,
                headers={"content-type": "application/json"},
                json=lambda i=i: {"i": i},
            ))
    assert fake.handlers == []
    assert len(cap.items) == 2
    assert cap.items[0] == {"url": "https://x/api/0", "status": 200, "json": {"i": 0}}


def test_winhide_non_windows_and_user32_diff(monkeypatch):
    monkeypatch.setattr(wh.os, "name", "posix")
    assert wh.visible_hwnds() == set()
    assert wh.hide_new({1, 2}) == 0

    monkeypatch.setattr(wh.os, "name", "nt")
    calls = []

    class FakeU32:
        def __init__(self):
            self.IntPtr = int
            self.c_int = int
            self.WINFUNCTYPE = lambda *a: (lambda fn: fn)
            self.wintypes = type("W", (), {"BOOL": bool, "HWND": int, "LPARAM": int})()

        def EnumWindows(self, cb, _):
            for h in (1, 2, 3):
                cb(h, 0)

        def IsWindowVisible(self, h):
            return h in (1, 2, 3)

        def ShowWindow(self, h, code):
            calls.append((h, code))

    import ctypes
    from types import SimpleNamespace as NS
    fake_ctypes = NS(WINFUNCTYPE=lambda *a: (lambda fn: fn))
    fake_u = FakeU32()
    monkeypatch.setattr(wh, "_user32", lambda: (fake_u, fake_ctypes, fake_u.wintypes))
    assert wh.visible_hwnds() == {1, 2, 3}
    assert wh.hide_new({1, 2}) == 1
    assert calls == [(3, 0)]


def test_ensure_pages_reuses_worker_by_window_name_after_navigation(monkeypatch):
    """worker 导航到外站后 window.name 仍在，跨进程精确识别且不调用 new_page。"""
    anchor = FakePage()
    worker = FakePage()
    anchor.evaluate = lambda js, *a: 0 if "window.name" in js else True
    # 模拟 worker 已导航到外部站点：全局变量丢失，但 window.name 跨导航持久
    worker.evaluate = lambda js, *a: 1 if "window.name" in js else True
    ctx = type("Ctx", (), {"pages": [anchor, worker],
                           "new_page": lambda self: (_ for _ in ()).throw(AssertionError("new_page 不该被调用"))})()
    browser = type("Browser", (), {"contexts": [ctx]})()
    monkeypatch.setattr(eng, "_connect", lambda timeout=20.0: browser)
    monkeypatch.setattr(eng, "_anchor", None)
    monkeypatch.setattr(eng, "_worker", None)
    assert eng._ensure_pages() is worker
    assert eng._anchor is anchor
