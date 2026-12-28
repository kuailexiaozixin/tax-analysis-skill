#!/usr/bin/env python3
"""多词检索词回退契约：整串 0 命中时逐词补查，仅保留所有词共现的行。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from scripts.fetch import query_terms as QT
from scripts.fetch import fast_http as FH
from scripts.fetch import web_bridge as WB
from scripts.core._common import SOURCES


def test_query_terms_split_and_cooccur():
    assert QT.query_terms("  离岸信托   个人所得税 ") == ["离岸信托", "个人所得税"]
    assert QT.query_terms("增值税") == ["增值税"]
    rows = [
        {"title": "离岸信托个人所得税政策口径问答", "snippet": ""},
        {"title": "个人所得税综合所得汇算清缴管理办法", "snippet": ""},
        {"title": "中华人民共和国信托法", "snippet": ""},
    ]
    both = QT.cooccur_rows(rows, ["离岸信托", "个人所得税"])
    assert [r["title"] for r in both] == ["离岸信托个人所得税政策口径问答"]
    assert QT.cooccur_rows(rows, ["增值税"]) == rows


def test_fast_http_term_fallback_on_zero(monkeypatch):
    """整串 0 命中时逐词补查并按共现过滤，保留源端真实命中。"""
    seen = []

    def fake_one(src):
        def _run(kw, filters=None):
            seen.append((src, kw))
            if kw == "离岸信托 个人所得税":
                return [], src
            if kw == "离岸信托":
                return [{"uid": "a", "source": src, "title": "离岸信托个人所得税政策口径问答",
                         "url": "https://a/1"},
                        {"uid": "b", "source": src, "title": "中华人民共和国信托法",
                         "url": "https://b/1"}], src
            if kw == "个人所得税":
                return [{"uid": "a", "source": src, "title": "离岸信托个人所得税政策口径问答",
                         "url": "https://a/1"},
                        {"uid": "c", "source": src, "title": "个人所得税法",
                         "url": "https://c/1"}], src
            return [], src
        return _run

    monkeypatch.setattr(FH, "_ctaxnews", fake_one("ctaxnews"))
    out = FH.fetch_source("离岸信托 个人所得税", "ctaxnews")
    assert set(out) == {"ctaxnews"}
    assert [r["title"] for r in out["ctaxnews"]] == ["离岸信托个人所得税政策口径问答"]
    assert ("ctaxnews", "离岸信托") in seen and ("ctaxnews", "个人所得税") in seen


def test_fast_http_no_fallback_when_phrase_hits(monkeypatch):
    """整串已有命中时不拆词，避免结果集膨胀与多余的源端请求。"""
    seen = []

    def fake_one(kw, filters=None):
        seen.append(kw)
        return [{"uid": "x", "source": "ctaxnews", "title": "关于离岸信托 个人所得税的公告",
                 "url": "https://x/1"}], "ctaxnews"

    monkeypatch.setattr(FH, "_ctaxnews", fake_one)
    out = FH.fetch_source("离岸信托 个人所得税", "ctaxnews")
    assert len(out["ctaxnews"]) == 1 and seen == ["离岸信托 个人所得税"]


def test_web_bridge_term_fallback_on_confirmed_empty(monkeypatch):
    """后台 CDP 源整串确认空时逐词补查，仅返回共现结果；网络错误不补查。"""
    calls = []

    import json
    def fake_run(argv, cwd, timeout=None):
        kw = argv[argv.index("search") + 1]
        calls.append(kw)
        out = argv[argv.index("--out") + 1] if "--out" in argv else None
        if kw == "离岸信托 个人所得税":
            if out:
                Path(out).write_text(json.dumps({"status": "ok", "rows": []}), encoding="utf-8")
            return 0, '{"status":"ok","returned":0,"empty_confirmed":true}', ""
        if kw == "离岸信托":
            rows = [{"title": "离岸信托个人所得税政策口径问答", "url": "https://a/1"},
                    {"title": "中华人民共和国信托法", "url": "https://b/1"}]
        elif kw == "个人所得税":
            rows = [{"title": "离岸信托个人所得税政策口径问答", "url": "https://a/1"},
                    {"title": "个人所得税法", "url": "https://c/1"}]
        else:
            return 10, "", "shell_unavailable"
        Path(out).write_text(json.dumps({"status": "ok", "rows": rows}), encoding="utf-8")
        return 0, '{"status":"ok","returned":%d}' % len(rows), ""

    monkeypatch.setattr(WB, "_run", fake_run)
    res = WB.fetch("shui5", "search", "离岸信托 个人所得税")
    assert res.exit_code == 0 and len(res.rows) == 1
    assert res.rows[0]["title"] == "离岸信托个人所得税政策口径问答"
    assert calls.count("离岸信托") == 1 and calls.count("个人所得税") == 1

    calls.clear()
    def fail_run(argv, *a, **kw):
        calls.append(argv[argv.index("search") + 1])
        return 10, "", "shell_unavailable"
    monkeypatch.setattr(WB, "_run", fail_run)
    err = WB.fetch("shui5", "search", "离岸信托 个人所得税")
    assert err.exit_code == 10 and calls == ["离岸信托 个人所得税"]


def test_web_bridge_term_fallback_reads_out_file(monkeypatch, tmp_path):
    """落盘路径下逐词补查读各自 out 文件，不误用 stdout 摘要计数。"""
    import json
    calls = []

    def fake_run(argv, cwd, timeout=None):
        kw = argv[argv.index("search") + 1]
        out = argv[argv.index("--out") + 1]
        calls.append(kw)
        if kw == "离岸信托 个人所得税":
            Path(out).write_text(json.dumps({"status": "ok", "rows": []}), encoding="utf-8")
            return 0, '{"status":"ok","returned":0}', ""
        rows = [{"title": "离岸信托个人所得税政策口径问答", "url": "https://a/1"}]
        if kw == "离岸信托":
            rows.append({"title": "中华人民共和国信托法", "url": "https://b/1"})
        Path(out).write_text(json.dumps({"status": "ok", "rows": rows}), encoding="utf-8")
        return 0, '{"status":"ok","returned":%d}' % len(rows), ""

    monkeypatch.setattr(WB, "_run", fake_run)
    res = WB.fetch("shui5", "search", "离岸信托 个人所得税", out=str(tmp_path / "main.json"))
    assert [r["title"] for r in res.rows] == ["离岸信托个人所得税政策口径问答"]
    assert calls == ["离岸信托 个人所得税", "离岸信托", "个人所得税"]
    import json
    written = json.loads((tmp_path / "main.json").read_text(encoding="utf-8"))
    assert [r["title"] for r in written["rows"]] == ["离岸信托个人所得税政策口径问答"]


def test_mof_budget_allows_slow_channels():
    """mof 后台源实测两频道可达 6.35s，预算须留出余量。"""
    assert FH._MOF_TIMEOUT >= 9.0
