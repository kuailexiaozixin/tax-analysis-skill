#!/usr/bin/env python3
"""原文窗口契约：仅原文正文、无噪声/重复按钮、整卡可点、应用内 pywebview 窗口。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from fastcore.xml import to_xml
from web import views
from web.ui import panels as F
from web.ui import cards


def test_original_page_has_only_body():
    """原文正文页只有正文，无 tab/结论/政策依据/限制与风险/重复返回按钮。"""
    from web import original
    out = to_xml(original.original_page({"title": "中华人民共和国企业所得税法",
                                         "body": "第一条 在中华人民共和国境内……",
                                         "doc_no": "主席令第63号", "date": "2018-12-29"}))
    assert "中华人民共和国企业所得税法" in out and "第一条" in out
    for noise in ("结论", "政策依据", "限制与风险", "返回检索结果", "免责声明", "展开依据", "复制链接"):
        assert noise not in out


def test_card_has_no_expand_button_and_opens_original():
    """整卡可点、标题与原文链接指向 /original，无展开依据。"""
    row = {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法",
           "status": "valid", "url": "https://flk.npc.gov.cn/detail2.html?id=abc"}
    out = to_xml(F.result_card(row, 0, keyword="增值税"))
    assert "data-original=\"/original?" in out
    assert out.count("data-open-original") >= 2
    assert "展开依据" not in out
    assert "data-original=\"/original?" in out


def test_pywebview_api_opens_native_window(monkeypatch):
    """原文窗口为应用内 pywebview 原生窗口，且 URL 必须为绝对地址（否则白屏）。"""
    import webview
    from web import original
    seen = {}
    def fake_cw(title, url, **kw):
        seen.update(title=title, url=url, kw=kw)
        return object()
    monkeypatch.setattr(webview, "create_window", fake_cw)
    api = original.Api()
    api.open_original("/original?title=%E5%A2%9E%E5%80%BC%E7%A8%8E%E6%B3%95", webview.token)
    assert seen["url"].startswith("http://127.0.0.1:"), seen["url"]
    assert seen["url"].endswith("/original?title=%E5%A2%9E%E5%80%BC%E7%A8%8E%E6%B3%95")
    assert seen["title"] == "增值税法"
    assert seen["kw"]["text_select"] is True
    assert not seen["kw"].get("hidden", False)


def test_css_allows_text_selection():
    """全局与原文均允许拖动选择与复制。"""
    assert "user-select: text" in views.CSS or "user-select:text" in views.CSS
    from web import original
    out = to_xml(original.original_page({"title": "t", "body": "正文"}))
    assert "user-select:text" in out


def test_open_original_enforces_host_whitelist_and_token(monkeypatch):
    """js_api 打开原文须校验 pywebview token 与域名白名单，拒绝任意外部 URL。"""
    import webview
    from web import original
    seen = []

    class FakeWin:
        closed = False
        def load_url(self, url): seen.append(url)
        def show(self): pass

    monkeypatch.setattr(webview, "create_window",
                       lambda title, url, **kw: (seen.append(url), FakeWin())[1])
    monkeypatch.setattr(webview, "token", "secret-token", raising=False)
    api = original.Api(base_url="http://127.0.0.1:8765")

    assert api.open_original("/original?title=ok", "wrong-token") is False
    assert seen == []
    assert api.open_original("https://evil.example/phish", "secret-token") is False
    assert api.open_original("javascript:alert(1)", "secret-token") is False
    assert api.open_original("https://user:pwd@chinatax.gov.cn/x", "secret-token") is False
    assert seen == []
    assert api.open_original("https://fgk.chinatax.gov.cn/detail", "secret-token") is True
    assert seen == ["https://fgk.chinatax.gov.cn/detail"]
    assert api.open_original("/original?title=ok", "secret-token") is True
    assert seen[-1].startswith("http://127.0.0.1:8765/original")


def test_js_calls_pass_pywebview_token():
    """两处前端调用均传递 window.pywebview.token 供 js_api 校验。"""
    from web import original, style
    assert "open_original(h, window.pywebview.token||'')" in to_xml(original.original_page({"title": "t", "body": "b"}))
    assert "open_original(href, window.pywebview.token||'')" in Path(style.__file__).read_text(encoding="utf-8")
