#!/usr/bin/env python3
"""跨源聚合搜索：逐源调度、三层保守去重、权威层保留、来源轮转。

聚合搜索的独立业务模块，只依赖 web_bridge.fetch() 的单源调用能力；
Web 表示层与其它调用方均经本模块发起聚合，不直接编排各源。
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.core.config import Config, SOURCES # noqa: E402
from scripts.core.normalize import canonical_status, norm_doc_num # noqa: E402
from scripts.core.ranking import relevance_band, strip_html_tags # noqa: E402
from scripts.fetch import fast_http as FH # noqa: E402
from scripts.fetch.web_bridge import fetch # noqa: E402

_PRIVATE_RE = re.compile(r"[\ue400-\ue4ff]")
_WS_RE = re.compile(r"\s+")
# 各源站点高亮标签（chinatax 等把命中词用 <span> 逐字切碎）：标题/摘要/文号里出现标签碎片，
# 不剥除会使关键词命中判不中（相关度/贴合度低估、母法被派生件压制）、跨源去重键错乱。
_HTML_TAG_RE = re.compile(r"<[^>]*>")
_TIER_RANK = {"T1": 3, "T2": 2, "T4": 1}
_STATUS_RANK = {"valid": 0, "revised": 0, "unknown": 1, "not_yet_effective": 1, "repealed": 2}
# 法律法规层级（高→低），用于展示排序；查找时仍以直接对应优先。
_LAW_RANK = (
    ("法律", 7), ("行政法规", 6), ("司法解释", 5), ("国务院文件", 4),
    ("部门规章", 3), ("税务部门规章", 3), ("规范性文件", 2), ("税务规范性文件", 2),
    ("财税文件", 2), ("其他文件", 1),
)


def strip_html_tags_in_row(row: dict) -> None:
    """剥除结果行文本字段的站点高亮 HTML 标签（幂等、原地）。

    站点把命中词逐字切碎高亮（如「<span>增</span><span>值</span>」），标签碎片使「增值税」
    不再是连续子串：相关度/贴合度被低估、跨源去重键错乱、卡片展示带标签。只剥标签不剥内容。"""
    for k in ("title", "snippet", "doc_no", "doc_num"):
        v = row.get(k)
        if isinstance(v, str) and v:
            row[k] = _HTML_TAG_RE.sub("", v)


def norm_title(value: str) -> str:
    """标题归一：剥离私有区字形码、折叠空白，不去标点。"""
    return _WS_RE.sub("", _PRIVATE_RE.sub("", str(value or "")))


def dedup_key_url(url: str) -> str:
    """兜底键：完整 URL（小写 host、去 fragment），保留查询参数。

    部分站点的文章唯一标识位于查询串（如搜狗微信跳转链接的 signature 参数），
    剔除查询串会把不同文章误判为同一篇；按保守原则仅完全相同的 URL 才合并。
    """
    try:
        u = urlparse(str(url or ""))
        return (u.netloc.lower() + u.path.rstrip("/") + ("?" + u.query if u.query else "")) if u.netloc else ""
    except (ValueError, TypeError):
        return ""


def authority_rank(tier: str) -> int:
    return _TIER_RANK.get(str(tier or "").upper(), 0)


def authority_for(source: str) -> str:
    return SOURCES[source].tier if source in SOURCES else "T4"


def _row_tier(row: dict) -> str:
    return str(row.get("authority_tier") or authority_for(row.get("source", "")))


def _month(date: str) -> str:
    m = re.match(r"(\d{4})-?(\d{2})", str(date or ""))
    return m.group(1) + m.group(2) if m else ""


def _merge_key(row: dict) -> list[str]:
    """四层键：主键文号 → 副键标题+机关+年月 → 无文号时标题+年月 → 兜底 URL host+path。

    ttm 键（无文号且标题归一长度≥6）：同一文件在不同发布平台机关署名常不一致
    （如 flk 记「全国人大常委」、mof 记「税政司」），tdm 命中不了；但「无文号+同标题+
    同年月」仍足以判定同文。有文号的行禁用 ttm（同标题同月异文号的两个文件不得误合）。
    """
    keys = []
    doc = norm_doc_num(row.get("doc_num") or row.get("doc_no") or row.get("doc_no_norm") or "")
    if doc:
        keys.append("doc:" + doc)
    title = norm_title(row.get("title"))
    dept = _WS_RE.sub("", str(row.get("department") or row.get("authority") or row.get("account") or ""))
    mon = _month(row.get("date") or row.get("publishDate") or row.get("publish_date") or "")
    if title and dept and mon:
        keys.append("tdm:" + title + "|" + dept + "|" + mon)
    if not doc and len(title) >= 6 and mon:
        keys.append("ttm:" + title + "|" + mon)
    # 顶层立法（中华人民共和国…法/条例）：各发布平台机关署名与转载年月常不一致、且多无文号，
    # 同名即同文——加纯标题键跨源合并（仅无文号的短顶层标题；通知/公告/细则不受影响）。
    if not doc and title.startswith("中华人民共和国") and 6 <= len(title) <= 30:
        keys.append("tl:" + title)
    url_key = dedup_key_url(row.get("url") or row.get("detailUrl") or row.get("detail_url") or "")
    if url_key:
        keys.append("url:" + url_key)
    return keys


def merge_rows(rows: list[dict]) -> list[dict]:
    """确定同文才并，保留最高权威层为主记录；provenance 记来源列表与各源秩次 ranks（供融合排序）。

    ranks 形如 {"chinatax": 2, "flk": 5}（1 起，源内位次），同文来自多源时逐源合并；
    主记录被更高权威层替换时 provenance 原样继承，不丢秩次。"""
    merged: list[dict] = []
    by_key: dict[str, dict] = {}
    for row in rows:
        keys = _merge_key(row)
        hit = next((by_key[k] for k in keys if k in by_key), None)
        prov_in = row.get("provenance") or {}
        ranks_in = dict(prov_in.get("ranks") or {})
        if hit is None:
            new = dict(row)
            src = row.get("source", "")
            prov: dict = {"sources": [src]}
            if ranks_in:
                prov["ranks"] = ranks_in
            new["provenance"] = prov
            merged.append(new)
            for k in keys:
                by_key[k] = new
        else:
            prov = hit["provenance"]
            srcs = prov["sources"]
            if row.get("source") not in srcs:
                srcs.append(row.get("source", ""))
            if ranks_in:
                prov.setdefault("ranks", {}).update(ranks_in)
            if authority_rank(_row_tier(row)) > authority_rank(_row_tier(hit)):
                keep = dict(prov)
                hit.clear()
                hit.update(row)
                hit["provenance"] = keep
    return merged


def field(row: dict, *names: str) -> str:
    """字段名归一化读取：忽略大小写与分隔符，兼容 lawType/law_type 等跨源写法。"""
    norm = lambda s: s.lower().replace("_", "").replace("-", "")
    idx = {norm(k): v for k, v in row.items()}
    for n in names:
        v = idx.get(norm(n))
        if v not in (None, "", []):
            return " ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v)
    return ""


def _law_level(row: dict) -> int:
    """从行字段判定法律法规层级（高→低）。"""
    text = field(row, "label", "category", "effect_level", "law_type", "title")
    for name, rank in _LAW_RANK:
        if name in text:
            return rank
    title = str(row.get("title") or "")
    if title.startswith("中华人民共和国") and title.endswith("法"):
        return 7
    if title.endswith("条例"):
        return 6
    if title.endswith(("办法", "规章")):
        return 3
    return 1


def _is_law(row: dict) -> bool:
    return (str(row.get("authority_tier") or authority_for(row.get("source", ""))) == "T1"
            and str(row.get("source_type") or "regulation") in ("regulation", "law", ""))


def _status_rank(row: dict) -> int:
    """现行有效（含已修订）优先；未知与尚未生效居中；全文废止靠后。"""
    status = canonical_status(row.get("status") or row.get("status_raw"))
    return _STATUS_RANK[status]


def _all_terms_in(terms: list[str], blob: str) -> bool:
    """所有词元共现（AND）：多词关键词的全部词元须同时出现在文本内。"""
    return bool(terms) and all(t in blob for t in terms)


def relevance(row: dict, keyword: str) -> int:
    """关键词相关度（大=靠前）：flk 行透传站点 score；否则按词元共现——
    标题全词元共现 2 > 文号/栏目/摘要全词元共现 1 > 未命中 0。"""
    terms = [t for t in _WS_RE.split(str(keyword or "").strip()) if t]
    if not terms:
        return 0
    if str(row.get("source") or "") == "flk":
        score = row.get("score")
        if isinstance(score, (int, float)):
            return int(score)
    if _all_terms_in(terms, str(row.get("title") or "")):
        return 2
    for k in ("doc_num", "doc_no", "label", "category", "column", "snippet", "tax_type", "tax_types"):
        v = row.get(k)
        blob = " ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v or "")
        if _all_terms_in(terms, blob):
            return 1
    return 0


def _date_key(row: dict) -> int:
    """日期降序键：返回负序数，缺失或非法日期记 0（排在有日期者之后）。"""
    from datetime import date as _d
    s = str(row.get("date") or row.get("publishDate") or row.get("publish_date") or "")[:10]
    try:
        return -_d.fromisoformat(s).toordinal()
    except ValueError:
        return 0


def _common_rel(row: dict, terms: list[str]) -> int:
    """旧版相关度诊断口径（命中词元数，越大越相关），仅供诊断/历史断言使用。

    展示排序已改为单一来源于 scripts.core.ranking.relevance_band 的五档相关性分层：
    标题全词元 > 标题部分 > 字段全词元 > 字段部分 > 未命中。
    本函数不再参与 sort_rows，避免与源内排序形成两套口径。"""
    if not terms:
        return 0
    hit = set()
    title = str(row.get("title") or "")
    for t in terms:
        if t in title:
            hit.add(t)
    for k in ("doc_num", "doc_no", "label", "category", "column", "snippet", "tax_type", "tax_types"):
        if len(hit) == len(terms):
            break
        v = row.get(k)
        blob = " ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v or "")
        for t in terms:
            if t in blob:
                hit.add(t)
    return len(hit)


def _title_gap(row: dict, terms: list[str]) -> int:
    """标题贴合度（小=更贴合）：剥除通用立法冠名与检索词元后的剩余字符数。"""
    title = strip_html_tags(str(row.get("title") or "")).replace("中华人民共和国", "")
    if not terms or not _all_terms_in(terms, title):
        return 999
    for t in sorted(terms, key=len, reverse=True):
        title = title.replace(t, "")
    return len(title.strip())


def _flk_site(row: dict) -> int:
    """flk 站点分（0..N）作同层级 tie-break；非 flk 行恒 0。"""
    return int(row.get("score") or 0) if str(row.get("source") or "") == "flk" else 0


def sort_rows(rows: list[dict], keyword: str = "", profile: str | None = None) -> list[dict]:
    """展示排序：五档相关性分层 → 同档内法规先于实务 → 贴合度/时效/层级/权威性 → 日期降序。

    相关性口径单一来源于 scripts.core.ranking.relevance_band（标题全词元 > 标题部分 >
    字段全词元 > 字段部分 > 未命中），与源内排序同源；法律法规只在与实务解读处于
    **同一相关性档位** 时优先，不允许相关性较低的法规压过相关性较高的实务解读。
    同档法规内：标题贴合度 → 现行有效 → 效力层级 → flk 站点分 → 日期降序；
    同档实务内：权威层级 → 标题贴合度 → 日期降序。

    profile 为 None 时取 Config.rank_profile()（TAX_RANK_PROFILE，缺省 guard_band：
    相关度档仍第一维，同档内已废止件沉到现行／未标注件之后；设 legacy 可逐位回退旧行为）；
    非 legacy 时委托 scripts.aggregate.rank_profile（融合/领域先验/护栏管道），
    不改动入参行。"""
    profile = profile or Config.rank_profile()
    if profile != "legacy":
        from scripts.aggregate.rank_profile import rank_with_profile
        return rank_with_profile(rows, keyword, profile)
    terms = [t for t in _WS_RE.split(str(keyword or "").strip()) if t]
    def key(row):
        tier = str(row.get("authority_tier") or authority_for(row.get("source", "")))
        band = -relevance_band(row, terms)
        gap = _title_gap(row, terms)
        site = _flk_site(row)
        if _is_law(row):
            return (band, 0, gap, _status_rank(row), -_law_level(row), -site, _date_key(row), "")
        return (band, 1, -authority_rank(tier), gap, -site, _date_key(row), "", str(row.get("title") or ""))
    return sorted(rows, key=key)


# 分组与取数通道均由 _common.SOURCES 单项派生，新增源无需改动本模块。
LAW_SOURCES = tuple(k for k, v in SOURCES.items() if v.group == "law")
PRACTICE_SOURCES = tuple(k for k, v in SOURCES.items() if v.group == "practice")
CDP_BACKGROUND_SOURCES = tuple(k for k, v in SOURCES.items() if v.cdp_background)


def _shell_rows(src: str, keyword: str, timeout: int) -> tuple[list[dict], bool]:
    """子进程通道取单源：返回 (rows, answered)，answered=False 表示通道不可用/失败。"""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        tmp = f.name
    try:
        extra = ["--sort", "relevance"] if src == "flk" else []
        fetch(src, "search", keyword, *extra, out=tmp, timeout=timeout)
        if not Path(tmp).exists():
            return [], False
        data = json.loads(Path(tmp).read_text(encoding="utf-8"))
        rows = data.get("rows")
        if isinstance(rows, list) and rows:
            return rows, True
        # 上游已应答确认 0 条：记入 ok 与 0 计数占位，来源标签不再静默消失
        return [], data.get("status") in ("empty_confirmed", "empty_confirm")
    except (OSError, ValueError, TimeoutError):
        return [], False
    finally:
        Path(tmp).unlink(missing_ok=True)


def fetch_group(keyword: str, sources: list[str] | tuple[str, ...],
                timeout: int = 120, filters: dict | None = None) -> dict:
    """按给定源集合逐源取数、合并去重、单源失败不阻塞。

    有纯 HTTP 快通道的源优先进程内直取（零壳零子进程），通道不可用才回退子进程。"""
    sources = list(sources)
    all_rows: list[dict] = []
    ok_sources: list[str] = []
    failed_sources: list[str] = []
    source_summary: dict[str, int] = {}
    for src in sources:
        rows: list[dict] = []
        answered = False
        if src in FH.FAST_HTTP_SOURCES:
            rows, answered = FH.fetch_source_confirmed(keyword, src, filters)
        if not answered:
            rows, answered = _shell_rows(src, keyword, timeout)
        if rows:
            for idx, row in enumerate(rows):
                if isinstance(row, dict):
                    row["source"] = row.get("source") or src
                    row["authority_tier"] = row.get("authority_tier") or authority_for(src)
                    strip_html_tags_in_row(row)
                    row["provenance"] = {"sources": [src], "ranks": {src: idx + 1}}
                    all_rows.append(row)
            ok_sources.append(src)
            source_summary[src] = len(rows)
        elif answered:
            ok_sources.append(src)
            source_summary[src] = 0
        else:
            failed_sources.append(src)
    rows = sort_rows(merge_rows(all_rows), keyword)
    return {"mode": "aggregate", "keyword": keyword, "rows": rows,
            "ok_sources": ok_sources, "failed_sources": failed_sources,
            "source_summary": source_summary, "total": len(rows)}


def fetch_all(keyword: str, sources: list[str] | None = None,
              timeout: int = 120, filters: dict | None = None) -> dict:
    """默认聚合六源（不含 default_aggregate=False 的备用源）；逐源串行、合并去重、单源失败不阻塞。"""
    chosen = sources or [s for s, v in SOURCES.items() if v.default_aggregate]
    if filters is None:
        return fetch_group(keyword, chosen, timeout=timeout)
    return fetch_group(keyword, chosen, timeout=timeout, filters=filters)


def normalize_rows(rows, source: str = "") -> list[dict]:
    """结果行归一：补 source 与 authority_tier，供聚合层与 Web 层共用。"""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        item = dict(row)
        strip_html_tags_in_row(item)
        if not item.get("source"):
            item["source"] = source or ""
        if not item.get("authority_tier"):
            item["authority_tier"] = authority_for(item.get("source", "") or source)
        out.append(item)
    return out
