#!/usr/bin/env python3
"""后台 WebView2 页窗口隐藏契约：new_page 弹窗必须立即隐藏。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch import _winhide as H


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_engine_hides_new_worker_window(monkeypatch):
    """_ensure_pages 创建 worker 页前后采集窗口差集并隐藏新增窗口。"""
    E = _load("engine_winhide", ROOT / "scripts" / "fetch" / "_engine.py")
    calls = []

    class _Page:
        def __init__(self, closed=False): self._closed = closed
        def evaluate(self, *a, **kw): return False
        def is_closed(self): return self._closed
        def close(self): self._closed = True

    class _Ctx:
        pages = [_Page()]
        def new_page(self):
            calls.append("new_page")
            return _Page()

    class _Browser:
        contexts = [_Ctx()]
        def is_connected(self): return True

    monkeypatch.setattr(E, "_connect", lambda: _Browser())
    monkeypatch.setattr(E, "_anchor", None)
    monkeypatch.setattr(E, "_worker", None)
    monkeypatch.setattr(E, "visible_hwnds", lambda: {1, 2})
    monkeypatch.setattr(E, "hide_new", lambda before: calls.append(("hide_new", before)))

    pg = E.page()
    assert pg is not E._anchor
    assert calls == ["new_page", ("hide_new", {1, 2})]


def test_hide_new_is_noop_on_non_windows(monkeypatch):
    monkeypatch.setattr(H.os, "name", "posix")
    assert H.visible_hwnds() == set()
    assert H.hide_new({1}) == 0
