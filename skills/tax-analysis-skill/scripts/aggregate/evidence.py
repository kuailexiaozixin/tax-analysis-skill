#!/usr/bin/env python3
"""阶段三证据工程化：条文相关筛选、引文溯源审计、确定性门禁与有界复核状态。

零新增依赖、零磁盘 I/O、零全局状态；输入输出均为普通字典，直接对齐统一信封行字段。
法律解释、效力层级认定、规范冲突取舍与结论形成仍归 Agent，本模块只守客观边界。
"""
from __future__ import annotations

import math
import re
from collections import Counter
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from scripts.aggregate.structured_text import split_articles
from scripts.core.normalize import DOC_NUM_RE, norm_doc_num

_CJK = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_CJK_RUN = re.compile(f"[{_CJK}]+")
_TOKEN = re.compile(f"[{_CJK}]+|[a-z0-9]+", re.I)
_TRACKING = frozenset("fbclid gclid dclid gbraid wbraid mc_cid mc_eid msclkid igshid".split())
_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_CODE_RE = re.compile(r"`[^`]*`")
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
# 依据段定位：只找「依据」标签起止，用于逐项绑定文号；不解析、不装配其余结构，
# 报告章节与篇幅由分析端按体裁自定，交付层不设任何结构上限。
_BASIS_HEAD = re.compile(r"^\s*(?:#{1,6}\s*)?(?:\*\*)?依据(?:\*\*)?[：:]?\s*")
_NEXT_HEAD = re.compile(r"^\s*(?:#{1,6}\s+\S|\*\*[^*\s][^*]{0,14}\*\*[：:]|[^\s#*][^：:\n]{0,8}[：:]\s*\S)")
_ITEM_START = re.compile(r"^[一二三四五六七八九十]+、")
_ABSENT_HINT = re.compile(r"(?<!再)不适用|未取得证据|未检索到|无类案|材料不足|证据不足")
_HEAD = re.compile(r"^(?:#{1,6}\s*|\*\*[^*\s][^*]{0,18}\*\*[：:]?)")
_ARTICLE_LOC = re.compile(
    r"第[一二三四五六七八九十百千零〇\d]+(?:[至到—\-][一二三四五六七八九十百千零〇\d]+)?\s*"
    r"(?:条|款|项|部分|章|节|目)")
_ITEM_PREFIX = re.compile(r"^\s*[一二三四五六七八九十]+[、.．]\s*")
_OFFICIAL_HINT = re.compile(r"解读|问答|口径|案例|答记者问|答复|指引")
_TITLE_NOISE = re.compile(r"[\s《》〈〉<>「」『』“”\"'‘’（）()【】\[\]，。；：、,.;:!?！？—\-]")
NO_EVIDENCE = frozenset({"NO_DOCUMENTS", "NO_CONTENT", "NO_CHUNKS_SELECTED"})
_META = ("uid", "source", "authority_tier", "title", "doc_no", "doc_no_norm",
         "doc_num", "status", "url", "date", "fetched_at")


def _tokenize(text: str) -> list[str]:
    """CJK 连续串切重叠二元字组（单字保留），英文与数字按词切分。"""
    out: list[str] = []
    for run in _TOKEN.findall(str(text or "").lower()):
        if _CJK_RUN.fullmatch(run):
            out += [run] if len(run) == 1 else [run[i:i + 2] for i in range(len(run) - 1)]
        else:
            out.append(run)
    return out


def _bm25_scores(query: str, passages: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    """IDF 由本批候选块自计算的 BM25；无外部语料、无模型。"""
    docs = [Counter(_tokenize(p)) for p in passages]
    if not docs:
        return []
    terms = set(_tokenize(query))
    if not terms:
        return [0.0] * len(docs)
    avg = sum(sum(d.values()) for d in docs) / len(docs) or 1.0
    df = {t: sum(1 for d in docs if t in d) for t in terms}
    idf = {t: math.log((len(docs) - n + 0.5) / (n + 0.5) + 1) for t, n in df.items()}
    return [sum(idf[t] * d.get(t, 0) * (k1 + 1) /
                (d.get(t, 0) + k1 * (1 - b + b * sum(d.values()) / avg)) for t in terms)
            for d in docs]


def _chunks(sources: list[dict]) -> list[dict]:
    """有正文按条号切块；检索行按 title+doc_no+snippet 形成单块。"""
    out: list[dict] = []
    for row in sources or []:
        if not isinstance(row, dict):
            continue
        meta = {k: row.get(k, "") for k in _META}
        body = str(row.get("body") or row.get("text") or "")
        if body:
            pos = 0
            for sec in split_articles(body):
                if sec["text"].strip():
                    out.append({**meta, "no": sec["no"], "anchor": sec["anchor"],
                                "start": pos, "text": sec["text"]})
                pos += len(sec["text"]) + 1
        else:
            text = " ".join(str(row.get(k) or "") for k in ("title", "doc_no", "snippet"))
            if text.strip():
                out.append({**meta, "no": "", "anchor": "", "start": 0, "text": text})
    return out


def select_evidence(question: str, sources: list[dict], *, limit: int = 10,
                    relative_threshold: float = 0.15) -> dict:
    """按争点问题从已核验法源中筛选条文块，附不含正文的选择回执。

    相对阈值只挡零分/极弱块；入选按法源（uid）轮转，先各法源最佳条文、再取次佳，
    避免单一长篇法源（如条例全文）靠高频复现检索词占满名额、把其他法源的直接条文挤掉。"""
    rows = [r for r in sources or [] if isinstance(r, dict)]
    chunks = _chunks(rows)
    had_content = any(str(r.get("body") or r.get("text") or
                           " ".join(str(r.get(k) or "") for k in ("title", "doc_no", "snippet"))).strip()
                      for r in rows)
    reason = "NO_DOCUMENTS" if not rows else ("NO_CONTENT" if not had_content else None)
    scores = _bm25_scores(question, [c["text"] for c in chunks])
    best = max(scores, default=0.0)
    ranked = sorted(range(len(chunks)), key=lambda i: (-scores[i], i))
    eligible = [i for i in ranked if scores[i] > 0 and scores[i] >= relative_threshold * best] if best > 0 else []
    groups: dict[str, list[int]] = {}
    for i in eligible:
        groups.setdefault(str(chunks[i].get("uid") or chunks[i].get("source") or i), []).append(i)
    keep: list[int] = []
    cap = max(0, limit)
    while len(keep) < cap and any(groups.values()):
        for grp in groups.values():
            if grp and len(keep) < cap:
                keep.append(grp.pop(0))
    keep.sort(key=lambda i: (-scores[i], i))
    reason = reason or ("NO_CHUNKS_SELECTED" if not keep else None)
    selected = [{"uid": chunks[i]["uid"], "doc_no": chunks[i]["doc_no"], "no": chunks[i]["no"],
                 "anchor": chunks[i]["anchor"], "rank": rank, "start": chunks[i]["start"],
                 "length": len(chunks[i]["text"]), "score": round(scores[i], 3)}
                for rank, i in enumerate(keep, 1)]
    return {"rows": [chunks[i] for i in keep], "selected": selected, "reason_code": reason,
            "candidate_chunks": len(chunks), "selected_chunks": len(keep),
            "context_chars": sum(len(chunks[i]["text"]) for i in keep)}


def _canonical_url(url: str) -> str:
    """规范化 URL 以便比对：协议统一 https、去大小写/默认端口/fragment/尾斜杠/追踪参数。"""
    raw = str(url or "").strip()
    try:
        p = urlsplit(raw)
        if p.scheme.lower() not in ("http", "https") or not p.hostname:
            return raw
        host = p.hostname.lower().rstrip(".")
        port = p.port
        netloc = host if port is None or port in (80, 443) else f"{host}:{port}"
        q = sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                   if not k.lower().startswith("utm_") and k.lower() not in _TRACKING)
        return urlunsplit(("https", netloc, p.path.rstrip("/"), urlencode(q), ""))
    except ValueError:
        return raw


def _blank_code(text: str) -> str:
    """剔除围栏代码块、行内代码，避免把示例代码误判为引用。"""
    clean = _CODE_RE.sub(" ", str(text or ""))
    fence, out = "", []
    for line in clean.splitlines():
        m = _FENCE_RE.match(line)
        if m:
            mark = m.group(1)[0]
            fence = "" if fence == mark else mark
        elif not fence:
            out.append(line)
    return "\n".join(out)


def _extract_citations(draft: str) -> tuple[list[str], list[str]]:
    clean = _blank_code(draft)
    docs = list(dict.fromkeys(m.group() for m in DOC_NUM_RE.finditer(clean)))
    urls = list(dict.fromkeys(m.group(0).rstrip(".,;:!?") for m in _URL_RE.finditer(clean)))
    return docs, urls


def _doc_keys(row: dict) -> list[str]:
    """单行可被引用的文件标识键：文号字段（含“令第N号（修订）”内嵌文号）与标题中的规则名。"""
    keys: list[str] = []
    for k in ("doc_no", "doc_no_norm", "doc_num"):
        raw = str(row.get(k) or "")
        if raw:
            keys.append(norm_doc_num(raw))
            keys.extend(norm_doc_num(m.group()) for m in DOC_NUM_RE.finditer(raw))
    keys.extend(norm_doc_num(m.group()) for m in DOC_NUM_RE.finditer(str(row.get("title") or "")))
    return list(dict.fromkeys(k for k in keys if k))


def audit_citations(draft: str, sources: list[dict]) -> dict:
    """比对分析稿中的文号与 URL 是否均出自本次实时取证清单。"""
    rows = [r for r in sources or [] if isinstance(r, dict)]
    known_docs: dict[str, str] = {}
    known_urls: dict[str, str] = {}
    for r in rows:
        for key in _doc_keys(r):
            known_docs.setdefault(key, str(r.get("doc_no") or key).strip())
        for m in DOC_NUM_RE.finditer(str(r.get("snippet") or "")):
            known_docs.setdefault(norm_doc_num(m.group()), m.group())
        if r.get("url"):
            known_urls.setdefault(_canonical_url(r.get("url")), str(r["url"]).strip())
    cited_docs, cited_urls = _extract_citations(draft)
    clean = _blank_code(draft)
    law_titles = [str(r.get("title") or "").strip() for r in rows if str(r.get("title") or "").strip()]

    def _order_alias(doc: str) -> bool:
        # 已取证法规标题后括号注明的国务院令号（如《实施条例》（国务院令第826号））按主文件校验
        if not doc.startswith("国务院令"):
            return False
        for title in law_titles:
            for t in {title, title.strip("《》")}:
                if re.search(re.escape(t) + r"[》\s]*[（(][^（）()]{0,40}?" + re.escape(doc) + r"[）)]", clean):
                    return True
        return False

    ver_docs = [d for d in cited_docs
                if norm_doc_num(d) in known_docs or _order_alias(d)]
    unv_docs = [d for d in cited_docs if d not in ver_docs]
    ver_urls = [u for u in cited_urls if _canonical_url(u) in known_urls]
    unv_urls = [u for u in cited_urls if _canonical_url(u) not in known_urls]
    used_docs = {norm_doc_num(d) for d in cited_docs}
    used_urls = {_canonical_url(u) for u in cited_urls}
    uncited = list(dict.fromkeys(
        str(r.get("doc_no") or r.get("url") or "").strip() for r in rows
        if str(r.get("doc_no") or r.get("url") or "").strip()
        and not any(k in used_docs for k in _doc_keys(r))
        and _canonical_url(r.get("url")) not in used_urls))
    total = len(cited_docs) + len(cited_urls)
    return {"cited_doc_nos": cited_docs, "verified_doc_nos": ver_docs, "unverified_doc_nos": unv_docs,
            "cited_urls": cited_urls, "verified_urls": ver_urls, "unverified_urls": unv_urls,
            "uncited_sources": uncited,
            "verification_rate": (len(ver_docs) + len(ver_urls)) / total if total else 1.0}


def abstain(reason_code: str, query: str = "") -> str:
    """无可用条文证据时返回弃答文本；不猜测原因、不形成结论段。"""
    if reason_code not in NO_EVIDENCE:
        return ""
    return (f"未能就「{query or '本问题'}」给出可追溯的税法答复：本次取证无可用条文证据，"
            "详见缺口清单；不作无材料推断。")


def _basis_text(text: str) -> str:
    """截取「依据」标签至下一标题行之间的正文，供逐项文号绑定；找不到标签返回空串。"""
    parts: list[str] = []
    on = False
    for line in str(text or "").splitlines():
        s = line.strip()
        if _BASIS_HEAD.match(s):
            on = True
            parts.append(_BASIS_HEAD.sub("", s))
            continue
        if on and s and not _ITEM_START.match(s) and _NEXT_HEAD.match(s):
            on = False
        elif on:
            parts.append(s)
    return "".join(parts)


def _basis_items(text: str) -> list[str]:
    """拆分依据条目：有「一、二、」编号时只在下一编号前断句，条目内分号属同一依据。"""
    raw = str(text or "")
    if re.match(r"^\s*[一二三四五六七八九十]+、", raw):
        return re.split(r"[；;]\s*(?=[一二三四五六七八九十]+、)", raw)
    return re.split(r"[；;]", raw)


def _title_key(value: str) -> str:
    return _TITLE_NOISE.sub("", str(value or ""))


def _official_row(row: dict | None) -> bool:
    if not row:
        return False
    level = str(row.get("effect_level") or row.get("source_type") or "")
    column = str(row.get("column") or "")
    return bool(_OFFICIAL_HINT.search(level) or _OFFICIAL_HINT.search(column))


def publication_errors(draft: str, sources: list[dict]) -> list[str]:
    """引用纪律门禁（不设结构上限）：逐项依据落到实取文号/文件标识与条文、
    引用不越界、不误用失效依据；报告章节、篇幅与体裁由分析端自定，不作结构检查。"""
    text = str(draft or "")
    errors: list[str] = []
    if not _DATE_RE.search(text):
        errors.append("缺少取证时间（YYYY-MM-DD）")
    rows = [r for r in sources or [] if isinstance(r, dict)]
    aud = audit_citations(text, rows)
    bad = aud["unverified_doc_nos"] + aud["unverified_urls"]
    if bad:
        errors.append("存在未取证引用：" + "、".join(bad[:10]))
    by_doc: dict[str, dict] = {}
    for r in rows:
        for key in _doc_keys(r):
            by_doc.setdefault(key, r)
    for d in aud["verified_doc_nos"]:
        row = by_doc.get(norm_doc_num(d)) or {}
        if row.get("status") in ("repealed", "not_yet_effective"):
            errors.append(f"不得将已废止/尚未生效文件作为现行依据：{d}")
    titles = [(_title_key(r.get("title")), r) for r in rows]
    titles = [(t, r) for t, r in titles if len(t) >= 6]
    for raw_item in _basis_items(_basis_text(text)):
        item = _ITEM_PREFIX.sub("", raw_item.strip())
        if not item:
            continue
        docs = [m.group() for m in DOC_NUM_RE.finditer(item)]
        verified = [d for d in docs if norm_doc_num(d) in by_doc]
        row = by_doc.get(norm_doc_num(verified[0])) if verified else None
        if row is None:
            item_key = _title_key(item)
            hits = [(t, r) for t, r in titles if t in item_key]
            if hits:
                row = max(hits, key=lambda pair: len(pair[0]))[1]
        if row is None:
            errors.append(f"依据未落到已取证文号：{raw_item.strip()[:40]}")
            continue
        official = bool(_OFFICIAL_HINT.search(item)) or _official_row(row)
        if docs and not _ARTICLE_LOC.search(item) and not official:
            errors.append(f"依据未落到条文定位：{docs[0]}")
    return errors


_DIM_HINTS = {
    "税要素解剖": ("纳税义务发生时间", "课税对象", "计税依据", "纳税人", "税率"),
    "条文解读": ("构成要件", "条文", "条款"),
    "历史沿革": ("沿革", "前身", "历次", "过渡", "修订"),
    "立法意图与设计原理": ("立法意图", "设计原理", "制度设计", "立法目的", "起草说明", "答记者问"),
    "作用与影响": ("税负", "影响", "征管"),
    "争议与疑难点": ("争议", "疑难", "口径分歧", "规定空白", "待核实", "未明确"),
    "实务处理": ("申报", "发票", "账务", "分录", "台账"),
    "案例分析": ("案例", "类案", "判例", "裁判"),
    "推理过程": ("大前提", "三段论", "推演", "涵摄"),
}


def coverage_report(draft: str, genre: str = "practical") -> dict:
    """深度覆盖自检（警告级，不裁剪不报错）：解读研究型按九类素材清单输出三态覆盖清单。

    按素材实质内容（正文关键词）判定，不认标题字面——章节名与组织方式由论证纲要自定；
    命中词所在句子仅如实标注「不适用/未取得证据」记 declared_absent；实务问询型不套下限。"""
    rep: dict = {"genre": genre, "dimensions": {}, "missing": [], "analysis_gap": False}
    if genre != "interpretive":
        return rep
    body = [l.strip() for l in str(draft or "").splitlines() if l.strip() and not _HEAD.match(l)]
    for dim, hints in _DIM_HINTS.items():
        hit = next((h for h in hints if any(h in l for l in body)), "")
        if not hit:
            rep["dimensions"][dim] = "missing"
            rep["missing"].append(dim)
            continue
        line = next(l for l in body if hit in l)
        sent = next((s for s in re.split(r"[。！？；;]", line) if hit in s), line)
        rep["dimensions"][dim] = "declared_absent" if _ABSENT_HINT.search(sent) else "covered"
    rep["analysis_gap"] = bool(rep["missing"])
    return rep


def review_state(state: dict | None = None, *, passed: bool = False,
                 targeted_retry: bool = False, improved: bool = True,
                 channel_unavailable: bool = False, genre: str = "") -> dict:
    """有界复核状态（仅会话内存态）：达到上限显式给出 stop_reason，不死循环。

    解读研究型（genre="interpretive"）放宽到 3 轮（骨架轮+深化轮）；防死循环上限保留。"""
    s = {"round": 0, "max_rounds": 3 if genre == "interpretive" else 2,
         "targeted_retries": 0, "max_targeted_retries": 3,
         "stop_reason": None, **(state or {})}
    if passed:
        s["stop_reason"] = "passed"
    elif channel_unavailable:
        s["stop_reason"] = "channel_unavailable"
    elif targeted_retry:
        if s["targeted_retries"] >= s["max_targeted_retries"]:
            s["stop_reason"] = "retry_limit"
        else:
            s["targeted_retries"] += 1
    elif s["stop_reason"] is None:
        if s["round"] >= s["max_rounds"]:
            s["stop_reason"] = "round_limit"
        elif not improved:
            s["stop_reason"] = "no_improvement"
        else:
            s["round"] += 1
    return s


def screen_top_k(rows: list[dict], keyword: str, *, top_k: int = 5,
                 read_fn=None) -> dict:
    """两级筛选：权威摘要粗排 → 调 read 取正文 → select_evidence 正文精排。

    read_fn 默认惰性复用 wechat 源 read_body（仅对 Top-K 高权威文章触发，零预热开销）。
    """
    from scripts.core.ranking import account_tier, rank_rows
    ranked = rank_rows([r for r in rows if isinstance(r, dict)], keyword)
    tier_rank = {"official": 0, "media": 1, "practice": 2, "unknown": 3}
    ranked.sort(key=lambda r: (tier_rank.get(account_tier(r), 3),))
    top = ranked[:max(0, top_k)]
    if read_fn is None:
        from search_source.wechat import fetch as WF
        read_fn = lambda url: WF.eng.read_body("tax", url, 12000, 1200)
    enriched = []
    read_count = 0
    for r in top:
        item = dict(r)
        try:
            body = str((read_fn(r.get("url") or "") or {}).get("body") or "")
            read_count += 1
        except Exception:
            body = ""
        if body:
            item["body"] = body
            item["text"] = body
        enriched.append(item)
    sel = select_evidence(keyword, enriched)
    return {"selected": sel["rows"], "receipt": {
        "query": keyword, "candidates": len(rows), "read_count": read_count,
        "reason_code": sel["reason_code"], "candidate_chunks": sel["candidate_chunks"]}}
