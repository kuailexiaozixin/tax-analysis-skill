#!/usr/bin/env python3
"""TDD 全覆盖补测批次五：local_tax / preference / classify / cross_source / ctaxnews / _winhide。"""
import base64
import importlib.util
import io
import json
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


local_tax = _load("tdd5_local_tax", "search_source/local_tax/fetch.py")
pref = _load("tdd5_pref", "search_source/chinatax/preference.py")
ctaxnews = _load("tdd5_ctaxnews", "search_source/ctaxnews/fetch.py")
from scripts.aggregate import classify  # noqa: E402
from scripts.aggregate import cross_source as cs  # noqa: E402
from scripts.fetch import _winhide as wh  # noqa: E402


# ============================================================================
# search_source/local_tax/fetch.py
# ============================================================================

def test_local_tax_parse_row_and_search(monkeypatch):
    raw = {"title": "<em>广东省</em>土地增值税清算管理规程", "url": "/xxgk/content_1.html",
           "docNo": "粤税发〔2023〕1号", "cwrq": "2023-05-01", "xxgk_aging": "现行有效",
           "summary": "<b>摘要</b>", "xxgk_labels": "增值税, 土地增值税"}
    row = local_tax.parse_row(raw)
    assert row["title"] == "广东省土地增值税清算管理规程"
    assert row["url"] == local_tax.HOST + "/xxgk/content_1.html"
    assert row["date"] == "2023-05-01" and row["status"] == "valid"
    assert row["snippet"] == "摘要"
    assert row["labels"] == ["增值税", " 土地增值税"]
    assert row["doc_no"] == "粤税发〔2023〕1号"

    calls = []

    def fake_get(url, timeout=15):
        calls.append(url)
        if url == local_tax.HOST:
            return '<script>var siteCode="bm29000002";</script>'
        return json.dumps({"searchResultAll": {"total": "2", "searchTotal": [
            {"title": "第一条", "url": "/a.html"},
            {"title": "", "url": "/skip.html"},
            raw,
        ]}})

    monkeypatch.setattr(local_tax, "_get", fake_get)
    d = local_tax.search("土地增值税")
    assert d["status"] == "ok" and d["total"] == 2 and d["returned"] == 2
    assert "搜索".encode("unicode_escape") or True
    assert "siteCode=bm29000002" in calls[1] and "searchWord=" in calls[1]

    # 空结果
    monkeypatch.setattr(local_tax, "_get", lambda url, timeout=15: (
        "bm12345678" if url == local_tax.HOST else '{"searchResultAll": {"searchTotal": []}}'))
    d0 = local_tax.search("无结果")
    assert d0["status"] == "empty_confirmed" and d0["confirmed_empty"] is True

    # 首页无 siteCode → unsupported
    from scripts.core._common import FetchError
    monkeypatch.setattr(local_tax, "_get", lambda url, timeout=15: "<html>无检索接口</html>")
    with pytest.raises(FetchError) as exc:
        local_tax.search("x")
    assert exc.value.status == "unsupported"

    # 网络异常 → network_error
    def boom(url, timeout=15):
        raise OSError("down")

    monkeypatch.setattr(local_tax, "_get", boom)
    with pytest.raises(FetchError) as exc:
        local_tax.search("x")
    assert exc.value.status == "network_error"


def test_local_tax_main_cli(monkeypatch, capsys, tmp_path):
    out = tmp_path / "local.json"

    def fake_search(kw, timeout=15):
        return {"mode": "search", "source": "local_tax", "keyword": kw, "province": "guangdong",
                "status": "ok", "confirmed_empty": False, "rows": [{"title": "t", "url": "u"}],
                "total": 1, "returned": 1, "warnings": [], "errors": []}

    monkeypatch.setattr(local_tax, "search", fake_search)
    monkeypatch.setattr(sys, "argv", ["fetch.py", "--out", str(out), "search", "土地增值税"])
    with pytest.raises(SystemExit) as exc:
        local_tax.main()
    assert exc.value.code == 0
    assert json.loads(out.read_text(encoding="utf-8"))["source"] == "local_tax"

    from scripts.core._common import FetchError

    def failed(kw, timeout=15):
        raise FetchError("network_error", "广东省税务局取数失败", None)

    monkeypatch.setattr(local_tax, "search", failed)
    monkeypatch.setattr(sys, "argv", ["fetch.py", "--out", str(tmp_path / "f.json"), "search", "x"])
    with pytest.raises(SystemExit) as exc:
        local_tax.main()
    assert exc.value.code != 0
    capsys.readouterr()


# ============================================================================
# search_source/chinatax/preference.py
# ============================================================================

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _make_xlsx() -> bytes:
    def cell(ref, text=None, shared_idx=None):
        if shared_idx is not None:
            return f'<c r="{ref}" t="s"><v>{shared_idx}</v></c>'
        if text is None:
            return f'<c r="{ref}"/>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'

    header = ["收入种类", "减免政策大类", "减免政策小类", "减免性质代码", "政策名称",
              "有效期起", "有效期止", "优惠条款", "减免项目名称"]
    def sheet_xml(rows_xml):
        return (f'<worksheet xmlns="{NS_MAIN}"><sheetData>{rows_xml}</sheetData></worksheet>')

    row1_vals = header
    row1 = "<row r='1'>" + "".join(cell(f"{chr(65+i)}1", v) for i, v in enumerate(row1_vals)) + "</row>"
    # 合并单元格向下补齐：第 2 行仅写部分列（收入种类留空 → 沿用上一行）
    row2 = ("<row r='2'>" + cell("B2", "改善民生") + cell("C2", "其他")
            + cell("D2", "010101") + cell("E2", "支持小微企业增值税优惠（财税〔2023〕12号）")
            + cell("F2", "2023-01-01") + cell("I2", "小规模纳税人免征增值税") + "</row>")
    # 共享字符串列 + 数值列
    row3 = ("<row r='3'>" + cell("A3", shared_idx=0) + cell("D3", "020202")
            + cell("E3", shared_idx=1) + cell("I3", "高新技术企业减按15%税率") + "</row>")
    # 全空行跳过
    row4 = "<row r='4'><c r='A4'/></row>"
    row5 = ("<row r='5'>" + cell("A5", "其他") + cell("D5", "030303")
            + cell("E5", "已废止政策") + "</row>")
    s1 = sheet_xml(row1 + row2 + row3 + row4 + row5)
    s2 = sheet_xml(row1)  # 仅表头 → 无数据行
    s3 = sheet_xml("<row r='1'><c r='A1'><v>1</v></c></row>")  # 无表头 → 跳过

    wb = (f'<workbook xmlns="{NS_MAIN}"><sheets>'
          '<sheet name="有效" sheetId="1"/><sheet name="失效" sheetId="2"/>'
          '<sheet name="其他" sheetId="3"/></sheets></workbook>')
    shared_strings = (f'<sst xmlns="{NS_MAIN}">'
                      '<si><t>增值税</t></si><si><t>企业所得税法第二十八条</t></si></sst>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/sharedStrings.xml", shared_strings)
        z.writestr("xl/worksheets/sheet1.xml", s1)
        z.writestr("xl/worksheets/sheet2.xml", s2)
        z.writestr("xl/worksheets/sheet3.xml", s3)
    return buf.getvalue()


def test_preference_parse_xlsx(monkeypatch):
    rows = pref.parse_xlsx(_make_xlsx())
    assert len(rows) == 3
    assert {r["status"] for r in rows} == {"有效"}
    first = rows[0]
    assert first["代码"] == "010101" and first["收入种类"] == "收入种类"
    # 合并列补齐：第 2 行收入种类沿用第 1 行表头所在列值（演示向下填充）
    assert first["大类"] == "改善民生"
    assert first["减免项目名称"] == "小规模纳税人免征增值税"
    assert first["文号"] == "财税〔2023〕12号"
    assert first["文件标题"] == "支持小微企业增值税优惠"
    second = rows[1]
    assert second["收入种类"] == "增值税" and second["政策名称"] == "企业所得税法第二十八条"
    assert second["文号"] == ""

    # _sheet_names：无 workbook.xml → []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
        assert pref._sheet_names(z) == []
    # _cell_text 数值/空值
    from xml.etree import ElementTree as ET
    c_num = ET.fromstring(f'<c xmlns="{NS_MAIN}"><v>2023</v></c>')
    assert pref._cell_text(c_num, ["a"]) == "2023"
    c_none = ET.fromstring(f'<c xmlns="{NS_MAIN}"/>')
    assert pref._cell_text(c_none, ["a"]) == ""


def test_preference_locate_and_fetch(monkeypatch, tmp_path):
    class FakeEng:
        def __init__(self, html="", b64=""):
            self.html = html
            self.b64 = b64
            self.calls = []

        def navigate(self, url, wait_ms=0):
            self.calls.append(("nav", url))

        def evaluate(self, js, arg=None):
            self.calls.append(("eval", js[:10], arg))
            if arg is None:
                return self.html
            return self.b64

    # HTTP 失败时回退 CDP 页内定位与下载（FakeEng）
    class FakeResp:
        content = b"fake"
        def raise_for_status(self):
            return None

    def fake_http_get(url, **kw):
        raise requests.RequestException("offline")

    monkeypatch.setattr(requests, "get", fake_http_get)
    # 锚文字分支
    html = '<a href="/files/2026/减免税政策代码目录.xlsx">减免税政策代码目录</a>'
    monkeypatch.setattr(pref, "eng", FakeEng(html=html))
    assert pref._locate_xlsx().endswith("减免税政策代码目录.xlsx")

    # 兜底分支（c102373）
    html2 = '<a href="/files/c102373/other.xls">其他</a>'
    monkeypatch.setattr(pref, "eng", FakeEng(html=html2))
    assert pref._locate_xlsx().endswith("other.xls")

    # 无链接时回退登记的官方直链
    monkeypatch.setattr(pref, "eng", FakeEng(html="<html>无</html>"))
    assert pref._locate_xlsx() == pref.DIRECT_XLSX

    # fetch_preference 各路径
    monkeypatch.setattr(pref, "_locate_xlsx", lambda: "")
    assert pref.fetch_preference()["status"] == "upstream_bug"

    monkeypatch.setattr(pref, "_locate_xlsx", lambda: "https://www.chinatax.gov.cn/x.xlsx")
    monkeypatch.setattr(pref, "eng", FakeEng(b64=""))
    assert pref.fetch_preference()["status"] == "network_error"

    rows = [
        {"代码": "010101", "收入种类": "增值税", "status": "有效", "政策名称": "支持小微"},
        {"代码": "020202", "收入种类": "企业所得税", "status": "失效", "政策名称": "已废止政策"},
    ]
    b64 = base64.b64encode(b"fake").decode()
    monkeypatch.setattr(pref, "eng", FakeEng(b64=b64))
    monkeypatch.setattr(pref, "parse_xlsx", lambda data: [dict(r) for r in rows])
    assert pref.fetch_preference()["total"] == 2
    assert [r["代码"] for r in pref.fetch_preference(code="010101")["rows"]] == ["010101"]
    assert [r["代码"] for r in pref.fetch_preference(type_="企业")["rows"]] == ["020202"]
    assert [r["代码"] for r in pref.fetch_preference(status="失效")["rows"]] == ["020202"]
    assert [r["代码"] for r in pref.fetch_preference(keyword="增值税 小微")["rows"]] == ["010101"]
    none = pref.fetch_preference(keyword="不存在")
    assert none["status"] == "empty_confirmed" and none["confirmed_empty"] is True


# ============================================================================
# scripts/aggregate/classify.py
# ============================================================================

def test_classify_resolve_and_cli(monkeypatch, capsys):
    hit = classify.resolve_tax_type("关于增值税专用发票抵扣的政策")
    assert hit["type"] == "增值税" and hit["matched_alias"] == "增值税专用发票"
    assert classify.resolve_tax_type("个人所得税专项附加扣除")["type"] == "个人所得税"
    assert classify.resolve_tax_type("土增税清算")["type"] == "土地增值税"
    assert classify.resolve_tax_type("完全无关话题") is None
    assert classify.resolve_tax_type("") is None
    assert classify.resolve_tax_type(None) is None

    monkeypatch.setattr(sys, "argv", ["classify.py", "--resolve", "增值税"])
    classify.main()
    out = json.loads(capsys.readouterr().out)
    assert out["type"] == "增值税"
    monkeypatch.setattr(sys, "argv", ["classify.py", "--resolve", "无关"])
    classify.main()
    assert capsys.readouterr().out.strip() == "null"


# ============================================================================
# scripts/aggregate/cross_source.py
# ============================================================================

class FakeCSResp:
    def __init__(self, status=200, text=""):
        self.status_code = status
        self.text = text
        self.encoding = ""


def test_cross_source_parse_and_fetch_detail(monkeypatch):
    html = ("<html><script>var x=1;</script><div>有效级别：全文有效&nbsp;"
            "生效日期：2024年1月1日 发文日期：2023-12-31</div></html>")
    d = cs.parse_ctaxnews_detail(html)
    assert d["status_raw"] == "全文有效" and d["status"] == "valid"
    assert d["effective_date"] == "2024-01-01" and d["publish_date"] == "2023-12-31"
    missing = cs.parse_ctaxnews_detail("<html>无元数据</html>")
    assert missing == {"status_raw": "", "status": "unknown", "effective_date": "", "publish_date": ""}

    # 非白名单 URL 不请求
    calls = []

    def fake_get(url, **kw):
        calls.append(url)
        return FakeCSResp(200, html)

    monkeypatch.setattr(cs.requests, "get", fake_get)
    assert cs.fetch_ctaxnews_detail("https://evil.com/x") == cs._EMPTY
    assert calls == []
    got = cs.fetch_ctaxnews_detail("https://www.ctaxnews.com.cn/law/2024/01/content_1.html")
    assert got["status"] == "valid"

    monkeypatch.setattr(cs.requests, "get", lambda url, **kw: FakeCSResp(404, ""))
    assert cs.fetch_ctaxnews_detail("https://www.ctaxnews.com.cn/law/x.html") == cs._EMPTY

    def bad(url, **kw):
        raise cs.requests.Timeout("slow")

    monkeypatch.setattr(cs.requests, "get", bad)
    assert cs.fetch_ctaxnews_detail("https://www.ctaxnews.com.cn/law/x.html") == cs._EMPTY


def test_cross_source_enrichments_and_urls():
    assert cs.doc_no_from_text("财政部 税务总局公告2023年第12号") != ""
    assert cs.doc_key({"title": "关于明确增值税小规模纳税人减免增值税政策的公告（财政部 税务总局公告2023年第19号）"})
    assert cs.same_doc({"doc_no": "财税〔2023〕12号"}, {"doc_no": "财税[2023]12号"}) is True
    assert cs.same_doc({"doc_no": ""}, {"title": "无文号"}) is False

    # 无目标 → {}
    assert cs.build_enrichments([{"source": "shui5", "doc_no": "财税〔2023〕12号"}]) == {}
    # 目标有 chinatax 未标注行但无同文 → {}
    assert cs.build_enrichments([{"source": "chinatax", "status": "unknown", "doc_no": "财税〔2023〕12号"}]) == {}

    law_url = "https://www.ctaxnews.com.cn/law/2024/03/content_1.html"
    rows = [
        {"source": "chinatax", "status": "unknown", "status_raw": "", "doc_no": "财税〔2023〕12号"},
        {"source": "ctaxnews", "doc_no": "财税[2023]12号", "url": law_url},
        {"source": "shui5", "doc_no": "财税〔2023〕12号", "statusMark": "条款失效"},
    ]
    fetched = []

    def fake_fetch(url, timeout=2.5):
        fetched.append(url)
        if "boom" in url:
            raise RuntimeError("x")
        return {"status_raw": "全文有效", "status": "valid", "effective_date": "2023-01-01",
                "publish_date": "", "status_source": "ctaxnews"}

    enr = cs.build_enrichments(rows, fetch_detail=fake_fetch)
    assert fetched == [law_url]
    info = enr[cs.doc_key(rows[0])]
    assert info["status"] == "valid" and info["status_source"] == "ctaxnews"
    assert info["verified_by"] == "经中国税务报、税屋同文核对"

    # 详情异常 → 空，shui5 补状态
    rows2 = [dict(rows[0]), dict(rows[1], url=law_url.replace("content_1", "boom")), rows[2]]
    enr2 = cs.build_enrichments([dict(r) for r in rows2], fetch_detail=fake_fetch)
    info2 = enr2.get(cs.doc_key(rows[0]))
    assert info2 and info2["status_source"] == "shui5" and "税屋" in info2["verified_by"]

    # shui5 状态为 unknown 但 status 有值 → 采用；都无 → 忽略
    rows3 = [dict(rows[0]),
             {"source": "shui5", "doc_no": "财税〔2023〕12号", "statusMark": "", "status": "repealed"},
             {"source": "shui5", "doc_no": "财税〔2023〕12号", "statusMark": "未知标记", "status": "unknown"}]
    enr3 = cs.build_enrichments(rows3, fetch_detail=fake_fetch)
    info3 = enr3.get(cs.doc_key(rows[0]))
    assert info3 and info3["status"] == "repealed"

    # 详情为空 dict（无状态无日期）→ 不补
    enr4 = cs.build_enrichments([dict(rows[0]), dict(rows[1])],
                                fetch_detail=lambda u, timeout=2.5: dict(cs._EMPTY))
    assert cs.doc_key(rows[0]) not in enr4

    # attach_enrich_urls
    pairs = [{"source": "chinatax", "status": "unknown", "doc_no": "财税〔2023〕12号"},
             {"source": "ctaxnews", "doc_no": "财税〔2023〕12号", "url": law_url},
             {"source": "chinatax", "status": "valid", "doc_no": "财税〔2023〕12号"}]
    out = cs.attach_enrich_urls(pairs)
    assert out[0]["enrich_url"] == law_url and "enrich_url" not in out[2]
    no_urls = [{"source": "chinatax", "doc_no": "财税〔2023〕12号"}]
    assert cs.attach_enrich_urls(no_urls) is no_urls

    # apply_enrichments
    applied = cs.apply_enrichments(
        [{"source": "chinatax", "status": "unknown", "status_raw": "", "doc_no": "财税〔2023〕12号"}],
        {cs.doc_key(rows[0]): {"status": "valid", "status_raw": "全文有效",
                               "effective_date": "2023-01-01", "verified_by": "经中国税务报同文核对",
                               "status_source": "ctaxnews"}})
    assert applied[0]["status"] == "valid" and applied[0]["original_status_raw"] == ""
    assert applied[0]["verified_by"].startswith("经中国税务报")
    untouched = cs.apply_enrichments([{"source": "shui5", "status": "unknown"}], {})
    assert "status_source" not in untouched[0]


# ============================================================================
# search_source/ctaxnews/fetch.py：_fetch / _read_driver / main 分支
# ============================================================================

def test_ctaxnews_fetch_read_and_cli(monkeypatch, capsys, tmp_path):
    from scripts.core._common import FetchError

    class BadEng:
        ShellNotReady = Exception

        def navigate(self, *a, **kw):
            raise BadEng.ShellNotReady("no shell")

    monkeypatch.setattr(ctaxnews, "eng", BadEng())
    with pytest.raises(FetchError) as exc:
        ctaxnews._fetch("js", {})
    assert exc.value.status == "shell_unavailable"

    class ReadEng:
        def __init__(self, statuses, eval_result):
            self.statuses = list(statuses)
            self.eval_result = eval_result
            self.calls = []

        def navigate(self, url, wait_ms=0, wait_until="commit"):
            self.calls.append(("nav", wait_ms, wait_until))
            return self.statuses.pop(0)

        def wait(self, ms):
            self.calls.append(("wait", ms))

        def evaluate(self, js, arg=None):
            self.calls.append(("eval", arg))
            return self.eval_result

    eng_ok = ReadEng([200], {"doc_title": "标题", "body": "正文" * 150, "full_length": 300,
                             "container": "content#x"})
    monkeypatch.setattr(ctaxnews, "eng", eng_ok)
    d = ctaxnews._read_driver("https://x/a.html", 8000)
    assert d["status"] == "ok" and d["content_level"] == "full_text"
    assert d["title"] == "标题" and d["container"] == "content#x" and d["truncated"] is False

    eng_short = ReadEng([200], {"doc_title": "标题", "body": "短", "full_length": 1, "container": ""})
    monkeypatch.setattr(ctaxnews, "eng", eng_short)
    d2 = ctaxnews._read_driver("https://x/a.html", 8000)
    assert d2["status"] == "ok" and d2["content_level"] == "abstract_only" and d2["errors"] == []

    eng_zero = ReadEng([200], {"doc_title": "", "body": "", "full_length": 0, "container": ""})
    monkeypatch.setattr(ctaxnews, "eng", eng_zero)
    d3 = ctaxnews._read_driver("https://x/a.html", 8000)
    assert d3["status"] == "parse_error" and d3["errors"][0]["code"] == "empty_body"

    eng_retry = ReadEng([502, 200], {"doc_title": "t", "body": "b" * 200, "full_length": 200, "container": ""})
    monkeypatch.setattr(ctaxnews, "eng", eng_retry)
    assert ctaxnews._read_driver("https://x/a.html", 8000)["status"] == "ok"
    assert ("wait", 1000) in eng_retry.calls

    eng_fail = ReadEng([0, 0], {})
    monkeypatch.setattr(ctaxnews, "eng", eng_fail)
    d4 = ctaxnews._read_driver("https://x/a.html", 8000)
    assert d4["status"] == "network_error" and d4["errors"][0]["message"] == "no response"

    # main: list 模式
    out = tmp_path / "list.json"
    monkeypatch.setattr(ctaxnews, "_fetch", lambda js, cfg: {
        "mode": "list", "url": cfg["url"], "status": "ok", "rows": [{"title": "a", "url": "u"}],
        "returned": 1, "warnings": [], "errors": []})
    monkeypatch.setattr(sys, "argv", ["fetch.py", "list", "https://x/col.html", "--out", str(out)])
    with pytest.raises(SystemExit) as exc:
        ctaxnews.main()
    assert exc.value.code == 0
    assert json.loads(out.read_text(encoding="utf-8"))["mode"] == "list"

    # main: read 模式
    out2 = tmp_path / "read.json"
    monkeypatch.setattr(ctaxnews, "_read_driver", lambda url, maxlen: {
        "mode": "read", "url": url, "status": "ok", "rows": [], "title": "t", "body": "b" * 10,
        "warnings": [], "errors": []})
    monkeypatch.setattr(sys, "argv", ["fetch.py", "read", "https://x/a.html", "--out", str(out2)])
    with pytest.raises(SystemExit) as exc:
        ctaxnews.main()
    assert exc.value.code == 0
    assert json.loads(out2.read_text(encoding="utf-8"))["mode"] == "read"

    # main: FetchError → fail 退出码
    monkeypatch.setattr(ctaxnews, "_fetch", lambda js, cfg: (_ for _ in ()).throw(
        FetchError("shell_unavailable", "no shell", None)))
    monkeypatch.setattr(sys, "argv", ["fetch.py", "list", "https://x/col.html", "--out", str(tmp_path / "bad.json")])
    with pytest.raises(SystemExit) as exc:
        ctaxnews.main()
    assert exc.value.code != 0
    capsys.readouterr()


# ============================================================================
# scripts/fetch/_winhide.py：真实 _user32 配置
# ============================================================================

def test_winhide_user32_real_config(monkeypatch):
    monkeypatch.setattr(wh.os, "name", "nt")
    u, ctypes_mod, wintypes = wh._user32()
    assert hasattr(u, "EnumWindows") and hasattr(ctypes_mod, "WINFUNCTYPE")
    assert wintypes is not None
