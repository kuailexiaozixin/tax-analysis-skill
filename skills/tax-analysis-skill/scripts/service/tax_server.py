#!/usr/bin/env python3
"""HTTP API server for tax-analysis-skill frontend。

3.64.0 起这一层是原生 FastAPI：路由用 `@app.get`/`@app.post` 登记，正文 helper 是
`as_json`，`request` 由 scripts/taxweb/webapi.py 按请求隔离地供（3.63.0–3.63.8
期间供它的那层旧替身已随用户令 m48861 整体删除，退役前后的判据差异记在
references/compatibility.md，来历记在 references/source_defects.md）。
判据与返回体形状都在这份文件里，没搬走——`return as_json({...}), 400` 那种
「正文＋状态码」的写法由 webapi._TupleRoute 拆成真状态码，见该文件 docstring。
"""
import os
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote

SCRIPT_DIR = Path(__file__).resolve().parent
import sys as _bsys, os as _bos
_bHERE = _bos.path.dirname(_bos.path.abspath(__file__))
_bSCRIPTS = _bos.path.dirname(_bHERE)
for _brel in ("", "/core", "/engines", "/service"):
    _bd = _bSCRIPTS + _brel
    if _bos.path.isdir(_bd) and _bd not in _bsys.path:
        _bsys.path.insert(0, _bd)

import tax_srcpath as _shared_path
_shared_path.install()
from tax_search import (search_tax, detect_intent, resolve_tax_type,
                        check_iso_date, TAX_TYPE_KEYWORDS)
from tax_analyze import accounting_gap, accounting_note
from tax_analyze import legislative_stage, legislative_note
from tax_detail import fetch_detail, download_bytes, SXX_MAP, _parse_docx_from_bytes
from tax_web_search import search_chinatax, build_filters
from tax_fgk import search_fgk
from tax_sogou import sogou_round, sogou_search
from tax_shui5 import search_shui5
import tax_related
from tax_aggregator import aggregate_search, DEFAULT_SOURCES
import tax_analyze
import tax_answer
import tax_calc
import tax_cases
import tax_ctax
import tax_control
import tax_coverage
import tax_http
import tax_inspect
import tax_intake
import tax_ledger
import tax_llm
import tax_paper
import tax_fgk
import tax_shui5
import tax_wechat
from taxweb.webapi import Web, request, as_json, json_body
import urllib3
urllib3.disable_warnings()

app = Web(title="tax-analysis-skill")

# 监听地址。默认只绑本机回环：这个服务会拿本机 IP 去抓 NPC / 总局 / 搜狗 /
# 税屋，暴露到局域网等于把本机配额借给别人用。
#   本机自用   默认 127.0.0.1
#   局域网共享 TAX_BIND=0.0.0.0
#   容器里跑   必须 TAX_BIND=0.0.0.0——`-p` 端口映射靠 DNAT 把包投给容器自己
#              的 IP，只监听回环时没有任何 socket 收得到（实测 WinError 10061）。
#              此时把暴露面收在宿主机侧： docker run -p 127.0.0.1:5080:5080
BIND_HOST = os.getenv("TAX_BIND", "127.0.0.1").strip() or "127.0.0.1"
PORT = int(os.getenv("TAX_PORT", "5080"))

# 界面「数据源」那一栏的取值域，也就是 /api/search 认的四条分支。请求体里显式给了
# 这四个之外的值（包括空串）一律 400 并列出取值域：以前这样的值会落进 else 分支，
# 按 NPC 查完回 200，调用方以为按自己点的那一源查过了（实测 source=ctax 与
# source=aggregate 都回 200、走的是 search_tax）。不给 source 才是默认 NPC。
SEARCH_SOURCES = ("npc", "chinatax", "fgk", "aggregated")

# 界面「本轮条数」那一栏的取值域。上界不是随口定的：tax_search.search_tax 往下发的是
# min(size, 100)，比它大的值会被 NPC 自己截成 100，界面上写的条数与实际取回的条数
# 就成了两个数。这里宁可在闸门上就把上界说明白。
SIZE_DEFAULT = 20
SIZE_MAX = 100

# 没有页码维度的那两路：聚合是六源各取 size 条再合并截断，法规库是一次连扫若干页
# 按 size 截断（tax_fgk.search_fgk 只有 max_pages，没有 pageNum）。这两路上的页码
# 控件必须说清没生效，不能静默停在第一轮取回的那批条目上。
PAGELESS_LAYERS = ("aggregated", "fgk")


def _int_param(data: dict, name: str, default: int, lo: int, hi: int = None) -> int:
    """把请求体里的数值控件读成一个整数，坏值在这一层就报出去。

    size 与 page 直接进上游请求体的 pageSize 与 pageNum。改动前这两枚是 `min(data.get
    ("size", 20), 50)` 这样吃的：发成字符串时比较运算抛 TypeError，回的是 HTML 的
    500 页面，调用方看不出是自己多带了一个字段；发 0 时上游照样回 200 且清单为空，
    界面把它读成"库里没有"。与 source／aging／日期那三道闸同一口径。
    """
    raw = data.get(name)
    if raw is None:
        return default
    if isinstance(raw, bool):
        raise ValueError(f"{name} 要的是整数，收到的是 {raw!r}")
    if isinstance(raw, str):
        raw = raw.strip()
        if not re.fullmatch(r"\d+", raw):
            raise ValueError(f"{name} 要的是整数，收到的是 {raw!r}")
        value = int(raw)
    elif isinstance(raw, int):
        value = raw
    elif isinstance(raw, float):
        if not raw.is_integer():
            raise ValueError(f"{name} 要的是整数，收到的是 {raw!r}")
        value = int(raw)
    else:
        raise ValueError(f"{name} 要的是整数，收到的是 {type(raw).__name__}")
    domain = f"{lo}~{hi}" if hi is not None else f"不小于 {lo}"
    if value < lo or (hi is not None and value > hi):
        raise ValueError(f"{name} 只认 {domain} 的整数，收到的是 {raw!r}")
    return value


def _json_body() -> dict:
    """读请求体，非对象在入口就报 400。

    新增的分析与检查工具接口都收 JSON 对象；空体、数组、表单编码落到各引擎
    函数里会以 TypeError／AttributeError 的形式冒出来，回的是 HTML 500 页面，
    调用方看不出是自己把请求体写错了。
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("请求体要是一个 JSON 对象")
    return data


def _text_field(data: dict, name: str, required: bool = True) -> str:
    raw = data.get(name)
    if raw is None:
        if required:
            raise ValueError(f"缺少字段 {name}")
        return ""
    if not isinstance(raw, str):
        raise ValueError(f"{name} 要字符串，收到 {type(raw).__name__}")
    value = raw.strip()
    if required and not value:
        raise ValueError(f"{name} 不能为空")
    return value


def _list_field(data: dict, name: str) -> list:
    """读字符串数组，空串逐项去掉；不是数组或混进非字符串就报 400。"""
    raw = data.get(name)
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"{name} 要数组，收到 {type(raw).__name__}")
    bad = [v for v in raw if not isinstance(v, str)]
    if bad:
        raise ValueError(f"{name} 里每一项都要是字符串，收到 {bad[0]!r}")
    return [v.strip() for v in raw if v.strip()]


def _object_field(data: dict, name: str):
    raw = data.get(name)
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f"{name} 要对象或 null，收到 {type(raw).__name__}")
    return raw


def _bool_field(data: dict, name: str, default: bool) -> bool:
    raw = data.get(name)
    if raw is None:
        return default
    if not isinstance(raw, bool):
        raise ValueError(f"{name} 要 true/false，收到 {raw!r}")
    return raw


def _float_field(data: dict, name: str, default: float) -> float:
    raw = data.get(name)
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(f"{name} 要数值，收到 {raw!r}")
    return float(raw)


# 检索意图在界面上显示成什么。取值域是 tax_search.INTENTS；这里的措辞比
# tax_formatter.INTENT_HEADERS 短，因为界面那一栏是个标签，不是 markdown 标题。
# 两张表各管一个界面，键集合由 tests/test_routing_terms.py::test_intent_vocabularies_agree 对齐。
INTENT_LABELS = {
    "policy_lookup": "政策查询",
    "filing_guide": "申报指导",
    "risk_check": "合规风险",
    "eligibility": "资格判定",
    "invoice": "发票处理",
}

# 界面「输出模板」那一栏的取值域。键是界面上用的短名，值是
# references/output_templates.md 里的小节标题；与三个适配器各带一份的同名表
# 逐键一致，改模板标题时四处都要动。只收真正的成稿模板，目录与 [问题] 这类
# 占位标题不在其中。
TEMPLATE_KEYS = {
    "analysis": "分析六段式",
    "option_compare": "逐条比对式",
    "fill_blank": "填空式",
    "rule_statement": "规则陈述式",
    "entitlement_matrix": "资格判定条件矩阵式",
    "calculation": "计算式",
    "insufficient_evidence": "依据不足时",
    "risk_self_check": "风险自检专用输出",
    "ledger": "账套巡检条件块",
    "intake": "多合同受理条件块",
    "inspection": "稽查模拟问询式",
}

_TEMPLATE_SECTIONS = None


def _template_sections() -> dict:
    """按 TEMPLATE_KEYS 的标题切 references/output_templates.md。

    跳过代码围栏里的示例标题：模板文件用 ``` 展示成稿形态，围栏内也有
    `## [问题] …` 这类占位行，把它们当小节会让索引多出一批取不到的键。
    """
    global _TEMPLATE_SECTIONS
    if _TEMPLATE_SECTIONS is not None:
        return _TEMPLATE_SECTIONS
    path = SCRIPT_DIR.parents[1] / "references" / "output_templates.md"
    wanted = set(TEMPLATE_KEYS.values())
    sections, current, buf, in_fence = {}, None, [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
        if not in_fence and line.startswith(("## ", "### ")):
            heading = line[3:].strip()
            if current is not None:
                sections[current] = "\n".join(buf).strip()
            current = heading if heading in wanted else None
            buf = [line] if current is not None else []
            continue
        if current is not None:
            buf.append(line)
    if current is not None:
        sections[current] = "\n".join(buf).strip()
    _TEMPLATE_SECTIONS = sections
    return sections

# 归不出税种时检索词就是用户原话，NPC 的标题检索按字面匹配，会还给一大摞无关
# 法条（实测整句提问回 687 条、首条是证券投资基金法）。结果本身挑不出来，就把
# "没归类"这件事交给界面去说，不假装这一摞是按题找出来的。
# 两条分支（聚合 / 单查 NPC）共用同一句，措辞改一处就够，不会各说各话。
UNROUTED_NOTE = ("未能归类到税种或专题：以上是按原话字面检索标题的结果，"
                 "与本题是否相关需逐条核对")


def _ui_filters(scope: str, exact, date_from, date_to, aging: str = "") -> dict:
    """把界面上的「范围/匹配/日期/时效」四个控件翻成 search5 的收窄维度。

    走 search5 的源（chinatax／fgk，含 NPC 分支里被自动换源到法规库的 sta 专题）
    都调这一个，免得控件在某一条路径上又被静默丢掉。命令行开关与判据在
    references/commands.md，逐档取值域与单发读数在 search_source/chinatax/NOTE.md。

    aging 是「时效」控件在 search5 那一侧的取值（全文有效／已修改／全文失效／
    全文废止／尚未生效），与 NPC 的 status 码是两套值域，前端按数据源切换：
    NPC 发 status 码，search5 发 aging 文本。这里不替 aging 兜默认值——「增值税」
    × 文件类标签那一档里五个时效值合计只覆盖约四成条目，其余条目该栏为空（解读类
    与其他文件本来就不填）。默认收窄会把没录时效的现行文件一起筛掉，所以宁可让控件留空。

    Raises:
        ValueError: 日期不合法，或 aging 不在 search5 的五个时效值里——调用方要
            挡成 400：非法值发出去接口回的是 `total=0`，不回错误码，看着像这一维筛得很干净。
    """
    return build_filters(
        in_title=(scope == "title"),
        precise=bool(exact),
        cwrq_from=date_from or "",
        cwrq_to=date_to or "",
        aging=aging or "",
    )


# 界面「排序」控件的取值 → search5 的 order 名。这个控件只对 NPC 那一路
# 生效时，数据源切到税务总局／法规库就被静默丢掉，与「范围/匹配/日期」是同一个缺陷。
SORT_TO_ORDER = {"relevance": "relevance", "date": "date_desc", "category": "category", "date_asc": "date_asc"}

# —— 筛选条件记忆（3.66.52）：按当前检索词记最近一组筛选，「恢复上一组筛选」按钮读回。
# 会话内内存态；同词 20 组内 FIFO 顶旧组。只存 8 枚筛选键，不存 keyword 本身。
_FILTER_KEYS = ("source", "scope", "size", "status", "aging", "sort", "in_title", "precise", "cwrq_from", "cwrq_to")
_FILTER_MEMO = {}    # keyword -> 最近那组 {键: 值}
_FILTER_ORDER = []   # 最近检索过的 keyword 序列，FIFO 顶旧
_FILTER_CAP = 20

def _filters_memo_save(keyword, data):
    """把这一组的 6 枚筛选值记下来；同词只留最近一组，全表 20 组内 FIFO 顶旧。"""
    entry = {k: data.get(k) for k in _FILTER_KEYS}
    _FILTER_MEMO[keyword] = entry
    if keyword not in _FILTER_ORDER:
        _FILTER_ORDER.append(keyword)
    while len(_FILTER_ORDER) > _FILTER_CAP:
        old = _FILTER_ORDER.pop(0)
        _FILTER_MEMO.pop(old, None)


def _filters_memo_get(keyword):
    """读回该检索词最近记下的那组筛选；没记过回 None。"""
    return _FILTER_MEMO.get(keyword)




def _stamp_source(result: dict, source: str) -> None:
    """给单源那三路取回的条目逐条标上真正的来源。

    聚合那一路由 tax_aggregator.aggregate_search 写 `_source`，卡面的来源角标与
    日期那一栏的读法都按它来；NPC／税务总局／法规库三条单源分支以前不写，于是
    界面只能按"用户点的那一源"给日期起名。而这两路里有自动换源：归类成总局专题
    （税收优惠、转让定价等）时按法规库取回，归类成境外辖区专题（支柱二等）时按
    税务总局全站层取回——这时条目是 search5 那一层的，它的日期是成文日期（cwrq），
    按 NPC 标就成了"公布日期"。引用时拿公布日去核，与文件上的成文日不是同一天。
    """
    for item in (result.get("results") or result.get("items") or []):
        if isinstance(item, dict):
            item.setdefault("_source", source)

def _count_note(result: dict, source: str, page: int) -> str:
    """把"库里有多少"与"这一轮给了多少"分开说，整句由后端给，前端只照抄。

    改动前界面那一栏只有一个数：`result.total || result.total_items || items.length`。
    单源那三路读的是上游的命中总数（实测「增值税」NPC 45 条、税务总局 1910 条），
    卡面却只有本轮取回那 20 张；聚合那一路读的是 total_items（六源去重后收全的条数），
    而 tax_aggregator 往下给的是 items[:size*3]，两个口径共用一个"📋 N条"，
    看页面的人会以为屏幕上这一摞就是全部。
    """
    items = result.get("results") or result.get("items") or []
    if source == "aggregated":
        lib, head = result.get("total_items"), "六源共收"
    else:
        lib, head = result.get("total"), "库内命中"
    tail = f" · 第 {page} 页" if page > 1 else ""
    if lib is None:
        return f"本轮给出 {len(items)} 条{tail}"
    if lib == len(items):
        return f"{head} {lib} 条（已全部给出）{tail}"
    return f"{head} {lib} 条 · 本轮给出 {len(items)} 条{tail}"


def _aging_note(data: dict, source: str, effective: str, status) -> str:
    """把「这一轮时效到底按哪一栏收的」写成整句，前端只照抄。

    时效这一根轴在两条链路上是两套值域（判据见 `_ui_filters` 的 docstring）：NPC 与
    聚合发数字 `status`，税务总局与法规库发文本 `aging`。筛选栏把两栏同时摆出来，
    后端却各吃一枚——填了本路不吃的那一枚，清单照回 200，读者只能以为筛干净了。
    3.64.7 只在控件的 title 里写了生效范围：悬停才看得见，截图与打印里没有。

    整句在这里算而不是让界面拼，有两个原因：①值域与默认值住在后端（`status` 缺省
    是 3＝现行有效，界面自己不知道），②**换层以后吃哪一栏变了**——用户点 NPC、
    归类成总局专题时实际走的是法规库，界面拿表单里那枚 source 判就会把回执写反，
    写反比不写更坏。
    """
    filled_status = data.get("status") not in (None, "")
    filled_aging = bool(str(data.get("aging") or "").strip())
    try:
        label = SXX_MAP.get(int(status), "不限")
    except (TypeError, ValueError):
        label = "不限"

    if source == "aggregated":
        # 聚合层只把 status 转给 NPC 那一条 future（tax_aggregator.aggregate_search
        # 往下只有 `submit(search_tax, …, status=status…)` 带这一枚），aging 这一维
        # 聚合层根本没接。
        parts = [f"状态码只约束走 NPC 的那一路（本轮 {label}），其余各路按各自库内清单交回"]
        if filled_aging:
            parts.append("时效文本那一栏这一轮没生效：多源聚合没有这一维，"
                         "税务总局与法规库按各自默认时效取回")
        return "；".join(parts)

    if effective in ("chinatax", "fgk"):
        parts = [f"时效按文本收窄：{data.get('aging')}" if filled_aging
                 else "这一轮没按时效收窄"]
        if filled_status:
            parts.append("状态码那一栏这一轮没生效：税务总局与法规库只认时效文本")
        return "；".join(parts)

    parts = [f"时效按状态码收窄：{label}"]
    if filled_aging:
        parts.append("时效文本那一栏这一轮没生效：NPC 库这一路只认状态码")
    return "；".join(parts)


_text_cache = {}

# 相关网页的三路组合、垃圾过滤与来源标签都在 tax_related 里。
# 这一层只留转出，页面接口与命令行／接口／MCP 各端才用的是同一份判据。
_is_garbage_result = tax_related.is_garbage_result

# ── Interpretation Search Engine ─────────────────────────────────────────

def _search_one_source(site: str, query: str, n: int = 5) -> tuple[list, str]:
    """Search a specific site for policy interpretations, via Sogou site: search.

    返回 (结果, 拦截说明)。说明非空表示这一路根本没取到数据，调用方不能把
    0 条当成"该站点没有解读"。

    Bing 在此处已被移除：www.bing.com 对 site: 查询返回 0 个结果块，
    cn/m.bing.com 虽偶发返回 10 个 <li class="b_algo">，但内容与查询无关
    （查 chinatax.gov.cn 企业所得税法 返回"元气壁纸"），属于不可信降级。
    """
    found = sogou_search(query, site=site, size=n)
    if found.get("_error"):
        return [], found["_error"]

    results = []
    for item in found["results"]:
        title = item.get("title", "")
        if len(title) < 5 or _is_garbage_result(item.get("url", ""), title):
            continue
        results.append({
            "title": title,
            "url": item["url"],
            "date": item.get("date", ""),
            "source": site,
            "source_label": _source_label(site),
            "snippet": item.get("snippet", ""),
        })
    return results, ""


def _source_label(site: str) -> str:
    labels = {
        "fgk.chinatax.gov.cn": "税务法规库",
        "chinatax.gov.cn": "国家税务总局",
        "mof.gov.cn": "财政部",
        "npc.gov.cn": "全国人大",
        "gov.cn": "中国政府网",
    }
    for k, v in labels.items():
        if k in site:
            return v
    # Handle provincial subdomain: shanghai.chinatax.gov.cn → "上海税务"
    m = re.match(r"([a-z]+)\.chinatax\.gov\.cn", site)
    if m:
        province_map = {
            "beijing":"北京税务","shanghai":"上海税务","tianjin":"天津税务",
            "chongqing":"重庆税务","guangdong":"广东税务","shenzhen":"深圳税务",
            "zhejiang":"浙江税务","jiangsu":"江苏税务","shandong":"山东税务",
            "sichuan":"四川税务","hubei":"湖北税务","hunan":"湖南税务",
            "henan":"河南税务","hebei":"河北税务","fujian":"福建税务",
            "xiamen":"厦门税务","anhui":"安徽税务","liaoning":"辽宁税务",
            "dalian":"大连税务","jilin":"吉林税务","heilongjiang":"黑龙江税务",
            "jiangxi":"江西税务","shanxi":"山西税务","shaanxi":"陕西税务",
            "gansu":"甘肃税务","qinghai":"青海税务","yunnan":"云南税务",
            "guizhou":"贵州税务","guangxi":"广西税务","hainan":"海南税务",
            "neimenggu":"内蒙古税务","ningxia":"宁夏税务","xinjiang":"新疆税务",
            "xizang":"西藏税务","qingdao":"青岛税务","ningbo":"宁波税务",
        }
        return province_map.get(m.group(1), f"{m.group(1)}税务")
    return site


def _search_practice_sources(query: str, n: int = 3) -> tuple[list, str]:
    """税屋与公众号的实务解读；实现与三个适配器共用 tax_related 那一份。

    交回 (条目, 取数说明) 二元组，与 `collect_related` 的注入点形状一致——
    这一路被拦时说明要能走到 `engine_error`，否则 total=0 会被读成"没有实务解读"。
    直接 `return tax_related.search_practice_sources(...)` 会漏掉这一层自己的
    注解（门禁的 tuple 契约用例只看函数体里直接写出的 return 形状），所以解一层。
    """
    items, note = tax_related.search_practice_sources(query, n)
    return items, note


def search_interpretations(law_title: str, keyword: str = "",
                           sources: list[str] = None,
                           province: str = "") -> dict:
    """Search **official** policy interpretations ONLY from .gov.cn sources.
    Practice/public-account/web results belong in /api/web-related, NOT here."""
    if sources is None:
        if province:
            sources = [f"{province}.chinatax.gov.cn", "chinatax.gov.cn", "www.gov.cn"]
        else:
            sources = ["chinatax.gov.cn", "mof.gov.cn", "www.gov.cn"]
    sources = list(dict.fromkeys(sources))

    title_short = law_title.replace("中华人民共和国", "").strip()

    base_query = f"{title_short} 政策解读"
    alt_query = (f"{keyword} 官方解读" if keyword and keyword != law_title
                 else f"{title_short} 解读")
    search_plan = []
    for i, site in enumerate(sources):
        q_text = alt_query if i == 0 and alt_query != base_query else base_query
        search_plan.append((site, q_text))

    all_results = []
    seen_urls = set()
    blocked = []

    with sogou_round():
        # 一次解读检索＝按站点连发 3 枚 site: 查询，查的是同一件事：轮内只扣一次
        # 预算（旧记法 3 枚就把 `BUDGET_MAX` 4 次吃到只剩 1，第二次检索直接报
        # 「预算已用尽」）。逐枚的 3 秒间隔照旧一枚一次。
        for site, q_text in search_plan:
            try:
                items, why = _search_one_source(site, q_text, 100)
                if why:
                    blocked.append(why)
                for item in items:
                    if isinstance(item, dict) and item.get("url"):
                        if item["url"] not in seen_urls:
                            seen_urls.add(item["url"])
                            all_results.append(item)
            except Exception as exc:
                blocked.append(f"{site}: {tax_http.short_reason(exc)}")

    result = {
        "law_title": law_title,
        "keyword": keyword,
        "total": len(all_results),
        "sources": all_results[:15],
        "searched_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    if blocked:
        result["engine_error"] = "; ".join(dict.fromkeys(blocked))
        result["queries_blocked"] = f"{len(blocked)}/{len(search_plan)}"
    return result


def fetch_article_body(url: str) -> dict:
    """非 NPC 条目的正文：按源走各源自己的取正文入口，不在这里裸发请求。

    旧页面的弹窗只服务 NPC（四标签全靠 `bbbs_id`），其余源的条目「点开无弹窗」，
    要正文只能回命令行——那是 2026-12-01 用户点名的缺口（m49953）。这一枚把
    「拿一篇非 NPC 文章的正文」收到服务层，各源仍用自己的节流与解析：
    fgk → `tax_fgk.fetch_fgk_body`；税屋 → `tax_shui5.read_article`；
    公众号 → `tax_wechat.read_article`；中国税网 → `tax_ctax.fetch_ctax`
    （2026-12-05 补：此前的 `www.` 通配把 www.ctaxnews.com.cn 吃进总局档，
    用法规库解析器读报纸正文页，恒空）；总局文章页没有独立取正文件，
    走 fgk 那一路的 search5 详情口径（同一站点同一套节流）。
    取不到就回 `{ok: False, error: …}`，由调用方按「给直链」呈现，不抛到路由外。
    """
    if not is_http_url(url):
        return {"ok": False, "error": "条目没给可访问的原文地址"}
    host = (url.split("/")[2] if url.count("/") >= 3 else "").lower()
    title = ""
    text = ""
    # 下层给的失败成因（HTTP 码／动态壳／正文容器为空／视频图片型）要在空文时
    # 透传，别统一吞成「没有可显示的正文」——把「站点结构变了」读成「没正文」
    # 是另一层误读（2026-12-05 截图同批）。
    got_error = ""
    try:
        if "shui5" in host:
            text, got_error = tax_shui5.read_article(url)
        elif "ctaxnews" in host:
            # 中国税网在总局档之前：www.ctaxnews.com.cn 会被下面的 www. 通配
            # 吃进总局档，而 fgk 解析器对报纸正文页恒空（3.66.17 补档）。
            # 再往下那枚「ctaxnews.net.cn」的版面页（tax_paper 的 PAPER_BASE）
            # 含「ctaxnews」字串、同样落进本档——版面页不是 enpcontent 正文页，
            # fetch_ctax 恒空，恒空由 _error 那档透传（3.66.18 补档说明）。
            gotc = tax_ctax.fetch_ctax(url)
            title = gotc.get("title", "")
            text = gotc.get("content") or ""
            got_error = gotc.get("_error", "") or ""
        elif "chinatax" in host or "fgk" in host or host.startswith("www."):
            got = tax_fgk.fetch_fgk_body(url)
            title = got.get("title", "")
            # 正文在 content 键（tax_fgk.fetch_fgk_body 的契约）；读错成
            # body/text 两键会让弹窗「原文」对全部总局条目都印「没取到」
            # （2026-12-05 真机截图：财政部 税务总局公告2026年第15号）。
            text = got.get("content") or ""
            got_error = got.get("_error", "") or ""
        else:
            text, got_error = tax_wechat.read_article(url)
    except Exception as exc:
        return {"ok": False, "error": tax_http.short_reason(exc)}
    text = (text or "").strip()
    # 税屋/公众号两档 read_article 的真形是 (正文, 错误串)（两侧同式），
    # 按 (title, text) 解开会把成功正文填进 title、失败原因当正文渲染
    # （2026-12-05 复现四档全错位，本轮改按 (text, got_error) 读）。
    if not text:
        return {"ok": False,
                "error": (got_error or "").strip()
                or "文章页取回了但没有可显示的正文",
                "title": title}
    return {"ok": True, "title": title, "text": text, "note": "正文取回自 " + host}


def is_http_url(url: str) -> bool:
    """协议闸：只有 http(s) 绝对地址可进 href、可被取正文。

    与旧页面里那枚 `isHttpUrl` 同判据（`/^https?:\\/\\/[^\\s"'<>]+$/`）。
    条目自带的 url 字段来自站点，`javascript:` 之类的值一旦拼进 href 就是
    存储型执行点；这一层把它挡在取数与渲染两处。
    """
    return bool(_HTTP_URL_RE.match((url or "").strip()))


_HTTP_URL_RE = re.compile(r"^https?://[^\s\"'<>\\]+$", re.I)


def _download_and_extract(bbbs_id: str) -> list[str]:
    """Download DOCX from NPC and extract text paragraphs. Returns list of non-empty lines."""
    if bbbs_id in _text_cache:
        return _text_cache[bbbs_id]

    # 取下载地址与取文件都走 tax_detail 的同一套节流 + 串行闸：
    # 这两步各自裸调 tax_http 就是闸外发请求，网页端连点几次能和检索撞车。
    try:
        content = download_bytes(bbbs_id, "docx")
    except Exception:
        # 本层的契约是"取不到就当没有正文"：拿不到地址、上游非 200、网络异常
        # 都归为取不到，由调用方按"未能获取全文"呈现，不把底层异常抛到路由外。
        return []

    paragraphs = _parse_docx_from_bytes(content)
    if paragraphs:
        _text_cache[bbbs_id] = paragraphs
    return paragraphs


@app.get("/")
def index():
    """首页与 `/ui` 同一台页。

    3.63.0 起首页曾由旧页装配层用组件还原 `frontend/index.html`；用户令 m49926 要
    整份重做前端，3.64.4 起重做的页落在 `/ui`，旧页又占着根路由。3.65.3 起旧页
    整体退役，根路由直接复用同一条 `ui_page()`——两处各渲一份，早晚会漂。
    """
    return ui_page()


@app.post("/api/search")
def api_search():
    data = request.get_json() or {}
    return _search_core(data)


def _search_core(data):
    """`api_search` 的函数体，入参已是 dict。

    3.64.4 抽出来只有一个理由：`/ui/results` 收的是 HTMX 的表单而不是 JSON，要复用
    **同一套**校验与取数，不能两个入口两套口径。数组正文在 `data.get` 上炸成 500
    那一档（登记过的既有面）因此原样保留。
    """
    keyword = data.get("keyword", "").strip()
    if not keyword:
        return as_json({"error": "keyword required"}), 400

    scope = data.get("scope", "title")
    search_type = 1 if data.get("exact") else 2
    status = data.get("status", 3)
    # 3.66.62：status 取值域闸（1/2/3/4），与 source 白名单、size/page 取值域同型。
    # 坏值（99、0、字符串、布尔）进 NPC 那一路会被接口静默过滤成 0 条或 500，
    # 读者读成「库里没有」——在取数之前拦掉，回 400 原话。
    _status_raw = data.get("status", 3)
    if isinstance(_status_raw, bool):
        # bool 是 int 的子类，True/False 会被 int() 接住变成 1/0——显式拦掉
        return as_json({"error": "status 要的是 1/2/3/4，收到的是布尔值"}), 400
    try:
        status = int(_status_raw)
    except (TypeError, ValueError):
        return as_json({"error": "status 要的是 1/2/3/4，收到的是 %r" % (_status_raw,)}), 400
    if status not in (1, 2, 3, 4):
        return as_json({"error": "status 只认 1/2/3/4，收到的是 %r" % (_status_raw,)}), 400
    date_from = data.get("date_from")
    date_to = data.get("date_to")
    sort = data.get("sort", "relevance")
    source = data.get("source", "npc")
    if source not in SEARCH_SOURCES:
        return as_json({"error": "source 只认 %s 这几个取值，收到的是 %r"
                                 % ("／".join(SEARCH_SOURCES), source)}), 400
    # 本轮条数与页码两道取值域闸。排在分支之前，是因为这两枚的值要带进下面每一条
    # 取数调用；坏值如果不在这儿拦掉，进到 min()/pageNum 就是 500 或空清单。
    try:
        size = _int_param(data, "size", SIZE_DEFAULT, 1, SIZE_MAX)
        page = _int_param(data, "page", 1, 1)
    except ValueError as e:
        return as_json({"error": f"筛选参数不合法：{e}"}), 400
    # 真正取回这一批条目的那一层。用户点的是 source，但下面两处会换层（sta 专题
    # 换到法规库、境外专题换到税务总局全站层），换层时这一栏跟着改，条目的来源
    # 标注才不会停在用户点的那一源上。聚合那一路由 tax_aggregator 逐条写。
    effective = source
    # province 只回填给调用方，不参与本接口的检索：NPC 库是全国性法规，没有
    # 省级维度；地方口径要靠 /api/interpretations 的 province 参数换站点。
    # 前端"省份"下拉因此对搜索结果没有过滤作用，别让它看起来是生效的。
    province = data.get("province", "")

    intent = detect_intent(keyword)
    tax_type_info = resolve_tax_type(keyword)
    parent_law = (tax_type_info or {}).get("parent_law") or ""
    authority = (tax_type_info or {}).get("authority", "npc")

    if source == "aggregated":
        # 聚合同样要换源：不换就会把用户原话丢给六源，NPC 侧取回的是含通用字的
        # 无关法规，总局侧又翻不到该专题的规范性文件。sta 专题改用条目自带的
        # search_term 并剔掉 NPC，npc 专题改用 parent_law 精确检索。
        # 日期区间这一维也要交给聚合层：聚合层不吃这两个参数时，界面上的日期控件
        # 在这条路径上就是空转（2026-10-02 实测带与不带日期的 12 条一模一样）。
        # 各路怎么生效见 tax_aggregator._date_scope_note，回给前端的说明在
        # result._date_note。
        try:
            agg_kw = keyword
            agg_sources = None
            if authority == "sta":
                agg_kw = (tax_type_info or {}).get("search_term") or keyword
                agg_sources = [s for s in DEFAULT_SOURCES if s != "npc"]
                result = aggregate_search(agg_kw, size=size, status=status,
                                          scope=scope, sources=agg_sources,
                                          sort=sort, date_from=date_from,
                                          date_to=date_to)
                result["_routed"] = f"{tax_type_info['type']}属总局专题，已改查法规库：{agg_kw}"
            elif authority == "overseas":
                # 界面默认走聚合，这一路不接就和单源那一路同样的空转：税务总局在
                # 聚合层仍按文件类标签检索，支柱二三个检索词各 0 条，取回的全是
                # 其余五路的泛泛文章，界面显示的"没查到"其实是筛错了层。
                agg_kw = (tax_type_info or {}).get("search_term") or keyword
                agg_sources = [s for s in DEFAULT_SOURCES if s != "npc"]
                result = aggregate_search(agg_kw, size=size, status=status,
                                          scope=scope, sources=agg_sources,
                                          sort=sort, date_from=date_from,
                                          date_to=date_to, file_only=False)
                result["_routed"] = (
                    f"{tax_type_info['type']}的规则主体在境外辖区，已改查税务总局全站层"
                    f"（文件类标签之外）：{agg_kw}")
            else:
                if parent_law:
                    agg_kw = parent_law
                # 「匹配」这一栏在聚合里只约束走 NPC 的那一路（aggregate_search 往下
                # 只在 npc 那一条 future 上用 exact，其余五路没有这个参数）。改动前这
                # 一行写的是 exact=bool(parent_law)，请求体里的值从不读：归不出本体法时
                # 用户在界面上点"精确"是空转。现在两问合一——用户点精确就按精确，
                # 检索词是本体法名时仍强制精确（否则模糊按发布时间排，本体法被顶出首位）。
                result = aggregate_search(agg_kw, size=size, status=status,
                                          scope=scope,
                                          exact=bool(parent_law) or bool(data.get("exact")),
                                          sort=sort, date_from=date_from,
                                          date_to=date_to)
                if parent_law:
                    result["_routed"] = f"按{tax_type_info['type']}的本体法检索：{parent_law}"
                else:
                    result["_routed"] = UNROUTED_NOTE
        except ValueError as e:
            # aggregate_search 里 build_filters 会校验日期；非法日期在这一层报 400，
            # 不能让接口静默回一份没筛过的清单。
            return as_json({"error": f"筛选参数不合法：{e}"}), 400
    elif source in ("chinatax", "fgk"):
        # 界面「范围/匹配/日期/时效/排序」控件只喂给 NPC 那一路时，数据源切到
        # 税务总局或法规库就被静默丢掉——控件看着是全局的、实际只对 NPC 生效。
        # 这里把它们翻成 search5 的收窄维度与检索选项透传下去（见 _ui_filters）。
        try:
            ui_filters = _ui_filters(scope, data.get("exact"), date_from, date_to,
                                     data.get("aging"))
        except ValueError as e:
            # 日期输入框正常给的是 YYYY-MM-DD；手改过的请求体给非法日期或非法时效时，
            # 接口对非法值回 total=0 且不发错误码，所以在这一层就报 400。
            return as_json({"error": f"筛选参数不合法：{e}"}), 400
        ui_order = SORT_TO_ORDER.get(sort, "relevance")
        if authority == "overseas":
            # 界面把数据源点到税务总局或法规库时也要换层：这两路都在文件类标签
            # 里检索，而这一类在中国官方法规库里没有对应文件（实测见专题项的
            # note）。不换就是回一份空清单，读起来像"这件事没有文件"。换层的原因
            # 写进 _routed，与 sta 那一路把 NPC 换成法规库同形。
            term = (tax_type_info or {}).get("search_term") or keyword
            result = search_chinatax(term, page=page, size=size, filters=ui_filters,
                                     file_only=False, order=ui_order)
            effective = "chinatax"
            where = "法规库" if source == "fgk" else "税务总局的文件类标签"
            result["_routed"] = (
                f"{tax_type_info['type']}的规则主体在境外辖区，{where}里没有对应文件，"
                f"已改查税务总局全站层（文件类标签之外）：{term}")
        elif source == "chinatax":
            result = search_chinatax(keyword, page=page, size=size, filters=ui_filters,
                                     order=ui_order)
        else:
            result = search_fgk(keyword, size=size, with_body=bool(data.get("body")),
                                filters=ui_filters, order=ui_order)
    else:
        # 归类出税种就按本体法名查，不要拿用户原话去标题检索。原话里
        # "费用"这类通用字会把《诉讼费用交纳办法》《国家赔偿费用管理条例》
        # 顶到首位（实测"研发费用加计扣除"就是这样），归类后走
        # parent_law 才能保证首条就是答这题要依据的那部法。
        if parent_law:
            keyword = parent_law
            search_type = 1
        # sta 专题（转让定价、税收优惠、税收协定等）在 NPC 库里检索无效，
        # 搜"转让定价"命中的是国有土地使用权出让和转让暂行条例。这类题
        # 改查总局法规库，用条目自带的 search_term 而不是原话。
        if authority == "sta":
            term = (tax_type_info or {}).get("search_term") or keyword
            # 这条也走 search5，同样吃界面那几个控件——否则用户在 NPC 源下设了日期、
            # 命中却被自动换到法规库时，日期又会被静默丢掉（与上一条同源的空转缺陷）。
            try:
                ui_filters = _ui_filters(scope, data.get("exact"), date_from, date_to,
                                         data.get("aging"))
            except ValueError as e:
                return as_json({"error": f"筛选参数不合法：{e}"}), 400
            result = search_fgk(term, size=size, with_body=bool(data.get("body")),
                                filters=ui_filters,
                                order=SORT_TO_ORDER.get(sort, "relevance"))
            effective = "fgk"
            result["_routed"] = f"{tax_type_info['type']}属总局专题，已改查法规库：{term}"
        elif authority == "overseas":
            # 支柱二与全球最低税这一类不按 sta 那一路查：文件类标签下三个检索词
            # 各 0 条（实测见 `tax_search.OVERSEAS_REGIME_NOTE`），整轮是空跑；
            # 按 NPC 那一路查"支柱二对跨国企业有什么影响"，顶回来的是《企业破产法》
            # 《合伙企业法》——靠"企业"两个字命中的无关法律会占住主依据那一栏。
            # 这一路关掉文件类标签，取全站层。
            term = (tax_type_info or {}).get("search_term") or keyword
            try:
                ui_filters = _ui_filters(scope, data.get("exact"), date_from, date_to,
                                         data.get("aging"))
            except ValueError as e:
                return as_json({"error": f"筛选参数不合法：{e}"}), 400
            result = search_chinatax(term, page=page, size=size, filters=ui_filters,
                                     file_only=False,
                                     order=SORT_TO_ORDER.get(sort, "relevance"))
            effective = "chinatax"
            result["_routed"] = (
                f"{tax_type_info['type']}的规则主体在境外辖区，已改查税务总局全站层"
                f"（文件类标签之外）：{term}")
        else:
            try:
                result = search_tax(
                    keyword, scope=scope, search_type=search_type,
                    status=status, date_from=date_from, date_to=date_to,
                    page=page, size=size, sort=sort,
                )
            except ValueError as e:
                # NPC 这一路不吃日期校验时，非法格式发给接口是被静默忽略还是
                # 被当成区间，从结果上看不出来。与 search5 两路同一处理，报 400。
                return as_json({"error": f"筛选参数不合法：{e}"}), 400
            if parent_law:
                result["_routed"] = f"按{tax_type_info['type']}的本体法检索：{parent_law}"
            else:
                result["_routed"] = UNROUTED_NOTE

    if source != "aggregated":
        _stamp_source(result, effective)

    # 页码这一维不是四条分支都有：聚合按 size×3 截断、法规库一次扫若干页再截断，
    # 两路都没有 pageNum。这两路上用户点了"下一页"，清单照样回 200、条数照样是有的，
    # 不写这一句就读成"第 2 页取回的是这些"。判定放在后端而不是让前端看数据源：
    # 用户点的是 NPC，归类成总局专题时条目其实来自法规库那一层。
    if page > 1 and (source == "aggregated" or effective == "fgk"):
        result["_page_note"] = (
            f"第 {page} 页没有生效：多源聚合没有页码这一维，六源各按本轮条数取回再合并、"
            "按权威度排序后截断，这份清单仍是本轮取回的那一批；要一次多看就把「本轮条数」调大"
            if source == "aggregated" else
            f"第 {page} 页没有生效：税务法规库这一层没有页码，它是一次连扫若干页再按本轮条数"
            "截断，这份清单仍是本轮扫到的那一批；要按页翻请切到 NPC 或税务总局")
    result["_count_note"] = _count_note(result, source, page)
    # 3.66.110：NPC 精确检索加宽档的 total 说明。NPC 那一路的 tax_search 在精确档
    # 命中 0 条时自动加宽成模糊档，`_total_note` 说明「精确 0 条、已加宽」——单源
    # NPC 这一路把那句整句搬进 result，界面照抄。聚合层那一路已收成 npc_total_note
    # （tax_service L286），此处只补单源档；若单源档不搬，界面在 NPC 精确加宽时
    # 读者读不到「加宽」这句，读成「库里 0 条」。
    if source != "aggregated" and effective == "npc" and result.get("_total_note"):
        result["npc_total_note"] = result["_total_note"]
    # 时效那一维的生效回执，与 `_page_note` 同一处判定：换层那两档要吃的是实际跑的那
    # 一层（`effective`），不是读者点的那一源（`source`）。
    result["_aging_note"] = _aging_note(data, source, effective, status)

    # 会计口径缺口这句话由 tax_analyze 写成整句，前端只照抄——不在界面里自己
    # 判断准则能不能当依据（判据在 SKILL.md ③ 末）。按用户原话判，不看被改写后
    # 用来检索的 keyword。
    raw_keyword = data.get("keyword", "").strip()
    gap_note = accounting_note(accounting_gap(raw_keyword))
    # 点名的是草案/征求意见稿时同样只照抄：库里收的都是已公布文本，界面这一栏
    # 列出的同名文件是它的现行有效版本，不是草案内容（判据见 legislative_stage）。
    stage_note = legislative_note(legislative_stage(raw_keyword))
    # 境外辖区专题那句限制住在专题项上（tax_search.TAX_TYPE_KEYWORDS 的 note），
    # 前端只照抄：判据是"文件类标签下 0 条、全站层取回的是别国立法"，不让界面
    # 自己区分哪一类算境外规则。
    overseas_note = (tax_type_info or {}).get("note", "")

    return as_json({
        "keyword": keyword,
        "user_keyword": data.get("keyword", "").strip(),
        # 这一轮真正生效的两个数由后端回，界面不拿自己 DOM 里的值充数：
        # 请求体里的 size 可能被取值域闸门拦下、page 可能在没有这一维的那两路被丢掉。
        "size": size,
        "page": page,
        # 这一轮**实际**在哪一路取数也回交：sta 专题会换层、境外专题会换成全站层，
        # 界面若拿表单自己填的 source 去决定「该不该长页码控件」，换层那两档就判错。
        "source": source,
        "effective_source": effective,
        "intent": intent,
        "province": province,
        "intent_label": INTENT_LABELS.get(intent, intent),
        "tax_type": tax_type_info["type"] if tax_type_info else None,
        "tax_type_aliases": tax_type_info["aliases"] if tax_type_info else [],
        "authority": (tax_type_info or {}).get("authority", "npc"),
        "accounting_note": gap_note,
        "legislative_note": stage_note,
        "overseas_note": overseas_note,
        "result": result,
    })


@app.get("/api/detail/{bbbs_id}")
def api_detail(bbbs_id):
    try:
        detail = fetch_detail(bbbs_id)
        return as_json({"detail": detail})
    except Exception as e:
        return as_json({"error": str(e)}), 500


@app.get("/api/text/{bbbs_id}")
def api_text(bbbs_id):
    """Download and return the full text of a law."""
    try:
        detail = fetch_detail(bbbs_id)
        paragraphs = _download_and_extract(bbbs_id)

        # Classify paragraphs: headings vs articles vs body text
        heading_pattern = re.compile(r"^第[一二三四五六七八九十百千]+[章节条]|^目[\s　]*[录录]")
        article_pattern = re.compile(r"^第[一二三四五六七八九十百千\d]+条\s")
        chapter_pattern = re.compile(r"^第[一二三四五六七八九十百千]+章")

        sections = []
        current_chapter = ""
        for para in paragraphs:
            if chapter_pattern.match(para):
                current_chapter = para
                sections.append({"type": "chapter", "text": para})
            elif article_pattern.match(para):
                sections.append({"type": "article", "text": para, "chapter": current_chapter})
            elif heading_pattern.match(para):
                sections.append({"type": "heading", "text": para})
            else:
                sections.append({"type": "body", "text": para})

        return as_json({
            "detail": detail,
            "total_paragraphs": len(paragraphs),
            "article_count": sum(1 for s in sections if s["type"] == "article"),
            "sections": sections,
        })
    except Exception as e:
        return as_json({"error": str(e)}), 500


@app.get("/api/ai-interpret/{bbbs_id}")
def api_ai_interpret(bbbs_id):
    """AI 解读——本接口会花钱，花的是使用者自己账号里的额度，所以先过付费闸门。

    通道由 `tax_llm.channel()` 决定：闸门关着就返 503，错误文案里写清楚要开哪两个
    环境变量；闸门开了但上游没钱也返 503，不重试。若绕过 `tax_llm.channel()` 直接
    去 npm 全局目录找一个写死的命令名发起调用，谁打开网页点一下"AI 解读"就开始
    计费，界面上一个字都不提。
    """
    keyword = request.args.get("keyword", "")
    cmd, why = tax_llm.channel()
    if not cmd:
        return as_json({"error": why, "code": "paid_llm_disabled",
                        "paid": True, "enabled": False}), 503
    try:
        detail = fetch_detail(bbbs_id)
        title = detail.get("title", "")
        if not title:
            return as_json({"error": "Law not found"}), 404

        # Get law text sections
        paragraphs = _download_and_extract(bbbs_id)
        # Build a condensed version: first 20 paragraphs + article headings
        article_re = re.compile(r"^第[一二三四五六七八九十百千\d]+条\s")
        articles = [p for p in paragraphs if article_re.match(p)]
        # Take first 30 articles + all chapter headings
        chapter_re = re.compile(r"^第[一二三四五六七八九十百千]+章")
        chapters = [p for p in paragraphs if chapter_re.match(p)]
        condensed = chapters + articles[:30]
        law_text = "\n".join(condensed)

        if not law_text:
            return as_json({"error": "Could not extract law text"}), 500

        prompt = f"""你是中国资深税务专家。请用通俗易懂的语言为以下法规条文撰写政策解读。

法规名称：{title}
用户关注的关键词：{keyword or "无特定关键词"}

法规条文：
{law_text}

请按以下格式输出 Markdown（每个部分必须包含）：

## 适用主体
[一句话说明谁适用这个法规]

## 核心要点
- 要点1
- 要点2
- 要点3

## {keyword + "相关条款" if keyword else "关键条款"}
[与关键词最相关的 2-3 个条款的通俗解读]

## 注意事项
- [注意] 注意点1
- [注意] 注意点2

要求：
- 语言通俗易懂，面向企业主和财务人员，避免法律术语
- 不要直接重复法条原文，用自己的话解释
- 如涉及税率、金额、日期等关键数据，请准确引用
- 总数控制在 500 字以内"""

        try:
            text = tax_llm.ask(prompt)
        except tax_llm.QuotaExhausted as e:
            # 额度耗尽不重试：在没钱的账号上每重试一次都可能继续计费。
            return as_json({"error": f"所用账号额度已用完：{e}",
                            "code": "quota_exhausted",
                            "paid": True, "enabled": True}), 503
        except Exception as e:
            return as_json({"error": str(e)[:300], "code": "model_error",
                            "paid": True, "enabled": True}), 502

        return as_json({
            "law_id": bbbs_id,
            "law_title": title,
            "keyword": keyword,
            "interpretation": text,
            "model": f"外部模型 CLI（{cmd}）生成的解读",
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "disclaimer": "AI 生成内容仅供参考，以官方政策文件和主管税务机关解释为准。",
        })
    except Exception as e:
        return as_json({"error": str(e)}), 500


@app.get("/api/interpretations/{bbbs_id}")
def api_interpretations(bbbs_id):
    """Search official policy interpretations for a law."""
    keyword = request.args.get("keyword", "")
    province = request.args.get("province", "")
    try:
        detail = fetch_detail(bbbs_id)
        title = detail.get("title", "")
        if not title:
            return as_json({"error": "Law not found"}), 404

        result = search_interpretations(title, keyword, province=province)
        result["law_id"] = bbbs_id
        return as_json(result)
    except Exception as e:
        return as_json({"error": str(e)}), 500


# ── Web-related search (broader, more practical) ──────────────────────────
def _search_web_broad(query: str, n: int = 8) -> tuple[list, str]:
    """搜狗全网那一路；实现与三个适配器共用 tax_related 那一份。"""
    results, note = tax_related.search_web_broad(query, n)
    return results, note


@app.get("/api/web-related/{bbbs_id}")
def api_web_related(bbbs_id):
    """Search practice sources (公众号) + broader web for practical tax-policy analysis."""
    keyword = request.args.get("keyword", "")
    try:
        detail = fetch_detail(bbbs_id)
        title = detail.get("title", "")
        if not title:
            return as_json({"error": "Law not found"}), 404

        payload = tax_related.collect_related(
            title, keyword,
            practice_fetch=_search_practice_sources,
            web_fetch=_search_web_broad)
        payload["law_id"] = bbbs_id
        return as_json(payload)
    except Exception as e:
        return as_json({"error": str(e)}), 500


@app.get("/api/quick-tax-types")
def api_quick_tax_types():
    """首页税种栏与引导面板第二步共用的清单，整份由归类词表渲出。

    这一份不在路由里手写第二遍：归类与自动换源读的是 `tax_search.TAX_TYPE_KEYWORDS`
    （现有 33 项），另立清单永远比词表少一截——全球最低税、税收协定、转让定价这类
    专题界面上点不到，命令行却能走到，读界面的人会以为引擎只认清单里那几个。
    键序就是界面上按钮的先后：前端按回来的顺序渲，只铺前 QUICK_TAX_SHOWN 枚，其余收进
    "展开"。词表因此按"税种段在前、横切专题在后"排——前 18 键正是现行十八个税种
    （含烟叶税），第 19 键起是专题；段长与那一枚数由
    `tests/test_server_routes.py::test_default_row_covers_all_statutory_tax_types` 钉住。
    挪键序对归类的风险有限但不为零：`resolve_tax_type` 比的是（别名长度、有无本体法、
    别名长度），键序只在这三项打平时决定谁被取——本次把烟叶税从词表末尾挪进税种段，
    359 道标注题的归类结果逐题相同。
    keyword 一律取键名本身：点下去发的是专题名，接下来按哪部本体法检索由
    `resolve_tax_type` 归类和 `api_search` 的换源规则决定，界面不替它预判。
    原先的 icon 字段一并去掉——前端只读 label 与 keyword，发出去没人读的字段
    只会变成第二份要人维护、且迟早和词表对不上的清单。
    发票这一类不在归类词表的键里（它是 tax_search.detect_intent 的五个意图之一），
    界面上的入口在引导面板第三步的"发票问题"。
    """
    return as_json([{"label": t, "keyword": t} for t in TAX_TYPE_KEYWORDS])


@app.get("/api/calc")
def api_calc_skeletons():
    """算式展开面板的骨架清单，整份由 tax_calc.SKELETONS 渲出。

    参数名与形态一律走引擎（tax_calc.inputs_spec：名与先后取 inputs()，税率表这一枚
    取步骤串里那两个累进函数的末位实参与 RATE_TABLE_COLUMNS），不在这份路由里手写
    第二遍：手写清单只认得写它那天用到的参数，后来往骨架里加一步就多一个框，界面
    上会算出"缺少参数"却没有任何地方能填。
    税率表要在界面上排成一行一档的编辑表，列名只能由引擎给——前端不知道超率累进
    那一档记的是"速算扣除系数"而不是"速算扣除数"，猜错的那一列会被 row.get 当没填。
    结果名直接取骨架的 结果 键——那是这一路要展示哪几个数的唯一出处。
    """
    return as_json({
        "骨架": [{"名称": name, "公式": sk["公式"],
                  "参数": tax_calc.inputs_spec(name), "结果": sk["结果"]}
                 for name, sk in tax_calc.SKELETONS.items()],
        "限制": tax_calc.DISCLAIMER,
    })


@app.post("/api/calc")
def api_calc_run():
    """把一条骨架按给定参数值展开成算式。纯本地求值：不联网、不调外部模型。

    这一路只补入口，不加判据：tax_calc.py 一直在命令行里，网页上没有地方进，
    看界面的人不知道 ⑥ 那一步的算式能带着自己检回来的数复算一遍。

    三道校验都排在调用 run 之前，因为 run 自身不拒绝多余的键：
    1. 骨架名。run 对不存在的名字抛 KeyError，落到通用分支就成了 500，而这纯粹
       是选错了一项，得回 400 并把可选值一起带回去。
    2. 参数名。run 把调用方给的键并进求值命名空间（values.update(given)），于是
       多给一个名为 max 的键就把算式允许调用的 max 换成一个 Decimal，随后
       「应纳税额 = max(0, 一般计税应纳税额)」那步报
       "'decimal.Decimal' object is not callable"——看着像引擎坏了，实际是请求里
       多带了一个字段。实测：增值税一般计税 + {"max": 99} 其余参数齐全 → TypeError。
    3. 取值形态。七种由参数写法决定的坏值，2026-10-20 逐条实测各抛哪一类：
       非数值、布尔、空表、末档封顶、档界与速算扣除不自洽各抛 ValueError，
       表行写成列表抛 AttributeError，表行少给 "税率" 这一枚键抛 KeyError
       （str(KeyError) 只剩一个带引号的键名，取回时补上"税率表少给一列"这句原话）。
       这些都由参数写法决定，一律 400 并把引擎原话带回，不折成 500。骨架名已在
       第 1 道校验拦下，这里的 KeyError 只会来自请求体里的表行。
    缺参数回 400 并给出整份名单：Missing.names 一次列全，不按步骤逐条挤，
    否则用户要试好几轮才知道少填了什么。
    """
    data = request.get_json(silent=True) or {}
    name = str(data.get("骨架") or "").strip()
    if name not in tax_calc.SKELETONS:
        return as_json({"error": f"没有这个骨架：{name}",
                        "可选": sorted(tax_calc.SKELETONS)}), 400
    params = data.get("参数")
    if not isinstance(params, dict):
        return as_json({"error": "参数必须是对象：{参数名: 值}，"
                                 "或带出处的 {参数名: {值: …, 来源: …}}"}), 400
    need = tax_calc.inputs(name)
    extra = [k for k in params if k not in need]
    if extra:
        return as_json({"error": f"「{name}」没有这些参数：{'、'.join(extra)}",
                        "需要的参数": need}), 400
    try:
        return as_json(tax_calc.run(name, params))
    except tax_calc.Missing as e:
        return as_json({"error": f"缺少参数：{'、'.join(e.names)}",
                        "缺的参数": e.names, "需要的参数": need}), 400
    except (ValueError, TypeError, AttributeError, KeyError) as e:
        # KeyError 的 str() 只剩一个带引号的键名（'税率'），对着界面那一栏读不出
        # 是哪里缺；这一枚只可能来自表行，所以补一句归属，其余原话照抄。
        why = (f"税率表少给一列：{e.args[0]}"
               if isinstance(e, KeyError) and e.args else str(e))
        return as_json({"error": why, "需要的参数": need}), 400


# ── 分析主线 ①：判型与覆盖率 ─────────────────────────────

@app.post("/api/classify")
def api_classify():
    """① 判型：题型、前提缺口与该查什么，纯离线。

    网页此前只有检索入口，判型与覆盖率都只能在命令行里走：界面拿到一屏法条后，
    没有任何地方能回答"这道题属于哪一类、结论该落在规则还是个案"。这一路把
    tax_analyze.analyze 原样暴露出来，题型判定与换源用的是同一份词表。
    """
    try:
        data = _json_body()
        question = _text_field(data, "question")
        max_probes = _int_param(data, "max_probes",
                                tax_analyze.DEFAULT_MAX_PROBES, 1, 10)
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    return as_json(tax_analyze.analyze(question, max_probes=max_probes))


@app.post("/api/coverage")
def api_coverage():
    """② 依据覆盖率：逐项判状态并算覆盖。

    `evidence=null` 是"还没检"，`[]` 是"检了没有"——两者在界面上必须分开，
    混成一个会把检索失败读成这类题不需要依据（tax_coverage.assess 的同一口径）。
    qtype 不认识时回 400 并带上可选题型，不折成 500。
    """
    try:
        data = _json_body()
        qtype = _text_field(data, "qtype")
        question = _text_field(data, "question", required=False)
        skeleton = _text_field(data, "skeleton", required=False)
        evidence = data.get("evidence")
        if evidence is not None and not isinstance(evidence, list):
            raise ValueError("evidence 要数组或 null：null 是『还没检』，[] 是『检了没有』")
        params = _object_field(data, "params")
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    try:
        return as_json(tax_coverage.assess(qtype, question=question,
                                           evidence=evidence, skeleton=skeleton,
                                           params=params))
    except KeyError as e:
        return as_json({"error": str(e.args[0]) if e.args else "题型不存在",
                        "可选题型": sorted(tax_coverage.load()["题型"])}), 400
    except ValueError as e:
        return as_json({"error": str(e)}), 400


# ── 分析主线 ⑤⑥：计划、取证、成稿底稿 ────────────────────

@app.post("/api/analysis/plan")
def api_analysis_plan():
    """⑤ 分析计划：分几轮、每轮查什么、去哪个源。不联网。"""
    try:
        data = _json_body()
        question = _text_field(data, "question")
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    return as_json(tax_answer.build_plan(question))


def _gather_args(data: dict) -> tuple:
    question = _text_field(data, "question")
    at = _text_field(data, "at", required=False)
    at = check_iso_date(at, "at") if at else ""
    read_body = _bool_field(data, "read_body", True)
    check_citations = _bool_field(data, "check_citations", True)
    max_per_round = (None if data.get("max_per_round") is None
                     else _int_param(data, "max_per_round", 0, 1, 200))
    return question, at, read_body, check_citations, max_per_round


@app.post("/api/analysis/gather")
def api_analysis_gather():
    """⑤ 取证：按计划逐轮检索、抓正文、核引文，回定级后的依据清单。

    这一路会联网；部分源失败留在结果的 errors 里不抛，整条链路失败才回 502。
    与 /api/search 的区别是它带计划与定级，不是把几路结果平铺给界面。
    """
    try:
        question, at, read_body, check_citations, max_per_round = \
            _gather_args(_json_body())
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    try:
        return as_json(tax_answer.gather(question, at=at, read_body=read_body,
                                         max_per_round=max_per_round,
                                         check_citations=check_citations))
    except Exception as e:
        return as_json({"error": "分析检索失败：" + tax_http.short_reason(e)}), 502


@app.post("/api/analysis/answer")
def api_analysis_answer():
    """⑥ 成稿底稿：取证后再按角色分层，出主依据／其余法定依据／实务口径／待核线索。

    与 /api/analysis/gather 同样联网，参数一致；多出来的一步是 compose，
    它不写最终答案，只给模型照着组织文字的结构化底稿。
    """
    try:
        question, at, read_body, check_citations, max_per_round = \
            _gather_args(_json_body())
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    try:
        plan = tax_answer.gather(question, at=at, read_body=read_body,
                                 max_per_round=max_per_round,
                                 check_citations=check_citations)
        return as_json(tax_answer.compose(plan))
    except Exception as e:
        return as_json({"error": "分析检索失败：" + tax_http.short_reason(e)}), 502


# ── 输出模板 ─────────────────────────────────────────────

@app.get("/api/analysis/templates")
def api_analysis_templates():
    """成稿模板清单。键集合由 TEMPLATE_KEYS 定，正文从 references 那一份切。

    只回键与标题，正文按需取：十一个模板全文一次发过去会把首屏撑成一大段
    与当前题无关的说明。
    """
    sections = _template_sections()
    missing = [k for k, title in TEMPLATE_KEYS.items() if title not in sections]
    return as_json({
        "count": len(TEMPLATE_KEYS),
        "templates": [{"key": k, "title": t} for k, t in TEMPLATE_KEYS.items()],
        "missing": missing,
    })


@app.get("/api/analysis/templates/{key}")
def api_analysis_template(key):
    """单个模板正文。未知 key 回 404 并列出可选值；文件少一节回 500。"""
    if key not in TEMPLATE_KEYS:
        return as_json({"error": f"没有这个模板：{key}",
                        "可选": list(TEMPLATE_KEYS)}), 404
    title = TEMPLATE_KEYS[key]
    text = _template_sections().get(title, "")
    if not text:
        return as_json({"error": f"模板文件里缺这一节：{title}"}), 500
    return as_json({"key": key, "title": title, "text": text})


# ── 检查工具：类案、账套、稽查、受理、内控 ──────────────────

@app.post("/api/cases")
def api_cases():
    """类案台账：按主题与要素发检索式，过滤去重后回候选清单。

    shui5=true 才加税屋那一路；两路取数出口都在引擎里，这一层只透传参数。
    mode/order 的取值域由引擎校验，非法值在发请求前就回 400。
    """
    try:
        data = _json_body()
        topic = _text_field(data, "topic")
        elements = _list_field(data, "elements")
        mode = _text_field(data, "mode", required=False) or "exhaustive"
        pages = _int_param(data, "pages", 1, 1, 20)
        limit = _int_param(data, "limit", 10, 1, 100)
        order = _text_field(data, "order", required=False) or "relevance"
        as_of = _text_field(data, "as_of", required=False)
        shui5 = _bool_field(data, "shui5", False)
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    shui5_fetch = (lambda w: search_shui5(w, size=5)) if shui5 else None
    try:
        return as_json(tax_cases.collect(topic, elements, mode, pages, order,
                                         limit, as_of, shui5_fetch=shui5_fetch))
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    except Exception as e:
        return as_json({"error": "类案检索失败：" + tax_http.short_reason(e)}), 502


@app.post("/api/paper")
def api_paper():
    """中国税务报·网络报（数字报）：按日期取一天一版，或按关键词扫近 N 天。

    这一路不在聚合的六源名单里：聚合层按标题三元 Jaccard 去重，而数字报与
    中国税网对同一篇稿子常用两副标题（全题 vs 半题），进了聚合就会被错并。
    所以它是独立取数口——一天一版走 /api/paper 的 date 分支，关键词走
    keyword 分支；两个分支互斥，都给或都不给就 400。站点没有站内检索，
    keyword 分支靠逐日扫版面再本地比文，天越多越慢（默认 10 天）。
    """
    try:
        data = _json_body()
        keyword = _text_field(data, "keyword", required=False)
        date = _text_field(data, "date", required=False)
        edition = _int_param(data, "edition", 6, 1, 8)
        raw_eds = _list_field(data, "editions")
        days = _int_param(data, "days", 10, 1, 30)
        size = _int_param(data, "size", 6, 1, 30)
        date_from = _text_field(data, "date_from", required=False)
        date_to = _text_field(data, "date_to", required=False)
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    if bool(keyword) == bool(date):
        return as_json({"error": "keyword 与 date 二选一：看一天一版给 date，"
                                 "按关键词扫近 N 天给 keyword"}), 400
    # editions 给了就按给的那几版扫（数字报名义 8 版，栏目名逐日漂移，
    # 只扫第 6 版会漏掉别版上的税案稿）；没给沿用 edition 那一枚。
    eds = []
    for x in raw_eds:
        if not re.fullmatch(r"\d{1,2}", x):
            return as_json({"error": "editions 里每一项都要是 1~8 的数字，收到 %r" % (x,)}), 400
        if not 1 <= int(x) <= 8:
            return as_json({"error": "editions 只认 1~8 的版面号，收到 %r" % (x,)}), 400
        if int(x) not in eds:
            eds.append(int(x))
    try:
        if date:
            return as_json(tax_paper.fetch_edition(date, edition=edition))
        return as_json(tax_paper.search_paper(keyword, days=days, size=size,
                                              editions=tuple(eds or [edition]),
                                              date_from=date_from,
                                              date_to=date_to))
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    except Exception as e:
        return as_json({"error": "数字报送数失败：" + tax_http.short_reason(e)}), 502


@app.post("/api/ledger")
def api_ledger():
    """账套巡检：按选中规则比账上的数，出风险条目与判不动清单。纯本地，不联网。

    没给账套直接 400：这一层不拿题面推断账上的数（NeedsLedger 的原话带回）。
    """
    try:
        data = _json_body()
        ledger = _object_field(data, "ledger")
        if ledger is None:
            raise ValueError("缺少 ledger：没给账套就不巡检，这一层不拿题面推断账上的数")
        params = _object_field(data, "params")
        codes = _list_field(data, "codes")
        tolerance = _float_field(data, "tolerance", 0.0)
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    try:
        return as_json(tax_ledger.scan(ledger, params=params, codes=codes,
                                       tolerance=tolerance))
    except (tax_ledger.NeedsLedger, tax_ledger.Unresolved,
            tax_ledger.NotInTable, ValueError) as e:
        return as_json({"error": str(e)}), 400


@app.post("/api/inspection")
def api_inspection():
    """稽查模拟问询：按检查要点逐问出六字段单元与缺口。纯离线。"""
    try:
        data = _json_body()
        answers = _object_field(data, "answers")
        domains = _list_field(data, "domains")
        codes = _list_field(data, "codes")
        scenario = _text_field(data, "scenario", required=False)
        signal = _text_field(data, "signal", required=False)
        tolerance = _float_field(data, "tolerance", 0.0)
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    try:
        return as_json(tax_inspect.build(answers, domains, codes, scenario,
                                         signal, tolerance))
    except ValueError as e:
        return as_json({"error": str(e)}), 400


@app.get("/api/intake/blank")
def api_intake_blank():
    """出一张空白受理表，包在 document 里，改完可直接 POST /api/intake。"""
    return as_json({"document": tax_intake.blank()})


@app.post("/api/intake")
def api_intake():
    """多合同受理：合同清单、九维度覆盖、出处待核的抽取。纯离线。"""
    try:
        data = _json_body()
        document = _object_field(data, "document")
        if document is None:
            raise ValueError("缺少 document：受理报告要的是合同与判断单元那一份对象")
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    try:
        return as_json(tax_intake.intake(document))
    except (tax_intake.NeedsContracts, ValueError) as e:
        return as_json({"error": str(e)}), 400


@app.post("/api/reconcile")
def api_reconcile():
    """合同条款与履行记录对账，产出差异条目与证据缺口。纯离线。"""
    try:
        data = _json_body()
        document = _object_field(data, "document")
        if document is None:
            raise ValueError("缺少 document：对账要的是合同、边与判断单元那一份对象")
        confirmed = _list_field(data, "confirmed")
        dims = _list_field(data, "dims")
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    try:
        return as_json(tax_intake.reconcile(document, confirmed, dims))
    except (tax_intake.NeedsContracts, ValueError) as e:
        return as_json({"error": str(e)}), 400


@app.post("/api/controls")
def api_controls():
    """内控生成：把已确认缺口转成九要素制度文本。纯离线。

    diagnosis 可直传 /api/inspection 的整个输出、{"缺口": [...]} 或裸清单；
    三种形态由引擎归一，认不出时回 400 并说明该给的形态。
    """
    try:
        data = _json_body()
        diagnosis = data.get("diagnosis")
        if diagnosis is not None and not isinstance(diagnosis, (dict, list)):
            raise ValueError("diagnosis 要对象、数组或 null")
        assumptions = _list_field(data, "assumptions")
        links = _list_field(data, "links")
        codes = _list_field(data, "codes")
    except ValueError as e:
        return as_json({"error": str(e)}), 400
    try:
        return as_json(tax_control.build(diagnosis, assumptions, links, codes))
    except (tax_control.NeedsDiagnosis, ValueError) as e:
        return as_json({"error": str(e)}), 400


@app.get("/api/health")
def api_health():
    """健康检查顺带报出付费闸门状态。

    前端要在点按钮之前就知道"AI 解读"这次会不会花钱、能不能用，所以把闸门
    说明放在这里；否则只能等用户点下去、拿到 503 才知道功能没开。
    """
    cmd, why = tax_llm.channel()
    # build 是给桌壳判断「这个端口上跑的到底是不是本构建」用的：旧版本没有这枚键，
    # 那也算「不是本构建」，壳会另起一台，而不是把旧页面当新页面开出来。
    from taxweb.page_css import fingerprint
    return as_json({"status": "ok", "build": fingerprint(),
                    "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "paid_llm": {"enabled": bool(cmd), "explanation": why}})


# ── 服务端装配的新页面（3.64.4）：`/ui` 与它的片段路由 ─────────────────────────
#
# 与上面那些 API 的区别只在交付物：那边交 JSON，这边交 HTML 片段。取数一律复用
# 既有名字（`search_tax`、`fetch_detail`、`_download_and_extract`、
# `search_interpretations`、`_search_web_broad`、`fetch_article_body`），校验话术与
# 状态码档位沿用同一套载体约定（`_TupleRoute` 把元组拆成真状态码）。`taxweb.ui`
# 一律在函数体里延迟 import，理由与 `/` 那枚路由相同：命令行与 MCP 两端都 import
# 本模块，不该为一次页面请求付 fasthtml 的导入成本。

# WebView2 按 URL 缓存本地页与 CSS；改完样式这边还是老样子，是这一层最难查的
# 故障。本地装配页的内容随进程里的模块走，没有「几分钟内不会变」的理由。
_NO_STORE = {"Cache-Control": "no-store"}


@app.get("/ui")
def ui_page():
    from fastapi.responses import HTMLResponse
    from taxweb import ui

    quick, _status = _run(api_quick_tax_types)
    return HTMLResponse(ui.page_html(quick or []),
                        media_type="text/html; charset=utf-8",
                        headers=_NO_STORE)


@app.get("/ui/quick")
def ui_quick(all: str = ""):
    """快捷税种那一行本身。「展开其余 N 项」换的是这一行，不动页面别处。

    清单与引导第二步共用同一支 `api_quick_tax_types`（整份由归类词表渲），这里只是
    换个铺法：首屏 18 枚税种、展开连横切专题一起给。
    """
    from fastapi.responses import HTMLResponse
    from taxweb import ui

    quick, _status = _run(api_quick_tax_types)
    return HTMLResponse(ui.render(ui.quick_tax_row(quick or [],
                                                   expanded=bool(all))),
                        media_type="text/html; charset=utf-8",
                        headers=_NO_STORE)


@app.get("/ui.css")
def ui_css():
    from fastapi.responses import Response
    from taxweb import ui
    return Response(ui.css_text(), media_type="text/css; charset=utf-8",
                    headers=_NO_STORE)


@app.post("/ui/results")
def ui_results():
    from fastapi.responses import HTMLResponse
    from taxweb import ui
    data = _ui_payload()
    keyword = str(data.get("keyword") or "").strip()
    if not keyword:
        # 留空点搜索是读者做得出的动作，这一档不能回 400：htmx 默认不交换 4xx
        # 响应，画面纹丝不动。交回一段中文提示（不是接口层的 `keyword required`
        # ——那句是给脚本看的），状态码 200。`/api/search` 那一侧仍回 400。
        return HTMLResponse(ui.render(ui.empty_keyword_fragment()),
                            media_type="text/html; charset=utf-8",
                            headers=_NO_STORE)
    out = _search_core(data)
    body, status = out if isinstance(out, tuple) else (out, 200)
    if status != 200:
        # 读者从主结果面板发起、筛选值写错这一档：交回 HTML 片段，别让 JSON 4xx
        # 进 `#uiResults` 这个 htmx 交换目标（默认 responseHandling 不交换 4xx，
        # 画面会冻住）。与 `ui_guide_search` 同一口径——原话进片段，状态码 200。
        err = body.get("error") if isinstance(body, dict) else str(body)
        return HTMLResponse(
            ui.render(ui.results_fragment(
                {"keyword": keyword, "result": {"_error": err}})),
            media_type="text/html; charset=utf-8", headers=_NO_STORE)
    _filters_memo_save(keyword, data)
    return HTMLResponse(ui.render(ui.results_fragment(body)),
                        media_type="text/html; charset=utf-8",
                        headers=_NO_STORE)




def _modal_error(message):
    """弹窗缺参档的统一出口：200 + 弹窗外壳片段（htmx 不交换 4xx，见 ui.py）。"""
    from fastapi.responses import HTMLResponse
    from taxweb import ui
    return HTMLResponse(ui.render(ui.modal_error_fragment(message)),
                         media_type="text/html; charset=utf-8", headers=_NO_STORE)


@app.get("/ui/modal")
def ui_modal(kind: str = "", id: str = "", url: str = "", title: str = "",
             source: str = "", tab: str = "law", province: str = "",
             question: str = ""):
    """弹窗骨架 + 当前那一页的正文，一次交一整张卡。

    四枚标签的取数各走各的路由（`/ui/modal/interp|ai|web`），但**交回的形状都是整张
    卡**：标签条不随正文被换掉，读者才切得回来。`kind` 与那三档缺参留着真状态码——
    那是手打 URL 才碰得到的形状，点不出错。
    """
    from fastapi.responses import HTMLResponse
    from taxweb import ui
    if kind not in ("npc", "article"):
        return _modal_error("kind 只认 npc 或 article，收到的是 %r" % kind)
    if kind == "npc" and not id.strip():
        return _modal_error("NPC 条目要带 id")
    if kind == "article" and not (url.strip() or title.strip()):
        return _modal_error("这一档要带 url 或 title")
    return HTMLResponse(ui.render(ui.modal_fragment(
        kind, ident=id, url=url, title=title, source=source, tab=tab,
        province=province, question=question)),
        media_type="text/html; charset=utf-8", headers=_NO_STORE)


@app.get("/ui/blank")
def ui_blank():
    # 关闭弹窗＝交一只空容器。不写一行 JS，也不把 DOM 状态留在客户端。
    # 装配交给 taxweb.ui：本模块没 import fasthtml，直跑时也不该为这一枚路由付它。
    from fastapi.responses import HTMLResponse
    from fasthtml.common import Div
    from taxweb.ui import render
    return HTMLResponse(render(Div(id="uiModal")),
                        media_type="text/html; charset=utf-8",
                        headers=_NO_STORE)


@app.get("/ui/modal/interp")
def ui_modal_interp(kind: str = "npc", id: str = "", url: str = "",
                    title: str = "", source: str = "", province: str = ""):
    """官方解读那一页。省份只在这一页真起作用（后端按省份换检索站点）。"""
    from fastapi.responses import HTMLResponse
    from taxweb import ui
    if not title.strip():
        return _modal_error("title 不能为空")
    return HTMLResponse(ui.render(ui.modal_fragment(
        kind, ident=id, url=url, title=title, source=source, tab="interp",
        province=province.strip())), media_type="text/html; charset=utf-8",
        headers=_NO_STORE)


@app.get("/ui/modal/web")
def ui_modal_web(kind: str = "npc", id: str = "", url: str = "",
                 title: str = "", source: str = "", province: str = ""):
    """相关网页那一页：实务站点按标题查，不依赖条目号。"""
    from fastapi.responses import HTMLResponse
    from taxweb import ui
    if not title.strip():
        return _modal_error("title 不能为空")
    return HTMLResponse(ui.render(ui.modal_fragment(
        kind, ident=id, url=url, title=title, source=source, tab="web",
        province=province.strip())), media_type="text/html; charset=utf-8",
        headers=_NO_STORE)


@app.get("/ui/modal/ai")
def ui_modal_ai(id: str = "", title: str = "", question: str = ""):
    """AI 解读那一页的**说明**：只报闸门状态与代价，不生成。

    这一步花的是使用者自己账号的额度，挂在 GET 上等于一次误刷新一次计费，
    所以这一支只渲说明与按钮，POST 那支才调模型。
    """
    from fastapi.responses import HTMLResponse
    from taxweb import ui
    if not id.strip():
        return _modal_error("NPC 条目要带 id")
    return HTMLResponse(ui.render(ui.modal_fragment(
        "npc", ident=id, title=title, tab="ai", question=question)),
        media_type="text/html; charset=utf-8", headers=_NO_STORE)


@app.post("/ui/modal/ai")
def ui_modal_ai_run(id: str = "", title: str = "", question: str = ""):
    """真生成。取数与话术一律复用 `api_ai_interpret`，面板不另立一套判据。"""
    from fastapi.responses import HTMLResponse
    from taxweb import ui
    if not id.strip():
        return _modal_error("NPC 条目要带 id")
    body, status = _run(api_ai_interpret, {}, {"keyword": question}, id)
    text = ""
    error = ""
    if status == 200 and isinstance(body, dict):
        text = str(body.get("interpretation") or "")
        title = title or str(body.get("law_title") or "")
    else:
        error = str((body.get("error") if isinstance(body, dict) else body)
                    or "生成失败")
    return HTMLResponse(ui.render(ui.modal_fragment(
        "npc", ident=id, title=title, tab="ai", question=question,
        ai_text=text, ai_error=error)), media_type="text/html; charset=utf-8",
        headers=_NO_STORE)


def _ui_payload():
    """`/ui/results` 的入参归一：HTMX 表单发的是 URL 编码键值对，不是 JSON。

    归一到与 `POST /api/search` 同形的 dict，两个入口共用同一套校验——否则同一份
    筛选参数会有两套取值口径。表单里 `exact` 这类勾选框不勾时整个键不提交，
    与 JSON 侧缺键同义，所以不补 False。
    """
    raw = request.get_json(silent=True)
    if isinstance(raw, dict):
        return raw
    pairs = request.form.items()
    if pairs:
        data = dict(pairs)
        if data.get("exact") in ("on", "true", "1"):
            data["exact"] = True
        return data
    return {}


# ── /ui 的三块面板：智能引导、算式展开、分析工作台（3.64.5）────────────
#
# 这批路由只做三件事：把表单/查询收成 payload、在 `json_body` 里调**既有** handler、
# 把返回的结构交给 `taxweb.ui_panels` 渲成片段。校验与话术一律留在 handler 那一侧——
# 面板另写一套判据就等于给同一件事两个出口（3.63.0 换载体那轮立过的纪律）。

#: 工作台每一步对应的既有 handler。URL 里那一段就是键名，白名单兼路由表。
_WB_STEPS = {
    "classify": api_classify, "coverage": api_coverage, "plan": api_analysis_plan,
    "gather": api_analysis_gather, "answer": api_analysis_answer,
    "cases": api_cases, "paper": api_paper,
    "law-info": api_detail, "law-text": api_text,
    "law-interp": api_interpretations, "law-related": api_web_related,
}

#: 五组检查工具，与 `ui_panels.WB_TOOLS` 同一批名字（SKILL ⑥ 的模块线名逐字一致）。
_WB_TOOLS = {"ledger": api_ledger, "inspection": api_inspection,
             "intake": api_intake, "reconcile": api_reconcile,
             "controls": api_controls}


def _panel_html(fragment, status: int = 200):
    from fastapi.responses import HTMLResponse
    from taxweb import ui_panels as panels

    # 三块面板同走 _NO_STORE（2026-12-05 补）：整页与 /ui.css 上有，面板片段此前
    # 没有——同一个 WebView2 按 URL 缓存本地页的病，片段这面同样会命中。
    return HTMLResponse(panels.render(fragment), status_code=status,
                        media_type="text/html; charset=utf-8",
                        headers=_NO_STORE)


def _panel_error(text, step: str = ""):
    """一句校验话术渲进片段，不留在 JSON 里。

    htmx 2.0.7 的默认 `responseHandling` 是 `[45]..`→不换屏（这一版实测），
    所以「读者的输入不对」这一档若回真状态码，页面会一声不响——旧页面是把
    「缺少参数：…」印在输出区的。这一支一律 200＋把服务端原话渲进容器；
    真状态码只留给调用方写错的口子（非法 JSON 路由这类读者的输入压根到不了），
    不留给认不出的步骤名、slot、工具名——那三档 3.66.20／3.66.41／3.66.43 已改走
    200 片段。`/api/*` 一侧状态码照旧。
    """
    from taxweb import ui_panels as panels

    return _panel_html(panels.wb_result_fragment(step, {"error": text}))


def _panel_state(skip: str = "step") -> dict:
    """查询串里的键值对收成面板状态；`skip` 那枚是步骤名本身，不进状态。"""
    out = {}
    for key, val in request.args.items():
        if key and key != skip:
            out[key] = val
    return out


def _panel_form() -> dict:
    """表单正文优先；HTMX 的 GET 那一支把值挂在查询串上，这里一并收。"""
    raw = request.get_json(silent=True)
    if isinstance(raw, dict):
        return raw
    data = dict(request.form.items())
    for key, val in request.args.items():
        data.setdefault(key, val)
    return data


def _run(handler, payload=None, args=None, *hargs):
    """换正文调既有 handler，元组档位拆成真状态码，交回 (正文, 状态)。"""
    with json_body(payload or {}, args):
        out = handler(*hargs)
    return out if isinstance(out, tuple) else (out, 200)


@app.get("/ui/guide")
def ui_guide():
    from taxweb import ui_panels as panels

    step = request.args.get("step", "user_type") or "user_type"
    quick, _status = _run(api_quick_tax_types)
    return _panel_html(panels.guide_fragment(step, _panel_state(), quick or ()))



@app.post("/ui/filter/recall")
def ui_filter_recall():
    """/ui/filter/recall：按检索词读回会话里记下的那组筛选，回填筛选栏。

    htmx 交换目标：「恢复上一组筛选」按钮。没记过／keyword 空都回 200 HTML
    （htmx 不交换 4xx，错误也折进片段，口径同 3.66.8/10/47）。
    """
    from taxweb import ui
    from fastapi.responses import HTMLResponse
    data = _ui_payload()
    keyword = str(data.get("keyword", "")).strip()
    if not keyword:
        frag = ui.filters_recall_fragment(None, "")
        return HTMLResponse(ui.render(frag), media_type="text/html; charset=utf-8")
    memo = _filters_memo_get(keyword)
    frag = ui.filters_recall_fragment(memo, keyword)
    return HTMLResponse(ui.render(frag), media_type="text/html; charset=utf-8")

@app.get("/ui/guide/search")
def ui_guide_search():
    from taxweb import ui as u
    from taxweb import ui_panels as panels

    state = _panel_state("")
    data = {"keyword": panels.guide_keyword(state)}
    data.update(panels.guide_filters(state))
    out = _search_core(data)
    body, status = out if isinstance(out, tuple) else (out, 200)
    if status != 200:
        # 引导那一路是点出来的：原话交回片段，别拿 4xx 让 htmx 哑掉。
        return _panel_html(u.results_fragment(
            {"keyword": data["keyword"],
             "result": {"_error": body.get("error") if isinstance(body, dict)
                        else str(body)}}))
    return _panel_html(u.results_fragment(body))


def _calc_state():
    """面板表单 → (骨架清单, 限制句, 选中下标, 表单)。

    删一行不是「把那一行清空」：后面各档整体上移一格、末行清空、行数减一，与旧页
    同判据。加一档只把行数加一——空行交给引擎当成没填，页面不替用户填零。
    """
    from taxweb import ui_panels as panels

    form = _panel_form()
    skels, note = panels.calc_skeletons(_run(api_calc_skeletons)[0])
    try:
        picked = int(str(form.get("picked") or "0").split(",")[0] or 0)
    except ValueError:
        picked = 0
    picked = max(0, min(picked, max(len(skels) - 1, 0)))
    form["picked"] = str(picked)
    add = str(form.get("add") or "")
    if add.isdigit():
        form["n%s" % add] = str(int(form.get("n%s" % add) or 1) + 1)
    m = re.match(r"^(\d+)_(\d+)$", str(form.get("drop") or ""))
    if m and skels:
        idx, dead = m.group(1), int(m.group(2))
        spec = (skels[picked].get("参数") or [])
        cols = len((spec[int(idx)].get("列") or [])) if idx.isdigit() \
            and int(idx) < len(spec) else 0
        count = int(form.get("n%s" % idx) or 1)
        for r in range(dead + 1, count):
            for c in range(cols):
                form["r%s_%d_c%d" % (idx, r - 1, c)] = form.get(
                    "r%s_%d_c%d" % (idx, r, c), "")
        for c in range(cols):
            form.pop("r%s_%d_c%d" % (idx, count - 1, c), None)
        if count > 1:
            form["n%s" % idx] = str(count - 1)
    return skels, note, picked, form


@app.get("/ui/calc")
def ui_calc():
    from taxweb import ui_panels as panels

    skels, note, picked, form = _calc_state()
    return _panel_html(panels.calc_view(skels, note, picked, form))


@app.post("/ui/calc")
def ui_calc_run_panel():
    from taxweb import ui_panels as panels

    skels, note, picked, form = _calc_state()
    payload = panels.calc_payload(form, skels)
    body, status = _run(api_calc_run, payload)
    result = dict(body) if isinstance(body, dict) else {"error": str(body)}
    if status != 200:
        result.setdefault("error", "算式没跑通")
    result.setdefault("限制", note or "")
    # 缺参数、少填一列都是读者填得出的形状 ⇒ 200 渲片段；状态码留在 /api/calc。
    return _panel_html(panels.calc_view(skels, note, picked, form, result))


@app.get("/ui/panel/close")
def ui_panel_close(slot: str = ""):
    # 关面板＝把那只槽位换回空容器。折叠态不留在浏览器里，也就不必在样式里维护一枚
    # 类的开合——片段每次都是整段替换。
    from fasthtml.common import Div, P

    if slot not in ("guideSlot", "calcSlot", "wbSlot"):
        return _panel_html(
            Div(P("slot 只认 guideSlot、calcSlot、wbSlot，收到的是 %r" % slot,
                  cls="meta-note"), cls="empty-state"))
    return _panel_html(Div(id=slot))


@app.get("/ui/wb")
def ui_wb():
    from taxweb import ui_panels as panels

    state = _panel_state("")
    # 模板那一栏要显示标题而不是键名，还要在 pane 打开时就把「缺哪几节」写出来——
    # 旧页是取回清单后直接渲 title，缺节时连首份正文都不自动载入。清单走的是同一个
    # handler（`_run` 换正文），不在面板里重抄一遍 TEMPLATE_KEYS 的切分口径。
    listing, _status = _run(api_analysis_templates)
    return _panel_html(panels.wb_fragment(
        state.get("pane") or "analysis", state,
        listing.get("templates") or list(TEMPLATE_KEYS),
        template_missing=listing.get("missing") or []))


# @app.get("/ui/wb/example")
# def ui_wb_example(tool: str = ""):
#     from taxweb import ui_panels as panels
#
#     if tool not in _WB_TOOLS:
#         return as_json({"error": "工具只认 %s，收到的是 %r"
#                         % ("、".join(sorted(_WB_TOOLS)), tool)}), 400
#     return as_json({"tool": tool, "body": panels.example_body(tool)})


# @app.get("/ui/wb/blank-intake")
# def ui_wb_blank_intake():
#     body, status = _run(api_intake_blank)
#     return as_json(body), status


@app.post("/ui/wb/{step}")
def ui_wb_step(step: str):
    """分析主线、类案、报纸、检查工具、模板与法规页共用这一支。

    `step` 是白名单不是自由路径：认不出的取值 400 列出可选，不给 URL 留一条能撞进
    别的路由的口子。
    """
    from taxweb import ui_panels as panels

    form = _panel_form()
    if step == "carry":
        # 旧页 `wbUseResults` 吃的是浏览器内存里的 lastResults。这一版没有那份内存：
        # 改成按表单带回来的条件**现跑一轮**，并把这件事写在页上——现跑的这一轮
        # 未必等于屏幕上那一批（筛选改了、或中间又搜过一次）。
        keyword = str(form.get("keyword") or "").strip()
        if not keyword:
            return _panel_error("先在页首搜一轮，或把检索词填在这里——"
                                "面板不记浏览器状态，带不出你屏幕上那一批。")
        out = _search_core(dict(form, keyword=keyword))
        body, status = out if isinstance(out, tuple) else (out, 200)
        if status != 200:
            # 筛选值写错这一档 `_search_core` 交回的是错误正文，不是检索结果：
            # 原话渲进面板，别把它当成「没查到」。
            return _panel_html(panels.carry_fragment(body))
        return _panel_html(panels.carry_fragment(body or {}))
    if step == "chain":
        # 旧页 `wbFeedControls`：把稽查问询的整个输出放进内控生成的 diagnosis。
        # 两枚引擎都纯离线，所以「链一次」就是同一份请求体先跑问询、再把它的输出
        # 原样塞进 diagnosis 跑内控——不替读者摘「证据缺口」，那是引擎自己的活。
        raw = str(form.get("body") or "").strip()
        try:
            payload = json.loads(raw) if raw else {}
        except ValueError:
            return _panel_error("请求体不是合法 JSON，检查一下花括号与逗号。")
        if not isinstance(payload, dict):
            return _panel_error("请求体要是一个 JSON 对象")
        first, _s1 = _run(api_inspection, payload)
        if not isinstance(first, dict) or "error" in first:
            return _panel_html(panels.chain_fragment(first, {}))
        second, _s2 = _run(api_controls, {"diagnosis": first})
        return _panel_html(panels.chain_fragment(first, second))
    if step == "tool":
        tool = str(form.get("tool") or "").strip()
        if tool not in _WB_TOOLS:
            # 工具下拉 `_sel` 的 option 由 WB_TOOLS 生成，合法值永远在下拉里；写错这一档
            # 只手改表单碰得到——但出口形状与同段另外两支同口径：200 把原话渲进结果区，
            # 不回 JSON 400 让「运行」按钮冻屏（3.66.43；与 3.66.41 slot 写错档同一判据）。
            return _panel_html(panels.wb_result_fragment(
                "tool", {"error": "工具只认 %s，收到的是 %r"
                         % ("、".join(sorted(_WB_TOOLS)), tool),
                         "可选": sorted(_WB_TOOLS), "_tool": tool}))
        payload = panels.wb_payload("tool", form)
        if not isinstance(payload, dict):
            payload = {"__bad__": payload}
        if payload.get("__bad__") is not None:
            return _panel_html(panels.wb_result_fragment(
                "tool", {"error": "请求体不是合法 JSON，检查一下花括号与逗号。",
                         "_tool": tool}))
        body, status = _run(_WB_TOOLS[tool], payload)
        if isinstance(body, dict):
            body = dict(body, _tool=tool)
        return _panel_html(panels.wb_result_fragment("tool", body))
    if step == "template":
        key = str(form.get("key") or "").strip()
        body, status = _run(api_analysis_template, {}, None, key)
        return _panel_html(panels.wb_result_fragment("template", body))
    if step not in _WB_STEPS:
        # 读者在步骤输入框里敲错步骤名会撞到这一档（不是手打 URL 的口子）⇒
        # 200 把原话渲进结果区，与 law- 分支「法规页要带条目号」同口径（3.66.20）。
        return _panel_html(panels.wb_result_fragment(
            step, {"error": "没有这一步：%s（可选：%s）"
                   % (step, "、".join(sorted(_WB_STEPS)))}))
    handler = _WB_STEPS[step]
    if step.startswith("law-"):
        law_id = str(form.get("law_id") or "").strip()
        if not law_id:
            # 输入框留空点按钮就会碰到这一档 ⇒ 200 把原话渲进结果区。
            return _panel_html(panels.wb_result_fragment(
                step, {"error": "法规页要带条目号"}))
        payload = panels.wb_payload(step, form)
        body, status = _run(handler, payload, {"keyword": payload.get("keyword", "")},
                            law_id)
        return _panel_html(panels.wb_result_fragment(step, body))
    body, status = _run(handler, panels.wb_payload(step, form))
    return _panel_html(panels.wb_result_fragment(step, body))


def _force_utf8_console():
    """让 Windows 控制台跟着 Python 走 UTF-8。

    本服务的输出固定用 UTF-8（见下面 __main__ 里的 reconfigure）。但 Windows
    控制台默认代码页是 936，UTF-8 字节按 936 解释就是乱码——所以先把控制台
    代码页也切成 65001。

    好处是 `python scripts\\tax_server.py` 在哪个终端里跑都能正常显示中文，
    启动脚本不必再套一层 `cmd /k "chcp 65001 && ..."`（那种嵌套引号在 bat 里
    既难写又难验）。
    """
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except Exception:
        pass                      # 没有真实控制台（管道/重定向）时忽略


if __name__ == "__main__":
    _force_utf8_console()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass                      # 容器里 stdout 是管道时可能不支持重配
    print("\n  [tax-analysis-skill] API Server")
    print(f"  监听 {BIND_HOST}:{PORT}")
    # 打印出来的地址一律写 127.0.0.1，不写 localhost：这一路是 pywebview 与探针
    # 共用的入口，主机名解析成什么由系统 hosts 说了算，指成 ::1 就连不上。
    print(f"  本机 http://127.0.0.1:{PORT}    新装配页 /ui（旧页 /）")
    if BIND_HOST not in ("127.0.0.1", "localhost"):
        print(f"  局域网 http://<本机IP>:{PORT}")
        print("  注意：已监听所有网卡，同网段设备都能访问，且会用本机 IP 去抓外部站点")
    print("  POST /api/search")
    print("  GET  /api/text/<id>")
    print("  GET  /api/interpretations/<id>")
    print()
    app.run(host=BIND_HOST, port=PORT, debug=False)
