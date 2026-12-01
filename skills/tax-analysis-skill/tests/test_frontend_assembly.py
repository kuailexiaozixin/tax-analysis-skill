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

from taxweb import page_body  # noqa: E402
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


def _walk_markup(node, bad):
    """递归看 `t` 节点：出现两处以上标签形状就算成段标记（数据表退化预警）。"""
    if node[0] == "t":
        if len(re.findall(r"</?[A-Za-z]", node[1])) >= 2:
            bad.append(node[1][:60])
        return
    if node[0] == "e":
        for kid in node[3]:
            _walk_markup(kid, bad)


class TestBodyIsATable(unittest.TestCase):
    """body 内层同样是数据表；逐字节还原与「不许塞成段 HTML」两条一起钉。"""

    def test_emit_equals_the_body_segment_byte_for_byte(self):
        m = re.search(r"<body[^>]*>", PAGE)
        seg = PAGE[m.end():PAGE.index("<script", m.end())]
        gen = page_body.emit_body()
        self.assertEqual(len(seg), len(gen), "长度就不对")
        self.assertEqual(seg, gen, "节点表发射出来的 body 与页面文件那段不等")

    def test_no_markup_runs_in_the_table(self):
        # 表里的 `t` 节点只许是标签之间的零碎文本；成段标记＝又退回「把 HTML 存字符串」。
        bad = []
        for n in page_body.BODY_ITEMS:
            _walk_markup(n, bad)
        self.assertEqual([], bad, "page_body.py 的表里出现了带标记的文本节点")

    def test_shipping_path_uses_the_table_not_the_file(self):
        p = pg.page_parts()
        self.assertEqual(page_body.emit_body(), p["body_html"],
                         "发货路径没走 page_body.emit_body()")
        p2 = pg.page_parts(PAGE)
        m = re.search(r"<body[^>]*>", PAGE)
        self.assertEqual(PAGE[m.end():PAGE.index("<script", m.end())], p2["body_html"])

    def test_mutation_dropping_a_node_is_caught(self):
        # 摘掉头一枚节点，发射结果必须对不上原文——否则上面那枚是恒等式。
        nodes = list(page_body.BODY_ITEMS)
        self.assertTrue(nodes, "body 表是空的，这层闸无从谈起")
        del nodes[0]
        self.assertNotEqual(page_body.emit_body(nodes),
                            page_body.emit_body(),
                            "摘掉一枚节点后仍还原得出来＝这层闸没在管节点表")



TESTS = [
    ("CSS 数据表还原", TestCssTableRoundtrips),
    ("body 节点表还原", TestBodyIsATable),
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
