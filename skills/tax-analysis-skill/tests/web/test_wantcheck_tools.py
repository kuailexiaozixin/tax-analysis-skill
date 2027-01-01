#!/usr/bin/env python3
"""Web「我要查」工具接入契约（TDD：先红后绿）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.fetch import web_bridge as WB
from web.config import catalog as C
from web.core import service as S


def test_wantcheck_tools_registered_with_whitelisted_fields():
    expected = {"wc_tax_agent", "wc_credit_a", "wc_major_violation",
                "wc_cit_filing", "wc_exemption_codes"}
    assert expected <= set(C.TOOLS)
    for key in expected:
        spec = C.TOOLS[key]
        assert spec["mode"] == "wantcheck" and spec["label"] == C.TOOL_LABELS[key]
        assert spec["fields"] and all(f["flag"].startswith("--") for f in spec["fields"])


def test_web_bridge_dispatches_wantcheck_action(monkeypatch):
    seen = {}
    monkeypatch.setattr(WB, "_run", lambda argv, cwd, timeout=None: (
        seen.update(argv=argv, cwd=cwd) or (0, '{"status":"ok","rows":[]}', "")))
    res = WB.fetch("wc_tax_agent", "wantcheck", "--keyword", "事务所", out="D:/tmp/x.json")
    assert res.exit_code == 0 and res.status == "ok"
    argv = seen["argv"]
    assert argv[argv.index("--out") + 1] == "D:/tmp/x.json"
    assert argv[-4:] == ["wantcheck", "tax_agent", "--keyword", "事务所"]
    assert argv[0].replace("\\", "/").endswith("search_source/chinatax/fetch.py")


def test_run_tool_validates_and_returns_wantcheck_result(monkeypatch):
    seen = {}
    monkeypatch.setattr(WB, "fetch", lambda tool, mode, *args, out=None, timeout=120: (
        seen.update(tool=tool, mode=mode, args=args) or
        WB.FetchResult(tool, mode, 0, {"status": "ok", "rows": [{"title": "某事务所"}]})))
    out = S.run_tool("wc_tax_agent", {"keyword": "事务所"})
    assert out["ok"] is True and out["label"] == C.TOOL_LABELS["wc_tax_agent"]
    assert seen["args"] == ("--keyword", "事务所")
    bad = S.run_tool("wc_tax_agent", {"keyword": "x" * 300})
    assert bad["status"] == "validation_error"
