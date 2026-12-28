#!/usr/bin/env python3
"""法律法规核心源纯 HTTP 快速通道：零壳、零子进程、零 CDP，并发亚秒级返回。

仅用已声明的 requests 依赖；单源在 1.5 s 预算内完成最多 2 次尝试（重试不叠乘超时），
失败时调用方回退既有 CDP 子进程链路。
"""
from __future__ import annotations

import concurrent.futures
import re
import time
import urllib.parse
from typing import Any

import requests

from scripts.fetch import pacing as PC
from scripts.fetch import query_terms as QT
from scripts.core.config import SOURCES as _SOURCES
from scripts.core.normalize import strip_search_tags
from search_source.chinatax.rows import parse_chinatax_row
from search_source.ctaxnews.rows import parse_ctaxnews_row
from search_source.flk.rows import FLK_STATUS_CODE, parse_flk_row
from search_source.mof.rows import parse_mof_row

FAST_LAW_SOURCES = {
    "chinatax": "https://www.chinatax.gov.cn/search5/search/s",
    "flk": "https://flk.npc.gov.cn/law-search/search/list",
    "ctaxnews": "https://www.ctaxnews.com.cn/xy/Search.do",
}
# 与 chinatax/fetch.py::FILE_LABELS 一致：上游 pageSize 固定 10，并发七标签取全量候选集。
CHINATAX_LABELS = ("税务部门规章", "税务规范性文件", "财税文件", "法律",
                   "行政法规", "国务院文件", "其他文件")
CHINATAX_SORT = {"date": "1", "date_asc": "3", "category": "2", "relevance": "5"}
CHINATAX_AGING = {"valid": "全文有效", "revised": "已修改",
                  "repealed": "全文废止", "not_yet_effective": "尚未生效"}
MOF_API = "https://search.mof.gov.cn/was5/web/search"
MOF_CHANNELS = {"税政司": "231440", "关税司": "230825"}
_MOF_LINK = re.compile(r'<a[^>]+href=["\']([^"\']+/t\d{8}_\d+\.htm)["\'][^>]*>(.*?)</a>', re.S | re.I)
_MOF_BLOCK = re.compile(r'/(guanyuwomen|jigoushezhi|about|english|jgsz)/', re.I)
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
_TIMEOUT = 1.5
_TRY_TIMEOUT = 0.9
_MOF_TIMEOUT = 10.0


def _request(method: str, url: str, *, params=None, json=None, headers=None,
             deadline: float | None = None, accept_5xx: bool = False,
             try_timeout: float = _TRY_TIMEOUT):
    """在单源总预算内重试 1 次；每次尝试的 timeout 取剩余预算，不叠乘。"""
    end = deadline if deadline is not None else (time.monotonic() + _TIMEOUT)
    last: Exception | None = None
    last_5xx = None
    for _ in range(2):
        remaining = end - time.monotonic()
        if remaining <= 0.05:
            break
        try:
            if method.upper() == "GET":
                r = requests.get(url, params=params, headers=headers,
                                 timeout=min(try_timeout, remaining))
            else:
                r = requests.post(url, json=json, headers=headers,
                                  timeout=min(try_timeout, remaining))
            if r.status_code < 500:
                return r
            last_5xx, last = r, RuntimeError(f"HTTP {r.status_code}")
        except requests.RequestException as exc:
            last = exc
    if accept_5xx and last_5xx is not None:
        return last_5xx
    raise last or TimeoutError("request failed")


def _request_json(method: str, url: str, **kw) -> Any:
    return _request(method, url, **kw).json()


def _params_for_chinatax(keyword: str, label: str, f: dict) -> dict:
    p = {"siteCode": "bm29000002", "searchWord": keyword, "pageNum": "0", "pageSize": "10",
         "label": label, "column": "",
         "orderBy": CHINATAX_SORT.get(f.get("sort") or "", "5")}
    aging = CHINATAX_AGING.get(f.get("expiry") or "")
    if aging:
        p["xxgkAging"] = aging
    if f.get("date_from"):
        p["cwrqStart"] = f["date_from"] + " 00:00:00"
    if f.get("date_to"):
        p["cwrqEnd"] = f["date_to"] + " 23:59:59"
    if f.get("scope") == "title":
        p["show"] = "title"
    return p


def _chinatax(keyword: str, filters: dict | None = None) -> tuple[list[dict], str]:
    f = filters or {}
    deadline = time.monotonic() + _TIMEOUT

    def one(label: str) -> list[dict]:
        try:
            j = _request_json("GET", FAST_LAW_SOURCES["chinatax"],
                              params=_params_for_chinatax(keyword, label, f),
                              headers=_HEADERS, deadline=deadline)
            sa = j.get("searchResultAll") or {}
            return [parse_chinatax_row(x, label) for x in (sa.get("searchTotal") or [])]
        except (requests.RequestException, ValueError, RuntimeError, TimeoutError, KeyError):
            return []

    rows, seen = [], set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(CHINATAX_LABELS)) as pool:
        for part in pool.map(one, CHINATAX_LABELS):
            for row in part:
                key = row.get("uid") or row.get("url")
                if row.get("url") and key and key not in seen:
                    seen.add(key)
                    rows.append(row)
    return rows, "chinatax"


def _flk_body(keyword: str, filters: dict | None = None) -> dict:
    f = filters or {}
    return {
        "searchRange": 2 if f.get("scope") == "fulltext" else 1,
        "sxx": [FLK_STATUS_CODE[f["expiry"]]] if f.get("expiry") in FLK_STATUS_CODE else [],
        "gbrq": [f.get("date_from") or "1900-01-01", f.get("date_to") or "2099-12-31"]
                if (f.get("date_from") or f.get("date_to")) else [],
        "searchType": 1 if f.get("match") == "exact" else 2,
        "gbrqYear": [], "flfgCodeId": [], "zdjgCodeId": [],
        "orderByParam": ({"order": "-1", "sort": "gbrq"} if f.get("sort") == "date"
                         else {"order": "", "sort": ""}),
        "pageNum": 1, "pageSize": 50, "searchContent": keyword,
    }


def _flk(keyword: str, filters: dict | None = None) -> tuple[list[dict], str]:
    j = _request_json("POST", FAST_LAW_SOURCES["flk"], json=_flk_body(keyword, filters),
                      headers={**_HEADERS, "Referer": "https://flk.npc.gov.cn/"})
    return [parse_flk_row(x) for x in (j.get("rows") or [])], "flk"


def _ctaxnews(keyword: str, filters: dict | None = None) -> tuple[list[dict], str]:
    j = _request_json("GET", FAST_LAW_SOURCES["ctaxnews"],
                      params={"keyword": keyword}, headers=_HEADERS)
    rows, seen = [], set()
    for x in (j.get("article") or []):
        row = parse_ctaxnews_row(x)
        if not row["url"] or row["url"] in seen:
            continue
        seen.add(row["url"])
        rows.append(row)
    return rows, "ctaxnews"


def _mof(keyword: str, filters: dict | None = None) -> tuple[list[dict], str]:
    """两频道纯 HTTP 检索；上游 5xx 在 1.5 s 预算内重试。"""
    deadline = time.monotonic() + _MOF_TIMEOUT

    def one(cid: str) -> str:
        try:
            r = _request("GET", MOF_API,
                         params={"channelid": cid, "searchword": keyword,
                                 "perpage": "20", "page": "1"},
                         headers=_HEADERS, deadline=deadline, accept_5xx=True,
                         try_timeout=3.0)
            return r.text
        except (requests.RequestException, ValueError, RuntimeError, TimeoutError):
            return ""

    rows, seen = [], set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(MOF_CHANNELS)) as pool:
        for text in pool.map(one, MOF_CHANNELS.values()):
            for href, inner in _MOF_LINK.findall(text):
                u = urllib.parse.urljoin(MOF_API, href).split("#")[0]
                host = urllib.parse.urlparse(u).hostname or ""
                if not host.endswith("mof.gov.cn") or host.startswith("search.") or _MOF_BLOCK.search(u):
                    continue
                title = re.sub(r"\s+", " ", strip_search_tags(inner).strip())
                if len(title) < 4 or title.startswith("http") or "mofgovcn" in title or u in seen:
                    continue
                seen.add(u)
                rows.append(parse_mof_row(u, title))
    return rows, "mof"


def _run_http(fn, keyword: str, filters: dict | None = None,
              site: str = "") -> tuple[list[dict], str]:
    """单源查询：内存态节流/冷却 → 整串 0 命中时逐词补查并按共现过滤。"""
    if site and not PC.acquire(site):
        return [], site
    try:
        rows, src = fn(keyword, filters)
        return QT.term_fallback(rows, keyword, lambda t: fn(t, filters)[0]), src
    except (requests.RequestException, ValueError, RuntimeError, TimeoutError):
        if site:
            PC.mark_blocked(site, "http_error", 8.0)
        raise


def fetch_source(keyword: str, source: str, filters: dict | None = None) -> dict[str, list[dict]]:
    """纯 HTTP 单源统一入口，供首屏、后台与单源重试共用。"""
    fn = {"chinatax": _chinatax, "flk": _flk, "ctaxnews": _ctaxnews, "mof": _mof}.get(source)
    if fn is None:
        return {}
    if source == "flk" and PC.cooldown_left("flk") > 0:
        return {}
    try:
        rows, src = _run_http(fn, keyword, filters, site=source)
        return {src: rows} if rows else {}
    except (requests.RequestException, ValueError, KeyError, RuntimeError, TimeoutError):
        return {}


# 非 WAF 源详情页纯 HTTP 直读正文，不再为读一条公告起 CDP 壳。
_HTTP_READ_SOURCES = tuple(k for k, v in _SOURCES.items() if v.http_read)
_FLK_DETAIL_API = "https://flk.npc.gov.cn/law-search/search/flfgDetails"


def _body_from_html(html: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", "\n", text)
    lines = [re.sub(r"\s+", " ", x).strip() for x in text.splitlines()]
    return "\n".join(x for x in lines if x)


def supports_http_read(source: str) -> bool:
    """按源注册表判断适配器是否支持 HTTP 正文读取。"""
    return source in _HTTP_READ_SOURCES


def fetch_read(source: str, url: str) -> str:
    """非 WAF 源纯 HTTP 读原文正文；失败返回空串由调用方回退 CDP。"""
    if not supports_http_read(source):
        return ""
    if source == "flk" and not PC.acquire("flk"):
        return ""
    try:
        if source == "flk":
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            bbbs = (qs.get("id") or qs.get("bbbs") or [""])[0]
            if not bbbs:
                return ""
            d = _request_json("GET", _FLK_DETAIL_API, params={"bbbs": bbbs},
                              headers={**_HEADERS, "Referer": "https://flk.npc.gov.cn/"})
            node = (d.get("data") or {}).get("content") or {}
            def walk(n, out):
                if isinstance(n, list):
                    for x in n:
                        walk(x, out)
                elif isinstance(n, dict):
                    for k in ("text", "content"):
                        if isinstance(n.get(k), str) and n[k].strip():
                            out.append(n[k].strip())
                    for v in n.values():
                        if isinstance(v, (list, dict)):
                            walk(v, out)
            parts: list[str] = []
            walk(node, parts)
            return "\n".join(parts)
        r = _request("GET", url, headers=_HEADERS, try_timeout=3.0)
        if getattr(r, "status_code", 200) != 200:
            return ""
        r.encoding = r.apparent_encoding or "utf-8"
        body = _body_from_html(r.text)
        # 不把 404/错误页、极短壳页当正文；交由 CDP 兜底
        if len(body) < 100 or "404" in body[:120] or "页面不存在" in body[:200]:
            return ""
        return body
    except (requests.RequestException, ValueError, RuntimeError, TimeoutError, KeyError):
        return ""


def fetch_law(keyword: str, filters: dict | None = None) -> dict[str, list[dict]]:
    """首屏并发取 chinatax/flk/ctaxnews 三源；单源失败或超时不阻塞，上界 1.5 s。"""
    out: dict[str, list[dict]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futs = [pool.submit(_run_http, fn, keyword, filters)
                for fn in (_chinatax, _flk, _ctaxnews)]
        for f in concurrent.futures.as_completed(futs):
            try:
                rows, src = f.result()
                if rows:
                    out[src] = rows
            except (requests.RequestException, ValueError, KeyError, RuntimeError, TimeoutError):
                continue
    return out
