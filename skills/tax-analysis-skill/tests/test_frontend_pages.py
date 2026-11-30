#!/usr/bin/env python3
"""页面装配层（scripts/taxweb/pages.py）的常驻尺。

3.63.0 这一刀把首页从「直发 `frontend/index.html`」改成「FastHTML 组件装配」。改的
动机是让页面层真的用上 FastHTML（用户令：用 FastHTML 替代目前的 HTML 前端），但**交付
物必须仍是同一份页面**——那文件里有六枚尺文件钉着的逐行字面（转义面、取消面、委托面、
零余量计数），任何重排都会把那些判据一起推翻，而且红点会出现在别的文件里。

所以这里钉三件事：

1. **逐字节等价**：`render_page()` 的输出必须与 `frontend/index.html` 一字节不差。
   这是这一刀的全部承诺，也是最硬的那把尺——它同时覆盖了换行、属性顺序、注释与
   那枚 `<link rel="icon" href="data:,">`。
2. **服务出去的就是这份**：`GET /` 的响应体等于 `render_page()`，也等于文件本身；
   并且文档里只有一枚 `<script>`、且它是内联的（六枚尺文件都按「文档第一枚
   `<script>`」取应用 JS，htmx 一类的 `<script src>` 插进来就会全取错块）。
3. **拆分口径不能靠猜**：`page_parts()` 在缺 `<style>`/`<script>`/`<body>`/`<title>`
   任一枚锚时必须抛错，不许静默补一份默认页面——静默补就会在页面文件被搬走之后
   仍然渲染出一份"看起来对"的旧骨架。

不测的东西：CSS/JS 的内容本身（那属 `test_frontend_attr_escape.py` 等六枚尺）、
pywebview 开窗（属 `test_desktop_shell.py`）、服务端渲染结果面（本轮未做）。
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
for _p in (str(SCRIPTS), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tax_srcpath

tax_srcpath.install()

import taxweb.pages as pg  # noqa: E402

PAGE = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")


class TestRenderedPageIsTheFile(unittest.TestCase):
    def test_render_is_byte_identical_to_the_file(self):
        out = pg.render_page()
        self.assertEqual(len(PAGE), len(out), "渲染结果与页面文件长度就不一样")
        self.assertEqual(PAGE, out, "页面装配与 frontend/index.html 不再逐字节相同")

    def test_doctype_and_lang(self):
        out = pg.render_page()
        self.assertTrue(out.startswith("<!DOCTYPE html>\n"), repr(out[:40]))
        self.assertIn('<html lang="zh-CN">', out[:200])
        self.assertTrue(out.endswith("</html>\n"), repr(out[-40:]))


class TestAnchorsSurviveRender(unittest.TestCase):
    """六枚尺文件的取块口径：计数必须与文件一致，一条不多一条不少。"""

    ANCHORS = (
        "<!DOCTYPE html>",
        "<html lang=",
        "<head>",
        "</head>",
        "<body>",
        "</body>",
        "</html>",
        "<script>",
        "</script>",
        "<style>",
        "</style>",
        '<div class="filters-bar" id="filtersBar">',
        "<!-- ═══ RESULTS",
        'class="filter-group"',
        'id="filterSource"',
        'id="footerSources"',
        "addEventListener(",
    )

    def test_anchor_counts_match_the_file(self):
        out = pg.render_page()
        for a in self.ANCHORS:
            with self.subTest(anchor=a):
                self.assertEqual(PAGE.count(a), out.count(a),
                                 "%r 的枚数变了：文件 %d / 渲染 %d"
                                 % (a, PAGE.count(a), out.count(a)))

    def test_exactly_one_inline_script(self):
        out = pg.render_page()
        self.assertEqual(1, len(re.findall(r"<script[^>]*>", out)),
                         "文档里出现多枚 script，尺取「第一枚」就会拿错块")
        self.assertEqual(0, out.count("<script src"),
                         "内联之外又注入了外链脚本")
        m = re.search(r"<script[^>]*>(.*?)</script>", out, re.S)
        self.assertTrue(m and "function " in m.group(1),
                        "第一枚 script 里不是应用 JS")


class TestPartsSplit(unittest.TestCase):
    def test_parts_carry_the_six_pieces(self):
        p = pg.page_parts(PAGE)
        self.assertEqual(sorted(["title", "viewport", "head_extra", "css",
                                 "body_html", "js"]), sorted(p))
        self.assertIn("税务", p["title"])
        self.assertIn("width=device-width", p["viewport"])
        # 段首尾的换行不能丢：尺文件按行取内容，挤成一行就全错位
        self.assertTrue(p["css"].startswith("\n"), "CSS 段开头少了换行")
        self.assertTrue(p["css"].endswith("\n"), "CSS 段结尾少了换行")
        self.assertTrue(p["js"].startswith("\n"), "JS 段开头少了换行")
        self.assertTrue(p["body_html"].endswith("\n"), "BODY 段结尾少了换行")
        self.assertGreater(len(p["js"]), 60000)

    def test_missing_anchor_raises_instead_of_defaulting(self):
        # 删锚而不是改锚的字面：`<scriptx>` 仍能被 `<script[^>]*>` 匹配上，
        # 那种"破坏"根本没破坏到口径。
        for name, anchor in (("style", "<style>"), ("script", "<script>"),
                             ("body", "<body>"), ("title", "<title>")):
            self.assertEqual(1, PAGE.count(anchor), "%s 锚不再唯一，本测试的拆法要改" % name)
            with self.subTest(missing=name):
                with self.assertRaises(ValueError):
                    pg.page_parts(PAGE.replace(anchor, "", 1))


class TestRouteServesTheRenderedPage(unittest.TestCase):
    def test_root_returns_the_rendered_document(self):
        from starlette.testclient import TestClient

        from taxapi.app import create_app

        r = TestClient(create_app()).get("/")
        self.assertEqual(200, r.status_code)
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("charset=utf-8", r.headers.get("content-type", "").lower())
        self.assertEqual(pg.render_page(), r.text)
        self.assertEqual(PAGE, r.text)


class TestGateRunsThisFile(unittest.TestCase):
    def test_listed_in_gate(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_frontend_pages.py", text,
                      "新增尺没登记进 run_all.OFFLINE_GROUP，改了也没人跑")


TESTS = [
    ("渲染与文件等价", TestRenderedPageIsTheFile),
    ("锚点计数", TestAnchorsSurviveRender),
    ("拆分口径", TestPartsSplit),
    ("路由交付的就是这份", TestRouteServesTheRenderedPage),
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
