#!/usr/bin/env python3
"""chinatax 税务风险与税收优惠专题工具契约测试（离线、零网络）。"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "search_source" / "chinatax"))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


risk = _load("chinatax_risk", "search_source/chinatax/risk.py")
incentive = _load("chinatax_incentive", "search_source/chinatax/incentive.py")
fetch = _load("chinatax_fetch", "search_source/chinatax/fetch.py")
# 与 fetch.py 内 `from risk import ...` / `from incentive import ...` 共享同一模块对象
sys.modules["risk"] = risk
sys.modules["incentive"] = incentive


def test_risk_portal_layers_and_official_urls():
    assert risk.LAYERS == ("case_watch", "crossborder", "prevention", "self_check", "third_party")
    rows = risk.portal_rows()
    assert len(rows) >= 18
    by_key = {r["key"]: r for r in rows}
    assert by_key["tax_case_bulletin"]["url"].endswith("/manuscriptList/c102025")
    assert by_key["compliance_topic"]["url"].endswith("/c103042/hgjy.html")
    assert by_key["compliance_class"]["url"].endswith("/c103098/list_zcjd_video.html")
    assert by_key["overseas_cases"]["url"].endswith("/c102448/ssalk.html")
    assert by_key["global_tax_news"]["url"].endswith("/c102515/qgsx.html")
    assert by_key["crossborder_qa"]["url"].endswith("/c102449/cjwtjd.html")
    assert by_key["etax_risk_todo"]["authority_tier"] == "T1"
    assert "不代登录" in by_key["etax_risk_todo"]["warning"]
    assert by_key["shui5_audit"]["authority_tier"] == "T3"
    assert {r["layer"] for r in risk.portal_rows("crossborder")} == {"crossborder"}
    assert all(r["layer_zh"] for r in rows)


def test_risk_extract_list_items_and_dispatch_errors():
    html = """<html><body>
      <a href="/chinatax/c102025/content_1001.html">纠治「开票经济」典型案例</a>
      <a href="/chinatax/c102025/content_1002.html">涉税中介虚开发票案</a>
      <a href="/chinatax/c102025/content_1001.html">纠治「开票经济」典型案例</a>
      <a href="/chinatax/c102025/index.html">栏目首页</a>
    </body></html>"""
    items = risk.extract_list_items("https://www.chinatax.gov.cn/chinatax/manuscriptList/c102025",
                                    html, limit=10, layer="case_watch")
    assert len(items) == 2
    assert items[0]["title"] == "纠治「开票经济」典型案例"
    assert items[0]["layer"] == "case_watch"
    assert items[0]["source"] == "chinatax"
    with pytest.raises(Exception) as exc:
        risk.fetch_risk("bogus")
    assert "未知风险工具动作" in str(exc.value)


def test_risk_selfcheck_wrapper(monkeypatch):
    monkeypatch.setattr(risk, "fetch_portals", lambda layer="": {
        "mode": "risk", "action": "portals", "layer": layer, "status": "ok",
        "rows": [], "total": 0, "returned": 0, "warnings": [], "errors": []})
    data = risk.fetch_risk("selfcheck")
    assert data["action"] == "selfcheck"
    assert "及时看、认真查、尽快改、如实报" in data["procedure"]
    assert any(w["code"] == "human_in_loop" for w in data["warnings"])


def test_incentive_portals_and_boundary():
    rows = incentive.portal_rows()
    assert len(rows) >= 10
    by_key = {r["key"]: r for r in rows}
    assert by_key["guide_library"]["url"] == "https://fgk.chinatax.gov.cn/zcfgk/c100022/publist_zczy.html"
    assert by_key["code_catalog"]["url"].endswith("/n810346/index.html")
    assert by_key["newlaw_2026"]["authority_tier"] == "T1"
    assert "不作为税收执法依据" in incentive.BOUNDARY_NOTES[0]
    assert any("36 个月" in n for n in incentive.BOUNDARY_NOTES)
    assert any(h["key"] == "announcement_10" for h in incentive.NEWLAW_2026_HINTS)
    assert {r["layer"] for r in incentive.portal_rows("newlaw")} == {"newlaw"}


def test_incentive_codes_reuses_preference(monkeypatch):
    monkeypatch.setattr("preference.fetch_preference",
                        lambda **kw: {"status": "ok", "rows": [{"代码": "010101"}], "provenance": {}})
    data = incentive.fetch_incentive("codes", keyword="增值税")
    assert data["mode"] == "incentive" and data["action"] == "codes"
    assert data["rows"][0]["代码"] == "010101"
    assert data["boundary_notes"] == incentive.BOUNDARY_NOTES
    with pytest.raises(Exception) as exc:
        incentive.fetch_incentive("bogus")
    assert "未知优惠工具动作" in str(exc.value)


def test_fetch_cli_registers_risk_and_incentive(monkeypatch, capsys):
    for argv in (
        ["fetch.py", "risk", "portals", "--layer", "case_watch"],
        ["fetch.py", "risk", "selfcheck"],
        ["fetch.py", "incentive", "portals", "--layer", "newlaw"],
        ["fetch.py", "incentive", "codes", "增值税", "--status", "有效"],
        ["fetch.py", "incentive", "qa"],
    ):
        monkeypatch.setattr(sys, "argv", argv)
        # 在动作分发前阻断真实网络调用
        monkeypatch.setattr(risk, "fetch_portals",
                            lambda layer="": {"mode": "risk", "action": "portals", "layer": layer,
                                              "status": "ok", "rows": [], "total": 0, "returned": 0,
                                              "warnings": [], "errors": []})
        monkeypatch.setattr(incentive, "fetch_portals",
                            lambda layer="": {"mode": "incentive", "action": "portals", "layer": layer,
                                              "status": "ok", "rows": [], "total": 0, "returned": 0,
                                              "warnings": [], "errors": []})
        monkeypatch.setattr(incentive, "fetch_codes",
                            lambda *a, **kw: {"status": "ok", "rows": [], "provenance": {}})
        with pytest.raises(SystemExit) as exc:
            fetch.main()
        assert exc.value.code == 0, argv
        out = capsys.readouterr().out.strip()
        assert json.loads(out)["source"] == "chinatax", argv
