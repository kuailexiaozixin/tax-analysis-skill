#!/usr/bin/env python3
"""测试共用假引擎：统一记录 navigate/wait 调用，避免各测试重复定义桩。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from scripts.fetch.web_bridge import FetchResult

from starlette.testclient import TestClient


class FakeResp:
    """navigate 返回的假响应。"""
    status = 200


class FakePage:
    """记录 goto 参数的最小页对象。"""

    def __init__(self):
        self.goto_calls = []
        self.waits = []

    def goto(self, url, wait_until=None, timeout=None):
        self.goto_calls.append((url, wait_until, timeout))
        return FakeResp()

    def wait_for_timeout(self, ms):
        self.waits.append(ms)

    def is_closed(self):
        return False


class FakeEngine:
    """记录导航与等待调用的假引擎；evaluate 固定返回 ok（不触发冷却循环）。"""

    ShellNotReady = RuntimeError

    def __init__(self):
        self.navs = []   # (url, wait_ms, wait_until)
        self.waits = []  # wait(ms) 记录

    def navigate(self, url, wait_ms=1200, ok_status=False,
                 wait_until="domcontentloaded"):
        self.navs.append((url, wait_ms, wait_until))
        return 200

    def wait(self, ms):
        self.waits.append(ms)

    def evaluate(self, fn_js, *args):
        return {"status": "ok", "rows": []}


# ── Web 视图测试公共桩 ──
def make_client():
    from web.app import create_app
    return TestClient(create_app())


HX = {"HX-Request": "true"}


def _write_out(out, data):
    Path(out).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def fake_search_fetch(calls):
    def fake(src, mode, *args, out=None, timeout=120, **kw):
        calls.update(src=src, mode=mode, args=args, out=out, timeout=timeout)
        if src == "flk":
            rows = [{
                "title": "中华人民共和国增值税法", "doc_no": "主席令第四十一号",
                "date": "2024-12-25", "status": "valid", "department": "全国人大常委会",
                "snippet": "为了健全有利于高质量发展的增值税制度。",
                "url": "https://flk.npc.gov.cn/detail2.html?id=abc",
            }]
        else:
            rows = [{
                "title": "关于增值税若干事项的公告", "doc_no": "公告2026年第1号",
                "date": "2026-01-05", "status": "现行有效",
                "department": "国家税务总局", "snippet": "增值税征管事项。",
                "url": "https://www.chinatax.gov.cn/a.html",
            }]
        _write_out(out, {
            "status": "ok", "ok": True, "source": src, "fetched_at": "2026-12-23T10:30:00+08:00",
            "rows": rows, "authority_tier": "T1",
        })
        return FetchResult(src, mode, 0, {"status": "ok"})
    return fake



