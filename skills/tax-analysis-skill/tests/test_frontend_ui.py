# -*- coding: utf-8 -*-
"""服务端装配的新页面（`/ui`）：纯 Python 组件、零 HTML/CSS/JS 字面、弹窗对所有源开放。

这一层守七件事（用户令 m48768「前端页面用 FastHTML 完全替代，纯 Python 代码，
无 HTML、CSS 和 JavaScript」＋ m49953「弹窗只支持 NPC 条目，这个缺失比较大」）：

1. **源码层零标记字面**：`scripts/taxweb/ui.py` 里不许出现小写标签字面、内联事件
   属性、`javascript:`、样式块或 JS 函数体。样式来自 `page_css.emit_css()`，
   交互来自 HTMX 的声明式属性（`**{"hx-…": …}`），所以这条判据是可以静态扫的。
2. **页面不再读 `frontend/index.html`**：`GET /ui` 的文档由组件现拼，骨架里带
   `hx-post="/ui/results"` 与结果容器；页面里出现的那枚 `<script>` 只能是
   `/static/htmx.min.js` 的 src 引用，不许有内联脚本。
3. **弹窗按源三档，对所有条目开放**：结果片段里每一枚卡片都带一枚打开弹窗的
   按钮；NPC 条目 `kind=npc`，其余源 `kind=article`。旧页面那句「非 NPC 库条目，
   点开无弹窗」在这一层必须不存在。
4. **片段路由的取数走 tax_server 的既有名字**：面板不另写一套校验，`_run()` 把
   表单归一后交回同一枚 handler，错误话术一字不改。
5. **三块面板的状态不在浏览器里**：引导四步、算式表单、工作台六页每次交互一次
   请求，片段整段替换；面板的折叠就是「槽位里有没有东西」，不写脚本也不靠
   `open` 属性。
6. **弹窗四枚标签页各自接一条取数请求**（`TestModalTabs`）：只有题面没接取数＝
   点不动的死字；「官方解读」那一页的省份下拉也在这一格里，丢了它「按省查解读」
   这条真能力就没有入口。
7. **渲出去的每个类名都在 CSS 表里**：样式表只有那 113 枚类名，凭空写一枚就是
   没样式。这条只能落在渲染结果上（源码正则扫不到按 type 取的动态类名）。

   状态码口径（本批定，见 `_panel_error` 与 `/ui/results` 的注释）：htmx 2.0.7
   默认把 `[45]..` 记成不交换，读者做得出的动作（留空搜索、算式不填、条目号留空）
   一律 200＋把原话渲进片段；真状态码只留给读者点不到的档（认不出的 step／slot／
   下拉外的 tool）。`/api/*` 一侧状态码一律不动。

外加两枚变异自检：把「非 NPC 不开弹窗」写回去、把一段 HTML 字面塞进源码，
都必须红。跑法同目录其它用例：`python tests/test_frontend_ui.py`。
"""
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))

import tax_server  # noqa: E402
from taxweb.app import create_app  # noqa: E402
from taxweb.ui import MODULE_SOURCE  # noqa: E402
from taxweb.ui_panels import MODULE_SOURCE as PANELS_SOURCE  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402


def client():
    return TestClient(create_app())


NPC_ITEM = {
    "id": "AAA111", "title": "中华人民共和国增值税法", "source_label": "国家法律法规数据库",
    "url": "https://flk.npc.gov.cn/detail?id=AAA111", "date": "2024-12-01",
    "status": "现行有效", "_source": "npc",
}
CHINATAX_ITEM = {
    "id": "", "title": "国家税务总局关于增值税若干征管事项的公告",
    "source_label": "国家税务总局", "url": "https://www.chinatax.gov.cn/chinatax/n810341/n1801090/c102088/catalog.shtml",
    "date": "2026-11-05", "_source": "chinatax",
}
SHUI5_ITEM = {
    "id": "", "title": "增值税进项税额抵扣实务十问", "source_label": "税屋",
    "url": "https://www.shui5.cn/article/c7/125031.html", "date": "2025-06-18",
    "_source": "shui5",
}

SEARCH_RESULT = {
    "keyword": "增值税", "total": 3,
    "results": [NPC_ITEM, CHINATAX_ITEM, SHUI5_ITEM],
    "sources_searched": ["npc", "chinatax", "shui5"],
}


class TestSourceIsPurePython(unittest.TestCase):
    """用户要的是「无 HTML、CSS 和 JavaScript」——那就静态扫得出。"""

    def test_no_markup_literals_in_the_module(self):
        # 两枚装配模块同一口径：`ui.py` 是检索面与弹窗，`ui_panels.py` 是三块面板。
        src = MODULE_SOURCE + PANELS_SOURCE
        # 小写标签字面（div/span/script/…）。FastHTML 的组件名首字母大写，
        # `<!DOCTYPE` 以 `!` 开头，都不该被这条命中。
        tags = re.findall(r"<[a-z][a-z0-9-]*[\s/>]", src)
        self.assertEqual([], sorted(set(tags)), "模块里出现了标签字面")

    def test_no_inline_event_handlers_or_script_urls(self):
        src = MODULE_SOURCE + PANELS_SOURCE
        for pat, why in ((r"\bon(?:click|change|input|keydown)\s*=", "内联事件属性"),
                         (r"javascript\s*:", "伪协议"),
                         (r"\bfunction\s*\(", "JS 函数体"),
                         (r"\bdocument\.", "DOM 访问")):
            self.assertIsNone(re.search(pat, src), "模块里出现了%s" % why)

    def test_style_comes_from_the_table_not_a_literal(self):
        # 样式必须是现拼的那张表：字节数与 page_css 一致，且源码里没有裸声明行。
        from taxweb.page_css import emit_css
        import inspect
        from taxweb import ui

        self.assertIn("emit_css", inspect.getsource(ui))
        self.assertGreater(len(emit_css()), 18000)
        for name, src in (("ui", ui.MODULE_SOURCE),
                          ("ui_panels", PANELS_SOURCE)):
            self.assertIsNone(re.search(r"[;-]\s*[a-z-]+\s*:\s*[^;\n]+\s*;", src),
                              "%s 里写了 CSS 声明字面" % name)


class TestUiPage(unittest.TestCase):
    def test_page_renders_from_components(self):
        r = client().get("/ui")
        self.assertEqual(200, r.status_code)
        self.assertIn("text/html", r.headers["content-type"])
        body = r.text
        self.assertIn("<!DOCTYPE html>", body)
        self.assertIn('lang="zh-CN"', body)
        self.assertIn('id="uiQuery"', body)
        self.assertIn('hx-post="/ui/results"', body)
        self.assertIn('hx-target="#uiResults"', body)
        self.assertIn('href="/ui.css"', body)

    def test_only_script_is_the_vendored_htmx(self):
        body = client().get("/ui").text
        scripts = re.findall(r"<script[^>]*>", body)
        self.assertEqual(1, len(scripts), "页面里 <script> 应只剩框架注入的那一枚")
        self.assertIn("/static/htmx.min.js", scripts[0])
        self.assertNotIn("function ", body.split("</link>")[-1][:200])

    def test_css_route_serves_the_table(self):
        from taxweb.page_css import emit_css

        r = client().get("/ui.css")
        self.assertEqual(200, r.status_code)
        self.assertIn("text/css", r.headers["content-type"])
        self.assertEqual(emit_css(), r.text)

    def test_htmx_asset_is_served_from_the_repo(self):
        # 离线可用：htmx 是仓内 vendor 件，不许指 CDN。
        r = client().get("/static/htmx.min.js")
        self.assertEqual(200, r.status_code)
        self.assertGreater(len(r.content), 40000)
        self.assertNotIn("cdn.jsdelivr", client().get("/ui").text.lower())


class TestResultsPartial(unittest.TestCase):
    """结果片段服务端渲染；每一枚卡片都能开弹窗——这是 m49953 那条缺口的正面判据。"""

    def _post(self, payload=None):
        with mock.patch.object(tax_server, "search_tax",
                               return_value=dict(SEARCH_RESULT)), \
             mock.patch.object(tax_server, "detect_intent", return_value=None), \
             mock.patch.object(tax_server, "resolve_tax_type", return_value=None):
            return client().post("/ui/results", json=payload or {"keyword": "增值税"})

    def test_every_card_offers_the_modal(self):
        r = self._post()
        self.assertEqual(200, r.status_code)
        html = r.text
        self.assertIn('kind=npc', html)
        self.assertIn('kind=article', html)
        self.assertEqual(3, html.count('hx-get="/ui/modal'),
                         "三枚条目应各有一枚开弹窗的按钮")
        self.assertNotIn("点开无弹窗", html)
        self.assertNotIn("非 NPC 库条目", html)

    def test_source_badges_and_dates_are_rendered(self):
        html = self._post().text
        self.assertIn("source-label", html)
        self.assertIn("中华人民共和国增值税法", html)
        self.assertIn("2026-11-05", html)

    def test_empty_keyword_keeps_the_words_but_not_the_status(self):
        # 留空点搜索是读者做得出的动作。htmx 2.0.7 的默认 `responseHandling` 把
        # `[45]..` 记成 swap:false＋error（本仓 vendor 件实测），非 2xx 不回片段
        # ⇒ 面板这一侧必须 200，把服务端原话渲进空态；`/api/search` 那侧仍 400，
        # 两个入口各有各的读者。这句话术两处一字不差。
        r = self._post({"keyword": "  "})
        self.assertEqual(200, r.status_code)
        self.assertIn("keyword required", r.text)
        self.assertNotIn('hx-get="/ui/modal', r.text)
        api = client().post("/api/search", json={"keyword": "  "})
        self.assertEqual(400, api.status_code)
        self.assertEqual("keyword required", api.json()["error"])

    def test_no_hits_says_so_without_a_card(self):
        with mock.patch.object(tax_server, "search_tax",
                               return_value={"keyword": "zzz", "total": 0,
                                             "results": [], "sources_searched": []}), \
             mock.patch.object(tax_server, "detect_intent", return_value=None), \
             mock.patch.object(tax_server, "resolve_tax_type", return_value=None):
            html = client().post("/ui/results", json={"keyword": "zzz"}).text
        self.assertIn("没有检索到", html)
        self.assertNotIn('hx-get="/ui/modal', html)


class TestModalByKind(unittest.TestCase):
    """三档：NPC 走 bbbs_id 全接口；总局/法规库服务端抓正文；其余给直链＋按标题查。"""

    def test_npc_modal_has_four_tabs(self):
        with mock.patch.object(tax_server, "_download_and_extract",
                               return_value=["第一条 为了……", "第二条 ……"]), \
             mock.patch.object(tax_server, "fetch_detail", return_value={
                 "title": "中华人民共和国增值税法", "status": "现行有效",
                 "publish": "2024-12-01", "effective": "2026-01-01",
                 "authority": "全国人民代表大会", "doc_no": ""}):
            html = client().get("/ui/modal", params={"kind": "npc", "id": "AAA111",
                                                     "title": "增值税法"}).text
        self.assertIn("原文", html)
        self.assertIn("官方解读", html)
        self.assertIn("AI 解读", html)
        self.assertIn("相关网页", html)
        self.assertIn("第一条", html)

    def test_article_modal_uses_server_side_body_fetch(self):
        with mock.patch.object(tax_server, "fetch_article_body",
                               return_value={"ok": True, "text": "全文要点：进项税额按第二条扣。",
                                             "note": "取回自税务总局文章页"}):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "chinatax",
                "url": "https://www.chinatax.gov.cn/x.shtml",
                "title": "关于增值税征管事项的公告"}).text
        self.assertIn("进项税额按第二条扣", html)
        # 按标题查解读/相关网页，不许要求 bbbs_id
        self.assertIn("官方解读", html)
        self.assertNotIn("获取全文失败", html)

    def test_article_modal_falls_back_to_the_direct_link(self):
        with mock.patch.object(tax_server, "fetch_article_body",
                               return_value={"ok": False, "error": "上游非 200"}):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "shui5",
                "url": "https://www.shui5.cn/article/c7/125031.html",
                "title": "进项税额抵扣实务十问"}).text
        self.assertIn("https://www.shui5.cn/article/c7/125031.html", html)
        self.assertIn("上游非 200", html)

    def test_javascript_url_is_not_followed(self):
        # URL 过协议闸：`javascript:` 之类的值不许进 href，也不许去抓。
        with mock.patch.object(tax_server, "fetch_article_body") as fb:
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "shui5",
                "url": "javascript:alert(1)", "title": "x"}).text
        fb.assert_not_called()
        self.assertNotIn('href="javascript', html)

    def test_missing_arguments_are_400(self):
        r = client().get("/ui/modal", params={"kind": "npc"})
        self.assertEqual(400, r.status_code)

    def test_interpretations_tab_by_title(self):  # 见 TestModalTabs：标签页判据
        with mock.patch.object(tax_server, "search_interpretations",
                               return_value={"total": 1, "sources": [
                                   {"title": "关于增值税法若干执行口径的解读",
                                    "url": "https://www.chinatax.gov.cn/a.html",
                                    "source_label": "国家税务总局", "date": "2025-02-02"}],
                                   "searched_at": "2026-12-01 10:00:00"}):
            html = client().get("/ui/modal/interp", params={
                "title": "中华人民共和国增值税法"}).text
        self.assertIn("官方解读", html)
        self.assertIn("若干执行口径", html)

    def test_web_related_tab_by_title(self):
        # 桩形照 `tax_server` 的注解写：`_search_web_broad`/`_search_practice_sources`
        # 都交回 (条目, 说明) **元组**。写成分配的桩＝这一档永远绿（3.64.6 的自伤）。
        with mock.patch.object(tax_server, "_search_web_broad",
                               return_value=([{"title": "增值税法十条实务问答",
                                               "url": "https://www.shui5.cn/a.html",
                                               "source_label": "税屋"}], "")), \
             mock.patch.object(tax_server, "_search_practice_sources",
                               return_value=([], "")):
            html = client().get("/ui/modal/web", params={
                "title": "中华人民共和国增值税法"}).text
        self.assertIn("实务问答", html)


class TestModalTabs(unittest.TestCase):
    """四枚标签页各自接一条取数请求；只有题面＝点不动的死字。

    这一档抓到的缺陷形状很容易漏：3.64.4 把弹窗搬到服务端时，标签的**字**渲出来了
    （原文／官方解读／AI 解读／相关网页），取数却只接了第一条；旧页面里另外三条
    fetch 各自带着什么，片段里没有对应物。同一格里还丢了省份下拉——37 枚，
    只有「官方解读」这一页真按省份换检索站点，丢了它这条能力就没有入口。

    容器口径：`#uiModalBody` 只许在骨架上出现一次。片段自带同名 id，下一次替换
    就找不到门（3.64.5 面板返工的同一课）。
    """

    NPC = {"kind": "npc", "id": "AAA111", "title": "增值税法", "tab": "law"}

    def _stubs(self):
        return (mock.patch.object(tax_server, "fetch_detail", return_value={
                    "title": "中华人民共和国增值税法", "status": "现行有效"}),
                mock.patch.object(tax_server, "_download_and_extract",
                                  return_value=["第一条 为了……"]),
                mock.patch.object(tax_server, "search_interpretations",
                                  return_value={"total": 1, "sources": [
                                      {"title": "若干执行口径的解读",
                                       "url": "https://www.chinatax.gov.cn/a.html",
                                       "source_label": "国家税务总局",
                                       "date": "2025-02-02"}]}),
                mock.patch.object(tax_server, "_search_web_broad",
                                  return_value=([{"title": "实务十问",
                                                   "url": "https://www.shui5.cn/b.html",
                                                   "source_label": "税屋"}], "")),
                mock.patch.object(tax_server, "_search_practice_sources",
                                  return_value=([], "实务两源这一轮被拦")))

    def test_the_three_off_tabs_are_real_requests(self):
        f1, f2, f3, f4, f5 = self._stubs()
        with f1, f2, f3, f4, f5:
            html = client().get("/ui/modal", params=self.NPC).text
        # 替换单位是整张卡（`#uiModalCard`）：target 若指正文容器，点一次标签
        # 就把 tab 条连同剩下的链接换掉了，读者再也切不回「原文」。
        self.assertEqual(3, html.count('hx-target="#uiModalCard"'),
                         "四枚标签里除当前页外应有三枚各带一条取数请求")
        for want in ("/ui/modal/interp", "/ui/modal/ai", "/ui/modal/web"):
            self.assertIn(want, html, "这一枚标签没有接到取数路由：%s" % want)

    def test_the_tab_bar_survives_a_tab_switch(self):
        # 上面那条 target 的直接后果：换页之后四枚题面还在，还能再点。
        f1, f2, f3, f4, f5 = self._stubs()
        with f1, f2, f3, f4, f5:
            html = client().get("/ui/modal", params=dict(self.NPC,
                                                         tab="interp")).text
        for want in ("原文", "官方解读", "AI 解读", "相关网页"):
            self.assertIn(want, html)
        self.assertIn('class="tab-btn active"', html)   # 当前页要标出来
        self.assertGreaterEqual(html.count('hx-target="#uiModalCard"'), 3)

    def test_the_body_host_appears_exactly_once(self):
        f1, f2, f3, f4, f5 = self._stubs()
        for tab in ("law", "interp", "web", "ai"):
            with f1, f2, f3, f4, f5:
                html = client().get("/ui/modal", params=dict(self.NPC, tab=tab)).text
            self.assertEqual(1, html.count('id="uiModalBody"'),
                             "tab=%s 的片段与骨架重名" % tab)

    def test_every_tab_delivers_its_own_words(self):
        f1, f2, f3, f4, f5 = self._stubs()
        with f1, f2, f3, f4, f5:
            law = client().get("/ui/modal", params=dict(self.NPC, tab="law")).text
            interp = client().get("/ui/modal/interp", params={
                "title": "中华人民共和国增值税法"}).text
            web = client().get("/ui/modal/web", params={
                "title": "中华人民共和国增值税法"}).text
            ai = client().get("/ui/modal/ai", params={"id": "AAA111"})
        self.assertIn("第一条", law)
        self.assertIn("若干执行口径", interp)
        self.assertIn("实务十问", web)
        # 闸门默认关着：这一页必须先说清「会花谁的钱、怎么开」，不生成
        self.assertEqual(200, ai.status_code)
        self.assertIn("TAX_ENABLE_PAID_LLM=1", ai.text)
        self.assertNotIn("解读：", ai.text)

    def test_the_interp_tab_carries_the_province_picker(self):
        f1, f2, f3, f4, f5 = self._stubs()
        with f1, f2, f3, f4, f5:
            html = client().get("/ui/modal/interp", params={
                "title": "中华人民共和国增值税法"}).text
        self.assertIn('name="province"', html)
        self.assertIn(">全国<", html)
        self.assertIn(">宁波<", html)
        import taxweb.ui as ui
        self.assertEqual(len(ui.PROVINCES), html.count("<option"),
                         "下拉的枚数要与服务端那一份表相等")

    def test_the_province_choice_reaches_the_service_layer_untouched(self):
        import taxweb.ui as ui
        seen = []

        def spy(title, keyword="", sources=None, province=""):
            seen.append((title, province))
            return {"total": 0, "sources": []}

        with mock.patch.object(tax_server, "search_interpretations", side_effect=spy):
            html = client().get("/ui/modal/interp", params={
                "title": "中华人民共和国增值税法", "province": "shanghai"}).text
        self.assertIn("这一份暂时没有查到官方解读", html)
        self.assertIn("省份换到 shanghai", html)   # 选了哪省要写出来，不能悄悄换
        self.assertEqual([("中华人民共和国增值税法", "shanghai")], seen,
                         "省份原样交后端，不在面板里改名或自己拼站点")
        # 表里选出的值就是后端模板要用的那一段
        self.assertIn("shanghai", [s for _n, s in ui.PROVINCES])

    def test_the_province_table_is_derived_once(self):
        # 旧页面 `const PROVINCES=[...]` 有 37 枚；搬进服务端只许有一份，
        # 且后端换站点的那枚模板要对得上（漂了就是「选了省份仍查全国」）。
        import taxweb.ui as ui
        src = (ROOT / "scripts" / "tax_server.py").read_text(encoding="utf-8")
        self.assertIn("{province}.chinatax.gov.cn", src)
        self.assertGreaterEqual(len(ui.PROVINCES), 30)
        subs = [s for _n, s in ui.PROVINCES]
        self.assertEqual("全国", ui.PROVINCES[0][0])
        self.assertEqual("", ui.PROVINCES[0][1])
        self.assertEqual(len(subs[1:]), len(set(subs[1:])), "subdomain 不该重复")

    def test_no_modal_tab_touches_the_network(self):
        """四页各自取数，但**一次都不许起 socket**——桩形错位最容易漏的就是这一枚。

        这道闸抓到的真事：`_stubs()` 交回五枚 patcher，其中四枚被 `with` 上了，
        实务那一路漏挂，于是「相关网页」页真打了 so.qq.com。断言照样绿（它断的是
        id 枚数），一轮多花 3–5 秒，还顺带证明「桩没挂全」这种缺陷在只比内容的
        尺里根本现形不了。拦点选 `requests.sessions.Session.request` 而不是
        socket 那两枚：`socket.create_connection` 拦不住 urllib3 自己那份
        （`urllib3/util/connection.py` 的 `create_connection`，`connection.py:239`
        调的就是它）⇒ **假绿**；换成 `socket.socket.connect` 又会把 starlette
        TestClient 在 anyio 里开的 self-pipe 一起打掉（栈里全是
        `base_events`/`proactor_events`）⇒ **误报**。六源的 HTTP 全从 requests
        走，拦这一层既准又与事件循环无关。
        """
        import requests

        tried = []
        real = requests.sessions.Session.request

        def boom(self, method, url, *a, **kw):
            tried.append("%s %s" % (method, url))
            raise OSError("离线用例不许联网")

        f1, f2, f3, f4, f5 = self._stubs()
        cli = client()      # TestClient 会开自己的 socketpair，得在挂弹之前建好
        requests.sessions.Session.request = boom
        try:
            for tab in ("law", "interp", "web", "ai"):
                with f1, f2, f3, f4, f5:
                    html = cli.get("/ui/modal",
                                   params=dict(self.NPC, tab=tab)).text
                self.assertIn('id="uiModalBody"', html)   # 确实渲出了一页
        finally:
            requests.sessions.Session.request = real
        self.assertEqual([], tried,
                         "弹窗页自己起了 socket：%r" % (tried[:2],))

    def test_the_article_kind_does_not_pretend_an_ai_tab(self):
        # AI 解读要先取法规原文才生成，article 档没有条目号。把这一页渲成说明，
        # 比给一枚点了只会报错的按钮诚实。
        with mock.patch.object(tax_server, "fetch_article_body",
                               return_value={"ok": True, "text": "正文。",
                                             "note": "取回自 shui5"}):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "shui5",
                "url": "https://www.shui5.cn/a.html", "title": "实务十问",
                "tab": "law"}).text
        self.assertNotIn("/ui/modal/ai", html)
        self.assertIn("AI 解读", html)
        self.assertIn("条目号", html)

    def test_the_ai_tab_never_generates_on_a_get(self):
        # 花钱的那一步只许挂在 POST 上：GET 一次就是一次计费，误刷新不许调模型。
        gate = mock.patch.object(tax_server.tax_llm, "channel",
                                 return_value=("fake-cli", "假通道"))
        boom = mock.patch.object(tax_server, "api_ai_interpret",
                                 side_effect=AssertionError("GET 不许生成"))
        with gate, boom, mock.patch.object(tax_server, "fetch_detail",
                                           return_value={"title": "T"}):
            html = client().get("/ui/modal/ai", params={"id": "AAA111",
                                                        "title": "增值税法"}).text
        self.assertIn("fake-cli", html)          # 开着闸门时要说清走的是哪条通道
        self.assertIn('hx-post="/ui/modal/ai', html)
        self.assertNotIn('hx-get="/ui/modal/ai', html)

    def test_mutation_a_dead_tab_is_caught(self):
        # 把标签退回「只有题面、没有取数」的旧形状（3.64.4 发出去的就是这样），
        # 上面那枚 assertEqual(3, …) 必须红——否则它是在给自己打分。
        from taxweb import ui
        real = ui.modal_fragment

        def inert(kind, ident="", url="", title="", source="", tab="law",
                  province="", question="", ai_text="", ai_error=""):
            out = real(kind, ident=ident, url=url, title=title, source=source,
                       tab=tab, province=province, question=question)
            text = str(ui.to_xml(out))
            # 摘掉标签上的取数属性，只留字面
            import re as _re
            return _re.sub(r' hx-(get|target)="[^"]*"', "", text)

        f1, f2, f3, f4, f5 = self._stubs()
        with mock.patch.object(ui, "modal_fragment", inert), f1, f2, f3, f4, f5:
            html = client().get("/ui/modal", params=self.NPC).text
        self.assertEqual(0, html.count('hx-target="#uiModalCard"'),
                         "注入没生效，这枚自检是假的")


class TestPanels(unittest.TestCase):
    """第②档：智能引导、算式展开、分析工作台三块面板，状态全在服务器上。"""

    def test_the_page_carries_three_slots_and_three_openers(self):
        html = client().get("/ui").text
        for slot in ("guideSlot", "calcSlot", "wbSlot"):
            self.assertIn('id="%s"' % slot, html)
            self.assertIn('hx-target="#%s"' % slot, html)
        # 面板不在页面里预渲：槽位是空容器，点开才取片段
        self.assertNotIn('id="guidePanel"', html)
        self.assertNotIn('id="wbPanel"', html)

    def test_closing_a_panel_puts_the_empty_slot_back(self):
        for slot in ("guideSlot", "calcSlot", "wbSlot"):
            r = client().get("/ui/panel/close", params={"slot": slot})
            self.assertEqual(200, r.status_code)
            self.assertIn("text/html", r.headers["content-type"])
            self.assertEqual('<div id="%s"></div>\n' % slot, r.text)

    def test_guide_walks_four_steps_without_a_single_script(self):
        html = client().get("/ui/guide").text
        self.assertIn("Step 1/4", html)
        self.assertIn("choice-grid", html)
        r2 = client().get("/ui/guide", params={"step": "tax_type",
                                               "user_type": "enterprise"}).text
        self.assertIn("Step 2/4", r2)
        self.assertIn("user_type=enterprise", r2)   # 上一步的答案随链接回来
        self.assertNotIn("<script", r2)

    def test_guide_finish_line_drives_the_same_results_fragment(self):
        # 引导最后一步的「检索」按钮指到 /ui/guide/search，交回的是同一套结果片段
        with mock.patch.object(tax_server, "search_tax",
                               return_value={"keyword": "增值税", "total": 1,
                                             "results": [NPC_ITEM],
                                             "sources_searched": ["npc"]}), \
             mock.patch.object(tax_server, "detect_intent", return_value=None), \
             mock.patch.object(tax_server, "resolve_tax_type", return_value=None):
            html = client().get("/ui/guide/search", params={
                "tax_type": "增值税", "intent": "risk"}).text
        self.assertIn("result-card", html)
        self.assertIn('hx-get="/ui/modal', html)

    def test_calc_panel_lists_skeletons_then_renders_the_missing_words(self):
        html = client().get("/ui/calc").text
        self.assertIn("calcPanel", html)
        self.assertIn('name="picked"', html)
        # 读者留空点「展开算式」是做得出的动作 ⇒ 200 渲原话，不是 400 哑掉
        r = client().post("/ui/calc", data={"picked": "0"})
        self.assertEqual(200, r.status_code)
        self.assertIn("缺少参数", r.text)
        self.assertIn("需要的参数", r.text)

    def test_workbench_has_six_panes_each_pointing_at_a_real_route(self):
        for pane in ("analysis", "cases", "law", "paper", "tools", "templates"):
            html = client().get("/ui/wb", params={"pane": pane}).text
            self.assertIn('class="wb-tabs"', html, pane)
            self.assertIn('hx-post="/ui/wb/', html, pane)
            self.assertNotIn("<script", html, pane)

    def test_workbench_result_words_come_from_the_service_layer(self):
        # 面板自己不改写错误话术：认不出的步骤名与留空的条目号都交回原话
        r = client().post("/ui/wb/nope", data={})
        self.assertEqual(400, r.status_code)
        self.assertIn("没有这一步", r.text)
        self.assertIn("可选", r.text)
        r2 = client().post("/ui/wb/law-info", data={})
        self.assertEqual(200, r2.status_code)
        self.assertIn("法规页要带条目号", r2.text)

    def test_every_class_the_page_emits_exists_in_the_css_table(self):
        # 这一档是本轮抓到的缺陷：面板里凭空写了六枚 CSS 表里没有的类名，
        # 渲染出去就是没字号没间距。判据只能落在渲染结果上——源码正则扫不到
        # 按 type 取的动态类名。
        from taxweb.page_css import emit_css

        known = set(re.findall(r"\.([A-Za-z][A-Za-z0-9_-]*)", emit_css()))
        seen = set()

        def eat(text):
            seen.update(one for group in re.findall(r'class="([^"]*)"', text)
                        for one in group.split())

        eat(client().get("/ui").text)
        for u in ("/ui/guide", "/ui/wb?pane=analysis", "/ui/wb?pane=tools",
                  "/ui/calc"):
            eat(client().get(u).text)
        with mock.patch.object(tax_server, "search_tax",
                               return_value={"keyword": "x", "total": 1,
                                             "results": [NPC_ITEM, SHUI5_ITEM],
                                             "sources_searched": ["npc"]}), \
             mock.patch.object(tax_server, "detect_intent", return_value=None), \
             mock.patch.object(tax_server, "resolve_tax_type", return_value=None):
            eat(client().post("/ui/results", json={"keyword": "x"}).text)
        with mock.patch.object(tax_server, "_download_and_extract",
                               return_value=["第一章 总则"]), \
             mock.patch.object(tax_server, "fetch_detail", return_value={"title": "T"}), \
             mock.patch.object(tax_server, "fetch_article_body",
                               return_value={"ok": True, "text": "正文一段。",
                                             "note": "取回自 shui5"}):
            # 两档都要打桩：article 档不经 `_download_and_extract`，它走
            # `fetch_article_body`——漏打桩就是用例去抓真站（本批实测 56 秒）。
            eat(client().get("/ui/modal", params={"kind": "npc", "id": "A1",
                                                  "title": "T"}).text)
            eat(client().get("/ui/modal", params={
                "kind": "article", "source": "shui5",
                "url": "https://www.shui5.cn/a.html", "title": "T"}).text)
        self.assertTrue(len(seen) >= 40, "取样面太窄，这档判据不会有用")
        self.assertEqual([], sorted(seen - known),
                         "这些类名不在 CSS 表里，渲出去没有样式")


class TestMutation(unittest.TestCase):
    """两条判据不是摆设。"""

    def test_the_card_count_is_carried_by_the_modal_button(self):
        # 「每枚卡片都有一枚弹窗按钮」这条判据的承重件是 `card_modal_button`。
        # 把它退回旧页那种「非 NPC 不给按钮」的写法，计数必须掉下来——否则上面
        # 那枚 assertEqual(3, …) 是恒真的假自检。
        from taxweb import ui

        real = ui.card_modal_button

        def old_shape(item):
            # 「只有带 id 的条目才给按钮」＝旧页的写法。这里要先攥住真身再包，
            # 直接写 ui.card_modal_button 会在 patch 之后自我递归。
            return real(item) if item.get("id") else ""

        html = "".join(ui.render(ui.result_card(it))
                       for it in (NPC_ITEM, CHINATAX_ITEM, SHUI5_ITEM))
        self.assertEqual(3, html.count('hx-get="/ui/modal'))
        with mock.patch.object(ui, "card_modal_button", old_shape):
            broken = "".join(ui.render(ui.result_card(it))
                             for it in (NPC_ITEM, CHINATAX_ITEM, SHUI5_ITEM))
        self.assertEqual(1, broken.count('hx-get="/ui/modal'),
                         "退回「只有 NPC 开弹窗」的写法没被判据抓到")

    def test_a_literal_tag_in_the_source_is_caught(self):
        pat = r"<[a-z][a-z0-9-]*[\s/>]"
        self.assertIsNone(re.search(pat, MODULE_SOURCE))
        self.assertIsNotNone(re.search(pat, 'return f"<div>{x}</div>"'))


TESTS = [
    ("源码纯 Python", TestSourceIsPurePython),
    ("页面装配", TestUiPage),
    ("结果片段", TestResultsPartial),
    ("弹窗三档", TestModalByKind),
    ("三块面板", TestPanels),
    ("注入自检", TestMutation),
]


class TestGateRunsThisFile(unittest.TestCase):
    def test_listed_in_gate(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_frontend_ui.py", text,
                      "新用例没登记进门禁，等于不会跑")


if __name__ == "__main__":
    ok = 0
    for name, case in TESTS + [("门禁登记", TestGateRunsThisFile)]:
        r = unittest.TextTestRunner(verbosity=1).run(
            unittest.TestLoader().loadTestsFromTestCase(case))
        ok += r.wasSuccessful()
    print("结果：%d/%d 组通过" % (ok, len(TESTS) + 1))
    sys.exit(0 if ok == len(TESTS) + 1 else 1)
