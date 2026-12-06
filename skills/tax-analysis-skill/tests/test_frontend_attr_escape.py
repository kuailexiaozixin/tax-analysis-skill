#!/usr/bin/env python3
"""属性位、外链协议闸与请求取消面的契约用例。不联网、不开浏览器。

三件判据的服务对象换成新页后一条都没丢，只是实现从「页面 JS」变成「服务端组件 +
htmx 属性」：

1. **属性位不能靠 esc 兜底**。esc 转的是 `& < >` 与引号，**不认协议**；URL 进 href
   之前必须过 `ui.safe_href()` 那道协议闸（只放 http(s)）。
2. **同一目标的旧请求要能被取代**。查询框、搜索按钮、税种方块、页码按钮是四批不同
   元素，却都把结果写进 `#uiResults`。同步槽写 `this` 会把状态记在各自触发件上、
   互不掐，屏幕上留下的可能是最早那一轮；必须写目标选择器 `hx-sync="#uiResults:replace"`。
3. **含中文的 .bat 必须是 CRLF**。cmd 在 LF 行尾下会把多字节串按字节错位当命令执行，
   这条与代码风格无关，是启动脚本坏没坏。

用法：
    python tests/test_frontend_attr_escape.py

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
from taxweb.app import create_app  # noqa: E402

START_BAT = (ROOT / "scripts" / "taxweb" / "start_local.bat").read_bytes()
TEST_BAT = (ROOT / "run_tests.bat").read_bytes()
GITATTR = (ROOT / ".gitattributes").read_text(encoding="utf-8")


class TestProtocolGateOnHref(unittest.TestCase):
    """外链只认 http(s)，不认 esc。"""

    def test_the_gate_helper_rejects_other_protocols(self):
        self.assertTrue(ui.safe_href("https://example.com/a"))
        self.assertTrue(ui.safe_href("http://example.com/a"))
        for bad in ("javascript:alert(1)", "data:text/html,hi", "file:///etc/passwd",
                    "vbscript:msgbox", None, ""):
            self.assertIsNone(ui.safe_href(bad), f"{bad!r} 不该拿到链接")

    def test_result_card_drops_a_pseudo_protocol_link(self):
        html = ui.render(ui.result_card({"title": "某文件", "url": "javascript:alert(1)"}))
        self.assertNotIn("javascript:", html,
                         "javascript: 进了属性位：esc 不认协议，转义完照样可点")
        self.assertNotIn("<a ", html, "非 http(s) 一律降级成纯文本，不给链接")

    def test_interp_and_web_cards_go_through_the_gate(self):
        class _Server:
            tax_http = __import__("tax_http")

            def search_interpretations(self, title, keyword="", sources=None, province=""):
                return {"sources": [{"title": "解读", "url": "javascript:alert(1)",
                                     "date": "", "source_label": "某站"}]}

        html = ui.render(ui.interp_fragment(_Server(), "某法"))
        self.assertNotIn("javascript:", html)
        self.assertNotIn("href=\"javascript:", html)


class TestNoJsStringInsideHtmlAttributes(unittest.TestCase):
    """外部值不许拼进 onclick 的 JS 字符串字面量。"""

    def setUp(self):
        self.page = create_app().test_client().get("/").text

    def test_page_has_no_inline_handlers(self):
        self.assertNotIn("onclick=", self.page,
                         "页面又出现内联事件：外部值进 JS 字符串字面量，一个引号就"
                         "让整段属性解析失败、点击什么都不发生")
        self.assertNotIn("onclick=", ui.MODULE_SOURCE,
                         "ui.py 源码里也不该留内联事件写法")

    def test_the_page_uses_the_vendored_cdn_not_local_static(self):
        scripts = re.findall(r"<script[^>]*>", self.page)
        # 3.66.44（m70253）：恰两枚——HTMX CDN 一枚＋拦 _blank 的裸 <script> 一枚。
        self.assertEqual(['<script src="%s">' % ui.HTMX_SRC, "<script>"], scripts)
        self.assertIn("open_in_app", self.page)
        self.assertNotIn("/static/htmx.min.js", self.page)


class TestStaleResponsesAreCancelled(unittest.TestCase):
    """换词/翻页/点税种时，同一结果槽只保留最后一次请求。"""

    def setUp(self):
        self.page = create_app().test_client().get("/").text

    def test_every_result_trigger_shares_one_slot(self):
        triggers = re.findall(r"<[^>]*hx-post=\"/ui/results\"[^>]*>", self.page)
        self.assertGreaterEqual(len(triggers), 3,
                                 "查询框、搜索按钮、快捷税种至少三处触发")
        for tag in triggers:
            self.assertIn('hx-sync="%s"' % ui.RESULT_SYNC, tag,
                          f"这一处没挂同步槽：{tag}")
        self.assertEqual("#uiResults:replace", ui.RESULT_SYNC,
                         "策略必须是 replace，且选择器是结果容器")

    def test_no_trigger_uses_this_sync(self):
        self.assertNotIn('hx-sync="this', self.page,
                         "this 会把同步状态记在各自触发件上，四批元素互不掐")
        self.assertNotIn('hx-sync="this', ui.MODULE_SOURCE)

    def test_page_controls_share_the_same_slot(self):
        controls = ui.render(ui.Div(*ui._page_controls(
            {"effective_source": "npc", "page": 2, "size": 20},
            {"total": 60})))
        self.assertIn('hx-sync="%s"' % ui.RESULT_SYNC, controls)
        self.assertEqual(2, len(re.findall(r"<[^>]*hx-post=\"/ui/results\"", controls)))


class TestLauncherLineEndings(unittest.TestCase):
    """两枚 .bat 的行尾与编码是功能问题，不是风格问题。"""

    def test_chinese_bat_is_crlf_only(self):
        self.assertGreater(TEST_BAT.count("chcp".encode()), 0)
        self.assertNotIn(b"\n", TEST_BAT.replace(b"\r\n", b""),
                         "run_tests.bat 里出现了裸 LF：cmd 在 LF 下会把中文串按字节错位"
                         "当命令执行（实测 rc=1、'xx装' is not recognized）")
        self.assertIn(b"chcp 65001", TEST_BAT)

    def test_ascii_bat_stays_pure_ascii(self):
        non_ascii = [b for b in START_BAT if b > 0x7F]
        self.assertEqual([], non_ascii,
                         "start_local.bat 掺进了非 ASCII 字节：它靠「纯 ASCII」才不挑行尾")

    def test_gitattributes_pins_the_chinese_bat(self):
        self.assertIn("* text=auto eol=lf", GITATTR,
                      "全树 LF 这条是为了 MANIFEST 的按字节 SHA-256，不能动")
        self.assertRegex(GITATTR.replace("\r\n", "\n"),
                         r"(?m)^run_tests\.bat\s+text\s+eol=crlf\s*$")

    def test_bat_does_not_claim_a_line_ending_the_repo_does_not_keep(self):
        text = START_BAT.decode("ascii")
        # 只拦那句与 .gitattributes 对着干的旧自述；新注释里提到
        # 「run_tests.bat 被钉成 CRLF」是在陈述事实，不是自述本文件的行尾。
        self.assertNotIn("with CRLF line endings", text,
                         ".gitattributes 存的是 LF，这句自述与仓库口径互相矛盾")

    def test_dependency_gate_is_not_silent(self):
        text = START_BAT.decode("ascii")
        self.assertIn("import fastapi,fasthtml,typer,fastmcp,webview,requests", text,
                      "先探一次内嵌四端的 import，别每次启动都无条件跑 pip")
        self.assertRegex(text, r"pip install -r requirements\.txt")
        for marker in ("Dependency install failed", "still not importable"):
            self.assertIn(marker, text,
                          f"缺依赖要当场拦下来并给出「{marker}」这句话术，"
                          "静默继续只会在服务窗口里炸成一个看不懂的名字")
        self.assertRegex(
            text, r"(?ms)pip install -r requirements\.txt.*if %ERRORLEVEL% neq 0")

    def test_bat_delegates_the_bind_choice_to_the_shell(self):
        # 3.64.0 起 bat 只做依赖预检与派发，起服务与开窗全交给 shell.py。
        text = START_BAT.decode("ascii")
        self.assertRegex(
            text, r"python\s+scripts\\taxweb\\shell\.py",
            "bat 必须派发到 shell.py（原生窗＋起服务那台），不再自己 start app.py")
        self.assertNotIn('start "" http://', text,
                         "bat 不再直接 start 浏览器——开窗是 shell.py 的活")
        self.assertNotRegex(text, r"(?im)^(?!REM).*(https?://[^\s]+)",
                             "bat 的可执行行里不该再出现可浏览 URL：派发即可")
        self.assertNotIn("scripts\\taxapi", text,
                         "taxapi 载体已退役合并，bat 不应再指那条旧路径")

    def test_shell_folds_wildcard_bind_to_loopback(self):
        text = START_BAT.decode("ascii")
        self.assertIn("SERVER_ONLY", text,
                      "无窗模式（脚本/缺 WebView2 的机器）的开关要在派发注释里点明")


class TestNoDeadCssClassLeft(unittest.TestCase):

    def test_no_dead_css_class_left(self):
        css = ui.css_text()
        self.assertNotIn("cl-req", css,
                         "只有定义没有使用的类：留着它就以为计算面板的必填标记有样式在管")


class TestGateRunsThisFile(unittest.TestCase):
    def test_gate_actually_runs_this_file(self):
        sys.path.insert(0, str(ROOT / "tests"))
        import run_all

        listed = " ".join(" ".join(map(str, cmd))
                          for _name, cmd in run_all.OFFLINE_GROUP
                          if not callable(cmd))
        self.assertIn("test_frontend_attr_escape.py", listed,
                      "tests/run_all.py 的离线组没点名 test_frontend_attr_escape.py，"
                      "这一整份用例一次都不会跑")


if __name__ == "__main__":
    unittest.main(verbosity=2)