# -*- coding: utf-8 -*-
"""`/ui` 的三块面板：智能引导、算式展开、分析工作台（3.64.5）。

与检索面（3.64.4 的 `taxweb/ui.py`）同一条纪律，多一条状态纪律：

* 源码里不写标记／样式／脚本字面，一律用 FastHTML 组件；
* 交互走 HTMX 的声明式属性（`hx-get`／`hx-post`／`hx-target`／`hx-include`），
  所以这一层没有一行脚本；
* **状态不在浏览器里**。旧页面把面板状态存在 `CALC`／`WB`／`guideState` 三个全局
  对象上，切一步就得靠 JS 记住前一步选了什么；这一版每次交互都是一次请求，参数
  随表单回来、片段现渲，服务端不留会话；
* 取数与判据一律复用 `tax_server` 里那批既有路由与话术——面板只负责把表单收成
  payload，数值口径、必填校验、状态码都在引擎与路由那一侧，不在这层重算。

面板的折叠不在片段里做：每块面板装在一个槽位里，✕ 发一次请求把槽位换回空容器——
需要在 CSS 里维护 `.open` 类的切换。
"""
import json
import re
from pathlib import Path

from fasthtml.common import (A, Button, Details, Div, Form, H3, H4,
                             Input, Label, Li, Option, P, Pre, Select, Span,
                             Strong, Summary, Table, Tbody, Td, Th, Thead,
                             Textarea, Tr, Ul, to_xml)

#: 自身源码文本。`tests/test_frontend_ui.py` 的静态判据扫它，与 `ui.MODULE_SOURCE`
#: 同一口径：判据对象是源码文本，不是渲染结果。
MODULE_SOURCE = Path(__file__).read_text(encoding="utf-8")

#: 引导四步的先后。第 4 步不在表里——条件收完就直接执行检索。
NEXT_STEP = {"user_type": "tax_type", "tax_type": "intent", "intent": "conditions"}

#: 第 1 步的四个身份。取值照旧页（`executeGuidedSearch` 的映射表按这几个键取词）。
USER_TYPES = (("enterprise", "🏢", "企业"),
              ("individual", "👤", "个人 / 个体户"),
              ("agent", "📋", "代理记账 / 税务师"),
              ("other", "💬", "其他"))

#: 第 3 步的六种意图，第三列是并入检索词的那一段（空串＝不额外加词）。
INTENTS = (("policy", "政策依据", ""),
           ("preference", "税收优惠", "优惠"),
           ("risk", "风险与合规", "风险 合规"),
           ("filing", "申报缴纳", "申报"),
           ("invoice", "发票问题", "发票"),
           ("calc", "计算与扣除", "标准 扣除"))

#: 第 4 步的企业类型词与身份标签。
ENTERPRISE_TYPES = (("small", "小规模纳税人"), ("general", "一般纳税人"),
                    ("micro", "小微企业"), ("hitech", "高新技术企业"))
WHO = {k: t for k, _i, t in USER_TYPES}

#: 第 4 步的时间与效力范围两维。`latest` 改排序、`2024` 限起始日，与旧页同判据。
TIMEFRAMES = (("", "不限时间"), ("latest", "只看最新"), ("2024", "2024 年以来"))
SCOPES = (("", "不限效力范围"), ("national", "只看现行有效"))

#: 工作台六页，第一枚默认展开。
WB_PANES = (("analysis", "分析主线"), ("cases", "类案"), ("law", "法规"),
            ("paper", "报纸"), ("tools", "检查工具"), ("templates", "输出模板"))

#: 五组检查工具。名字与 SKILL ⑥ 的模块线名逐字一致（编排脚本 `checkup.py` 用的
#: 是同一批词），路由与旧页 `WB_TOOL_ROUTES` 一致。
WB_TOOLS = (("ledger", "账套巡检", "/api/ledger"),
            ("inspection", "稽查模拟问询", "/api/inspection"),
            ("intake", "多合同受理", "/api/intake"),
            ("reconcile", "合同条款与履行对账", "/api/reconcile"),
            ("controls", "内控九要素生成", "/api/controls"))

#: 工具的示例请求体。留着是因为「点了工具但不知道我该填什么」是这一页最常撞的墙；
#: 示例只给最小可跑形状，真值仍要人对着自己的账与合同填。
WB_EXAMPLES = {
    "ledger": {"ledger": {"行": [{"行号": 1, "科目": "管理费用—业务招待费",
                                 "金额": 380000, "税前扣除额": 380000}]},
               "params": {}, "codes": []},
    "inspection": {"answers": {}, "domains": [], "codes": [], "tolerance": 0},
    "controls": {"assumptions": ["缺少书面合同"]},
}

# 值域不是照旧页下拉的视觉抄的，是照引擎校验那句抄的：`tax_cases.build_queries`
# 报「mode 只认 exhaustive / recent」，排序走 `tax_web_search.ORDER_VALUES`（四枚）。
# 抄视觉的那一版给了 title/fulltext/date，读者一选就 400。
CASE_MODES = (("", "穷尽（全要素）"), ("exhaustive", "穷尽（全要素）"),
              ("recent", "最近有没有查过"))
CASE_ORDERS = (("", "相关度"), ("relevance", "相关度"), ("date_desc", "日期↓"),
               ("category", "栏目"), ("date_asc", "日期↑"))

#: 要素与版面号在旧页都是「一栏里塞多个值」：分隔符允许半角/全角逗号、顿号、分号
#: （旧页 `split(/[,，、;；]/)`），空段丢掉。服务端 `api_cases` 要的是 list、
#: `api_paper` 的 `editions` 也是 list（逐项还要 1~8），所以切分只在这一层做。
_SPLIT_RE = re.compile(r"[,，、;；]")


def _split_words(value):
    return [s.strip() for s in _SPLIT_RE.split(str(value or "")) if s.strip()]

#: 分析主线五步与法规页四步：按钮名 → (标题, 引擎路由名)。路由名交给
#: `tax_server` 那边按名字取函数，这层不 import 服务模块，免得两头都有引用。
ANALYSIS_STEPS = (("classify", "① 判型"), ("coverage", "② 覆盖率"),
                  ("plan", "⑤ 计划"), ("gather", "⑤ 取证"),
                  ("answer", "⑥ 成稿底稿"))
LAW_STEPS = (("info", "元信息"), ("text", "正文"),
             ("interp", "官方解读"), ("related", "相关网页"))


def render(node):
    """片段出口统一成字符串（组件对象直接进响应会在渲染上炸）。"""
    return node if isinstance(node, str) else str(to_xml(node))


def esc(text):
    return "" if text is None else str(text)


def _sel(name, options, chosen="", **attrs):
    """一枚下拉。`chosen` 用字符串比，表单回来的都是字符串。"""
    opts = []
    for val, text in options:
        a = {"value": val}
        if str(val) == str(chosen or ""):
            a["selected"] = True
        opts.append(Option(text, **a))
    return Select(*opts, name=name, **attrs)


def _tick(name, label, on):
    """一个勾选框。

    用 `Input(type="checkbox")` 而不是框架那枚 `CheckboxX`：后者会连 label 一起
    包成容器，把 `.wb-check` 这行小字的排版顶开。勾选框放在 Label 里，点文字也能
    勾上——这是 HTML 自带的行为，不写脚本。
    """
    return Label(Input(name=name, type="checkbox", value="1", checked=bool(on)),
                 label, cls="wb-check")


def _btn(label, route, target, method="get", extra=None, primary=False):
    """一枚驱动片段的按钮。目标容器与交换方式都写在属性上，不写在脚本里。

    `primary=True` 给每组的主动作（检索/运行/取数）黑底，其余保持描边——
    参考页同样是「一个黑主钮 + 若干次钮」，读者一眼知道按哪个。
    """
    attrs = {"hx-target": target, "hx-swap": "innerHTML"}
    attrs["hx-get" if method == "get" else "hx-post"] = route
    if extra:
        attrs.update(extra)
    cls = "wb-btn primary" if primary else "wb-btn"
    return Button(label, type="button", cls=cls, **attrs)


#: 占位件的两枚类名。`.wb-loading` 在本仓 CSS 表里；`htmx-indicator` 不在——它由
#: htmx 自己在运行时注入（2.0.7 `includeIndicatorStyles:!0` 实测），样式表里
#: 写它是重复。`tests/test_frontend_ui.py` 的类名对账闸认这两枚是「有风格的」。
PENDING_ID = "wbPending"


def pending_slot(pid=PENDING_ID):
    """取数中的占位一句。

    旧页面每处取数都先写 `loading-spinner` 占位再覆盖；这一版一次点击就是一次
    请求，慢的时候（取证、生成底稿要跑真检索）画面若不动，读者只会以为按钮坏了。
    挂法用声明式属性：面板容器上写 `hx-indicator="#wbPending"`，htmx 在请求期间给
    这枚元素加 `htmx-request`，样式由 htmx 注入的那两条规则负责显形——不写一行脚本。
    占位放在**交换目标之外**：放 `#wbOut` 里面会在第一次结果回来后跟着被换掉，
    下一次点击就没有指示器可指了。
    """
    return Div("正在取数，请稍候……", cls="wb-loading htmx-indicator", id=pid)


# ── 智能引导 ────────────────────────────────────────────────────────────────

def _choice_group(field, items, chosen, state):
    """一组可点方块。点一下发一次请求换整个面板。"""
    cells = []
    for row in items:
        value, icon, text = (row + ("",))[:3] if len(row) == 2 else row
        query = dict(state)
        query.pop("step", None)
        query[field] = value
        query["step"] = _next_step_of(field)
        link = "/ui/guide?" + "&".join("%s=%s" % (k, _q(v)) for k, v in query.items())
        cls = "choice" + (" picked" if str(chosen or "") == str(value) else "")
        parts = ([Span(icon, cls="ci")] if icon else []) + [text]
        cells.append(Div(*parts, cls=cls, **{"hx-get": link,
                                             "hx-target": "#guidePanel",
                                             "hx-swap": "innerHTML"}))
    return Div(*cells, cls="choice-grid")


def _next_step_of(field):
    return NEXT_STEP.get(field, "conditions")


def _q(value):
    from urllib.parse import quote
    return quote(esc(value), safe="")


def guide_fragment(step, state, quick_types=()):
    """四步引导。每一步一屏可点方块；`step` 由请求带回来，服务端不记会话。"""
    state = dict(state or {})
    step = step if step in ("user_type", "tax_type", "intent", "conditions") else "user_type"
    fixed = {k: v for k, v in state.items() if k != "step" and v}
    if step == "user_type":
        head, grid = "你的身份是？", _choice_group("user_type", USER_TYPES,
                                                  state.get("user_type"), fixed)
    elif step == "tax_type":
        who = WHO.get(state.get("user_type") or "", "")
        head = "你想了解哪个税种或专题？" + ("（%s）" % who if who else "")
        items = [((t.get("keyword") or ""), "", (t.get("label") or ""))
                 for t in (quick_types or ())]
        grid = (_choice_group("tax_type", items, state.get("tax_type"), fixed)
                if items else P("税种清单没取到，请刷新重试", cls="wb-err"))
    elif step == "intent":
        head = "你关心哪一类问题？"
        items = [(k, "", t) for k, t, _w in INTENTS]
        grid = _choice_group("intent", items, state.get("intent"), fixed)
    else:
        head = "最后两件事，都可以不选"
        items = list(ENTERPRISE_TYPES)
        grid = Div(
            Div(Label("企业类型", cls="calc-label"),
                _sel("enterprise_type", items, state.get("enterprise_type")),
                cls="wb-row"),
            Div(Label("时间", cls="calc-label"),
                _sel("timeframe", TIMEFRAMES, state.get("timeframe")),
                cls="wb-row"),
            Div(Label("效力范围", cls="calc-label"),
                _sel("scope", SCOPES, state.get("scope")),
                cls="wb-row"),
            Div(Label("再补一句自己的说法", cls="calc-label"),
                Input(name="custom",
                      value=esc(state.get("custom") or ""),
                      placeholder="例如：我们是小型微利企业"),
                cls="wb-row"),
            cls="choice-grid")
    chips = [Span("%s：%s" % (_label_of(k), esc(v)), cls="tag")
             for k, v in state.items() if v and k != "step"]
    run = _btn("按这些条件检索", "/ui/guide/search?" + "&".join(
        "%s=%s" % (k, _q(v)) for k, v in fixed.items()), "#uiResults",
        primary=True)
    tail = run if step == "conditions" else Button(
        "点上面的选项自动进入下一步", type="button", cls="wb-btn", disabled=True)
    n = ("user_type", "tax_type", "intent", "conditions").index(step) + 1
    return Div(
        Div(Div(H3("智能引导"), Span("Step %d/4" % n, cls="step-label"),
                _btn("✕", "/ui/panel/close?slot=guideSlot", "#guideSlot"),
                cls="gp-header"),
            Div(Div(head, cls="step-question"), grid, cls="gp-body"),
            Div(tail, cls="gp-footer"),
            Div(*chips, cls="meta") if chips else "",
            cls="guidance-panel open", id="guidePanel",
            **{"hx-indicator": "#guidePending"}),
        pending_slot("guidePending"))


def _label_of(key):
    for name, label in (("user_type", "身份"), ("tax_type", "税种"),
                        ("intent", "意图"), ("enterprise_type", "企业类型"),
                        ("timeframe", "时间"), ("scope", "范围"),
                        ("custom", "补充")):
        if key == name:
            return label
    return key


def guide_keyword(state):
    """四步选择拼成检索词，与旧页 `executeGuidedSearch` 同一套映射。"""
    state = state or {}
    words = []
    if state.get("tax_type"):
        words.append(esc(state["tax_type"]))
    words.append({k: w for k, _t, w in INTENTS}.get(state.get("intent") or "", ""))
    words.append(dict(ENTERPRISE_TYPES).get(state.get("enterprise_type") or ""))
    if state.get("custom"):
        words.append(esc(state["custom"]))
    words = [w for w in words if w]
    return " ".join(words) or "增值税"


def guide_filters(state):
    """引导的附加筛选：只看最新＝按日期排；2024 年以来＝起始日；现行有效＝时效 3。"""
    state = state or {}
    out = {}
    if state.get("timeframe") == "latest":
        out["sort"] = "date"
    if state.get("timeframe") == "2024":
        out["date_from"] = "2024-01-01"
    if state.get("scope") == "national":
        out["status"] = "3"
    return out


# ── 算式展开 ────────────────────────────────────────────────────────────────

def calc_view(skeletons, note="", picked=0, form=None, result=None):
    """算式面板的一屏：骨架选择、参数区、展开结果。

    `form` 是这一屏的全部已知值——面板不记状态，所以重渲一屏只要把表单原样交回。
    参数形态完全由引擎给的 `inputs_spec` 决定。税率表那一档要排成「一行一档」的
    编辑表，列名只能由引擎给——猜错列名会被当成没填（旧页注释里记过这条）。
    行数存在隐藏域里，「加一档」是一次请求，不是脚本改 DOM。
    """
    form = dict(form or {})
    if not skeletons:
        return Div(
            Div(Div(H3("算式展开"),
                    _btn("✕", "/ui/panel/close?slot=calcSlot", "#calcSlot"),
                    cls="gp-header"),
                Div(P("骨架清单为空，接口未返回任何骨架", cls="calc-note"),
                    cls="gp-body"),
                cls="guidance-panel open", id="calcPanel"))
    # 表单就是这一屏的全部已知值：`n{idx}` 是行数、`r{idx}_{r}_{c}` 是单元格。
    values, rows = form, {}
    picked = max(0, min(int(picked or 0), len(skeletons) - 1))
    sk = skeletons[picked]
    params = sk.get("参数") or []
    blocks = []
    for idx, p in enumerate(params):
        name = p.get("名称") or ""
        pre = values.get("k%d" % idx, "")
        src = values.get("s%d" % idx, "")
        if p.get("形态") == "税率表":
            cols = p.get("列") or []
            count = int(rows.get(str(idx), values.get("n%d" % idx, 1)) or 1)
            body = []
            for r in range(count):
                cells = [Td(Input(name="r%d_%d_c%d" % (idx, r, c),
                                  value=esc(values.get("r%d_%d_c%d" % (idx, r, c), ""))))
                         for c, _cname in enumerate(cols)]
                cells.append(Td(_btn("删", "/ui/calc?picked=%d&drop=%s_%d"
                                     % (picked, idx, r), "#calcPanel")))
                body.append(Tr(*cells))
            blocks.append(Div(
                Label("%s（一行一档；最后一档的第一列留空，表示不封顶）" % name,
                      cls="calc-label"),
                Table(Thead(Tr(*[Th(c) for c in cols], Th(""))), Tbody(*body),
                      cls="calc-table"),
                _btn("加一档", "/ui/calc?picked=%d&add=%s" % (picked, idx),
                     "#calcPanel"),
                Input(name="s%d" % idx, value=esc(src), cls="calc-src",
                      placeholder="这张表的来源（文号或链接）"),
                cls="wb-row"))
        else:
            blocks.append(Div(
                Label(name, cls="calc-label"),
                Input(name="k%d" % idx, value=esc(pre),
                      inputmode="decimal", placeholder="数值"),
                Input(name="s%d" % idx, value=esc(src), cls="calc-src",
                      placeholder="这个数的来源（文号或链接）"),
                cls="wb-row"))
        blocks.append(Input(type="hidden", name="n%d" % idx,
                            value=str(_row_count(idx, values, rows, params))))
    options = [(i, s.get("名称") or "") for i, s in enumerate(skeletons)]
    head = Div(Label("骨架", cls="calc-label"),
               _sel("picked", options, picked,
                    **{"hx-get": "/ui/calc", "hx-target": "#calcPanel",
                       "hx-swap": "innerHTML", "hx-include": "#calcPanel"}),
               cls="step")
    out = Div(*blocks, id="calcParams")
    # 「展开算式」与表单是兄弟，`closest form` 收不到值，点名面板容器才拿得全。
    foot = Div(_btn("展开算式", "/ui/calc", "#calcPanel", method="post",
                    extra={"hx-include": "#calcPanel"}, primary=True), cls="gp-footer")
    return Div(
        Div(Div(H3("算式展开"),
                _btn("✕", "/ui/panel/close?slot=calcSlot", "#calcSlot"),
                cls="gp-header"),
            Form(head, Input(type="hidden", name="form", value="1"), out,
                 Div(esc(sk.get("公式") or ""), cls="calc-formula"),
                 Div(calc_result(result), cls="calc-out") if result else "",
                 Div(esc(note or ""), cls="calc-note"),
                 cls="gp-body", id="calcForm"),
            foot,
            cls="guidance-panel open", id="calcPanel",
            **{"hx-indicator": "#calcPending"}),
        pending_slot("calcPending"))


def _row_count(idx, values, rows, params):
    for key in ("n%d" % idx,):
        if values.get(key):
            return int(values[key])
    return int(rows.get(str(idx), 1) or 1)


def calc_result(r):
    """一条骨架的展开结果：结果键值、逐步骤表、分档明细、缺来源提示、限制句。"""
    if not r:
        return ""
    if r.get("error"):
        parts = [Div(esc(r["error"]), cls="wb-err")]
        # 两条提示各说各的：`需要的参数` 是这一具骨架缺什么，`可选` 是骨架名认不出
        # 时能填哪些——合成一句就会把「缺项」读成「候选」，所以分开渲。
        for key in ("需要的参数", "缺的参数", "可选"):
            if r.get(key):
                parts.append(Div("%s：%s" % (key, esc("、".join(
                    map(str, r[key])))), cls="calc-note"))
        return Div(*parts, cls="calc-out")
    res = r.get("结果") or {}
    parts = [Div(*[Span("%s = " % esc(k), Strong(esc(v)))
                   for k, v in res.items()], cls="co-result")]
    steps = []
    for i, s in enumerate(r.get("步骤") or []):
        steps.append(Tr(Td("%d. %s" % (i + 1, esc(s.get("名称")))),
                        Td(esc(s.get("算式"))), Td(esc(s.get("代入"))),
                        Td(Strong(esc(s.get("结果"))))))
        tiers = s.get("分档") or {}
        if tiers.get("逐档"):
            inner = Table(*[Tr(*[Td("%s %s" % (esc(k), esc(v)))
                                 for k, v in d.items()])
                            for d in tiers["逐档"]], cls="calc-tiers")
            steps.append(Tr(Td(Div("适用第 %s 档，速算式 %s" % (
                esc(tiers.get("适用档")), esc(tiers.get("速算式"))), inner),
                colspan="4")))
    if steps:
        parts.append(Table(Tr(Th("步骤"), Th("算式"), Th("代入"), Th("结果")),
                           *steps, cls="calc-steps"))
    no_src = r.get("无来源参数") or []
    if no_src:
        parts.append(Div("这些参数没填来源：%s。数值要对着检回的文件核，"
                         "页面不替你判断它出自哪份文件。" % esc("、".join(no_src)),
                         cls="calc-warn"))
    if r.get("限制"):
        parts.append(Div(esc(r["限制"]), cls="calc-note"))
    return Div(*parts, cls="calc-out")


def calc_payload(form, skeletons):
    """面板表单 → `POST /api/calc` 的 payload。

    空值不交（缺什么由引擎一次列全），整行全空的税率档丢掉——空行不是「零」，
    是「没这一档」。
    """
    picked = int(str(form.get("picked") or "0").split(",")[0] or 0)
    picked = max(0, min(picked, len(skeletons) - 1))
    sk = skeletons[picked]
    params = {}
    for idx, p in enumerate(sk.get("参数") or []):
        name = p.get("名称") or ""
        src = str(form.get("s%d" % idx) or "").strip()
        if p.get("形态") == "税率表":
            cols = p.get("列") or []
            count = int(str(form.get("n%d" % idx) or "1") or 1)
            table = []
            for r in range(count):
                row = {}
                for c, cname in enumerate(cols):
                    raw = str(form.get("r%d_%d_c%d" % (idx, r, c)) or "").strip()
                    if raw:
                        row[cname] = raw
                if row:
                    table.append(row)
            if table:
                params[name] = {"值": table, "来源": src} if src else table
        else:
            raw = str(form.get("k%d" % idx) or "").strip()
            if raw:
                params[name] = {"值": raw, "来源": src} if src else raw
    return {"骨架": sk.get("名称") or "", "参数": params}


def calc_skeletons(raw):
    """`GET /api/calc` 那份 dict → (骨架清单, 限制句)。

    这一读留在面板层：骨架 dict 的键名（`骨架`／`限制`）是引擎侧的形状，路由那边
    不该认识它——面板换判据时只改这一处。拿不到清单时交回空表，由 `calc_view` 里
    那句「骨架清单为空，接口未返回任何骨架」说话，不在这里编一条新话术。
    """
    if not isinstance(raw, dict):
        return [], ""
    return list(raw.get("骨架") or []), str(raw.get("限制") or "")


def example_body(tool):
    """一枚工具的示例请求体（JSON 文本）。

    示例只给最小可跑形状：`ledger` 给一行招待费，`inspection` 给空答卷（引擎会
    把「哪些检查域没答」列出来，那正是这一页要看的），`controls` 给一条假设。
    没有示例的那两枚（intake／reconcile）交回空白受理表的形状说明，让人知道
    该往 `document` 里放什么——填真值仍是读者的活，页面不替他编账。
    """
    if tool in WB_EXAMPLES:
        return json.dumps(WB_EXAMPLES[tool], ensure_ascii=False, indent=2)
    return json.dumps({"document": {"合同": []}, "ledger": {"行": []}},
                      ensure_ascii=False, indent=2)


# ── 分析工作台 ──────────────────────────────────────────────────────────────

def _tab_buttons(active, state):
    cells = []
    for key, label in WB_PANES:
        link = "/ui/wb?pane=%s" % key + "".join(
            "&%s=%s" % (k, _q(v)) for k, v in state.items() if v)
        cells.append(Button(label, type="button",
                            cls="tab-btn" + (" on" if key == active else ""),
                            **{"hx-get": link, "hx-target": "#wbPanel",
                               "hx-swap": "innerHTML"}))
    return Div(*cells, cls="wb-tabs")


def wb_fragment(pane="analysis", state=None, template_keys=(), result=None,
                template_missing=None):
    """工作台。六页各摆自己的输入面与按钮，输出落在同一个 `#wbOut`。

    `template_keys` 交回的是 `api_analysis_templates` 那批 `{key,title}` 字典而不是
    一串键名——旧页下拉的 label 写的是 `title`，用键名渲出去读者看到的是一排英文
    （`analysis`／`fill_blank`），得自己猜哪一份是「分析六段式」。`template_missing`
    同理：旧页取到清单先看缺档，非空就把那句话写在正文里，不等读者点「看正文」才
    撞见。两者都留默认值，路由没取到清单时面板照常渲。
    """
    state = dict(state or {})
    pane = pane if pane in dict(WB_PANES) else "analysis"
    if pane == "analysis":
        fields = [
            P("① 判型与 ⑤ 计划；⑤ 取证与 ⑥ 成稿底稿会发真实检索，慢的时候"
              "先看每轮条数。", cls="wb-hint"),
            Label("要分析的税务问题", cls="wb-label"),
            Textarea(esc(state.get("question") or ""), name="question", rows="3"),
            Div(Label("题型（② 覆盖率要）", cls="wb-label"),
                Input(name="qtype", value=esc(state.get("qtype") or ""),
                      placeholder="留空按判型结果"),
                # 上限写在字面上：服务端 `max_per_round` 收 1~200，越界直接 400，
                # 读者不知道范围就得撞一次才知道。
                Label("每轮每源条数（1–200）", cls="wb-label"),
                Input(name="max_per_round", value=esc(state.get("max_per_round") or ""),
                      placeholder="默认", inputmode="numeric"),
                # 观测时点：同一道题在 2024 与 2026 的答案不同，引擎按这一日判
                # 「当时生不生效」。留空＝按今天。旧页这枚叫「观测时点（可选）」。
                Label("观测时点（可选）", cls="wb-label"),
                Input(type="date", name="at", value=esc(state.get("at") or "")),
                cls="wb-row"),
            Div(Label("已检回的依据（JSON 数组，留空＝还没检）", cls="wb-label"),
                Textarea(esc(state.get("evidence") or ""), name="evidence", rows="3"),
                # 旧页这一枚按钮吃的是浏览器内存里那批结果。服务端版按检索词现跑一轮，
                # 所以 `keyword` 要一起带过去——只带 evidence 会现跑出空结果。
                Input(name="keyword", value=esc(state.get("keyword") or ""),
                      placeholder="检索词"),
                _btn("带进上一轮依据", "/ui/wb/carry", "#wbOut", method="post",
                     extra={"hx-include": "closest .wb-panel"}, primary=True),
                cls="wb-row"),
            Div(_tick("read_body", "抓正文", state.get("read_body")),
                _tick("check_citations", "核引文", state.get("check_citations")),
                cls="wb-row"),
        ]
        for key, label in ANALYSIS_STEPS:
            fields.append(_btn(label, "/ui/wb/%s" % key, "#wbOut", method="post",
                               extra={"hx-include": "closest .wb-panel"}))
    elif pane == "cases":
        fields = [
            P("按主题发检索式，回候选清单。勾上「含税屋」才加实务那一路。",
              cls="wb-hint"),
            Div(Label("主题", cls="wb-label"),
                Input(name="topic", value=esc(state.get("topic") or ""),
                      placeholder="例如：研发费用加计扣除"),
                Label("条数", cls="wb-label"),
                Input(name="limit", value=esc(state.get("limit") or ""),
                      inputmode="numeric", placeholder="默认"), cls="wb-row"),
            Div(Label("要素（逗号分隔，可空）", cls="wb-label"),
                Input(name="elements", value=esc(state.get("elements") or ""),
                      placeholder="例如：虚构业务、买单配票"),
                Label("翻页轮数", cls="wb-label"),
                Input(name="pages", value=esc(state.get("pages") or ""),
                      inputmode="numeric", placeholder="默认 1"), cls="wb-row"),
            Div(Label("模式", cls="wb-label"), _sel("mode", CASE_MODES, state.get("mode")),
                Label("排序", cls="wb-label"), _sel("order", CASE_ORDERS, state.get("order")),
                _tick("shui5", "含税屋", state.get("shui5")), cls="wb-row"),
            _btn("检索类案", "/ui/wb/cases", "#wbOut", method="post",
                 extra={"hx-include": "closest .wb-panel"}, primary=True),
        ]
    elif pane == "law":
        fields = [
            P("按国家法律法规数据库的条目号取元信息、正文、官方解读与相关网页。",
              cls="wb-hint"),
            Div(Label("条目号", cls="wb-label"),
                Input(name="law_id", value=esc(state.get("law_id") or ""),
                      placeholder="NPC 条目的 bbbs_id"),
                Label("关键词（相关网页用）", cls="wb-label"),
                Input(name="keyword", value=esc(state.get("keyword") or "")),
                cls="wb-row"),
        ]
        for key, label in LAW_STEPS:
            fields.append(_btn(label, "/ui/wb/law-%s" % key, "#wbOut", method="post",
                               extra={"hx-include": "closest .wb-panel"}))
    elif pane == "paper":
        fields = [
            P("中国税务报数字报：一天一版，或按关键词扫近 N 天。两个分支互斥，都填或"
              "都不填会被退回。周四、周六、周日不出报，会回「当天没出报」——那不是没稿子。",
              cls="wb-hint"),
            Div(Label("日期", cls="wb-label"),
                Input(type="date", name="date", value=esc(state.get("date") or "")),
                Label("版面号（1–8）", cls="wb-label"),
                Input(name="edition", value=esc(state.get("edition") or ""),
                      inputmode="numeric", placeholder="默认 6"),
                Label("关键词", cls="wb-label"),
                Input(name="keyword", value=esc(state.get("keyword") or "")),
                cls="wb-row"),
            # 数字报名义 8 版，栏目名逐日漂移：只扫第 6 版会漏掉别版上的税案稿。
            # 所以关键词那一支另给一枚多版面输入（旧页 `wbPaperEditions`）。
            Div(Label("扫哪几个版面（逗号分隔，留空＝只扫上面那个版面号）", cls="wb-label"),
                Input(name="editions", value=esc(state.get("editions") or ""),
                      placeholder="全版面填 1,2,3,4,5,6,7,8"), cls="wb-row"),
            Div(Label("近 N 天", cls="wb-label"),
                Input(name="days", value=esc(state.get("days") or ""),
                      inputmode="numeric", placeholder="默认 7"),
                Label("每版条数", cls="wb-label"),
                Input(name="size", value=esc(state.get("size") or ""),
                      inputmode="numeric", placeholder="默认 20"), cls="wb-row"),
            # 起日止日：`api_paper` 收 date_from/date_to（服务端优先用区间，
            # 给了区间就不看 days）。旧页 `wbPaperFrom`/`wbPaperTo` 有这两栏，
            # 丢了就只能「近 N 天」滚着扫，要固定一段时间窗做不到。
            Div(Label("起日（可空）", cls="wb-label"),
                Input(name="date_from", value=esc(state.get("date_from") or ""),
                      placeholder="2026-11-20"),
                Label("止日（可空）", cls="wb-label"),
                Input(name="date_to", value=esc(state.get("date_to") or ""),
                      placeholder="2026-11-24"),
                P("给了起日止日就不看它（「近 N 天」）；填了具体日期两支都不生效。",
                  cls="calc-note"), cls="wb-row"),
            _btn("取报纸", "/ui/wb/paper", "#wbOut", method="post",
                 extra={"hx-include": "closest .wb-panel"}, primary=True),
        ]
    elif pane == "tools":
        tool = state.get("tool") or "ledger"
        body = state.get("body") or ""
        if state.get("preset") == "example":
            body = example_body(tool)
        elif state.get("preset") == "blank":
            body = json.dumps({"document": state.get("blank_document") or {}},
                              ensure_ascii=False, indent=2)
        fields = [
            P("五组检查工具都只吃一份 JSON 请求体，按请求体直接计算。运行一次的输出可以喂"
              "给下一组：稽查问询的整个输出放进内控生成的 diagnosis——不用手摘，"
              "点下面那枚「问询→内控链跑」就是同一份请求体先跑问询再跑内控。",
              cls="wb-hint"),
            Div(Label("工具", cls="wb-label"),
                _sel("tool", [(k, t) for k, t, _r in WB_TOOLS], tool),
                # 填示例/填空白表都不是「改这只输入框的 value」：htmx 的默认交换
                # 只换容器内容，`hx-swap:value` 这一档在钉死的 2.0.7 里没有实现。
                # 所以两枚按钮都是重渲整块面板——示例是本地常量、空白表由服务端现取，
                # 值跟着 Textarea 一起回片段，一次请求解决。
                _btn("填入示例", "/ui/wb?pane=tools&preset=example&tool=%s" % _q(tool),
                     "#wbPanel"),
                _btn("填空白受理表",
                     "/ui/wb?pane=tools&preset=blank&tool=%s" % _q(tool),
                     "#wbPanel"),
                cls="wb-row"),
            Textarea(esc(body), name="body", rows="12", id="wbToolBody"),
            Div(_btn("运行", "/ui/wb/tool", "#wbOut", method="post",
                     extra={"hx-include": "closest .wb-panel"}, primary=True),
                _btn("问询→内控链跑", "/ui/wb/chain", "#wbOut", method="post",
                     extra={"hx-include": "closest .wb-panel"}),
                cls="wb-row"),
        ]
    else:
        keys = list(template_keys or ())
        pairs = []
        for t in keys:
            if isinstance(t, dict):
                pairs.append((t.get("key") or "", t.get("title") or t.get("key") or ""))
            else:
                pairs.append((t, t))
        fields = [
            P("十一个成稿模板。选一份看正文；模板里的方括号是待填项，不是已填内容。",
              cls="wb-hint"),
            Div(Label("模板", cls="wb-label"),
                _sel("key", pairs, state.get("key") or ""),
                _btn("看正文", "/ui/wb/template", "#wbOut", method="post",
                     extra={"hx-include": "closest .wb-panel"}, primary=True), cls="wb-row"),
        ]
        missing = [str(x) for x in (template_missing or [])]
        if missing:
            # 旧页取到清单先看这一档：缺小节的模板点了「看正文」只会回一句服务端原话，
            # 提前写明比让读者一枚枚试出来省事。
            fields.append(Div("模板文件缺这些小节：%s" % esc("、".join(missing)),
                              cls="wb-err"))
    return Div(
        Div(Div(H3("分析工作台"),
                _btn("✕", "/ui/panel/close?slot=wbSlot", "#wbSlot"),
                cls="gp-header"),
            _tab_buttons(pane, {k: v for k, v in state.items()
                                if k in ("preset", "tool", "key")}),
            Form(*fields, cls="wb-pane on", id="wbPane"),
            # 占位件在 `#wbOut` 之外：写在里面第一次结果回来就跟着被换掉，
            # 下一次点击再没有指示器可指。
            pending_slot(),
            Div(render(result) if result else "", cls="wb-out", id="wbOut"),
            cls="guidance-panel open wb-panel", id="wbPanel",
            **{"hx-indicator": "#" + PENDING_ID}))


def carry_fragment(body):
    """「把这一轮的依据带进来」那一屏：把结果清单填进 evidence 输入框。

    旧页直接从浏览器内存里取 `lastResults` 填框。这里没有那份内存，服务端按带回来
    的条件现跑一轮，所以页面上必须写明**这是现跑的这一轮**——筛选改过、或中间又搜过
    一次，它就不等于读者眼前那一批。四枚字段照旧页（title/url/document_number/
    summary），少一枚引擎就不认那是依据。
    """
    # `_search_core` 交回的是**外层信封**（keyword/page/size/…/result），条目在
    # `result` 那一层——照 `results_fragment` 的取法读，别在最外层找 results。
    body = (body or {}).get("result") or body or {}
    items = body.get("results") or body.get("items") or []
    if not items:
        # 3.66.114：空档不要把「筛到 0 条」读成「没搜」。这一档有三种成因，判定
        # 与主结果面板 `ui.py:_empty_state` 同一口径（3.66.9/3.66.10）：
        #   ①`_error`／`_fetch_failed` —— 请求被拒或取数失败，条目一条都没有；
        #   ②`_zero_hit` 或 `_filter_note`／`_empty_reason` —— 取到了、答案是 0 条；
        #   ③都没有 —— 这一轮确实没带进依据。
        # 三档话术各写各的：把 ① 说成「先在页首搜一轮」会让读者反复重搜，
        # 把 ② 说成「没搜」会让读者以为检索根本没发出去。
        _failed = body.get("_error") or body.get("_fetch_failed") or ""
        _legal = (not _failed) and (
            body.get("_zero_hit") or body.get("_filter_note")
            or body.get("_empty_reason") or "")
        why = _failed or (_legal if isinstance(_legal, str) else "")
        if _failed:
            head = "这一轮没取回来"
            hint = "服务端原话：%s。这不是「库里没有」，是这一趟取数失败——" \
                   "换一路源或稍后再试。" % esc(why)
        elif _legal:
            head = "这一轮取到了，但按当前条件命中 0 条"
            hint = "%s。检索发出去了、库里这一批就是 0 条——放宽一维或换个说法再试，" \
                   "把依据清单直接粘进下面的文本框也行。" % esc(why)
        else:
            head = "这一轮没带进依据"
            hint = "先在页首搜一轮，或直接把依据清单粘进下面的文本框。"
        return Div(
            H4(head),
            P(hint, cls="wb-k"),
            cls="wb-pane on")
    rows = [{"title": x.get("title"), "url": x.get("url"),
             "document_number": x.get("document_number"),
             "summary": x.get("snippet") or x.get("summary")} for x in items]
    return Div(
        H4("已按当前条件现跑一轮，带进 %d 条" % len(rows)),
        P("这是**现跑的这一轮**，不是浏览器里记着的上一屏——面板不记状态。"
          "筛选与检索词就是表单里这几枚，要换一批就改了再点一次。", cls="wb-hint"),
        Label("已检回的依据（JSON 数组）", cls="wb-label"),
        Textarea(json.dumps(rows, ensure_ascii=False, indent=2),
                 name="evidence", rows="12"),
        cls="wb-pane on")


def chain_fragment(first, second):
    """问询→内控链式跑一屏：两段输出并排，中间写明塞进去的是什么。

    旧页那句提示留着（「引擎从「问询」的「证据缺口」里提缺口，不用手工摘」）——
    它是这条链的口径：这里塞的是**整个输出**，不是摘出来的缺口清单，摘与不摘由
    `tax_control.intake` 决定。问询那一段报错时不再跑内控，原话交回。
    """
    if not isinstance(first, dict) or first.get("error"):
        return wb_result_fragment("inspection", first or {})
    if not second:
        return wb_result_fragment("inspection", first)
    return Div(
        H4("① 稽查模拟问询"),
        P("整个输出已原样放进内控生成的 diagnosis——引擎从「问询」的「证据缺口」里提"
          "缺口，不用手工摘。", cls="wb-hint"),
        Div(_tool_summary("inspection", first), cls="wb-k"),
        H4("② 内控九要素生成"),
        Div(_tool_summary("controls", second), cls="wb-k"),
        Details(Summary("两段原始 JSON"),
                Pre(_pretty({"inspection": first, "controls": second})),
                cls="wb-details"),
        cls="wb-pane on")


def wb_result_fragment(kind, r):
    """把一次运行的结构渲成一屏。判据与话术都取引擎回的东西，不在这层重算。"""
    if not isinstance(r, dict):
        return Div(P(esc(r), cls="wb-err"))
    if r.get("error"):
        parts = [Div(esc(r["error"]), cls="wb-err")]
        for key in ("可选", "需要的参数", "缺的参数"):
            if r.get(key):
                parts.append(Div("%s：%s" % (key, esc("、".join(map(str, r[key])))),
                                 cls="calc-note"))
        return Div(*parts)
    # 3.66.112：引擎产的「收窄到 0 条」「精确加宽」「页码没生效」「库内共 N 条」
    # 四枚成因句照抄进面板，不在这层自己判读者填了什么——判据在引擎，面板只照抄。
    # 四枚键：_filter_note（收窄到 0 条成因）、_aging_note（时效生效回执）、
    # npc_total_note（NPC 精确加宽说明）、_page_note（页码没生效说明）、_count_note
    # （库内共 N 条）。与主结果面板 results_fragment 的 meta 行同型；若引擎没给
    # （键不在），这句就不印。
    _notes = []
    for _nkey in ("_filter_note", "_aging_note", "npc_total_note",
                  "_page_note", "_count_note"):
        if r.get(_nkey):
            _notes.append(P("⚠️ " + esc(r[_nkey]), cls="wb-hint"))
    if _notes:
        return Div(*[Div(*_notes, cls="wb-notes")] + [
            _wb_result_body(kind, r)])
    return _wb_result_body(kind, r)


def _wb_result_body(kind, r):
    """wb_result_fragment 的正文分支（3.66.112 拆出，让成因句与正文同屏不重复）。"""
    if kind == "classify":
        t = r.get("type") or {}
        parts = [H4("① 判型"),
                 Div(Strong(esc(t.get("label") or t.get("type") or "未判出")),
                     Span("  %s · 把握 %s" % (esc(t.get("type") or ""),
                                              esc("—" if t.get("confidence") is None
                                                  else t.get("confidence"))),
                          cls="wb-k"))]
        if t.get("reason"):
            parts.append(Div(esc(t["reason"]), cls="wb-k"))
        if r.get("must_answer"):
            parts += [H4("结论应包含"), Div(esc(r["must_answer"]), cls="wb-k")]
        if r.get("sources"):
            parts += [H4("这类题要取哪类依据"), Ul(*[Li(esc(s)) for s in r["sources"]])]
        if r.get("unanswered"):
            parts += [H4("题面没交代的前提"),
                      Ul(*[Li("%s：%s" % (esc(x.get("name")), esc(x.get("why")))
                            if isinstance(x, dict) else esc(x))
                           for x in r["unanswered"]])]
        if r.get("probes"):
            parts += [H4("建议先问"),
                      Ul(*[Li(esc(p.get("probe") or ""),
                              Div(esc(p.get("why") or ""), cls="wb-k"))
                           for p in r["probes"]])]
        if r.get("rule_note"):
            parts.append(Div(esc(r["rule_note"]), cls="wb-k"))
        if r.get("accounting_gap"):
            parts += [H4("会计口径缺口"), Ul(*[Li(esc(x)) for x in r["accounting_gap"]])]
        if r.get("legislative_stage"):
            parts.append(Div("立法阶段：" + esc(r["legislative_stage"]), cls="wb-k"))
        parts.append(Div("下一步：点「② 覆盖率」按这个题型判依据缺哪几项。", cls="wb-k"))
        return Div(*parts)
    if kind == "coverage":
        c = r.get("计数") or r.get("counts") or {}
        pct = r.get("覆盖率")
        pct = int(round(float(pct) * 100)) if isinstance(pct, (int, float)) else \
            r.get("覆盖") or ""
        parts = [H4("② 依据覆盖率 %s" % esc(pct))]
        if r.get("分母说明"):
            parts.append(Div(esc(r["分母说明"]), cls="wb-k"))
        parts.append(Div(*[Span("%s %s" % (k, esc(c.get(k))), cls="tag")
                           for k in ("已满足", "待核", "缺", "不适用") if k in c],
                         cls="meta"))
        items = [x for x in (r.get("分项") or r.get("items") or [])
                 if isinstance(x, dict) and x.get("状态") != "不适用"]
        if items:
            parts.append(Table(Tr(Th("项"), Th("状态"), Th("判据")),
                               *[Tr(Td(esc(x.get("项"))), Td(esc(x.get("状态"))),
                                    Td(esc(x.get("判据")))) for x in items]))
        for key, label in (("待办", "待办"), ("补问", "要先问清"), ("边界", "边界")):
            if r.get(key):
                v = r[key]
                parts.append(H4(label))
                parts.append(Ul(*[Li(esc(x)) for x in v]) if isinstance(v, list)
                             else Div(esc(v), cls="wb-k"))
        return Div(*parts)
    if kind == "plan":
        t = r.get("type") or {}
        parts = [H4("⑤ 分析计划"),
                 Div(Strong(esc(t.get("label") or t.get("type") or "")),
                     Span(" " + esc(t.get("type") or ""), cls="wb-k"))]
        if r.get("must_answer"):
            parts.append(Div("结论应包含：" + esc(r["must_answer"]), cls="wb-k"))
        rounds = r.get("rounds") or []
        if rounds:
            parts.append(H4("检索轮次"))
            for x in rounds:
                parts.append(Div(Strong("第 %s 轮" % esc(x.get("round"))),
                                 " " + esc(x.get("goal") or "")))
                parts.append(Div("源：" + esc(" / ".join(x.get("sources") or [])),
                                 cls="wb-k"))
                if x.get("call"):
                    parts.append(Details(Summary("本轮请求"), Pre(_pretty(x["call"])), cls="wb-details"))
        for key, label in (("unanswered", "题面没交代"), ("probes", "建议先问")):
            if r.get(key):
                parts.append(H4(label))
                parts.append(Ul(*[Li(esc(p.get("probe") or "") if isinstance(p, dict)
                                     else esc(p)) for p in r[key]]))
        if r.get("overseas_note"):
            parts.append(Div(esc(r["overseas_note"]), cls="wb-k"))
        return Div(*parts)
    if kind == "gather":
        ev = r.get("evidence") or []
        parts = [H4("⑤ 取证：%d 条材料" % len(ev)),
                 Div("完成 %s 轮；判型：%s" % (esc(len(r.get("rounds_done") or [])),
                                            esc((r.get("type") or {}).get("label") or "")),
                     cls="wb-k")]
        if r.get("errors"):
            parts.append(Div("部分源失败：%s。这一批条数不能读成「库里只有这些」。"
                             % esc("；".join(map(str, r["errors"]))), cls="wb-err"))
        if ev:
            parts.append(_evidence_table(ev))
        cit = r.get("citation_check") or {}
        if cit.get("checked") is not None:
            parts.append(Div("引文核对：查了 %s 个文号%s" % (
                esc(cit["checked"]),
                "；略过 %s 个" % esc(cit["skipped"]) if cit.get("skipped") else ""),
                cls="wb-k"))
        return Div(*parts)
    if kind == "answer":
        p = r.get("primary") or {}
        parts = [H4("⑥ 成稿底稿"),
                 Div(Strong("判型："),
                     esc((r.get("type") or {}).get("label") or "")),
                 H4("主依据"),
                 Div(esc(p.get("title") or "（引擎没给出主依据）"))]
        cnt = r.get("counts") or {}
        if cnt:
            parts.append(Div(*[Span("%s %s" % (k, esc(v)), cls="tag")
                               for k, v in cnt.items()], cls="meta"))
        for key, label in (("others", "其余法定依据"), ("practice", "实务口径"),
                           ("pending", "待核线索")):
            rows = r.get(key) or []
            if rows:
                parts += [H4(label), Ul(*[Li(_row_title(x)) for x in rows])]
        return Div(*parts)
    if kind == "cases":
        # 读键照引擎：`tax_cases.collect` 交回的是 `candidates`（中文键的行），
        # 不是 `cases`。原先写 `r.get("cases")` 时这一路永远走空态——面板看着跑通，
        # 实际一条没渲。
        rows = r.get("candidates") or []
        parts = [H4("类案候选：%d 条（本轮检索 %s 轮）" % (
            len(rows), esc(str(r.get("rounds") or r.get("candidate_count") or ""))))]
        if not rows:
            parts.append(P(
                "没有候选不等于没有这类案件：这一轮是按主题词与要素拼出的检索式取的，"
                "一轮没取回只说明这些检索式没命中。先核下面列出的取数失败与检索轮次，"
                "再换更短的主题或放宽翻页轮数重取——别把「没查到」读成「没有这类案」。",
                cls="wb-k"))
        for x in rows:
            bits = [Strong(esc(x.get("标题")))]
            meta = " ｜ ".join(esc(v) for v in
                               (x.get("日期"), x.get("机关"), x.get("子类型"),
                                x.get("来源等级"), x.get("核验状态")) if v)
            if meta:
                bits.append(Div(meta, cls="wb-k"))
            hits = x.get("要素命中") or []
            if hits:
                bits.append(Div("要素命中：" + esc("、".join(hits)), cls="wb-k"))
            link = str(x.get("链接") or "")
            if link.startswith("http"):
                bits.append(A("原文 ↗", href=link, target="_blank", rel="noopener"))
            parts.append(Div(*bits, cls="interp-card is-official"))
        fails = r.get("fetch_failures") or []
        if fails:
            parts.append(H4("取数失败 %d 轮（失败与判空是两件事）" % len(fails)))
            parts.append(Ul(*[Li("%s：%s" % (esc(str(f.get("word") or "")),
                                            esc(str(f.get("error") or ""))))
                              for f in fails]))
        if r.get("note"):
            parts.append(Div(esc(r["note"]), cls="calc-note"))
        # 检索轮次：旧页有这一节。候选为空时它尤其要紧——读者要能看出「发了几条
        # 检索式、每条查什么」，才分得清「检索式写窄了」和「这批库没有」。
        # 行键照 `tax_cases.render()`：round / word / why。
        rq = r.get("round_queries") or []
        if rq:
            parts.append(H4("检索轮次（%d 条）" % len(rq)))
            parts.append(Ul(*[
                Li("第 %s 轮 %s —— %s" % (esc(str(q.get("round") or "")),
                                          esc(str(q.get("word") or "")),
                                          esc(str(q.get("why") or ""))))
                for q in rq]))
        return Div(*parts)
    if kind == "paper":
        # `api_paper` 两支互斥：日期支交 `articles`、关键词支交 `results`，行键是
        # 英文 title/url（与类案的中文键不同一套，两支不能共用一处读取）。
        rows = r.get("articles") or r.get("results") or []
        parts = [H4("数字报：%d 条" % len(rows))]
        if not rows:
            parts.append(P("这一天/这一轮没取到稿件。周四、周六、周日不出报——那回的是"
                           "「当天没出报」；若是关键词扫几天仍为空，试更短的关键词或放宽天数。",
                           cls="wb-k"))
        for x in rows:
            parts.append(_link_card(x))
        if r.get("note"):
            parts.append(Div(esc(r["note"]), cls="calc-note"))
        return Div(*parts)
    if kind == "tool":
        tool = r.get("_tool") or ""
        label = dict((k, t) for k, t, _x in WB_TOOLS).get(tool, tool or "工具")
        return Div(H4(label), Div(_tool_summary(tool, r), cls="wb-k"),
                   Details(Summary("原始 JSON"), Pre(_pretty(r)), cls="wb-details"))
    if kind == "template":
        if isinstance(r, str):
            return Div(H4("模板正文"), Details(Summary("模板正文"), Pre(r), cls="wb-details"))
        items = r.get("templates") or []
        parts = [H4("输出模板：%s 份" % esc(r.get("count") or len(items)))]
        if r.get("missing"):
            parts.append(Div("这几份的标题对不上：%s" % esc("、".join(map(str, r["missing"]))),
                             cls="wb-err"))
        parts.append(Ul(*[Li(Strong(esc(t.get("key"))), " " + esc(t.get("title")))
                          for t in items]))
        return Div(*parts)
    if kind in ("law-info", "law-text", "law-interp", "law-related"):
        if kind == "law-text":
            # api_text 交的 sections 元素是 {type, text, chapter}：type 是那三枚
            # 正则分出来的 heading/article/chapter 三类。按 type 给类名，别再造
            # 一层「标题＋条目表」——那形状在这儿一个字段都取不到。
            paras = r.get("sections") or []
            parts = [H4("正文：%s 段（其中条 %s 条）"
                        % (r.get("total_paragraphs", len(paras)),
                           r.get("article_count", 0)))]
            kinds = {"chapter": "law-chapter", "article": "law-article",
                     "heading": "law-heading"}
            for x in paras[:400]:
                if isinstance(x, dict):
                    parts.append(Div(esc(x.get("text") or ""),
                                     cls=kinds.get(x.get("type"), "body-text")))
                else:
                    parts.append(P(esc(x), cls="body-text"))
            if not paras:
                parts.append(P("这份文件的正文没取到，可能是版式页或扫描件。", cls="wb-k"))
            return Div(*parts)
        return Div(H4("结果"), Details(Summary("原始 JSON"), Pre(_pretty(r)), cls="wb-details"))
    return Div(H4("结果"), Details(Summary("原始 JSON"), Pre(_pretty(r)), cls="wb-details"))


def _row_title(x):
    return esc(x.get("title") if isinstance(x, dict) else x)


def _link_card(x):
    link = x.get("url") if str(x.get("url") or "").startswith("http") else None
    bits = [Strong(esc(x.get("title")))]
    meta = " ".join(esc(v) for v in (x.get("date"), x.get("source_label")) if v)
    if meta:
        bits.append(Div(meta, cls="wb-k"))
    if link:
        bits.append(A("原页面 ↗", href=link, target="_blank", rel="noopener"))
    return Div(*bits, cls="interp-card is-official")


def _evidence_table(ev):
    return Table(Tr(Th("标题"), Th("来源"), Th("日期"), Th("定级")),
                 *[Tr(Td(esc(e.get("title"))), Td(esc(e.get("source_label"))),
                      Td(esc(e.get("date"))),
                      Td(esc(e.get("grade") or e.get("等级")))) for e in ev])


def _tool_summary(tool, r):
    if tool == "ledger":
        return "风险条目 %s 条；判不动 %s 条。" % (
            esc(len(r.get("命中") or r.get("条目") or [])),
            esc(len(r.get("判不动") or [])))
    if tool == "inspection":
        return "问询单元 %s 个；证据缺口 %s 条。" % (
            esc(len(r.get("单元") or r.get("问答") or [])),
            esc(len(r.get("缺口") or [])))
    if tool == "intake":
        return "合同 %s 份。" % esc(len((r.get("document") or {}).get("合同") or []))
    if tool == "reconcile":
        return "差异 %s 条；证据缺口 %s 条。" % (
            esc(len(r.get("差异") or [])), esc(len(r.get("缺口") or [])))
    if tool == "controls":
        return "九要素已生成 %s 段。" % esc(len(r.get("制度") or r.get("要素") or []))
    return ""


def _pretty(obj):
    try:
        return json.dumps(obj, ensure_ascii=False, indent=2)[:20000]
    except (TypeError, ValueError):
        return str(obj)[:20000]


def wb_payload(step, form, extra=None):
    """表单 → 各步请求体。只搬运，不补判据：缺什么由路由那一侧报什么。"""
    form = dict(form or {})
    if step == "coverage":
        raw = str(form.get("evidence") or "").strip()
        data = {"qtype": str(form.get("qtype") or "").strip()}
        if raw:
            try:
                data["evidence"] = json.loads(raw)
            except ValueError:
                data["evidence"] = None
        elif "evidence" not in form:
            data["evidence"] = None
        return data
    if step == "cases":
        out = {"topic": str(form.get("topic") or "")}
        els = _split_words(form.get("elements"))
        if els:
            out["elements"] = els
        for k in ("mode", "order"):
            if form.get(k):
                out[k] = form[k]
        for k in ("pages", "limit"):
            if str(form.get(k) or "").strip():
                out[k] = str(form[k]).strip()
        out["shui5"] = form.get("shui5") in ("1", "on", "true")
        return out
    if step == "paper":
        out = {}
        for k in ("date", "keyword", "days", "size", "edition"):
            if str(form.get(k) or "").strip():
                out[k] = str(form[k]).strip()
        eds = _split_words(form.get("editions"))
        if eds:
            out["editions"] = eds
        # 填了具体日期走「一天一版」那一支，服务端不看区间（`api_paper` 里 date 分支
        # 直接 fetch_edition）；这时把起日止日一起发出去只会让人以为区间生效了。
        # 所以两支互斥，按 date 判。
        if not out.get("date"):
            for k in ("date_from", "date_to"):
                if str(form.get(k) or "").strip():
                    out[k] = str(form[k]).strip()
        return out
    if step == "tool":
        raw = str(form.get("body") or "").strip()
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            return {"__bad__": raw}
    if step in ("law-interp", "law-related"):
        return {"keyword": str(form.get("keyword") or "")}
    out = {}
    for k in ("question", "qtype"):
        if form.get(k):
            out[k] = str(form[k])
    if step in ("gather", "answer"):
        out["read_body"] = form.get("read_body") in ("1", "on", "true")
        out["check_citations"] = form.get("check_citations") in ("1", "on", "true")
        if str(form.get("max_per_round") or "").strip():
            out["max_per_round"] = str(form["max_per_round"]).strip()
        # 观测时点：同一道题在 2024 与 2026 的答案不同，引擎按这一日判
        # 「当时生不生效」。留空＝按今天。空串不能发——`check_iso_date("")`
        # 会把「空串」当坏值 400，旧页 `if(at)payload.at=at` 只在有值时带。
        if str(form.get("at") or "").strip():
            out["at"] = str(form["at"]).strip()
    if extra:
        out.update(extra)
    return out


#: 表单里不该被当业务字段带过去的键。
FORM_NOISE = {"form", "picked", "add", "drop", "preset", "_"}


def clean_state(form):
    return {k: v for k, v in (form or {}).items() if k not in FORM_NOISE and v}


__all__ = ["MODULE_SOURCE", "render", "guide_fragment", "guide_keyword",
           "guide_filters", "calc_view", "calc_result", "calc_payload",
           "calc_skeletons", "example_body",
           "wb_fragment", "wb_result_fragment", "wb_payload", "clean_state",
           "ANALYSIS_STEPS", "LAW_STEPS", "WB_TOOLS", "WB_PANES", "WB_EXAMPLES"]
