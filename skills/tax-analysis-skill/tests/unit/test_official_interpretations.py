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


def test_mof_uses_official_columns_not_dead_was5(monkeypatch):
    """财政部解读改走官网栏目页：不访问失效的 was5，按解读标记过滤并提取日期。"""
    seen = []

    class R:
        text = (
            '<a href="https://szs.mof.gov.cn/zhengcejiedu/202612/t20261214_4006482.htm">'
            '财政部有关负责人就调整消费税征收环节答记者问</a>'
            '<a href="https://szs.mof.gov.cn/zhengcefabu/202612/t20261214_4006479.htm">'
            '关于增值税政策的公告</a>'
            '<a href="https://evil.example.com/t20261214_4006000.htm">关于增值税的解读</a>'
            '<a href="https://szs.mof.gov.cn/guanyuwomen/202612/t20261214_4006001.htm">'
            '关于我们</a>'
        )

    def fake_get(url, **kw):
        seen.append(url)
        return R()

    monkeypatch.setattr(OI.requests, "get", fake_get)
    rows = OI._mof_channel("增值税", OI._MOF_COLUMNS[0])
    assert seen == [OI._MOF_COLUMNS[0]]
    assert all("was5" not in u and "search.mof.gov.cn" not in u for u in seen)
    assert [r["title"] for r in rows] == ["财政部有关负责人就调整消费税征收环节答记者问"]
    assert rows[0]["date"] == "2026-12-14" and rows[0]["source"] == "财政部"

    # _mof 并发抓取全部栏目页；标题命中核心词者优先展示，其余保持稳定顺序
    def fake_get2(url, **kw):
        class R2:
            text = (R.text if url == OI._MOF_COLUMNS[0] else
                    '<a href="https://www.mof.gov.cn/zhengwuxinxi/zhengcejiedu/202601/'
                    't20260105_4000001.htm">关于其他税种的解读</a>')
        return R2()

    monkeypatch.setattr(OI.requests, "get", fake_get2)
    all_rows = OI._mof("消费税")
    assert [r["url"] for r in all_rows][0].endswith("t20261214_4006482.htm")  # 命中核心词优先
    assert len(all_rows) == 2  # 两条均为真实栏目解读，公告/关于我们被过滤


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
