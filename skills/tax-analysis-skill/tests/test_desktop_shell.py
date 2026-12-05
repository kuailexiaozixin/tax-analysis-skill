"""桌面壳的常驻尺：端口/就绪/回环三件事，外加壳指向的页面必须是现在这套前端。

刻意不开窗口——开窗要 WebView2、要桌面会话，门禁机上一闪即退的窗口只会把
测试拖成 20 秒的猜谜。窗口那一面在 2026-12-01 用 `.tmp-inspect/run63win.py`
真跑过：document.title 读到「规则的起点 — 税务问题分析与依据核查」、
`getElementById('searchInput')` 为真、关窗后进程 2.2 秒内干净退出。这里
钉的是那次的判据里可以离线复现的部分。

不测的东西：WebView2 存在性（属环境，不该由代码尺判）、js_api（壳故意不挂桥，
`test_shell_has_no_js_bridge` 只钉「不挂」这一条）。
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

    def test_shell_has_no_js_bridge(self):
        # 页面已经有 /api/*，再挂 js_api 就是同一件事的第二条路。
        # 注：shell.py 的注释里出现"js_api"这个词是在解释为什么不挂，
        # 所以钉的是真传参 `js_api=`，不是字面存在。
        tree = ast.parse(self._src())
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                    and n.func.attr == "create_window":
                self.assertNotIn("js_api", [k.arg for k in n.keywords],
                                 "开窗传了 js_api，页面就多了第二条通路")

    def test_create_window_passes_an_http_url(self):
        # 开窗传的是变量 url：钉「url 这个变量的来源是 http 格式串」
        text = self._src()
        self.assertIn('url = "http://%s:%d/?v=%d"', text,
                      "create_window 的 url 变量必须由带缓存门的 http 格式串拼出")
        self.assertIn("int(time.time())", text,
                      "?v= 必须每次启动都变，否则 WebView2 复用旧文档")
        tree = ast.parse(text)
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                    and n.func.attr == "create_window":
                args = [ast.unparse(a) for a in n.args]
                self.assertTrue(any("url" in a for a in args),
                                "create_window 没把 url 传进去：%s" % args)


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
