"""桌面壳的常驻尺：端口/就绪/回环三件事，外加壳指向的页面必须是现在这套前端。

刻意不开窗口——开窗要 WebView2、要桌面会话，门禁机上一闪即退的窗口只会把
测试拖成 20 秒的猜谜。窗口那一面在 2026-12-01 用 `.tmp-inspect/run63win.py`
真跑过：document.title 读到「规则的起点 — 税务问题分析与依据核查」、
`getElementById('searchInput')` 为真、关窗后进程 2.2 秒内干净退出。这里
钉的是那次的判据里可以离线复现的部分。

不测的东西：WebView2 存在性（属环境，不该由代码尺判）、真多窗弹出（属真机，
测不出）、以及桥方法的真跑（属 GUI 线程）。js_api 这一面由 3.66.44 起钉在
`TestShellOpensInApp`：只许 _LinkBridge 这一条、只许 http(s)。
"""

import ast
import socket
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
for _p in (str(SCRIPTS), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
for _n in ("core", "engines", "service"):
    _p = Path(__file__).resolve().parent.parent / "scripts" / _n
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tax_srcpath

tax_srcpath.install()

import unittest

import taxweb.shell as sh  # noqa: E402


def free_port(start=6200):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestLoopbackRule(unittest.TestCase):
    def test_loopback_literals_are_loopback(self):
        for host in ("127.0.0.1", "::1", "localhost"):
            with self.subTest(host=host):
                self.assertTrue(sh.is_loopback(host))

    def test_public_addresses_are_not(self):
        # 0.0.0.0 必须算"对外"：桌面壳默认绑它等于把本机服务摆进局域网
        for host in ("0.0.0.0", "10.1.2.3", "192.168.1.10"):
            with self.subTest(host=host):
                self.assertFalse(sh.is_loopback(host), host)
        # 空串是"未指定"，由 run() 先回落到 127.0.0.1，不该进这个判据
        self.assertFalse(sh.is_loopback(""), "空 host 不算回环，交给回落逻辑")


class TestResolvePort(unittest.TestCase):
    """端口口径一枚：TAX_PORT 写坏了回落默认，port=0 不被 or 吃掉。"""

    def test_illegal_env_port_falls_back_instead_of_crashing(self):
        from taxweb.app import resolve_port
        import os
        old = os.environ.get("TAX_PORT")
        try:
            os.environ["TAX_PORT"] = "abc"
            self.assertEqual(5080, resolve_port(None, 5080))
            os.environ["TAX_PORT"] = ""
            self.assertEqual(5080, resolve_port(None, 5080))
            os.environ["TAX_PORT"] = "5099"
            self.assertEqual(5099, resolve_port(None, 5080))
        finally:
            if old is None:
                os.environ.pop("TAX_PORT", None)
            else:
                os.environ["TAX_PORT"] = old

    def test_zero_is_an_explicit_choice(self):
        from taxweb.app import resolve_port
        self.assertEqual(0, resolve_port(0, 5080),
                         "port=0 是让 OS 分配端口的有意值，不该被 or 吃掉")

    def test_pick_port_zero_reads_back_the_os_assigned_port(self):
        # want=0 认的是「让 OS 分配」：pick_port 直接回 0 会让调用方拼出
        # http://127.0.0.1:0/... 指到不存在的端口（3.66.14 前的真行为）。
        got = sh.pick_port("127.0.0.1", 0, tries=1)
        self.assertGreater(got, 0, "pick_port(0) 把 0 交回去，health_url 会拼出 :0")
        self.assertLessEqual(got, 65535)

    def test_legit_port_still_passes(self):
        from taxweb.app import resolve_port
        self.assertEqual(5081, resolve_port(5081, 5080))


class TestPortPicking(unittest.TestCase):
    def test_busy_port_is_skipped(self):
        base = free_port()
        with socket.socket() as holder:
            holder.bind(("127.0.0.1", base))
            got = sh.pick_port("127.0.0.1", base, tries=5)
        self.assertEqual(base + 1, got, "端口被占时没顺延")

    def test_free_port_is_kept(self):
        base = free_port()
        self.assertEqual(base, sh.pick_port("127.0.0.1", base, tries=5))

    def test_exhausted_range_raises(self):
        base = free_port()
        holders = []
        try:
            for i in range(3):
                s = socket.socket()
                s.bind(("127.0.0.1", base + i))
                holders.append(s)
            with self.assertRaises(OSError):
                sh.pick_port("127.0.0.1", base, tries=3)
        finally:
            for s in holders:
                s.close()


class TestReadinessProbe(unittest.TestCase):
    def test_dead_port_is_not_ready(self):
        self.assertIsNone(sh.probe("127.0.0.1", free_port()))
        self.assertFalse(sh.wait_ready("127.0.0.1", free_port(), timeout=0.6))

    def test_health_url_shape(self):
        self.assertEqual("http://127.0.0.1:5080/api/health",
                         sh.health_url("127.0.0.1", 5080))

    def test_probe_wants_the_api_health_endpoint_not_the_page(self):
        text = (SCRIPTS / "taxweb" / "shell.py").read_text(encoding="utf-8")
        self.assertIn('/api/health', text,
                      "就绪探测必须打在 /api/health：根路径在页面没挂载时也是 200，"
                      "探它等于没探")


class TestReuseOnlyTheSameBuild(unittest.TestCase):
    """端口上那台是不是本构建：不是就别复用，否则重开窗口还是旧页面。"""

    def test_a_server_without_a_build_key_is_not_reused(self):
        # 3.66.5 之前的服务没有 build 键：它的页面可能整片过时。
        self.assertFalse(sh.server_is_current({"status": "ok"}))
        self.assertFalse(sh.server_is_current(None))

    def test_a_different_build_is_not_reused(self):
        self.assertFalse(sh.server_is_current(
            {"status": "ok", "build": "0000000000"}, want="d43fee86f8"))

    def test_the_same_build_is_reused(self):
        self.assertTrue(sh.server_is_current(
            {"status": "ok", "build": "d43fee86f8"}, want="d43fee86f8"))

    def test_a_non_ok_status_is_not_reused_even_when_build_matches(self):
        # 3.66.56 status 闸：build 对得上、status 不是 "ok" ⇒ 不是就绪。
        # 这是 audit-core-path 那条排队项——载荷自述不是就绪状态，不能因此
        # 就把窗口指过去（哪怕它伪造了对得上的 build）。
        self.assertFalse(sh.server_is_current(
            {"status": "error", "build": "d43fee86f8"}, want="d43fee86f8"))
        self.assertFalse(sh.server_is_current(
            {"build": "d43fee86f8"}, want="d43fee86f8"),
            "没有 status 的载荷同样不算就绪")

    def test_run_prefers_a_new_server_when_the_one_running_is_stale(self):
        text = (SCRIPTS / "taxweb" / "shell.py").read_text(encoding="utf-8")
        self.assertIn("server_is_current(running)", text,
                      "run() 没有按构建号判断能否复用旧服务")
        self.assertIn("另起一台", text,
                      "旧构建占着端口时要明说另起，而不是静默复用")


class TestServerThreadIsDaemon(unittest.TestCase):
    def test_thread_is_daemon_and_stops(self):
        from taxweb.app import create_app

        port = free_port()
        server, thread = sh.start_server(create_app(), "127.0.0.1", port)
        try:
            self.assertTrue(thread.daemon,
                            "非 daemon 线程会让关掉窗口后的进程退不出去")
            self.assertTrue(sh.wait_ready("127.0.0.1", port, timeout=25),
                            "服务在 25 秒内没就绪")
            self.assertEqual("ok", (sh.probe("127.0.0.1", port) or {}).get("status"))
        finally:
            server.should_exit = True
        thread.join(timeout=15)
        self.assertFalse(thread.is_alive(), "uvicorn 线程没随 should_exit 收走")


class TestShellPointAtTheRightThing(unittest.TestCase):
    def _src(self):
        return (SCRIPTS / "taxweb" / "shell.py").read_text(encoding="utf-8")

    def test_url_is_loopback_literal_not_localhost(self):
        text = self._src()
        self.assertNotIn("http://localhost", text,
                         "技能约定 URL 一律 127.0.0.1，不写 localhost")

    def test_no_file_url_shortcut(self):
        # file:// 会让前端 23 条相对 /api/ 调用解析成 file:///api/…，整面断掉。
        # 只钉"开窗的实参不是 file 串"——docstring 里那句解释为什么不用它，
        # 按字面存在判就会把说明文字当缺陷（尺别咬自己的注释）。
        tree = ast.parse(self._src())
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                    and n.func.attr == "create_window":
                lit = [ast.unparse(a) for a in list(n.args) + [k.value for k in n.keywords]]
                self.assertFalse(any("file:" in x for x in lit), lit)

    def test_shell_has_only_the_link_bridge(self):
        # 3.66.44 破例订正：壳只许挂 _LinkBridge 这条桥。页面走 /api/* 不变，
        # 桥只干「开新窗」这一件页面自己干不了的事；除它之外不得有第二条。
        # 钉得出三件：①create_window 的 js_api 实参是 _LinkBridge() 本身；
        # ②桥类只有 open_in_app 一个方法；③不碰 file/open/subprocess 这些口子。
        tree = ast.parse(self._src())
        calls = [n for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == "create_window"]
        # 两处：主窗（带缓存门 url）＋桥内新窗。主窗必须挂 _LinkBridge 桥。
        self.assertEqual(2, len(calls), "开窗恰两处：主窗＋桥内新窗")
        bridged = [c for c in calls if any(k.arg == "js_api" for k in c.keywords)]
        self.assertEqual(1, len(bridged), "主窗没挂桥，原文链接又跳回系统浏览器")
        kw = {k.arg: k.value for k in bridged[0].keywords}
        self.assertIsInstance(kw["js_api"], ast.Call)
        self.assertEqual("_LinkBridge",
                         getattr(kw["js_api"].func, "id", None),
                         "js_api 必须是 _LinkBridge()，不许是任意对象")
        for n in ast.walk(tree):
            if isinstance(n, ast.ClassDef) and n.name == "_LinkBridge":
                methods = [x.name for x in n.body
                           if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))]
                self.assertEqual(["open_in_app"], methods,
                                 "桥的方法只许 open_in_app 一个，页面能力不许膨胀")
                for sub in ast.walk(n):
                    if isinstance(sub, ast.Name) and sub.id in ("open", "eval"):
                        self.fail("桥里出现了 %s，桥不许碰文件/求值" % sub.id)
                break
        else:
            self.fail("找不到 _LinkBridge 类")

    def test_create_window_passes_an_http_url(self):
        # 开窗传的是变量 url：钉「url 这个变量的来源是 http 格式串」
        text = self._src()
        self.assertIn('url = "http://%s:%d/?v=%d"', text,
                      "create_window 的 url 变量必须由带缓存门的 http 格式串拼出")
        self.assertIn("int(time.time())", text,
                      "?v= 必须每次启动都变，否则 WebView2 复用旧文档")
        tree = ast.parse(text)
        seen_url_var = False
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                    and n.func.attr == "create_window":
                args = [ast.unparse(a) for a in n.args]
                # 主窗传变量 url；桥内新窗传 u（参数名清洗后的本地变量）。
                if any(a.strip() == "url" for a in args):
                    seen_url_var = True
        self.assertTrue(seen_url_var,
                        "主窗 create_window 没把变量 url 传进去")


class TestShellOpensInApp(unittest.TestCase):
    """3.66.44 m70253：点链接在应用内开新页面，不跳系统浏览器、不整窗替换。

    三件套：①settings 的 False 在 create_window 之前设；②桥只认 http(s)；
    ③页面脚本与桥两头对齐（拦 _blank、调 open_in_app）。真新窗弹出只能真机
    验（GUI 线程），这里钉可离线复现的判据。
    """

    def _src(self):
        return (SCRIPTS / "taxweb" / "shell.py").read_text(encoding="utf-8")

    def test_link_bridge_exists_and_rejects_non_http(self):
        # 桥要能直接 import 出来跑（不起窗）：http 建、javascript: 拒。
        import taxweb.shell as sh
        bridge = sh._LinkBridge()
        seen = []
        orig = None
        import webview as _wv
        orig = _wv.create_window
        _wv.create_window = lambda title, url, *a, **k: seen.append((title, url)) or object()
        try:
            self.assertTrue(bridge.open_in_app("https://example.com/a"))
            self.assertFalse(bridge.open_in_app("javascript:alert(1)"))
            self.assertFalse(bridge.open_in_app("file:///C:/x"))
            self.assertFalse(bridge.open_in_app(""))
        finally:
            _wv.create_window = orig
        self.assertEqual(1, len(seen), "非法 URL 不许建窗，合法的恰好建一窗")
        self.assertEqual("https://example.com/a", seen[0][1])

    def test_settings_false_set_before_create_window(self):
        text = self._src()
        i_set = text.find('webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False')
        i_win = text.find("webview.create_window(title, url")
        self.assertGreaterEqual(i_set, 0, "没设 OPEN_EXTERNAL_LINKS_IN_BROWSER=False")
        self.assertLess(i_set, i_win,
                        "settings 必须在 create_window 之前设，否则第一窗拾到默认值")

    def test_page_html_carries_the_blank_link_interceptor(self):
        from taxweb import ui
        html = ui.page_html()
        self.assertIn('a[target="_blank"]', html, "页面没带拦 _blank 的脚本")
        self.assertIn("open_in_app", html, "脚本没调壳桥 open_in_app")

    def test_blank_links_stay_in_the_html(self):
        # 语义保留：六枚原文链接仍是 target="_blank"，拦的那段在页上接住它。
        # 无壳直开浏览器时也没有矛盾——pywebview 不在场，脚本不接管。
        for mod in ("ui.py", "ui_panels.py"):
            src = (SCRIPTS / "taxweb" / mod).read_text(encoding="utf-8")
            self.assertIn('target="_blank"', src, "%s 里的原文链接丢了 _blank" % mod)


class TestGateRunsThisFile(unittest.TestCase):
    def test_listed_in_gate(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_desktop_shell.py", text,
                      "新增尺没登记进 run_all.OFFLINE_GROUP，改了也没人跑")


TESTS = [
    ("回环判据", TestLoopbackRule),
    ("端口口径", TestResolvePort),
    ("端口顺延", TestPortPicking),
    ("就绪探测", TestReadinessProbe),
    ("服务线程与关停", TestServerThreadIsDaemon),
    ("壳指向的东西", TestShellPointAtTheRightThing),
    ("应用内开新窗", TestShellOpensInApp),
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
