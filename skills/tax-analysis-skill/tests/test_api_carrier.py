#!/usr/bin/env python3
"""服务载体的契约面用例（3.63.0 起：Flask → taxapi/FastAPI）。

这文件存在的理由：`scripts/tax_server.py` 的 1371 行路由体一行未改，改的只是
L52 那枚 import——Flask 换成了 `scripts/taxapi/flask_compat.py`。这种「载体换掉、
代码不动」的改法最容易被后来的重构悄悄破坏，而且破坏点不在路由文件里，看 diff
看不出来。落地的判据来自 2026-11-30 的双栈对跑（48 档、逐字段比对，脚本
`.tmp-inspect/parity63.py`），这里把当时验出来的六件事钉成常驻尺：

1. 兼容层必须把 Flask 的 `(body, status)` 元组转成**真状态码**。FastAPI 默认
   会把元组当数据序列化成 `[{"…"},404]` 且回 HTTP 200——那一档实测就是这样炸的。
2. 路由表的**方法与路径**要仍是那 26 枚：`mock.patch.object(tax_server, …)` 在
   服务用例里有 129 处，靠的就是「这些名字挂在 tax_server 命名空间、路由从那儿
   登记」这条契约。
3. 模块级 `request` 代理要按请求隔离（并发 120 发实测零串号），否则会把上一个
   请求的正文喂给下一个。
4. `send_from_directory` 只做静态服务，路径穿越必须 404，不能顺着 `..` 出去。
   3.63.0 起首页改由 FastHTML 装配（`scripts/taxweb/pages.py`），路由不再用它，但它仍是
   兼容层对外的四件之一，所以直接对它本体钉一刀，别留一枚没人走的门。
5. 非 JSON 内容体走 400 并给那句「请求体要是一个 JSON 对象」（与 Flask 的 415
   是登记过的偏离，见 references/compatibility.md）。
6. 仓库里不许再出现 `from flask import`：载体只有一台，留着第二条路就是留着
   两份行为。

不测的东西：各路由的业务语义——那在 `test_server_routes.py`（已换成 ASGI 客户端）。
"""

import json
import re
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
for _p in (str(SCRIPTS), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tax_srcpath
tax_srcpath.install()

import tax_server  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402
from taxapi.app import create_app  # noqa: E402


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


class TestRouteTableIsTheFlaskOne(unittest.TestCase):
    """26 枚路由、方法与路径逐条核，且都从 tax_server 登记。"""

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
                         "路由表与 26 枚清单不符：多=%s 少=%s" % (
                             sorted(seen - self.EXPECTED), sorted(self.EXPECTED - seen)))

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
                 "tax_coverage", "tax_intake", "tax_ledger", "app")
        missing = [n for n in names if not hasattr(tax_server, n)]
        self.assertEqual([], missing)


class TestRequestProxyIsPerRequest(unittest.TestCase):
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
        # 路由面上不该有任何一条把仓库根的文件发出去：既没挂静态目录，
        # 兼容层的 send_from_directory 也只认 frontend/ 下那一枚文件。
        c = client()
        for probe in ("/../requirements.txt", "/%2e%2e/requirements.txt",
                      "/..%2fSKILL.md"):
            with self.subTest(probe=probe):
                r = c.get(probe, follow_redirects=False)
                self.assertNotEqual(200, r.status_code, r.text[:120])
                if r.status_code == 200:
                    self.assertNotIn("version:", r.text, "静态服务把仓库根的文件发出去了")

    def test_send_from_directory_still_confines(self):
        # 首页路由 3.63.0 起不再用 send_from_directory（改走 taxweb.pages），
        # 但兼容层对外四件里它还在：直接对本体钉，别留一枚没人走的门。
        from taxapi.flask_compat import send_from_directory

        for probe in ("..%2f..%2fSKILL.md", "../SKILL.md", "..%2f..%2fdata"):
            with self.subTest(probe=probe):
                r = send_from_directory(str(ROOT / "frontend"), probe)
                self.assertEqual(404, r.status_code, probe)
                self.assertNotIn(b"version:", getattr(r, "body", b""), probe)
        resp = send_from_directory(str(ROOT / "frontend"), "index.html")
        self.assertTrue(getattr(resp, "body", b"") or resp.path)


class TestBodyParsing(unittest.TestCase):
    def test_non_json_body_is_400(self):
        r = client().post("/api/classify", content="不是 JSON",
                          headers={"content-type": "text/plain"})
        self.assertEqual(400, r.status_code)
        self.assertIn("JSON", r.json()["error"])

    def test_json_body_that_is_not_an_object_is_400(self):
        # 走 _json_body 的路由才谈得上"是不是对象"：/api/search 用的是裸
        # request.get_json()，传数组在 Flask 时代就是 500（tax_server.py:488
        # data.get AttributeError），属既有面、与载体无关，别在这枚尺上当回归追。
        r = client().post("/api/classify", content=json.dumps(["a"]),
                          headers={"content-type": "application/json"})
        self.assertEqual(400, r.status_code)
        self.assertIn("对象", r.json()["error"])


class TestFlaskIsGoneFromTheRuntime(unittest.TestCase):
    """载体只有一台：scripts/ 与 search_source/ 不许再有 `from flask import`。

    `sys.modules["flask"] = shim` 那种偷换也不要——装了 flask 与没装的机器会走出
    两份行为，读代码也看不出这文件不在 Flask 上跑。
    """
    SCAN = list((SCRIPTS).glob("*.py")) + sorted((ROOT / "search_source").glob("*/*.py"))

    def test_no_direct_flask_import(self):
        hits = []
        for p in self.SCAN:
            t = p.read_text(encoding="utf-8")
            if re.search(r"^\s*(from flask import|import flask)\b", t, re.M):
                hits.append(str(p.relative_to(ROOT)))
            if 'sys.modules["flask"]' in t or "sys.modules['flask']" in t:
                hits.append(str(p.relative_to(ROOT)) + " (sys.modules 偷换)")
        self.assertEqual([], hits)

    def test_compat_layer_is_where_flask_lives(self):
        # 唯一允许出现 Flask 字面的运行时文件是兼容层与它的使用者
        allowed = {"scripts/taxapi/flask_compat.py", "scripts/taxapi/__init__.py",
                   "scripts/tax_server.py", "scripts/tax_service.py",
                   "scripts/tax_related.py", "scripts/tax_doc.py"}
        strays = []
        for p in self.SCAN:
            rel = str(p.relative_to(ROOT)).replace("\\", "/")
            if rel in allowed:
                continue
            if "flask" in p.read_text(encoding="utf-8").lower():
                strays.append(rel)
        self.assertEqual([], strays)


class TestGateRunsThisFile(unittest.TestCase):
    """本尺必须真跑在门禁里——一枚没人调的尺比没尺更糟（假安全）。"""

    def test_listed_in_offline_group(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_api_carrier.py", text,
                      "新增尺没登记进 run_all.OFFLINE_GROUP，改了也没人跑")


TESTS = [
    ("状态码是真码不是数组", TestStatusCodesAreReal),
    ("路由表与打桩面", TestRouteTableIsTheFlaskOne),
    ("request 按请求隔离", TestRequestProxyIsPerRequest),
    ("静态服务受限", TestStaticServingIsConfined),
    ("正文解析", TestBodyParsing),
    ("Flask 退役干净", TestFlaskIsGoneFromTheRuntime),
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
