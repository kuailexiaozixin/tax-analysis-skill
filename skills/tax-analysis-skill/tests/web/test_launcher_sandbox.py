#!/usr/bin/env python3
"""启动器沙箱降级重启：只在该次启动被判出渲染阻断、且尚未降级时重跑一次。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from web import launcher as L  # noqa: E402

ENTRY = Path("main.py")


class FakeTee:
    def __init__(self):
        self.lines = []

    def write(self, line, *_a):
        self.lines.append(line)

    def close(self):
        pass


def test_relaunch_once_when_sandbox_blocked(monkeypatch):
    """判出阻断且未降级：带 TAX_WEBVIEW_NO_SANDBOX=1 重跑一次；已降级则不重跑。"""
    monkeypatch.delenv("TAX_WEBVIEW_NO_SANDBOX", raising=False)
    monkeypatch.setattr(L, "sandbox_blocked_cached", lambda: True)
    calls = []
    monkeypatch.setattr(L, "launch", lambda entry, tee, headless: (
        calls.append(dict(L.os.environ)), 0)[1])

    tee = FakeTee()
    assert L.relaunch_if_blocked(0, tee, ENTRY, headless=False) == 0
    assert len(calls) == 1
    assert calls[0]["TAX_WEBVIEW_NO_SANDBOX"] == "1"
    assert tee.lines and "重试一次" in tee.lines[0]


def test_no_relaunch_when_not_blocked(monkeypatch):
    """未判出阻断（或已降级/headless/首轮非 0）时都不重跑。"""
    monkeypatch.delenv("TAX_WEBVIEW_NO_SANDBOX", raising=False)
    calls = []
    monkeypatch.setattr(L, "launch", lambda *a: (calls.append(1), 0)[1])

    monkeypatch.setattr(L, "sandbox_blocked_cached", lambda: False)
    assert L.relaunch_if_blocked(0, FakeTee(), ENTRY, headless=False) == 0
    assert calls == []

    monkeypatch.setattr(L, "sandbox_blocked_cached", lambda: True)
    assert L.relaunch_if_blocked(1, FakeTee(), ENTRY, headless=False) == 1
    assert L.relaunch_if_blocked(0, FakeTee(), ENTRY, headless=True) == 0
    monkeypatch.setenv("TAX_WEBVIEW_NO_SANDBOX", "1")
    assert L.relaunch_if_blocked(0, FakeTee(), ENTRY, headless=False) == 0
    assert calls == [], "已降级/失败/headless 均不得重跑"