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


def test_web_bridge_resolves_all_source_kinds(monkeypatch):
    """桥接层对主源、chinatax 工具子域、wantcheck 工具解析出正确脚本与参数。"""
    seen = []
    monkeypatch.setattr(WB, "_run", lambda argv, cwd, timeout=None: (
        seen.append(argv) or (0, '{"status":"ok","rows":[]}', "")))
    for src, mode, args, tail in (
        ("flk", "search", ("增值税",), ["search", "增值税"]),
        ("qrefund", "query", ("--code", "0101210010"), ["query", "--code", "0101210010"]),
        ("wc_credit_a", "wantcheck", ("--region", "广东"),
         ["wantcheck", "credit_a", "--region", "广东"]),
    ):
        res = WB.fetch(src, mode, *args)
        assert res.source == ("chinatax" if src != "flk" else "flk")
        assert seen[-1][-len(tail):] == tail
    import pytest
    with pytest.raises(ValueError, match="未知源"):
        WB.fetch("nonexistent", "search")


def test_run_tool_treats_empty_confirmed_as_success(monkeypatch):
    """上游明确确认为空是合法成功（退出码 0），业务工具不得报错误。"""
    import json

    def fake_fetch(tool, mode, *args, out=None, timeout=120):
        Path(out).write_text(json.dumps({"status": "empty_confirmed", "rows": []}), encoding="utf-8")
        return WB.FetchResult(tool, mode, 0, {"status": "empty_confirmed"})

    monkeypatch.setattr(WB, "fetch", fake_fetch)
    out = S.run_tool("wc_tax_agent", {"keyword": "不存在的机构"})
    assert out["ok"] is True and out["status"] == "empty_confirmed"
    assert out["data"]["rows"] == []


def test_tool_panel_renders_structured_rows(monkeypatch):
    """统一信封的 rows 须在业务工具面板渲染为可读表格，而非只给原始回执。"""
    import json
    import fasthtml.common as fh
    from web.ui.blocks.tools import tool_result_panel

    rows = [{"事项名称": f"事项{i}", "预缴": True} for i in range(25)]
    def fake_fetch(tool, mode, *args, out=None, timeout=120):
        Path(out).write_text(json.dumps({"status": "ok", "rows": rows, "site_total": 25},
                                        ensure_ascii=False), encoding="utf-8")
        return WB.FetchResult(tool, mode, 0, {"status": "ok"})

    monkeypatch.setattr(WB, "fetch", fake_fetch)
    out = S.run_tool("wc_cit_filing", {"keyword": "事项"})
    html = str(fh.to_xml(tool_result_panel(out)))
    visible, _, _ = html.partition("原始回执")
    assert "事项0" in visible and "事项名称" in visible
    assert "共 25 条" in visible and "事项20" not in visible


def test_tool_route_renders_wantcheck_rows_end_to_end(monkeypatch):
    """从 /tool/<name> 路由到桥接层与结果面板的真实链路（仅替换进程边界）。"""
    import json
    from fakes import make_client

    payload = {"status": "ok", "rows": [{"事项名称": "小型微利企业减免企业所得税"}]}
    seen = {}

    def fake_run(argv, cwd, timeout=None):
        seen["argv"] = argv
        out = argv[argv.index("--out") + 1]
        Path(out).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return 0, json.dumps(payload, ensure_ascii=False), ""

    monkeypatch.setattr(WB, "_run", fake_run)
    resp = make_client().post("/tool/wc_cit_filing", data={"keyword": "小型微利"})
    assert resp.status_code == 200
    assert seen["argv"][-4:] == ["wantcheck", "cit_filing", "--keyword", "小型微利"]
    assert "小型微利企业减免企业所得税" in resp.text
    assert 'class="tool-table"' in resp.text
    assert resp.text.index("小型微利企业减免企业所得税") < resp.text.index("原始回执")
    assert "取数失败" not in resp.text
