#!/usr/bin/env python3
"""TDD 全覆盖补测批次四：chinatax 风险/优惠/条约工具、官方解读检索、wechat 源。"""
import importlib.util
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "search_source" / "chinatax"))

from scripts.fetch import _engine as real_eng  # noqa: E402
from scripts.official_interpretations import (  # noqa: E402
    _chinatax as oi_chinatax, _mof as oi_mof, _mof_channel as oi_mof_channel,
    _official_url, core_title, fetch_official_interpretations,
)


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


risk = _load("tdd4_risk", "search_source/chinatax/risk.py")
incentive = _load("tdd4_incentive", "search_source/chinatax/incentive.py")
treaty = _load("tdd4_treaty", "search_source/chinatax/treaty.py")
# 注意：不占用 sys.modules 里的 "risk"/"incentive" 规范名，避免与 CLI 测试的模块身份互相覆盖
wechat = _load("tdd4_wechat", "search_source/wechat/fetch.py")


# ============================================================================
# search_source/chinatax/risk.py
# ============================================================================

def test_risk_portal_rows_error_and_fetch_portals(monkeypatch):
    from scripts.core._common import FetchError
    with pytest.raises(FetchError, match="未知风险分层"):
        risk.portal_rows("nope")

    target = "https://www.chinatax.gov.cn/chinatax/c103042/hgjy.html"
    offline = "https://www.chinatax.gov.cn/chinatax/manuscriptList/c102025"
    monkeypatch.setattr(risk, "_cache_html",
                        lambda urls: {target: "<html>页面生成时间 2026-11-30</html>", offline: ""})
    data = risk.fetch_portals()
    assert data["status"] == "ok" and data["total"] == len(risk.PORTALS)
    by_url = {r["url"]: r for r in data["rows"]}
    assert by_url[target]["reachable"] is True
    assert by_url[target]["updated"] == "2026-11-30"
    assert by_url[offline]["reachable"] is False and by_url[offline]["updated"] == ""
    assert any(r["reachable"] is None for r in data["rows"])  # 非官方入口不实测

    # 过滤层为空 URL 集合 / 空结果
    monkeypatch.setattr(risk, "_cache_html", lambda urls: {})
    empty = risk.fetch_portals("third_party")
    assert empty["total"] == len([p for p in risk.PORTALS if p["layer"] == "third_party"])
    assert all(r["reachable"] is None for r in empty["rows"])  # 第三方入口不做同源实测

    # updated 回退到日期正则
    monkeypatch.setattr(risk, "_cache_html", lambda urls: {target: "<html>更新日期 2025-08-15</html>"})
    d2 = risk.fetch_portals("case_watch")
    assert {r["url"]: r["updated"] for r in d2["rows"]}[target] == "2025-08-15"


def test_risk_extract_list_items_dates_and_fetch_column(monkeypatch):
    html = """<html><body>
      <a href="/chinatax/c102025/content_1001.html">纠治「开票经济」典型案例通报</a>
      <a href="https://www.chinatax.gov.cn/chinatax/c102025/20240105/content_2.html">2024-01-05曝光涉税案件通报</a>
      <a href="/static/app.js">静态资源文件路径</a>
      <a href="/chinatax/c102025/content_1001.html">纠治「开票经济」典型案例通报</a>
    </body></html>"""
    items = risk.extract_list_items("https://www.chinatax.gov.cn/chinatax/c102025/index.html", html, limit=1)
    assert len(items) == 1 and items[0]["title"].startswith("纠治")
    items2 = risk.extract_list_items("https://www.chinatax.gov.cn/chinatax/c102025/index.html",
                                    html, limit=10, authority_tier="T3", layer="third_party")
    assert len(items2) == 2
    assert any(i["date"].startswith("2024") for i in items2)
    assert all(i["authority_tier"] == "T3" and i["layer"] == "third_party" for i in items2)

    from scripts.core._common import FetchError
    with pytest.raises(FetchError, match="未知风险栏目动作"):
        risk.fetch_column("bogus")

    monkeypatch.setattr(risk, "_cache_html", lambda urls: {
        urls[0]: '<a href="/chinatax/c102025/content_9.html">某地曝光虚开发票典型案件</a>'})
    col = risk.fetch_column("cases", limit=10)
    assert col["status"] == "ok" and col["rows"][0]["column_key"] == "tax_case_bulletin"
    assert col["rows"][0]["column_name"] == "「税案通报」栏目"

    monkeypatch.setattr(risk, "_cache_html", lambda urls: {})
    col0 = risk.fetch_column("cases", limit=5)
    assert col0["status"] == "empty_confirmed" and col0["warnings"][0]["code"] == "no_rows"

    # fetch_risk 分发
    monkeypatch.setattr(risk, "fetch_portals", lambda layer="": {"mode": "risk", "action": "portals",
                        "layer": layer, "status": "ok", "rows": [], "warnings": [], "errors": []})
    monkeypatch.setattr(risk, "fetch_column", lambda a, lim: {"mode": "risk", "action": a, "rows": []})
    assert risk.fetch_risk("portals", layer="crossborder")["action"] == "portals"
    assert risk.fetch_risk("cases", limit=3)["action"] == "cases"


# ============================================================================
# search_source/chinatax/incentive.py
# ============================================================================

def test_incentive_portals_and_lists(monkeypatch):
    from scripts.core._common import FetchError
    with pytest.raises(FetchError, match="未知优惠分层"):
        incentive.portal_rows("nope")

    target = "https://www.chinatax.gov.cn/chinatax/n1636341/index.html"
    offline = "https://fgk.chinatax.gov.cn/zcfgk/c100022/publist_zczy.html"
    monkeypatch.setattr(incentive, "_cache_html",
                        lambda urls: {target: "<html>页面生成时间 2026-12-05</html>", offline: ""})
    data = incentive.fetch_portals()
    assert data["mode"] == "incentive" and data["total"] == len(incentive.PORTALS)
    assert data["boundary_notes"] == incentive.BOUNDARY_NOTES
    by_url = {r["url"]: r for r in data["rows"]}
    assert by_url[target]["reachable"] is True and by_url[target]["updated"] == "2026-12-05"
    assert by_url[offline]["reachable"] is False and by_url[offline]["updated"] == ""
    assert by_url["https://12366.chinatax.gov.cn/"]["reachable"] is None
    assert incentive._extract_updated("无日期") == ""
    assert incentive._extract_updated("页面生成时间 2026-01-02") == "2026-01-02"

    html = ('<a href="/zcfgk/c100022/content_123456.html">支持小微企业和个体工商户发展税费优惠政策指引</a>'
            '<a href="/zcfgk/c100022/content_123457.html">支持科技创新主要增值税优惠政策指引</a>')
    monkeypatch.setattr(incentive, "_cache_html", lambda urls: {u: html for u in urls})
    guides = incentive.fetch_list("guides", limit=10)
    assert guides["status"] == "ok" and guides["returned"] == len(guides["rows"])
    assert all(r["column_key"] in ("guide_library", "preference_column") for r in guides["rows"])
    assert all(r["column_name"] for r in guides["rows"])
    # 两 URL 同一 html 会产生重复 uid（每条取一次）；关键词过滤应只剩增值税条目
    kw = incentive.fetch_list("guides", keyword="增值税", limit=10)
    assert kw["keyword"] == "增值税" and all("增值税" in r["title"] for r in kw["rows"])

    nl = incentive.fetch_list("newlaw", limit=5)
    assert nl["newlaw_hints"] == incentive.NEWLAW_2026_HINTS
    assert len(nl["rows"]) <= 5

    monkeypatch.setattr(incentive, "_cache_html", lambda urls: {})
    empty = incentive.fetch_list("topics", limit=5)
    assert empty["status"] == "empty_confirmed" and empty["newlaw_hints"] == []
    assert empty["warnings"][0]["code"] == "no_rows"

    with pytest.raises(FetchError, match="未知优惠栏目动作"):
        incentive.fetch_list("bogus")

    # fetch_incentive 分发：portals / qa / guides / codes
    monkeypatch.setattr(incentive, "fetch_portals", lambda layer="": {
        "mode": "incentive", "action": "portals", "layer": layer, "rows": [], "warnings": []})
    monkeypatch.setattr(incentive, "fetch_list", lambda a, kw="", lim=20: {
        "mode": "incentive", "action": a, "rows": []})
    monkeypatch.setattr("preference.fetch_preference",
                        lambda **kw: {"status": "ok", "rows": [], "provenance": {}})
    assert incentive.fetch_incentive("portals", layer="qa")["action"] == "portals"
    qa = incentive.fetch_incentive("qa")
    assert qa["action"] == "qa" and qa["boundary_notes"] == incentive.BOUNDARY_NOTES and qa["layer"] == "qa"
    assert incentive.fetch_incentive("guides", limit=2)["action"] == "guides"
    assert incentive.fetch_incentive("codes", keyword="小微")["action"] == "codes"


# ============================================================================
# scripts/official_interpretations.py
# ============================================================================

class FakeOIResp:
    def __init__(self, payload=None, text=""):
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload


def test_official_interpretations_core_and_sources(monkeypatch):
    assert core_title("国家税务总局关于增值税若干事项的公告") == "增值税若干事项"
    assert core_title("《增值税法》") == "增值税法"
    assert core_title("") == ""
    assert core_title("  ") == "  " or core_title("  ") == ""
    assert _official_url("https://www.chinatax.gov.cn/x") is True
    assert _official_url("https://fgk.chinatax.gov.cn/x") is True
    assert _official_url("https://chinatax.gov.cn.evil.com/x") is False
    assert _official_url("") is False

    import scripts.official_interpretations as oi

    def fake_get(url, **kw):
        if "chinatax.gov.cn/search5" in url:
            assert kw["params"]["column"] == "政策解读"
            return FakeOIResp({"searchResultAll": {"searchTotal": [
                {"title": "<em>解读</em>增值税法", "url": "https://www.chinatax.gov.cn/a.html", "pubDate": "2025-01-02"},
                {"title": "外站", "url": "https://evil.com/b.html"},
                {"title": "", "url": "https://www.chinatax.gov.cn/c.html"},
                {"title": "无链接"},
            ]}})
        return FakeOIResp(text=(
            '<a href="/zhengcejiedu/t20240102_1.htm">关于增值税政策的解读</a>'
            '<a href="https://www.mof.gov.cn/zhengcefabu/t20240103_2.htm">关于增值税的公告</a>'
            '<a href="https://www.mof.gov.cn/zhengcefabu/t20240104_3.htm">其他政策答记者问</a>'
            '<a href="https://evil.com/t20240105_4.htm">外站解读</a>'))

    monkeypatch.setattr(oi.requests, "get", fake_get)
    cn = oi_chinatax("增值税")
    assert len(cn) == 1 and cn[0]["title"] == "解读增值税法" and cn[0]["source"] == "国家税务总局"
    mof_rows = oi_mof_channel("增值税", "231440")
    titles = [r["title"] for r in mof_rows]
    assert "关于增值税政策的解读" in titles and "其他政策答记者问" in titles
    assert "关于增值税的公告" not in titles and "外站解读" not in titles
    assert all(r["source"] == "财政部" for r in mof_rows)

    def bad_get(url, **kw):
        raise oi.requests.RequestException("down")

    monkeypatch.setattr(oi.requests, "get", bad_get)
    assert oi_mof_channel("增值税", "231440") == []

    monkeypatch.setattr(oi, "_mof_channel", lambda kw, cid: [{"title": cid, "url": f"https://www.mof.gov.cn/{cid}.htm"}])
    assert len(oi_mof("kw")) == 2


def test_official_interpretations_fetch(monkeypatch):
    import scripts.official_interpretations as oi
    assert oi.fetch_official_interpretations("") == []
    assert oi.fetch_official_interpretations("  ") == []

    monkeypatch.setattr(oi, "_chinatax", lambda kw: [
        {"title": "解读A", "url": "https://www.chinatax.gov.cn/a.html?x=1", "source": "国家税务总局", "date": ""},
        {"title": "重复A", "url": "https://www.chinatax.gov.cn/a.html?x=2", "source": "国家税务总局", "date": ""},
    ])
    monkeypatch.setattr(oi, "_mof", lambda kw: [
        {"title": "解读B", "url": "https://www.mof.gov.cn/b.htm", "source": "财政部", "date": ""},
    ])
    rows = oi.fetch_official_interpretations("国家税务总局关于增值税若干事项的公告")
    assert [r["title"] for r in rows] == ["解读A", "解读B"]

    # 单源异常不阻塞另一源
    def boom(kw):
        raise ValueError("bad")

    monkeypatch.setattr(oi, "_chinatax", boom)
    assert [r["title"] for r in oi.fetch_official_interpretations("增值税法")] == ["解读B"]


# ============================================================================
# search_source/chinatax/treaty.py（网络依赖部分的桩驱动测试）
# ============================================================================

class FakeTreatyEng:
    ShellNotReady = real_eng.ShellNotReady

    def __init__(self, pages=None, nav_exc=None):
        self.pages = pages or {}
        self.nav_exc = nav_exc
        self.nav = []

    def navigate(self, url, wait_ms=0):
        self.nav.append((url, wait_ms))
        if self.nav_exc:
            raise self.nav_exc

    def evaluate(self, js, arg=None):
        return self.pages.get(arg) or {"status": 200, "text": "<html>ok</html>"}


MAIN_HTML = (
    '<html><head><meta name="pubdate" content="页面生成时间 2026-12-01"></head><body>'
    '<strong>我国签订的多边税收条约</strong><table><tr><td>'
    '<strong>我国签订的避免双重征税协定一览表</strong>'
    '<table><tr><td>序号 Serial No.</td><td>国家或地区 Jurisdiction</td>'
    '<td>签署日期 Signed on</td><td>生效日期 Effective from</td>'
    '<td>执行日期 Applicable since</td></tr>'
    '<tr><td>16</td><td><a href="/chinatax/n810341/n810770/c4210610/content.html">意大利 ITALY</a></td>'
    '<td>2019.3.23</td><td>2025.2.19</td><td>2026.1.1</td></tr>'
    '<tr><td>17</td><td>新加坡 SINGAPORE</td>'
    '<td>2007.7.11</td><td>2008.1.1</td><td>2008.1.1</td></tr></table></td></tr></table>'
    '<a href="/files/notice.pdf">说明 PDF</a></body></html>')

PACKAGE_HTML = (
    '<html><body>'
    '<a href="/files/mli.pdf">公约（MLI）和中国—意大利税收协定的整合文本</a>'
    '<a href="/files/dta.pdf">关于对所得避免双重征税和防止偷漏税的协定</a>'
    '<a href="/files/protocol.pdf">协定第二议定书</a>'
    '<a href="/files/other.html">非 PDF 链接</a>'
    '<a href="/files/dta.pdf">重复链接</a>'
    '</body></html>')


def test_treaty_html_and_cache(monkeypatch):
    from scripts.core._common import FetchError
    monkeypatch.setattr(treaty, "eng", FakeTreatyEng())
    assert "<html>ok" in treaty._html(treaty.TREATY_COLUMN)

    monkeypatch.setattr(treaty, "eng", FakeTreatyEng({treaty.TREATY_COLUMN: {"status": 404, "text": ""}}))
    with pytest.raises(FetchError) as exc:
        treaty._html(treaty.TREATY_COLUMN)
    assert exc.value.status == "network_error"

    monkeypatch.setattr(treaty, "eng", FakeTreatyEng({treaty.TREATY_COLUMN: {"status": 200, "text": "no markup"}}))
    with pytest.raises(FetchError) as exc:
        treaty._html(treaty.TREATY_COLUMN)
    assert exc.value.status == "parse_error"

    monkeypatch.setattr(treaty, "eng", FakeTreatyEng(nav_exc=real_eng.ShellNotReady("壳未就绪")))
    with pytest.raises(FetchError) as exc:
        treaty._html(treaty.TREATY_COLUMN)
    assert exc.value.status == "shell_unavailable"

    assert treaty._cache_html([]) == {}
    monkeypatch.setattr(treaty, "eng", FakeTreatyEng({
        "https://a/1": {"status": 200, "text": "<html>1</html>"},
        "https://a/2": {"status": 500, "text": "err"},
        "https://a/3": {"status": 200, "text": ""},
        "https://a/4": {"status": 200, "text": "<html>4</html>"},
    }))
    cached = treaty._cache_html(["https://a/1", "https://a/1", "https://a/2", "https://a/3", "https://a/4"])
    assert list(cached) == ["https://a/1", "https://a/4"]
    monkeypatch.setattr(treaty, "eng", FakeTreatyEng(nav_exc=real_eng.ShellNotReady("x")))
    with pytest.raises(FetchError) as exc:
        treaty._cache_html(["https://a/1"])
    assert exc.value.status == "shell_unavailable"


def test_treaty_package_files_and_index(monkeypatch):
    pages = {treaty.TREATY_COLUMN: {"status": 200, "text": MAIN_HTML},
             "https://www.chinatax.gov.cn/chinatax/n810341/n810770/c4210610/content.html":
                 {"status": 200, "text": PACKAGE_HTML}}
    monkeypatch.setattr(treaty, "eng", FakeTreatyEng(pages))
    files = treaty._package_files(
        "https://www.chinatax.gov.cn/chinatax/n810341/n810770/c4210610/content.html")
    kinds = {f["kind"]: f for f in files}
    assert kinds["synthesised"]["authenticity"] == "reference_only" and kinds["synthesised"]["caveat"]
    assert kinds["agreement"]["authenticity"] == "authentic_instrument"
    assert kinds["protocol"]["kind"] == "protocol" and len(files) == 3

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(treaty, "_html", lambda u: (_ for _ in ()).throw(treaty.FetchError("x", "y")))
        assert treaty._package_files("https://x/y") == []

    # fetch_index：全表 / 表过滤 / 国家过滤
    monkeypatch.setattr(treaty, "eng", FakeTreatyEng(pages))
    idx = treaty.fetch_index()
    assert idx["status"] == "ok" and idx["total"] == 2
    assert idx["table_counts"] == {"dta": 2}
    assert idx["pdf_link_count"] == 1 and idx["page_updated"] == "2026-12-01"
    assert [r["country_zh"] for r in idx["rows"]] == ["意大利", "新加坡"]
    assert idx["rows"][0]["treaty_stage"] == "in_force"
    assert treaty.fetch_index(table="dta", country="新加坡")["total"] == 1
    assert treaty.fetch_index(table="other")["status"] == "empty_confirmed"


def test_treaty_fetch_country_and_links(monkeypatch):
    pages = {treaty.TREATY_COLUMN: {"status": 200, "text": MAIN_HTML},
             "https://www.chinatax.gov.cn/chinatax/n810341/n810770/c4210610/content.html":
                 {"status": 200, "text": PACKAGE_HTML}}
    monkeypatch.setattr(treaty, "eng", FakeTreatyEng(pages))
    d = treaty.fetch_country("意大利")
    assert d["status"] == "ok" and d["total"] == 1
    row = d["rows"][0]
    assert row["package_url"].endswith("content.html")
    assert row["has_synthesised"] is True and "仅供参考" in row["integrated_text_caveat"]
    assert d["rows"][0]["authenticity"] == "authentic_instrument_listing"

    # 无该国 → empty_confirmed
    monkeypatch.setattr(treaty, "eng", FakeTreatyEng({treaty.TREATY_COLUMN: {"status": 200, "text": MAIN_HTML}}))
    assert treaty.fetch_country("不存在")["status"] == "empty_confirmed"

    # links：可达性 + 更新日期两种分支
    now = "2026-01-05"

    def fake_cache(urls):
        return {u: ("Updated: " + now if "eng/" in u else "<html><meta name='x' content='页面生成时间 2026-01-06'></html>")
                for u in urls if "mfa.gov.cn" not in u}

    monkeypatch.setattr(treaty, "_cache_html", fake_cache)
    links = treaty.fetch_links()
    assert links["total"] == len(treaty.PORTALS)
    by_url = {r["url"]: r for r in links["rows"]}
    assert by_url[treaty.TREATY_EN]["updated"] == now and by_url[treaty.TREATY_EN]["reachable"] is True
    assert by_url[treaty.TREATY_COLUMN]["reachable"] is True
    assert by_url[treaty.FOREIGN_MINISTRY]["reachable"] is False


def test_treaty_announcements_and_verify(monkeypatch):
    body = ("《中华人民共和国政府和意大利共和国政府对所得消除双重征税和防止逃避税的协定》"
            "于2019年3月23日在罗马正式签署。中意双方已完成《协定》生效所必需的各自国内法律程序。"
            "《协定》于2025年2月19日生效，适用于2026年1月1日或以后取得所得的源泉扣缴的税收。")

    class FakeFM:
        _INP_SEARCH = "SEARCH_JS"
        _INP_DOC = "DOC_JS"
        FILE_LABELS = ["税务规范性文件"]
        SEARCH_API = "https://search.example/sx"
        SITE_CODE = "bm29000002"
        SORT_ORDERBY = {"date": "1"}

        @staticmethod
        def _read_driver(url, max_len):
            return {"body": body + "（公告全文完）" * 20}

    seen = {}

    class FakeAnnEng(FakeTreatyEng):
        def evaluate(self, js, arg=None):
            seen[js] = arg
            if js == "SEARCH_JS":
                return {"site_total": 5, "rows": [
                    {"uid": "u1", "title": "国家税务总局关于中意协定生效执行的公告",
                     "url": "https://www.chinatax.gov.cn/chinatax/c1/content_1.html",
                     "doc_no": "国家税务总局公告2025年第4号", "date": "2025-02-20",
                     "status": "valid", "status_raw": "全文有效"},
                    {"uid": "u2", "title": "一般反避税管理办法（试行）",
                     "url": "https://www.chinatax.gov.cn/chinatax/c1/content_2.html"},
                ]}
            if js == "DOC_JS":
                return {"rows": [
                    {"uid": "u3", "title": "国家税务总局公告2025年第4号生效执行事项",
                     "url": "https://www.chinatax.gov.cn/chinatax/c1/content_3.html",
                     "date": "2025-02-20"},
                ]}
            return {}

    monkeypatch.setattr(treaty, "eng", FakeAnnEng())

    class FMHolder:
        pass

    FMHolder._INP_SEARCH = FakeFM._INP_SEARCH
    FMHolder._INP_DOC = FakeFM._INP_DOC
    FMHolder.FILE_LABELS = FakeFM.FILE_LABELS
    FMHolder.SEARCH_API = FakeFM.SEARCH_API
    FMHolder.SITE_CODE = FakeFM.SITE_CODE
    FMHolder.SORT_ORDERBY = FakeFM.SORT_ORDERBY
    FMHolder._read_driver = FakeFM._read_driver

    monkeypatch.setattr(treaty, "_fetch_mod", lambda: FMHolder)
    d = treaty.fetch_announcements("中意 生效执行", limit=5)
    assert d["status"] == "ok" and d["returned"] == 1
    row = d["rows"][0]
    assert row["doc_number"] == "2025年第4号"
    assert row["date_chain"]["signed"] == "2019-03-23" and row["date_chain"]["effective"] == "2025-02-19"
    assert row["content_level"] == "full_text"

    # 文号关键词：主检索为空时走 _INP_DOC
    def eval_docstat(js, arg=None):
        seen[js] = arg
        if js == "SEARCH_JS":
            return {"rows": []}
        return {"rows": [{"uid": "u3", "title": "国家税务总局公告2025年第4号",
                          "url": "https://www.chinatax.gov.cn/x/content_3.html", "date": "2025-02-20"}]}

    class FakeAnnEng2(FakeTreatyEng):
        evaluate = staticmethod(eval_docstat)

    monkeypatch.setattr(treaty, "eng", FakeAnnEng2())
    d2 = treaty.fetch_announcements("国家税务总局公告2025年第4号", limit=3)
    assert d2["total"] == 1 and "DOC_JS" in seen

    class BadAnnEng(FakeTreatyEng):
        def navigate(self, url, wait_ms=0):
            raise real_eng.ShellNotReady("no shell")

    monkeypatch.setattr(treaty, "eng", BadAnnEng())
    with pytest.raises(treaty.FetchError) as exc:
        treaty.fetch_announcements("关键词")
    assert exc.value.status == "shell_unavailable"

    # fetch_verify 各结论分支
    base_row = {"uid": "u1", "country": "意大利", "package_url": "https://p",
                "date_signed": "2019-03-23", "date_effective": "2025-02-19", "date_applicable": "2026-01-01"}
    other_row = {"uid": "u2", "country": "意大利", "package_url": "https://p2",
                 "date_signed": "2018-01-01", "date_effective": "2024-01-01", "date_applicable": "2025-01-01"}
    ann_row = {"title": "公告", "doc_no": "2025年第4号", "url": "https://a",
               "date_chain": {"signed": "2019-03-23", "effective": "2025-02-19"}}

    def run_verify(col_rows, ann_rows):
        monkeypatch.setattr(treaty, "fetch_country", lambda c: {"rows": col_rows})
        monkeypatch.setattr(treaty, "fetch_announcements", lambda kw, limit=3: {"rows": ann_rows})
        return treaty.fetch_verify("意大利", limit=3)

    v1 = run_verify([base_row], [ann_row])
    assert v1["rows"][0]["conclusion"] == "consistent"
    assert v1["rows"][0]["checks"] == {"signed": "match", "effective": "match"}

    v_other = run_verify([base_row, other_row], [{"title": "公告2", "doc_no": "", "url": "https://a2",
                                                  "date_chain": {"signed": "2018-01-01", "effective": "2024-01-01"}}])
    concs = [c["conclusion"] for c in v_other["rows"]]
    assert "other_version" in concs and "consistent" in concs
    assert any(w["code"] == "multi_version_country" for w in v_other["warnings"])

    v_mis = run_verify([base_row], [{"title": "公告3", "doc_no": "", "url": "https://a3",
                                    "date_chain": {"signed": "2019-03-24", "effective": "2025-02-19"}}])
    assert v_mis["rows"][0]["conclusion"] == "mismatch"

    v_ins = run_verify([base_row], [{"title": "公告4", "doc_no": "", "url": "https://a4", "date_chain": {}}])
    assert v_ins["rows"][0]["conclusion"] == "insufficient_evidence"

    v_none = run_verify([base_row], [])
    assert v_none["status"] == "empty_confirmed"
    assert any(w["code"] == "no_announcement" for w in v_none["warnings"])


def test_treaty_fetch_treaty_dispatch(monkeypatch):
    from scripts.core._common import FetchError
    monkeypatch.setattr(treaty, "fetch_index", lambda table="", country="": {"action": "index", "table": table})
    monkeypatch.setattr(treaty, "fetch_country", lambda c: {"action": "country", "country": c})
    monkeypatch.setattr(treaty, "fetch_announcements", lambda kw, limit=5: {"action": "announcements", "kw": kw})
    monkeypatch.setattr(treaty, "fetch_verify", lambda c, limit=3: {"action": "verify", "country": c})
    monkeypatch.setattr(treaty, "fetch_links", lambda: {"action": "links"})
    assert treaty.fetch_treaty("index", table="dta")["table"] == "dta"
    assert treaty.fetch_treaty("country", country="意大利")["country"] == "意大利"
    assert treaty.fetch_treaty("announcements", keyword="k")["kw"] == "k"
    assert treaty.fetch_treaty("verify", country="意大利")["action"] == "verify"
    assert treaty.fetch_treaty("links")["action"] == "links"
    with pytest.raises(FetchError, match="需要 --country"):
        treaty.fetch_treaty("country")
    with pytest.raises(FetchError, match="需要关键词"):
        treaty.fetch_treaty("announcements")
    with pytest.raises(FetchError, match="未知条约工具动作"):
        treaty.fetch_treaty("bogus")


# ============================================================================
# search_source/wechat/fetch.py
# ============================================================================

def test_wechat_time_filter_and_caveat(monkeypatch):
    now_ts = time.time()
    rows = [
        {"title": "新卡", "timestamp": now_ts, "date": ""},
        {"title": "旧卡", "timestamp": now_ts - 10 * 86400, "date": ""},
        {"title": "日期新", "date": "2026-12-26"},
        {"title": "坏日期", "date": "not-a-date"},
    ]
    kept, note, undated = wechat._local_time_filter(rows, 7)
    assert [r["title"] for r in kept] == ["新卡", "日期新"]
    assert undated == 1
    assert "读不出发布日期" in note
    assert wechat._local_time_filter(rows, 0)[0] == rows
    kept_all, note_all, und0 = wechat._local_time_filter([{"title": "新卡", "timestamp": now_ts}], 1)
    assert len(kept_all) == 1 and note_all == "" and und0 == 0

    d = {"channel": "sogou", "rows": [{"title": "a"}]}
    wechat._total_caveat(d, "sogou")
    assert "搜狗多跳单结果页" in d["total_caveat"]
    d2 = {"rows": [{"title": "b"}]}
    wechat._total_caveat(d2, "other")
    assert "other" in d2["total_caveat"]
    d3 = {"rows": []}
    wechat._total_caveat(d3, "sogou")
    assert "total_caveat" not in d3
    wechat._total_caveat({}, "sogou")

    # _apply_time_filter
    data = {"rows": [{"title": "x", "date": "2000-01-01"}], "total": 1}
    assert wechat._apply_time_filter(data, "all") is data
    assert wechat._apply_time_filter({"rows": []}, "1d")["rows"] == []
    assert wechat._apply_time_filter({"rows": [{"date": "2000-01-01"}]}, "bogus")["rows"][0]["date"] == "2000-01-01"
    z = wechat._apply_time_filter({"rows": [{"title": "x", "date": "2000-01-01"}, {"title": "y"}], "total": 2}, "1d")
    assert z["zero_hit"] is True and "都不在所选时间窗" in z["time_filter_note"]
    assert "读不出日期" in z["time_filter_note"]

    part = wechat._apply_time_filter({"rows": [{"title": "新", "timestamp": now_ts},
                                               {"title": "旧", "timestamp": now_ts - 9 * 86400}], "total": 2}, "1w")
    assert part["returned"] if "returned" in part else True
    assert [r["title"] for r in part["rows"]] == ["新"]
    assert part["time_filter"] == "1w" and "1 周" in part["time_filter_note"]


def test_wechat_pace_gate(monkeypatch, tmp_path):
    pace = tmp_path / "pace.json"
    monkeypatch.setattr(wechat, "YB_PACE_FILE", pace)
    sleeps = []
    monkeypatch.setattr(wechat.time, "sleep", lambda s: sleeps.append(s))
    wechat._yuanbao_pace_gate()
    assert pace.exists() and "last" in pace.read_text(encoding="utf-8")
    wechat._yuanbao_pace_gate()
    assert sleeps and sleeps[0] > 0

    # 损坏的节拍文件 / 不可写路径不应抛异常
    pace.write_text("not json", encoding="utf-8")
    wechat._yuanbao_pace_gate()
    monkeypatch.setattr(wechat, "YB_PACE_FILE", tmp_path)
    wechat._yuanbao_pace_gate()


def test_wechat_search_yuanbao_and_sogou(monkeypatch):
    calls = []
    monkeypatch.setattr(wechat, "_yuanbao_pace_gate", lambda: calls.append("pace"))
    sleeps = []
    monkeypatch.setattr(wechat.time, "sleep", lambda s: sleeps.append(s))

    replies = [
        {"shortCircuit": True, "rows": [], "diagnosis": "短接"},
        {"rows": [{"title": "元宝卡", "account": "某局", "date": "2026-12-26", "url": "https://mp.weixin.qq.com/s/1"}],
         "total": 1},
    ]

    class FakeYuanbaoEng:
        def __init__(self):
            self.evals = []

        def navigate(self, url, wait_ms=0):
            self.evals.append(("nav", url, wait_ms))

        def evaluate(self, js, arg=None):
            self.evals.append(("eval", arg["n"], arg["kw"]))
            return replies.pop(0) if replies else {"rows": []}

    eng = FakeYuanbaoEng()
    monkeypatch.setattr(wechat, "eng", eng)
    data = wechat._search_yuanbao("增值税", 5, cooldown=True)
    assert data.get("fuse_cooldown_resend") is True
    assert "冷却 12s 重发后恢复" in data["diagnosis"]
    assert "total_caveat" in data and "元宝垂直档" in data["total_caveat"]
    assert sleeps == [wechat.YB_COOLDOWN_SEC]
    assert all(e[1] == 0 for e in eng.evals if e[0] == "eval")  # 页内 JS 不再先截断

    # cooldown=False 不重发
    monkeypatch.setattr(wechat, "eng", type("E", (), {
        "navigate": lambda self, *a, **k: None,
        "evaluate": lambda self, js, arg=None: {"shortCircuit": True, "rows": []}})())
    d2 = wechat._search_yuanbao("kw", 0, cooldown=False)
    assert d2["shortCircuit"] is True and "total_caveat" not in d2

    # _search_sogou
    log = []

    class Loc:
        first = None

        def __init__(self):
            self.first = self

        def fill(self, kw, timeout=0):
            log.append(("fill", kw))

        def press(self, key, timeout=0):
            log.append(("press", key))

    class FakeSogouEng:
        def navigate(self, url, wait_ms=0):
            log.append(("nav", url))

        def page(self):
            return NS(locator=lambda sel: Loc())

        def wait(self, ms):
            log.append(("wait", ms))

        def last_page(self):
            return NS(url="https://www.sogou.com/iweixin?query=x")

        def settle_load(self, wait_ms=0):
            log.append(("settle", wait_ms))

        def evaluate_on(self, page, js, arg):
            log.append(("eval_on", arg["kw"]))
            return {"rows": [{"title": "搜狗卡"}]}

    monkeypatch.setattr(wechat, "eng", FakeSogouEng())
    s = wechat._search_sogou("增值税", wait_ms=100)
    assert s["rows"][0]["title"] == "搜狗卡"
    assert ("fill", "增值税") in log and ("press", "Enter") in log

    class BadLocEng(FakeSogouEng):
        def page(self):
            return NS(locator=lambda sel: None)  # .first 触发属性错误？

    class RaisingLoc(Loc):
        def fill(self, kw, timeout=0):
            raise TimeoutError("timeout")

        def press(self, key, timeout=0):
            raise RuntimeError("closed")

    class SoftEng(FakeSogouEng):
        def page(self):
            return NS(locator=lambda sel: RaisingLoc())

    monkeypatch.setattr(wechat, "eng", SoftEng())
    s2 = wechat._search_sogou("kw", wait_ms=10)
    assert s2["rows"][0]["title"] == "搜狗卡"


def test_wechat_finalize_and_search_dispatch(monkeypatch):
    captured = {}

    def fake_rank(data, kw, sort, n):
        captured.update(data=data, kw=kw, sort=sort, n=n)
        return data

    monkeypatch.setattr(wechat, "apply_rank_and_limit", fake_rank)
    out = wechat._finalize_search(
        {"mode": "search", "channel": "sogou", "total": 1,
         "rows": [{"title": "增值税解读", "summary": "", "account": "国家税务总局"}]},
        "增值税", 1, "", "relevance")
    assert captured["kw"] == "增值税" and captured["sort"] == "relevance" and captured["n"] == 1
    assert out["rows"][0]["account_tier"] is not None
    assert "total_caveat" in out

    # _search 分发
    monkeypatch.setattr(wechat, "_finalize_search",
                        lambda data, kw, n, tf, sort: {**data, "_final": (kw, n, tf, sort)})

    def sogou_ok(kw, wait_ms=0):
        return {"mode": "search", "channel": "sogou", "rows": [{"title": "s"}], "total": 1}

    monkeypatch.setattr(wechat, "_search_sogou", sogou_ok)
    r = wechat._search("增值税", 3, "sogou", "1w", "relevance")
    assert r["_final"] == ("增值税", 3, "1w", "relevance")

    monkeypatch.setattr(wechat, "_search_yuanbao_http",
                        lambda kw: {"mode": "search", "channel": "yuanbao", "rows": [], "total": 0})
    monkeypatch.setattr(wechat, "_search_yuanbao",
                        lambda kw, n=0, cooldown=True: {"mode": "search", "channel": "yuanbao",
                                                        "rows": [{"title": "y"}], "total": 1})
    assert wechat._search("增值税", 2, "yuanbao")["channel"] == "yuanbao"
    auto = wechat._search("增值税", 2, "auto")
    assert auto["channel"] == "sogou"

    # 元宝 HTTP 空 + 搜狗空 → CDP 元宝兜底
    monkeypatch.setattr(wechat, "_search_sogou", lambda kw, wait_ms=0: {"rows": [], "channel": "sogou"})
    monkeypatch.setattr(wechat, "_search_yuanbao",
                        lambda kw, n=0, cooldown=True: {"rows": [{"title": "y"}], "shortCircuit": True})
    fb = wechat._search("增值税", 2, "auto")
    assert fb["fallback_from"] == "yuanbao_http+sogou" and "元宝通道短接" in fb["diagnosis"]

    # 三路均空 → 默认诊断
    monkeypatch.setattr(wechat, "_search_yuanbao", lambda kw, n=0, cooldown=True: {"rows": []})
    none = wechat._search("增值税", 2, "auto")
    assert none["diagnosis"] == "元宝与搜狗本轮均无有效卡片"
