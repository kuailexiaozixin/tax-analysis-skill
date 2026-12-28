#!/usr/bin/env python3
"""官方解读标签契约：仅真实官方渠道、按标题定向异步检索、无高级筛选控件。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from fastcore.xml import to_xml
from scripts import official_interpretations as OI
from web.config import catalog as C
from web.ui import original


def test_core_title_and_official_host_whitelist():
    assert OI.core_title("中华人民共和国增值税法") == "增值税法"
    assert OI.core_title("国家税务总局关于离岸信托个人所得税有关征管事项的公告") == "离岸信托个人所得税有关征管事项"
    assert OI._official_url("https://fgk.chinatax.gov.cn/a.html") is True
    assert OI._official_url("https://www.mof.gov.cn/a.htm") is True
    assert OI._official_url("https://www.shui5.cn/a.html") is False
    assert OI._official_url("https://chinatax.gov.cn.evil.com/a") is False


def test_interpretations_panel_badge_and_link():
    rows = [{"title": "关于公告的解读", "url": "https://fgk.chinatax.gov.cn/a.html",
             "source": "国家税务总局", "date": "2026-07-24"}]
    from web.ui.original import interpretations_panel
    out = interpretations_panel(rows)
    assert "官方解读" in out and "关于公告的解读" in out
    assert 'data-original="https://fgk.chinatax.gov.cn/a.html"' in out
    assert "未找到" in interpretations_panel([])


def test_original_page_has_official_interpretations_tab_and_no_filter():
    html = to_xml(original.original_page({"title": "中华人民共和国增值税法", "source": "flk",
                                          "body": "第一条 内容。"}))
    assert "官方解读" in html and "法规原文" in html
    assert "/original/interpretations?" in html and 'hx-trigger="load"' in html
    assert "official_interpretation" not in C.COMMON_FILTERS


def test_fetch_official_interpretations_filters_non_official(monkeypatch):
    import requests

    class R:
        def __init__(self, data):
            self._data = data
        def json(self):
            return self._data

    def fake_get(url, params=None, headers=None, timeout=None):
        if "chinatax.gov.cn" in url:
            return R({"searchResultAll": {"searchTotal": [
                {"title": "关于《公告》的解读", "url": "http://fgk.chinatax.gov.cn/a.html", "pubDate": "2026-07-24"},
                {"title": "垃圾外链", "url": "https://evil.example.com/b.html"},
            ]}})
        raise requests.RequestException("timeout")

    monkeypatch.setattr(OI.requests, "get", fake_get)
    rows = OI.fetch_official_interpretations("国家税务总局关于离岸信托个人所得税有关征管事项的公告")
    assert len(rows) == 1 and rows[0]["source"] == "国家税务总局"
    assert rows[0]["url"] == "http://fgk.chinatax.gov.cn/a.html"
