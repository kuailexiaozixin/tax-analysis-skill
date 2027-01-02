#!/usr/bin/env python3
"""TDD：财政部源真实可用（官网栏目页）+ 工具外链可回退（独立原生窗口）。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fakes import make_client  # noqa: E402
from scripts.fetch import fast_http as FH  # noqa: E402
from web import app as APP, style  # noqa: E402


def test_mof_uses_official_columns_not_dead_was5():
    """财政部改用可正常访问的官网栏目页，不再依赖读超时的 was5 搜索接口。"""
    assert len(FH.MOF_PAGES) >= 4
    assert all(u.startswith("https://") and ".mof.gov.cn/" in u for u in FH.MOF_PAGES)
    assert "search.mof.gov.cn" not in " ".join(FH.MOF_PAGES)
    assert FH.MOF_PAGE_DEPTH >= 6
    assert 3.0 <= FH._MOF_TIMEOUT <= 5.0
    assert APP.SOURCE_TIMEOUTS["mof"] <= 6.0


def test_mof_column_retrieval_returns_matching_official_rows(monkeypatch):
    """栏目页并发取数按关键词过滤，剔除无关与导航链接，返回真实财政部文章。"""
    seen = []

    def fake_request(method, url, **kw):
        seen.append(url)
        html = (
            '<a href="./202612/t20261228_4007465.htm">关于明确契税有关事项的公告</a>'
            '<a href="./202612/t20261214_4006479.htm">关于增值税政策的公告</a>'
            '<a href="/jgsz/202612/t20261214_4006480.htm">关于增值税的内部机构</a>'
            '<a href="./202612/t20261210_4006400.htm">关于企业所得税的通知</a>'
        )
        return type("R", (), {"text": html})()

    monkeypatch.setattr(FH, "_request", fake_request)
    rows, src = FH._mof("增值税")
    assert src == "mof" and len(rows) == 1
    assert "增值税" in rows[0]["title"] and rows[0]["url"].endswith("t20261214_4006479.htm")
    assert rows[0]["source"] == "mof"
    assert seen and all("was5" not in u for u in seen)


def test_web_mof_job_uses_http_only_and_renders_real_rows(monkeypatch):
    """Web 财政部任务只走纯 HTTP 栏目页，结果直接呈现，不挂「检索中」也不显示重试。"""
    form = {"keyword": "增值税", "mode": "aggregate"}
    outcome = APP.service._outcome(
        form, rows=[{"uid": "mof:1", "source": "mof", "title": "关于增值税政策的公告",
                     "url": "https://szs.mof.gov.cn/zhengcefabu/202612/t20261214_4006479.htm"}],
        ok_sources=["mof"], source_summary={"mof": 1},
    )
    monkeypatch.setattr(APP.service, "fast_background_from_form", lambda f: outcome)

    def forbid_cdp(*a, **kw):
        raise AssertionError("was5 CDP 兜底已故障，不得调用")

    monkeypatch.setattr(APP.service, "cdp_source_from_form", forbid_cdp)
    law = APP.service._outcome(
        form, rows=[{"uid": "chinatax:1", "source": "chinatax", "title": "增值税法",
                     "url": "https://a"}],
        ok_sources=["chinatax"], source_summary={"chinatax": 1},
    )
    job = APP._new_job(law, form)
    APP._run_mof(job, form)
    r = make_client().get("/search/practice", params={"job": job, "keyword": "增值税"})
    assert "来源：财政部" in r.text and "政策的公告" in r.text
    assert "财政部：检索中" not in r.text and "财政部 · 重试该源" not in r.text
    APP._JOBS.clear()


def test_tool_link_opens_separate_native_window(monkeypatch):
    """工具标签在独立原生窗口打开，关闭即回主检索页；token 与域名白名单仍强制校验。"""
    import webview
    from web import original
    created = []
    monkeypatch.setattr(webview, "token", "secret-token", raising=False)
    monkeypatch.setattr(webview, "create_window",
                        lambda title, url, **kw: (created.append((title, url, kw)), object())[1])
    api = original.Api()
    assert api.open_external("https://12366.chinatax.gov.cn/", "wrong-token") is False
    assert api.open_external("https://evil.example/phish", "secret-token") is False
    assert created == []
    assert api.open_external("https://12366.chinatax.gov.cn/", "secret-token") is True
    assert created[0][1] == "https://12366.chinatax.gov.cn/"
    assert created[0][2]["text_select"] is True
    assert api._tool_window is not api._window


def test_tool_click_js_intercepts_in_desktop_and_keeps_browser_tab():
    """桌面端 preventDefault 并调 open_external；纯浏览器放行 target=_blank 新标签。"""
    js = style.JS
    assert "data-tool-link" in js and "open_external" in js
    assert "window.pywebview.token" in js
    block = js[js.index("data-tool-link"):]
    assert "ev.preventDefault()" in block
    assert block.index("window.pywebview.api.open_external") < block.index("ev.preventDefault()")
