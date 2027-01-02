#!/usr/bin/env python3
"""Web 服务层：表单白名单校验、业务层调用、状态映射、工具/详情/健康/引导。"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch import web_bridge  # noqa: E402
from scripts.fetch.web_bridge import FetchResult # noqa: E402
from web import service as S  # noqa: E402


def test_parse_rejects_blank_keyword_and_bad_inputs():
    req, err = S.parse_search_form({"keyword": "  "})
    assert req is None and "请输入检索关键词" in err
    req, err = S.parse_search_form({"keyword": "增值税", "mode": "weird"})
    assert req is None and "检索模式" in err
    req, err = S.parse_search_form({"keyword": "增值税", "mode": "single", "source": "nope"})
    assert req is None and "数据源" in err
    req, err = S.parse_search_form({"keyword": "增值税", "mode": "single", "source": "flk", "date_from": "2024/01/01"})
    assert req is None and "日期" in err
    req, err = S.parse_search_form({"keyword": "增值税", "mode": "single", "source": "flk",
                                    "date_from": "2025-01-01", "date_to": "2024-01-01"})
    assert req is None and "不能晚于" in err
    req, err = S.parse_search_form({"keyword": "增值税", "mode": "single", "source": "flk", "status": "随便"})
    assert req is None and "筛选" in err


def test_valid_flk_filters_map_to_real_cli_flags(monkeypatch):
    calls = {}

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        calls.update(src=src, mode=mode, args=args, out=out, timeout=timeout)
        Path(out).write_text(
            '{"status":"ok","ok":true,"fetched_at":"2026-12-23T10:30:00+08:00","source":"flk","authority_tier":"T1",'
            '"rows":[{"title":"中华人民共和国增值税法","bbbs":"x","detailUrl":"https://flk.npc.gov.cn/detail2.html?id=x",'
            '"publishDate":"2024-12-25","effectiveDate":"2026-01-01","status":"有效","lawType":"法律","authority":"全国人大常委会"}]}',
            encoding="utf-8",
        )
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    form = {"keyword": "增值税", "mode": "single", "source": "flk",
            "status": "现行有效", "sort": "relevance",
            "date_from": "2024-01-01", "date_to": "2024-12-31"}
    out = S.search_from_form(form)
    assert calls["src"] == "flk" and calls["mode"] == "search"
    assert calls["args"] == ("增值税", "--status", "现行有效", "--sort", "relevance",
                             "--from", "2024-01-01", "--to", "2024-12-31")
    assert calls["out"]
    assert out["kind"] == "results" and out["ok"] is True
    assert out["rows"][0]["title"] == "中华人民共和国增值税法"
    assert out["filters"]["时效"] == "现行有效"
    assert out["filters"]["排序"] == "相关度"
    assert out["source_label"] == "国家法律法规数据库"


def test_non_flk_single_search_uses_limit_flag(monkeypatch):
    calls = {}

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        calls.update(src=src, mode=mode, args=args)
        Path(out).write_text('{"status":"ok","ok":true,"rows":[]}', encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    out = S.search_from_form({"keyword": "增值税", "mode": "single", "source": "chinatax", "n": "7"})
    assert calls["src"] == "chinatax" and calls["mode"] == "search"
    assert calls["args"] == ("增值税",)
    assert out["kind"] == "empty" and out["ok"] is True


def test_aggregate_uses_aggregator_and_tax_alias(monkeypatch):
    seen = {}

    def fake_fetch_all(keyword, sources=None, n=10, timeout=120):
        seen.update(keyword=keyword, sources=sources, n=n, timeout=timeout)
        return {
            "mode": "aggregate", "keyword": keyword, "total": 1,
            "rows": [{"source": "flk", "authority_tier": "T1", "title": "增值税法",
                      "detailUrl": "https://flk.npc.gov.cn/detail2.html?id=x", "publishDate": "2024-12-25"}],
            "ok_sources": ["flk"], "failed_sources": ["wechat"], "source_summary": {"flk": 1},
        }

    monkeypatch.setattr(S.aggregator, "fetch_all", fake_fetch_all)
    out = S.search_from_form({"keyword": "留抵退税", "mode": "aggregate", "n": "10"})
    assert seen["keyword"] == "留抵退税" and seen["n"] == 10 and "local_tax" not in (seen["sources"] or [])
    assert out["kind"] == "results" and out["ok"] is True
    assert out["tax"]["type"] == "增值税" and out["tax"]["matched_alias"] == "留抵退税"
    assert out["rows"][0]["source"] == "flk"
    assert out["ok_sources"] == ["flk"] and out["failed_sources"] == ["wechat"]
    assert out["total"] == 1


def test_shell_unavailable_maps_to_friendly_error_and_diagnosis(monkeypatch):
    S._last_diagnosis = ""

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        return FetchResult(src, mode, 10, {"status": "shell_unavailable"})

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    out = S.search_from_form({"keyword": "增值税", "mode": "single", "source": "chinatax"})
    assert out["kind"] == "error" and out["ok"] is False and out["retry"] is True
    assert "数据源未连接" in out["message"] and "启动.bat" in out["message"]
    assert "数据源未连接" in S._last_diagnosis


def test_single_search_timeout_and_empty(monkeypatch):
    def timeout_fetch(src, mode, *args, out=None, timeout=120, **kw):
        return FetchResult(src, mode, 9, {})

    monkeypatch.setattr(S.web_bridge, "fetch", timeout_fetch)
    out = S.search_from_form({"keyword": "增值税", "mode": "single", "source": "flk"})
    assert out["kind"] == "error" and "超时" in out["message"]

    def empty_fetch(src, mode, *args, out=None, timeout=120, **kw):
        Path(out).write_text('{"status":"empty_confirmed","ok":true,"rows":[]}', encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "empty_confirmed"})

    monkeypatch.setattr(S.web_bridge, "fetch", empty_fetch)
    out2 = S.search_from_form({"keyword": "不存在", "mode": "single", "source": "flk"})
    assert out2["kind"] == "empty" and out2["ok"] is True and "0 条" in out2["message"]


def test_single_search_reranks_by_keyword_relevance(monkeypatch):
    """单源（非 flk）须按关键词相关度重排：双词共现的相关件先于只命中一词的无关件（对标 chinatax 70 条实况）。

    chinatax 站点对「离岸信托 个人所得税」做模糊/拆解匹配，70 条按站点自身顺序返回，大量只命中
    「个人所得税」却没「离岸信托」的无关件居前三页。服务层须复用聚合层 sort_rows 做相关度重排，
    把双词共现的相关件提到最前；flk 源已在站点端按 --sort relevance 排序，须排除以免重复处理。
    """
    import json as _json
    rows = [
        {"title": "个人所得税综合所得汇算清缴管理办法", "url": "https://a.cn/1"},
        {"title": "个人所得税专项附加扣除暂行办法", "url": "https://a.cn/2"},
        {"title": "个人所得税代扣代缴申报办法", "url": "https://a.cn/3"},
        {"title": "关于离岸信托个人所得税有关征管问题的公告", "url": "https://a.cn/4"},
        {"title": "个人所得税年度汇算清缴有关问题的公告", "url": "https://a.cn/5"},
    ]

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        Path(out).write_text(_json.dumps({"status": "ok", "ok": True, "rows": rows}), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    out = S.search_from_form({"keyword": "离岸信托 个人所得税", "mode": "single", "source": "chinatax"})
    titles = [r["title"] for r in out["rows"]]
    assert titles[0] == "关于离岸信托个人所得税有关征管问题的公告", titles


def test_single_search_flk_preserves_site_relevance_order(monkeypatch):
    """flk 源已在站点端按 --sort relevance 排序，服务层须保留站点顺序，不二次重排。"""
    import json as _json
    rows = [
        {"title": "中华人民共和国增值税法", "url": "https://flk.cn/1"},
        {"title": "中华人民共和国增值税法实施条例", "url": "https://flk.cn/2"},
    ]

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        Path(out).write_text(_json.dumps({"status": "ok", "ok": True, "rows": rows}), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    out = S.search_from_form({"keyword": "增值税", "mode": "single", "source": "flk"})
    titles = [r["title"] for r in out["rows"]]
    assert titles == ["中华人民共和国增值税法", "中华人民共和国增值税法实施条例"], titles


def test_single_search_three_sources_pass_sort_and_skip_re_sort(monkeypatch):
    """三源排序由源端 --sort（ranking.py SORT_CHOICES；ctaxnews date 官方透传）完成：
    服务层须透传且不得二次重排覆盖。"""
    import json as _json
    rows = [
        {"title": "增值税解读一", "url": "https://s.cn/1"},
        {"title": "增值税解读二", "url": "https://s.cn/2"},
    ]
    calls = []

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        calls.append((src, mode, args))
        Path(out).write_text(_json.dumps({"status": "ok", "ok": True, "rows": rows}), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    def boom(*a, **kw):
        raise AssertionError("源端已按 --sort 排序，服务层不得二次重排")

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    monkeypatch.setattr(S.aggregator, "sort_rows", boom)
    for source in ("ctaxnews", "shui5", "wechat"):
        calls.clear()
        out = S.search_from_form({"keyword": "增值税", "mode": "single", "source": source,
                                  "sort": "relevance"})
        assert calls and calls[0][2] == ("增值税", "--sort", "relevance"), source
        assert [r["url"] for r in out["rows"]] == ["https://s.cn/1", "https://s.cn/2"], source
        assert out["filters"]["排序"] == "相关度", source
    # ctaxnews date 官方透传档同样透传 --sort date 且不二次重排
    calls.clear()
    out = S.search_from_form({"keyword": "增值税", "mode": "single", "source": "ctaxnews",
                              "sort": "date"})
    assert calls and calls[0][2] == ("增值税", "--sort", "date"), "ctaxnews"
    assert [r["url"] for r in out["rows"]] == ["https://s.cn/1", "https://s.cn/2"]
    assert out["filters"]["排序"] == "发布日期↓"


def test_single_search_chinatax_category_keeps_site_order(monkeypatch):
    """chinatax 显式 --sort category 时尊重站点原生排序，不再二次重排。"""
    import json as _json
    rows = [
        {"title": "个人所得税综合所得汇算清缴管理办法", "url": "https://a.cn/1"},
        {"title": "关于离岸信托个人所得税有关征管问题的公告", "url": "https://a.cn/4"},
    ]

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        assert args == ("离岸信托 个人所得税", "--sort", "category"), args
        Path(out).write_text(_json.dumps({"status": "ok", "ok": True, "rows": rows}), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    def boom(*a, **kw):
        raise AssertionError("显式 category 排序不得被相关度重排覆盖")

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    monkeypatch.setattr(S.aggregator, "sort_rows", boom)
    out = S.search_from_form({"keyword": "离岸信托 个人所得税", "mode": "single",
                              "source": "chinatax", "sort": "category"})
    assert [r["url"] for r in out["rows"]] == ["https://a.cn/1", "https://a.cn/4"]


def test_tool_qrefund_builds_flags_and_reads_payload(monkeypatch):
    calls = {}

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        calls.update(src=src, mode=mode, args=args, out=out)
        Path(out).write_text(
            '{"status":"ok","ok":true,"service":"qrefund","title":"出口退税率查询",'
            '"url":"https://hd.chinatax.gov.cn/x","resultText":"征税税率 9%","tables":[{"rows":["a | b"]}],'
            '"filled":["code","name"],"diagnosis":"以官方页面为准"}',
            encoding="utf-8",
        )
        return FetchResult("chinatax", mode, 0, {"status": "ok"})

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    out = S.run_tool("qrefund", {"code": "0101210010", "goods_name": "野马"})
    assert calls["src"] == "qrefund" and calls["mode"] == "query"
    assert calls["args"] == ("--code", "0101210010", "--name", "野马")
    assert out["ok"] is True and out["data"]["resultText"] == "征税税率 9%"
    bad = S.run_tool("unknown", {})
    assert bad["ok"] is False and "未知工具" in bad["message"]
    bad2 = S.run_tool("q12366", {"question": "x" * 300})
    assert bad2["ok"] is False and "过长" in bad2["message"]


def test_tool_qrefund_accepts_renamed_form_field(monkeypatch):
    """表单字段改名避开 htmx 4 的 form.name 遮蔽后，CLI --name 仍须正确透传。"""
    calls = {}

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        calls["args"] = args
        Path(out).write_text('{"status":"ok","ok":true,"tables":[]}', encoding="utf-8")
        return FetchResult("qrefund", mode, 0, {"status": "ok"})

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    S.run_tool("qrefund", {"code": "0101210010", "goods_name": "野马"})
    assert calls["args"] == ("--code", "0101210010", "--name", "野马")


def test_tool_open_mode_has_no_flags(monkeypatch):
    calls = {}

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        calls.update(src=src, mode=mode, args=args)
        Path(out).write_text('{"status":"ok","ok":true,"service":"qetax","inputs":[{"tag":"INPUT"}]}', encoding="utf-8")
        return FetchResult("chinatax", mode, 0, {"status": "ok"})

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    out = S.run_tool("qetax", {})
    assert calls == {"src": "qetax", "mode": "open", "args": ()}
    assert out["ok"] is True and out["data"]["service"] == "qetax"


def test_fetch_detail_reads_and_joins_flk_content(monkeypatch):
    from scripts.fetch import fast_http

    monkeypatch.setattr(fast_http, "fetch_read", lambda source, url: "")
    calls = {}

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        calls.update(src=src, mode=mode, args=args, timeout=timeout)
        Path(out).write_text(
            '{"status":"ok","ok":true,"meta":{"title":"中华人民共和国增值税法"},"content":['
            '{"level":1,"t":"第一章 总则","c":"第一条 在中华人民共和国境内销售货物。"},'
            '{"level":1,"t":"第二章","c":"第二条 增值税税率。"}]}',
            encoding="utf-8",
        )
        return FetchResult("flk", mode, 0, {"status": "ok"})

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    info = S.fetch_detail("flk", "https://flk.npc.gov.cn/detail2.html?id=x",
                          {"title": "中华人民共和国增值税法", "doc_no": "主席令第四十一号", "status": "valid"})
    assert calls["src"] == "flk" and calls["mode"] == "read" and calls["args"] == ("https://flk.npc.gov.cn/detail2.html?id=x",)
    assert info["read_ok"] is True
    assert "第一条 在中华人民共和国境内销售货物。" in info["body"]
    assert "第二条 增值税税率。" in info["body"]
    assert info["title"] == "中华人民共和国增值税法"


def test_fetch_detail_defers_http_source_eligibility_to_adapter(monkeypatch):
    from types import SimpleNamespace

    from scripts.fetch import fast_http

    url = "https://example.test/original"
    body = "正文测试" * 30
    monkeypatch.setattr(fast_http, "_HTTP_READ_SOURCES", ("local_tax",))
    monkeypatch.setattr(fast_http, "_request", lambda *args, **kwargs: SimpleNamespace(
        status_code=200, apparent_encoding="utf-8", text=f"<p>{body}</p>",
    ))

    def unexpected_bridge(*args, **kwargs):
        pytest.fail("HTTP 已读取到正文，不应回退到子进程")

    monkeypatch.setattr(S.web_bridge, "fetch", unexpected_bridge)
    info = S.fetch_detail("local_tax", url)
    assert info["read_ok"] and info["body"] == body


def test_fetch_detail_rejects_bad_url_and_maps_read_failure(monkeypatch):
    from scripts.fetch import fast_http

    monkeypatch.setattr(fast_http, "fetch_read", lambda source, url: "")
    def bad_fetch(src, mode, *args, out=None, timeout=120, **kw):
        return FetchResult(src, mode, 10, {"status": "shell_unavailable"})

    monkeypatch.setattr(S.web_bridge, "fetch", bad_fetch)
    bad = S.fetch_detail("flk", "javascript:alert(1)", {"title": "x"})
    assert bad["read_ok"] is False and "无效" in bad["read_message"]
    fail = S.fetch_detail("chinatax", "https://www.chinatax.gov.cn/a", {"title": "x"})
    assert fail["read_ok"] is False and "数据源未连接" in fail["read_message"]
    assert fail["title"] == "x"


def test_probe_shell_requires_real_cdp_handshake(monkeypatch):
    """仅 /json/version 200 不足以判定取数可用；握手失败必须报未连接。"""
    monkeypatch.delenv("TAX_CDP_ENDPOINT", raising=False)

    class _Resp:
        status = 200

        def read(self):
            return b'{"Browser":"Edg/159","webSocketDebuggerUrl":"ws://127.0.0.1:9333/devtools/browser/x"}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(S.urllib.request, "urlopen", lambda *a, **kw: _Resp())
    monkeypatch.setattr(S.web_bridge, "cdp_handshake_ok",
                        lambda timeout=3.0: (False, "CDP 连接失败：握手超时"))
    p = S.probe_shell(timeout=0.1)
    assert p["ok"] is False and "握手" in p["message"]

    monkeypatch.setattr(S.web_bridge, "cdp_handshake_ok", lambda timeout=3.0: (True, ""))
    ok = S.probe_shell(timeout=0.1)
    assert ok["ok"] is True and "9333" in ok["endpoint"]


def test_cdp_handshake_ok_runs_engine_in_subprocess(monkeypatch):
    """数据桥以子进程复用 _engine，Web 进程不持有 Playwright 连接。"""
    seen = {}

    def fake_run(argv, cwd, timeout=None):
        seen.update(argv=argv, cwd=str(cwd), timeout=timeout)
        return 0, "", ""

    monkeypatch.setattr(web_bridge, "_run", fake_run)
    ok, reason = web_bridge.cdp_handshake_ok(timeout=2.5)
    assert ok is True and reason == ""
    assert seen["argv"][0] == "-c" and "_engine.check_handshake(timeout=2.5)" in seen["argv"][1]
    assert seen["cwd"].endswith("tax-analysis-skill") or Path(seen["cwd"]) == ROOT
    assert seen["timeout"] == 7

    monkeypatch.setattr(web_bridge, "_run", lambda *a, **kw: (1, "", "ShellNotReady: 握手超时\n"))
    ok, reason = web_bridge.cdp_handshake_ok(timeout=1.0)
    assert ok is False and "握手超时" in reason


def test_probe_shell_and_health(monkeypatch):
    monkeypatch.delenv("TAX_CDP_ENDPOINT", raising=False)

    def refuse(*a, **kw):
        raise OSError("refused")

    monkeypatch.setattr(S.urllib.request, "urlopen", refuse)
    p = S.probe_shell(timeout=0.1)
    assert p["ok"] is False and "未连接" in p["message"] and "9333" in p["endpoint"]
    monkeypatch.setattr(S, "probe_shell", lambda timeout=2.0: {"ok": True, "endpoint": "http://127.0.0.1:9333", "cdp": "Chrome/1", "message": "已连接"})
    monkeypatch.setattr(S.web_bridge, "list_sources", lambda: ["chinatax", "flk", "qrefund"])
    S._last_diagnosis = "某次诊断"
    h = S.health()
    assert h["ok"] is True and h["sources"] == ["chinatax", "flk", "qrefund"]
    assert h["last_diagnosis"] == "某次诊断"
    assert h["checked_at"]


def test_guidance_plan_maps_six_axes_and_defaults():
    p = S.guidance_plan("norm_text", "增值税")
    assert p["mode"] == "single" and p["source"] == "flk" and p["keyword"] == "增值税"
    assert S.guidance_plan("policy_doc", "增值税")["mode"] == "aggregate"
    assert S.guidance_plan("status_check", "增值税法")["source"] == "flk"
    assert S.guidance_plan("official_guidance", "申报")["source"] == "chinatax"
    assert S.guidance_plan("practice_view", "清算")["source"] == "shui5"
    assert "出口退税率" in S.guidance_plan("data_point", "0101210010")["hint"]
    assert S.guidance_plan("norm_text", "   ")["keyword"] == "增值税"
    with pytest.raises(ValueError):
        S.guidance_plan("unknown", "增值税")


def test_cdp_source_from_form_falls_back_for_mof(monkeypatch):
    """财政部 HTTP 失败时由 CDP 适配源兜底，返回统一 outcome。"""
    from scripts.aggregate import aggregator as A
    monkeypatch.setattr(A, "fetch_group", lambda kw, sources, timeout=120: {
        "rows": [{"title": "财政部增值税公告", "source": "mof", "url": "https://szs.mof.gov.cn/a.htm"}]})
    out = S.cdp_source_from_form({"keyword": "增值税", "mode": "aggregate"}, "mof")
    assert out is not None and out["ok_sources"] == ["mof"] and len(out["rows"]) == 1


def test_summary_block_shows_pending_source_chip():
    """后台仍在取数的源显示「检索中」，避免用户误以为源失效。"""
    from web.ui.blocks import results as R
    from fasthtml.common import to_xml
    html = to_xml(R._summary_block({"total": 0, "source_summary": {}, "failed_sources": []},
                                   job="", pending=["mof"]))
    assert "财政部：检索中" in html
    assert "&lt;span" not in html and "&quot;source-chip&quot;" not in html
    assert html.count('class="source-chip"') == 1
