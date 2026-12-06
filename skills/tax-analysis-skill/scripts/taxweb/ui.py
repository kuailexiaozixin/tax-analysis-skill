# -*- coding: utf-8 -*-
"""新 UI 的视图层：页面骨架、结果片段、弹窗片段，全部用 FastHTML 组件拼。

3.64.4 按用户令落这一层（m48768「前端页面用 FastHTML 完全替代，纯 Python 代码，
无 HTML、CSS 和 JavaScript」＋ m49926「我没要求逐字节相同，我要求的是用 FastHTML
重做前端页面」＋ m49933 点名的功能面：搜索框、搜索按钮、关键词列表、高级筛选、
智能引导、算式展开、分析工作台）。三条口径写在这里，判据在
`tests/test_frontend_ui.py`：

- **源码里不写标记**。标签一律走 FastHTML 的大写组件（`Div`/`Span`/`A`…），属性名
  用 Python 关键字参数（连字符形式由 `fastcore.xml` 在渲染时补齐），样式整段来自
  `page_css.emit_css()` 那张数据表。所以「零标记/样式/脚本字面」可以静态扫这份源码
  来验收。
- **交互走声明式，脚本走官方 CDN**（3.64.12 按用户令 m55829 改）。页面只加载
  `HTMX_SRC` 那一枚脚本，版本钉在 **2.0.7**——与 FastHTML 官方默认头同源
  （`fasthtml/core.py` 的 `htmxsrc` 就是这个 URL）。为什么不再供仓内副本：这技能
  六个源全要联网，「断网也能用」本来就不成立，而 vendor 换来的只是「同源」这一层
  自足，代价是仓里躺一枚 51,076 字节的二进制资产、多一条 `/static` 路由、以及打包
  时要 `--add-data` 带它进包并按冻结基路径读（CDN 只是个 URL，反而没有这层）。
  **钉版本的理由留下来了**：本仓「读者做得出的动作一律 200＋服务端原话进片段」整套
  状态码口径是按 2.0.7 的默认 `responseHandling` 实测定的（`ui_panels.py` 里那句
  「`hx-swap:value` 这一档没实现」也是同一份实测），所以 URL 带版本号、不写 `@latest`，
  升级要重跑前端行为尺。取不到脚本时页面不是白屏也不是静默：`Body` 里另有一枚
  `Noscript`，写明「这一页的动作要靠浏览器的脚本」——旧页那 103 个手写函数在这条路
  上不需要。
- **弹窗对所有源开放**（m49953 点名的缺口）。旧页面按「条目有没有 NPC 的 bbbs_id」
  分两种卡，非 NPC 条目的卡面写「点开无弹窗」。这一层改成按源分三档：NPC 走
  bbbs_id 的四标签全套；税务总局与法规库的条目由服务端抓正文（`fetch_article_body`），
  抓不到回直链；其余网页源同样给直链，官方解读与相关网页按**标题**查，不要求 ID。
  取数函数一律不在客户端跑。

- **一处破例：页面末尾一段拦 _blank 的小脚本（3.66.44 m70253）**。「零手写脚本」
  本是三条口径之一：窗口里点原文链接，_blank 默认交系统浏览器（或整窗替换），
  都不是「应用内开新页面」。新窗只能由壳层 `webview.create_window` 建，页面与
  壳层之间没有别的通道——所以这一段脚本是唯一通道：捕获阶段拦 `_blank`，见
  到的只有 `window.pywebview.api.open_in_app`（壳的 `_LinkBridge`）时才接管，
  无壳浏览器直开页面时该对象不存在、行为不变。破例的边界由
  `tests/test_frontend_ui.py` 的两条静态尺钉死（只许这一段、且必须含
  `open_in_app`），不是开一个「随便写脚本」的口子。

页面装配延迟 import 的理由与 `ui_panels.py` 同：命令行与 MCP 两端都 import
`tax_server`，不该为一次页面请求付 fasthtml 的导入成本——所以这一层只被
`tax_server` 的 `/ui*` 路由函数在调用时导入。
"""
import json
import re
from pathlib import Path
from urllib.parse import quote

from fasthtml.common import (A, Body, Button, Details, Div, H1, Head, Html,
                             Input, Label, Link, Main, Meta, Noscript, Option, P,
                             Script, Select, Span, Strong, Summary, Title, to_xml)

HERE = Path(__file__).resolve().parent

#: 六路数据源的展示词表。顺序就是结果上方那一行 chips 的显示顺序，与后端
#: `tax_aggregator.DEFAULT_SOURCES` 同序（键集合由 `tests/test_server_routes.py` 盯）。
#: 旧页面那一份存在 JS 里，这一层搬到 Python，注释里说明的每一条都得留着。
SOURCES = {
    "npc": {"icon": "📜", "label": "NPC法规库", "short": "NPC", "cls": "src-npc",
            "url": "https://flk.npc.gov.cn"},
    "chinatax": {"icon": "🏛️", "label": "国家税务总局", "short": "总局",
                 "cls": "src-chinatax", "url": "https://www.chinatax.gov.cn"},
    "fgk": {"icon": "🏛️", "label": "税务法规库", "short": "法规库",
            "cls": "src-chinatax", "url": "https://fgk.chinatax.gov.cn"},
    "sogou": {"icon": "🔎", "label": "搜狗搜索", "short": "搜狗", "cls": "src-anysearch",
              "url": "https://m.sogou.com"},
    "shui5": {"icon": "🏠", "label": "税屋(实务解读)", "short": "税屋",
              "cls": "src-anysearch", "url": "https://www.shui5.cn"},
    "wechat": {"icon": "💬", "label": "微信公众号(实务解读)", "short": "公众号",
               "cls": "src-anysearch", "url": "https://so.qq.com"},
    "ctax": {"icon": "📰", "label": "中国税网(报社转载与税案)", "short": "中国税网",
             "cls": "src-anysearch", "url": "https://www.ctaxnews.com.cn"},
}

#: 卡面「📅」那一栏该叫什么。各路给的不是同一件事：NPC 是公布日期，税务总局与
#: 法规库是成文日期，中国税网是站点自己标的发布日期。
DATE_FIELD = {"npc": "公布", "chinatax": "成文", "fgk": "成文", "ctax": "发布",
              "shui5": "发布", "wechat": "发布", "sogou": "日期"}

#: 聚合那一行提示里的源名串（旧页面从词表渲出全量，不手写「覆盖税屋与公众号」）。
AGG_HINT = "、".join(v["short"] for v in SOURCES.values())

#: 时效档位到样式类与图标的映射。NPC 给数字状态码，法规库给的是录入项文本
#: （"全文有效"），两种都要认——文本态掉进「时效未标注」等于把明明标了有效的文件
#: 显示成没标。
_STATUS_CODE = {1: ("s-abolished", "🔴", "已废止"), 2: ("s-amended", "🟡", "已修改"),
                3: ("s-effective", "🟢", "现行有效"), 4: ("s-pending", "🔵", "尚未生效")}
_STATUS_TEXT = (("废止", "s-abolished", "🔴"), ("失效", "s-abolished", "🔴"),
                ("尚未生效", "s-pending", "🔵"), ("未生效", "s-pending", "🔵"),
                ("修改", "s-amended", "🟡"), ("修订", "s-amended", "🟡"),
                ("有效", "s-effective", "🟢"))

#: URL 进 href 之前的协议闸。只放 http(s)，伪协议一律给 None（渲染成纯文本而非链接）。
_SAFE_SCHEME = re.compile(r"^https?://", re.I)

#: 弹窗的四个标签页：(代号, 题面)。npc 档与 article 档同样四枚，只是取数入口不同。
MODAL_TABS = (("law", "原文"), ("interp", "官方解读"),
              ("ai", "AI 解读"), ("web", "相关网页"))

#: 省级税务站点的下拉表：**(显示名, 子域)**。旧页面的 `const PROVINCES` 就这一份，
#: 3.64.4 搬弹窗时整段丢了，「按省查解读」这条真能力随之没有入口。这里只留数据，
#: 站点模板仍由服务端 `search_interpretations()` 拼（`{province}.chinatax.gov.cn`），
#: 面板不自己拼站名——两处各拼一份，早晚会漂。
PROVINCES = (
    ('全国', ''),
    ('北京', 'beijing'),
    ('上海', 'shanghai'),
    ('天津', 'tianjin'),
    ('重庆', 'chongqing'),
    ('广东', 'guangdong'),
    ('深圳', 'shenzhen'),
    ('浙江', 'zhejiang'),
    ('江苏', 'jiangsu'),
    ('山东', 'shandong'),
    ('四川', 'sichuan'),
    ('湖北', 'hubei'),
    ('湖南', 'hunan'),
    ('河南', 'henan'),
    ('河北', 'hebei'),
    ('福建', 'fujian'),
    ('厦门', 'xiamen'),
    ('安徽', 'anhui'),
    ('辽宁', 'liaoning'),
    ('大连', 'dalian'),
    ('吉林', 'jilin'),
    ('黑龙江', 'heilongjiang'),
    ('江西', 'jiangxi'),
    ('山西', 'shanxi'),
    ('陕西', 'shaanxi'),
    ('甘肃', 'gansu'),
    ('青海', 'qinghai'),
    ('云南', 'yunnan'),
    ('贵州', 'guizhou'),
    ('广西', 'guangxi'),
    ('海南', 'hainan'),
    ('内蒙古', 'neimenggu'),
    ('宁夏', 'ningxia'),
    ('新疆', 'xinjiang'),
    ('西藏', 'xizang'),
    ('青岛', 'qingdao'),
    ('宁波', 'ningbo'),
)


#: 弹窗一次交一整张卡，替换单位就是这张卡（`#uiModalCard`）。若只换正文容器，
#: 点一次标签会把 tab 条连同剩下三枚链接一起换掉，读者再也切不回「原文」。
MODAL_CARD_ID = "uiModalCard"
MODAL_BODY_ID = "uiModalBody"
#: 换页占位件挂在这枚 id 上，由标签条的 `hx-indicator` 指过来。
MODAL_PENDING_ID = "uiModalPending"


def _ident(kind, ident, url, title, source, province=""):
    """把「这张卡看的是哪一条」压成一串查询参数，四枚标签共用。"""
    pairs = [("kind", kind), ("title", title)]
    if kind == "npc":
        pairs.append(("id", ident))
    else:
        pairs.append(("source", source))
        if url:
            pairs.append(("url", url))
    if province:
        pairs.append(("province", province))
    return "&".join("%s=%s" % (k, quote(esc(v), safe="")) for k, v in pairs)


def _tab_href(code, kind, ident, url, title, source, province=""):
    query = _ident(kind, ident, url, title, source, province)
    return {"law": "/ui/modal?", "interp": "/ui/modal/interp?",
            "ai": "/ui/modal/ai?", "web": "/ui/modal/web?"}[code] + query


def _tab_bar(tab, kind, ident, url, title, source, province=""):
    out = []
    for code, label in MODAL_TABS:
        if code == tab:
            out.append(Span(label, cls="tab-btn active"))
        elif code == "ai" and kind != "npc":
            # AI 解读要先取法规原文才生成，article 档没有条目号。渲成说明比给一枚
            # 点了只会报「获取全文失败」的按钮诚实。
            out.append(Span("AI 解读（要条目号）", cls="tab-btn",
                            title="这一档没有条目号，AI 解读取不到法规原文"))
        else:
            out.append(Button(label, type="button", cls="tab-btn",
                              **{"hx-get": _tab_href(code, kind, ident, url,
                                                     title, source, province),
                                 "hx-target": "#" + MODAL_CARD_ID,
                                 "hx-swap": "innerHTML"}))
    # 换页期间给一句占位：四枚标签各发一次真取数（原文那页可能要抓附件正文），
    # 整张卡被换掉之前画面不能一动不动。
    return Div(*out, cls="modal-tabs", **{"hx-indicator": "#" + MODAL_PENDING_ID})


def _modal_pending(pid=MODAL_PENDING_ID):
    """弹窗换页占位件。挂在标签条与正文之间——`#uiModalBody` 会在换页时被整个换掉，
    指示器若放在里面，第一次换页之后就不存在了。"""
    return Div("正在取这一页，请稍候……", cls="wb-loading htmx-indicator", id=pid)

#: 自身源码文本。`tests/test_frontend_ui.py` 静态扫的就是它——「零标记/样式/脚本
#: 字面」的判据对象是这一层源码，不是渲染结果。
MODULE_SOURCE = Path(__file__).read_text(encoding="utf-8")


def safe_href(url):
    """外链进 href 前过协议闸：只放 http(s)，其余给 None（渲成纯文本）。"""
    return url if url and _SAFE_SCHEME.match(str(url)) else None


def esc(text):
    """to_xml 会转义文本，但这里统一走 str()，防 None 混进片段。"""
    return "" if text is None else str(text)


def _service():
    """延迟取服务端模块：路由函数被调用时才要它，测试的打桩面也挂在这上面。"""
    import tax_server
    return tax_server


# ── 页面骨架 ────────────────────────────────────────────────────────────────

def render(node):
    """片段出口统一成字符串：`FT` 对象直接进 HTMLResponse 会在 render 上炸。

    装配面一律写组件（Div/Input/A…），只有交出去这一步过这里；页面级那枚
    `page_html()` 已经在做同样的事，这里给片段用。
    """
    return node if isinstance(node, str) else str(to_xml(node))


def css_href():
    """`/ui.css` 带内容指纹：升级后浏览器不会继续用旧样式表。

    桌面壳里 WebView2 会缓存同 URL 的 CSS，改完样式重启服务、页面刷新了样式却
    还是旧的——这类「改了没生效」最难查。指纹取 `emit_css()` 的 SHA-1 前 10 位，
    内容不变 URL 不变（缓存照旧命中），内容一变 URL 就变。
    """
    from taxweb.page_css import fingerprint
    return "/ui.css?v=" + fingerprint()


def build_id():
    """页脚那串构建号：样式指纹。

    改完界面「还是老样子」时，先比对窗口里这串与当前代码这串——不一样就是
    还开着一个旧窗口，而不是改动没生效。
    """
    from taxweb.page_css import fingerprint
    return fingerprint()


def page_html(quick=()):
    return "<!DOCTYPE html>\n" + to_xml(_page_doc(quick))


def css_text():
    from taxweb.page_css import emit_css
    return emit_css()


# 版本钉死在 2.0.7：状态码口径与 `hx-swap` 档位都是按这一版实测的（见模块 docstring）。
HTMX_SRC = "https://cdn.jsdelivr.net/npm/htmx.org@2.0.7/dist/htmx.min.js"


def _panel_slots():
    """三块面板的槽位与入口按钮。

    槽位是空容器：点按钮取回面板片段换进来，面板自己的 ✕ 再把它换回空容器。
    折叠状态完全由「槽位里有没有东西」表示，不写一行脚本、也不在片段里带
    `open` 之类要靠浏览器的状态（见 `ui_panels` 模块 docstring）。
    """
    return Div(
        Div(_panel_btn("智能引导", "/ui/guide", "#guideSlot"),
            _panel_btn("算式展开", "/ui/calc", "#calcSlot"),
            _panel_btn("分析工作台", "/ui/wb", "#wbSlot"),
            cls="toggle-row"),
        Div(id="guideSlot"),
        Div(id="calcSlot"),
        Div(id="wbSlot"),
        cls="results-area",
        id="uiPanels",
    )


def _panel_btn(label, route, target):
    return Button(label, cls="pg-btn",
                  **{"hx-get": route, "hx-target": target, "hx-swap": "innerHTML"})


def _hero_mark():
    """页首那枚标记：一本卷起角的文书，用 CSS 边框与三条横线画出来。

    这一层有一条硬规矩——模块里不出现标记字面（`tests/test_frontend_ui.py::
    TestSourceIsPurePython`），图形也只能交给样式表：`.hero-mark` 是空元素，
    三条正文线与折角由 `::before` / `::after` 给。好处是颜色跟 `currentColor`
    走、窄屏改尺寸只动 CSS；代价是它不能画曲线。
    """
    return Div(cls="hero-mark", **{"aria-hidden": "true"})


def _page_doc(quick=()):
    return Html(
        Head(
            Meta(charset="utf-8"),
            Meta(name="viewport", content="width=device-width, initial-scale=1"),
            Title("规则的起点 — 税务问题分析与依据核查"),
            Link(rel="stylesheet", href=css_href()),
            Link(rel="preload", href=HTMX_SRC, **{"as": "script"}),
        ),
        Body(
            Main(
                Div(Div(Div(_hero_mark(), cls="hero-logo"),
                        H1("规则的起点", cls="hero-title"),
                        _search_form(),
                        quick_tax_row(quick),
                        P("实时检索 %d 路数据源：%s · 时效与日期在筛选栏里收窄"
                          % (len(SOURCES), AGG_HINT), cls="hero-subtitle"),
                        cls="hero-inner"),
                    cls="hero"),
                _filters_bar(),
                _pending_slot(),
                Div(_start_hint(), cls="results-area", id="uiResults"),
                _panel_slots(),
                Div(cls="results-area", id="uiModal"),
                Div(P("%d 路数据源 · 搜索结果仅供参考，以官方发布为准 · 构建 %s"
                      % (len(SOURCES), build_id()), cls="page-footer")),
                cls="body-padded",
                # 指示器挂在 main 上：查询框、搜索按钮、税种方块、示例词、页码按钮
                # 都是从它下面发起的，htmx 沿祖先找最近一枚，面板里的按钮有自己的
                # 指示器（更近）不受影响。少了这一枚，一次检索要等十几秒而屏上
                # 什么都不动，读者会以为没点着。
                **{"hx-indicator": "#uiPending"},
            ),
            Script(src=HTMX_SRC),
            # 拦 _blank（3.66.44 m70253）：原文链接在壳里要应用内开新窗，
            # 不跳系统浏览器。仅当壳桥在场（window.pywebview.api.open_in_app）
            # 才接管，捕获阶段先拦、无壳浏览器直开页面行为不变（走默认 _blank）。
            # 这段是页面里唯一的手写脚本——口径破例的理由与边界钉在
            # tests/test_frontend_ui.py 的 TestShellOpensInApp 与 ⑦source_defects。
            Script("""
document.addEventListener("click", function (e) {
  var a = e.target && e.target.closest ? e.target.closest('a[target="_blank"]') : null;
  if (!a) return;
  var u = a.href;
  if (!u) return;
  var api = window.pywebview && window.pywebview.api;
  if (api && api.open_in_app) {
    e.preventDefault();
    api.open_in_app(u);
  }
}, true);
"""),
            Noscript(P("这一页的检索、筛选与弹窗都要靠浏览器的脚本运转。"
                       "请在浏览器设置里允许执行脚本后刷新。", cls="hero-subtitle")),
        ),
        **{"lang": "zh-CN"},
    )


def _pending_slot(pid="uiPending"):
    """取数占位一句。htmx 在请求期间给这枚元素加 `htmx-request`，样式由它注入的两条规则显形。

    旧页每处 `fetch` 都先手写一行占位再覆盖 innerHTML；这一版没有脚本，占位挂在页面上、
    由 `hx-indicator` 指过来（`ui_panels.pending_slot` 是面板层的双胞胎——这两模块互不
    import，所以各留一份三行的件，而不是让装配层反向依赖面板层）。它必须待在交换目标
    **之外**：放进 `#uiResults` 里会在第一批结果回来时被换掉，之后再也没有指示器可指。
    """
    return Div(Span(cls="loading-spinner"), "正在取数，请稍候……",
               cls="wb-loading htmx-indicator pending-line", id=pid)


def _start_hint():
    """`#uiResults` 的初始态：没有脚本也要说清下一步做什么，并给三枚示例词。

    这三个词分别落在三条不同链路上（政策全文／增值税专题／个税），点下去就能看出
    聚合与单源的结果形态差别；它们是普通 `hx-post` 触发件，与税种方块同路。
    """
    examples = ("研发费用加计扣除", "增值税留抵退税", "个人股权转让个人所得税")
    cells = [Button(w, type="button", cls="choice",
                    **{"hx-post": "/ui/results", "hx-target": RESULT_TARGET,
                       "hx-include": "#uiQuery, #uiFilters",
                       "hx-vals": json.dumps({"keyword": w}, ensure_ascii=False),
                       "hx-sync": RESULT_SYNC}) for w in examples]
    return Div(P("输入关键词开始检索", cls="start-title"),
               P("一次同时查 %d 路数据源；时效、日期与本轮条数在「高级筛选」里收窄。"
                 % len(SOURCES), cls="start-note"),
               Div(*cells, cls="choice-grid"),
               cls="start-hint")


def empty_keyword_fragment():
    """空检索词的回话：不报错、不留白，说清下一步动作。

    `/ui/results` 遇到空词必须回 200（htmx 不交换 4xx 响应），但把
    `keyword required` 这种接口层原话印给读者没有意义——那一句是给脚本看的。
    """
    return Div(P("先输入一个检索词", cls="start-title"),
               P("检索框留空时不会取数；也可以点上面一枚税种方块，或点下面三枚示例词。",
                 cls="start-note"),
               cls="start-hint")


def _search_form():
    # 输入框自己带 hx-post：敲字 400ms 后自动检索；按钮用 hx-include 把筛选栏一并带上。
    # `hx-indicator` 写在这层容器上：htmx 找指示器是从触发元素往上找最近一枚（2.0.7
    # 实测 `ne`→`we`），所以输入框与按钮两处都吃这一枚，不必各写一遍。
    return Div(
        Input(type="text", id="uiQuery", name="keyword",
              placeholder="搜索税收政策关键词…", cls="search-input",
              **{"hx-post": "/ui/results", "hx-target": RESULT_TARGET,
                 "hx-trigger": "keyup changed delay:400ms, search",
                 "hx-include": "#uiFilters",
                 "hx-sync": RESULT_SYNC}),
        Button("搜索", type="button", id="uiSearchBtn", cls="search-btn",
               **{"hx-post": "/ui/results", "hx-target": RESULT_TARGET,
                  "hx-include": "#uiQuery, #uiFilters",
                  "hx-sync": RESULT_SYNC}),
        cls="search-box",
    )


def _filters_bar():
    groups = []
    for key, label, hint, options, chosen in FILTER_FIELDS:
        opts = [_option(val, text, chosen) for val, text in options]
        head = Label(label, title=hint) if hint else Label(label)
        groups.append(Div(head, Select(*opts, name=key), cls="filter-group"))
    # 「匹配」那一栏在旧页面是一枚下拉（模糊／精确），这里换成勾选框：只有两态的
    # 东西用勾选框，读者一眼看得见开没开。名字必须叫 exact——那是后端读的键。
    groups.append(Div(
        Label("匹配", title="按整个检索词精确匹配，不按分词模糊命中。两处例外：归出本体法时"
              "后端强制精确（换源那一行会写明按哪部法检索），聚合那一路这一栏只约束走 NPC 的那一路"),
        Input(type="checkbox", name="exact", value="true"),
        Span("精确匹配整个检索词"), cls="filter-group"))
    dates = Div(
        Label("日期", title="这一维按数据源分两种生效方式：有的由接口自己收窄，"
              "有的只在本轮取回的条目窗口内补筛。本轮哪一路收的是哪一枚日期字段、"
              "取回与剔除多少条，写在结果上方那行日期说明里"),
        Input(type="date", name="date_from"), Span("—"),
        Input(type="date", name="date_to"),
        cls="filter-group filter-group-dates")
    # 「恢复上一组筛选」（3.66.52）：按当前检索词读回会话里记下的那组筛选，
    # 填回筛选栏本身。读者做得出的动作，错误档也回 200 HTML（htmx 不交换 4xx）。
    recall_btn = Button("恢复上一组筛选", type="button",
                        cls="filter-recall", id="filterRecall",
                        attrs={"hx-post": "/ui/filter/recall", "hx-target": "#uiFilters",
                               "hx-include": "#uiQuery"})
    return Details(Summary("高级筛选"),
                   Div(*groups, dates, cls="filters-bar", id="uiFilters"),
                   Div(recall_btn, cls="filter-recall-row"),
                   cls="filters-panel")



# ── 筛选条件记忆回执（3.66.52，轮 1）──────────────────────────────────────
#: 「已记忆筛选：…」那行 meta_bar 的回执文案：拿记下的那组筛选拼一句。
def _filter_memo_text(memo: dict) -> str:
    """把记下的那组筛选拼成一句可读的。只拼有值的那几项，顺序与 FILTER_FIELDS 一致。"""
    labels = {"scope": "范围", "status": "时效", "aging": "时效(search5)", "sort": "排序",
              "source": "数据源", "size": "本轮条数", "date_from": "起", "date_to": "止",
              "exact": "精确匹配"}
    parts = []
    for k in ("scope", "status", "aging", "sort", "source", "size", "date_from", "date_to", "exact"):
        v = memo.get(k)
        if v in (None, ""):
            continue
        if k == "exact" and v in (True, "true", "1"):
            parts.append("精确匹配")
        else:
            parts.append("%s＝%s" % (labels[k], v))
    return "；".join(parts) if parts else "无筛选"


def filters_recall_fragment(memo, keyword=""):
    """「恢复上一组筛选」按钮的回执片段：换筛选栏本身（`#uiFilters`）。

    `memo` 为 None 时交回一句「这一组词（%s）还没记过筛选」（读者做得出的动作，
    200 不冻屏）。有 memo 时把六枚筛选控件的值回填（与 FILTER_FIELDS 同键同值域）。
    """
    if memo is None:
        who = "「%s」" % keyword if keyword else "这一组词"
        return Div(P("⚠️ %s 还没记过筛选，先搜一次再恢复。" % who, cls="meta-note"),
                   cls="filters-recall", id="uiFiltersRecall")
    vals = {k: memo.get(k) for k in ("scope", "status", "aging", "sort", "source",
                                     "size", "date_from", "date_to", "exact")}
    groups = []
    for key, label, hint, options, _default in FILTER_FIELDS:
        chosen = vals.get(key)
        if key == "exact":
            groups.append(Div(Label("匹配", title="按整个检索词精确匹配，不按分词模糊命中"),
                              Input(type="checkbox", name="exact", value="true",
                                      checked=(chosen in (True, "true", "1"))),
                              Span("精确匹配整个检索词"), cls="filter-group"))
            continue
        opts = [_option(val, text, str(chosen)) for val, text in options]
        head = Label(label, title=hint) if hint else Label(label)
        groups.append(Div(head, Select(*opts, name=key,
                                       **{"value": str(chosen)} if chosen not in (None, "") else {}),
                          cls="filter-group"))
    dates = Div(Label("日期", title="这一维按数据源分两种生效方式"),
                Input(type="date", name="date_from",
                      **{"value": vals.get("date_from")} if vals.get("date_from") else {}),
                Span("—"),
                Input(type="date", name="date_to",
                      **{"value": vals.get("date_to")} if vals.get("date_to") else {}),
                cls="filter-group filter-group-dates")
    return Div(P("已恢复上一组筛选：" + _filter_memo_text(vals), cls="meta-note"),
               Div(*groups, dates, cls="filters-bar", id="uiFilters"),
               cls="filters-panel")


def _option(val, text, chosen):
    attrs = {"value": val}
    if val == chosen:
        attrs["selected"] = True
    return Option(text, **attrs)


#: 数据源那一栏的四档。**默认是聚合**——旧页面就是这么定的：单源里 NPC 只有一路，
#: 冷启动把它限定住，总局与另外四路的命中就全漏了。取值域与后端
#: `SEARCH_SOURCES` 一致（`tests/test_server_routes.py` 逐键盯那一份）。
SOURCE_FIELDS = (
    ("aggregated", "多源聚合", "六个源各取本轮条数那么多条，合并后按权威度排。"
     "它没有页码：截断发生在合并之后，翻页拿不到下一批"),
    ("npc", "国家法律法规数据库", "只有法律、行政法规、规章这一层，时效与页码都齐全"),
    ("chinatax", "国家税务总局", "走 search5 全站层，能按文件标签、时效文本、行业与排序收窄"),
    ("fgk", "税务法规库", "一次连扫若干页再按本轮条数截断，没有页码"),
)
DEFAULT_SOURCE = "aggregated"

#: 「时效」这一根轴在两条链路上是**两套值域**（判据住在 `_ui_filters` 的 docstring，
#: 不在界面里）：NPC 与聚合发数字状态码，税务总局与法规库发 search5 的时效文本。
#: 3.64.4 搬这一栏时只留了「现行有效／全部」两档，等于四档与五档都没有入口。
STATUS_CODES = (("1", "已废止"), ("2", "已修改"), ("3", "现行有效"), ("4", "尚未生效"))
AGING_TEXTS = ("全文有效", "已修改", "全文失效", "全文废止", "尚未生效")
STATUS_SCOPE = "只对 NPC 与聚合生效"
#: 默认「不筛」的理由必须当场可解释：search5 这一栏有大量条目没标时效，照 NPC 的
#: 默认「现行有效」收窄会把现行文件一起筛掉（旧页白名单基数 1908 条里 1165 条为空）。
AGING_SCOPE = ("只对税务总局与法规库生效；默认「不筛」，因为库里大量条目这一栏为空"
               "——照「全文有效」收窄会连现行文件一起筛掉")

#: 页码这一维只有两条分支有：聚合按 size×3 截断、法规库一次扫若干页再截断，两路都
#: 没有 pageNum（后端 `PAGELESS_LAYERS` 同一判据）。控件长在没有这一维的路上，就是
#: 告诉读者它管得着——3.64.4 那个「省份下拉对搜索结果没有过滤作用」是同一形状。
PAGEABLE = ("npc", "chinatax")
PAGELESS_WHY = {
    "aggregated": "这一层没有页码：聚合是六源各取「本轮条数」那么多条再合并、按权威度"
                  "排后截断，要一次多看就调大那一栏",
    "fgk": "这一层没有页码：法规库是一次连扫若干页再按「本轮条数」截断，"
           "要一次多看就调大那一栏",
}

#: 首页快捷税种那一行首屏铺几枚，其余收进「展开」。这个数**不是**清单长度：
#: 清单整份由归类词表渲（`api_quick_tax_types` 的 docstring 写明前 18 键正是
#: 现行十八个税种，第 19 键起是横切专题），铺满就把专题挤到看不见，只给 18 枚
#: 又让专题在界面上没有入口。
QUICK_TAX_SHOWN = 18

#: 所有把结果写进 `#uiResults` 的触发件共用同一枚请求槽。选择器必须写**目标元素**，
#: 不能写 `this`：查询框、搜索按钮、税种方块、页码按钮是四批不同元素，`this` 会把
#: 状态记在各自触发件上、互不掐，屏幕上留下的可能还是最早那一轮的结果。
#: `replace` 表示「掐掉在跑的这发，只保留最后一次」——旧页 `beginRound` 的行为，
#: 由 htmx 自己做，不再需要页面里那套 AbortController。
RESULT_SYNC = "#uiResults:replace"
RESULT_TARGET = "#uiResults"


def quick_tax_row(items, shown=QUICK_TAX_SHOWN, expanded=False):
    """一排可点的税种方块。点一下＝把那个词当检索词发出去，**不发 tax_type**。

    旧页 `pickTax` 就是这个动作（把词填进检索框再搜），后端入参面也没有 tax_type
    这一枚——它是 `resolve_tax_type` 归出来的键。方块带 `hx-vals` 覆盖输入框的值，
    同时 `hx-include` 把筛选栏一并带上，所以点方块与手打词走的是同一支路由、同一套
    条件。清单取不到时空态要说出口（旧页原话「税种清单未取到，请刷新重试」）：
    渲一排空容器会让读者以为没这个功能。
    """
    tiles = [t for t in (items or []) if isinstance(t, dict)]
    if not tiles:
        return Div(P("税种清单未取到，请刷新重试", cls="hero-subtitle"),
                   cls="quick-tax", id="uiQuick")
    head = tiles if expanded else tiles[:shown]
    cells = []
    for t in head:
        word = t.get("keyword") or t.get("label") or ""
        cells.append(Button(esc(t.get("label") or word), type="button",
                            **{"hx-post": "/ui/results", "hx-target": RESULT_TARGET,
                               "hx-include": "#uiQuery, #uiFilters",
                               "hx-vals": json.dumps({"keyword": word},
                                                     ensure_ascii=False),
                               "hx-sync": RESULT_SYNC}))
    rest = len(tiles) - len(head)
    if rest > 0:
        cells.append(Button("展开其余 %d 项" % rest, type="button", cls="quick-more",
                            **{"hx-get": "/ui/quick?all=1", "hx-target": "#uiQuick",
                               "hx-swap": "outerHTML"}))
    elif expanded:
        cells.append(Button("收起", type="button", cls="quick-more",
                            **{"hx-get": "/ui/quick", "hx-target": "#uiQuick",
                               "hx-swap": "outerHTML"}))
    return Div(*cells, cls="quick-tax", id="uiQuick")

#: 筛选栏的六枚控件。取值域与后端 `_search_core` 读的键一致，默认值就是旧页面的默认值。
#: 「匹配」那一栏发的是 `exact`（勾选框），不是旧页 DOM 里的 `name="type"`——后端没有
#: 读 `type` 这件事的地方（`tax_type` 是它算出来的键，不是入参），留一枚发不出去的
#: 控件就是装饰品。
FILTER_FIELDS = (
    ("scope", "范围", "", (("title", "标题"),
                           ("fulltext", "全文（按全文分词命中，可能偏题）")), "title"),
    ("status", "时效", STATUS_SCOPE, STATUS_CODES + (("", "全部（含已废止）"),), "3"),
    ("aging", "时效（search5）", AGING_SCOPE,
     tuple((t, t) for t in AGING_TEXTS) + (("", "不筛（含未标注）"),), ""),
    ("sort", "排序", "", (("relevance", "相关度"), ("date", "日期↓")), "relevance"),
    ("source", "数据源", "", tuple((v, label) for v, label, _ in SOURCE_FIELDS),
     DEFAULT_SOURCE),
    ("size", "本轮条数", "一次让每个数据源取回多少条。库内命中比这一栏多时用右边的页码翻页；"
     "聚合与法规库那两路没有页码，要一次多看就调大这一栏",
     (("20", "20 条"), ("50", "50 条"), ("100", "100 条")), "20"),
)


# ── 结果片段 ────────────────────────────────────────────────────────────────

def status_badge(item):
    code = item.get("status_code")
    if code in _STATUS_CODE:
        cls, icon, text = _STATUS_CODE[code]
        return Span(icon + " " + text, cls="status-badge " + cls)
    raw = (item.get("status") or "").strip()
    if not raw or raw.lower() in ("none", "null") or raw.startswith("未知"):
        return Span("时效未标注", cls="status-badge s-unknown")
    for word, cls, icon in _STATUS_TEXT:
        if word in raw:
            return Span(icon + " " + raw, cls="status-badge " + cls)
    return Span(raw, cls="status-badge s-unknown")


def source_label(item):
    src = (item.get("_source") or "").strip()
    info = SOURCES.get(src)
    text = item.get("source_label") or (info["short"] if info else src or "来源未标注")
    return Span(text, cls="source-label " + (info["cls"] if info else "src-anysearch"))


def result_card(item, index=None):
    """一枚结果卡。标题、来源、时效、日期都在卡面上，右边一枚「原文」按钮开弹窗。

    文号与效力等级也照旧页印在卡面上：法规库与 fgk 的条目给的是录入项文本
    （`document_number`／`effect_level`），只显示标题与来源，读者就分不出
    「一份国家税务总局公告」与「一篇转述文章」。条目带来的 `_reliability_note`
    同样要落到一句看得见的提醒，不能只缩成一个角标（见 `tax_evidence._caveats`）。

    `index` 是这一轮里的序号（从 1 起）。旧页把 `#N` 印在标题前、来源小签紧随，
    读者一眼能把「第几条」说给对面的人听；不给序号时（单卡自测）这一枚不出现。
    """
    title = esc(item.get("title"))
    url = safe_href(item.get("url"))
    date = esc(item.get("date") or item.get("publish_date"))
    src = (item.get("_source") or "").strip()
    head = []
    if index:
        head.append(Span("#%d" % index, cls="result-index"))
    head.append(source_label(item))
    head.append(Span(title, cls="title"))
    bits = [status_badge(item)]
    doc_no = esc(item.get("document_number"))
    eff = esc(item.get("effect_level"))
    if doc_no:
        bits.append(Span("文号 " + doc_no, cls="tag tag-time"))
    if eff:
        bits.append(Span(eff, cls="tag tag-source"))
    if date:
        bits.append(Span("%s %s" % (DATE_FIELD.get(src, "日期"), date),
                         cls="tag tag-time"))
    note = esc(item.get("_reliability_note"))
    if note:
        bits.append(Span("⚠️ " + note, cls="rel-note"))
    tail = []
    if url:
        tail.append(A("原页面 ↗", href=url, target="_blank", rel="noopener",
                      cls="rel-note"))
    return Div(
        Div(*head, card_modal_button(item), cls="card-head"),
        Div(*bits, cls="meta"),
        Div(*tail, cls="rel-note") if tail else Span(""),
        cls="result-card",
    )


def card_modal_button(item):
    """开弹窗的按钮。**每一枚条目都有**——这是 m49953 那条缺口的正面判据。"""
    src = (item.get("_source") or "").strip()
    ident = (item.get("id") or "").strip()
    kind = "npc" if (src == "npc" and ident) else "article"
    pairs = [("kind", kind)]
    if kind == "npc":
        pairs.append(("id", ident))
    else:
        pairs.append(("source", src))
        if item.get("url"):
            pairs.append(("url", item.get("url")))
    pairs.append(("title", item.get("title") or ""))
    query = "&".join("%s=%s" % (k, quote(esc(v), safe="")) for k, v in pairs)
    return Button("原文", type="button", cls="tab-btn card-open",
                  **{"hx-get": "/ui/modal?" + query,
                     "hx-target": "#uiModal", "hx-swap": "innerHTML"})


def result_items(result):
    """这一轮交回的条目清单。

    **两个键都得读**：单源那三条分支交回 `results`，聚合层交回 `items`
    （`tax_aggregator.aggregate_search` 的键名与别几路不同，旧页面也是
    `result.results || result.items` 两键都读）。只读 `results`＝数据源默认那一档
    （聚合）整片空态，而且不报错，只显示「没有检索到」——把「取到了但键名不对」
    读成「库里没有」，是最坏的一类错。
    """
    return (result or {}).get("results") or (result or {}).get("items") or []


def result_total(result):
    """这一轮的条数，同样两键。聚合一侧只有 `total_items`。"""
    result = result or {}
    for key in ("total", "total_items"):
        if result.get(key) is not None:
            return result[key]
    return None


def junk_kept(items):
    """按共用词表剔掉垃圾标题的条目，交回（留下的，被剔的）。

    判据不住在界面里——用 `tax_related.is_garbage_result`，与「相关网页」那一路同一
    张词表（3.64.7 把旧页面那份 `_GARBAGE_TITLES` 并了进去）。剔了多少必须说出来：
    不写就有「库内命中 30 条、界面 27 条」这种对不上的数。
    """
    import tax_related

    keep, drop = [], []
    for it in items or []:
        (drop if tax_related.is_garbage_result(it.get("url", "") or "",
                                              it.get("title", "") or "") else keep).append(it)
    return keep, drop


def results_fragment(data):
    """`POST /ui/results` 的片段：结果上方的说明行 + 卡片（或一句空态）。"""
    data = data or {}
    result = data.get("result") or {}
    items = result_items(result)
    kept, dropped = junk_kept(items)
    if not kept:
        return _empty_state(data, result, dropped=len(dropped), had_items=bool(items))
    cards = [result_card(it, index=i + 1) for i, it in enumerate(kept)]
    return Div(_meta_bar(data, result, dropped=len(dropped), counted=len(items)),
               Div(*cards, cls="results-area"),
               Div(*_page_controls(data, result), id="uiResultsEnd"))


def _page_controls(data, result):
    """页码那一行。只在真吃 page 的那两路长出来（判据见 `PAGEABLE`）。

    当前页码与每页条数用**后端回交的那两枚**（`_search_core` 顶层的 `page`/`size`），
    走的是哪一路也用后端回交的 `effective_source`，都不拿表单自己填的值充数——请求里
    的 page 可能在没有这一维的那一路被丢掉，而 sta 专题／境外专题会让实际那一层与
    读者点的那一源不同名（换层时页码的有无跟着实际那一层走）。
    """
    source = str(data.get("effective_source") or data.get("source")
                 or DEFAULT_SOURCE)
    if source not in PAGEABLE:
        why = PAGELESS_WHY.get(source)
        return [Div(esc(why), cls="meta-note")] if why else []
    page = _as_int(data.get("page"), 1)
    size = _as_int(data.get("size"), 20) or 20
    total = _as_int(result_total(result), 0)
    last = max(1, -(-total // size)) if total else None
    out = [Button("‹ 上一页", cls="pg-btn", disabled=page <= 1, type="button",
                  **{"hx-post": "/ui/results", "hx-target": RESULT_TARGET,
                     "hx-include": "#uiQuery, #uiFilters",
                     "hx-vals": '{"page": %d}' % max(1, page - 1),
                     "hx-sync": RESULT_SYNC}),
           Span("第 %d 页%s" % (page, "／共 %d 页" % last if last else ""),
                cls="tag tag-count"),
           Button("下一页 ›", cls="pg-btn", disabled=bool(last and page >= last),
                  type="button",
                  **{"hx-post": "/ui/results", "hx-target": RESULT_TARGET,
                     "hx-include": "#uiQuery, #uiFilters",
                     "hx-vals": '{"page": %d}' % (page + 1),
                     "hx-sync": RESULT_SYNC})]
    return [Div(*out, cls="meta-bar")]


def _as_int(value, default=0):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def meta_rows(data, result):
    """结果上方那几行说明，**每一枚一行**。

    这些句子的共同点是「整句由后端给，界面只照抄」：哪一源真收窄过日期、哪一层
    没有页码、准则不在六源覆盖范围——判据都住在引擎里，界面自己判断必错。三枚
    顶层 note（会计口径／收录范围／境外辖区）原先与 `_routed` 挤在同一行的 `or` 链
    里，同时给出时只剩第一枚，另外两句「不是税收依据」「取回的是境外立法」就消失了。
    """
    data = data or {}
    result = result or {}
    out = []
    for note, icon in ((result.get("_routed"), "🧭"),
                       (data.get("accounting_note"), "📘"),
                       (data.get("legislative_note"), "📗"),
                       (data.get("overseas_note"), "🌐"),
                       (result.get("_page_note"), "📄"),
                       (result.get("_aging_note"), "🧷"),
                       (result.get("_date_note"), "📅"),
                       (result.get("_count_note"), "📋"),
                       (result.get("degraded_note"), "⚠️"),
                       (result.get("_fetch_failed"), "⚠️")):
        if note:
            out.append("%s %s" % (icon, esc(note)))
    win = (result.get("_date_filter") or {}).get("local_window") or {}
    for src, cell in win.items():
        if not cell.get("got"):
            continue          # 这一源本轮没取回条目，列出来只会被读成「筛到 0 条」
        short = (SOURCES.get(src) or {}).get("short") or src
        out.append("📊 日期补筛 · %s：取回 %s 条，区间内 %s 条，区间外剔除 %s 条，"
                   "无日期保留 %s 条"
                   % (short, esc(cell.get("got")), esc(cell.get("in_range")),
                      esc(cell.get("out_of_range")), esc(cell.get("no_date"))))
    return out


def _meta_bar(data, result, dropped=0, counted=0):
    tags = [Span("🎯 " + esc(data.get("intent_label") or "未归类"),
                 cls="tag tag-intent"),
            Span("📂 " + esc(data.get("keyword") or ""), cls="tag tag-source")]
    total = result_total(result)
    if total is None:
        # 3.66.19：两枚计数字都缺（某路交回了结果却没带 total）时，不读成「共 0 条」
        # ——那会把「接口没给数」读成「库里 0 条」，读者据此改词而这一趟其实发出去
        # 过、命中可能不为 0。
        tags.append(Span("📋 命中数没取到（接口没给 total）", cls="tag tag-count"))
    else:
        tags.append(Span("📋 共 %s 条" % esc(total), cls="tag tag-count"))
    if result.get("_from_cache"):
        tags.append(Span("· 这一趟是六小时内的缓存", cls="tag tag-time"))
    if dropped:
        tags.append(Span("已剔除 %d 条无关条目（游戏／破解／下载一类，词表见 "
                         "references/source_defects.md）" % dropped, cls="tag tag-time"))
    # 3.66.57：聚合层按标题字符三元 Jaccard 去重（0.7）会把同题异址的稿子
    # 默默合并掉——「各源取回 X 条、共 Y 条」是聚合层交回的口头数，差值不说
    # 出来，读者会把「对不上数」当成界面在编数。`dedup_dropped` 由聚合层
    # 交回、读数须与 total 同一轮核对，不读成界面词表剔除那一类（那类是
    # junk_kept 的 dropped，下面拼成另一句，两句不可同口径混读）。
    _dd = result.get("dedup_dropped") or 0
    if _dd:
        tags.append(Span("标题近重复合并了 %d 条（阈值 0.7，按字符三元 Jaccard 判）" % _dd,
                         cls="tag tag-time"))
    # 3.66.58：NPC 精确检索加宽档的 total 说明。聚合层把 NPC 那一路的 `_total_note`
    # 收成 `npc_total_note`（tax_aggregator.py），元行照抄那枚原话——两档各报什么
    # 由程序说，不靠读者拿 total 与 source_total 两个数反推哪枚属于哪一档。
    _npc = result.get("npc_total_note") or ""
    if _npc:
        tags.append(Span("NPC 总数口径 " + _npc, cls="tag tag-time"))
    rows = [Div(*tags, cls="meta-bar")]
    for line in meta_rows(data, result):
        rows.append(Div(line, cls="meta-note"))
    if counted and counted != len(result_items(result)):
        rows.append(Div("清单里另有 %d 枚没有标题" % (counted - len(result_items(result))),
                        cls="meta-note"))
    return Div(*rows)


def _empty_state(data, result, dropped=0, had_items=False):
    """空态。成因有五种，越靠近真相越先看（旧页面 renderResults 那段的次序）。

    「第 N 页超出总页数」原先没有这一档：总数与每页条数都是后端交回的，这一件事
    本地就能定，读成「库里没有」就是把翻页翻过了头说成没货。
    """
    keyword = esc(data.get("keyword") or "")
    page = _as_int(data.get("page"), 1)
    size = _as_int(data.get("size"), 20) or 20
    total = _as_int(result_total(result), 0)
    head = []
    if page > 1 and total and page > max(1, -(-total // size)):
        last = max(1, -(-total // size))
        return Div(Div(
            P("第 %d 页超出总页数。" % page, cls="hero-subtitle"),
            P("这一轮共 %s 条、每页 %d 条，最后一页是第 %d 页。退回第 %d 页，"
              "或把「本轮条数」调大一次多取。" % (esc(result_total(result)), size, last, last),
              cls="hero-subtitle"),
            cls="empty-state"), id="uiResultsBody")
    # 空态也要把口径写出来——`degraded_note`、`_routed`、`_fetch_failed`、收录
    # 范围这些整句都是后端给的，Zero 条本身说不出「没取回／筛空了／库里没有」的
    # 区别。原先这条只长在有卡片的分支里，Zero 命中会把全部说明一起吞掉。
    for line in meta_rows(data, result):
        head.append(P(line, cls="meta-note"))
    if result.get("_error") or result.get("_fetch_failed"):
        # 面板那一侧的「读者的输入不对」走 200＋片段（htmx 不交换 4xx），话术
        # 由服务端交回，这里只负责把它显出来，不改一个字。
        # 3.66.19：两枚键**同时**在场时（`tax_http.is_fetch_failure` 契约说取失败
        # 那一侧——`_zero_hit` 短路成 False，`_fetch_failed` 才是失败侧），两枚
        # 原话都要印、`_error`（请求被拒／校验）在前、`_fetch_failed`（取数失败）
        # 在后，读者才看得出两笔账；只有一枚时就只印那一枚。
        _err = result.get("_error") or ""
        _ff = result.get("_fetch_failed") or ""
        if _err:
            head.append(P("⚠️ " + esc(_err), cls="meta-note"))
        if _ff and _ff != _err:
            head.append(P("⚠️ " + esc(_ff), cls="meta-note"))
        # 这一档检索**根本没发出去**（`_error` 只由 `/ui/results` 与
        # `/ui/guide/search` 两条拒发路径写入；真取数失败走 `_fetch_failed`
        # ／`engine_error` 另两枚键）。所以后面那两句「没有检索到」「换更短的
        # 关键词试试」到这里必须闭嘴——把它们印出来等于把「没查」读成「没货」，
        # 读者会照着一个莫须有的空结果去换关键词。
        return Div(Div(*head, cls="empty-state"), id="uiResultsBody")
    # 「维度拼窄了」与「接口没给清单」是两件事，`or` 会把后一个吃掉：旧的
    # 合并读写成只显示筛窄了，读者据此再换词也换不回没给清单那一档。
    # 这两枚与 `_zero_hit` 档同屏——合法零命中（站点明确说没有／筛完确实没有）
    # 时「没有检索到／换更短关键词」是对的必须放行，但说明键必须**先行**印出
    # （在 `head` 里、在空态尾巴之前），读者才分得出「筛窄了」与「库里没有」
    # （3.66.18；原先这两枚键只在有卡片的分支里露，Zero 命中会被吞）。
    for key in ("_filter_note", "_empty_reason"):
        why = result.get(key)
        if why:
            head.append(P(esc(why), cls="meta-note"))
    # `_zero_hit`＝站点明确说没有、或按词筛完确实没有（`tax_http.is_legal_empty`
    # 判据）。这一档与 `_fetch_failed` 相反：检索**发出去了**，答案就是 0 条，
    # 所以「没有检索到／换更短关键词」这两句在此处是**对的**，必须放行；但
    # `_filter_note`／`_empty_reason` 那两枚说明键在零命中档**必须先行印出**，
    # 读者才知道 0 条是「筛窄了」还是「库里没有」，两档不能混（3.66.18）。
    if dropped and had_items:
        head.append(P("取回的 %d 条全被无关标题词表剔掉了——换更具体的关键词，"
                      "或看上面那行剔除说明。" % dropped, cls="meta-note"))
    hints = head + [P("没有检索到「%s」相关的政策。" % keyword, cls="hero-subtitle"),
                    P("换更短的关键词试试；或者切到「聚合」一次问六路数据源。",
                      cls="hero-subtitle")]
    return Div(Div(*hints, cls="empty-state"), id="uiResultsBody")


# ── 弹窗片段 ────────────────────────────────────────────────────────────────


def modal_fragment(kind, ident="", url="", title="", source="", tab="law",
                   province="", question="", ai_text="", ai_error=""):
    """弹窗整张卡：标题行 + 四枚标签 + 正文容器 + 页脚。

    `tab` 选正文那一页：`law` 原文、`interp` 官方解读、`ai` AI 解读、`web` 相关网页。
    每一页都在服务端取数——这是 m49953 那条缺口的正面判据：**所有来源的条目都有
    弹窗**，只是取数入口按源分档（NPC 用条目号，其余用自带的原文地址或标题）。

    `ai_text`／`ai_error` 只在 POST 生成那一档用：生成完仍交回整张卡，标签条不丢。
    """
    server = _service()
    head = Div(Strong(esc(title) or "原文"),
               Span(" · " + esc((SOURCES.get(source) or {}).get("label") or source)
                    if source else "", cls="tag"),
               cls="modal-header")
    tabs = _tab_bar(tab, kind, ident, url, title, source, province)
    if tab == "interp":
        body = interp_fragment(server, title, province, kind, ident, url, source)
    elif tab == "ai":
        body = ai_fragment(server, ident, title, question,
                           text=ai_text, error=ai_error)
    elif tab == "web":
        body = web_fragment(server, title, kind, ident, url, source, province)
    elif kind == "npc" and ident:
        body = _npc_body(server, ident, title)
    else:
        body = _article_body(server, url, title, question)
    foot = Div(Button("关闭", type="button", cls="tab-btn",
                      **{"hx-get": "/ui/blank", "hx-target": "#uiModal",
                         "hx-swap": "innerHTML"}),
               cls="modal-footer")
    # 外圈是 `.modal-overlay`（fixed + 半透明底）：只交 `.modal` 的话它按普通块
    # 排进 `#uiModal` 那个 results-area，落到页面最底下，读者点了「原文」什么也
    # 看不见（3.66.9 实测）。关闭仍走页脚那枚按钮，不靠点遮罩。
    return Div(Div(head, tabs, _modal_pending(),
                   Div(body, cls="modal-body", id=MODAL_BODY_ID), foot,
                   cls="modal", id=MODAL_CARD_ID),
               cls="modal-overlay")


def modal_error_fragment(message):
    """弹窗缺参档：交回一张弹窗外壳 + 一句服务端原话，状态码 200。

    `/ui/modal` 与两枚标签页路由（`/ui/modal/interp|web`）都是 htmx 交换目标（标签条与「原文」按钮的 `hx-get`、省份下拉的 `hx-get`），htmx 默认不交换 4xx，
    缺参这一档若回 JSON 400，弹窗不更新、冻屏。与 3.66.8 主结果面板同口径——原话进片段、
    状态码 200，`/api/*` 一侧照旧。id 用与兄弟页同一枚弹窗卡 id，整张卡被换掉的位置不变。
    """
    return Div(Div(Div(Strong("弹窗打不开"),
                        P(esc(message), cls="meta-note"),
                        cls="modal-body", id=MODAL_BODY_ID),
                    cls="modal", id=MODAL_CARD_ID),
                cls="modal-overlay")
def _npc_body(server, ident, title):
    parts = []
    try:
        detail = server.fetch_detail(ident) or {}
    except Exception as e:  # noqa: BLE001 - 取不到就把它写出来，不抛给页面
        detail = {"_error": server.tax_http.short_reason(e)}
    if detail.get("_error"):
        parts.append(P("获取条目信息失败：%s" % detail["_error"], cls="meta-note"))
    rows = [("标题", detail.get("title") or title), ("时效", detail.get("status")),
            ("公布", detail.get("publish_date")), ("施行", detail.get("effective_date")),
            ("发文机关", detail.get("issuing_authority"))]
    parts.append(Div(*[Div(Span(k, cls="tag"), Span(esc(v)), cls="id-row")
                       for k, v in rows if v], cls="meta"))
    try:
        paragraphs = server._download_and_extract(ident) or []
    except Exception as e:  # noqa: BLE001
        paragraphs = []
        parts.append(P("正文取不到：%s" % server.tax_http.short_reason(e),
                       cls="meta-note"))
    for para in paragraphs:
        parts.append(P(esc(para), cls="body-text"))
    if not paragraphs and not detail.get("_error"):
        parts.append(P("这份文件的正文没取到，可能是版式页或扫描件。", cls="meta-note"))
    return Div(*parts)


def _article_body(server, url, title, question=""):
    parts = []
    direct = safe_href(url)
    if not direct:
        parts.append(P("这个链接不是 http(s) 地址，不打开。", cls="meta-note"))
        return Div(*parts)
    fetched = server.fetch_article_body(direct) or {}
    if fetched.get("ok"):
        if fetched.get("title"):
            parts.append(P(Strong(esc(fetched["title"])), cls="meta"))
        parts.append(P(esc(fetched.get("text")), cls="body-text"))
        if fetched.get("note"):
            parts.append(P(esc(fetched["note"]), cls="meta-note"))
    else:
        parts.append(P("正文没取到：%s" % esc(fetched.get("error") or "原因未知"),
                       cls="meta-note"))
        parts.append(P(A("直接打开原页面 ↗", href=direct, target="_blank",
                         rel="noopener", cls="rel-note")))
    parts.append(P("官方解读与相关网页按标题查：%s" % esc(title), cls="meta-note"))
    return Div(*parts)


def interp_fragment(server, title, province="", kind="npc", ident="", url="",
                    source=""):
    """官方解读那一页：省份下拉 + 结果列表。

    省份只有这一页真起作用（后端按 `{province}.chinatax.gov.cn` 换检索站点），
    所以控件长在这里，不放搜索栏——搜索栏的省份对 `/api/search` 一点作用没有。
    """
    base = "/ui/modal/interp?" + _ident(kind, ident, url, title, source)
    picker = Div(
        Span("按省份查：", cls="tag"),
        Select(*[Option(name, value=sub, selected=(sub == province))
                 for name, sub in PROVINCES],
               name="province",
               **{"hx-get": base, "hx-include": "this",
                  "hx-target": "#" + MODAL_CARD_ID, "hx-swap": "innerHTML"}),
        cls="interp-toolbar")
    rows = [picker]
    if province:
        # 选了哪一省要写出来：不写就是悄悄换站点，读者以为还是全国。
        rows.append(P("省份换到 %s，检索站点改走 %s.chinatax.gov.cn。"
                      % (esc(province), esc(province)), cls="meta-note"))
    try:
        found = server.search_interpretations(title, province=province)
    except Exception as e:  # noqa: BLE001
        return Div(*rows, P("检索失败：%s" % server.tax_http.short_reason(e),
                            cls="interp-empty"))
    items = (found or {}).get("sources") or []
    rows.append(Div(Strong("官方解读"), Span(" · " + esc(title), cls="tag"),
                    cls="interp-toolbar"))
    if not items:
        rows.append(P("这一份暂时没有查到官方解读。", cls="interp-empty"))
    for item in items:
        link = safe_href(item.get("url"))
        head = Div(Span(esc(item.get("date") or ""), cls="tag"),
                   Span(esc(item.get("source_label") or ""), cls="tag"),
                   cls="meta")
        text = (A(esc(item.get("title")), href=link, target="_blank",
                  rel="noopener") if link else Span(esc(item.get("title"))))
        rows.append(Div(head, P(text), cls="interp-card is-official"))
    if (found or {}).get("engine_error"):
        rows.append(P(esc(found["engine_error"]), cls="meta-note"))
    return Div(*rows)


def web_fragment(server, title, kind="npc", ident="", url="", source="",
                 province=""):
    """实务与全网解读那一页：走 `collect_related` 一次带回两路。

    **形状自伤**（3.64.6 首版栽在这里）：这里原先直接调 `server._search_web_broad`
    并按 dict 读 `.get("sources")`，可它的生产返回是 `(items, note)` **元组**
    （`tax_server.py:937` 的注解 `tuple[list, str]` 写着）。测试里那枚桩写成
    `{...}`，于是这一档在测试里永远绿、真页面一开就 `AttributeError`——
    与 `tax_related.collect_related` 的 docstring 记的是同一类错位：**桩形必须
    从被调函数的注解里抄，不能从别的调用方想当然**。
    改走 `collect_related` 一举三得：返回是 dict、两路（税屋＋公众号与全网）
    并发带回、任一路被拦时说明进 `engine_error`，不至于把「被拦」读成「没有」。
    注入点仍交 tax_server 自己那两枚，好让测试的打桩面留在 tax_server 上。
    """
    rows = [Div(Strong("相关网页"), Span(" · " + esc(title), cls="tag"),
                cls="interp-toolbar")]
    try:
        found = server.tax_related.collect_related(
            title,
            practice_fetch=server._search_practice_sources,
            web_fetch=server._search_web_broad) or {}
    except Exception as e:  # noqa: BLE001
        return Div(*rows, P("检索失败：%s" % server.tax_http.short_reason(e),
                            cls="interp-empty"))
    items = found.get("sources") or []
    if not items:
        rows.append(P("这一份暂时没有查到实务解读。", cls="interp-empty"))
    for item in items:
        link = safe_href(item.get("url"))
        head = Div(Span(esc(item.get("date") or ""), cls="tag"),
                   Span(esc(item.get("source_label") or ""), cls="tag"),
                   cls="meta")
        text = (A(esc(item.get("title")), href=link, target="_blank",
                  rel="noopener") if link else Span(esc(item.get("title"))))
        rows.append(Div(head, P(text), cls="interp-card is-practical"))
    if found.get("engine_error"):
        rows.append(P("其中一路的取数说明：" + esc(found["engine_error"]),
                      cls="meta-note"))
    return Div(*rows)


def ai_fragment(server, ident, title, question="", text="", error=""):
    """AI 解读那一页。**先说钱，再给按钮**——这一步花的是使用者自己账号的额度。

    闸门状态只能问服务端（环境变量在服务进程里），所以这一页必须请求一次；
    但生成不能挂在 GET 上：一次误刷新就是一次计费。GET 渲说明与按钮，POST 才生成。
    """
    rows = [Div(Strong("AI 解读"), Span(" · " + esc(title), cls="tag"),
                cls="interp-toolbar")]
    if error:
        rows.append(P(esc(error), cls="interp-empty"))
    if text:
        rows.append(_ai_text(text))
        rows.append(P("AI 生成内容仅供参考，以官方政策文件和主管税务机关解释为准。",
                      cls="meta-note"))
        return Div(*rows, id="aiBody")
    try:
        cmd, why = server.tax_llm.channel()
    except Exception as e:  # noqa: BLE001
        cmd, why = "", server.tax_http.short_reason(e)
    if not cmd:
        rows.append(P(esc(why), cls="interp-empty"))
        rows.append(P("这一页在你点开之前不会花钱：闸门关着，按钮也不会出现。",
                      cls="meta-note"))
        return Div(*rows, id="aiBody")
    rows.append(P("已开启：将调用模型通道（%s）生成解读，费用由该账号承担。"
                  % esc(cmd), cls="meta-note"))
    rows.append(Button("生成解读（会花模型账号的额度）", type="button",
                       cls="tab-btn",
                       **{"hx-post": "/ui/modal/ai?id=" + quote(esc(ident), safe="")
                                       + "&title=" + quote(esc(title), safe="")
                                       + "&question=" + quote(esc(question),
                                                              safe=""),
                          "hx-target": "#" + MODAL_CARD_ID,
                          "hx-swap": "innerHTML"}))
    return Div(*rows, id="aiBody")


def _ai_text(text):
    """旧页面按 `## ` 切段渲：标题一行 + 正文。这里同样，只是换成组件。

    锚必须写在**行首**——旧页那句是 `text.split(/^##\\s+/gm)`。不带行首锚的
    `split("## ")` 会把模型写在行中的 `## `（举例、引用、markdown 表头）当成新段落，
    正文被剁出一行假标题；`###` 也会被 `##` 的判据切开。这一档只有真输出能暴露，
    所以判据落在一枚含行中记号与一枚三级的样例上（见 test_frontend_ui.py）。
    """
    parts = []
    for sec in [s for s in re.split(r"^##\s+", str(text), flags=re.M) if s.strip()]:
        lines = sec.strip().splitlines()
        if not lines:
            continue
        parts.append(Div(Strong(esc(lines[0].strip())), cls="wb-k"))
        rest = "\n".join(lines[1:]).strip()
        if rest:
            parts.append(P(esc(rest), cls="body-text"))
    return Div(*parts) if parts else P(esc(text), cls="body-text")
