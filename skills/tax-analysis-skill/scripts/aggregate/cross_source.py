#!/usr/bin/env python3
"""跨源同文元数据补齐：仅归一文号完全一致时补时效/施行日期，不冒充原字段。

ctaxnews 中央税收法规库详情页给出「有效级别 / 生效日期」，shui5 政策页标题给出
「条款失效 / 全文废止」等 statusMark；两者仅用于核对同文，不臆造原文未提供的元数据。
"""
from __future__ import annotations

import concurrent.futures
import html as _html
import re

import requests

from scripts.core.normalize import DOC_NUM_RE as _DOC_NUM_RE
from scripts.core.normalize import canonical_status, clean_date, norm_doc_num

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
_CTAXNEWS_LAW = "https://www.ctaxnews.com.cn/law/"
_TAG_RE = re.compile(r"<[^>]+>")
_BLOCK_RE = re.compile(r"<(script|style)\b.*?</\1>", re.S | re.I)
_EMPTY = {"status_raw": "", "status": "unknown", "effective_date": "", "publish_date": ""}


def doc_no_from_text(text: str) -> str:
    """从标题/正文中提取规范文号并归一（括号与空白统一）。"""
    m = _DOC_NUM_RE.search(str(text or ""))
    return norm_doc_num(m.group(0)) if m else ""


def doc_key(row: dict) -> str:
    return doc_no_from_text(row.get("doc_no") or "") or doc_no_from_text(row.get("title") or "")


def same_doc(a: dict, b: dict) -> bool:
    """同文判据：双方归一文号均非空且完全一致；不做标题模糊匹配。"""
    ka, kb = doc_key(a), doc_key(b)
    return bool(ka and kb and ka == kb)


def parse_ctaxnews_detail(html: str) -> dict:
    """仅识别显式「有效级别 / 生效日期 / 发文日期」标签，不把适用期当施行日期。"""
    text = _BLOCK_RE.sub(" ", str(html or ""))
    text = _html.unescape(_TAG_RE.sub(" ", text)).replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text)
    level = re.search(r"有效级别：([^\s]+)", text)
    eff = re.search(r"生效日期：([0-9年月日\-]+)", text)
    pub = re.search(r"发文日期：([0-9年月日\-]+)", text)
    raw = level.group(1) if level else ""
    return {
        "status_raw": raw,
        "status": canonical_status(raw),
        "effective_date": clean_date(eff.group(1), require_full=True) if eff else "",
        "publish_date": clean_date(pub.group(1), require_full=True) if pub else "",
    }


def fetch_ctaxnews_detail(url: str, timeout: float = 2.5) -> dict:
    """纯 HTTP 读取中国税务报中央税收法规库详情页；非白名单 URL 不请求。"""
    if not str(url or "").startswith(_CTAXNEWS_LAW):
        return dict(_EMPTY)
    try:
        r = requests.get(url, headers=_HEADERS, timeout=timeout)
        if r.status_code >= 400:
            return dict(_EMPTY)
        r.encoding = "utf-8"
        return parse_ctaxnews_detail(r.text)
    except (requests.RequestException, ValueError):
        return dict(_EMPTY)


def _same_doc_rows(target: dict, rows: list[dict], source: str) -> list[dict]:
    key = doc_key(target)
    return [r for r in rows
            if str(r.get("source") or "") == source
            and (norm_doc_num(r.get("doc_no") or "") == key or doc_no_from_text(r.get("title") or "") == key)]


def build_enrichments(rows: list[dict], *, fetch_detail=None, timeout: float = 2.5) -> dict[str, dict]:
    """为 chinatax 未标注时效行构造同文核对结果（返回 doc_key -> 补齐字段）。"""
    fetch = fetch_detail or fetch_ctaxnews_detail
    targets = [r for r in rows
               if str(r.get("source") or "") == "chinatax"
               and str(r.get("status") or "unknown") == "unknown"
               and doc_key(r)]
    if not targets:
        return {}
    # 仅对同文命中中国税务报法规库详情页的目标发起并发详情请求
    detail_targets = {}
    for t in targets:
        for c in _same_doc_rows(t, rows, "ctaxnews"):
            if str(c.get("url") or "").startswith(_CTAXNEWS_LAW):
                detail_targets[doc_key(t)] = c["url"]
                break
    details: dict[str, dict] = {}
    if detail_targets:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(detail_targets))) as pool:
            futs = {k: pool.submit(fetch, u) for k, u in detail_targets.items()}
            for k, f in futs.items():
                try:
                    details[k] = f.result() or dict(_EMPTY)
                except (OSError, ValueError, RuntimeError, TimeoutError):
                    details[k] = dict(_EMPTY)

    out: dict[str, dict] = {}
    for t in targets:
        key = doc_key(t)
        info = {}
        verified = []
        d = details.get(key) or {}
        if d.get("status_raw") or d.get("effective_date"):
            info.update({k: v for k, v in d.items() if v})
            info["status_source"] = "ctaxnews"
            verified.append("中国税务报")
        for s in _same_doc_rows(t, rows, "shui5"):
            mark = str(s.get("statusMark") or s.get("status_raw") or "").strip()
            st = canonical_status(mark)
            if st == "unknown" and str(s.get("status") or "") in ("valid", "revised", "repealed", "not_yet_effective"):
                st = str(s["status"])
                mark = mark or st
            if st == "unknown":
                continue
            if st != "unknown" and not info.get("status_raw"):
                info["status"] = st
                info["status_raw"] = mark or st
                info["status_source"] = "shui5"
            if "税屋" not in verified:
                verified.append("税屋")
            break
        if info and verified:
            info["verified_by"] = "经" + "、".join(verified) + "同文核对"
            out[key] = info
    return out


def attach_enrich_urls(rows: list[dict]) -> list[dict]:
    """内存关联同文中国税务报法规库详情页 URL，供点击卡片时按需补充（零网络开销）。"""
    urls = {}
    for r in rows:
        if str(r.get("source") or "") == "ctaxnews" and str(r.get("url") or "").startswith(_CTAXNEWS_LAW):
            key = doc_key(r)
            if key:
                urls[key] = r["url"]
    if not urls:
        return rows
    for r in rows:
        if (str(r.get("source") or "") == "chinatax"
                and str(r.get("status") or "unknown") == "unknown"):
            u = urls.get(doc_key(r))
            if u:
                r["enrich_url"] = u
    return rows


def apply_enrichments(rows: list[dict], enrichments: dict[str, dict]) -> list[dict]:
    """将核对结果写入 chinatax 未标注行，保留可追溯的原字段标记。"""
    out = []
    for row in rows:
        r = dict(row)
        if (str(r.get("source") or "") == "chinatax"
                and str(r.get("status") or "unknown") == "unknown"):
            info = enrichments.get(doc_key(r))
            if info:
                r["original_status_raw"] = str(r.get("status_raw") or "")
                for k in ("status", "status_raw", "effective_date", "verified_by", "status_source"):
                    if info.get(k):
                        r[k] = info[k]
        out.append(r)
    return out
