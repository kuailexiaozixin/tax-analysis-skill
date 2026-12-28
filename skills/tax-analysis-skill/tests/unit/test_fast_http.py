#!/usr/bin/env python3
"""纯 HTTP 快速通道契约：零壳零子进程，并发返回法律法规核心结果。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch import fast_http as FH


def test_fast_law_sources_are_http_only():
    assert set(FH.FAST_LAW_SOURCES) == {"chinatax", "flk", "ctaxnews"}
    assert all(s.startswith("https://") for s in FH.FAST_LAW_SOURCES.values())


def test_chinatax_row_parsing_matches_cdp_fields():
    row = FH.parse_chinatax_row({
        "id": "123_45", "title": "关于增值税的公告", "cwrq": "2024-12-25",
        "xxgk_aging": "全文有效", "xxgk_labels": "税务规范性文件",
        "xxgk_son_taxPolicy": "增值税", "shortContent": "税率调整",
        "url": "http://fgk.chinatax.gov.cn/zcfgk/c100012/c123/content.html",
    })
    assert row["source"] == "chinatax" and row["authority_tier"] == "T1"
    assert row["title"] == "关于增值税的公告" and row["date"] == "2024-12-25"
    assert row["status"] == "valid" and row["labels"] == ["税务规范性文件"]


def test_flk_row_parsing_matches_cdp_fields():
    row = FH.parse_flk_row({
        "bbbs": "aa11", "title": "中华人民共和国增值税法", "gbrq": "2024-12-25",
        "sxrq": "2026-01-01", "flxz": "法律", "zdjgName": "全国人大常委会", "score": 9,
    })
    assert row["source"] == "flk" and row["authority_tier"] == "T1"
    assert row["lawType"] == "法律" and row["publishDate"] == "2024-12-25"
    assert row["effectiveDate"] == "2026-01-01" and row["authority"] == "全国人大常委会"


def test_fast_http_uses_only_declared_dependency():
    """快速通道不得依赖未声明的第三方包（运行解释器为 web/.venv）。"""
    src = (ROOT / "scripts" / "fetch" / "fast_http.py").read_text(encoding="utf-8")
    assert "import requests" in src
    assert "import httpx" not in src
    svc = (ROOT / "web" / "core" / "service.py").read_text(encoding="utf-8")
    block = svc.split("def fast_law_from_form")[1].splitlines()[:12]
    assert any("ImportError" in l for l in block)


def test_flk_sxx_code_maps_to_canonical_status():
    """flk 行 sxx 数值码（1废止/2修改/3有效/4未生效）必须映射为 canonical 时效。"""
    for code, want in ((1, "repealed"), (2, "revised"), (3, "valid"), (4, "not_yet_effective")):
        row = FH.parse_flk_row({"bbbs": "x", "title": "示例法", "sxx": code})
        assert row["status"] == want, (code, row["status"])
    assert FH.parse_flk_row({"bbbs": "x", "title": "示例法", "sxx": 3})["status_raw"] == "现行有效"


def test_flk_cdp_status_map_is_canonical():
    """flk CDP 路径的 statusMap 也须产出 canonical 枚举与卡片口径一致。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("flk_fetch", ROOT / "search_source" / "flk" / "fetch.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules["flk_fetch"] = m
    spec.loader.exec_module(m)
    assert m.STATUS_MAP == {"1": "repealed", "2": "revised", "3": "valid", "4": "not_yet_effective"}


def test_ctaxnews_http_row_fields():
    row = FH.parse_ctaxnews_row({
        "articleid": 1015506, "title": "财政部 税务总局关于明确增值税小规模纳税人减免增值税等政策的公告",
        "date": "2023-01-10", "url": "https://www.ctaxnews.com.cn/law/2023-01/10/content_1015506.html",
        "enpcontent": "现将政策公告如下", "subtitle": "财政部 税务总局公告2023年第1号",
        "introtitle": "财政部 税务总局", "nodesearchname": "中央税收法规库",
    })
    assert row["source"] == "ctaxnews" and row["authority_tier"] == "T2"
    assert row["doc_no"] == "财政部 税务总局公告2023年第1号"
    assert row["date"] == "2023-01-10" and row["issuer"] == "财政部 税务总局"


def test_mof_http_row_fields():
    row = FH.parse_mof_row(
        "https://szs.mof.gov.cn/zhengcefabu/202612/t20261214_4006479.htm",
        "关于调整消费税征收环节等有关事项的公告", "摘要",
    )
    assert row["source"] == "mof" and row["authority_tier"] == "T1"
    assert row["date"] == "2026-12-14" and row["department"] == "税政司"


def test_chinatax_publisher_from_sitename():
    """chinatax 行 siteName 即发布部门，卡片须能显示。"""
    row = FH.parse_chinatax_row({
        "title": "增值税小规模纳税人减征增值税政策",
        "pubDate": "2023-05-29 18:39:00",
        "siteName": "国家税务总局",
    })
    assert row["department"] == "国家税务总局"
    assert row["date"] == "2023-05-29"


def _run_row_js(script, rows):
    """只执行实际页内模板；借用项目已依赖的 Playwright Node，不启动浏览器。"""
    import json
    import subprocess

    from playwright._impl._driver import compute_driver_executable

    node, _ = compute_driver_executable()
    program = (
        "const rows = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n"
        + script
        + "\nPromise.resolve(result).then(value => process.stdout.write(JSON.stringify(value)));\n"
    )
    run = subprocess.run([node, "-e", program], input=json.dumps(rows), capture_output=True,
                         cwd=ROOT, encoding="utf-8", timeout=15, check=True)
    return json.loads(run.stdout)


def _fields(rows, keys):
    return [tuple(row.get(key) for key in keys) for row in rows]


def test_chinatax_search_metadata_agrees_with_browser_template():
    from search_source.chinatax import js_templates

    samples = [
        {"title": "例规", "govDoc": {"docNo": " 财税〔2026〕1号 "},
         "cwrq": "2026年1月2日", "xxgk_aging": "条款废止"},
        {"title": "例规", "xxgk_docNo": "税总发〔2026〕2号",
         "cwrq": "20260103", "xxgk_aging": "全文废止"},
        {"title": "例规", "docNum": "  ", "pubDate": "2026/1/4 09:00",
         "shortContent": "参考财政部　<em>税务总局</em>公告2026年第3号"},
        {"title": "例规", "shortContent": "甲" * 310 + "财税〔2026〕4号"},
    ]
    keys = ("status_raw", "status", "date", "doc_no", "doc_no_norm", "doc_num")
    expected = [
        ("条款废止", "revised", "2026-01-02", "财税〔2026〕1号", "财税〔2026〕1号", "财税〔2026〕1号"),
        ("全文废止", "repealed", "2026-01-03", "税总发〔2026〕2号", "税总发〔2026〕2号", "税总发〔2026〕2号"),
        ("", "unknown", "2026-01-04", "", "", "财政部税务总局公告2026年第3号"),
        ("", "unknown", "", "", "", "财税〔2026〕4号"),
    ]
    http = [FH.parse_chinatax_row(row) for row in samples]
    browser = _run_row_js(js_templates._COMMON + "\nconst result = rows.map(x => mkRow(x, '', 0));", samples)
    assert _fields(http, keys) == _fields(browser, keys) == expected


def test_ctaxnews_search_metadata_agrees_with_browser_template():
    from search_source.ctaxnews import fetch

    samples = [
        {"title": "【<em>条款</em>废止】例规", "date": "2026/1/2", "subtitle": " 财税〔2026〕1号 "},
        {"title": "例规（全文失效）", "author": "20260103"},
        {"title": "关于废止旧规定的通知", "date": "2026年1月4日"},
        {"title": "关于 全文废止 相关规定的通知"},
        {"title": "例规 全文废止"},
        {"title": "例规【尚未生效】"},
        {"title": "例规（废止）"},
        {"title": "关于推进条款 废止"},
        {"title": "例规（已修改】"},
        {"title": "关于《例规（全文废止）》的答复"},
    ]
    keys = ("status_raw", "status", "date", "doc_no")
    expected = [
        ("条款废止", "revised", "2026-01-02", "财税〔2026〕1号"),
        ("全文失效", "repealed", "2026-01-03", ""),
        ("", "unknown", "2026-01-04", ""),
        ("", "unknown", "", ""),
        ("全文废止", "repealed", "", ""),
        ("尚未生效", "not_yet_effective", "", ""),
        ("废止", "repealed", "", ""),
        ("", "unknown", "", ""),
        ("", "unknown", "", ""),
        ("", "unknown", "", ""),
    ]
    http = [FH.parse_ctaxnews_row(row) for row in samples]
    browser = _run_row_js(fetch._COMMON + "\nconst result = rows.map(x => mkRow(x, 300));", samples)
    assert _fields(http, keys) == _fields(browser, keys) == expected


def test_flk_search_metadata_agrees_with_source_cli(monkeypatch):
    import json

    from search_source.flk import fetch

    samples = [
        {"bbbs": "1", "title": "例规", "sxx": 2, "sxxName": "部分废止",
         "gbrq": "2026/1/2 10:11:12", "sxrq": "20260103"},
        {"bbbs": "2", "title": "例规", "sxx": "3", "sxxName": "全文废止", "gbrq": "2026-01-04"},
        {"bbbs": "3", "title": "例规", "sxxName": "尚未生效"},
        {"bbbs": "4", "title": "关于废止旧规定的决定"},
        {"bbbs": "5", "title": "例规（全文失效）"},
        {"bbbs": "6", "title": "例规（全文失效）", "sxx": 0},
        {"bbbs": "7", "title": "例规【有效】"},
    ]

    def evaluate_with_snapshot(code, cfg):
        script = (
            "globalThis.fetch = async () => ({json: async () => ({total: rows.length, rows})});\n"
            f"const result = ({code})({json.dumps(cfg)});"
        )
        return _run_row_js(script, samples)

    monkeypatch.setattr(fetch.eng, "evaluate", evaluate_with_snapshot)
    http = [FH.parse_flk_row(row) for row in samples]
    cli = fetch._search_once("例规", False, 1, 20, 1, "", 1)["rows"]
    keys = ("status_raw", "status", "publishDate", "effectiveDate", "doc_no")
    assert _fields(http, keys) == _fields(cli, keys) == [
        ("部分废止", "revised", "2026-01-02", "2026-01-03", None),
        ("全文废止", "valid", "2026-01-04", "", None),
        ("尚未生效", "not_yet_effective", "", "", None),
        ("", "unknown", "", "", None),
        ("全文失效", "repealed", "", "", None),
        ("", "unknown", "", "", None),
        ("有效", "valid", "", "", None),
    ]
    assert cli[0]["publishDate_raw"] == "2026/1/2 10:11:12"
    assert cli[0]["effectiveDate_raw"] == "20260103"


def test_mof_search_metadata_agrees_with_browser_template():
    from search_source.mof import fetch

    samples = [
        {"title": "例规", "url": "https://szs.mof.gov.cn/zhengcefabu/202601/t20260102_123.htm"},
        {"title": "例规解读", "url": "https://gss.mof.gov.cn/zhengcejiedu/202601/t20260103_456.htm"},
    ]
    http = [FH.parse_mof_row(row["url"], row["title"]) for row in samples]
    browser = _run_row_js(f"const result = ({fetch._INP_NORM})(rows);", samples)
    keys = ("status_raw", "status", "date", "doc_no", "department", "source_type")
    assert _fields(http, keys) == _fields(browser, keys) == [
        ("", "unknown", "2026-01-02", "", "税政司", "policy_document"),
        ("", "unknown", "2026-01-03", "", "关税司", "interpretation"),
    ]