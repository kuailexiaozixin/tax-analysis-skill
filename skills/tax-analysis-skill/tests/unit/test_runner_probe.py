#!/usr/bin/env python3
"""门禁运行态探活回归：/health 已随健康诊断移除，握手改为首页应用标记。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.quality import runner as qr  # noqa: E402


def test_home_ready_requires_app_marker(monkeypatch):
    seen = []

    def fake_get(path, timeout=20.0):
        seen.append((path, timeout))
        return '<div class="app" data-page="home">税法依据实时检索</div>'

    monkeypatch.setattr(qr, "_get", fake_get)
    assert qr._home_ready(timeout=5.0) is True
    assert seen == [("/", 5.0)]

    monkeypatch.setattr(qr, "_get", lambda path, timeout=20.0: '{"ok": false}')
    assert qr._home_ready() is False

    def boom(path, timeout=20.0):
        raise OSError("down")

    monkeypatch.setattr(qr, "_get", boom)
    try:
        qr._home_ready()
    except OSError:
        pass
    else:
        raise AssertionError("探活异常应向上抛出，由调用方统一捕获")
