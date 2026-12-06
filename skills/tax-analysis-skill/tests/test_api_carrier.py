#!/usr/bin/env python3
"""服务载体的契约面用例（3.64.0 起：原生 FastAPI，旧栈已整体退役）。

这文件存在的理由：`scripts/service/tax_server.py` 的路由体在 3.63.0 换载体时一行未改，
3.64.0 按用户令（m48861「整个技能移除Flask，改用FastAPI」）才改成原生的
`@app.get/@app.post`。这种「载体换掉、语义必须一模一样」的改法最容易被后来的
重构悄悄破坏，而且破坏点不在业务逻辑里，看 diff 看不出来。落地的判据来自
2026-11-30 的双栈对跑（48 档、逐字段比对，脚本 `.tmp-inspect/parity63.py`）与
2026-12-01 的退役冒烟，这里把当场验出来的六件事钉成常驻尺：

1. `(body, status)` 元组要变成**真状态码**：`taxweb.webapi._TupleRoute` 在序列化
   之前把它拆成 `JSONResponse`。FastAPI 默认会把元组当数据序列化成
   `[{"…"},404]` 且回 HTTP 200——那一档实测就是这样炸的。
2. 路由表的**方法与路径**要仍是那 34 枚（3.64.4 起含八条 `/ui*`）：`mock.patch.object(tax_server, …)` 在
   服务用例里有 129 处，靠的就是「这些名字挂在 tax_server 命名空间、路由从那儿
   登记」这条契约。
3. 模块级 `request` 代理要按请求隔离（并发 120 发实测零串号），否则会把上一个
   请求的正文喂给下一个。
4. 非 JSON 内容体走 400 并给那句「请求体要是一个 JSON 对象」。退役前 Flask 的 415
   与兼容层的 400 是两个出口，现在合成一条（登记在 references/compatibility.md）。
5. 仓库里不许再出现 `from flask import`，也不许再出现 `flask_compat`：
   `scripts/taxweb/flask_compat.py` 已删除，载体只有一台，留着第二条路就是留着
   两份行为。
6. `python scripts/taxweb/app.py` 直跑不许半瘫。2026-12-01 实测过那一坑：直跑时
   本文件是 `__main__`，裸导入会把承载层载成第二枚模块对象（各持一只
   contextvar），包装器 set 的那只没人读，凡碰 `request.*` 的路由全 500——GET 全
   200、POST 全 500，而测试侧因为全走包内导入而全绿。`start_local.bat` 用的恰是
   这条直跑路径，所以这一刀必须真起子进程来钉。

不测的东西：各路由的业务语义——那在 `test_server_routes.py`（已换成 ASGI 客户端）。
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
for _p in (str(SCRIPTS), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
for _n in ("core", "engines", "service"):
    _p = Path(__file__).resolve().parent.parent / "scripts" / _n
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

import tax_srcpath
tax_srcpath.install()

import tax_server  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402
from taxweb.app import create_app  # noqa: E402


def client():
    return TestClient(create_app())


class TestStatusCodesAreReal(unittest.TestCase):
    """元组返回必须变成真状态码，不能变成 JSON 数组。"""

    def test_error_returns_carry_their_status(self):
        c = client()
        for path, body, want in (
            ("/api/search", {}, 400),
            ("/api/search", {"keyword": "x", "source": "nope"}, 400),
            ("/api/search", {"keyword": "x", "size": "abc"}, 400),
            ("/api/calc", {"骨架": "不存在"}, 400),
        ):
            with self.subTest(path=path, body=body):
                r = c.post(path, json=body)
                self.assertEqual(want, r.status_code)
                self.assertIsInstance(r.json(), dict, "元组被当成数据序列化了")
                self.assertIn("error", r.json())

    def test_body_is_never_a_two_element_status_array(self):
        # `[{"error": …}, 400]` 这种形状＝兼容层没拆元组，是本轮最危险的回归
        r = client().post("/api/search", json={})
        self.assertFalse(isinstance(r.json(), list), r.text)

    def test_path_params_are_not_query_params(self):
        # FastAPI 若在端点签名里声明同名路径参，会把它当必填 query：
        # `{"loc":["query","bbbs_id"],"type":"missing"}` + 422。26 条路由都不许这样。
        # 判据只看「响应体不是 query 校验的 422」，所以把这几条路由的取数打桩掉：
        # 不打桩就等于让离线门禁真打一次 flk.npc.gov.cn（2026-12-01 实测漏过，
        # 表现为 InsecureRequestWarning），网络慢或对方限流时会把这条尺拖成假红。
        c = client()
        empty = lambda *a, **k: {"detail": {}, "results": [], "paragraphs": []}
        with mock.patch.object(tax_server, "fetch_detail", empty), \
                mock.patch.object(tax_server, "_download_and_extract", lambda *a, **k: []), \
                mock.patch.object(tax_server, "search_interpretations", empty), \
                mock.patch.object(tax_server, "_search_web_broad", lambda *a, **k: []):
            for path in ("/api/detail/AAA", "/api/text/BBB",
                         "/api/interpretations/CCC", "/api/web-related/DDD",
                         "/api/analysis/templates/EEE"):
                with self.subTest(path=path):
                    r = c.get(path)
                    ctype = r.headers.get("content-type", "")
                    body = r.text if ctype.startswith("application/json") else ""
                    self.assertNotIn('"query"', body,
                                     "路径参被当 query 校验了（%s）：%s"
                                     % (r.status_code, body[:120]))
        # 路径参要真落到 handler：templates/<key> 是纯本地校验那条
        r = client().get("/api/analysis/templates/does-not-exist")
        self.assertEqual(404, r.status_code, r.text[:160])
        self.assertIn("does-not-exist", r.text,
                      "路径参没落到 handler 上：" + r.text[:160])


class TestRouteTableIsTheNativeOne(unittest.TestCase):
    """44 枚路由、方法与路径逐条核，且都从 tax_server 登记。

    3.64.4 起多出八条 `/ui*`（含一枚 `/static/htmx.min.js`），3.64.5 再加九条面板路由
    （`/ui/guide`·`/ui/guide/search`·`/ui/calc` 两法·`/ui/panel/close`·`/ui/wb`·
    `/ui/wb/example`·`/ui/wb/blank-intake`·`/ui/wb/{step}`），3.64.8 加 `/ui/quick`
    （快捷税种行的「展开其余」换的就是那一行）——它们与 /api/* 用的是同一台 `Web`，
    只是交付 HTML 片段，所以必须进同一张表，不许另立一套路由。
    3.64.12 按用户令 m55829 把交互框架换成官方 CDN 那枚钉了版本号的 URL，仓内副本与
    供给它的 `/static/htmx.min.js` 路由一并撤掉——这张表少了一枚，判据在
    `test_frontend_ui.py::test_the_asset_route_is_gone`。
    """

    EXPECTED = {
        ("/", ("GET",)),
        ("/api/search", ("POST",)),
        ("/api/detail/{bbbs_id}", ("GET",)),
        ("/api/text/{bbbs_id}", ("GET",)),
        ("/api/ai-interpret/{bbbs_id}", ("GET",)),
        ("/api/interpretations/{bbbs_id}", ("GET",)),
        ("/api/web-related/{bbbs_id}", ("GET",)),
        ("/api/quick-tax-types", ("GET",)),
        ("/api/calc", ("GET",)),
        ("/api/calc", ("POST",)),
        ("/api/classify", ("POST",)),
        ("/api/coverage", ("POST",)),
        ("/api/analysis/plan", ("POST",)),
        ("/api/analysis/gather", ("POST",)),
        ("/api/analysis/answer", ("POST",)),
        ("/api/analysis/templates", ("GET",)),
        ("/api/analysis/templates/{key}", ("GET",)),
        ("/api/cases", ("POST",)),
        ("/api/paper", ("POST",)),
        ("/api/ledger", ("POST",)),
        ("/api/inspection", ("POST",)),
        ("/api/intake/blank", ("GET",)),
        ("/api/intake", ("POST",)),
        ("/api/reconcile", ("POST",)),
        ("/api/controls", ("POST",)),
        ("/api/health", ("GET",)),
        ("/ui", ("GET",)),
        ("/ui.css", ("GET",)),
        ("/ui/results", ("POST",)),
        # 3.66.52：筛选条件记忆的召回出口（按检索词读回最近一组筛选回填筛选栏）。
        # htmx 交换目标，错误档也回 200 HTML（口径同 3.66.8/10/47），进这张表钉住。
        ("/ui/filter/recall", ("POST",)),
        ("/ui/quick", ("GET",)),
        ("/ui/modal", ("GET",)),
        ("/ui/blank", ("GET",)),
        ("/ui/modal/interp", ("GET",)),
        ("/ui/modal/web", ("GET",)),
        # 3.64.6：AI 解读那一页拆两支——GET 只交说明与代价，POST 才真调模型。
        # 比对键是「路径＋单枚方法」，两支各列一行（与 /ui/calc 同写法）。
        ("/ui/modal/ai", ("GET",)),
        ("/ui/modal/ai", ("POST",)),
        # 3.64.5：三块面板的入口与出口。`/ui/wb/{step}` 是一枚通配，不是十三枚——
        # 步骤名在 handler 里对 `_WB_STEPS`／`_WB_TOOLS` 校验，认不出的回 400。
        ("/ui/guide", ("GET",)),
        ("/ui/guide/search", ("GET",)),
        ("/ui/calc", ("GET",)),
        ("/ui/calc", ("POST",)),
        ("/ui/panel/close", ("GET",)),
        ("/ui/wb", ("GET",)),
        # 3.66.11：`/ui/wb/example` 与 `/ui/wb/blank-intake` 二枚孤儿 JSON 路由已撤——
        # 页面从不调它（示例正交由 `panels.example_body()` 服务端渲进面板），空白摄入
        # 表格走 `/api/intake/blank`；二者再入路由表只会让本表虚高两枚。
        ("/ui/wb/{step}", ("POST",)),
    }

    def test_registered_pairs(self):
        # FastAPI 自带 /docs、/redoc、/openapi.json 三枚，不属载体路由，排除
        builtin = {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}
        seen = set()
        for route in client().app.routes:
            if getattr(route, "path", "") in builtin:
                continue
            methods = tuple(sorted(getattr(route, "methods", []) or []))
            for m in methods:
                if m in ("HEAD", "OPTIONS"):
                    continue
                seen.add((route.path, (m,)))
        self.assertEqual(sorted(self.EXPECTED), sorted(seen),
                         "路由表与 44 枚清单不符：多=%s 少=%s" % (
                             sorted(seen - self.EXPECTED), sorted(self.EXPECTED - seen)))

    def test_the_panel_step_tables_point_at_real_handlers(self):
        """`/ui/wb/{step}` 是通配，步骤名对的是两张表——表里的 handler 名必须还在。

        通配路由不进路由表，改名任何一枚 handler 都不会让上一枚用例变红，而面板
        会在运行时 KeyError。这一档把「面板指到的函数名」钉在 tax_server 上。
        """
        for table in (tax_server._WB_STEPS, tax_server._WB_TOOLS):
            for step, handler in table.items():
                self.assertIs(tax_server,
                              sys.modules.get(handler.__module__, None),
                              "面板步骤 %s 指的 handler 不在这台模块上" % step)
                self.assertTrue(callable(getattr(tax_server, handler.__name__, None)),
                                "面板步骤 %s 指的 handler 名字取不到" % step)

    def test_stub_targets_still_live_on_tax_server(self):
        """服务用例打桩的 18 枚名字必须还挂在 tax_server 上。

        搬走任何一枚（比如图省事让路由直接 import 引擎模块）都会让 129 处
        `mock.patch.object(tax_server, …)` 打空桩——测试照样绿，但测的是真网络。
        """
        names = ("search_tax", "search_fgk", "search_chinatax", "aggregate_search",
                 "fetch_detail", "_download_and_extract",
                 "search_interpretations", "_search_web_broad", "detect_intent",
                 "resolve_tax_type", "SEARCH_SOURCES", "TAX_TYPE_KEYWORDS",
                 "TEMPLATE_KEYS", "UNROUTED_NOTE", "tax_llm", "tax_related",
                 "tax_analyze", "tax_calc", "tax_paper", "tax_cases",
                 "tax_coverage", "tax_intake", "tax_ledger",
                  # 3.64.4：`/ui/modal` 的 article 档打的是这枚名字
                  "fetch_article_body", "app")
        missing = [n for n in names if not hasattr(tax_server, n)]
        self.assertEqual([], missing)


class TestRequestIsPerRequest(unittest.TestCase):
    """模块级 `request` 必须按请求隔离：并发下不许串号。"""

    def test_concurrent_posts_keep_their_own_bodies(self):
        c = client()
        words = ["增值税", "印花税", "契税", "资源税", "关税", "房产税",
                 "车船税", "城镇土地使用税"]
        seen = []
        lock = threading.Lock()
        real = tax_server.search_tax

        def spy(keyword, *a, **kw):
            # 读的是代理看到的正文，不是 handler 传进来的那个参数：
            # tax_server.py:612-613 在归类命中时会把 keyword 换成本体法名，
            # 拿参数比正文会假红（2026-12-01 首跑实测读到 8 枚法名）。
            with lock:
                seen.append(tax_server.request.get_json()["keyword"])
            return {"results": [], "total": 0}

        import unittest.mock as mock
        with mock.patch.object(tax_server, "search_tax", spy):
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(
                    lambda w: c.post("/api/search", json={"keyword": w, "source": "npc"}),
                    words * 4))
        self.assertEqual(len(words) * 4, len(seen), "并发下有请求没进来")
        self.assertEqual(sorted(words * 4), sorted(seen), "读到的关键词与请求不对应")


class TestStaticServingIsConfined(unittest.TestCase):
    def test_index_serves_the_frontend(self):
        r = client().get("/")
        self.assertEqual(200, r.status_code)
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn(b"<html", r.content.lower())

    def test_parent_traversal_does_not_escape(self):
        # 这一层不挂静态目录（3.64.0 退役了 send_from_directory，前端也没有磁盘
        # 入口文件），所以任何带 `..` 的地址都不该把仓库根的文件发出去。
        c = client()
        for probe in ("/../requirements.txt", "/%2e%2e/requirements.txt",
                      "/..%2fSKILL.md"):
            with self.subTest(probe=probe):
                r = c.get(probe, follow_redirects=False)
                self.assertNotEqual(200, r.status_code, r.text[:120])
                if r.status_code == 200:
                    self.assertNotIn("version:", r.text, "静态服务把仓库根的文件发出去了")


class TestBodyParsing(unittest.TestCase):
    def test_non_json_body_is_400(self):
        r = client().post("/api/classify", content="不是 JSON",
                          headers={"content-type": "text/plain"})
        self.assertEqual(400, r.status_code)
        self.assertIn("JSON", r.json()["error"])

    def test_json_body_that_is_not_an_object_is_400(self):
        # 走 _json_body 的路由才谈得上"是不是对象"：/api/search 用的是裸
        # request.get_json()，传数组在换载体前后都是 500（tax_server.py 里
        # data.get AttributeError），属既有面、与载体无关，别在这枚尺上当回归追。
        r = client().post("/api/classify", content=json.dumps(["a"]),
                          headers={"content-type": "application/json"})
        self.assertEqual(400, r.status_code)
        self.assertIn("对象", r.json()["error"])

    def test_oversized_body_is_413_json_with_the_same_error_envelope(self):
        # 超限的拒体必须走统一信封 {"error": "…"}：413 是中间件这一层唯一
        # 不经路由的拒绝档，裸 Response(413) 会回「空正文、无 content-type」，
        # 与本层「错误正文的键一律 error」的契约（webapi.WEB_ERROR）不一致。
        from taxweb.webapi import WebContextMiddleware
        big = "x" * (WebContextMiddleware.MAX_BODY + 1)
        r = client().post("/api/classify", content=big,
                          headers={"content-type": "application/json"})
        self.assertEqual(413, r.status_code)
        self.assertIn("application/json", r.headers.get("content-type", ""))
        self.assertIn("上限", r.json()["error"])


class TestCarrierIsGoneFromTheRuntime(unittest.TestCase):
    """载体只有一台：scripts/ 与 search_source/ 连「flask」这个字都不许再出现。

    3.64.0 起旧兼容层整份删除（m48861），所以这枚不再是「flask 只许住在兼容层
    里」，而是全仓运行时文件零 flask 字面——`sys.modules["flask"] = shim` 那种
    偷换、叙述句里留旧名，都会让装了 flask 与没装的机器走出两份行为、读代码也
    看不出这文件不在 Flask 上跑。扫描面含 `scripts/taxweb/`（退役件就死在这儿）。
    """
    SCAN = (list(SCRIPTS.glob("*.py")) + sorted((SCRIPTS / "taxweb").glob("*.py"))
            + sorted((ROOT / "search_source").glob("*/*.py")))

    def test_no_direct_legacy_import(self):
        hits = []
        for p in self.SCAN:
            t = p.read_text(encoding="utf-8")
            if re.search(r"^\s*(from flask import|import flask)\b", t, re.M):
                hits.append(str(p.relative_to(ROOT)))
            if 'sys.modules["flask"]' in t or "sys.modules['flask']" in t:
                hits.append(str(p.relative_to(ROOT)) + " (sys.modules 偷换)")
        self.assertEqual([], hits)

    def test_not_a_word_left_anywhere(self):
        strays = []
        for p in self.SCAN:
            if "flask" in p.read_text(encoding="utf-8").lower():
                strays.append(str(p.relative_to(ROOT)).replace("\\", "/"))
        self.assertEqual([], strays, "退役件或叙述残留——旧名字不该再进运行时文件")


class TestOneCarrierModuleOnly(unittest.TestCase):
    """承载层的可变状态只许有一份（2026-12-01 直跑缺陷的静态面与守卫面）。

    那一坑的完整链：`app.py` 在 `__main__` 下裸 `import webapi` 拿到的承载层
    与包内那份是两枚模块、各持一只 `_current` contextvar ⇒ 中间件 set 的没人读 ⇒
    凡碰 `request.*` 的路由全 500。这里钉三刀：源头不许裸导入、包 `__init__`
    的守卫真会咬、直跑路径真起服务打一发 POST。
    """

    def test_no_bare_carrier_import_in_shipped_code(self):
        # 源头闸：scripts/ 与 search_source/ 不许出现裸 `from webapi import`／
        # `import webapi`——唯一合法名是 `taxweb.webapi`（裸名会让 scripts/taxweb
        # 那一层被挂上 sys.path 时多出第二份）。本文件自己也遵守：探测守卫那
        # 次 import 在子进程里，不算。
        hits = []
        for p in self.SCAN:
            t = p.read_text(encoding="utf-8")
            if re.search(r"^\s*(from webapi import|import webapi)\b", t, re.M):
                hits.append(str(p.relative_to(ROOT)))
        self.assertEqual([], hits, "裸导入会把承载层载成第二枚模块对象")

    SCAN = list(SCRIPTS.glob("*.py")) + sorted(
        (SCRIPTS / "taxweb").glob("*.py")) + sorted(
        (ROOT / "search_source").glob("*/*.py"))

    def _scan(self):
        return self.SCAN

    def test_package_init_guard_fires_on_a_second_copy(self):
        # 守卫闸：`taxweb/__init__.py` 那道双份检查不是摆设——子进程里先
        # `import webapi`（裸）再 `import taxweb` 必须炸 ImportError。
        # 用子进程是因为本进程已经载过 taxweb，重复导入不会重新执行守卫。
        # `-c` 单串写 try/except 会被引号转义咬（首版 SyntaxError），改用临
        # 时 .py 落盘执行——门禁直跑测试文件没有 conftest，别依赖 pytes
        # tmp_path。
        import textwrap
        probe = Path(tempfile.mkdtemp(prefix="tax-guard-")) / "probe.py"
        probe.write_text(textwrap.dedent("""
            import sys
            # 复刻直跑场景的两条 path：脚本目录（scripts/taxweb，裸 import 从
            # 这儿命中 webapi.py）＋ scripts/（app.py 会自己挂上，
            # import taxweb 从这儿命中包）。两条都在，双份载入才会发生。
            sys.path.insert(0, %r)
            sys.path.insert(0, %r)
            import webapi
            try:
                import taxweb
                print("NO-GUARD")
            except ImportError as e:
                print("GUARDED:", "载了两份" in str(e))
        """) % (str(SCRIPTS), str(SCRIPTS / "taxweb")), encoding="utf-8")
        r = subprocess.run([sys.executable, str(probe)], capture_output=True,
                           text=True, encoding="utf-8", cwd=str(ROOT))
        self.assertIn("GUARDED: True", r.stdout, r.stdout + r.stderr)

    def test_direct_boot_serves_post_routes(self):
        # 真值闸：`python scripts/taxweb/app.py`（start_local.bat 用的那条）
        # 真起子进程，探活后打一发 POST。修好之前这一发是 500（GET 全 200、
        # POST 全 500——六套尺走 TestClient 的包内导入，全绿看不到这个）。
        port = _free_port()
        env = dict(os.environ)
        env["TAX_PORT"] = str(port)
        env["TAX_BIND"] = "127.0.0.1"
        env["TAX_CACHE_DIR"] = tempfile.mkdtemp(prefix="tax-carrier-boot-")
        env["PYTHONHOME"] = ""
        with subprocess.Popen(
                [sys.executable, str(SCRIPTS / "taxweb" / "app.py")],
                cwd=str(ROOT), env=env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT) as proc:
            try:
                base = "http://127.0.0.1:%d" % port
                deadline = time.time() + 30
                ready = False
                while time.time() < deadline:
                    try:
                        with urllib.request.urlopen(base + "/api/health",
                                                    timeout=2) as r:
                            ready = r.status == 200
                            if ready:
                                break
                    except Exception:
                        time.sleep(0.5)
                self.assertTrue(ready, "服务 30 秒没就绪")
                req = urllib.request.Request(
                    base + "/api/classify",
                    data=json.dumps({"text": "研发费用加计扣除",
                                     "question": "研发费用加计扣除的口径"}).encode(),
                    headers={"content-type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=20) as r:
                    self.assertEqual(200, r.status)
                    body = r.read().decode("utf-8", "replace")
                    self.assertIn("question", body[:200])
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except Exception:
                    proc.kill()



class TestGateRunsThisFile(unittest.TestCase):
    """本尺必须真跑在门禁里——一枚没人调的尺比没尺更糟（假安全）。"""

    def test_listed_in_offline_group(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_api_carrier.py", text,
                      "新增尺没登记进 run_all.OFFLINE_GROUP，改了也没人跑")


TESTS = [
    ("状态码是真码不是数组", TestStatusCodesAreReal),
    ("路由表与打桩面", TestRouteTableIsTheNativeOne),
    ("request 按请求隔离", TestRequestIsPerRequest),
    ("静态服务受限", TestStaticServingIsConfined),
    ("正文解析", TestBodyParsing),
    ("运行时零旧栈字面", TestCarrierIsGoneFromTheRuntime),
    ("承载层只有一份", TestOneCarrierModuleOnly),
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
