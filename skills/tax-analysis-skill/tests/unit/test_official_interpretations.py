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

    # _mof 并发抓取全部栏目页；标题与核心词无关的条目直接剔除，不再只排序混入
    def fake_get2(url, **kw):
        class R2:
            text = (R.text if url == OI._MOF_COLUMNS[0] else
                    '<a href="https://www.mof.gov.cn/zhengwuxinxi/zhengcejiedu/202601/'
                    't20260105_4000001.htm">关于其他税种的解读</a>')
        return R2()

    monkeypatch.setattr(OI.requests, "get", fake_get2)
    all_rows = OI._mof("消费税")
    assert [r["url"] for r in all_rows][0].endswith("t20261214_4006482.htm")  # 命中核心词保留
    assert len(all_rows) == 1  # 无关税种解读被剔除，公告/关于我们亦被过滤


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


def test_mof_filters_out_irrelevant_interpretations(monkeypatch):
    """财政部解读必须剔除标题与检索词无关的条目，不能只把命中项排前仍混入噪声。"""

    class R:
        text = (
            '<a href="https://szs.mof.gov.cn/zhengcejiedu/202612/t20261214_4006482.htm">'
            '财政部有关负责人就调整消费税征收环节答记者问</a>'
            '<a href="https://szs.mof.gov.cn/zhengcejiedu/202601/t20260105_4000001.htm">'
            '关于其他税种的解读</a>'
        )

    monkeypatch.setattr(OI.requests, "get", lambda url, **kw: R())
    rows = OI._mof("消费税")
    assert [r["title"] for r in rows] == ["财政部有关负责人就调整消费税征收环节答记者问"]


def test_interpretations_include_fulltext_policy_qa_and_cases(monkeypatch):
    """官方解读除政策解读栏外，还通过全库通道补入执行口径/政策问答/典型案例并按标题过滤噪声。"""
    import requests

    class R:
        def __init__(self, data):
            self._data = data
        def json(self):
            return {"searchResultAll": {"searchTotal": self._data}}

    def fake_get(url, params=None, headers=None, timeout=None):
        if "chinatax.gov.cn" in url:
            col = (params or {}).get("column")
            rows = [] if col == "政策解读" else [
                {"title": "关于<em>碳排放权交易</em>等适用增值税政策的执行口径",
                 "url": "https://www.chinatax.gov.cn/chinatax/c102414/c5238227/content.html",
                 "pubDate": "2025-02-07"},
                {"title": "破解碳排放交易“开票难” 助推绿色低碳发展",
                 "url": "https://www.chinatax.gov.cn/chinatax/c102421/c5209910/content.html",
                 "pubDate": "2025-08-01"},
                {"title": "四川：借力税费优惠激活城市“无废细胞”",
                 "url": "https://www.chinatax.gov.cn/chinatax/n810219/c5221818/content.html",
                 "pubDate": "2025-01-01"},
            ]
            return R(rows)
        raise requests.RequestException("mof down")

    monkeypatch.setattr(OI.requests, "get", fake_get)
    rows = OI.fetch_official_interpretations("碳排放权交易")
    urls = [r["url"] for r in rows]
    assert any("c5238227" in u for u in urls) and any("c5209910" in u for u in urls)
    assert not any("c5221818" in u for u in urls)
