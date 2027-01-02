#!/usr/bin/env python3
"""国家税务总局「我要查」八项服务源适配层契约测试（离线、零网络）。"""
from __future__ import annotations

import base64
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


wantcheck = _load("chinatax_wantcheck", "search_source/chinatax/wantcheck.py")
wantcheck_parse = _load("chinatax_wantcheck_parse", "search_source/chinatax/wantcheck_parse.py")
wantcheck_spec = _load("chinatax_wantcheck_spec", "search_source/chinatax/wantcheck_spec.py")
risk = _load("chinatax_risk_wantcheck", "search_source/chinatax/risk.py")
qinvoice = _load("chinatax_qinvoice_wantcheck", "search_source/chinatax/qinvoice.py")
qrefund = _load("chinatax_qrefund_wantcheck", "search_source/chinatax/qrefund.py")
fetch = _load("chinatax_fetch_wantcheck", "search_source/chinatax/fetch.py")
sys.modules["wantcheck"] = wantcheck

INDEX_HTML = """<html><body><ul class="menu-cards space30 wyc_list">
<li><a href="https://fgk.chinatax.gov.cn"><p>政策法规库</p></a></li>
<li><a href="https://inv-veri.chinatax.gov.cn/"><p>发票查验</p></a></li>
<li><a href="/chinatax/n810346/c102299/index.html"><p>纳税信用A级<br>纳税人名单</p></a></li>
<li><a href="/chinatax/c101249/n2020011502/index.html"><p>重大税收违法<br>案件查询</p></a></li>
<li><a href="https://12366.chinatax.gov.cn/sszyfw/bulletinBoard/main"><p>涉税专业服务<br>机构查询</p></a></li>
<li><a href="http://hd.chinatax.gov.cn/nszx2023/cktslcx2023.html"><p>出口退税率查询</p></a></li>
<li><a href="/chinatax/c102276/c5181990/5181990/files/e6a0323.pdf"><p>企业所得税申报<br>事项目录</p></a></li>
<li><a href="/chinatax//n810346/c102373/c5252158/5252158/files/9f9d973672da48c7b9d062ed3415906c.xlsx"><p>减免税政策<br>代码目录</p></a></li>
<!-- <li><a href="/gone"><p>已下线功能</p></a></li> -->
</ul></body></html>"""

PORTAL_HTML = """<html><body><ul class="nsrmdgbl_box_list">
<li><a target="_blank" href="http://beijing.chinatax.gov.cn/bjsat/office/jsp/ajqy/query.jsp">北京</a></li>
<li><a target="_blank" href="https://guangdong.chinatax.gov.cn/gdsw/InitCredit/InitCredit.shtml">广东</a></li>
<!-- <li><a href="/chinatax/c101249/c101638/index.html">新疆</a></li> -->
</ul></body></html>"""


def test_service_registry_covers_official_wantcheck_eight():
    rows = wantcheck_spec.service_list()
    assert [r["name"] for r in rows] == [
        "政策法规库", "发票查验", "纳税信用A级纳税人名单", "重大税收违法案件查询",
        "涉税专业服务机构查询", "出口退税率查询", "企业所得税申报事项目录", "减免税政策代码目录",
    ]
    assert all(r["authority_tier"] == "T1" and r["source"] == "chinatax" for r in rows)
    assert len(wantcheck_spec.SERVICE_KEYS) == 8


def test_parse_index_maps_all_eight_and_ignores_comments():
    rows = wantcheck_parse.parse_index(INDEX_HTML)
    assert len(rows) == 8 and all(r["matched"] for r in rows)
    by_key = {r["key"]: r for r in rows}
    assert by_key["credit_a"]["official_url"] == wantcheck_spec.PROVINCE_CREDIT_A
    assert by_key["major_violation"]["official_url"] == wantcheck_spec.PROVINCE_MAJOR_VIOLATION
    assert by_key["tax_agent"]["official_url"] == wantcheck_spec.TAX_AGENT_MAIN
    assert by_key["export_refund"]["official_url"] == "https://hd.chinatax.gov.cn/nszx2023/cktslcx2023.html"
    assert by_key["exemption_codes"]["official_url"] == wantcheck_spec.EXEMPTION_XLSX
    assert by_key["cit_filing"]["official_url"].endswith(".pdf")
    assert "已下线功能" not in "".join(r["official_url"] for r in rows)


def test_parse_province_portals_strips_commented_links():
    rows = wantcheck_parse.parse_province_portals(PORTAL_HTML, wantcheck_spec.PROVINCE_CREDIT_A, kind="credit_a")
    assert [r["region"] for r in rows] == ["北京", "广东"]
    assert rows[1]["url"] == "https://guangdong.chinatax.gov.cn/gdsw/InitCredit/InitCredit.shtml"
    assert all(r["authority_tier"] == "T1" and "独立" in r["note"] for r in rows)


def test_parse_tax_agent_rows_and_base64_keyword():
    payload = {"code": 1, "data": {"maxCount": 231001, "pageSet": [{
        "CODE": "abc123", "TITLE": "某税务师事务所有限公司", "UNITNAME": "张三",
        "CONTENT": "北京市海淀区", "SSLXMC": "TSC5", "FBSJ": "2026-12-11 17:33:52.0",
        "SSJG": "111000000", "TYPE": "01",
    }]}}
    rows = wantcheck_parse.parse_tax_agent_rows(payload)
    assert len(rows) == 1
    assert rows[0]["机构名称"] == "某税务师事务所有限公司"
    assert rows[0]["法定代表人"] == "张三"
    assert rows[0]["信用等级"] == "TSC5"
    assert rows[0]["url"].endswith("detail?bh=abc123")
    assert base64.b64decode(wantcheck._b64("税务师事务所")).decode("utf-8") == "税务师事务所"
    assert wantcheck_parse.parse_tax_agent_rows({"code": 0, "data": {"flag": False}}) == []


def test_parse_refund_rows_normalizes_rate_and_rebate():
    payload = {"content": [
        {"code": "0101210010", "name": "改良种用濒危野马", "unit": "千克／头",
         "rateCollection": "9", "vatRebateRate": "0.0", "specialtyGoods": "1"},
        {"code": "0101210090", "name": "免税品", "unit": "头", "vatRebateRate": "13.0"},
    ]}
    rows = wantcheck_parse.parse_refund_rows(payload)
    assert rows[0]["征税税率"] == "9" and rows[0]["增值税退税率"] == "0"
    assert rows[1]["征税税率"] == "免税" and rows[1]["增值税退税率"] == "13"


def test_parse_cit_pdf_coordinate_rows(monkeypatch):
    """用带坐标的视觉行夹具验证表头列定位、预缴/汇缴勾列与多行事项名。"""
    lines = [
        (100.0, [(90.0, "三、免税收入")]),
        (120.0, [(243.0, "表"), (258.0, "3"), (267.0, "免税收入优惠事项表")]),
        (140.0, [(66.6, "序号"), (226.4, "事项名称"), (408.4, "预缴"), (446.8, "汇缴"), (495.8, "备注")]),
        (160.0, [(74.5, "1"), (95.4, "取得国债利息收入免征企业所得税"), (413.6, "√"), (452.0, "√")]),
        (175.0, [(95.4, "符合条件的居民企业之间的股息"), (252.4, "红利等权益性投资收益免征企业"),
                 (480.0, "汇缴申报填")]),
        (182.5, [(74.5, "2"), (452.0, "√")]),
        (190.0, [(95.4, "所得税"), (481.3, "写"), (494.4, "A107011")]),
    ]
    monkeypatch.setattr(wantcheck_parse, "_pdf_runs", lambda data: [lines])
    rows = wantcheck_parse.parse_cit_pdf(b"%PDF-1.4 synthetic")
    assert len(rows) == 2
    assert rows[0]["事项名称"] == "取得国债利息收入免征企业所得税"
    assert rows[0]["预缴"] is True and rows[0]["汇缴"] is True
    assert rows[1]["事项名称"] == "符合条件的居民企业之间的股息红利等权益性投资收益免征企业所得税"
    assert rows[1]["预缴"] is False and rows[1]["汇缴"] is True
    assert rows[1]["备注"] == "汇缴申报填写A107011"


def test_fetch_service_dispatch_http_first(monkeypatch):
    calls = {}
    monkeypatch.setattr(wantcheck, "_http_get",
                        lambda url, **kw: INDEX_HTML if url == wantcheck_spec.INDEX else PORTAL_HTML)
    monkeypatch.setattr(wantcheck, "_http_post_json",
                        lambda url, data, referer: (calls.update(post=(url, data)) or {
                            "code": 1, "data": {"maxCount": 1, "pageSet": [{"CODE": "x", "TITLE": "某事务所"}]}}))
    assert wantcheck.fetch_index()["total"] == 8
    assert wantcheck.fetch_service("credit_a", region="广东")["rows"][0]["region"] == "广东"
    assert wantcheck.fetch_service("major_violation")["total"] == 2
    assert wantcheck.fetch_service("tax_agent", keyword="事务所")["rows"][0]["机构名称"] == "某事务所"
    assert calls["post"][1]["info"] == base64.b64encode("事务所".encode()).decode("ascii")
    assert wantcheck.fetch_service("invoice")["status"] == "needs_human"
    assert wantcheck.fetch_service("policy")["rows"][0]["url"] == wantcheck_spec.FGK


def test_tax_agent_region_code_prefixes_province_for_upstream(monkeypatch):
    """12366 公告栏省级筛选须用 1+8 位行政区划码（广东=144000000），否则假 0 命中。"""
    seen = []
    monkeypatch.setattr(wantcheck, "_http_get",
                        lambda url, **kw: 'province[\'44000000\'] = "广东省";')
    monkeypatch.setattr(wantcheck, "_http_post_json",
                        lambda url, data, referer: seen.append(data) or {"code": 1, "data": {"pageSet": []}})
    assert wantcheck.fetch_service("tax_agent", region="广东", keyword="事务所")["region_code"] == "144000000"
    assert seen[-1]["ssjg"] == "144000000"
    assert wantcheck.fetch_service("tax_agent", region_code="44000000")["region_code"] == "144000000"
    assert wantcheck.fetch_service("tax_agent", region_code="144030000")["region_code"] == "144030000"


def test_fetch_cli_wantcheck_actions(monkeypatch, capsys):
    stub = {"status": "ok", "rows": [], "provenance": {}}
    monkeypatch.setattr(wantcheck, "fetch_index", lambda: dict(stub, action="index"))
    monkeypatch.setattr(wantcheck, "fetch_service", lambda key, **kw: dict(stub, action=key, service=key))
    for argv in (
        ["fetch.py", "wantcheck", "list"],
        ["fetch.py", "wantcheck", "index"],
        ["fetch.py", "wantcheck", "policy"],
        ["fetch.py", "wantcheck", "invoice"],
        ["fetch.py", "wantcheck", "credit_a", "--region", "广东"],
        ["fetch.py", "wantcheck", "major_violation"],
        ["fetch.py", "wantcheck", "tax_agent", "--tab", "dishonest", "--keyword", "事务所"],
        ["fetch.py", "wantcheck", "export_refund", "--name", "野马"],
        ["fetch.py", "wantcheck", "cit_filing", "--keyword", "小型微利"],
        ["fetch.py", "wantcheck", "exemption_codes", "小微企业", "--status", "有效"],
        ["fetch.py", "wantcheck", "exemption_codes", "--keyword", "小微企业"],
    ):
        monkeypatch.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as exc:
            fetch.main()
        assert exc.value.code == 0, argv
        assert json.loads(capsys.readouterr().out.strip())["source"] == "chinatax", argv


def test_risk_selfcheck_portals_use_real_wantcheck_urls():
    by_key = {r["key"]: r["url"] for r in risk.portal_rows("self_check")}
    assert by_key["credit_a_query"] == wantcheck_spec.PROVINCE_CREDIT_A
    assert by_key["major_violation_query"] == wantcheck_spec.PROVINCE_MAJOR_VIOLATION
    assert by_key["tax_agent_query"] == wantcheck_spec.TAX_AGENT_MAIN


def test_qinvoice_verify_requires_human_captcha(monkeypatch):
    seen = {}
    monkeypatch.setattr(qinvoice.eng, "navigate", lambda url, wait_ms=0: seen.setdefault("url", url))
    monkeypatch.setattr(qinvoice.eng, "fill", lambda sel, val: seen.setdefault("filled", []).append(val) or True)
    monkeypatch.setattr(qinvoice.eng, "evaluate", lambda fn, *a: {
        "title": "发票查验", "url": qinvoice.URL, "inputs": [], "text": "",
        "tables": [], "captcha_image": "data:image/png;base64,AAAA"})
    data = qinvoice.verify(number="12345678", date="20261231", amount="100.00")
    assert data["status"] == "needs_human"
    assert data["captcha_image"].startswith("data:image/png;base64,")
    assert "12345678" in seen["filled"] and "20261231" in seen["filled"]
    assert "不代识别" in data["diagnosis"]


def test_qrefund_query_uses_wantcheck_http(monkeypatch):
    seen = {}
    monkeypatch.setattr(qrefund.wc, "fetch_export_refund",
                        lambda **kw: seen.update(kw) or {"status": "ok", "rows": [], "provenance": {}})
    monkeypatch.setattr(qrefund.qd, "emit", lambda *a, **kw: 0)
    monkeypatch.setattr(sys, "argv", ["qrefund.py", "query", "--code", "85171300", "--pages", "2"])
    with pytest.raises(SystemExit) as exc:
        qrefund.main()
    assert exc.value.code == 0 and seen["code"] == "85171300" and seen["pages"] == 2
    seen.clear()
    monkeypatch.setattr(sys, "argv", ["qrefund.py", "query", "--name", "智能手机"])
    with pytest.raises(SystemExit) as exc:
        qrefund.main()
    assert exc.value.code == 0 and seen["name"] == "智能手机" and seen["code"] == ""
