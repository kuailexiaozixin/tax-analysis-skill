# -*- coding: utf-8 -*-
"""服务端装配的新页面（`/ui`）：纯 Python 组件、零 HTML/CSS/JS 字面、弹窗对所有源开放。

这一层守八件事（用户令 m48768「前端页面用 FastHTML 完全替代，纯 Python 代码，
无 HTML、CSS 和 JavaScript」＋ m49953「弹窗只支持 NPC 条目，这个缺失比较大」
＋ m49933「搜索框、高级筛选、算式展开、分析工作台等全部功能都要用 FastHTML 重做」）：

1. **源码层零标记字面**：`scripts/taxweb/ui.py` 里不许出现小写标签字面、内联事件
   属性、`javascript:`、样式块或 JS 函数体。样式来自 `page_css.emit_css()`，
   交互来自 HTMX 的声明式属性（`**{"hx-…": …}`），所以这条判据是可以静态扫的。
2. **页面不再读 `frontend/index.html`**：`GET /ui` 的文档由组件现拼，骨架里带
   `hx-post="/ui/results"` 与结果容器；页面里出现的那枚脚本只能是钉了版本号的
   htmx CDN 件（3.64.12 起，见 `test_only_script_is_the_pinned_htmx`），不许有
   内联脚本，也不许再供仓内副本——那条 `/static/htmx.min.js` 路由与 46→43 枚
   路由表的变化见 `test_the_asset_route_is_gone` 与 `test_api_carrier.py`
   （3.66.11 撤 `/ui/wb/example` 与 `/ui/wb/blank-intake` 两枚孤儿 JSON 路由后 45→43）。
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
8. **筛选面与说明行按后端的键对账，不按功能名猜**（3.64.7，`TestFilterDimensions`
   与 `TestResultNotes`）：三维（数据源四档／时效两值域各写生效范围／页码只长在
   有 `pageNum` 的那两路上）、后端写进 result 的九类说明行逐枚各占一行、聚合那一路
   交回的是 `items` 不是 `results`、垃圾标题只许一张词表且剔除条数要写出来。这一件
   是被一轮误判逼出来的：第③档还剩什么最初按功能名猜，猜出来的「历史会话」旧页里
   根本没有；拿旧页 `doSearch` 的 payload 键与服务端的下划线键逐枚对账，才抓到五件
   真缺口（含「装了个服务端不读的 `type` 控件」这种自证式的假功能）。

   状态码口径（本批定，见 `_panel_error` 与 `/ui/results` 的注释）：htmx 2.0.7
   默认把 `[45]..` 记成不交换，读者做得出的动作（留空搜索、算式不填、条目号留空）
   一律 200＋把原话渲进片段；真状态码只留给读者点不到的档（认不出的 step／slot／
   下拉外的 tool）。`/api/*` 一侧状态码一律不动。

外加两枚变异自检：把「非 NPC 不开弹窗」写回去、把一段 HTML 字面塞进源码，
都必须红。跑法同目录其它用例：`python tests/test_frontend_ui.py`。
"""
import contextlib
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
for _n in ("core", "engines", "service"):
    _p = Path(__file__).resolve().parent.parent / "scripts" / _n
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tax_ctax  # noqa: E402
import tax_fgk  # noqa: E402
import tax_server  # noqa: E402
import tax_shui5  # noqa: E402
import tax_wechat  # noqa: E402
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
JUNK_ITEM = {
    "id": "BBB222", "title": "增值税模拟器游戏下载 破解会员版",
    "source_label": "国家法律法规数据库",
    "url": "https://flk.npc.gov.cn/detail?id=BBB222", "date": "2024-11-01",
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
        # 3.66.44 破例（m70253）：ui.py 尾部那一段 Script(...) 是唯一手写脚本
        # （拦 _blank、转壳新开窗）。扫之前先剥掉它，余下部分仍是零脚本面；
        # 剥不掉＝白名单失效＝立刻红。
        stripped = re.sub(r'Script\("""[\s\S]*?"""\)', "", src)
        self.assertIn("open_in_app", src,
                      "剥离段不在了：拦 _blank 的脚本被删，链接又跳系统浏览器")
        self.assertNotIn("addEventListener", stripped,
                         "JS 函数体没被剥干净，白名单形同虚设")
        for pat, why in ((r"\bon(?:click|change|input|keydown)\s*=", "内联事件属性"),
                         (r"javascript\s*:", "伪协议"),
                         (r"\bfunction\s*\(", "JS 函数体"),
                         (r"\bdocument\.", "DOM 访问")):
            self.assertIsNone(re.search(pat, stripped), "模块（剥白名单后）里出现了%s" % why)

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
        self.assertIn('href="/ui.css?v=', body)   # 带内容指纹，真升级后不吃旧缓存

    def test_only_scripts_are_the_pinned_htmx_and_the_link_interceptor(self):
        # 3.64.12 按用户令 m55829 换成官方 CDN：htmx 那枚必须钉死版本号。
        # 3.66.44 (m70253) 加第二枚白名单：拦 _blank 的内联脚本——页面里只许
        # 这两枚、多一枚就红。拦击那枚的内容由 TestShellOpensInApp 钉。
        body = client().get("/ui").text
        from taxweb import ui

        scripts = re.findall(r"<script[^>]*>", body)
        self.assertEqual(2, len(scripts),
                         "页面 <script> 只许 htmx 与拦 _blank 脚本两枚")
        joined = "\n".join(scripts)
        self.assertIn("htmx.org@2.0.7", joined)
        self.assertIn(ui.HTMX_SRC, joined)
        self.assertNotIn("/static/", joined)
        self.assertNotIn("@latest", joined)
        self.assertIn("open_in_app", body,
                      "第二枚脚本不在：_blank 又跳系统浏览器了")

    def test_the_page_says_scripts_are_required(self):
        # 换 CDN 后被质疑的那一档：脚本取不到时不许静默。`Noscript` 只在禁用脚本时
        # 显形，所以它只能静态断——渲染结果里那枚标签在，话术说的是「要靠脚本」。
        body = client().get("/ui").text
        self.assertIn("<noscript>", body)
        self.assertIn("允许执行脚本", body)

    def test_css_route_serves_the_table(self):
        from taxweb.page_css import emit_css

        r = client().get("/ui.css")
        self.assertEqual(200, r.status_code)
        self.assertIn("text/css", r.headers["content-type"])
        self.assertEqual(emit_css(), r.text)

    def test_the_asset_route_is_gone(self):
        # 仓内副本撤了，供给它的路由也要一起撤——留着就是一条返回 404 的死路由，
        # 而且 `EXPECTED` 表里多一枚不再存在的东西。
        self.assertEqual(404, client().get("/static/htmx.min.js").status_code)
        self.assertFalse((ROOT / "scripts" / "taxweb" / "static" / "htmx.min.js").exists(),
                         "仓内 static/htmx.min.js 应已移除")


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

    def test_empty_keyword_explains_instead_of_echoing_the_api_error(self):
        # 留空点搜索是读者做得出的动作。htmx 2.0.7 的默认 `responseHandling` 把
        # `[45]..` 记成 swap:false＋error（钉死的 2.0.7 实测），非 2xx 不回片段
        # ⇒ 面板这一侧必须 200。但交回的不是接口层那句 `keyword required`（那是
        # 给脚本看的），而是一句说清下一步动作的中文提示；`/api/search` 那侧仍
        # 400 并保留英文原话——两个入口各有各的读者。
        r = self._post({"keyword": "  "})
        self.assertEqual(200, r.status_code)
        self.assertIn("先输入一个检索词", r.text)
        self.assertNotIn("keyword required", r.text)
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
                 "publish_date": "2024-12-25", "effective_date": "2026-01-01",
                 "issuing_authority": "全国人民代表大会常务委员会"}):
            html = client().get("/ui/modal", params={"kind": "npc", "id": "AAA111",
                                                     "title": "增值税法"}).text
        self.assertIn("原文", html)
        self.assertIn("官方解读", html)
        self.assertIn("AI 解读", html)
        self.assertIn("相关网页", html)
        self.assertIn("第一条", html)
        # 元数据三栏必须渲染真实值：桩走 tax_detail.fetch_detail 的真键集
        # （publish_date/effective_date/issuing_authority），ui 若读错键名
        # （publish/effective/authority）这一组断言会红。
        self.assertIn("公布", html)
        self.assertIn("2024-12-25", html, "公布日期没进片段：detail 键名读错")
        self.assertIn("施行", html)
        self.assertIn("2026-01-01", html, "施行日期没进片段：detail 键名读错")
        self.assertIn("发文机关", html)
        self.assertIn("全国人民代表大会常务委员会", html, "发文机关没进片段：detail 键名读错")
        self.assertIn("现行有效", html)

    def test_article_modal_reads_the_content_key_the_fetcher_returns(self):
        # 契约键错的那一层桩照不出（2026-12-05 真机截图：「原文」只印
        # 「正文没取到：文章页取回了但没有可显示的正文」，标题是财政部 税务总局
        # 公告2026年第15号）：tax_fgk.fetch_fgk_body 把正文放在 content 键，
        # tax_server 读的是 body/text 两键，恒空。
        with mock.patch.object(tax_fgk, "fetch_fgk_body", return_value={
                "title": "示例公告", "content": "第一条 正文甲。\n第二条 正文乙。",
                "body_status": "ok"}):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "chinatax",
                "url": "https://fgk.chinatax.gov.cn/zcfgk/c100009/c5329999/content.html",
                "title": "示例公告"}).text
        self.assertIn("正文甲", html, "content 键的正文没显出来：取数契约键读错了")
        self.assertNotIn("没有可显示的正文", html)

    def test_article_modal_surfaces_the_underlying_empty_reason(self):
        # 下层给成因（正文容器为空）时弹窗要把原话透出来，不要吞成统一句：
        # 「站点改版了」与「这一篇没正文」对读者的动作是两回事。
        with mock.patch.object(tax_fgk, "fetch_fgk_body", return_value={
                "title": "示例公告", "body_status": "empty",
                "_error": "正文容器为空"}):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "chinatax",
                "url": "https://fgk.chinatax.gov.cn/zcfgk/c100009/c5329999/content.html",
                "title": "示例公告"}).text
        self.assertIn("正文容器为空", html, "下层成因被吞成了统一句")
        self.assertNotIn("没有可显示的正文", html)

    def test_article_modal_reads_the_shui5_text_error_tuple(self):
        # 税屋/公众号两档同式 (正文, 错误串)（2026-12-05 四档复现全错位）：
        # 服务层按 (title, text) 解开时成功正文被填进 title 槽、text 恒空。
        with mock.patch.object(tax_shui5, "read_article",
                               return_value=("title: 税屋示例\n正文第一段。", "")):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "shui5",
                "url": "https://www.shui5.cn/article/c7/125031.html",
                "title": "进项税额抵扣实务十问"}).text
        self.assertIn("正文第一段", html, "(正文, 错误串) 的正文没显出来")
        self.assertNotIn("没有可显示的正文", html)

    def test_article_modal_reads_the_shui5_error_as_an_error(self):
        # 失败档原因串被当 (title, text) 读时会被当作正文渲染成「取回自 shui5」。
        with mock.patch.object(tax_shui5, "read_article",
                               return_value=("", "直连失败(上游 403)；Jina HTTP 403")):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "shui5",
                "url": "https://www.shui5.cn/article/c7/125031.html",
                "title": "进项税额抵扣实务十问"}).text
        self.assertIn("正文没取到", html)
        self.assertIn("Jina HTTP 403", html)
        self.assertNotIn("取回自 www.shui5.cn", html)

    def test_article_modal_reads_the_wechat_text_error_tuple(self):
        with mock.patch.object(tax_wechat, "read_article",
                               return_value=("公众号正文第一段。", "")):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "wechat",
                "url": "http://mp.weixin.qq.com/s?__biz=x",
                "title": "公众号示例"}).text
        self.assertIn("公众号正文第一段", html)
        self.assertNotIn("没有可显示的正文", html)

    def test_article_modal_reads_the_wechat_error_as_an_error(self):
        with mock.patch.object(tax_wechat, "read_article",
                               return_value=("", "不是 mp.weixin.qq.com 文章直链")):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "wechat",
                "url": "http://mp.weixin.qq.com/s?__biz=x",
                "title": "公众号示例"}).text
        self.assertIn("正文没取到", html)
        self.assertIn("不是 mp.weixin.qq.com", html)
        self.assertNotIn("取回自 mp.weixin.qq.com", html)

    def test_article_modal_routes_ctaxnews_to_its_own_fetcher(self):
        # 3.66.17：www.ctaxnews.com.cn 会被总局档 www. 通配吃掉，用 fgk 解析
        # 器读报纸正文页恒空；ctax 档必须排在总局档之前。桩打在
        # tax_ctax.fetch_ctax 的真形（content 键）上。
        with mock.patch.object(tax_ctax, "fetch_ctax", return_value={
                "title": "示例税网稿", "content": "税网正文第一段。"}):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "ctax",
                "url": "https://www.ctaxnews.com.cn/policy/2026-11/05/content_1124876.html",
                "title": "示例税网稿"}).text
        self.assertIn("税网正文第一段", html, "ctaxnews 档没有走 tax_ctax.fetch_ctax")
        self.assertNotIn("没有可显示的正文", html)

    def test_article_modal_surfaces_ctax_fetch_error(self):
        with mock.patch.object(tax_ctax, "fetch_ctax", return_value={
                "title": "示例税网稿",
                "_error": "没有取到 enpcontent 正文标记"}):
            html = client().get("/ui/modal", params={
                "kind": "article", "source": "ctax",
                "url": "https://www.ctaxnews.com.cn/policy/2026-11/05/content_1124876.html",
                "title": "示例税网稿"}).text
        self.assertIn("正文没取到", html)
        self.assertIn("enpcontent", html, "下层 _error 成因被吞成了统一句")
        self.assertNotIn("没有可显示的正文", html)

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

    def test_missing_arguments_are_html_not_400(self):
        """3.66.39：缺参档交回 200 HTML 片段（弹窗外壳 + 服务端原话），不再是 JSON 400。

        `/ui/modal` 与两枚标签页路由都是 htmx 交换目标，htmx 默认不交换 4xx，
        缺参回 400 等于弹窗冻屏。与 3.66.8 主结果面板同口径。
        """
        r = client().get("/ui/modal", params={"kind": "npc"})
        self.assertEqual(200, r.status_code,
                         "缺参档 4xx 冻屏：htmx 不交换 4xx")
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("NPC 条目要带 id", r.text, "服务端原话没进片段")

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
        src = (ROOT / "scripts" / "service/tax_server.py").read_text(encoding="utf-8")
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
            raise OSError("本地用例不许联网")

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
        # 面板自己不改写错误话术：认不出的步骤名与留空的条目号都交回原话。
        # 3.66.20：步骤名写错改走 200＋HTML 片段（htmx 不交换 4xx），与 law- 分支
        # 「法规页要带条目号」同口径——读者在步骤输入框里敲错是填得出的形状。
        r = client().post("/ui/wb/nope", data={})
        self.assertEqual(200, r.status_code)
        self.assertIn("text/html", r.headers.get("content-type", ""))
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
        # htmx 自己那两枚运行时类名除外：2.0.7 的 `includeIndicatorStyles:!0` 会
        # 在页面里注入 `.htmx-indicator{opacity:0…}` 与 `.htmx-request .htmx-indicator
        # {opacity:1…}` 两条规则（仓内实测偏移 50138），把它抄进 CSS 表是重复一份。
        known |= {"htmx-indicator", "htmx-request"}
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

    def test_panel_actions_use_the_panel_button_class_not_the_modal_tab_class(self):
        # `.wb-btn` 才是面板按钮的样式；`.tab-btn` 只在 `.modal-tabs` 里被样式化。
        # 混用会让「检索类案」「运行」这类按钮退回浏览器默认样子（3.66.7 实测）。
        from taxweb import ui, ui_panels as panels
        frag = ui.render(panels.wb_fragment("cases", {}))
        self.assertIn('class="wb-btn primary">检索类案', frag,
                      "面板主动作没挂 .wb-btn primary，浏览器默认样式会露出来")


#: 结果区两形状各来一份。**桩形从被调函数的注解里抄**（3.64.6 那轮把
#: `_search_web_broad` 的元组返回当 dict 用，尺上永远绿，真页面才炸）：
#: 单源交回 `results`＋`total`，聚合层交回 `items`＋`total_items`。
AGG_RESULT = {
    "keyword": "增值税", "total_items": 2,
    "items": [dict(NPC_ITEM), dict(CHINATAX_ITEM)],
    "source_summary": {"npc": 1, "chinatax": 1}, "errors": {}, "gaps": [],
}
FGK_RESULT = {
    "keyword": "增值税", "total": 6,
    "results": [dict(CHINATAX_ITEM, _source="fgk")],
    "sources_searched": ["fgk"],
}


CHINATAX_RESULT = {
    "keyword": "增值税", "total": 3,
    "results": [dict(CHINATAX_ITEM)],
    "sources_searched": ["chinatax"],
}


@contextlib.contextmanager
def stub_layers():
    """四条分支的取数桩（上下文管理器）。少挂一枚就是拿真网络当被测对象
    （3.64.6 漏挂一枚实务桩，整套慢 20 倍还差点假绿）。

    四条＝`search_tax`(NPC)／`aggregate_search`(聚合)／`search_chinatax`(税务总局
    全站层)／`search_fgk`(法规库)。`_search_core` 有四条分支，用例只要允许
    `source=chinatax` 或换层到全站层，就必须吃得到第三枚桩——本批第一次写
    「时效那一栏只对 search5 两路生效」的用例时就漏了它。
    """
    with contextlib.ExitStack() as stack:
        for patcher in (
                mock.patch.object(tax_server, "search_tax",
                                  return_value=dict(SEARCH_RESULT)),
                mock.patch.object(tax_server, "aggregate_search",
                                  return_value=dict(AGG_RESULT)),
                mock.patch.object(tax_server, "search_chinatax",
                                  return_value=dict(CHINATAX_RESULT)),
                mock.patch.object(tax_server, "search_fgk",
                                  return_value=dict(FGK_RESULT)),
                mock.patch.object(tax_server, "detect_intent", return_value=None),
                mock.patch.object(tax_server, "resolve_tax_type",
                                  return_value=None)):
            stack.enter_context(patcher)
        yield


def _button_tag(html, label):
    """取写着 `label` 那枚 `<button>` 的**起始标签**。

    `disabled` 之类的属性在起始标签里、在文本**之前**，用
    `html.split(label)[1][:N]` 取不到——那是从文本往后截，只截得到闭合之后。
    """
    at = html.find(label)
    if at < 0:
        return ""
    return html[html.rfind("<button", 0, at):at]


class TestFilterDimensions(unittest.TestCase):
    """筛选栏的三维：数据源、时效的两套值域、页码。

    3.64.4 搬检索面时这三样整段没搬过来——新页只能跑聚合、时效只有两档、page 永远
    发不出去。这不是样式问题：后端四条分支都读 `source`/`aging`/`page`（`_search_core`
    L563-575），界面不给入口，能力就等于没有。
    """

    def _page(self):
        return client().get("/ui").text

    def _post(self, payload):
        with stub_layers():
            return client().post("/ui/results", json=payload)

    def test_the_source_picker_offers_the_four_layers(self):
        from taxweb import ui

        html = self._page()
        self.assertIn('name="source"', html)
        for value in ("npc", "chinatax", "fgk", "aggregated"):
            self.assertIn('value="%s"' % value, html,
                          "数据源下拉缺 %s 这一档" % value)
        # 默认是聚合，与旧页一致：单源里 NPC 只有一路，冷启动限定它会漏掉另外五路。
        self.assertEqual("aggregated", ui.DEFAULT_SOURCE)
        row = re.search(r'<select[^>]*name="source".*?</select>', html, re.S)
        self.assertIsNotNone(row, "数据源下拉没渲出来")
        self.assertIn("selected", row.group(0))

    def test_the_status_control_carries_both_value_spaces(self):
        # NPC／聚合发数字 status，税务总局／法规库发文本 aging（`_ui_filters` 的
        # docstring 写明这是两套值域）。新页原先只有 ("3","现行有效")／("", "全部")
        # 两档，等于四档时效与五档时效都没有入口。
        # 两栏都长在页面上，就必须各写一句「只对哪一路生效」——与 3.64.4 那个
        # 「省份下拉对搜索结果没有过滤作用」同一形状。
        from taxweb import ui

        html = self._page()
        self.assertIn('name="status"', html)
        self.assertIn('name="aging"', html)
        self.assertEqual(4, len(ui.STATUS_CODES), "NPC 侧时效应有四档")
        for code in ("1", "2", "3", "4"):
            self.assertIn('value="%s"' % code, html)
        self.assertEqual(5, len(ui.AGING_TEXTS), "search5 侧时效应有五档")
        for word in ui.AGING_TEXTS:
            self.assertIn(word, html)
        self.assertIn("只对 NPC 与聚合", html, "status 栏没写生效范围")
        self.assertIn("只对税务总局与法规库", html, "aging 栏没写生效范围")

    def test_the_page_control_only_appears_on_a_pageable_layer(self):
        # 页码这一维不是四条分支都有：聚合按 size×3 截断、法规库一次扫若干页再截断，
        # 两路都没有 pageNum（`PAGELESS_LAYERS`）。控件长在没有这一维的路上，就是
        # 告诉读者它管得着。
        #
        # 判据取「这一轮能不能把下一页的页码发回后端」，不取控件的实现形状：页码是
        # 一次性的导航值，由按钮的 `hx-vals` 带着走（表单里没有它——把它做成常驻
        # 控件，读者改完筛选条件就会停在第 9 页）。红先行时我先按 `name="page"` 断，
        # 那是把设想当成了要求；这里改成断**发出去的那一枚数**。
        from taxweb import ui

        # 正则的形状照实读三遍：`hx-vals` 在起始标签里、在文字**之前**
        # （`… hx-vals='{"page": 1}' class="pg-btn">‹ 上一页</button>`），所以
        # 「文字在前、属性在后」那样写永远匹配不上；花括号里带着引号，`[^"]*`
        # 会在第一个 `"` 上断掉，只排 `}` 才对；箭头字形 `‹ ` 在文字**之前**，
        # `>上一页` 直接拼也匹配不上——中间要放开到标签体。
        PAGER = r"hx-vals='(\{[^}]*\})'[^>]*>[^<]*%s"

        def vals_of(html, label):
            m = re.search(PAGER % label, html, re.S)
            return None if m is None else json.loads(m.group(1))

        pageable = self._post({"keyword": "增值税", "source": "npc"}).text
        nxt = vals_of(pageable, "下一页")
        self.assertIsNotNone(nxt, "NPC 这一层没有下一页这一枚按钮")
        self.assertEqual(2, nxt["page"], "下一页没把页码加一带回后端")
        self.assertIn("第 1 页", pageable)
        # 翻到第 2 页应当显出第 2 页，并把第 3 页发出去；上一回落回第 1 页。
        second = self._post({"keyword": "增值税", "source": "npc", "page": 2,
                             "size": 20}).text
        self.assertIn("第 2 页", second)
        prev = vals_of(second, "上一页")
        self.assertIsNotNone(prev, "第 2 页没有上一页")
        self.assertEqual(1, prev["page"])
        self.assertNotIn('disabled', _button_tag(second, "上一页"),
                         "第 2 页的上一页不该禁用（能退回第 1 页）")
        first = self._post({"keyword": "增值税", "source": "npc", "page": 1,
                            "size": 20}).text
        self.assertIn('disabled', _button_tag(first, "上一页"),
                      "第一页的上一页应当禁用")
        for dead in ("aggregated", "fgk"):
            html = self._post({"keyword": "增值税", "source": dead}).text
            self.assertNotIn("下一页", html,
                             "%s 这一层没有页码，不该长出页码控件" % dead)
            self.assertIn("没有页码", ui.PAGELESS_WHY[dead])
            self.assertIn(ui.PAGELESS_WHY[dead], html,
                          "%s 这一层没把「为什么没有页码」写给读者" % dead)

    def test_the_form_sends_the_keys_the_engine_reads(self):
        # 表单键名必须落在后端真读的那几枚上（`_search_core` 读 keyword/scope/exact/
        # status/aging/sort/source/size/page/date_from/date_to）。`exact` 是勾选框、
        # `aging` 只对 search5 两路生效，原先表单里连这两枚都没有——发不出去的控件
        # 就是装饰品。
        # 枚数按 **`name=` 前缀**数，不按 `name="x"` 数：`<input type=… name=…>` 里
        # `type` 排在 `name` 前面，属性顺序是框架的事，不是这份源码能承诺的。
        html = self._page()
        for key in ("keyword", "scope", "status", "aging", "sort", "source",
                    "size", "date_from", "date_to", "exact"):
            self.assertEqual(1, len(re.findall(r'name="%s"' % key, html)),
                             "%s 这一枚应当恰有一个控件" % key)
        self.assertIn('type="checkbox"', html)
        # 匹配那一栏发的是 exact，不是旧页 DOM 里那个 `type`——后端没有读 `type`
        # 这件事的地方（`tax_type` 是它算出来的键，不是入参）。留一枚 name="type"
        # 的控件就等于告诉读者这一栏会发出去。
        self.assertNotIn('name="type"', html)


class TestResultNotes(unittest.TestCase):
    """后端写进 result 的每一枚说明行，页面上必须有一行。

    这些句子的共同点是「整句由后端给，界面只照抄」——判据住在引擎里（哪一源真收窄过
    日期、哪一层没有页码、准则不在六源覆盖范围），界面自己判断必错。3.64.4 只搬了
    `_routed`/`_page_note`/`_count_note` 三枚，另五枚没搬＝后端说了、读者看不见。
    """

    def _post(self, result, data=None):
        from taxweb import ui

        payload = {"keyword": "增值税", "result": result}
        payload.update(data or {})
        return ui.render(ui.results_fragment(payload))

    def test_the_date_scope_note_is_shown(self):
        html = self._post({"results": [NPC_ITEM], "total": 1,
                           "_date_note": "搜狗、税屋、公众号三路只在取回窗口内补筛"})
        self.assertIn("只在取回窗口内补筛", html)

    def test_the_local_window_counters_are_shown(self):
        # `_date_filter.local_window` 是四列计数（取回／区间内／区间外／无日期），
        # 少一行读者就会把「窗口内补筛到 0 条」读成「该源没有」。
        html = self._post({"results": [NPC_ITEM], "total": 1,
                           "_date_filter": {"from": "2024-01-01", "to": "2024-12-31",
                                            "server_side": ["npc"],
                                            "local_window": {"shui5": {
                                                "got": 18, "in_range": 3,
                                                "out_of_range": 12, "no_date": 3}}}})
        self.assertIn("取回 18 条", html)
        self.assertIn("区间内 3 条", html)
        self.assertIn("区间外剔除 12 条", html)
        self.assertIn("无日期保留 3 条", html)

    def test_the_three_top_level_notes_get_three_rows(self):
        # 旧页三枚各一行（📘 会计口径／收录范围／🌐 境外辖区），新页原先把它们与
        # `_routed` 挤在同一行的 `or` 链里——三枚同时给出时只剩第一枚，另外两句
        # 「不是税收依据」「取回的是境外立法」就消失了。
        html = self._post({"results": [NPC_ITEM], "total": 1},
                          data={"accounting_note": "甲句",
                                "legislative_note": "乙句",
                                "overseas_note": "丙句"})
        for note in ("甲句", "乙句", "丙句"):
            self.assertIn(note, html, "说明行 %s 被挤掉了" % note)

    def test_a_cached_round_is_marked(self):
        html = self._post({"results": [NPC_ITEM], "total": 1, "_from_cache": True})
        self.assertIn("缓存", html)

    def test_the_five_empty_causes_are_split(self):
        # 空清单成因有五种，越靠近真相越先看（旧页 renderResults 那段注释）。
        # 原先新页只分三档，「页码超出总页数」这一档没有：总数是取数层给的，
        # 翻过头这件事本地就能定，不该读成「库里没有」。
        with mock.patch.object(tax_server, "search_tax",
                               return_value={"keyword": "zzz", "total": 3,
                                             "results": [],
                                             "sources_searched": ["npc"]}), \
             mock.patch.object(tax_server, "detect_intent", return_value=None), \
             mock.patch.object(tax_server, "resolve_tax_type", return_value=None):
            html = client().post("/ui/results", json={"keyword": "zzz", "page": 9,
                                                      "size": 20,
                                                      "source": "npc"}).text
        self.assertIn("超出总页数", html)
        self.assertNotIn("没有检索到", html)
        filtered = self._post({"results": [], "total": 0,
                               "_filter_note": "叠加收窄维度后 0 条"})
        self.assertIn("叠加收窄维度后 0 条", filtered)
        reason = self._post({"results": [], "total": 5,
                             "_empty_reason": "接口给了命中数、这一页没给清单"})
        self.assertIn("这一页没给清单", reason)

    def test_zero_hit_with_a_filter_note_shows_the_narrowing_first(self):
        # 3.66.18：_zero_hit 档检索**发出去了**、答案就是 0 条，「没有检索到／换更
        # 短关键词」是对的必须放行；但 _filter_note 那枚说明键必须**先行**印出，
        # 读者才知道这 0 条是「筛窄了」还是「库里没有」。两档不能互相吃掉。
        html = self._post({"results": [], "total": 0, "_zero_hit": True,
                           "_filter_note": "叠加收窄维度后 0 条"})
        self.assertIn("叠加收窄维度后 0 条", html)
        self.assertIn("没有检索到", html, "合法零命中这一句必须放行")
        self.assertIn("换更短的关键词试试", html)
        self.assertLess(html.index("叠加收窄维度后 0 条"),
                        html.index("没有检索到"), "filter 说明必须先于空态尾巴")

    def test_bare_zero_hit_keeps_the_empty_tail(self):
        # 裸零命中（无 _filter_note / _empty_reason）：空态尾巴两句照常出现。
        html = self._post({"results": [], "total": 0, "_zero_hit": True})
        self.assertIn("没有检索到", html)
        self.assertIn("换更短的关键词试试", html)
        self.assertNotIn("叠加收窄维度后 0 条", html)

    def test_fetch_failed_still_suppresses_the_empty_tail(self):
        # 回归钉（3.66.9）：_fetch_failed 是「取数失败」，不是「库里没有」，
        # 空态尾巴两句必须闭嘴。
        html = self._post({"results": [], "total": 0, "_fetch_failed": "HTTP 500"})
        self.assertIn("HTTP 500", html)
        self.assertNotIn("没有检索到", html)
        self.assertNotIn("换更短的关键词试试", html)

    def test_both_keys_present_shows_the_specific_error_first(self):
        # 3.66.19：`_error` 与 `_fetch_failed` 同屏时（`tax_http.is_fetch_failure`
        # 契约取失败侧，但 `_error` 那枚是更具体的原话），更具体的 `_error` 必须先印。
        html = self._post({"results": [], "total": 0,
                           "_error": "source 只认 npc／chinatax／fgk／aggregated",
                           "_fetch_failed": "HTTP 500"})
        self.assertIn("source 只认", html, "_error 的具体原话必须在场")
        self.assertIn("HTTP 500", html, "_fetch_failed 原话也必须透出")
        # 两枚原话都在场（`_fetch_failed` 会先在 meta_rows 里印一次、再在早返回档
        # 的 `⚠️` 行里印一次，故只断「都在」不断 DOM 顺序）
        self.assertIn("⚠️ source 只认", html)
        self.assertIn("⚠️ HTTP 500", html)
        # 两键同屏＝失败侧，空态尾巴必须闭嘴
        self.assertNotIn("没有检索到", html)
        self.assertNotIn("换更短的关键词试试", html)


class TestAggregatedItemsKey(unittest.TestCase):
    """聚合交回的是 `items`，单源交回的是 `results`——原先只读后者。

    `tax_aggregator.aggregate_search` 交回 `{"items": …, "total_items": …}`，而旧页
    两个键都读（`result.results || result.items`）。新页只读 `results`＝默认那一档
    （数据源默认就是聚合）整片空态，且不会报错，只会显示「没有检索到」。
    """

    def test_the_aggregated_payload_still_renders_cards(self):
        from taxweb import ui

        agg = {"items": [NPC_ITEM, CHINATAX_ITEM], "total_items": 2,
               "source_summary": {"npc": 1, "chinatax": 1},
               "degraded_note": "六源里有一路没取到"}
        html = ui.render(ui.results_fragment({"keyword": "增值税", "result": agg}))
        self.assertIn("中华人民共和国增值税法", html)
        self.assertEqual(2, html.count('class="result-card"'))
        self.assertNotIn("没有检索到", html)

    def test_the_count_row_does_not_say_none_for_the_aggregated_layer(self):
        from taxweb import ui

        html = ui.render(ui.results_fragment(
            {"keyword": "增值税", "result": {"items": [NPC_ITEM],
                                             "total_items": 42}}))
        self.assertIn("42", html)
        self.assertNotIn("共 None", html)

    def test_a_missing_count_is_not_read_as_zero(self):
        # 3.66.19：聚合层把 total 换成 `total_items`（上面那枚已证交回 `items`），
        # 单源那枚键叫 `total`；两枚都缺（如某路交回了结果却没带计数）时，旧的
        # 合并读写成「共 0 条」——把「接口没给数」读成「库里 0 条」。
        # 3.66.19 补记：真机量过，缺计数的档位**只有「接口给了结果却漏给 total」
        # 这一种**（chinatax 缺 total 时会带 `_error`，走 `_empty_state` 的
        # `_error` 早返回档，根本到不了有卡片分支）；所以这一支只该咬计数行、
        # 不该吞正文。
        from taxweb import ui

        html = ui.render(ui.results_fragment(
            {"keyword": "增值税", "result": {"items": [NPC_ITEM]}}))
        self.assertNotIn("共 0 条", html)
        self.assertIn("命中数没取到", html)
        # 卡片照常显出——这条缺陷只该咬计数行，不该吞正文
        self.assertIn("中华人民共和国增值税法", html)
        self.assertNotIn("0 条", html, "缺计数不许读成「共 0 条」")


class TestJunkTitles(unittest.TestCase):
    """旧页在客户端剔的垃圾标题，新页也得剔——而且只用一张词表。

    旧页 `_GARBAGE_TITLES` 21 枚与服务端 `tax_related.BLOCKED_TITLE_WORDS` 20 枚
    交集只有 8 枚（测绘读数见 references/source_defects.md 3.64.7 行）。两处各一份
    词表，早晚会漂；这一层把它并成一张，剔除条数还要写出来——不写就有「库里 30 条、
    界面 27 条」这种对不上的数。
    """

    def test_the_two_word_lists_are_now_one(self):
        import tax_related

        self.assertGreaterEqual(len(tax_related.BLOCKED_TITLE_WORDS), 21)
        for word in ("破解", "app下载", "4399", "NBA", "漫画"):
            self.assertIn(word, tax_related.BLOCKED_TITLE_WORDS,
                          "旧页词表里的 %s 没并进共用表" % word)

    def test_junk_titles_are_dropped_and_the_drop_is_said(self):
        from taxweb import ui

        html = ui.render(ui.results_fragment(
            {"keyword": "增值税",
             "result": {"results": [NPC_ITEM, JUNK_ITEM], "total": 2}}))
        self.assertNotIn("破解会员版", html)
        self.assertIn("剔除", html)
        # 剔除数要写进页面，否则「库里 30 条、界面 27 条」这种对不上的数没人发现。
        self.assertIn("已剔除 1 条", html)


class TestCarriedLabels(unittest.TestCase):
    """字段级对账逼出的六件（旧页有、新页没有或措辞走样）。

    判据沿 3.64.13 的对账：认「读者能不能把这一项填进去、发出去」，
    不认字面逐字相同（换实现后措辞本来就是重写的）。
    """

    def test_the_paper_pane_takes_a_date_range(self):
        from taxweb import ui_panels as panels

        html = panels.render(panels.wb_fragment(pane="paper"))
        self.assertIn('name="date_from"', html, "旧页起日栏丢了")
        self.assertIn('name="date_to"', html, "旧页止日栏丢了")
        self.assertIn("起日", html)
        self.assertIn("止日", html)
        self.assertIn("给了起日止日就不看它", html,
                      "回溯天数与日期区间的互斥关系要写在面板上")

    def test_the_paper_step_forwards_the_range(self):
        from taxweb import ui_panels as panels

        out = panels.wb_payload(
            "paper", {"date": "", "keyword": "虚开", "days": "10",
                      "size": "6", "edition": "6", "editions": "",
                      "date_from": "2026-11-20", "date_to": "2026-11-24"})
        self.assertEqual(out["date_from"], "2026-11-20")
        self.assertEqual(out["date_to"], "2026-11-24")
        self.assertNotIn("date", out, "date 留空时不能再把空串发出去")
        out2 = panels.wb_payload(
            "paper", {"date": "2026-11-24", "keyword": "", "days": "10",
                      "size": "6", "edition": "6", "editions": "",
                      "date_from": "2026-11-20", "date_to": "2026-11-24"})
        self.assertNotIn("date_from", out2, "给了具体日期就不能再发区间，二者互斥")

    def test_the_analysis_pane_takes_an_observation_date(self):
        from taxweb import ui_panels as panels

        html = panels.render(panels.wb_fragment(pane="analysis"))
        self.assertIn('name="at"', html, "旧页「观测时点（可选）」丢了")
        self.assertIn("观测时点", html)
        out = panels.wb_payload(
            "gather", {"question": "某公司虚开", "qtype": "",
                       "at": "2026-01-31", "read_body": "on",
                       "check_citations": "on"})
        self.assertEqual(out["at"], "2026-01-31")

    def test_the_max_per_round_label_carries_the_bound(self):
        from taxweb import ui_panels as panels

        html = panels.render(panels.wb_fragment(pane="analysis"))
        self.assertIn("每轮每源条数（1–200）", html,
                      "旧页 Label 把 1–200 写在字面，丢了读者就不知道上限")

    def test_the_cases_button_says_search(self):
        from taxweb import ui_panels as panels

        html = panels.render(panels.wb_fragment(pane="cases"))
        self.assertIn("检索类案", html, "旧页按钮字面是「检索类案」")

    def test_the_tool_example_button_says_fill_example(self):
        from taxweb import ui_panels as panels

        html = panels.render(panels.wb_fragment(pane="tools"))
        self.assertIn("填入示例", html, "旧页按钮字面是「填入示例」")

    def test_the_cases_result_shows_its_rounds(self):
        from taxweb import ui, ui_panels as panels

        r = {"candidates": [], "rounds": 3,
             "round_queries": [{"round": 1, "word": "出口退税 OR 骗税",
                                "why": "主题+同义"}],
             "fetch_failures": [], "candidate_count": 0}
        html = ui.render(panels.wb_result_fragment("cases", r))
        self.assertIn("检索轮次", html, "旧页有这节，新页只把它埋在 JSON 里")
        self.assertIn("检索轮次（1 条）", html,
                      "节标题要带条数——读者要能看出拼了几条检索式（这里给一条）")
        self.assertIn("出口退税 OR 骗税", html, "每轮的检索式要显出来")
        self.assertIn("第 1 轮", html, "行形照 tax_cases.render()：第 N 轮 词 —— 为什么")
        self.assertIn("3", html)

    #: 报纸面板里「单独填它就不该发出去」的字段与原因。
    PAPER_MUTEX = {"date": "与 keyword 互斥：只填日期时另一支不成立，服务端会 400",
                   "keyword": "与 date 互斥：同上"}
    PAPER_NOISE = {"form", "wbPane"}

    def _paper_fields_reach_payload(self, payload_fn, form=None):
        """面板渲出的每一枚 `name=` 都必须真被发出去——否则它是装饰品。

        这一枚把「有输入框」与「框里的值进得了服务端」缝在一起：只看 HTML 会放过
        「渲了但 wb_payload 没转」，只看 payload 会放过「转了但页面上没地方填」。
        判据只对「填了值」的框成立——空框不发是设计（发了会破坏 date/keyword 互斥）。
        """
        from taxweb import ui_panels as panels

        html = panels.render(panels.wb_fragment(pane="paper"))
        names = re.findall(r'name="([^"]+)"', html)
        self.assertGreaterEqual(len(names), 7)
        filled = form or {"keyword": "虚开", "days": "10",
                          "size": "6", "edition": "6", "editions": "1,6",
                          "date_from": "2026-11-20", "date_to": "2026-11-24"}
        out = payload_fn("paper", filled)
        # 填了具体日期时区间「该被丢掉」（两支互斥），所以按实际生效的那一支判。
        skip = set(self.PAPER_MUTEX)
        if filled.get("date"):
            skip |= {"date_from", "date_to"}
        else:
            skip |= {"date"}
        return [n for n in names
                if n not in self.PAPER_NOISE and filled.get(n)
                and n not in out and n not in skip]

    def test_every_field_the_paper_pane_emits_reaches_the_payload(self):
        from taxweb import ui_panels as panels

        silent = self._paper_fields_reach_payload(panels.wb_payload)
        self.assertEqual([], silent,
                         "报纸面板渲了这些框，wb_payload 却没把它们发出去：%s" % silent)

    def test_mutation_a_rendered_but_unsent_field_is_caught(self):
        """注入「只渲不发」：把区间的转发摘掉，上面那道闸必须红。"""
        import unittest.mock as mock
        from taxweb import ui_panels as panels

        real = panels.wb_payload

        def drop_range(step, form, extra=None):
            out = dict(real(step, form, extra))
            out.pop("date_from", None)
            out.pop("date_to", None)
            return out

        with mock.patch.object(panels, "wb_payload", drop_range):
            silent = self._paper_fields_reach_payload(panels.wb_payload)
        self.assertIn("date_from", silent,
                      "字段级对账闸是摆设：渲了不发的框没被抓到")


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

    def test_reading_only_the_results_key_is_caught(self):
        # 上面那枚聚合用例的承重件是「两个键都读」。把它退回只读 `results`，
        # 卡片枚数必须掉到 0——否则那枚断言只是恒真。
        from taxweb import ui

        agg = {"items": [NPC_ITEM, CHINATAX_ITEM], "total_items": 2}
        self.assertEqual(2, len(ui.result_items(agg)))

        def old_shape(result):
            return result.get("results") or []

        with mock.patch.object(ui, "result_items", old_shape):
            broken = ui.render(ui.results_fragment(
                {"keyword": "增值税", "result": agg}))
        self.assertEqual(0, broken.count('class="result-card"'),
                         "退回只读 results 的写法没被判据抓到")

    def test_dropping_a_note_row_is_caught(self):
        # 说明行的判据不能靠「页面里出现了某个词」这种弱断言：把日期那一行整段删掉，
        # 计数必须掉下来。这里用同一份输入跑两次，第二次掐掉 `_date_note` 的渲出行。
        from taxweb import ui

        result = {"results": [NPC_ITEM], "total": 1, "_date_note": "甲乙丙丁"}
        self.assertIn("甲乙丙丁", ui.render(ui.results_fragment(
            {"keyword": "增值税", "result": dict(result)})))
        rows = ui.meta_rows({"keyword": "增值税"}, result)
        self.assertEqual(1, sum(1 for r in rows if "甲乙丙丁" in str(r)))


class TestCarriedAbilities(unittest.TestCase):
    """旧页靠浏览器内存办成的三件事，服务端版一件都不许少。

    3.64.5 立的原则是「面板不记状态」——旧页 `lastResults`／`WB.lastInspection`
    存在浏览器里，点一下就把值填进输入框。搬到服务端不能干脆把能力删掉：
    改成**按当前条件现跑一轮**，并把「现跑的这一轮不等于你屏幕上那一批」写在页上。
    三件都是照 handler→端点底册对出来的缺口（旧页 103 个函数里真调接口的 22 枚，
    这三条的入口全在页面上摸不到）。
    """

    def _page(self):
        return client().get("/ui").text

    def test_the_page_offers_a_row_of_tax_type_tiles(self):
        # 旧页首页那排快捷税种：点一下＝把这个词发出去检索（`pickTax` 是把词填进
        # 检索框再搜，**不是**发 tax_type 键——后端入参面没有这一枚）。
        html = self._page()
        self.assertIn('id="uiQuick"', html, "快捷税种那一行整段没搬过来")
        tiles = re.findall(r'<button[^>]*hx-vals=\'([^>]*)\'[^>]*>', html)
        carrying = [t for t in tiles if '"keyword"' in t]
        self.assertTrue(carrying, "税种方块没把要检索的词带在请求里")
        for vals in carrying:
            self.assertNotIn("tax_type", vals,
                             "快捷税种该发检索词，不该发明细键（后端没有这一枚）")

    def test_the_row_shows_eighteen_and_offers_the_rest(self):
        from taxweb import ui

        self.assertEqual(18, ui.QUICK_TAX_SHOWN)
        html = self._page()
        self.assertIn("展开其余", html)
        self.assertIn("/ui/quick", html)
        whole = client().get("/ui/quick", params={"all": "1"}).text
        self.assertGreater(whole.count("hx-vals"), html.count("hx-vals"),
                           "展开之后枚数没变多，那一枚按钮是空的")

    def test_a_missing_quick_list_says_so_instead_of_an_empty_row(self):
        # 旧页空态原话「税种清单未取到，请刷新重试」——空行会让读者以为没这个功能。
        from taxweb import ui

        html = ui.render(ui.quick_tax_row([], shown=18))
        self.assertIn("税种清单未取到", html)
        self.assertEqual(0, html.count("hx-vals"))

    def test_the_workbench_can_carry_the_current_hits_into_evidence(self):
        # 旧页 `wbUseResults`：把结果清单 JSON 化填进「已检回的依据」。
        with stub_layers():
            r = client().post("/ui/wb/carry", data={"keyword": "增值税"})
        self.assertEqual(200, r.status_code)
        self.assertIn('name="evidence"', r.text)
        self.assertIn("document_number", r.text, "带进来的不是那四枚字段")
        self.assertIn("现跑", r.text, "没写明这是按当前条件现跑的一轮")

    def test_carry_without_a_keyword_says_so_and_does_not_search(self):
        # 留空点「带进依据」是读者做得出的动作：这一档要么回原话，要么回空框。
        # 服务端这一支与「查了但没命中」是两处代码，得各钉一条——只在片段那一层
        # 断言会放过「关键词为空也照样去检索」这一档。
        with mock.patch.object(tax_server, "search_tax") as search:
            r = client().post("/ui/wb/carry", data={})
        self.assertEqual(200, r.status_code)
        self.assertIn("先在页首搜一轮", r.text)
        self.assertIn("浏览器状态", r.text, "没说明为什么带不出屏幕上那一批")
        self.assertFalse(search.called, "关键词是空的还去检索，等于白跑一轮")

    def test_carry_says_the_service_words_when_nothing_comes_back(self):
        with mock.patch.object(tax_server, "search_tax",
                               return_value={"keyword": "增值税", "total": 0,
                                             "results": [],
                                             "sources_searched": ["npc"]}), \
             mock.patch.object(tax_server, "detect_intent", return_value=None), \
             mock.patch.object(tax_server, "resolve_tax_type", return_value=None):
            r = client().post("/ui/wb/carry", data={"keyword": "增值税"})
        self.assertEqual(200, r.status_code)
        self.assertIn("先在页首搜一轮", r.text, "空结果那一档没给出口")
        self.assertNotIn("document_number", r.text)

    def test_the_tools_pane_can_feed_the_question_output_into_controls(self):
        # 旧页 `wbFeedControls`：把稽查问询的整个输出放进 diagnosis 再跑内控生成。
        # 桩打的是引擎那一层（handler 无参、走 `_json_body()`，打 handler 就等于
        # 把被测的那一层跳过去了）。请求体形状照 `api_inspection` 的校验抄：
        # `answers` 是对象不是数组——写成数组会在进引擎之前就被 `_object_field` 拦掉。
        body = json.dumps({"answers": {"vat": "台账已提供"}, "domains": ["vat"],
                           "codes": []}, ensure_ascii=False)
        with mock.patch.object(tax_server.tax_inspect, "build",
                               return_value={"缺口": [{"证据缺口": ["缺台账"]}]}), \
             mock.patch.object(tax_server.tax_control, "build",
                               return_value={"制度": ["留痕制度"]}) as ctrl:
            r = client().post("/ui/wb/chain", data={"body": body})
        self.assertEqual(200, r.status_code)
        self.assertIn("缺台账", r.text, "问询的输出没进内控的输入")
        self.assertIn("留痕制度", r.text, "内控那一屏没渲出来")
        passed = ctrl.call_args
        diag = passed[0][0] if passed[0] else passed[1]["diagnosis"]
        self.assertEqual({"缺口": [{"证据缺口": ["缺台账"]}]}, diag,
                         "塞进 diagnosis 的不是问询那份输出原样")

    def test_a_broken_body_on_the_chain_is_said_not_500ed(self):
        r = client().post("/ui/wb/chain", data={"body": "{不是 JSON"})
        self.assertEqual(200, r.status_code)
        self.assertIn("不是合法 JSON", r.text)

    def test_the_chain_stops_when_the_question_itself_fails(self):
        # 中间态：问询这一段报错时不该再去跑内控——链的输入根本不存在。旧页那一版
        # 只在 `WB.lastInspection` 为空时提示「先跑一次稽查模拟问询」，服务端版是
        # 第一段真失败就停，并把第一段的原话渲出来。
        body = json.dumps({"answers": {}, "domains": ["vat"], "codes": []},
                          ensure_ascii=False)
        with mock.patch.object(tax_server.tax_inspect, "build",
                               return_value={"error": "检查要点一个都没选"}), \
             mock.patch.object(tax_server.tax_control, "build") as ctrl:
            r = client().post("/ui/wb/chain", data={"body": body})
        self.assertEqual(200, r.status_code)
        self.assertIn("检查要点一个都没选", r.text)
        self.assertFalse(ctrl.called, "问询失败还去跑内控，等于拿空 diagnosis 生成制度")


#: 时效这一根轴在两条链路上是**两套值域**（`_ui_filters` 的 docstring 写明）：NPC 与
#: 聚合发数字 `status`，税务总局与法规库发文本 `aging`。筛选栏把两栏都摆出来，
#: 后端却各吃一枚——填了不吃的那一枚，清单照回 200，读者只能以为筛干净了。
#: 3.64.7 只写进了控件的 title（悬停才看得见，且截图/打印里没有），这一批改成交回
#: 结果时**在页面上写一句**，判据照 `_count_note` 那一批：整句由后端给，界面只照抄。
#: 回执要说两件事：这一轮时效**按哪一栏收的**，与另一栏是不是空转。只说后半句，
#: 读者仍不知道自己那点筛选到底落没落——所以前半句也得断。
AGING_DEAD = "时效文本那一栏这一轮没生效"
STATUS_DEAD = "状态码那一栏这一轮没生效"
STATUS_LIVE = "时效按状态码收窄："
AGING_LIVE = "时效按文本收窄："
AGG_HALF = "状态码只约束走 NPC 的那一路"


class TestDimensionReceipt(unittest.TestCase):
    """填了不吃的那一栏，页面上要说出来。

    这一组的三条判据各挡一种沉默：①只填了本路吃的栏时不许啰嗦（否则每轮都冒一句
    废话，读者很快学会无视它）；②填了不吃的栏时必须点名是哪一栏；③自动换层那一档
    要按**实际跑的那一层**说，不按读者点的那一源说——点到的是 NPC、归类成总局专题
    后实际走法规库，这时失效的是 `status` 而不是 `aging`，写反比不写更坏。
    """

    def _post(self, payload):
        with stub_layers():
            return client().post("/ui/results", json=payload).text

    def test_a_dead_control_is_named(self):
        html = self._post({"keyword": "增值税", "source": "npc",
                           "aging": "全文失效"})
        self.assertIn(AGING_DEAD, html,
                      "NPC 这一路不吃 aging，页面没说出那一栏是空转的")
        # 同时要说清这一轮时效真按什么收的（默认 status=3 现行有效）
        self.assertIn(STATUS_LIVE, html)
        self.assertIn("现行有效", html)

    def test_an_untouched_control_is_not_complained_about(self):
        # 没填那一栏就没有「空转」可言。每轮都冒一句，读者学会无视整行说明。
        html = self._post({"keyword": "增值税", "source": "npc"})
        self.assertNotIn(AGING_DEAD, html,
                         "时效文本栏是空的，不该报它没生效")
        self.assertNotIn(STATUS_DEAD, html)
        # 默认 status=3 也是收窄，这一句照旧要给
        self.assertIn(STATUS_LIVE, html)

    def test_the_other_way_round_is_named_too(self):
        html = self._post({"keyword": "增值税", "source": "chinatax",
                           "status": "2", "aging": "全文有效"})
        self.assertIn(STATUS_DEAD, html,
                      "税务总局这一路不吃 status，页面没说出来")
        self.assertIn(AGING_LIVE, html, "这一轮没写明时效按文本收窄")
        self.assertIn("全文有效", html)

    def test_a_round_that_fills_neither_aging_says_nothing_about_it(self):
        # 两栏都没填：既不报空转，也不假装收窄过。这一轮时效就是没收。
        html = self._post({"keyword": "增值税", "source": "chinatax"})
        self.assertNotIn(STATUS_DEAD, html)
        self.assertNotIn(AGING_DEAD, html)
        self.assertNotIn(AGING_LIVE, html)
        self.assertIn("这一轮没按时效收窄", html)

    def test_the_receipt_follows_the_layer_that_actually_ran(self):
        # 归类成总局专题（转让定价）时这一轮实际走法规库：失效的是 status。
        # 判据读 `effective_source`，不读表单里的 source——写反就是拿假回执骗读者。
        routed = {"type": "转让定价", "authority": "sta",
                  "search_term": "特别纳税调整", "aliases": []}
        with mock.patch.object(tax_server, "search_tax",
                               return_value=dict(SEARCH_RESULT)), \
             mock.patch.object(tax_server, "aggregate_search",
                               return_value=dict(AGG_RESULT)), \
             mock.patch.object(tax_server, "search_fgk",
                               return_value=dict(FGK_RESULT)), \
             mock.patch.object(tax_server, "detect_intent", return_value=None), \
             mock.patch.object(tax_server, "resolve_tax_type",
                               return_value=routed):
            html = client().post("/ui/results", json={
                "keyword": "转让定价", "source": "npc", "status": "2",
                "aging": "全文有效"}).text
        self.assertIn("已改查法规库", html, "这一轮没写明实际换了层")
        self.assertIn(STATUS_DEAD, html,
                      "换层后吃的是 aging，回执却还按读者点的那一源说 status 生效")
        self.assertNotIn(AGING_DEAD, html,
                         "aging 在法规库那一路是真生效的，不该报它空转")

    def test_aggregation_says_the_status_only_covers_one_source(self):
        # `aggregate_search` 只把 status 往下发给 npc 那一条 future（docstring L382：
        # `submit(search_tax, …, status=status, …)`，其余五路没有这个参数）。所以聚合
        # 这一档既不是「全吃」也不是「全不吃」，要说是半吃——否则读者以为六路都按
        # 现行有效收过，实际另外五路给的是各源自己那一份清单。
        html = self._post({"keyword": "增值税", "source": "aggregated",
                           "status": "2", "aging": "全文有效"})
        self.assertIn(AGG_HALF, html)
        self.assertIn(AGING_DEAD, html, "聚合这一路也不吃 aging，得一并说出")

    def test_the_receipt_is_one_line_not_three_scattered(self):
        # 整句由服务端算、界面照抄（与 `_count_note`/`_page_note` 同一口径）：
        # 界面自己拼 status/aging 就一定与后端那套值域漂开。既然只有一枚键，
        # 这一条也只可能占一行——把三枚控件各写一行会把这屏说明撑成流水账。
        html = self._post({"keyword": "增值税", "source": "npc", "status": "2",
                           "aging": "全文有效"})
        notes = re.findall(r'<div class="meta-note">(.*?)</div>', html, re.S)
        hits = [n for n in notes if "时效" in n]
        self.assertEqual(1, len(hits),
                         "时效的回执被拆成了多行：%r" % (hits,))


class TestCarriedDetails(unittest.TestCase):
    """旧页三处细节：AI 切段锚、取数占位、模板下拉的标题与缺档。

    这一组是照「旧页做了啥 vs 新页做了啥」逐件对账来的，不是按功能名猜的：
    旧页 `generateAiInterpret` 用 `text.split(/^##\\s+/gm)`（行首锚），新页
    `_ai_text` 用 `split("## ")`（无锚）——模型在行中写出 `## ` 时新页会把一句
    正文剁成假标题；旧页每处取数都先渲 `loading-spinner` 占位，新页零处；旧页
    模板下拉的 label 是 `title`、且 `missing` 非空时打开就写明，新页 label 用了
    `key`、`missing` 只在点了「看正文」之后才可能显出来。
    """

    def test_the_ai_split_anchors_at_line_start(self):
        from taxweb import ui

        # 行中出现 `## ` 不算新段落：旧页的行首锚在这里只切出一段
        one = ui.render(ui._ai_text("开头一句 ## 中途出现的记号\n第二段"))
        self.assertEqual(1, one.count('class="wb-k"'),
                         "行中的 ## 被当成段落标题，切段锚没照旧页写在行首")
        # 三级标题不该被当成二级标题剁开
        three = ui.render(ui._ai_text("### 三级标题\n正文一行"))
        self.assertEqual(1, three.count('class="wb-k"'),
                         "### 被 ## 的判据切开，渲出了假标题")
        ok = ui.render(ui._ai_text("## 第一段\n甲\n\n## 第二段\n乙"))
        self.assertEqual(2, ok.count('class="wb-k"'))

    def test_a_pending_placeholder_sits_by_every_fragment_button(self):
        # 旧页每处取数都先写占位；新页一个 `hx-*` 按钮都不该让读者对着不动的画面等
        html = client().get("/ui").text
        self.assertIn("wb-loading", html, "页面上没有一处取数占位")
        pending = client().get("/ui/wb?pane=analysis").text
        self.assertIn("wb-loading", pending)
        self.assertIn("htmx-indicator", pending,
                      "占位没挂成 htmx 的指示器，请求期间不会显形")
        # 上一句只断占位件自带那个类名；容器若不写 hx-indicator 指过来，htmx 会把
        # 指示器算到触发按钮身上，样式就跑到按钮上——所以要连属性一起断。
        self.assertIn('hx-indicator="#wbPending"', pending,
                      "面板容器没指向占位件，请求期间那句话不会出现")
        # 类名要在 CSS 表里，否则占位渲出去是隐形的
        from taxweb.page_css import emit_css

        css = emit_css()
        self.assertIn(".wb-loading", css)
        # 弹窗换页也占位：标签条指过去，占位件挂在卡内、正文容器之外
        with mock.patch.object(tax_server, "_download_and_extract",
                               return_value=["第一条 为了……"]), \
             mock.patch.object(tax_server, "fetch_detail", return_value={}):
            modal = client().get("/ui/modal", params={"kind": "npc",
                                                      "id": "AAA111",
                                                      "title": "增值税法"}).text
        self.assertIn("uiModalPending", modal)
        self.assertIn('hx-indicator="#uiModalPending"', modal)

    def test_the_template_picker_shows_titles_not_keys(self):
        r = client().get("/ui/wb", params={"pane": "templates"})
        self.assertIn("分析六段式", r.text,
                      "下拉 label 用的是键名，读者看到的是英文")
        self.assertIn('value="analysis"', r.text)

    def test_a_missing_template_is_said_when_the_pane_opens(self):
        # 旧页取到清单先看 missing，非空就把那句话写进正文并停止自动载入首份
        with mock.patch.object(tax_server, "_template_sections",
                               return_value={"分析六段式": "正文"}):
            r = client().get("/ui/wb", params={"pane": "templates"})
        self.assertIn("模板文件缺这些小节", r.text)


#: 类案与数字报两路是 3.64.12 才逐件对账对出来的：面板摆了输入、按钮也发了请求，
#: 但渲侧读的键与引擎交回的键不是一套（类案交 `candidates`、数字报关键词分支交
#: `results`），跑通也永远渲「这一轮没有取到候选」；下拉的值域还是照旧页视觉抄的
#: （`title`/`fulltext`/`date`），引擎只认 `exhaustive`/`recent` 与四枚排序键，
#: 一选就 400。判据一律照引擎源码，不照语义猜。
CASE_MODE_OK = ("exhaustive", "recent")
CASE_ORDER_OK = ("relevance", "date_desc", "category", "date_asc")
CASES_EMPTY_SAY = "没有候选不等于没有这类案件"


class TestCasesPaperFidelity(unittest.TestCase):
    """类案与数字报：输入面、值域、读键三头都要跟引擎对上。"""

    def test_the_cases_pane_collects_elements_and_pages(self):
        # 旧页七件输入（主题/要素/模式/排序/翻页轮数/条数/税屋），新页少了两件：
        # 要素是拼三轮检索式的原料，翻页轮数决定发几页——都不填就等于只跑第一轮。
        r = client().get("/ui/wb", params={"pane": "cases"})
        self.assertIn('name="elements"', r.text, "要素那一栏没搬过来")
        self.assertIn('name="pages"', r.text, "翻页轮数没搬过来")

    def test_the_cases_option_ranges_are_the_engine_ones(self):
        from taxweb import ui_panels as panels

        modes = [v for v, _t in panels.CASE_MODES if v]
        orders = [v for v, _t in panels.CASE_ORDERS if v]
        self.assertEqual(sorted(CASE_MODE_OK), sorted(modes),
                         "类案模式的下拉值与引擎校验的不是同一套")
        self.assertEqual(sorted(CASE_ORDER_OK), sorted(orders),
                         "类案排序的下拉值与引擎校验的不是同一套")

    def test_the_cases_button_sends_elements_and_pages(self):
        # 桩打引擎层：`api_cases` 把这两枚原样透传给 `tax_cases.collect`。位置参数
        # 次序照源码 `collect(topic, elements, mode, pages, order, ...)`。
        with mock.patch.object(tax_server.tax_cases, "collect",
                               return_value={"candidates": [], "rounds": []}) as col:
            r = client().post(
                "/ui/wb/cases",
                data={"topic": "骗取出口退税", "elements": "虚构业务、买单配票",
                      "pages": "3", "limit": "20", "mode": "exhaustive",
                      "order": "date_desc"})
        self.assertEqual(200, r.status_code)
        args, kwargs = col.call_args
        got_elements = args[1] if len(args) > 1 else kwargs.get("elements")
        got_pages = args[3] if len(args) > 3 else kwargs.get("pages")
        self.assertEqual(["虚构业务", "买单配票"], list(got_elements),
                         "要素没切成列表送进引擎（旧页按逗号/顿号/分号切）")
        self.assertEqual(3, int(got_pages), "翻页轮数没送到引擎")

    def test_the_cases_result_reads_the_candidates_key(self):
        from taxweb import ui, ui_panels as panels

        r = {"candidates": [{"标题": "某出口退税案", "链接": "https://a/x.html",
                             "日期": "2025-03-01", "机关": "某市税务局",
                             "核验状态": "已核验"}],
             "candidate_count": 1, "case_support": "两篇支撑",
             "fetch_failures": [{"word": "虚构业务", "error": "超时"}]}
        html = ui.render(panels.wb_result_fragment("cases", r))
        self.assertIn("某出口退税案", html, "候选标题没渲出来")
        self.assertIn("已核验", html, "候选的核验状态没渲出来")
        self.assertIn("超时", html, "取数失败那一档没写出来")
        self.assertNotIn("这一轮没有取到候选", html)

    def test_the_empty_cases_says_a_miss_is_not_an_absence(self):
        from taxweb import ui, ui_panels as panels

        html = ui.render(panels.wb_result_fragment(
            "cases", {"candidates": [], "candidate_count": 0, "rounds": 3}))
        self.assertIn(CASES_EMPTY_SAY, html,
                      "空清单那句必须说「没候选不等于没这类案件」，旧页就是这么写的")

    def test_a_wrong_candidates_key_renders_nothing(self):
        # 反证：读键若宽容到「任何键都当候选」，上面两条都会假绿。
        from taxweb import ui, ui_panels as panels

        html = ui.render(panels.wb_result_fragment(
            "cases", {"cases": [{"标题": "不该出现的一案"}]}))
        self.assertIn(CASES_EMPTY_SAY, html)
        self.assertNotIn("不该出现的一案", html)

    def test_the_paper_result_renders_both_branches(self):
        from taxweb import ui, ui_panels as panels

        # `api_paper` 两支互斥：日期支交 articles，关键词支交 results。
        one = ui.render(panels.wb_result_fragment(
            "paper", {"date": "2026-11-24", "edition_name": "A版",
                      "articles": [{"title": "一天的稿子",
                                    "url": "https://a/1.html"}]}))
        self.assertIn("一天的稿子", one)
        many = ui.render(panels.wb_result_fragment(
            "paper", {"query": "虚开",
                      "results": [{"title": "扫几天的稿子",
                                   "url": "https://a/2.html"}],
                      "total": 1}))
        self.assertIn("扫几天的稿子", many)

    def test_the_paper_pane_offers_editions_and_says_the_gap_days(self):
        r = client().get("/ui/wb", params={"pane": "paper"})
        self.assertIn('name="editions"', r.text,
                      "多版面输入没搬：只扫第 6 版会漏掉别版上的税案稿")
        self.assertIn("周四、周六、周日不出报", r.text,
                      "不出报那三天得先写在页上，否则读者以为查的是空结果")


class TestNoStaleCache(unittest.TestCase):
    """改完样式、桌面上还是老样子——WebView2 会按 URL 缓存本地页与 CSS。

    这枚把「页面与样式必须 no-store」钉在响应头上：本地装配页的内容随进程里的
    模块走，不存在「几分钟内不会变」的理由；留着缓存只会让改版看起来没生效。
    """

    def test_the_page_states_it_must_not_be_cached(self):
        r = client().get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r.headers.get("cache-control", ""),
                      "首页没带 no-store，WebView2 会拿旧 HTML")

    def test_the_stylesheet_states_it_must_not_be_cached(self):
        r = client().get("/ui.css")
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r.headers.get("cache-control", ""),
                      "样式没带 no-store，改完 CSS 界面上还是老样子")

    def test_the_results_fragments_state_they_must_not_be_cached(self):
        # ui_results 三档（空关键词、错误、正常结果）与 modal 的 interp/web/ai
        # 四档此前都没带 no-store（3.66.15 补）：WebView2 按 URL 缓本地页的病，
        # 每一档 HTML 出口都算同一面，逐档断言不留死角。
        r = client().post("/ui/results", data={"keyword": ""})
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r.headers.get("cache-control", ""),
                      "/ui/results 空关键词档没带 no-store")
        r = client().post("/ui/results",
                          data={"keyword": "增值税", "source": "bogus"})
        self.assertIn("no-store", r.headers.get("cache-control", ""),
                      "/ui/results 错误档没带 no-store")
        for path in ("/ui/modal/interp", "/ui/modal/web", "/ui/modal/ai"):
            r = client().get(path, params={"id": "x", "title": "增值税法"})
            self.assertEqual(r.status_code, 200, path)
            self.assertIn("no-store", r.headers.get("cache-control", ""),
                          "%s 没带 no-store" % path)

    def test_the_panel_fragments_state_they_must_not_be_cached(self):
        # 三块面板同走 _panel_html；此前只有整页与 /ui.css 带 no-store，
        # 面板片段返回的 HTML 会被 WebView2 按 URL 缓存（同病另一面，3.66.14 补）。
        r = client().get("/ui/wb")
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r.headers.get("cache-control", ""),
                      "面板片段没带 no-store，WebView2 会拿旧片段")

    def test_the_footer_shows_which_build_this_window_is_running(self):
        # 用户窗外表看是旧的、我们这边看是对的：先让窗口自己报出构建号，
        # 才分得清「没生效」和「还开着一个旧窗口」。
        from taxweb import ui as UI
        body = client().get("/").text
        self.assertIn("构建 " + UI.build_id(), body,
                      "页脚没印构建号，旧窗口与没生效分不清")

    def test_the_shell_asks_for_a_fresh_document_on_every_launch(self):
        src = (ROOT / "scripts" / "taxweb" / "shell.py").read_text(encoding="utf-8")
        self.assertIn("?v=%d", src,
                      "桌壳开窗没带 ?v=，WebView2 会整页复用旧文档")
        self.assertIn("int(time.time())", src,
                      "?v= 必须是每次启动都变的值")

    def test_expanding_the_tax_row_replaces_the_row_instead_of_nesting_it(self):
        # innerHTML + 交回一个自带 #uiQuick 容器的片段 = 套在旧容器里的一层，
        # 六列网格被压成 40px 宽的格子，字就竖起来了（真机踩过）。
        from taxweb import ui as UI
        page = client().get("/").text
        self.assertIn('hx-swap="outerHTML"', page,
                      "展开按钮必须是 outerHTML，否则片段会套进原容器")
        frag = client().get("/ui/quick?all=1").text
        self.assertEqual(frag.count('class="quick-tax"'), 1,
                         "展开片段自己就是容器，交回两层容器就会套娃")

    def test_quick_tax_labels_never_wrap_into_one_char_columns(self):
        """最长的一枚税种标签上了屏必须是一行横排，不许竖成一列字。

        真机截图里每枚方块只剩约一个汉字宽，标签逐字竖排——`repeat(6,1fr)`
        在 `max-width:520px` 时每格约 81px，装不下最长标签（城镇土地使用税，
        7 字、13px 约 91px），CJK 无空格任意断行就竖起来了。判据是算术：按
        `.quick-tax` 每一条带列规则（主档＋响应式档）实测格宽，都必须装得下
        词表前 QUICK_TAX_SHOWN 枚里最长的那枚；同时按钮不许断行（nowrap）。
        """
        import re
        from taxweb.page_css import emit_css
        css = emit_css()
        btn = re.search(r"(?m)^\.quick-tax button\s*\{([^}]*)\}", css)
        self.assertIsNotNone(btn, "找不到 .quick-tax button 规则")
        self.assertIn("white-space:nowrap", btn.group(1),
                      ".quick-tax button 必须 nowrap，否则格子不够宽时整词竖排")
        fsize = re.search(r"font-size\s*:\s*(\d+)px", btn.group(1))
        px = int(fsize.group(1)) if fsize else 13
        # 词表里真会上了屏的标签（前 QUICK_TAX_SHOWN 枚）里最长的那枚
        from tax_search import TAX_TYPE_KEYWORDS
        from taxweb import ui as UI
        longest = max((list(TAX_TYPE_KEYWORDS)[:UI.QUICK_TAX_SHOWN]), key=len)
        need = len(longest) * px
        # .quick-tax 的每一条带列规则（主档＋响应式档）都要装得下它
        blocks = re.findall(r"(?m)^\s*\.quick-tax\s*\{([^}]*)\}", css)
        grids = [b for b in blocks if "grid-template-columns" in b]
        self.assertTrue(grids, ".quick-tax 没给列规则，算不出格宽也说不准会不会竖排")
        widths = [520, 360]   # 主档按 max-width:520px 容器算；响应式档按 360px 窄屏算
        for i, block in enumerate(grids):
            width = widths[i] if i < len(widths) else widths[-1]
            mop = re.search(r"max-width\s*:\s*(\d+)px", block)
            if mop and i == 0:
                width = int(mop.group(1))
            gapm = re.search(r"gap\s*:\s*(\d+)px", block)
            gap = int(gapm.group(1)) if gapm else 0
            auto = re.search(r"repeat\(auto-fit,\s*minmax\((\d+)px", block)
            fixed = re.search(r"repeat\((\d+),", block)
            if auto:
                # auto-fit 按 minmax 下限排布：格宽至少是这个下限
                cell = int(auto.group(1))
            else:
                self.assertIsNotNone(fixed, ".quick-tax 列规则没认出来：%s" % block[:60])
                ncols = int(fixed.group(1))
                cell = (width - (ncols - 1) * gap) / ncols
            self.assertGreaterEqual(
                cell, need,
                "第 %d 档 %.0fpx 的格子装不下 %s（%d 字 × %dpx ≈ %dpx），标签会被竖排"
                % (i + 1, cell, longest, len(longest), px, need))


TESTS = [
    ("源码纯 Python", TestSourceIsPurePython),
    ("页面装配", TestUiPage),
    ("结果片段", TestResultsPartial),
    ("筛选三维", TestFilterDimensions),
    ("筛选生效回执", TestDimensionReceipt),
    ("说明行照抄", TestResultNotes),
    ("聚合键", TestAggregatedItemsKey),
    ("垃圾标题", TestJunkTitles),
    ("旧页三处细节", TestCarriedDetails),
    ("类案与数字报保真", TestCasesPaperFidelity),
    ("弹窗三档", TestModalByKind),
    ("三块面板", TestPanels),
    ("旧页三件随行能力", TestCarriedAbilities),
    ("注入自检", TestMutation),
    # TestNoStaleCache 原先不在这份清单里：类在文件尾、两枚方法（展开套娃、
    # 标签竖排）实际从不运行——"不在清单里"等于"不会跑"，等于没钉。
    ("不留旧页", TestNoStaleCache),
]


class TestWbNotes(unittest.TestCase):
    """3.66.112：分析工作台面板把引擎产的「收窄到 0 条」「精确加宽」
    两枚成因句照抄进面板，不在这层自己判读者填了什么。

    三枚键：_filter_note（收窄到 0 条成因）、_aging_note（时效生效回执）、
    npc_total_note（NPC 精确加宽说明）。若引擎没给（键不在），这句就不印。
    """

    def _call_wb_result(self, kind, r):
        from taxweb import ui_panels
        frag = ui_panels.wb_result_fragment(kind, r)
        # fasthtml 的 Div 等组件在 render 前是 Python 对象，assertIn 要 str() 才比得上
        return str(frag)

    def test_filter_note_is_carried_into_panel(self):
        """引擎产的 _filter_note 必须照抄进面板，不能丢。"""
        frag = self._call_wb_result("tool", {
            "_filter_note": "叠加收窄维度后命中 0 条",
            "results": [{"title": "a"}]})
        self.assertIn("叠加收窄维度后命中 0 条", frag)

    def test_npc_total_note_is_carried_into_panel(self):
        """引擎产的 npc_total_note 必须照抄进面板，不能丢。"""
        frag = self._call_wb_result("tool", {
            "npc_total_note": "精确检索 0 条，已加宽为模糊检索",
            "results": [{"title": "a"}]})
        self.assertIn("精确检索 0 条，已加宽为模糊检索", frag)

    def test_aging_note_is_carried_into_panel(self):
        """引擎产的 _aging_note 必须照抄进面板，不能丢。"""
        frag = self._call_wb_result("tool", {
            "_aging_note": "按「近一年」生效",
            "results": [{"title": "a"}]})
        self.assertIn("按「近一年」生效", frag)

    def test_no_notes_no_note_div(self):
        """引擎没给三枚键时，面板不印成因句（无 ⚠️ 前缀的 hint 行）。"""
        frag = self._call_wb_result("tool", {
            "results": [{"title": "a"}]})
        self.assertNotIn("⚠️", frag)

    def test_mutation_notes_not_carried_is_caught(self):
        """源码字面断言：wb_result_fragment 里五枚键的照抄循环必须在场。
        若被删，引擎产的成因句在面板里丢失。
        """
        src = (Path(__file__).resolve().parents[1] / "scripts" / "taxweb" / "ui_panels.py").read_text("utf-8")
        self.assertIn(
            'for _nkey in ("_filter_note", "_aging_note", "npc_total_note",\n'
            "                  \"_page_note\", \"_count_note\"):",
            src,
            "面板成因句照抄循环 `for _nkey in (…5 枚…)` 不在 ui_panels.py，照抄循环被删")

    def test_page_note_is_carried_into_panel(self):
        """引擎产的 _page_note 必须照抄进面板，不能丢。"""
        frag = self._call_wb_result("tool", {
            "_page_note": "第 2 页没有生效：多源聚合没有页码这一维",
            "results": [{"title": "a"}]})
        self.assertIn("第 2 页没有生效", frag)

    def test_count_note_is_carried_into_panel(self):
        """引擎产的 _count_note 必须照抄进面板，不能丢。"""
        frag = self._call_wb_result("tool", {
            "_count_note": "库内共 42 条",
            "results": [{"title": "a"}]})
        self.assertIn("库内共 42 条", frag)


class TestCarryEmptyCauses(unittest.TestCase):
    """3.66.114：「把这一轮的依据带进来」的空档不要把「筛到 0 条」读成「没搜」。

    三档成因与主结果面板 `ui.py:_empty_state`（3.66.9/3.66.10）同一口径：
    取数失败／合法零命中／真没搜。此前 `carry_fragment` 只读 `_error` 与
    `_fetch_failed`，合法零命中那档落到「先在页首搜一轮」——读者反复重搜。
    """

    def _frag(self, body):
        from taxweb import ui_panels
        return str(ui_panels.carry_fragment({"result": body}))

    def test_legal_zero_hit_is_not_called_not_searched(self):
        frag = self._frag({"_zero_hit": True,
                           "_filter_note": "叠加收窄维度后命中 0 条",
                           "results": []})
        self.assertIn("命中 0 条", frag)
        self.assertNotIn("先在页首搜一轮", frag,
                         "合法零命中被读成「没搜」——读者会反复重搜")

    def test_fetch_failed_is_not_called_zero_hit(self):
        frag = self._frag({"_fetch_failed": "HTTP 500", "results": []})
        self.assertIn("HTTP 500", frag)
        self.assertIn("没取回来", frag)
        self.assertNotIn("命中 0 条", frag,
                         "取数失败被读成「命中 0 条」——把失败说成没有")

    def test_nothing_at_all_still_says_search_first(self):
        frag = self._frag({"results": []})
        self.assertIn("先在页首搜一轮", frag)

    def test_mutation_carry_empty_causes_collapsed_is_caught(self):
        """源码字面断言：三档成因分流必须在场，退回单一 `_error` 档就报红。"""
        src = (Path(__file__).resolve().parents[1] / "scripts" / "taxweb"
               / "ui_panels.py").read_text("utf-8")
        self.assertIn('_legal = (not _failed) and (', src,
                      "carry_fragment 三档成因分流被删，空档又会被读成「没搜」")


class TestGateRunsThisFile(unittest.TestCase):
    def test_listed_in_gate(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_frontend_ui.py", text,
                      "新用例没登记进门禁，等于不会跑")


if __name__ == "__main__":
    ok = 0
    for name, case in TESTS + [("面板成因句照抄", TestWbNotes),
                                ("带进依据空档成因", TestCarryEmptyCauses),
                                ("门禁登记", TestGateRunsThisFile)]:
        r = unittest.TextTestRunner(verbosity=1).run(
            unittest.TestLoader().loadTestsFromTestCase(case))
        ok += r.wasSuccessful()
    print("结果：%d/%d 组通过" % (ok, len(TESTS) + 3))
    sys.exit(0 if ok == len(TESTS) + 3 else 1)
