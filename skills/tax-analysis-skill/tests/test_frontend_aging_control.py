#!/usr/bin/env python3
"""时效轴两套值域的契约用例。不联网、不开浏览器。

时效这一栏在新页是两枚下拉，不是旧页那枚随源改写选项的 select。判据不变：
- NPC／聚合发**数字状态码**（`status`）；
- 税务总局／法规库发 search5 的**时效文本**（`aging`）；
- search5 默认「不筛」，不是「全文有效」——库里大量条目没标这一栏，照 NPC 默认收窄
  会把现行文件一起筛掉；
- 页面抄的文本必须与后端 `tax_web_search.AGING_VALUES` 逐项一致，漂了就是静默 400。

旧页那枚「置灰」写法整档退役：控件空转不等于维度不存在。

用法：
    python tests/test_frontend_aging_control.py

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
for _n in ("core", "engines", "service"):
    _p = SCRIPTS / _n
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from taxweb import ui  # noqa: E402

WEB = (ROOT / "search_source" / "chinatax" / "tax_web_search.py").read_text(encoding="utf-8")


def _literals(block):
    return [a or b for a, b in re.findall(r'"([^"]*)"|\'([^\']*)\'', block)]


def _backend_aging_values():
    m = re.search(r"AGING_VALUES = \((.*?)\)", WEB, re.S)
    assert m, "tax_web_search.py 里找不到 AGING_VALUES = (…)"
    return _literals(m.group(1))


def _field(name):
    row = next(x for x in ui.FILTER_FIELDS if x[0] == name)
    return row


class TestStatusValueSpaceFollowsSource(unittest.TestCase):

    def test_aging_texts_equal_the_backend_domain(self):
        self.assertEqual(_backend_aging_values(), list(ui.AGING_TEXTS),
                         "页面抄的 search5 时效文本与后端值域漂了："
                         "界面发「失效」而后端只认「全文失效」，读者看到的是 400")

    def test_status_codes_are_the_four_npc_codes(self):
        self.assertEqual(["1", "2", "3", "4"], [v for v, _t in ui.STATUS_CODES],
                         "NPC/聚合这一路只认四个数字状态码")

    def test_aging_default_is_not_a_narrowing(self):
        default = _field("aging")[4]
        self.assertEqual("", default,
                         "search5 那一栏默认必须不筛：标「全文有效」会把没标时效的"
                         "现行文件一起筛掉")
        self.assertIn("默认", _field("aging")[2])
        self.assertIn("不筛", _field("aging")[2])


class TestOptionPairsAreNeverIncomplete(unittest.TestCase):

    def test_every_option_has_both_a_value_and_a_label(self):
        html = ui.render(ui._filters_bar())
        opts = re.findall(r"<option value=\"([^\"]*)\">([^<]*)</option>", html)
        self.assertTrue(opts, "筛选栏一个 option 都没渲出来")
        self.assertIn(("", "全部（含已废止）"), opts)
        for value, label in opts:
            self.assertTrue(value == "" or value, f"option 缺 value：{label}")
            self.assertTrue(label, f"option 缺文案：{value}")

    def test_both_axes_reach_the_page(self):
        html = ui.render(ui._filters_bar())
        self.assertIn('name="status"', html)
        self.assertIn('name="aging"', html)
        for text in ui.AGING_TEXTS:
            self.assertIn(text, html, f"search5 时效文本 {text} 在页面上没有入口")


class TestNoGhostControlOrDisabledTrick(unittest.TestCase):

    def test_no_effect_level_control(self):
        html = ui.render(ui._filters_bar())
        self.assertNotIn("效力等级", html,
                         "界面没有效力等级控件；要加就同时加后端映射，不能只发文本")

    def test_no_disabled_trick(self):
        self.assertNotIn("disabled", ui.MODULE_SOURCE.split("def _filters_bar")[0],
                         "置灰写法旧页时代就退役过，别在新常量区把它捡回来")


class TestGateRunsThisFile(unittest.TestCase):
    def test_listed_in_gate(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_frontend_aging_control.py", text,
                      "新增尺没登记进 run_all.OFFLINE_GROUP，改了也没人跑")


if __name__ == "__main__":
    unittest.main(verbosity=2)