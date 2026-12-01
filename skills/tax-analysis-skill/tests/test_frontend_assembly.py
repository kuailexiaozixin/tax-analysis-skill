# -*- coding: utf-8 -*-
"""前端替代第一步的尺：CSS 数据表发射结果必须与页面文件的 <style> 段逐字节相同。

这层闸的口径：`scripts/taxweb/page_css.py` 是结构化数据表（不是 CSS 文本块），
`emit_css()` 是定式发射器。两者拼起来必须能还原出与 `frontend/index.html` 那段
`<style>` 完全一致的文本——这是「数据表没有丢内容」的唯一硬证明。

同时钉两条防退化的闸：
- 数据表必须仍是**纯 Python 字面量**（文件里不得出现 CSS 语法的裸文本块，如
  `{`/`}` 拼接出的选择器串）——防有人把整个 <style> 文本塞回一个字符串；
- `scripts/taxweb/pages.py` 的发货路径必须走 `emit_css()`（不用页面文件里的段），
  `page_parts(text)` 给测试样本时才走文件段。
"""
import io
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys_path = ROOT / "scripts"
import sys  # noqa: E402

if str(sys_path) not in sys.path:
    sys.path.insert(0, str(sys_path))

from taxweb import page_css  # noqa: E402
from taxweb import pages as pg  # noqa: E402

PAGE = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
STYLE = re.search(r"<style>(.*?)</style>", PAGE, re.S).group(1)


class TestCssTableRoundtrips(unittest.TestCase):
    def test_emit_equals_the_style_block_byte_for_byte(self):
        gen = page_css.emit_css()
        self.assertEqual(STYLE, gen,
                         "数据表发射出来的 CSS 与页面文件里的那段不等——表丢了内容或带了私货")

    def test_the_table_is_python_literals_not_a_css_text_block(self):
        src = (ROOT / "scripts" / "taxweb" / "page_css.py").read_text(encoding="utf-8")
        # 只扫数据表那一段（表体全是 tuple 字面量行）；发射函数在表之后，
        # 首版整文件扫把 `items = CSS_ITEMS…` 这类 Python 代码行当成了裸 CSS 行
        start = src.index("CSS_ITEMS = [")
        end = src.index("\ndef ", start)
        body = src[start:end]
        bad = [ln for ln in body.splitlines()
               if re.match(r'^\s+[a-zA-Z.#:@\[]', ln)
               and not ln.strip().startswith(('"', "'", "(", ")"))]
        self.assertEqual([], bad, "page_css.py 的表体里混进了 CSS 语法的裸文本行")

    def test_shipping_path_uses_the_table_not_the_file(self):
        p = pg.page_parts()
        self.assertEqual(STYLE, p["css"], "发货路径没走 page_css.emit_css()")
        # 样本页路径（传 text）仍按文件段走，保证两侧口径一致可测
        p2 = pg.page_parts(PAGE)
        self.assertEqual(STYLE, p2["css"])

    def test_mutation_a_dropped_declaration_is_caught(self):
        # 摘掉一条声明（任取数据表里最后一条顶层声明），发射结果必须对不上原文
        items = [x for x in page_css.CSS_ITEMS]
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
            self.assertNotEqual(STYLE, page_css.emit_css(items),
                                "摘掉一条声明后发射结果仍与原文相同＝这层闸是恒等式")
        finally:
            items[idx] = saved


class TestGateRunsThisFile(unittest.TestCase):
    def test_listed_in_gate(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_frontend_assembly.py", text,
                      "新增尺没登记进 run_all.OFFLINE_GROUP，改了也没人跑")


TESTS = [
    ("CSS 数据表还原", TestCssTableRoundtrips),
    ("门禁登记", TestGateRunsThisFile),
]


def main():
    ok = total = 0
    for name, case in TESTS:
        print("--", name)
        r = unittest.TextTestRunner(verbosity=1).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(case))
        total += r.testsRun
        ok += r.testsRun - len(r.failures) - len(r.errors)
    print("结果：%d/%d 通过" % (ok, total))
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
