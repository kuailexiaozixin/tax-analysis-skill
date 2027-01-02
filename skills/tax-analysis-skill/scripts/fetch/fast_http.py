#!/usr/bin/env python3
"""法律法规核心源纯 HTTP 快速通道：零壳、零子进程、零 CDP，并发亚秒级返回。

仅用已声明的 requests 依赖；单源在 3.0 s 总预算内完成最多 2 次尝试（重试不叠乘超时），
失败标签另以 2.0 s 预算并行重试一次；失败时调用方回退既有 CDP 子进程链路。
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
from scripts.core.tax_types import resolve_tax_type

# 进程内纯 HTTP 快通道源清单：由源注册表单一派生，供 Web 层与单源重试共用
FAST_HTTP_SOURCES = tuple(k for k, v in _SOURCES.items() if v.fast_http)
from search_source.chinatax.rows import parse_chinatax_row
from search_source.ctaxnews.rows import parse_ctaxnews_row
from search_source.flk.docx import parse_docx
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
# 财政部 was5 搜索后端（search.mof.gov.cn/was5/web/search）GET/POST 均读超时，
# 改用官网稳定可访问的栏目页做标题检索：纯 HTTP 并发，约 3 s 返回真实官方文章。
MOF_PAGES = (
    "https://szs.mof.gov.cn/zhengcefabu/",
    "https://szs.mof.gov.cn/zhengcejiedu/",
    "https://gss.mof.gov.cn/gzdt/zhengcefabu/",
    "https://www.mof.gov.cn/zhengwuxinxi/zhengcefabu/",
)
MOF_PAGE_DEPTH = 12
_MOF_LINK = re.compile(r'<a[^>]+href=["\']([^"\']+/t\d{8}_\d+\.htm)["\'][^>]*>(.*?)</a>', re.S | re.I)
_MOF_BLOCK = re.compile(r'/(guanyuwomen|jigoushezhi|about|english|jgsz)/', re.I)
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
# 冷启动实测 chinatax 单标签 TLS+首响可达 1.03 s；单次尝试 0.9 s 会把健康请求误判为失败，
# 故放宽到 1.5 s/次、总预算 3.0 s（仍保持「总预算内最多 2 次尝试，不叠乘超时」）。
_TIMEOUT = 3.0
_TRY_TIMEOUT = 1.5
_MOF_TIMEOUT = 5.0
# chinatax 标签级失败的重试预算（秒）：与首轮分离，失败标签以新预算并行重试一次
_RETRY_BUDGET = 2.0
# 母法保底补取预算（秒）：聚合结果缺失税种母法时，按母法标题定向补取 chinatax「法律」标签与 flk
_RESCUE_BUDGET = 2.0
# 瞬时网络异常只做短冷却；命中真实风控（429/WAF 字面）才用长冷却，避免一次抖动封禁整源
_TRANSIENT_COOLDOWN = PC.TRANSIENT_COOLDOWN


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


def _chinatax_labels(keyword: str, labels, filters: dict | None = None,
                     budget: float = _TIMEOUT) -> list[dict]:
    """并发抓取 chinatax 指定标签；失败标签以新预算并行重试一次，仍失败丢弃该标签。

    标签级失败与空结果严格区分：空结果（上游确实 0 条）不触发重试；
    请求异常（超时/网络/解析）才重试。仍失败的标签由母法保底兜住，
    避免如「法律」标签整批丢失导致《增值税法》从首屏消失、实施条例顶到第一位。
    """
    f = filters or {}
    labels = list(labels)

    def one(label: str, deadline: float) -> tuple[list[dict], bool]:
        try:
            j = _request_json("GET", FAST_LAW_SOURCES["chinatax"],
                              params=_params_for_chinatax(keyword, label, f),
                              headers=_HEADERS, deadline=deadline)
            sa = j.get("searchResultAll") or {}
            rows = [parse_chinatax_row(x, label) for x in (sa.get("searchTotal") or [])]
            # 上游 show=title 实测不生效，显式标题范围在本地按标题剔除全文命中的无关文章
            if f.get("scope") == "title":
                rows = [r for r in rows if QT.title_relevant(r.get("title", ""), keyword)]
            return rows, True
        except (requests.RequestException, ValueError, RuntimeError, TimeoutError, KeyError):
            return [], False

    dl1 = time.monotonic() + budget
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(labels))) as pool:
        pairs = list(pool.map(lambda lb: one(lb, dl1), labels))
    retry_idx = [i for i, (_rows, ok) in enumerate(pairs) if not ok]
    if retry_idx:
        dl2 = time.monotonic() + _RETRY_BUDGET
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(retry_idx))) as pool:
            for i, (rows2, ok2) in zip(retry_idx, pool.map(lambda i: one(labels[i], dl2), retry_idx)):
                if ok2:
                    pairs[i] = (rows2, True)
    rows, seen = [], set()
    for part, _ok in pairs:
        for row in part:
            key = row.get("uid") or row.get("url")
            if row.get("url") and key and key not in seen:
                seen.add(key)
                rows.append(row)
    return rows


def _chinatax_supplement(keyword: str, filters: dict | None = None) -> list[dict]:
    """全库补充通道：七标签只收文件类，政策问答/典型案例/执行口径等散见新闻发布等栏目。"""
    rows = _chinatax_labels(keyword, ("",), filters)
    return [r for r in rows if QT.title_relevant(r.get("title", ""), keyword)]


def _chinatax(keyword: str, filters: dict | None = None) -> tuple[list[dict], str]:
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        main = pool.submit(_chinatax_labels, keyword, CHINATAX_LABELS, filters)
        extra = pool.submit(_chinatax_supplement, keyword, filters)
        rows = main.result()
        seen = {r.get("uid") or r.get("url") for r in rows}
        for row in extra.result():
            key = row.get("uid") or row.get("url")
            if key and key not in seen:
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
        "searchType": 2 if f.get("match") == "fuzzy" else 1,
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


# 内存态短 TTL 结果复用（零磁盘）：同关键词重复检索不重复撞上游频控
_wechat_cache: dict[tuple, tuple[float, list[dict]]] = {}
_WECHAT_CACHE_TTL = 60.0


def _wechat(keyword: str, filters: dict | None = None) -> tuple[list[dict], str]:
    """微信公众号纯 HTTP 通道（元宝垂直档），零 CDP 壳、零子进程。

    复用 wechat/fetch.py 的正式入口 search_yuanbao_http 与 finalize_search，
    保证 Web 进程内直取与 CLI 取数完全同口径；统一走内存态节流、冷却与短 TTL 复用。
    """
    from search_source.wechat import fetch as WF
    f = filters or {}
    tf = str(f.get("time_filter") or "")
    sort = str(f.get("sort") or "relevance")
    ckey = (keyword, tf, sort)
    hit = _wechat_cache.get(ckey)
    if hit and time.time() - hit[0] < _WECHAT_CACHE_TTL:
        return hit[1], "wechat"
    if PC.cooldown_left("wechat") > 0:
        return [], "wechat"
    queries = WF.expand_queries(keyword, tf, 3 if tf and tf != "all" else 1)
    merged: dict = {}
    short = False
    for q in queries:
        data = WF.search_yuanbao_http(q)
        if data.get("shortCircuit"):
            # 上游频控短接：等待内存态冷却后重发一次，吸收瞬时窗口，仍失败才标记冷却
            time.sleep(WF.YB_COOLDOWN_SEC)
            data = WF.search_yuanbao_http(q)
        if not data.get("rows"):
            short = short or bool(data.get("shortCircuit"))
            continue
        for row in data["rows"]:
            if isinstance(row, dict) and row.get("title"):
                merged.setdefault((row["title"], row.get("date") or ""), row)
    if not merged:
        if short:
            PC.mark_blocked("wechat", "yuanbao_short_circuit", WF.YB_COOLDOWN_SEC)
        return [], "wechat"
    PC.mark_ok("wechat")
    final = WF.finalize_search({"rows": list(merged.values()), "total": len(merged),
                                "channel": "yuanbao"}, keyword, 0, tf, sort)
    rows = []
    for row in (final.get("rows") or []):
        if isinstance(row, dict):
            row["source"] = "wechat"
            rows.append(row)
    if rows:
        _wechat_cache[ckey] = (time.time(), rows)
    return rows, "wechat"


def _mof(keyword: str, filters: dict | None = None) -> tuple[list[dict], str]:
    """财政部官网栏目页并发检索；按关键词过滤标题，返回真实 mof.gov.cn 文章。"""
    urls = [base if i == 0 else f"{base}index_{i}.htm"
            for base in MOF_PAGES for i in range(MOF_PAGE_DEPTH)]
    deadline = time.monotonic() + _MOF_TIMEOUT

    def one(url: str) -> str:
        try:
            r = _request("GET", url, headers=_HEADERS,
                         deadline=deadline, try_timeout=2.5)
            # 栏目页响应头常不带 charset，requests 默认 ISO-8859-1 会把中文解成乱码
            r.encoding = "utf-8"
            return r.text
        except (requests.RequestException, ValueError, RuntimeError, TimeoutError):
            return ""

    rows, seen = [], set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for base, text in zip(urls, pool.map(one, urls)):
            for href, inner in _MOF_LINK.findall(text):
                u = urllib.parse.urljoin(base, href).split("#")[0]
                host = urllib.parse.urlparse(u).hostname or ""
                if not host.endswith("mof.gov.cn") or host.startswith("search.") or _MOF_BLOCK.search(u):
                    continue
                title = re.sub(r"\s+", " ", strip_search_tags(inner).strip())
                ident = re.search(r"/t(\d{8}_\d+)\.htm", u)
                key = ident.group(1) if ident else u
                if len(title) < 4 or title.startswith("http") or "mofgovcn" in title or key in seen:
                    continue
                if keyword not in title:
                    continue
                seen.add(key)
                rows.append(parse_mof_row(u, title))
    return rows, "mof"


def _run_http(fn, keyword: str, filters: dict | None = None,
              site: str = "") -> tuple[list[dict], str]:
    """单源查询：内存态节流/冷却 → 整串 0 命中时逐词补查并按共现过滤。"""
    if site and not PC.acquire(site):
        # 节流未放行是「本轮没发出请求」，不是「上游明确 0 条」；如实上抛供上层短等待重试
        raise RuntimeError(f"{site}: throttled")
    try:
        rows, src = fn(keyword, filters)
        return QT.term_fallback(rows, keyword, lambda t: fn(t, filters)[0]), src
    except (requests.RequestException, ValueError, RuntimeError, TimeoutError):
        if site:
            # 瞬时抖动只短冷却，避免一次失败把后续 8 秒内所有检索的该源全抹掉
            PC.mark_blocked(site, "http_error", _TRANSIENT_COOLDOWN)
        raise


# 纯 HTTP 取数函数名表：成员资格由 FAST_HTTP_SOURCES（SOURCES 单一来源）过滤；
# 按名解析以便 monkeypatch 与局部替换生效（不静态绑定函数对象）
_HTTP_SEARCH_FNS = {k: "_" + k for k in FAST_HTTP_SOURCES}


def fetch_source_confirmed(keyword: str, source: str,
                           filters: dict | None = None) -> tuple[list[dict], bool]:
    """纯 HTTP 单源取数并回报上游是否应答：answered=False 表示通道失败需回退子进程。"""
    fn_name = _HTTP_SEARCH_FNS.get(source)
    if fn_name is None or (source == "flk" and PC.cooldown_left("flk") > 0):
        return [], False
    try:
        rows, _src = _run_http(globals()[fn_name], keyword, filters, site=source)
        return rows or [], True
    except (requests.RequestException, ValueError, KeyError, RuntimeError, TimeoutError):
        return [], False


def fetch_source(keyword: str, source: str, filters: dict | None = None) -> dict[str, list[dict]]:
    """纯 HTTP 单源统一入口，供首屏、后台与单源重试共用。"""
    rows, answered = fetch_source_confirmed(keyword, source, filters)
    return {source: rows} if answered and rows else {}


# 非 WAF 源详情页纯 HTTP 直读正文，不再为读一条公告起 CDP 壳。
_HTTP_READ_SOURCES = tuple(k for k, v in _SOURCES.items() if v.http_read)
_FLK_DETAIL_API = "https://flk.npc.gov.cn/law-search/search/flfgDetails"
_FLK_DOWNLOAD_API = "https://flk.npc.gov.cn/law-search/download/pc"
_FLK_SKELETON_THRESHOLD = 200
_FLK_DOCX_BUDGET = 8.0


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
            body = "\n".join(parts)
            if len(body) >= _FLK_SKELETON_THRESHOLD:
                return body
            # content 节点树多为章条骨架（正文文字为空）：官方 docx 才是实质条文
            flk_hdr = {**_HEADERS, "Referer": "https://flk.npc.gov.cn/"}
            dl = _request_json("GET", _FLK_DOWNLOAD_API,
                               params={"format": "docx", "bbbs": bbbs}, headers=flk_hdr,
                               deadline=time.monotonic() + _FLK_DOCX_BUDGET, try_timeout=5.0)
            signed = str((dl.get("data") or {}).get("url")
                         or (dl.get("data") or {}).get("urlIn") or "")
            if signed:
                r = _request("GET", signed, headers=flk_hdr,
                             deadline=time.monotonic() + _FLK_DOCX_BUDGET, try_timeout=5.0)
                paras = parse_docx(getattr(r, "content", b"")) if getattr(r, "status_code", 200) == 200 else []
                if paras:
                    return "\n".join(paras)
            return body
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


def _fetch_law_one(fn, keyword: str, filters: dict | None, src: str):
    """单源取数三态：flk 冷却/节流未放行返回 "skipped"；请求异常返回 "error"；空结果返回 []。"""
    if src == "flk" and PC.cooldown_left("flk") > 0:
        return "skipped"
    try:
        rows, _ = _run_http(fn, keyword, filters, site=src)
        return rows
    except RuntimeError as exc:
        return "skipped" if "throttled" in str(exc) else "error"
    except (requests.RequestException, ValueError, KeyError, TimeoutError):
        return "error"


def _merge_groups(out: dict[str, list[dict]], failed: list[str],
                  src: str, rows: list[dict] | None) -> None:
    """按 uid/url 去重合并单源结果，并在该源有结果时从 failed 摘除。"""
    if not rows:
        return
    merged = list(out.get(src) or [])
    seen = {(r.get("uid") or r.get("url")) for r in merged}
    for r in rows:
        key = r.get("uid") or r.get("url")
        if r.get("url") and key and key not in seen:
            seen.add(key)
            merged.append(r)
    if merged:
        out[src] = merged
        if src in failed:
            failed.remove(src)


def _collect_law_result(out: dict[str, list[dict]], failed: list[str],
                        src: str, res) -> None:
    if isinstance(res, str):
        if src not in failed:
            failed.append(src)
        return
    _merge_groups(out, failed, src, res)
    # 上游应答 0 条也占位空组：来源标签显示「0 条」而非静默消失，并从失败清单摘除
    if not out.get(src):
        out[src] = []
        if src in failed:
            failed.remove(src)


def _fetch_law_groups(keyword: str, filters: dict | None = None
                      ) -> tuple[dict[str, list[dict]], list[str]]:
    """首屏并发取 chinatax/flk/ctaxnews 三源，返回 (命中分组, 真实失败源)。

    失败源只含真实请求异常与 flk 节流/冷却跳过；上游明确 0 条不算失败。
    瞬时失败自动做一轮短延迟重试（含短冷却等待），尽量在用户无感的情况下消除失败；
    仅持续失败才上报给界面「未取到 · 重试该源」。
    """
    fns = (("chinatax", _chinatax), ("flk", _flk), ("ctaxnews", _ctaxnews))
    out: dict[str, list[dict]] = {}
    failed: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futs = {src: pool.submit(_fetch_law_one, fn, keyword, filters, src)
                for src, fn in fns}
        for src, fut in futs.items():
            _collect_law_result(out, failed, src, fut.result())
    if failed:
        # 短冷却等待后自动补一轮：取最大短冷却只睡一次，吸收瞬时抖动/节流误伤
        waits = [PC.cooldown_left(src) for src in failed]
        short = [w for w in waits if 0 < w <= _TRANSIENT_COOLDOWN + 0.5]
        if short:
            time.sleep(max(short) + 0.05)
        fn_map = dict(fns)
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(failed)) as pool:
            futs = {src: pool.submit(_fetch_law_one, fn_map[src], keyword, filters, src)
                    for src in failed}
            for src, fut in futs.items():
                _collect_law_result(out, failed, src, fut.result())
    return out, failed


def _title_matches_parent(row: dict, parent: str) -> bool:
    """母法标题精确匹配（剥高亮标签、去空白）：排除「中华人民共和国增值税法实施条例」这类包含母法全名的下位件。"""
    title = re.sub(r"\s+", "", strip_search_tags(str(row.get("title") or "")))
    return bool(title) and title == parent


def _parent_law_present(groups: dict[str, list[dict]], parent: str) -> bool:
    for rows in groups.values():
        for row in rows:
            if _title_matches_parent(row, parent):
                return True
    return False


def _apply_parent_law_rescue(keyword: str, filters: dict | None, groups: dict[str, list[dict]],
                             failed: list[str]) -> tuple[dict[str, list[dict]], list[str]]:
    """母法保底：聚合结果缺失税种母法（如《中华人民共和国增值税法》）时，
    按母法标题对 chinatax「法律」标签与 flk 并行定向补取一次，只保留标题精确等于
    母法的行，防止下位件（实施条例/释义）混入；flk 冷却期内只补 chinatax 一路。"""
    parent = re.sub(r"\s+", "", str((resolve_tax_type(keyword) or {}).get("parent_law") or ""))
    if not parent or _parent_law_present(groups, parent):
        return groups, failed

    def law_part() -> list[dict]:
        return [r for r in _chinatax_labels(parent, ("法律",), filters, budget=_RESCUE_BUDGET)
                if _title_matches_parent(r, parent)]

    def flk_part() -> list[dict]:
        left = PC.cooldown_left("flk")
        if 0 < left <= _TRANSIENT_COOLDOWN + 0.5:
            time.sleep(left + 0.05)
        if not PC.acquire("flk"):
            return []
        try:
            rows, _ = _flk(parent, filters)
        except (requests.RequestException, ValueError, KeyError, RuntimeError, TimeoutError):
            return []
        return [r for r in rows if _title_matches_parent(r, parent)]

    rescue: dict[str, list[dict]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for src, fut in (("chinatax", pool.submit(law_part)), ("flk", pool.submit(flk_part))):
            rows = fut.result()
            if rows:
                rescue[src] = rows
    out = {k: list(v) for k, v in groups.items()}
    failed = list(failed)
    for src, rows in rescue.items():
        _merge_groups(out, failed, src, rows)
    return out, failed


def fetch_law_status(keyword: str, filters: dict | None = None
                     ) -> tuple[dict[str, list[dict]], list[str]]:
    """首屏并发取 chinatax/flk/ctaxnews 三源，返回 (命中分组, 真实失败源)；
    聚合结果缺失税种母法时触发母法保底定向补取。"""
    out, failed = _fetch_law_groups(keyword, filters)
    return _apply_parent_law_rescue(keyword, filters, out, failed)


def fetch_law(keyword: str, filters: dict | None = None) -> dict[str, list[dict]]:
    """兼容旧契约（eval/单测）：与 fetch_law_status 共用同一取数与母法保底链路。"""
    out, _failed = fetch_law_status(keyword, filters)
    return out
