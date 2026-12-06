#!/usr/bin/env python3
"""首页与页面装配的契约用例。不联网、不开浏览器。

3.64.0 之前这一层钉的是 `frontend/index.html` 的逐字节还原：骨架、`<style>` 段与应用
JS 都必须由组件/数据表发射出来，与那份页面文件一模一样。用户令 m49926 起那条口径被
取代：**旧页面整体退役，根路由与新页 `/ui` 同一台页**。所以这里不再比字节，改比三件
仍然会骗人的事：

1. 根路由必须真的服务新页，不是留着旧页、或空着等人手打 `/ui`；
2. 页面上唯一的脚本是 htmx 官方 CDN 件，没有内联应用脚本、没有 vendor 本地件；
3. 旧页面与只服务旧页面的装配层不许留在树里——留着就还会有人改它、而没人跑它。

用法：
    python tests/test_frontend_pages.py

退出码：全过 0，有失败 1。
"""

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

from taxweb.app import create_app  # noqa: E402
from taxweb import ui  # noqa: E402


class TestRootServesTheNewPage(unittest.TestCase):
    """`/` 与 `/ui` 是同一台页，不是「新页在 /ui、根还在旧页」。"""

    def setUp(self):
        self.client = create_app().test_client()
        self.root = self.client.get("/").text
        self.ui = self.client.get("/ui").text

    def test_the_two_routes_render_the_same_page(self):
        self.assertEqual(self.root, self.ui,
                        "根路由还停在旧页：首页与 /ui 分成两台，读者从根路径进去看不到新页")

    def test_the_page_carries_the_new_page_hooks(self):
        for marker in ('id="uiQuery"', 'id="uiFilters"', 'id="uiResults"',
                       'id="uiQuick"'):
            self.assertIn(marker, self.root, marker)

    def test_the_page_scripts_are_htmx_plus_the_blank_link_interceptor(self):
        import re
        scripts = re.findall(r"<script[^>]*>", self.root)
        # 3.66.44 破例（m70253）：页面脚本恰两枚——HTMX CDN 一枚＋拦 _blank 的裸
        # <script> 一枚（转壳 _LinkBridge 新开窗）。裸脚本只许这一枚、且正文必须是它：
        # 多一枚裸脚本就等于把逻辑搬回页面，少了这枚就等于链接又跳系统浏览器。
        self.assertEqual(['<script src="%s">' % ui.HTMX_SRC, "<script>"], scripts,
                         "页面只许两枚脚本：HTMX 必须走 CDN，裸脚本只许拦 _blank 那一枚")
        self.assertIn("open_in_app", self.root,
                      "裸 <script> 不在场：原文链接点下去又跳系统默认浏览器")
        self.assertNotIn("/static/htmx.min.js", self.root,
                         "vendor 本地件已按用户令删除，CDN 之外不再留第二份")


class TestOldPageIsGone(unittest.TestCase):
    """旧页面与只服务它的装配层必须整体退出，不是留着没人跑。"""

    def test_the_old_page_and_assembler_are_gone(self):
        for rel in ("frontend/index.html", "scripts/taxweb/pages.py",
                    "scripts/taxweb/page_body.py"):
            self.assertFalse((ROOT / rel).exists(),
                             f"{rel} 还在：旧页整套退役没走完，改了新页也不会有人看它")


class TestResultsErrorIsAnHtmlFragment(unittest.TestCase):
    """`POST /ui/results` 筛选写错那一档必须交回 HTML 片段，不是 JSON 4xx。

    `#uiResults` 是 htmx 的交换目标，默认 `responseHandling` 不交换 4xx 响应——
    回一枚 JSON 400 等于让画面冻住。`ui_guide_search` 早已把错误折进片段（200），
    主结果面板这一支要同一口径。
    """

    def setUp(self):
        self.client = create_app().test_client()

    def test_bad_source_returns_html_not_json(self):
        r = self.client.post("/ui/results", data={"keyword": "x", "source": "bogus"})
        self.assertEqual(r.status_code, 200,
                         "筛选写错被 4xx 拦住了：htmx 默认不交换 4xx，画面冻住")
        ctype = r.headers.get("content-type", "")
        self.assertIn("text/html", ctype,
                      "错误档交回的不是 HTML 片段，htmx 拿 JSON 没法交换进 #uiResults")
        self.assertIn("bogus", r.text, "服务端原话没进片段")

    def test_good_source_still_returns_a_fragment(self):
        r = self.client.post("/ui/results", data={"keyword": "增值税", "source": "npc"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers.get("content-type", ""))

    def test_a_rejected_request_is_not_reported_as_zero_hits(self):
        """请求被拒时不许同时说「没有检索到」——那是把「没查」读成「没货」。

        `result["_error"]` 只由 `/ui` 的两条错误档写入（`/ui/results` 与
        `/ui/guide/search`），写它的时候检索根本没发出去；真取数失败走的是
        `_fetch_failed`／`engine_error` 另两枚键。所以只要 `_error` 在场，
        「没有检索到」「换更短的关键词」这两句就一定是在说假话。
        """
        r = self.client.post("/ui/results", data={"keyword": "增值税", "source": "bogus"})
        self.assertIn("source 只认", r.text, "服务端原话没进片段")
        self.assertNotIn("没有检索到", r.text,
                         "请求被拒却还印「没有检索到」：读者会读成「查了，但没有」")
        self.assertNotIn("换更短的关键词试试", r.text,
                         "请求被拒时给「换个词」的建议，等于让人去修一个没坏的东西")

    def test_fetch_failed_is_not_reported_as_zero_hits_either(self):
        """取数失败（_fetch_failed）时也不许印「没有检索到」——同样「没查」读成「没货」。

        取数失败走 `_fetch_failed` 键，不是 `_error`：超时、断连、非 200、不是 JSON。
        这档走到空态时要把原因显出来，同时闭嘴「没有检索到／换更短的关键词」——
        否则读者会把「服务器没取回来」读成「库里没有这条」。
        """
        html = ui.render(ui.results_fragment({
            "keyword": "增值税",
            "result": {"_fetch_failed": "HTTP 500"}},
        ))
        self.assertIn("HTTP 500", html,
                      "服务端原话（取数失败原因）没进片段")
        self.assertNotIn("没有检索到", html,
                         "取数失败却印「没有检索到」：把服务故障读成空命中")
        self.assertNotIn("换更短的关键词试试", html,
                         "取数失败时给「换个词」的建议，等于让人去修一个没坏的东西")

    def test_the_guide_route_has_the_same_shape(self):
        r = self.client.get("/ui/guide/search", params={"keyword": "增值税",
                                                       "step": "user_type"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers.get("content-type", ""))

    def test_wb_step_typo_returns_html_not_json(self):
        """3.66.20：`/ui/wb/{step}` 的读者敲错步骤名（如 `bogus`）不能回 JSON 400——
        这是读者在步骤输入框里填出来的形状，不是手打 URL 的口子。旧写法
        `as_json({"error": …}), 400` 会让 htmx 不交换、画面冻住；与 law- 分支
        「法规页要带条目号」同口径：200 把原话渲进面板。
        """
        r = self.client.post("/ui/wb/bogus", data={"keyword": "增值税"})
        self.assertEqual(r.status_code, 200,
                         "步骤名写错被 4xx 拦住：htmx 不交换 4xx，面板冻住")
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("没有这一步", r.text, "服务端原话没进片段")

    def test_wb_tool_typo_returns_html_not_json(self):
        """3.66.43：`/ui/wb/tool` 的工具名写错档不回 JSON 400——「运行」按钮
        （`ui_panels.py:648`、hx-post 进 `#wbOut`）的目标是这一支，4xx 冻屏。
        工具下拉的合法值永远在 `_sel` 的 option 里（`ui_panels.py:636`），写错只
        能手改表单碰到，但出口形状与未知 step（3.66.20）同口径：200 + 原话 + 「可选」键。
        """
        from tax_server import _WB_TOOLS
        r = self.client.post("/ui/wb/tool", data={"tool": "bogus", "body": "{}"})
        self.assertEqual(r.status_code, 200,
                         "工具名写错被 4xx 拦住：htmx 不交换 4xx，「运行」按钮冻屏")
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("工具只认", r.text, "服务端原话没进片段")
        self.assertIn("可选", r.text, "合法工具清单没进片段（`wb_result_fragment` 没有「可选」键）")
        for k in sorted(_WB_TOOLS):
            self.assertIn(k, r.text, "合法工具 %s 没在片段的「可选」行里" % k)


class TestModalErrorIsAnHtmlFragment(unittest.TestCase):
    """3.66.39 缺陷三：`/ui/modal` 与两枚标签页路由的缺参档交回 HTML 片段，不是 JSON 4xx。

    弹窗骨架（`GET /ui/modal`，标签条与「原文」按钮的 `hx-get` 目标）与官方解读／相关
    网页两页（`GET /ui/modal/interp|web`，标签条与省份下拉的 `hx-get` 目标）都是 htmx
    交换目标——缺参这一档若回 JSON 400，弹窗不更新、冻屏。与 3.66.8 主结果面板同口径：
    原话进片段、状态码 200。**POST** `/ui/modal/ai`（AI 页真生成按钮的 `hx-post` 目标）
    缺 id 这一档 3.66.40 起同样改 200 HTML 片段（那枚按钮就是生成按钮，缺 id 冻屏与
    其它三枚同型）。**GET** `/ui/modal/ai` 缺 id 档初版保留 400，理由写成「article 档
    不渲按钮、唯一 hx 目标走合法参数」——3.66.42 复核发现 NPC 条目的弹窗标签条上
    「AI 解读」那枚是 `hx-get` 按钮（`ui.py` `_tab_bar` 只对 article 档写死说明 Span，
    npc 档照常渲 Button），且 `_ident()` 在缺 id 时不带 id 键、其余四枚标签照常发，
    所以点 AI 标签这一发就在 `_tab_href` 的 `"ai"` 那条上，冻屏真实存在；本批 GET
    缺 id 改走 `_modal_error`，与 POST 同口径。
    """

    def setUp(self):
        self.client = create_app().test_client()

    def test_bad_kind_is_html_not_json(self):
        r = self.client.get("/ui/modal", params={"kind": "bogus"})
        self.assertEqual(r.status_code, 200, "缺参档 4xx 冻屏：htmx 不交换 4xx")
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("kind 只认", r.text, "服务端原话没进片段")

    def test_npc_without_id_is_html_not_json(self):
        r = self.client.get("/ui/modal", params={"kind": "npc"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("NPC 条目要带 id", r.text)

    def test_article_without_url_or_title_is_html_not_json(self):
        r = self.client.get("/ui/modal", params={"kind": "article", "source": "chinatax"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("要带 url 或 title", r.text)

    def test_interp_missing_title_is_html_not_json(self):
        r = self.client.get("/ui/modal/interp",
                            params={"kind": "npc", "id": "1", "source": "npc"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("title 不能为空", r.text)

    def test_web_missing_title_is_html_not_json(self):
        r = self.client.get("/ui/modal/web",
                            params={"kind": "article", "source": "chinatax"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("title 不能为空", r.text)

    def test_post_ai_missing_id_is_html_not_json(self):
        """3.66.40：POST 生成按钮的目标是 `#uiModalCard`（hx-post），缺 id 冻屏同型。"""
        r = self.client.post("/ui/modal/ai", data={"question": "问一句"})
        self.assertEqual(r.status_code, 200, "POST 缺 id 4xx 冻屏：生成按钮的 hx-post 目标")
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("NPC 条目要带 id", r.text, "服务端原话没进片段")

    def test_get_ai_missing_id_is_also_html_not_json(self):
        """3.66.42：GET 缺 id 档不是「手打 URL 才撞得到」——NPC 条目的弹窗标签条上「AI 解读」
        那枚标签是 `hx-get` 按钮（`ui.py` `_tab_bar`：kind=="npc" 时 ai 不走说明 Span 分支），
        `_ident()` 在缺 id 时不带 id 键、其余四枚标签照常发，所以点 AI 标签这一发就在
        `_tab_href` 的 `"ai"` 那条上——错在 `_tab_bar` 的判定条件与本路由的判据不一致。
        3.66.40 的 docstring 把 GET 这一档记成「article 档无 hx 目标」漏算了 npc 档；
        本批改走 `_modal_error`，与 POST 缺 id 档同口径。
        """
        r = self.client.get("/ui/modal/ai")
        self.assertEqual(r.status_code, 200, "GET 缺 id 4xx 冻屏：NPC 条目的 AI 标签是 hx-get 按钮")
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("NPC 条目要带 id", r.text, "服务端原话没进片段")


class TestPanelCloseErrorIsAnHtmlFragment(unittest.TestCase):
    """3.66.41 缺陷五：`/ui/panel/close` 的 slot 校验档回 JSON 400，hx-get 的关闭按钮
    交换目标是这只槽位本身（`ui_panels.py` 三枚 `_btn("✕", "/ui/panel/close?slot=…", "#guideSlot")`，
    槽位进 `_panel_state` 之前先校验）——slot 写错时 4xx 不交换，面板不关、冻屏。
    现合法 slot 只有前端照抄的那三枚（零写错面），冻屏需手改 URL 才触发；但出口
    的 400 是这一族最后一枚 JSON 4xx，与其它 `/ui/*` 片段出口同口径（`_panel_html`
    而非 `_panel_error`：关槽位那一只没有结果片段的槽位，走「空槽位＋原话」）。
    """

    def setUp(self):
        self.client = create_app().test_client()

    def test_bad_slot_is_html_not_json(self):
        r = self.client.get("/ui/panel/close", params={"slot": "bogus"})
        self.assertEqual(r.status_code, 200,
                         "slot 写错 4xx 冻屏：关闭按钮的 hx-get 目标是这只槽位")
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("slot 只认", r.text, "服务端原话没进片段")
        self.assertIn("bogus", r.text, "收到的那枚槽位名没进片段")

    def test_each_legal_slot_still_strips(self):
        for slot in ("guideSlot", "calcSlot", "wbSlot"):
            r = self.client.get("/ui/panel/close", params={"slot": slot})
            self.assertEqual(r.status_code, 200)
            self.assertIn('id="%s"' % slot, r.text)


class TestFilterMemory(unittest.TestCase):
    """3.66.52 轮 1：筛选条件记忆（服务端会话内按 keyword 存最近一组）。

    读者切走再切回就丢上一组筛选；「恢复上一组筛选」按钮（hx-post /ui/filter/recall）
    按检索词读回记下的那组填回筛选栏。错误档（没记过／keyword 空）也回 200 HTML，
    htmx 不交换 4xx（冻屏口径同 3.66.8/10/47）。
    """

    def setUp(self):
        self.client = create_app().test_client()
        # 清空会话记忆，避免上一枚用例的残留
        from tax_server import _FILTER_MEMO, _FILTER_ORDER
        _FILTER_MEMO.clear()
        _FILTER_ORDER.clear()

    def test_a_search_remembers_the_filter_set(self):
        r = self.client.post("/ui/results", data={"keyword": "增值税", "source": "npc",
                                                   "scope": "title", "size": "20",
                                                   "status": "3", "sort": "date"})
        self.assertEqual(r.status_code, 200)
        from tax_server import _filters_memo_get
        memo = _filters_memo_get("增值税")
        self.assertIsNotNone(memo, "成功取数后筛选没记进会话")
        self.assertEqual(memo.get("source"), "npc")
        self.assertEqual(memo.get("scope"), "title")
        self.assertEqual(memo.get("size"), "20")
        self.assertEqual(memo.get("status"), "3")
        self.assertEqual(memo.get("sort"), "date")

    def test_recall_returns_the_saved_set_as_html(self):
        self.client.post("/ui/results", data={"keyword": "增值税", "source": "npc",
                                               "scope": "title", "in_title": "on", "precise": "on"})
        r = self.client.post("/ui/filter/recall", data={"keyword": "增值税"})
        self.assertEqual(r.status_code, 200, "召回档 4xx 冻屏：htmx 不交换 4xx")
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("已恢复上一组筛选", r.text, "记下的那组筛选没回填进片段")
        self.assertIn('id="uiFilters"', r.text, "回填片段没带筛选栏容器")
        self.assertIn('name="source" value="npc"', r.text, "记下的 source 没回填成 select 的 value")
        self.assertIn("selected", r.text, "记下的勾选没回填成 selected")

    def test_recall_with_no_memo_is_still_200_html(self):
        r = self.client.post("/ui/filter/recall", data={"keyword": "企业所得税"})
        self.assertEqual(r.status_code, 200, "没记过筛选也 4xx＝冻屏：要 200 说明")
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("还没记过筛选", r.text, "没记过的那句出口没进片段")

    def test_recall_with_empty_keyword_is_200_html(self):
        r = self.client.post("/ui/filter/recall", data={})
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("还没记过筛选", r.text, "空 keyword 档要回说明出口，不是炸")


class TestDedupDisclosure(unittest.TestCase):
    """3.66.57：聚合层标题近重复去重(0.7)合并了几条，必须在结果里写明。

    缺口：`aggregate_search` 用 `deduplicate()` 按字符三元 Jaccard 剪近重复，
    返回字典却只有去重后的 `total_items`——「各源取回 X 条、共 Y 条」的差值
    靠读不到的数推断，同题异址的稿子会被默认阈值静默吃掉（tax_server.py
    docstring 已点名它「会把两条不同地址的稿子错并成一条」）。
    """

    def test_aggregator_reports_how_many_it_merged(self):
        import tax_aggregator as AGG
        from unittest import mock

        # 两源各回一条、标题近重复（Jaccard ≥ 0.7）→ 合并后只剩一条带进 items
        near = [{"title": "关于印发增值税暂行条例的通知", "url": "https://a/1"},
                {"title": "关于印发增值税暂行条例的通知", "url": "https://b/2"}]
        fake_npc = lambda *a, **k: {"results": near[:1], "total": 1}
        fake_chinatax = lambda *a, **k: {"results": near[1:], "total": 1}

        def _fake_typed(name):
            return fake_npc if name == "search_tax" else fake_chinatax

        with mock.patch.object(AGG, "search_tax", fake_npc), \
             mock.patch.object(AGG, "search_chinatax", fake_chinatax):
            r = AGG.aggregate_search("增值税", size=5,
                                     sources=["npc", "chinatax"])
        self.assertEqual(r["dedup_before"], 2, "聚合前条数没进返回字典")
        self.assertEqual(r["dedup_dropped"], 1, "被合并的条数没进返回字典")
        self.assertEqual(r["total_items"], 1, "去重后总数应为 1")

    def test_results_fragment_shows_the_merge_count_in_the_meta_bar(self):
        from taxweb import ui
        data = {"keyword": "增值税",
                "result": {"keyword": "增值税", "total_items": 1,
                           "dedup_before": 3, "dedup_dropped": 2,
                           "items": [{"title": "中华人民共和国增值税法",
                                      "url": "https://example.invalid/1"}]}}
        html = ui.render(ui.results_fragment(data))
        self.assertIn("标题近重复合并了 2 条", html,
                      "去重合并数没进元行，读者继续对不上「取回 X、共 Y」")


class TestNpcTotalNoteDisclosure(unittest.TestCase):
    """3.66.58：NPC 精确检索加宽档的 total 说明（_total_note）要接进聚合层与界面。

    缺口：`search_tax` 在精确检索带日期区间时把 total 按候选所在那一档报、主发那一
    档的数留 `source_total`、两档各报什么写进 `_total_note`（tax_search.py:984）——
    但聚合层此前只读条目、不读响应级这枚说明，两档口径在聚合结果里失传。
    """

    def test_aggregator_carries_the_npc_total_note(self):
        import tax_aggregator as AGG
        from unittest import mock
        note = "接口这一枚 total 随 pageSize 换值：主发 10 报 219、加宽档报 3108"
        fake_npc = lambda *a, **k: {"results": [{"title": "增值税法", "url": "https://a/1"}],
                                    "total": 3108,
                                    "source_total": 219,
                                    "_total_note": note,
                                    "items": []}
        with mock.patch.object(AGG, "search_tax", fake_npc):
            r = AGG.aggregate_search("增值税法", size=5, sources=["npc"])
        self.assertEqual(r.get("npc_total_note"), note,
                         "聚合层没把 NPC 的 _total_note 收成 npc_total_note")

    def test_results_fragment_shows_the_npc_total_note(self):
        from taxweb import ui
        data = {"keyword": "增值税法",
                "result": {"keyword": "增值税法", "total_items": 1,
                           "npc_total_note": "接口这一枚 total 随 pageSize 换值：主发 10 报 219、加宽档报 3108",
                           "items": [{"title": "中华人民共和国增值税法",
                                      "url": "https://example.invalid/1"}]}}
        html = ui.render(ui.results_fragment(data))
        self.assertIn("NPC 总数口径", html, "NPC 两档 total 说明没进元行，读者继续对不上")
        self.assertIn("主发 10 报 219", html)

    def test_no_npc_note_means_no_tag(self):
        from taxweb import ui
        data = {"keyword": "增值税",
                "result": {"keyword": "增值税", "total_items": 1,
                           "items": [{"title": "x", "url": "https://example.invalid/1"}]}}
        html = ui.render(ui.results_fragment(data))
        self.assertNotIn("NPC 总数口径", html)


class TestGateRunsThisFile(unittest.TestCase):
    def test_listed_in_gate(self):
        text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_frontend_pages.py", text,
                      "新增尺没登记进 run_all.OFFLINE_GROUP，改了也没人跑")


if __name__ == "__main__":
    unittest.main(verbosity=2)