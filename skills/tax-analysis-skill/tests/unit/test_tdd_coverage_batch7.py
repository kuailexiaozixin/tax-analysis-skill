#!/usr/bin/env python3
"""TDD 全覆盖补测批次七：CDP 引擎、税收条约解析、HTTP 通道、聚合/排序/契约剩余分支。"""
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.aggregate import aggregator as agg  # noqa: E402
from scripts.aggregate import cross_source as cs  # noqa: E402
from scripts.aggregate import structured_text as stext  # noqa: E402
from scripts.contracts import acceptance_contracts as acc  # noqa: E402
from scripts.contracts import architecture_contracts as ac  # noqa: E402
from scripts.core import config as cfg  # noqa: E402
from scripts.fetch import _engine as engine  # noqa: E402
from scripts.fetch import fast_http as fh  # noqa: E402
from scripts.fetch import pacing as pace  # noqa: E402
from scripts.fetch import web_bridge as wb  # noqa: E402
from scripts.quality import browser as qb  # noqa: E402
from scripts.quality import runner as qr  # noqa: E402
from scripts import contract_checks as K  # noqa: E402
from search_source.chinatax import rows as ct_rows  # noqa: E402
from search_source.chinatax import treaty as treaty  # noqa: E402
from search_source.chinatax import preference as pref  # noqa: E402
from search_source.wechat import fetch as wechat  # noqa: E402


class _Resp:
    status = 200

    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.payload


# ============================================================================
# scripts/fetch/_engine.py
# ============================================================================

def test_engine_handshake_and_reachable(monkeypatch):
    monkeypatch.setattr(engine, "_connect", lambda timeout=20.0: object())
    assert engine.check_handshake(0.1) == (True, "")

    def boom(timeout=20.0):
        raise OSError("connect boom")

    monkeypatch.setattr(engine, "_connect", boom)
    ok, msg = engine.check_handshake(0.1)
    assert ok is False and msg.startswith("OSError: connect boom")

    monkeypatch.setattr(engine, "_endpoint", lambda: "http://127.0.0.1:9333")
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _Resp(b""))
    assert engine._shell_reachable() is True

    def down(*a, **k):
        raise OSError("endpoint down")

    monkeypatch.setattr("urllib.request.urlopen", down)
    assert engine._shell_reachable() is False


def test_engine_connect_success_reset_and_failure(monkeypatch):
    # (a) 连接断开且 is_connected 抛错 → 重置单例后重连同源新浏览器
    class BrokenBrowser:
        def is_connected(self):
            raise RuntimeError("ws closed")

    class NewBrowser:
        def is_connected(self):
            return True

    new_browser = NewBrowser()
    fake_pw = NS(chromium=NS(connect_over_cdp=lambda ep, timeout: new_browser))
    monkeypatch.setattr(engine, "_browser", BrokenBrowser())
    monkeypatch.setattr(engine, "_pw", fake_pw)
    monkeypatch.setattr(engine, "_endpoint", lambda: "http://127.0.0.1:9333")
    monkeypatch.setattr(engine, "_shell_reachable", lambda: True)
    assert engine._connect() is new_browser

    # (b) 首次建连（_pw 为 None，经 playwright 惰性导入）→ connect_over_cdp 失败 → ShellNotReady
    fake_sync = NS(sync_playwright=lambda: NS(start=lambda: fake_pw))
    monkeypatch.setitem(sys.modules, "playwright", NS(sync_api=fake_sync))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", fake_sync)
    monkeypatch.setattr(engine, "_browser", None)
    monkeypatch.setattr(engine, "_pw", None)

    def fail_connect(ep, timeout):
        raise RuntimeError("handshake timeout")

    fake_pw_bad = NS(chromium=NS(connect_over_cdp=fail_connect))
    fake_sync_bad = NS(sync_playwright=lambda: NS(start=lambda: fake_pw_bad))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", fake_sync_bad)
    monkeypatch.setitem(sys.modules, "playwright", NS(sync_api=fake_sync_bad))
    with pytest.raises(engine.ShellNotReady, match="CDP 连接失败"):
        engine._connect()


def test_engine_shutdown_ready_and_stop_error(monkeypatch):
    class PW:
        def stop(self):
            raise RuntimeError("stop failed")

    monkeypatch.setattr(engine, "_pw", PW())
    monkeypatch.setattr(engine, "_browser", object())
    monkeypatch.setattr(engine, "_anchor", object())
    monkeypatch.setattr(engine, "_worker", object())
    engine._shutdown()
    assert engine._pw is None and engine._browser is None
    assert engine._anchor is None and engine._worker is None


def test_engine_ensure_pages_reuse_and_new_worker(monkeypatch):
    class Page:
        def __init__(self, worker=False, raise_eval=False, raise_flag=False):
            self.worker = worker
            self.raise_eval = raise_eval
            self.raise_flag = raise_flag

        def is_closed(self):
            return False

        def evaluate(self, js, *a):
            if self.raise_eval:
                raise RuntimeError("stale context")
            if "__tax_worker" in js:
                if self.raise_flag:
                    raise RuntimeError("flag set failed")
                return self.worker
            return None

    class Ctx:
        def __init__(self, pages):
            self.pages = pages

        def new_page(self):
            p = Page(raise_flag=True)
            self.pages.append(p)
            return p

    anchor = Page()
    stale = Page(raise_eval=True)
    good = Page(worker=True)
    ctx = Ctx([anchor, stale, good])
    monkeypatch.setattr(engine, "_connect", lambda timeout=20.0: NS(contexts=[ctx]))
    monkeypatch.setattr(engine, "_anchor", anchor)
    monkeypatch.setattr(engine, "_worker", None)
    monkeypatch.setattr(engine, "visible_hwnds", lambda: [])
    monkeypatch.setattr(engine, "hide_new", lambda before: None)
    assert engine._ensure_pages() is good

    # 无可复用 worker：新建页 + 写标记失败吞掉（153 pass）
    ctx2 = Ctx([anchor, stale])
    monkeypatch.setattr(engine, "_connect", lambda timeout=20.0: NS(contexts=[ctx2]))
    monkeypatch.setattr(engine, "_worker", None)
    got = engine._ensure_pages()
    assert got in ctx2.pages and got not in (anchor, stale)

    # page()：_ensure_pages 抛 ShellNotReady 原样上抛（162）
    def not_ready():
        raise engine.ShellNotReady("not ready")

    monkeypatch.setattr(engine, "_ensure_pages", not_ready)
    with pytest.raises(engine.ShellNotReady, match="not ready"):
        engine.page()


def test_engine_page_primitives_error_paths(monkeypatch):
    class PgWaitBoom:
        def goto(self, url, wait_until=None, timeout=None):
            return NS(status=200)

        def wait_for_timeout(self, ms):
            raise RuntimeError("wait failed")

    monkeypatch.setattr(engine, "_ensure_pages", lambda: PgWaitBoom())
    assert engine.navigate("https://x", wait_ms=10) == 200  # 197 pass

    class Keyboard:
        @staticmethod
        def press(key):
            raise RuntimeError("press failed")

    class PgPressBoom:
        keyboard = Keyboard()

    monkeypatch.setattr(engine, "_ensure_pages", lambda: PgPressBoom())
    engine.press("Enter")  # 223 pass

    class PgLoadBoom:
        def wait_for_load_state(self, *a, **k):
            raise RuntimeError("load failed")

        def wait_for_timeout(self, ms):
            raise AssertionError("wait_ms=0 不应等待")

    pg = PgLoadBoom()
    monkeypatch.setattr(engine, "last_page", lambda: pg)
    assert engine.settle_load(timeout_ms=10, wait_ms=0) is pg  # 248 pass

    class PgEvalBoom:
        def evaluate(self, fn, *a):
            raise ValueError("bad evaluate")

    monkeypatch.setattr(engine, "_ensure_pages", lambda: PgEvalBoom())
    with pytest.raises(ValueError, match="bad evaluate"):
        engine.evaluate("js")  # 非页丢失异常原样抛出（270）


def test_engine_run_inpage_without_arg_and_capture(monkeypatch):
    monkeypatch.setattr(engine, "navigate", lambda *a, **k: 200)
    monkeypatch.setattr(engine, "evaluate", lambda fn, *a: ("ok", fn, a))
    assert engine.run_inpage("https://e", "js") == ("ok", "js", ())  # 303

    cap = engine.capture(r"search", max_items=2, max_body=5)
    # 非 JSON 响应 → 截断 text（329）
    r1 = NS(request=NS(method="GET"), url="https://x/search?a=1", status=200,
            headers={"content-type": "text/plain"})
    r1.text = lambda: "abcdefgh"
    cap._handler(r1)
    assert cap.items[0]["text"] == "abcde"

    # JSON 响应但 .json() 抛错 → 331 pass，仅记 url/status
    r2 = NS(request=NS(method="GET"), url="https://x/search?b=1", status=200,
            headers={"content-type": "application/json"})
    r2.json = lambda: (_ for _ in ()).throw(RuntimeError("bad json"))
    cap._handler(r2)
    assert "json" not in cap.items[1]

    # 顶层属性访问抛错 → 外层 except 吞掉（335）
    class BadResp:
        @property
        def request(self):
            raise RuntimeError("broken response")

    before = len(cap.items)
    cap._handler(BadResp())
    assert len(cap.items) == before

    # __enter__/__exit__：off 抛错被吞（347）
    class Pg:
        def __init__(self):
            self.on_events = []

        def on(self, ev, fn):
            self.on_events.append(ev)

        def off(self, ev, fn):
            raise RuntimeError("off failed")

    pg = Pg()
    monkeypatch.setattr(engine, "_ensure_pages", lambda: pg)
    with engine.capture() as cap2:
        assert pg.on_events == ["response"]
    assert cap2._pg is pg


# ============================================================================
# search_source/chinatax/treaty.py
# ============================================================================

def _tcell(text, links=None):
    return {"text": text, "links": links or []}


def test_treaty_parser_skip_and_updated_fallback():
    html = ("<html><head><meta name='x' content='y'><script>var a = 1;</script>"
            "<style>.x{color:red}</style></head><body>"
            "<strong>税收条约一览表</strong>"
            "<table><tr><th>国家或地区</th><th>签署</th><th>生效</th><th>执行</th></tr>"
            "<tr><td>美国</td><td>1984年4月30日</td><td>1986年11月21日</td><td>1987年1月1日</td></tr>"
            "</table><p>Updated: 2026-01-02</p></body></html>")
    parsed = treaty._parse_html(html)
    assert parsed["updated"] == "2026-01-02"  # 无 meta 生成时间 → 回退正文 Updated 抽取
    assert parsed["tables"] and parsed["links"] == []


def test_treaty_classify_stage_and_date_row_filters():
    assert treaty._classify_table("国际运输收入（海运）", "项目 依据") == "transport_sea"
    assert treaty._classify_table("国际运输收入", "项目 依据") == "transport"
    assert treaty._classify_table("其他栏目", "某表头") == "other"
    assert treaty._classify_table("避免双重征税协定", "国家或地区") == "dta"

    assert treaty._stage("", "2024-01-01", "", "") == ("effective_pending_applicable", "valid")
    assert treaty._stage("", "", "", "") == ("unknown", "unknown")

    assert treaty._parse_date_row([_tcell("a")], "dta", 0, "", treaty.WWW) is None
    assert treaty._parse_date_row(
        [_tcell("1"), _tcell("A"), _tcell("B"), _tcell("C")], "dta", 0, "", treaty.WWW) is None
    assert treaty._parse_date_row(
        [_tcell("美国"), _tcell("x"), _tcell("y"), _tcell("z")], "dta", 0, "", treaty.WWW) is None


def test_treaty_column_rows_table_kinds_and_pdf_kind():
    tables = [
        {"heading": "空表", "has_child": False, "rows": []},
        {"heading": "注：说明", "has_child": False, "rows": [[_tcell("注：这是一段说明文字")]]},
        {"heading": "其他栏目", "has_child": False, "rows": [[_tcell("美国"), _tcell("无日期")]]},
        {"heading": "避免双重征税协定", "has_child": False, "rows": [
            [_tcell("国家或地区"), _tcell("签署"), _tcell("生效"), _tcell("执行")],
            [_tcell("美国"), _tcell("1984年4月30日"), _tcell("1986年11月21日"), _tcell("1987年1月1日")],
        ]},
    ]
    rows, notes = treaty._column_rows({"tables": tables, "base_url": treaty.WWW})
    assert len(rows) == 1 and rows[0]["country"].startswith("美国")
    assert len(notes) == 1 and "说明" in notes[0]["text"]
    assert treaty._pdf_kind("普通说明文件") == ("other", "unknown")


def test_treaty_fetch_mod_resolution(monkeypatch):
    fake_main = NS(SOURCE=treaty.SOURCE, _INP_SEARCH="js")
    monkeypatch.setitem(sys.modules, "__main__", fake_main)
    assert treaty._fetch_mod() is fake_main

    monkeypatch.setitem(sys.modules, "__main__", NS(SOURCE="other"))
    fake_fetch = NS(_INP_SEARCH="js2")
    monkeypatch.setitem(sys.modules, "fetch", fake_fetch)
    assert treaty._fetch_mod() is fake_fetch


def test_treaty_announcements_filters_and_read_error(monkeypatch):
    from scripts.core._common import FetchError

    base_rows = [
        {"url": "", "title": "无链接公告"},
        {"url": "https://x/1", "title": "新加坡协定生效执行公告", "status": "valid",
         "uid": "u1", "doc_no": "国家税务总局公告2020年第1号"},
        {"url": "https://x/2", "title": "新加坡安排生效执行公告", "status": "valid", "uid": "u2"},
    ]

    def read_boom(url, max_len):
        raise FetchError("network_error", "detail failed")

    fm = NS(_INP_SEARCH="s", _INP_DOC="d", FILE_LABELS=[], SEARCH_API="https://x/api",
            SITE_CODE="bm29000002", SORT_ORDERBY={"date": "1", "relevance": "5"},
            _read_driver=read_boom)
    monkeypatch.setattr(treaty, "_fetch_mod", lambda: fm)
    monkeypatch.setattr(treaty, "eng", NS(
        ShellNotReady=RuntimeError, navigate=lambda *a, **k: None,
        evaluate=lambda fn, cfg: {"rows": [dict(r) for r in base_rows]}))
    d = treaty.fetch_announcements("新加坡 生效执行", limit=1)
    assert d["status"] == "ok" and len(d["rows"]) == 1
    row = d["rows"][0]
    assert row["body_length"] == 0 and row["content_level"] == "empty"
    assert row["doc_number"] == "2020年第1号"

    chain = treaty._date_chain("双方于2020年1月1日在北京签署，2020年5月1日完成国内法律程序2021年3月1日生效。")
    assert chain["signed"] == "2020-01-01"
    assert chain["domestic_procedures"] == "2021-03-01"


# ============================================================================
# scripts/fetch/fast_http.py 剩余分支
# ============================================================================

def test_fast_http_chinatax_and_mof_branches(monkeypatch):
    import requests

    seq = {"n": 0}

    def fake_json(method, url, **kw):
        seq["n"] += 1
        if seq["n"] == 1:
            raise requests.RequestException("first label down")
        return {"searchResultAll": {"searchTotal": [
            {"title": "增值税政策", "url": "https://x/1", "xxgk_aging": "现行有效"}]}}

    monkeypatch.setattr(fh, "_request_json", fake_json)
    rows, src = fh._chinatax("增值税")
    assert src == "chinatax" and rows and rows[0]["title"] == "增值税政策"

    mseq = {"n": 0}

    def fake_request(method, url, **kw):
        mseq["n"] += 1
        if mseq["n"] == 1:
            return NS(text='<a href="https://szs.mof.gov.cn/zhengcefabu/t20240101_1.htm">'
                           '增值税政策通知</a>')
        raise requests.RequestException("channel two down")

    monkeypatch.setattr(fh, "_request", fake_request)
    mrows, msrc = fh._mof("增值税")
    assert msrc == "mof" and len(mrows) == 1 and mrows[0]["title"] == "增值税政策通知"


def test_fast_http_fetch_read_blocked_and_short_body(monkeypatch):
    monkeypatch.setattr(fh, "PC", NS(acquire=lambda site: False, cooldown_left=lambda site: 0.0,
                                     mark_blocked=lambda *a, **k: None))
    assert fh.supports_http_read("flk") is True
    assert fh.fetch_read("flk", "https://flk.npc.gov.cn/detail?id=abc") == ""  # 235

    monkeypatch.setattr(fh, "PC", NS(acquire=lambda site: True, cooldown_left=lambda site: 0.0,
                                     mark_blocked=lambda *a, **k: None))
    assert fh.supports_http_read("chinatax") is True
    monkeypatch.setattr(fh, "_request", lambda *a, **k: NS(
        status_code=200, apparent_encoding="utf-8", text="<html><body>404 not found</body></html>"))
    assert fh.fetch_read("chinatax", "https://x/a.html") == ""  # 266（过短/404 壳页不冒充正文）


# ============================================================================
# 小模块剩余分支：rows / config / structured_text / aggregator / pacing / acceptance
# ============================================================================

def test_chinatax_rows_arr_list_filter():
    assert ct_rows._arr(["增值税", "", None, "所得税"]) == ["增值税", "所得税"]
    assert ct_rows._arr(" 增值税 ") == ["增值税"]
    assert ct_rows._arr(None) == []


def test_config_pick_shell_port_guard_and_exhausted(monkeypatch):
    with pytest.raises(ValueError, match="需要注入"):
        cfg.pick_shell_port()
    monkeypatch.delenv("TAX_CDP_ENDPOINT", raising=False)
    got = cfg.pick_shell_port(preferred=3000, span=2,
                              reusable=lambda p: (False, ""), in_use=lambda p: True)
    assert got == (3000, False)


def test_structured_text_blank_lines_skipped():
    secs = stext.split_articles("第一条 增值税规定\n\n第二条 其他规定")
    assert len(secs) == 2 and secs[0]["type"] == "article"
    assert [s["no"] for s in secs] == ["第一条", "第二条"]


def test_aggregator_merge_upgrade_rel_and_normalize():
    class BadStr:
        def __str__(self):
            raise ValueError("bad url")

    assert agg.dedup_key_url(BadStr()) == ""

    rows = [
        {"source": "wechat", "title": "同一政策通知", "doc_no": "财税〔2024〕1号", "authority_tier": "T4"},
        {"source": "chinatax", "title": "同一政策通知", "doc_no": "财税〔2024〕1号", "authority_tier": "T1"},
    ]
    merged = agg.merge_rows(rows)
    assert len(merged) == 1 and merged[0]["source"] == "chinatax"
    assert merged[0]["provenance"]["sources"] == ["wechat", "chinatax"]

    assert agg._common_rel({"title": "无关标题", "snippet": "包含增值税优惠"}, ["增值税"]) == 1

    out = agg.normalize_rows(["not-a-dict", {"title": "t"}], "flk")
    assert len(out) == 1 and out[0]["source"] == "flk"


def test_pacing_acquire_blocked_else_and_deadline(monkeypatch):
    monkeypatch.setattr(pace, "_blocked", {})
    monkeypatch.setattr(pace, "_last_at", {})

    # 加锁窗口内阻塞态被置位 → else 分支返回 False（50）
    seq = iter([0.0, 0.0, -1.0])
    monkeypatch.setattr(pace.time, "monotonic", lambda: next(seq))
    assert pace.acquire("siteA") is False

    # 等待超过 deadline → 返回 False（52）
    monkeypatch.setattr(pace, "_blocked", {})
    monkeypatch.setattr(pace, "_last_at", {})
    monkeypatch.setitem(pace.MIN_INTERVAL, "siteB", 1.0)
    seq2 = iter([0.0, 0.0, 0.0, 100.0])
    monkeypatch.setattr(pace.time, "monotonic", lambda: next(seq2))
    assert pace.acquire("siteB", timeout=2.0) is False

    # 空文本非 429 直接判非挑战（72）
    assert pace.is_challenge("flk", "", 200) is False


def test_acceptance_contracts_detail_and_post_race_branches():
    bad = acc.check_acceptance_strict_detail("const ok = bodyLen > 20;", "a.js")
    assert bad and "严格正文断言" in bad[0]
    assert acc.check_acceptance_strict_detail("bodyLen > 20 && readErr === 0", "a.js") == []

    bad = acc.check_acceptance_post_race(
        "const beforePosts = posts.length; if (posts.length > beforePosts) {}", "a.js")
    assert bad and "htmx-request" in bad[0]
    ok = "beforePosts posts.length > beforePosts waitIdle"
    assert acc.check_acceptance_post_race(ok, "a.js") == []


def test_contract_checks_run_all_skips_underscore_js(tmp_path):
    acc_dir = tmp_path / "tests" / "browser"
    acc_dir.mkdir(parents=True)
    (acc_dir / "_helper.js").write_text("// shared helper", encoding="utf-8")
    res = K.run_all(tmp_path)
    assert isinstance(res, dict)
    assert not any("_helper.js" in k for k in res)


def test_architecture_contracts_ast_unparse_error_branches(tmp_path, monkeypatch):
    p = tmp_path / "scripts" / "u.py"
    p.parent.mkdir(parents=True)
    p.write_text("import sys\nX = 1\nsys.path.insert(0, X)\n", encoding="utf-8")

    def boom(node):
        raise ValueError("cannot unparse")

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ac.ast, "unparse", boom)
        bad = ac.check_no_scripts_dir_path_injection(tmp_path)
    assert bad == []


# ============================================================================
# preference：无 r 属性的单元格跳过
# ============================================================================

def test_preference_cell_without_ref_skipped():
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    xml = (f'<worksheet xmlns="{ns}"><sheetData><row r="1">'
           '<c><v>1</v></c><c r="B1" t="inlineStr"><is><t>增值税</t></is></c>'
           '</row></sheetData></worksheet>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", xml)
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
        rows = pref._sheet_rows(z, "xl/worksheets/sheet1.xml", [])
    assert len(rows) == 1 and rows[0][1] == "增值税"


# ============================================================================
# cross_source：shui5 未知标记行被跳过
# ============================================================================

def test_cross_source_unknown_shui5_row_ignored():
    base = {"source": "chinatax", "status": "unknown", "status_raw": "", "doc_no": "财税〔2024〕9号"}
    rows = [dict(base), {"source": "shui5", "doc_no": "财税〔2024〕9号",
                         "statusMark": "未知标记", "status": "unknown"}]
    enr = cs.build_enrichments(rows, fetch_detail=lambda url, timeout=2.5: {})
    assert cs.doc_key(base) not in enr


# ============================================================================
# web_bridge 剩余分支：有 status 的 FetchResult / 逐词补查 OSError 吞掉
# ============================================================================

def test_web_bridge_status_and_merge_oserror(monkeypatch, tmp_path):
    assert wb.FetchResult("s", "search", 0, {"status": "partial"}).status == "partial"

    calls = []

    def fake_run(argv, cwd, timeout=None):
        calls.append(list(argv))
        if "--out" in argv and len(calls) > 1:
            sub_out = argv[argv.index("--out") + 1]
            Path(sub_out).write_text(json.dumps({"rows": [
                {"title": "增值税留抵退税政策", "url": "https://x/1"}]}), encoding="utf-8")
            return 0, "", ""
        return 0, json.dumps({"status": "empty_confirmed", "rows": [],
                              "warnings": [], "errors": []}), ""

    monkeypatch.setattr(wb, "_run", fake_run)

    real_unlink = Path.unlink

    def boom_unlink(self, *a, **k):
        raise OSError("unlink blocked")

    final = tmp_path / "final.json"
    real_write = Path.write_text

    def guarded_write(self, data, *a, **k):
        if self == final:
            raise OSError("disk full")
        return real_write(self, data, *a, **k)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Path, "unlink", boom_unlink)
        mp.setattr(Path, "write_text", guarded_write)
        res = wb.fetch("chinatax", "search", "增值税 留抵", out=str(final))

    assert res.exit_code == 0 and len(res.rows) == 1
    assert res.rows[0]["title"] == "增值税留抵退税政策"
    assert len(calls) == 3  # 原检索 + 两个词元补查
    assert not final.exists()


# ============================================================================
# scripts/quality/runner.py 剩余分支：ensure_runtime 非 ok 响应 / cleanup 成功
# ============================================================================

def test_runner_ensure_runtime_not_ok_message_and_cleanup_success(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(qr, "ROOT", tmp_path)
    seq = {"n": 0}

    def fake_urlopen(url, timeout=0):
        seq["n"] += 1
        if seq["n"] in (1, 2):
            raise OSError("down")
        if seq["n"] == 3:
            return _Resp(json.dumps({"ok": False, "message": "booting"}).encode("utf-8"))
        raise OSError("still down")

    monkeypatch.setattr(qr.urllib.request, "urlopen", fake_urlopen)

    class Popen:
        pid = 6001

        def __init__(self, cmd, **kw):
            pass

        def poll(self):
            return None

    monkeypatch.setattr(qr, "subprocess", NS(
        Popen=Popen, STDOUT=subprocess.STDOUT, TimeoutExpired=subprocess.TimeoutExpired,
        DETACHED_PROCESS=8, CREATE_NEW_PROCESS_GROUP=512))
    monkeypatch.setattr(qr, "ACC", tmp_path)
    monkeypatch.setattr(qr, "_RUNTIME_PROFILE", tmp_path / "profile")
    assert qr.ensure_runtime(timeout=0.15) is False
    assert "booting" in capsys.readouterr().out
    qr._RUNTIME_PROC = None

    # cleanup_runtime：窗口找到 → WM_CLOSE → 进程干净退出（232）
    class CleanProc:
        pid = 7777

        def __init__(self):
            self.waited = False

        def poll(self):
            return 0 if self.waited else None

        def wait(self, timeout=None):
            self.waited = True
            return 0

        def terminate(self):
            pass

        def kill(self):
            pass

    proc = CleanProc()
    qr._RUNTIME_PROC = proc
    monkeypatch.setattr(qr, "_RUNTIME_PROFILE", tmp_path / "prof2")
    posted = []

    class U32:
        def IsWindowVisible(self, h):
            return True

        def GetWindowThreadProcessId(self, h, ref):
            ref.value = 7777

        def EnumWindows(self, cb, lparam):
            cb(88, 0)

        def PostMessageW(self, h, msg, a, b):
            posted.append((h, msg))

    fake_ct = NS(windll=NS(user32=U32()),
                 wintypes=NS(DWORD=lambda: NS(value=0), BOOL=int, HWND=int, LPARAM=int),
                 WINFUNCTYPE=lambda *a: (lambda fn: fn), byref=lambda x: x)
    monkeypatch.setitem(sys.modules, "ctypes", fake_ct)
    assert qr.cleanup_runtime() is True
    assert posted == [(88, 0x0010)] and proc.waited is True


# ============================================================================
# scripts/quality/browser.py layer_close 剩余等待与 dialog 轮询分支
# ============================================================================

def test_browser_layer_close_poll_and_sleep_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(qb, "ROOT", tmp_path)
    monkeypatch.setattr(qb, "ACC", tmp_path)
    monkeypatch.setattr(qb.Config, "bootstrap_web_port", classmethod(lambda cls: 9555))
    monkeypatch.setattr(qb.Config, "bootstrap_cdp_port", classmethod(lambda cls: 9556))
    monkeypatch.setattr(qb.shutil, "rmtree", lambda *a, **k: None)
    monkeypatch.setattr(qb.time, "sleep", lambda s: None)

    title = "税法依据实时检索-关窗门禁"
    state = {"phase": "find", "vis": 0}

    class U32:
        def IsWindowVisible(self, h):
            return True

        def GetWindowTextLengthW(self, h):
            return 10

        def GetWindowTextW(self, h, buf, n):
            if h == 55:
                buf.value = title
            elif h == 66:
                buf.value = "Microsoft .NET Framework 未处理的异常"
            else:
                buf.value = "无关窗口"

        def EnumWindows(self, cb, lparam):
            if state["phase"] == "find":
                state["vis"] += 1
                if state["vis"] == 1:
                    cb(54, 0)          # 首次轮询无目标标题 → sleep(0.2)（80）
                else:
                    cb(55, 0)
            elif state["phase"] == "after":
                state["vis"] += 1
                if state["vis"] == 1:
                    cb(55, 0)          # 关闭后首轮无异常弹窗、进程仍活 → sleep(0.2)（93）
                else:
                    cb(55, 0)
                    cb(66, 0)          # 下一轮出现 .NET 异常弹窗 → dialog 命中

        def PostMessageW(self, h, msg, a, b):
            state["phase"] = "after"
            state["vis"] = 0

    fake_ct = NS(
        windll=NS(user32=U32()),
        wintypes=NS(BOOL=int, HWND=int, LPARAM=int, DWORD=lambda: NS(value=0)),
        WINFUNCTYPE=lambda *a: (lambda fn: fn),
        create_unicode_buffer=lambda n: NS(value=""),
    )
    monkeypatch.setitem(sys.modules, "ctypes", fake_ct)

    class Proc:
        pid = 888

        def __init__(self):
            self.wait_calls = 0
            self.killed = False

        def poll(self):
            return None

        def wait(self, timeout=None):
            self.wait_calls += 1
            if self.wait_calls == 1:
                raise subprocess.TimeoutExpired("x", timeout)
            raise RuntimeError("still hanging")

        def terminate(self):
            pass

        def kill(self):
            self.killed = True

    proc = Proc()
    monkeypatch.setattr(qb.subprocess, "Popen", lambda *a, **k: proc)
    assert qb.layer_close() is False
    assert proc.killed is True and proc.wait_calls == 2

    # 场景 B：关闭后进程自行退出（poll 非 None → break 91/92），无异常弹窗 → 成功
    state2 = {"posted": False}

    class U32B:
        def IsWindowVisible(self, h):
            return True

        def GetWindowTextLengthW(self, h):
            return 10

        def GetWindowTextW(self, h, buf, n):
            buf.value = title

        def EnumWindows(self, cb, lparam):
            cb(55, 0)

        def PostMessageW(self, h, msg, a, b):
            state2["posted"] = True

    fake_ct2 = NS(
        windll=NS(user32=U32B()),
        wintypes=NS(BOOL=int, HWND=int, LPARAM=int, DWORD=lambda: NS(value=0)),
        WINFUNCTYPE=lambda *a: (lambda fn: fn),
        create_unicode_buffer=lambda n: NS(value=""),
    )
    monkeypatch.setitem(sys.modules, "ctypes", fake_ct2)

    class ProcB:
        pid = 889
        returncode = 0

        def poll(self):
            return 0 if state2["posted"] else None

        def wait(self, timeout=None):
            return 0

        def terminate(self):
            pass

        def kill(self):
            pass

    monkeypatch.setattr(qb.subprocess, "Popen", lambda *a, **k: ProcB())
    assert qb.layer_close() is True


# ============================================================================
# search_source/wechat/fetch.py 剩余分支
# ============================================================================

def test_wechat_yuanbao_cli_modes(monkeypatch, capsys, tmp_path):
    times = iter([1000.0, 1001.0, 2000.0])
    monkeypatch.setattr(wechat.time, "time", lambda: next(times))
    monkeypatch.setattr(wechat.time, "sleep", lambda s: None)

    # CLI：read 模式（HTTP 首层无合格正文时回退 CDP DOM 提取）
    monkeypatch.setattr(wechat, "read_article_http", lambda *a, **kw: {"body": ""})
    monkeypatch.setattr(wechat, "eng", NS(
        navigate=lambda *a, **kw: 200,
        read_body=lambda session, url, max_len, wait: {"title": "t", "body": "b" * 30}))
    out = tmp_path / "read.json"
    code = _call(wechat, ["fetch.py", "--out", str(out), "read", "https://mp.weixin.qq.com/s/x"])
    assert code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["mode"] == "read" and data["authority_tier"] == "T4"
    capsys.readouterr()

    # CLI：open 模式
    monkeypatch.setattr(wechat, "eng", NS(
        navigate=lambda *a, **kw: 200,
        open_page=lambda session, url, wait: {"title": "页面", "links": []}))
    code = _call(wechat, ["fetch.py", "open", "https://mp.weixin.qq.com/s/y"])
    assert code == 0
    capsys.readouterr()

    # CLI：search 空结果带 diagnosis → confirmed_empty
    monkeypatch.setattr(wechat, "_search", lambda kw, n, channel, tf, sort: {
        "mode": "search", "rows": [], "diagnosis": "元宝 HTTP 与真实界面本轮均无有效卡片",
        "warnings": [], "errors": []})
    out2 = tmp_path / "s.json"
    code = _call(wechat, ["fetch.py", "--out", str(out2), "search", "无结果词"])
    assert code == 0
    sdata = json.loads(out2.read_text(encoding="utf-8"))
    assert sdata["status"] == "empty_confirmed" and sdata["confirmed_empty"] is True
    capsys.readouterr()


def _call(mod, argv):
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as exc:
            mod.main()
    return exc.value.code


def test_wechat_entry_guard():
    path = ROOT / "search_source" / "wechat" / "fetch.py"
    import ast
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    node = next(n for n in tree.body if isinstance(n, ast.If) and "__name__" in ast.unparse(n.test))
    code = compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec")
    ns = {"__name__": "__main__", "main": lambda: None}
    exec(code, ns)
