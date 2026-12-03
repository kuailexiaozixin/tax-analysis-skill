#!/usr/bin/env python3
"""省份控件归属与站点口径的契约用例。不联网、不开浏览器。

判据与旧页时代一致，服务对象换成新页：省份**只许长在弹窗的「官方解读」页**，因为
只有 `tax_server.search_interpretations()` 真按 `{province}.chinatax.gov.cn` 换站点；
放进搜索栏就是装饰品（NPC 库存的是全国性法规，`province` 只被服务端原样回填）。
这里同时钉住「省级站点清单来自服务端、页面只留显示名与子域」，防两处各拼一份站名。

用法：
    python tests/test_frontend_province_ui.py

退出码：全过 0，有失败 1。
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from taxweb import ui  # noqa: E402

SERVER_TEXT = (ROOT / "scripts" / "service/tax_server.py").read_text(encoding="utf-8")


def _slice(text, start, end):
    i = text.index(start)
    j = text.index(end, i)
    return text[i:j]


def _literals(block):
    return [a or b for a, b in re.findall(r'"([^"]*)"|\'([^\']*)\'', block)]


def _server_interp_sources():
    """tax_server.search_interpretations() 的两个分支：省级 / 默认。"""
    body = _slice(SERVER_TEXT, "def search_interpretations(", "\ndef ")
    prov = re.search(r"if province:\s*\n\s*sources = \[(.*?)\]", body, re.S)
    dflt = re.search(r"else:\s*\n\s*sources = \[(.*?)\]", body, re.S)
    assert prov and dflt, "search_interpretations 的站点分支形状变了，这条尺要重写"
    return [_literals(prov.group(1)), _literals(dflt.group(1))]


class _StubServer:
    """interp 页只碰两枚成员：检索入口与失败话术。"""

    tax_http = __import__("tax_http")

    def __init__(self):
        self.seen = []

    def search_interpretations(self, title, keyword="", sources=None, province=""):
        self.seen.append((title, province))
        return {"sources": [], "total": 0}


class TestProvinceControlMovedOutOfSearchBar(unittest.TestCase):

    def test_filter_bar_has_no_province_control(self):
        html = ui.render(ui._filters_bar())
        self.assertNotIn('name="province"', html,
                         "搜索栏又长出省份控件：这一栏对 /api/search 没有任何过滤作用")
        self.assertNotIn("省份", html, "搜索栏里不该出现「省份」两个字")

    def test_province_table_lives_only_in_the_ui_module(self):
        self.assertEqual(1, ui.MODULE_SOURCE.count("PROVINCES = ("),
                         "省份表只许有一份；第二份（下拉一份、名字映射一份）迟早漂")
        self.assertGreaterEqual(len(ui.PROVINCES), 30)
        self.assertEqual(("全国", ""), ui.PROVINCES[0],
                         "第一项必须是「全国/空子域」，否则默认值不是全国")


class TestProvinceControlLivesInInterpTab(unittest.TestCase):

    def test_the_picker_and_the_selected_province_are_rendered(self):
        server = _StubServer()
        html = ui.render(ui.interp_fragment(server, "中华人民共和国增值税法",
                                            province="shanghai"))
        self.assertIn('name="province"', html)
        self.assertEqual(len(ui.PROVINCES), html.count("<option"),
                         "下拉枚数与 ui.PROVINCES 不一致")
        self.assertIn("省份换到 shanghai", html,
                      "选了省要写出来：不写就是悄悄换站点")
        self.assertEqual([("中华人民共和国增值税法", "shanghai")], server.seen,
                         "省份必须原样进 search_interpretations")


class TestFrontendSitesMatchServer(unittest.TestCase):

    def test_the_server_owns_the_site_template(self):
        body = _slice(SERVER_TEXT, "def search_interpretations(", "\ndef ")
        self.assertIn("{province}.chinatax.gov.cn", body,
                      "站点模板在服务端；页面自己拼一份就会出现两套站名")

    def test_the_default_branch_has_three_gov_sources(self):
        _prov, dflt = _server_interp_sources()
        self.assertIn("chinatax.gov.cn", dflt)
        self.assertIn("mof.gov.cn", dflt)
        self.assertIn("www.gov.cn", dflt)


class TestGateRunsThisFile(unittest.TestCase):
    def test_listed_in_gate(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_frontend_province_ui.py", text,
                      "新增尺没登记进 run_all.OFFLINE_GROUP，改了也没人跑")


if __name__ == "__main__":
    unittest.main(verbosity=2)