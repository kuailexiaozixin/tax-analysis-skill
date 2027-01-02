#!/usr/bin/env python3
"""FastHTML 应用装配：显式路由 + HTMX 片段 + 表单校验后调用 service。"""
from __future__ import annotations

import concurrent.futures
import threading
import time
import urllib.parse
import uuid
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.fetch import pacing as PC # noqa: E402
from scripts.fetch.fast_http import FAST_HTTP_SOURCES # noqa: E402
from scripts.aggregate import cross_source # noqa: E402

from fasthtml.common import Link, Script, Style, fast_app
from fastcore.xml import to_xml
from starlette.responses import HTMLResponse, JSONResponse

from web import formatter, original, service, views
from web.ui.blocks import results as R

# 渐进式检索的后台任务表：job_id -> {"created", "law", "form", "events", "pushed"}
# 兼容三元组 (event, outcome, law) 的调用方。
_JOBS: dict[str, tuple | dict] = {}
_LATEST_JOB = ""
JOB_TTL = 300.0
SOURCE_CHAIN = ("mof", "shui5", "wechat")
# 按源硬超时（秒）：shui5 源内 WAF/站点限流冷却为 60 s，另有导航/节拍开销，
# 15 s 会在源内冷却结束前强杀子进程；此处用 120 s 覆盖一次冷却+一次重取。
# wechat 为进程内纯 HTTP 元宝通道，短接频控后重发，给足 45 s 预算。
SOURCE_TIMEOUTS = {"mof": 20.0, "shui5": 120.0, "wechat": 45.0}
# 「重试该源」可重取的源：后台链三源 + 纯 HTTP 快通道法律源（由 SOURCES 单一派生）
RETRY_SOURCES = SOURCE_CHAIN + tuple(s for s in FAST_HTTP_SOURCES if s not in SOURCE_CHAIN)


def _source_timeout(source: str) -> float:
    return SOURCE_TIMEOUTS.get(source, 15.0)


def _prune_jobs():
    """按 TTL 清理过期任务，并限制活跃任务上限。"""
    now = time.time()
    for k in list(_JOBS):
        entry = _JOBS[k]
        created = entry.get("created", 0) if isinstance(entry, dict) else 0
        if created and now - created > JOB_TTL:
            _JOBS.pop(k, None)
    while len(_JOBS) > 32:
        oldest = min(_JOBS, key=lambda k: _JOBS[k].get("created", 0) if isinstance(_JOBS[k], dict) else 0)
        _JOBS.pop(oldest, None)


def _new_job(law: dict, form) -> str:
    global _LATEST_JOB
    _prune_jobs()
    job = uuid.uuid4().hex[:12]
    _LATEST_JOB = job
    _JOBS[job] = {
        "created": time.time(), "law": law, "form": dict(form),
        "events": {s: (threading.Event(), None) for s in SOURCE_CHAIN},
        "pushed": {}, "enrichments": {}, "enrich_done": threading.Event(),
    }
    for i, row in enumerate(law.get("rows") or []):
        _JOBS[job]["pushed"][_row_key(row)] = (i, _row_sig(row))
    _JOBS[job]["next_idx"] = len(law.get("rows") or [])
    return job


def _row_key(row: dict) -> str:
    return "|".join(str(row.get(k) or "") for k in ("uid", "url", "title"))


def _row_sig(row: dict) -> str:
    """卡片可变元数据签名：同文核对补全后触发单卡 OOB 更新。"""
    return "|".join(str(row.get(k) or "") for k in ("status", "status_raw", "effective_date", "verified_by"))


def _set_source_outcome(job: str, source: str, outcome):
    entry = _JOBS.get(job)
    if not isinstance(entry, dict):
        return
    ev, _ = entry["events"].setdefault(source, (threading.Event(), None))
    entry["events"][source] = (ev, outcome)
    ev.set()


def _slot(url: str, label: str = "正在检索实务解读…") -> str:
    return (f'<div id="practice-slot" hx-get="{url}" hx-trigger="load" '
            f'hx-swap="outerHTML" class="practice-loading">{label}</div>')


def _source_url(job: str, source: str, form) -> str:
    q = {k: str(v) for k, v in form.items() if k != "keyword"}
    q.update(job=job, source=source, keyword=str(form.get("keyword") or ""))
    return "/search/source?" + urllib.parse.urlencode(q)


def _next_source(source: str) -> str:
    try:
        return SOURCE_CHAIN[SOURCE_CHAIN.index(source) + 1]
    except (ValueError, IndexError):
        return "enrich" if source == SOURCE_CHAIN[-1] else ""


def _sort_merged(rows: list[dict], keyword: str) -> list[dict]:
    """增量合并后统一交由聚合层 sort_rows 排序；Web 排序不含日期。"""
    from scripts.aggregate import aggregator as A
    return A.sort_rows(A.merge_rows(rows), keyword)


def _delta_html(job: str, *, next_source: str = "") -> str:
    """逐源增量片段：追加新卡片 + OOB 更新摘要，保留阅读/滚动/源标签状态。"""
    entry = _JOBS.get(job)
    law = entry["law"] if isinstance(entry, dict) else entry[2]
    events = entry.get("events", {}) if isinstance(entry, dict) else {}
    form = entry.get("form", {}) if isinstance(entry, dict) else {}
    keyword = str((law or {}).get("keyword") or form.get("keyword") or "")
    all_rows = list((law or {}).get("rows") or [])
    ok, failed = [], []
    recovered = set()
    for src, (ev, o) in events.items():
        if not ev.is_set():
            continue
        if o is None:
            failed.append(src)
            continue
        all_rows.extend(o.get("rows") or [])
        ok.extend(o.get("ok_sources") or [])
        recovered.update(o.get("ok_sources") or [])
        failed.extend(o.get("failed_sources") or [])
    # 手动重试成功后，该源从首屏/历史的失败清单中摘除，界面失败标签随之消失
    law_failed = [s for s in ((law or {}).get("failed_sources") or []) if s not in recovered]
    failed = list(dict.fromkeys(law_failed + [s for s in failed if s not in recovered]))
    rows = _sort_merged(all_rows, keyword) if all_rows else []
    rows = cross_source.attach_enrich_urls(rows)
    if isinstance(entry, dict) and entry.get("enrich_done").is_set() and rows:
        rows = cross_source.apply_enrichments(rows, entry.get("enrichments") or {})
    pushed = entry.setdefault("pushed", {}) if isinstance(entry, dict) else {}
    current = {_row_key(r): r for r in rows}
    removed_ids, updated = [], []
    for key in list(pushed):
        if key not in current:
            removed_ids.append(f'result-card-{pushed.pop(key)[0]}')
    idx = entry.get("next_idx", len(pushed))
    new_rows, new_indices = [], []
    for row in rows:
        key = _row_key(row)
        sig = _row_sig(row)
        if key in pushed:
            card_idx, old_sig = pushed[key]
            if sig != old_sig:
                pushed[key] = (card_idx, sig)
                updated.append((card_idx, row))
            continue
        if key and key not in pushed:
            pushed[key] = (idx, sig)
            new_indices.append(idx)
            idx += 1
            new_rows.append(row)
    if isinstance(entry, dict):
        entry["next_idx"] = idx
    merged = dict(law or {})
    merged["rows"] = rows
    merged["total"] = len(rows)
    merged["kind"] = "results" if rows else ("empty" if (law or {}).get("ok_sources") else "error")
    merged["ok_sources"] = list(dict.fromkeys(list((law or {}).get("ok_sources") or []) + ok))
    merged["failed_sources"] = failed
    summary = {}
    for row in rows:
        s = str(row.get("source") or "")
        if s:
            summary[s] = summary.get(s, 0) + 1
    # 应答 0 条的源占位「0 条」，后台补全完成后不把首屏标签挤掉
    for s in merged["ok_sources"]:
        summary.setdefault(str(s), 0)
    merged["source_summary"] = summary
    merged["message"] = ""
    merged["diagnosis"] = ""
    pending = [s for s, (ev, _o) in events.items() if not ev.is_set()]
    html = to_xml(R._summary_block(merged, job, pending=pending)).replace(
        '<div id="results-summary"', '<div id="results-summary" hx-swap-oob="true"', 1)
    for cid in removed_ids:
        html += f'<div id="{cid}" hx-swap-oob="delete"></div>'
    for card_idx, row in updated:
        card = to_xml(R.result_card(row, card_idx, keyword, (law or {}).get("fetched_at", "")))
        html += f'<div id="result-card-{card_idx}" hx-swap-oob="outerHTML">{card}</div>'
    if new_rows:
        frag = to_xml(R.results_list_fragment(new_rows, keyword=keyword,
                                              fetched_at=(law or {}).get("fetched_at", ""),
                                              indices=new_indices))
        html += frag.replace("<div", '<div hx-swap-oob="beforeend:#results-list"', 1)
    if next_source:
        html += _slot(_source_url(job, next_source, form))
    else:
        # 最后一源（或手动重试）仅返回 OOB 片段，显式删掉发起请求的加载槽，
        # 否则 htmx 4 对纯 OOB 回包不替换原目标，页面会残留「正在检索实务解读…」。
        html += '<div id="practice-slot" hx-swap-oob="delete"></div>'
    return html


def _is_hx(request) -> bool:
    return str(request.headers.get("HX-Request", "")).lower() == "true"


def _is_latest_job(job: str) -> bool:
    """仅最新任务可继续向页面追加增量；兼容测试直接注入 _JOBS 且未设置 _LATEST_JOB 的场景。"""
    return bool(job) and (job == _LATEST_JOB or not _LATEST_JOB)


def _partial(request, node):
    return node if _is_hx(request) else views.fragment_page(node)


def _search_response(request, form):
    keyword = str(form.get("keyword") or "").strip()
    parsed, _ = service.parse_search_form(form)
    progressive = bool(parsed and parsed["mode"] == "aggregate")
    if progressive:
        # 第一阶段：法律法规纯 HTTP 快速通道先返回；失败回退全量 CDP，实务解读后台逐源流式补全
        law = service.fast_law_from_form(form)
        if law is None:
            outcome = service.search_from_form(form)
            node = formatter.results_panel(outcome)
            return HTMLResponse(to_xml(node)) if _is_hx(request) else views.home(keyword=keyword, results_node=node)
        cross_source.attach_enrich_urls(law.get("rows") or [])
        job = _new_job(law, form)

        def _bg():
            def run_mof():
                o = None
                try:
                    o = service.fast_background_from_form(form)
                except Exception:
                    pass
                if o is None:
                    # 财政部 HTTP 偶发超时/TRS 占位页时，按统一路线交 CDP 兜底
                    try:
                        o = service.cdp_source_from_form(form, "mof", timeout=20)
                    except Exception:
                        o = None
                _set_source_outcome(job, "mof", o)

            def run_cdp():
                # shui5 走 CDP 隐藏 worker 页，wechat 走进程内纯 HTTP 直连；两源串行推进
                for src in SOURCE_CHAIN[1:]:
                    if src == "wechat":
                        # 微信公众号走进程内纯 HTTP 直连（零 CDP 壳、零子进程），
                        # 短接冷却窗口内有界等待后再取，避免连续检索误报未取到。
                        left = PC.cooldown_left("wechat")
                        if 0 < left <= 15.0:
                            time.sleep(left + 0.05)
                        try:
                            o = service.fast_background_from_form(form, "wechat")
                        except Exception:
                            o = None
                            PC.mark_blocked("wechat", "http_error", PC.TRANSIENT_COOLDOWN)
                        _set_source_outcome(job, src, o)
                        continue
                    left = PC.cooldown_left(src)
                    if left > 0:
                        # 短冷却（瞬时抖动）等待后照常取数，不直接判「未取到」；
                        # 仅真实风控长冷却才跳过，避免误伤正常检索。
                        if left <= 3.0:
                            time.sleep(left + 0.05)
                        else:
                            _set_source_outcome(job, src, None)
                            continue
                    if not PC.acquire(src):
                        _set_source_outcome(job, src, None)
                        continue
                    failed = False
                    try:
                        o = service.fast_source_from_form(form, src, timeout=_source_timeout(src))
                    except Exception:
                        o, failed = None, True
                    if failed:
                        # 仅异常/超时记短冷却；正常空结果不封禁，用户仍可重试
                        PC.mark_blocked(src, "cdp_timeout", 3.0)
                    _set_source_outcome(job, src, o)

            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    f_cdp = pool.submit(run_cdp)
                    run_mof()
                    f_cdp.result()
            except Exception:
                pass
            finally:
                # 兜底：任何未预期异常也不让下一次等待卡满超时，未完成的源按失败事件收口
                for src in SOURCE_CHAIN:
                    entry = _JOBS.get(job)
                    if isinstance(entry, dict):
                        ev, _old = entry["events"].get(src, (None, None))
                        if ev is not None and not ev.is_set():
                            _set_source_outcome(job, src, None)
            # 同文核对补齐（仅归一文号完全一致），置于后台链尾，不占首屏预算
            entry = _JOBS.get(job)
            if isinstance(entry, dict):
                all_rows = list((law or {}).get("rows") or [])
                for _, outcome in entry["events"].values():
                    if outcome:
                        all_rows.extend(outcome.get("rows") or [])
                try:
                    entry["enrichments"] = cross_source.build_enrichments(all_rows)
                except Exception:
                    entry["enrichments"] = {}
                entry["enrich_done"].set()

        threading.Thread(target=_bg, daemon=True).start()
        node = formatter.results_panel(law, job)
        q = {k: str(v) for k, v in form.items() if k != "keyword"}
        q.update(job=job, keyword=keyword)
        slot = _slot("/search/practice?" + urllib.parse.urlencode(q))
        panel = to_xml(node)
        pos = panel.rfind("</section>")
        html = panel[:pos] + slot + panel[pos:] if pos >= 0 else panel + slot
        if _is_hx(request):
            return HTMLResponse(html)
        return views.home(keyword=keyword, results_node=html)
    outcome = service.search_from_form(form)
    node = formatter.results_panel(outcome)
    if _is_hx(request):
        return node
    return views.home(keyword=keyword, results_node=node)


def _wait_source(job: str, source: str, wait: float):
    entry = _JOBS.get(job)
    if entry is None:
        return None
    if isinstance(entry, tuple):
        ev, outcome, _ = entry
        ev.wait(timeout=wait)
        return outcome
    ev, outcome = entry["events"].get(source, (threading.Event(), None))
    ev.wait(timeout=wait)
    return outcome


def create_app():
    app, rt = fast_app(
        pico=False,
        key_fname=str(Path(__file__).resolve().parent / ".sesskey"),
        title="税法依据实时检索",
        hdrs=(
            Style(views.CSS),
            Script(views.JS),
            Link(rel="icon", type="image/svg+xml", href=(
                "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
                "%3Crect width='64' height='64' rx='12' fill='%230e4f77'/%3E"
                "%3Ctext x='32' y='43' font-size='30' text-anchor='middle' fill='%23f8fcff'"
                " font-family='Arial'%3ET%3C/text%3E%3C/svg%3E"
            )),
        ),
    )

    @rt("/", methods=["GET"])
    def home_page():
        return views.home()

    @rt("/search", methods=["POST"])
    async def search_post(request):
        form = await request.form()
        return _search_response(request, form)

    @rt("/search/practice", methods=["GET"])
    def practice_get(request):
        """流式首站：等待财政部纯 HTTP 完成，增量合并并衔接 shui5。"""
        job = str(request.query_params.get("job") or "")
        entry = _JOBS.get(job)
        if entry is None or not _is_latest_job(job):
            return HTMLResponse("")
        if isinstance(entry, tuple):
            ev, practice, law = entry
            ev.wait(timeout=60)
            if _JOBS.get(job) is not entry or not _is_latest_job(job):
                return HTMLResponse("")
            _JOBS.pop(job, None)
            rows = list(law.get("rows") or []) + list((practice or {}).get("rows") or [])
            merged = dict(law)
            merged["rows"] = rows
            merged["ok_sources"] = list(dict.fromkeys(
                list(law.get("ok_sources") or []) + list((practice or {}).get("ok_sources") or [])))
            merged["failed_sources"] = list(dict.fromkeys(
                list(law.get("failed_sources") or []) + list((practice or {}).get("failed_sources") or [])))
            merged["rows"] = _sort_merged(rows, str(law.get("keyword") or ""))
            merged["total"] = len(merged["rows"])
            if merged["rows"]:
                # 首段为空、实务补全后有条目：升级为结果态，避免仍顶着「未检索到」标题与提示
                merged["kind"] = "results"
                merged["ok"] = True
                merged["status"] = "ok"
                merged["message"] = ""
            summary = {}
            for r in merged["rows"]:
                s = str(r.get("source") or "")
                if s:
                    summary[s] = summary.get(s, 0) + 1
            for s in merged["ok_sources"]:
                summary.setdefault(str(s), 0)
            merged["source_summary"] = summary
            html = to_xml(R._summary_block(merged, "")).replace(
                '<div id="results-summary"', '<div id="results-summary" hx-swap-oob="true"', 1)
            law_idx = {_row_key(r): i for i, r in enumerate(law.get("rows") or [])}
            current = {_row_key(r) for r in merged["rows"]}
            for key, i in law_idx.items():
                if key not in current:
                    html += f'<div id="result-card-{i}" hx-swap-oob="delete"></div>'
            new_rows = [r for r in merged["rows"] if _row_key(r) not in law_idx]
            if new_rows:
                frag = to_xml(R.results_list_fragment(new_rows, len(law_idx),
                                                      str(law.get("keyword") or ""),
                                                      law.get("fetched_at", "")))
                html += frag.replace("<div", '<div hx-swap-oob="beforeend:#results-list"', 1)
            return HTMLResponse(html)
        _wait_source(job, "mof", _source_timeout("mof") + 1)
        if _JOBS.get(job) is not entry or not _is_latest_job(job):
            return HTMLResponse("")
        return HTMLResponse(_delta_html(job, next_source="shui5"))

    @rt("/search/source", methods=["GET"])
    def source_get(request):
        """逐源流式：该源完成即追加卡片并衔接下一源；失败附「重试该源」入口。"""
        job = str(request.query_params.get("job") or "")
        src = str(request.query_params.get("source") or "")
        entry = _JOBS.get(job)
        if entry is None or not isinstance(entry, dict) or not _is_latest_job(job):
            return HTMLResponse("")
        if src == "enrich":
            entry["enrich_done"].wait(timeout=5)
            if _JOBS.get(job) is not entry or not _is_latest_job(job):
                return HTMLResponse("")
            return HTMLResponse(_delta_html(job, next_source=""))
        _wait_source(job, src, _source_timeout(src) + 3)
        if _JOBS.get(job) is not entry or not _is_latest_job(job):
            return HTMLResponse("")
        return HTMLResponse(_delta_html(job, next_source=_next_source(src)))

    @rt("/retry-source", methods=["POST"])
    async def retry_source_post(request):
        """单源真实重取：成功后增量追加卡片、更新计数并移除失败标签。"""
        form = await request.form()
        job = str(form.get("job") or "")
        src = str(form.get("source") or "")
        entry = _JOBS.get(job)
        if not isinstance(entry, dict) or src not in RETRY_SOURCES or not _is_latest_job(job):
            return HTMLResponse("")
        try:
            outcome = service.fast_source_from_form(entry["form"], src, timeout=_source_timeout(src))
            if outcome is None and src == "mof":
                outcome = service.cdp_source_from_form(entry["form"], src, timeout=_source_timeout(src))
        except Exception:
            outcome = None
        _set_source_outcome(job, src, outcome)
        return HTMLResponse(_delta_html(job))

    @rt("/meta/enrich", methods=["GET"])
    def meta_enrich_get(request):
        """按需详情页补充：点击卡片时异步读 ctaxnews 法规库，补生效日期与有效级别。"""
        url = str(request.query_params.get("url") or "")
        if not url.startswith(("https://www.ctaxnews.com.cn/law/", "http://www.ctaxnews.com.cn/law/")):
            return JSONResponse({})
        info = cross_source.fetch_ctaxnews_detail(url)
        if not (info.get("status_raw") or info.get("effective_date")):
            return JSONResponse({})
        return JSONResponse({
            "status": info.get("status") or "unknown",
            "status_raw": info.get("status_raw") or "",
            "effective_date": info.get("effective_date") or "",
            "verified_by": "经中国税务报同文核对",
        })

    @rt("/filters", methods=["GET"])
    def filters_get(request):
        q = request.query_params
        values = {key: q.get(key, "") for key in q.keys()}
        return _partial(request, formatter.filters_fragment(values))

    @rt("/original", methods=["GET"])
    def original_get(request):
        q = request.query_params
        meta = {key: q.get(key, "") for key in ("title", "doc_no", "date", "source", "url")}
        info = service.fetch_detail(q.get("source", ""), q.get("url", ""), meta)
        return original.original_page(info, keyword=q.get("keyword", ""))

    @rt("/original/interpretations", methods=["GET"])
    def original_interpretations_get(request):
        """原文窗口「官方解读」标签：按法规标题异步定向查官方渠道。"""
        q = request.query_params
        from scripts import official_interpretations as OI
        rows = OI.fetch_official_interpretations(q.get("title", ""), q.get("keyword", ""))
        return HTMLResponse(original.interpretations_panel(rows))

    @rt("/detail", methods=["GET"])
    def detail_get(request):
        q = request.query_params
        meta = {key: q.get(key, "") for key in (
            "title", "doc_no", "date", "status", "status_raw", "tier", "department", "snippet",
        )}
        info = service.fetch_detail(q.get("source", ""), q.get("url", ""), meta)
        return _partial(request, formatter.detail_panel(info))

    @rt("/guide", methods=["GET"])
    def guide_get(request):
        q = request.query_params
        node = formatter.guide_panel(q.get("step", "1"), q.get("nature", ""), q.get("keyword", ""))
        return _partial(request, node)

    @rt("/guide/apply", methods=["POST"])
    async def guide_apply(request):
        form = await request.form()
        return _search_response(request, form)

    @rt("/tool/{tool}", methods=["POST"])
    async def tool_post(request):
        tool = str(request.path_params.get("tool", ""))
        form = await request.form()
        out = service.run_tool(tool, form)
        return _partial(request, formatter.tool_result_panel(out))

    @rt("/health", methods=["GET"])
    def health_get():
        return JSONResponse(service.health())

    @rt("/health-panel", methods=["GET"])
    def health_panel_get(request):
        return _partial(request, formatter.health_panel(service.health()))

    return app
