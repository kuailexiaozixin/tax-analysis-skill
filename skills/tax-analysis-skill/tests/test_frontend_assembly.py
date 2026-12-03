#!/usr/bin/env python3
"""CSS 数据表与新页 `/ui.css` 的契约用例。不联网、不开浏览器。

3.64.2 立尺时比的是「数据表发射结果与 `frontend/index.html` 的 `<style>` 段逐字节
相同」；旧页退役后那份基准文件不存在了，`emit_css()` 的服务对象换成新页的
`/ui.css` 路由（`scripts/taxweb/ui.py::css_text`）。判据没变：**数据表仍是纯 Python
字面量、发射器仍由它定、摘掉一条声明必须让发射结果变化**——三条一起才防得住「把 CSS
塞回一个字符串」和「尺变成恒等式」。

用法：
    python tests/test_frontend_assembly.py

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

from taxweb import page_css  # noqa: E402
from taxweb import ui  # noqa: E402


class TestCssTableRoundtrips(unittest.TestCase):

    def test_the_css_route_is_emitted_from_the_table(self):
        self.assertEqual(page_css.emit_css(), ui.css_text(),
                        "新页 /ui.css 没走 page_css.emit_css()："
                        "CSS 迟早分裂成「表里一份、页上一份」")

    def test_the_table_is_python_literals_not_a_css_text_block(self):
        src = (ROOT / "scripts" / "taxweb" / "page_css.py").read_text(encoding="utf-8")
        # 只扫数据表那一段（表体全是 tuple 字面量行）；发射函数在表之后。
        # 整文件扫会把 `items = CSS_ITEMS…` 这类 Python 代码行当成裸 CSS 行。
        start = src.index("CSS_ITEMS = [")
        end = src.index("\ndef ", start)
        body = src[start:end]
        bad = [ln for ln in body.splitlines()
               if re.match(r'^\s+[a-zA-Z.#:@\[]', ln)
               and not ln.strip().startswith(('"', "'", "(", ")"))]
        self.assertEqual([], bad, "page_css.py 的表体里混进了 CSS 语法的裸文本行")

    def test_mutation_a_dropped_declaration_is_caught(self):
        items = list(page_css.CSS_ITEMS)
        idx = next(i for i in range(len(items) - 1, -1, -1)
                   if items[i][0] == "d" or (items[i][0] == "b" and
                                             any(y[0] == "d" for y in items[i][3])))
        saved = items[idx]
        if saved[0] == "b":
            subs = [y for y in saved[3] if y[0] == "d"]
            items[idx] = ("b", saved[1], saved[2],
                          [y for y in saved[3] if y[0] != "d"])
            self.assertTrue(subs, "变异锚没找到可摘的声明")
        else:
            del items[idx]
        try:
            self.assertNotEqual(ui.css_text(), page_css.emit_css(items),
                                "摘掉一条声明后发射结果仍与路由输出相同＝这层闸是恒等式")
        finally:
            items[idx] = saved


class TestGateRunsThisFile(unittest.TestCase):
    def test_listed_in_gate(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_frontend_assembly.py", text,
                      "新增尺没登记进 run_all.OFFLINE_GROUP，改了也没人跑")


if __name__ == "__main__":
    unittest.main(verbosity=2)