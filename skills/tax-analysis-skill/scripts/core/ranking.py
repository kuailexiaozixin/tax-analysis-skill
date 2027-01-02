#!/usr/bin/env python3
"""源内相关性分层排序单一权威（纯函数、零 I/O）。

设计原则：
  - 只做本地相关度分层（relevance）排序；不含日期排序，日期也不作为同层 tie-break；
  - 相关性内部五档分层（RELEVANCE_TIERS）：标题全词元 > 标题部分 > 字段全词元 > 字段部分 > 未命中；
    层内按命中词元数 → 标题贴合度 → 账号分级（仅 tie-break）→ 原始位次稳定收口；
  - 官方排序现状（2026-12-27 实测）：ctaxnews 官方接口唯一有效排序参数为
    sort=date（发布时间降序；relevance/orderbypubtime 等值官方 500 不可用）；
    shui5 / wechat 官方搜索接口无任何排序参数。
    ctaxnews 的 date 档为「官方透传排序」：取数时向官方接口追加 &sort=date，
    由官方完成排序，本地仅去重与截断、保留官方顺序（apply_rank_and_limit(ordered=True)），
    不属于本地排序键，也不进入 SORT_CHOICES；
  - 历史互动指标排序（reads/shares/favorites/likes/loves）已移除：
    三源官方均不支持这些排序，行数据中亦无对应指标字段（2026-12-27 复核），
    保留只会形成「可选中但永远退化」的假控件；
  - 先排序、后截断：各源在页内 JS 交回全量候选，由本模块统一处理之后再按 -n 截断；
  - 只依赖各源已有行字段（title/doc_no/snippet/summary/account 等），不新增上游请求；
  - 相关度打分前剥除站点高亮 HTML 标签（只剥不改写行），与聚合层 strip_html_tags_in_row 同口径，
    避免逐字切碎的高亮标签把连续词元打散、拉低相关度档位与标题贴合度。
"""
from __future__ import annotations

import re
from typing import Any

__all__ = [
    "SORT_CHOICES", "RELEVANCE_TIERS", "ACCOUNT_TIERS",
    "query_terms", "strip_html_tags", "relevance_band", "relevance_tier", "title_gap",
    "account_tier", "rank_rows", "exact_hits",
    "dedup_title_date", "truncation_loss", "apply_rank_and_limit",
]

SORT_CHOICES = ("relevance",)
RELEVANCE_TIERS = ("title_exact", "title_partial", "field_exact", "field_partial", "no_hit")
ACCOUNT_TIERS = ("official", "media", "practice", "unknown")

# 非标题检索字段（各源字段别名统一在此，源内不另立口径）
_FIELD_KEYS = (
    "doc_no", "doc_num", "document_number", "label", "category", "column",
    "snippet", "summary", "source_name", "account", "tax_type", "tax_types",
)
_CONTENT_KEYS = ("summary", "snippet")
_ACCOUNT_RANK = {name: i for i, name in enumerate(ACCOUNT_TIERS)}
_ACCOUNT_OFFICIAL = (
    "国家税务总局", "中国税务报", "中国税务", "财政部", "中国政府网", "12366",
    "省税务局", "市税务局", "区税务局", "县税务局", "新华社", "人民日报",
    "央视新闻", "经济日报", "国务院", "人大", "最高法", "最高人民检察院",
    "司法部", "税务总局",
)
_ACCOUNT_MEDIA = (
    "第一财经", "财新", "证券时报", "中国证券报", "上海证券报", "经济观察报",
    "每日经济新闻", "21世纪经济报道", "澎湃新闻", "界面新闻", "新华网", "人民网",
    "中国财经报", "法制日报", "中国税务杂志", "税务研究", "中国法学", "财会研究",
    "普华永道", "德勤", "安永", "毕马威", "立信", "天职国际", "致同",
    "大华", "大信", "中汇", "金杜", "中伦", "君合", "方达", "德恒",
    "律师事务所", "会计师事务所", "税务师事务所", "研究院", "学术论文",
)
_WS_RE = re.compile(r"\s+")
_HTML_TAG_RE = re.compile(r"<[^>]*>")
_TITLE_GENERIC = ("中华人民共和国",)


def query_terms(keyword: str) -> list[str]:
    """检索词元切分：空白分词，服务于本地相关性打分。

    与 scripts.fetch.query_terms（召回用）口径刻意不同：召回层会把中文无空格
    整串按税种名拆成可查词（如「消费税征收环节」→ 消费税 + 征收环节），
    打分层保持空白切分以对齐标题实际形态；整串标题（如法规全名）按原串算全命中。
    """
    return [t for t in _WS_RE.split(str(keyword or "").strip()) if t]


def strip_html_tags(value: str) -> str:
    """剥除站点高亮标签（如「<span>增</span><span>值</span><span>税</span>」），只剥标签不剥内容。

    与 scripts.aggregate.aggregator.strip_html_tags_in_row 同口径；源内相关度打分只剥不改写行，
    否则逐字切碎的高亮标签会把连续检索词打散，相关度档位/贴合度被低估、相关法被无关法反超。"""
    return _HTML_TAG_RE.sub("", str(value or ""))


def _field_text(row: dict) -> str:
    parts = []
    for k in _FIELD_KEYS:
        v = row.get(k)
        if isinstance(v, (list, tuple)):
            parts.append(" ".join(map(str, v)))
        elif v:
            parts.append(str(v))
    return strip_html_tags(" ".join(parts)).lower()


def _title_lower(row: dict) -> str:
    return strip_html_tags(str(row.get("title") or "")).lower()


def relevance_band(row: dict, terms: list[str] | None = None, keyword: str = "") -> int:
    """相关度档位（越大越相关）：4 标题全命中 / 3 标题部分 / 2 字段全命中 / 1 字段部分 / 0 未命中。"""
    ts = query_terms(terms) if isinstance(terms, str) else (
        terms if terms is not None else query_terms(keyword))
    if not ts:
        return 0
    title = _title_lower(row)
    th = sum(1 for t in ts if t.lower() in title)
    if th == len(ts):
        return 4
    if th:
        return 3
    field = _field_text(row)
    fh = sum(1 for t in ts if t.lower() in field)
    if fh == len(ts):
        return 2
    return 1 if fh else 0


def relevance_tier(row: dict, terms: list[str] | None = None, keyword: str = "") -> str:
    """相关性分层名（与 relevance_band 一一对应，便于评测与诊断）。"""
    return RELEVANCE_TIERS[4 - relevance_band(row, terms, keyword)]


def title_gap(row: dict, terms: list[str] | None = None, keyword: str = "") -> int:
    """标题贴合度（小=更贴合）：剥通用冠名与词元后的剩余长度，与 aggregator._title_gap 同口径。"""
    ts = query_terms(terms) if isinstance(terms, str) else (
        terms if terms is not None else query_terms(keyword))
    if not ts:
        return 999
    title = _title_lower(row)
    if not all(t.lower() in title for t in ts):
        return 999
    for generic in _TITLE_GENERIC:
        title = title.replace(generic.lower(), "")
    for t in sorted(ts, key=len, reverse=True):
        title = title.replace(t.lower(), "")
    return len(title.strip())


def _content_text(row: dict) -> str:
    """正文摘要/片段文本：用于识别营销标题下的真实内容贴合度。"""
    return strip_html_tags(" ".join(str(row.get(k) or "") for k in _CONTENT_KEYS)).lower()


def account_tier(row: dict) -> str:
    """公众号来源分级（政府机关/权威媒体/专业机构与学术期刊优先，仅作同档 tie-break）。"""
    acct = str(row.get("account") or "").strip()
    if not acct:
        return "unknown"
    if any(k in acct for k in _ACCOUNT_OFFICIAL):
        return "official"
    if any(k in acct for k in _ACCOUNT_MEDIA):
        return "media"
    return "practice"


def rank_rows(rows: list[dict], keyword: str = "", sort: str = "relevance") -> list[dict]:
    """源内本地排序：先排序、后截断（截断由各源在调用本函数之后自行执行）。

    sort 仅接受 relevance（SORT_CHOICES 单档）：五档相关性分层 → 命中词元数
      → 标题贴合度 → 账号分级 → 原始位次。
    不含日期排序，且日期不参与任何 tie-break；官方 date 档走 ordered=True 的
    透传路径（apply_rank_and_limit），不经本函数。
    """
    if sort not in SORT_CHOICES:
        raise ValueError(f"不支持的 sort={sort!r}，须为 {SORT_CHOICES} 之一")
    items = list(rows)
    terms = query_terms(keyword)
    if not terms:
        return items

    def key(pair):
        pos, row = pair
        title = _title_lower(row)
        th = sum(1 for t in terms if t.lower() in title)
        field = _field_text(row)
        fh = sum(1 for t in terms if t.lower() in field)
        band = relevance_band(row, terms)
        gap = title_gap(row, terms)
        acct = _ACCOUNT_RANK.get(account_tier(row), 3)
        content = _content_text(row)
        ch = sum(1 for t in terms if t.lower() in content)
        # 内容贴合度优先于营销式标题命中：摘要/片段全词元命中时给予强加权
        score = band + (5 if ch and ch == len(terms) else (2 if ch else 0))
        return (-score, -th, -fh, -ch, gap, acct, pos)

    return [row for _, row in sorted(enumerate(items), key=key)]


def exact_hits(rows: list[dict], keyword: str) -> int:
    """标题命中条数（全部词元共现；单词元等价于 title.includes(keyword)）。"""
    terms = query_terms(keyword)
    if not terms:
        return 0
    return sum(1 for r in rows if all(t.lower() in _title_lower(r) for t in terms))


def dedup_title_date(rows: list[dict]) -> list[dict]:
    """按 (标题归一, 日期) 去重，保留首次出现；无日期时仅按标题归一去重。"""
    from scripts.core.normalize import clean_date
    seen, out = set(), []
    for r in rows:
        title = _WS_RE.sub("", str(r.get("title") or "")).lower()
        if not title:
            out.append(r)
            continue
        date_s = clean_date(r.get("date") or "", require_full=True)
        key = (title, date_s)
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def truncation_loss(kept: list[dict], dropped: list[dict], keyword: str) -> dict:
    """截断损失统计：被 -n 截掉的条数与其间标题命中条数。"""
    return {"dropped": len(dropped), "dropped_title_hits": exact_hits(dropped, keyword)}


def apply_rank_and_limit(data: dict[str, Any], keyword: str, sort: str = "relevance",
                         n: int = 0, dedup: bool = True, ordered: bool = False) -> dict[str, Any]:
    """对源返回的候选统一去重 → 排序 → 截断，并补齐 exactHits/candidates/truncation_loss。

    本函数是各源 search/doc 模式的唯一排序与截断出口；data["rows"] 在调用前必须是
    截断前的全量候选（页内 JS 不得先 slice）。
    ordered=True：官方透传排序（如 ctaxnews sort=date，官方接口已完成排序），
    只去重与截断、保留上游官方顺序，不做本地重排；sort 原样写入 data["sort"]。
    """
    if not ordered and sort not in SORT_CHOICES:
        raise ValueError(f"不支持的 sort={sort!r}，须为 {SORT_CHOICES} 之一")
    rows = list(data.get("rows") or [])
    if dedup:
        rows = dedup_title_date(rows)
    ranked = rows if ordered else rank_rows(rows, keyword, sort)
    taken = ranked[:n] if n > 0 else list(ranked)
    dropped = ranked[len(taken):]
    data["rows"] = taken
    data["candidates"] = len(ranked)
    data["exactHits"] = exact_hits(ranked, keyword)
    data["returned"] = len(taken)
    data["sort"] = sort
    data["truncation_loss"] = truncation_loss(taken, dropped, keyword)
    data.setdefault("capped", False)
    if dropped:
        data["capped"] = True
        warnings = data.setdefault("warnings", [])
        if not any(w.get("code") == "limit_cap" for w in warnings):
            warnings.append({"code": "limit_cap", "message": f"已按 -n 截取前 {n} 条"})
    return data
