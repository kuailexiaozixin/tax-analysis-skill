#!/usr/bin/env python3
"""前端属性位与请求取消面的契约用例。不联网、不开浏览器。

三件被真事逼出来的判据，逐条钉住：

1. **属性位不能靠 esc 兜底**。`esc()` 走 textContent→innerHTML，它转的是 `& < >` 与
   引号，**不认协议**：`javascript:` 转义完照样是一个可点的 href；反过来，URL 里一个
   引号就能把属性顶开。2026-11-30 用探针页实测过这两形（同一天还实测出：把标题拼进
   `onclick="viewLaw('…')"` 的字符串字面量，只要标题里有一个引号，整段属性解析失败、
   点击看起来没反应——函数根本没被调用，不是「跳转错了」而是「什么都不发生」）。
2. **长请求要能取消**。弹窗里那几发（全文／官方解读／相关网页／AI）单发可达几十秒，
   换省份、切标签页、关弹窗都不会让在跑的那一发停下来；回包按到达先后写同一个
   innerHTML，屏幕留下的可能是最早那次、页脚写的却是最后一次选的站点。
3. **含中文的 .bat 必须是 CRLF**。cmd 在 LF 行尾下会把多字节串按字节错位当命令执行
   （实测 `LF + chcp 65001 + 中文 echo` ⇒ rc=1、`'xx装' is not recognized`），
   这条与代码风格无关，是启动脚本坏没坏。

用法：
    python tests/test_frontend_attr_escape.py

退出码：全过 0，有失败 1。
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
START_BAT = (ROOT / "scripts" / "taxweb" / "start_local.bat").read_bytes()
TEST_BAT = (ROOT / "run_tests.bat").read_bytes()
GITATTR = (ROOT / ".gitattributes").read_text(encoding="utf-8")


def _script_block():
    m = re.search(r"<script[^>]*>(.*?)</script>", HTML, re.S)
    assert m, "index.html 里找不到内联 <script> 块"
    return m.group(1)


JS = _script_block()


def _fn(name):
    """取某个函数从签名到下一个顶层 function 之前的片段。

    renderResults 里面还嵌着一枚 statusBadge，这条尺要的是卡片渲染那一段，
    所以另外给一个按标记切片的入口，别拿「下一个 function」当终点。
    """
    i = JS.index("function %s(" % name)
    j = JS.find("\nfunction ", i + 1)
    return JS[i:len(JS) if j < 0 else j]


def _between(start, end):
    i = HTML.index(start)
    j = HTML.index(end, i)
    return HTML[i:j]


class TestNoJsStringInsideHtmlAttributes(unittest.TestCase):
    """外部来的值不许拼进 onclick 的 JS 字符串字面量。"""

    def test_result_card_has_no_inline_viewLaw_call(self):
        self.assertNotIn('onclick="viewLaw(', HTML,
                         "卡片又把标题拼回 onclick 字面量了：一个引号就让整段属性解析失败，"
                         "点击什么都不发生（2026-11-30 探针实测）")

    def test_card_carries_values_as_data_attributes(self):
        self.assertIn('data-law-id="${esc(sid)}"', HTML,
                      "ID 要留在 data 属性里，交给事件委托去读")
        self.assertIn('data-law-title="${rawTitle}"', HTML,
                      "标题走已 esc 的 data 属性（rawTitle 就是 esc(item.title)）")

    def test_delegation_is_attached_on_load(self):
        self.assertIn(".result-card[data-law-id]", HTML,
                      "挂接点：委托选择器必须与卡片的 data 属性同名，否则点击静默失效")
        self.assertIn("e.target.closest(", HTML)
        self.assertGreaterEqual(HTML.count("addEventListener("), 3,
                                "委托挪走之后 DOMContentLoaded 里应仍有挂载点；"
                                "掉到 2 说明这层接线被删了")

    def test_npc_button_does_not_interpolate_the_id(self):
        self.assertNotIn("window.open('https://flk.npc.gov.cn/detail?id=${", HTML,
                         "NPC 原页面那枚按钮不许再把 ID 拼回属性字面量")
        body = _fn("openNpcPage")
        self.assertIn("encodeURIComponent(_modalLawId)", body,
                      "地址在这一处拼，ID 必须过编码")

    def test_no_interpolated_value_left_in_onclick_except_local_indices(self):
        bad = []
        for m in re.finditer(r"onclick=\"([^\"]*)\"", HTML):
            v = m.group(1)
            if "${" not in v:
                continue
            for expr in re.findall(r"\$\{([^}]*)\}", v):
                if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*(\.[a-zA-Z_][a-zA-Z0-9_]*)?"
                                    r"|\s*i\s*|\s*ri\s*", expr):
                    bad.append((v, expr))
        self.assertEqual([], bad,
                         "onclick 里出现局部索引以外的插值：本地循环下标可以，"
                         "外部来的值不行（它进的是 JS 字符串而不是文本节点）")


class TestProtocolGateOnHref(unittest.TestCase):
    """href 的属性位只认协议，不认转义。"""

    def test_gate_helper_exists_and_rejects_other_protocols(self):
        self.assertIn("function isHttpUrl(u){return /^https?:\\/\\/", JS,
                      "协议闸只认 http(s)，别的方案一律不给链接")
        self.assertIn("function safeHref(u){return isHttpUrl(u)?u:'#';}", JS,
                      "非干净 http(s) 一律降级成 #，而不是原样给链接")

    def test_both_card_families_use_the_gate(self):
        interp = _fn("loadInterpretationsTab")
        web = _fn("loadWebRelatedTab")
        for name, body in (("官方解读卡片", interp), ("相关网页卡片", web)):
            self.assertIn("safeHref(item.url)", body,
                          f"{name} 的 href 没过协议闸")
            self.assertNotIn('href="${item.url', body,
                             f"{name} 又把原始 URL 拼进属性了")
            self.assertNotIn('href="${esc(item.url', body,
                             f"{name} 用 esc 当协议闸——esc 不认协议，javascript: 照样可点")

    def test_result_card_link_goes_through_the_same_gate(self):
        body = _between("const url=item.url||'';", "const openTag=")
        self.assertIn("isHttpUrl(url)?url:''", body,
                      "非 NPC 条目的原文链接同样要过协议闸")

    def test_modal_title_is_escaped(self):
        self.assertIn("<h2>📜 ${esc(title)}</h2>", HTML,
                      "弹窗标题是来源给的字符串，进 innerHTML 就要 esc")

    def test_law_header_fields_are_escaped(self):
        body = _fn("renderLawTextTab")
        for key in ("publish_date", "effective_date", "issuing_authority"):
            self.assertNotIn("${d.%s||" % key, body,
                             f"全文页眉的 {key} 未 esc 直插")


class TestStaleResponsesAreCancelled(unittest.TestCase):
    """换选择／切页／关弹窗之后，旧回包不许再写屏幕。"""

    def test_round_helper_aborts_the_previous_call(self):
        body = _fn("beginRound")
        self.assertIn("_rounds[key].abort()", body,
                      "同键的上一发必须先掐掉")
        self.assertIn("new AbortController()", body)
        self.assertIn("stale:()=>_rounds[key]!==ctrl", body,
                      "回包前要认一次自己是不是已被取代")

    def test_close_and_reopen_kill_everything_in_flight(self):
        self.assertIn("abortAllRounds()", _fn("closeModal"),
                      "关弹窗不掐请求＝下一部法规的回包会写进新弹窗")
        self.assertIn("abortAllRounds()", _fn("viewLaw"),
                      "换一部法规＝换一整套在跑的请求")

    def test_all_five_rounds_pass_a_signal(self):
        self.assertEqual(5, JS.count("const round=beginRound("),
                         "轮次该有五处：interp/web/law/ai/aiGate")
        # `{signal:round.signal}` 已经涵盖了带前置逗号的那一形，别加两遍。
        self.assertEqual(5, JS.count("{signal:round.signal}"),
                         "每一发都要把 signal 交给 fetch")
        self.assertGreaterEqual(JS.count("round.stale()"), 5,
                                "每支回包前都得认一次 stale")

    def test_abort_is_not_retried_as_a_network_failure(self):
        body = _fn("fetchWithRetry")
        m = re.search(r"}catch\(e\)\{(.*?)if\(e\.name==='TypeError'", body, re.S)
        assert m, "fetchWithRetry 的网络错分支形状变了，这条尺要跟着重写"
        self.assertIn("AbortError", m.group(1),
                      "主动取消不是网络故障：AbortError 必须在重试判定之前直接抛出")

    def test_stale_wins_over_writing(self):
        for name in ("loadInterpretationsTab", "loadWebRelatedTab",
                     "generateAiInterpret"):
            body = _fn(name)
            self.assertIn("if(round.stale())return;", body,
                          f"{name} 写回容器前没认轮次")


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
        # 3.64.0 起 bat 只做依赖预检与派发，起服务与开窗全交给 shell.py：
        # TAX_BIND/TAX_PORT 跟随、通配折回 loopback、端口顺延、就绪探测、复用已跑
        # 服务——这些都由 shell.py 做（其判据在 tests/test_desktop_shell.py）。
        # bat 里再写一遍同一段逻辑就是第二条路，会漂。所以这里只钉「派发正确＋
        # bat 自己不硬编可浏览地址」。
        text = START_BAT.decode("ascii")
        self.assertRegex(
            text, r"python\s+scripts\\taxweb\\shell\.py",
            "bat 必须派发到 shell.py（原生窗＋起服务那台），不再自己 start app.py")
        self.assertNotIn('start "" http://', text,
                         "bat 不再直接 start 浏览器——开窗是 shell.py 的活")
        # 地址判断全在 shell.py；bat 里连一条带端口的可浏览 URL 都不该有
        # （REM 注释里提到 127.0.0.1 是陈述 shell.py 的默认值，不是可执行地址）。
        self.assertNotRegex(text, r"(?im)^(?!REM).*(https?://[^\s]+)",
                            "bat 的可执行行里不该再出现可浏览 URL：派发即可")
        self.assertNotIn("scripts\\taxapi", text,
                         "taxapi 载体已退役合并，bat 不应再指那条旧路径")

    def test_shell_folds_wildcard_bind_to_loopback(self):
        # 通配折回 loopback 这条行为从 bat 迁到 shell.py，判据也得跟着搬到这边
        # 来钉（test_desktop_shell.py 有窗口的完整闸，这里只补「bat 派发的确是
        # 那台会折回的壳」这层契约，避免 bat 与 shell 两头都没人记这条历史教训）。
        text = START_BAT.decode("ascii")
        self.assertIn("SERVER_ONLY", text,
                      "无窗模式（脚本/缺 WebView2 的机器）的开关要在派发注释里点明")

    def test_no_dead_css_class_left(self):
        style = re.search(r"<style[^>]*>(.*?)</style>", HTML, re.S).group(1)
        self.assertNotIn("cl-req", style,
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
