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

# ============================================================================
# 标签级重试 / 失败源上报 / 母法保底（fetch_law_status 新契约）
# ============================================================================

def test_chinatax_failed_labels_retry_once_with_new_budget(monkeypatch):
    """标签级失败（_request 两次尝试均失败）以新预算并行重试一次，仍成功则不丢标签。"""
    import requests
    calls = {}

    def fake_get(url, params=None, headers=None, timeout=None):
        lb = params.get("label")
        calls[lb] = calls.get(lb, 0) + 1
        if calls[lb] <= 2:  # 第一轮 _request 内 2 次尝试都失败
            raise requests.RequestException("jitter")

        class R:
            status_code = 200
            def json(self):
                return {"searchResultAll": {"searchTotal": [
                    {"id": "1", "title": f"{lb}公告", "url": f"https://fgk.chinatax.gov.cn/{lb}.html",
                     "xxgk_aging": "全文有效"}]}}
        return R()

    monkeypatch.setattr(FH.requests, "get", fake_get)
    rows, src = FH._chinatax("增值税")
    assert src == "chinatax" and len(rows) >= 1
    # 每个失败标签都吃到第 3 次调用（重试轮），且重试预算不叠乘首轮
    assert all(c >= 3 for c in calls.values())


def test_fetch_law_status_reports_flk_cooldown_as_failed(monkeypatch):
    """flk 处于节流冷却期时必须以失败源上报，而不是静默「0 结果」。"""
    from scripts.fetch import pacing as PC
    PC.mark_blocked("flk", "test", 30.0)
    try:
        monkeypatch.setattr(FH, "_chinatax", lambda kw, f=None: ([{"url": "u1", "source": "chinatax"}], "chinatax"))
        monkeypatch.setattr(FH, "_ctaxnews", lambda kw, f=None: ([], "ctaxnews"))
        # 母法保底两路均 mock 为空，保证断言确定性（不依赖外部网络）
        monkeypatch.setattr(FH, "_chinatax_labels", lambda kw, labels, f=None, budget=1.5: [])
        monkeypatch.setattr(FH, "_flk", lambda kw, f=None: ([], "flk"))
        groups, failed = FH.fetch_law_status("增值税", {})
        # 上游应答 0 条的 ctaxnews 以空组占位：来源标签显示「0 条」而非消失
        assert groups == {"chinatax": [{"url": "u1", "source": "chinatax"}], "ctaxnews": []}
        assert failed == ["flk"]
    finally:
        PC.mark_ok("flk")


def test_fetch_law_status_reports_request_error_as_failed(monkeypatch):
    """请求异常的源必须以失败源上报，上游明确 0 条不算失败。

    注意：_run_http 对失败源会记瞬时短冷却（_TRANSIENT_COOLDOWN=1.5 s），测试须清理全局节流状态。
    """
    from scripts.fetch import pacing as PC

    def boom(kw, f=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(FH, "_chinatax", lambda kw, f=None: ([{"url": "u1", "source": "chinatax"}], "chinatax"))
    monkeypatch.setattr(FH, "_flk", boom)
    monkeypatch.setattr(FH, "_ctaxnews", lambda kw, f=None: ([], "ctaxnews"))
    try:
        groups, failed = FH.fetch_law_status("增值税", {})
        assert list(groups) == ["chinatax", "ctaxnews"] and failed == ["flk"]
    finally:
        PC.mark_ok("flk")


def _parent_row(src):
    return {"url": f"https://example.com/{src}-parent", "title": "中华人民共和国增值税法",
            "source": src, "status": "valid"}


def _regulation_row(src):
    return {"url": f"https://example.com/{src}-reg", "title": "中华人民共和国增值税法实施条例",
            "source": src, "status": "valid"}


def test_parent_law_title_match_excludes_regulations():
    parent = "中华人民共和国增值税法"
    assert FH._title_matches_parent(_parent_row("flk"), parent)
    assert not FH._title_matches_parent(_regulation_row("flk"), parent)
    assert not FH._title_matches_parent({"title": ""}, parent)


def test_fetch_law_status_rescues_missing_parent_law(monkeypatch):
    """聚合结果缺失母法时按标题定向补取：只保留标题精确等于母法的行，实施条例不得混入。"""
    from scripts.fetch import pacing as PC
    PC.mark_ok("flk")  # 清其它测试遗留的冷却，避免 flk 兜底被节流闸挡住
    seen_labels = []

    def fake_labels(kw, labels, filters=None, budget=1.5):
        seen_labels.append((kw, tuple(labels)))
        return [_parent_row("chinatax"), _regulation_row("chinatax")]  # 模拟检索同时命中母法与实施条例

    monkeypatch.setattr(FH, "_chinatax_labels", fake_labels)
    monkeypatch.setattr(FH, "_flk", lambda kw, f=None: ([_parent_row("flk")], "flk"))
    monkeypatch.setattr(FH, "_ctaxnews", lambda kw, f=None: ([], "ctaxnews"))
    groups = {"chinatax": [_regulation_row("chinatax")]}  # 首屏只有实施条例，母法缺失
    out, failed = FH._apply_parent_law_rescue("增值税", {}, groups, ["flk"])
    titles = {r["title"] for r in out["chinatax"]}
    assert "中华人民共和国增值税法" in titles
    assert sum(1 for r in out["chinatax"] if r["title"] == "中华人民共和国增值税法") == 1
    assert seen_labels and seen_labels[0][0] == "中华人民共和国增值税法" and seen_labels[0][1] == ("法律",)
    # flk 兜底补到母法后从失败源摘除
    assert "flk" not in failed


def test_fetch_law_status_skips_rescue_when_parent_present(monkeypatch):
    """母法已在结果中时不触发定向补取。"""
    called = []

    def fake_labels(kw, labels, filters=None, budget=1.5):
        called.append(kw)
        return []

    monkeypatch.setattr(FH, "_chinatax_labels", fake_labels)
    groups = {"flk": [_parent_row("flk")]}
    out, failed = FH._apply_parent_law_rescue("增值税", {}, groups, [])
    assert out == groups and failed == [] and called == []


def test_fast_law_outcome_carries_failed_sources(monkeypatch):
    """fast_law_from_form 必须把失败源透传到 outcome，供界面渲染「未取到 · 重试该源」。"""
    from web.core import service as S

    def fake_status(keyword, filters=None):
        return ({"chinatax": [{"url": "u1", "title": "中华人民共和国增值税法",
                               "source": "chinatax", "status": "valid"}]}, ["flk"])

    monkeypatch.setattr(FH, "fetch_law_status", fake_status)
    out = S.fast_law_from_form({"keyword": "增值税", "mode": "aggregate"})
    assert out["failed_sources"] == ["flk"] and "chinatax" in out["ok_sources"]


def test_transient_error_uses_short_cooldown_and_throttled_raises(monkeypatch):
    """瞬时异常只短冷却；节流未放行上抛 throttled，不伪装成上游 0 条。"""
    import pytest
    from scripts.fetch import pacing as PC
    PC.mark_ok("flk")
    import requests
    def boom(kw, f=None):
        raise requests.RequestException("jitter")
    try:
        with pytest.raises(requests.RequestException):
            FH._run_http(boom, "增值税", {}, site="flk")
        assert 0 < PC.cooldown_left("flk") <= FH._TRANSIENT_COOLDOWN + 0.1
    finally:
        PC.mark_ok("flk")
    PC.mark_blocked("flk", "test", 30.0)
    try:
        with pytest.raises(RuntimeError, match="throttled"):
            FH._run_http(lambda kw, f=None: ([], "flk"), "增值税", {}, site="flk")
    finally:
        PC.mark_ok("flk")


def test_fetch_law_groups_auto_recovers_from_transient_failure(monkeypatch):
    """首轮单源瞬时失败，短延迟自动重试恢复后不得上报失败源。"""
    from scripts.fetch import pacing as PC
    PC.mark_ok("flk")
    calls = {"n": 0}
    def flk_once(kw, f=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient")
        return ([_parent_row("flk")], "flk")
    monkeypatch.setattr(FH, "_chinatax", lambda kw, f=None: ([_regulation_row("chinatax")], "chinatax"))
    monkeypatch.setattr(FH, "_flk", flk_once)
    monkeypatch.setattr(FH, "_ctaxnews", lambda kw, f=None: ([], "ctaxnews"))
    groups, failed = FH._fetch_law_groups("增值税", {})
    assert calls["n"] == 2
    assert "flk" in groups and failed == []


def test_fetch_source_wechat_uses_inprocess_http(monkeypatch):
    """微信源走进程内纯 HTTP 快通道：零 CDP、零子进程，失败源上报不静默。"""
    from search_source.wechat import fetch as WF
    from scripts.fetch import pacing as PC
    PC.mark_ok("wechat")
    FH._wechat_cache.clear()
    monkeypatch.setattr(WF, "search_yuanbao_http", lambda kw: {
        "mode": "search", "keyword": kw, "channel": "yuanbao", "total": 1,
        "rows": [{"title": "增值税法解读", "url": "https://mp.weixin.qq.com/s?x=1",
                  "account": "中国税务报", "date": "2026-12-20", "summary": "要点"}]})
    out = FH.fetch_source("增值税", "wechat", {})
    assert "wechat" in out and out["wechat"][0]["source"] == "wechat"
    assert out["wechat"][0]["title"] == "增值税法解读"
    PC.mark_ok("wechat")


def test_fetch_source_wechat_retries_short_circuit(monkeypatch):
    """元宝短接先进入内存态冷却并等待重发一次，仍失败才标记失败。"""
    from search_source.wechat import fetch as WF
    from scripts.fetch import pacing as PC
    PC.mark_ok("wechat")
    FH._wechat_cache.clear()
    calls = {"n": 0}
    def flaky(kw):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"rows": [], "shortCircuit": True}
        return {"rows": [{"title": "增值税法解读", "url": "https://mp.weixin.qq.com/s?x=1",
                          "account": "中国税务报", "date": "2026-12-20", "summary": "要点"}]}
    monkeypatch.setattr(WF, "search_yuanbao_http", flaky)
    monkeypatch.setattr(WF, "YB_COOLDOWN_SEC", 0.0)
    monkeypatch.setattr(FH.time, "sleep", lambda _s: None)
    out = FH.fetch_source("增值税", "wechat", {})
    assert calls["n"] == 2 and len(out["wechat"]) == 1
    FH._wechat_cache.clear()
    PC.mark_ok("wechat")


def test_mof_column_pages_skip_empty_and_decode_utf8(monkeypatch):
    """财政部栏目页按 UTF-8 解码；空页或读超时不阻断其余栏目真实命中。"""
    class R:
        encoding = "ISO-8859-1"
        def __init__(self, text): self.text = text
    html = '<a href="./202612/t20261214_4006479.htm">关于增值税的公告</a>'
    def fake(method, url, **kw):
        if "index_" in url:
            raise TimeoutError("read timeout")
        return R(html)
    monkeypatch.setattr(FH, "_request", fake)
    rows, src = FH._mof("增值税")
    assert src == "mof" and len(rows) == 1 and rows[0]["title"] == "关于增值税的公告"


def test_wechat_query_budget_capped_to_two(monkeypatch):
    """频率控制根因：每次检索上游请求数须有上限，禁止 3×3 展开。"""
    from search_source.wechat import fetch as W
    qs = W.expand_queries("增值税法 实施条例", "1w", slices=3)
    assert len(qs) <= 2 and "增值税法" in qs[0]
    assert len(W.expand_queries("增值税", "1w", slices=3)) <= 2


def test_wechat_short_ttl_cache_avoids_repeat_hits(monkeypatch):
    """同关键词短时重试直接复用内存结果，不重复撞上游频控。"""
    from search_source.wechat import fetch as W
    from scripts.fetch import pacing as PC
    PC.mark_ok("wechat")
    calls = {"n": 0}
    def fake(kw):
        calls["n"] += 1
        return {"rows": [{"title": "增值税法解读", "date": "2026-12-20",
                          "url": "https://mp.weixin.qq.com/s?x=1", "account": "中国税务报"}]}
    monkeypatch.setattr(W, "_search_yuanbao_http", fake)
    FH._wechat_cache.clear()
    FH._wechat("增值税", {})
    FH._wechat("增值税", {})
    assert calls["n"] == 1
    FH._wechat_cache.clear()


def test_mof_timeout_is_fail_fast():
    """财政部源健康响应在 3 s 内，超时预算须收紧以便及时切 CDP 兜底。"""
    assert FH._MOF_TIMEOUT <= 9.0


def _docx_bytes(paras):
    import io
    import zipfile
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.'
           'openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras)
           + "</w:body></w:document>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_chinatax_default_supplements_policy_qa_and_cases(monkeypatch):
    """默认检索除七标签文件外，补充全库官方口径/政策问答/典型案例，并按标题剔除无关噪声。"""
    rows_by_label = {
        "": [
            {"id": "c5238227_1", "title": "关于碳排放权交易等适用增值税政策的执行口径",
             "url": "https://www.chinatax.gov.cn/chinatax/c102414/c5238227/content.html",
             "column": "新闻发布", "xxgk_aging": "全文有效"},
            {"id": "c5245218_1", "title": "碳排放权交易、核证自愿减排量交易适用什么增值税税目？",
             "url": "http://fgk.chinatax.gov.cn/zcfgk/c100024/c5245218/content.html",
             "column": "政策问答", "xxgk_aging": "全文有效"},
            {"id": "c5209910_1", "title": "破解碳排放交易“开票难” 助推绿色低碳发展——税务总局指导重庆税务探索解决碳排放配额交易开票难案例",
             "url": "http://www.chinatax.gov.cn/chinatax/c102421/c5209910/content.html",
             "column": "新闻发布", "xxgk_aging": "全文有效"},
            {"id": "c5221818_1", "title": "四川：借力税费优惠激活城市“无废细胞”",
             "url": "http://www.chinatax.gov.cn/chinatax/n810219/c5221818/content.html",
             "column": "新闻发布", "xxgk_aging": "全文有效"},
        ],
    }

    def fake_get(url, params=None, headers=None, timeout=None):
        class R:
            status_code = 200
            def json(self):
                return {"searchResultAll": {"total": 1,
                                            "searchTotal": rows_by_label.get(params.get("label"), [])}}
        return R()

    monkeypatch.setattr(FH.requests, "get", fake_get)
    rows, src = FH._chinatax("碳排放权交易")
    titles = [r["title"] for r in rows]
    assert src == "chinatax"
    assert any("执行口径" in t for t in titles) and any("开票难" in t for t in titles)
    assert not any("无废细胞" in t for t in titles), titles


def test_flk_default_search_is_exact_match(monkeypatch):
    """flk 默认精确检索（标题整串），显式 fuzzy 才用模糊，避免 50 条同名噪声。"""
    bodies = []

    def fake_post(url, json=None, headers=None, timeout=None):
        bodies.append(dict(json or {}))
        class R:
            status_code = 200
            def json(self):
                return {"rows": []}
        return R()

    monkeypatch.setattr(FH.requests, "post", fake_post)
    FH._flk("碳排放权交易管理暂行条例")
    FH._flk("碳排放权交易管理暂行条例", {"match": "fuzzy"})
    FH._flk("碳排放权交易管理暂行条例", {"match": "exact"})
    assert [b["searchType"] for b in bodies] == [1, 2, 1]


def test_chinatax_scope_title_filters_rows_by_title(monkeypatch):
    """显式 scope=title 时本地按标题过滤（上游 show=title 实测不生效），剔除全文命中的无关文章。"""
    noise = {"id": "c5221818_1", "title": "四川：借力税费优惠激活城市“无废细胞”",
             "url": "http://www.chinatax.gov.cn/chinatax/n810219/c5221818/content.html",
             "column": "新闻发布", "xxgk_aging": "全文有效"}

    def fake_get(url, params=None, headers=None, timeout=None):
        class R:
            status_code = 200
            def json(self):
                return {"searchResultAll": {"total": 1, "searchTotal": [noise]}}
        return R()

    monkeypatch.setattr(FH.requests, "get", fake_get)
    rows, _ = FH._chinatax("碳排放权交易", {"scope": "title"})
    assert rows == []
    rows_all, _ = FH._chinatax("碳排放权交易")
    assert len(rows_all) == 1


def test_fetch_source_confirmed_distinguishes_channel_failure_and_empty(monkeypatch):
    """纯 HTTP 取数回报上游是否应答：明确 0 条算已应答，异常/节流算通道失败需回退。"""
    monkeypatch.setattr(FH, "_chinatax", lambda kw, f=None: ([], "chinatax"))
    assert FH.fetch_source_confirmed("测试", "chinatax", {}) == ([], True)

    def boom(kw, f=None):
        raise RuntimeError("down")

    monkeypatch.setattr(FH, "_chinatax", boom)
    assert FH.fetch_source_confirmed("测试", "chinatax", {}) == ([], False)
    assert FH.fetch_source_confirmed("测试", "unknown_source", {}) == ([], False)


def test_flk_read_uses_official_docx_when_content_tree_skeleton(monkeypatch):
    """flk 详情 content 节点树仅骨架时，纯 HTTP 下载官方 docx 并解出正文。"""
    from scripts.fetch import pacing as PC
    PC.mark_ok("flk")
    detail = {"data": {"content": {"title": "第一章 总则", "content": "总则"}, "ossFile": {}}}
    docx = _docx_bytes(["第一条 为了规范碳排放权交易", "第二条 本条例适用于全国碳排放权交易市场"])

    def fake_json(method, url, **kw):
        if "flfgDetails" in url:
            return detail
        if "download/pc" in url:
            return {"data": {"url": "https://flkoss.example/doc.docx"}}
        raise AssertionError(url)

    class Bin:
        status_code = 200
        content = docx

    monkeypatch.setattr(FH, "_request_json", fake_json)
    monkeypatch.setattr(FH, "_request", lambda method, url, **kw: Bin())
    body = FH.fetch_read("flk", "https://flk.npc.gov.cn/detail.html?id=abc123")
    assert "第一条 为了规范碳排放权交易" in body and "第二条" in body

    class Empty:
        status_code = 200
        content = b""

    monkeypatch.setattr(FH, "_request", lambda method, url, **kw: Empty())
    assert FH.fetch_read("flk", "https://flk.npc.gov.cn/detail.html?id=abc123") == "总则"
    PC.mark_ok("flk")
