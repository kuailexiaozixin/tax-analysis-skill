#!/usr/bin/env python3
"""Web 服务层：表单白名单校验、业务层调用、状态映射、工具/详情/健康/引导。"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import urllib.request
from datetime import date as _date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
_PKGROOT = ROOT
if str(_PKGROOT) not in sys.path:
    sys.path.insert(0, str(_PKGROOT))

from scripts.aggregate import aggregator # noqa: E402
from scripts.aggregate import classify # noqa: E402
from scripts.fetch import web_bridge # noqa: E402
from scripts.core._common import STATUS_OK, now_iso # noqa: E402
from web.config import catalog as C  # noqa: E402
from web.core import filters as common_filters  # noqa: E402
from web.core.detail import _valid_url, _extract_body  # noqa: E402
from web.core.guidance import guidance_plan  # noqa: E402

_TIMEOUT = 120
_FILTER_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_last_diagnosis = ""

_SHELL_MSG = (
    "数据源未连接：取数通道暂未就绪，请点击重试；"
    "若持续不可用，请关闭应用窗口后重新双击 启动.bat。"
)
_STATUS_LABELS = {
    "ok": "正常", "empty_confirmed": "上游明确确认为空", "partial": "部分成功",
    "upstream_bug": "上游故障", "blocked_antibot": "命中反爬/验证码",
    "needs_human": "需人工处理", "needs_sync": "站点结构需同步",
    "unsupported": "该模式不支持", "parse_error": "响应解析失败",
    "network_error": "网络层失败", "timeout": "超时", "shell_unavailable": "壳未就绪",
}
_RETRYABLE = {"shell_unavailable", "timeout", "network_error", "upstream_bug", "parse_error", "partial"}
# 源端已自行排序的源：ctaxnews（--sort relevance=本地相关性分层，date=官方发布时间
# 降序透传）、shui5/wechat（官方无排序参数，取数层按 relevance 本地分层）与 flk
# 站点端排序，服务层不再二次重排。
_SOURCE_ORDERED = ("ctaxnews", "shui5", "wechat", "flk")


def _val(form, key: str) -> str:
    if not form:
        return ""
    try:
        value = form.get(key, "")
    except (AttributeError, KeyError, TypeError):
        return ""
    if isinstance(value, (list, tuple)):
        value = value[-1] if value else ""
    return "" if value is None else str(value)


def _set_diagnosis(message: str) -> None:
    global _last_diagnosis
    _last_diagnosis = str(message or "")


def _valid_date(value: str) -> bool:
    if not _FILTER_RE.match(value):
        return False
    try:
        _date.fromisoformat(value)
        return True
    except ValueError:
        return False


def parse_search_form(form) -> tuple[dict | None, str]:
    keyword = _val(form, "keyword").strip()
    if not keyword:
        return None, "请输入检索关键词。"
    if len(keyword) > 200:
        return None, "检索关键词过长（最多 200 字）。"
    # 数据源统一决定检索模式："aggregate"=六源聚合，"single:<源>"=单源精查
    raw_source = _val(form, "source").strip()
    mode = _val(form, "mode").strip()
    if raw_source.startswith("single:"):
        mode, raw_source = "single", raw_source.split(":", 1)[1]
    elif not mode:
        mode = "aggregate" if raw_source in ("", "aggregate") else "single"
    if mode not in ("aggregate", "single"):
        return None, "检索模式无效。"

    source = ""
    filters: dict[str, str] = {}
    # 单源若在 FILTER_SPECS 中声明了同名控件（如三源与 chinatax/flk 的 sort），交给下方单源分支
    # 按源规格校验；否则公共白名单会先把源专属选项（如 chinatax category、ctaxnews date）
    # 误拒。
    source_names = ({spec["name"] for spec in C.FILTER_SPECS.get(raw_source, [])}
                    if mode == "single" else set())
    for key, spec in C.COMMON_FILTERS.items():
        if spec.get("kind") == "date_range" or (key == "source" and mode == "single"):
            continue
        if key in source_names:
            continue
        raw = _val(form, key).strip()
        if not raw:
            continue
        if "options" in spec:
            allowed = [v for v, _ in spec["options"]]
            if raw not in allowed:
                return None, f"筛选条件「{spec['label']}」无效。"
        filters[key] = raw
    for key in ("date_from", "date_to"):
        raw = _val(form, key).strip()
        if raw:
            if not _valid_date(raw):
                return None, f"日期格式无效：「{key}」须为 YYYY-MM-DD。"
            filters[key] = raw
    if filters.get("date_from") and filters.get("date_to") and filters["date_from"] > filters["date_to"]:
        return None, "起始日期不能晚于截止日期。"
    if mode == "single":
        source = raw_source
        if source not in C.SOURCE_LABELS:
            return None, "数据源无效。"
        for spec in C.FILTER_SPECS.get(source, []):
            raw = _val(form, spec["name"]).strip()
            if not raw:
                continue
            kind = spec["kind"]
            if kind == "select":
                allowed = [v for v, _ in spec["options"]]
                if raw not in allowed:
                    return None, f"筛选条件「{spec['label']}」无效。"
            elif kind == "date":
                if not _valid_date(raw):
                    return None, f"日期格式无效：「{spec['label']}」须为 YYYY-MM-DD。"
            elif kind == "number":
                try:
                    num = int(raw)
                except ValueError:
                    return None, f"筛选条件「{spec['label']}」须为整数。"
                if num < int(spec.get("min", 1)) or num > int(spec.get("max", 100000)):
                    return None, f"筛选条件「{spec['label']}」超出允许范围。"
                raw = str(num)
            filters[spec["name"]] = raw
        if filters.get("date_from") and filters.get("date_to"):
            if filters["date_from"] > filters["date_to"]:
                return None, "起始日期不能晚于截止日期。"
    return {"keyword": keyword, "mode": mode, "source": source, "filters": filters}, ""


def _filter_args(req: dict) -> list[str]:
    args: list[str] = []
    for spec in C.FILTER_SPECS.get(req.get("source", ""), []):
        value = req.get("filters", {}).get(spec["name"])
        if value:
            args += [spec["flag"], str(value)]
    return args


def _filter_labels(req: dict) -> dict[str, str]:
    labels: dict[str, str] = {}
    for spec in C.FILTER_SPECS.get(req.get("source", ""), []):
        value = req.get("filters", {}).get(spec["name"])
        if not value:
            continue
        label = value
        if spec["kind"] == "select":
            for opt_value, opt_label in spec["options"]:
                if opt_value == value:
                    label = opt_label
                    break
        labels[spec["label"]] = label
    return labels


def _normalize_rows(rows, source: str) -> list[dict]:
    """结果行归一委托给 scripts.aggregate.aggregator，避免 Web 层重复规则。"""
    return aggregator.normalize_rows(rows, source)


def _temp_out() -> str:
    return web_bridge.make_temp_out()


def _read_out(path: str) -> dict:
    return web_bridge.read_out_json(path)


def _outcome(req: dict, **kw) -> dict:
    mode = req.get("mode", "aggregate")
    source = req.get("source", "")
    base = {
        "kind": "results", "ok": True, "mode": mode,
        "mode_label": C.MODE_LABELS.get(mode, "六源聚合"),
        "keyword": req.get("keyword", ""), "tax": None,
        "source": source, "source_label": C.ALL_LABELS.get(source, ""),
        "filters": _filter_labels(req) if req else {},
        "raw_filters": (req.get("filters") or {}) if req else {},
        "rows": [], "total": 0, "status": "ok", "message": "", "diagnosis": "",
        "ok_sources": [], "failed_sources": [], "source_summary": {},
        "retry": False, "fetched_at": now_iso(),
    }
    base.update(kw)
    return base


def _status_message(status: str, diagnosis: str | None = None) -> str:
    meaning = _STATUS_LABELS.get(status, status or "未知错误")
    msg = f"取数失败（{status or 'error'}）：{meaning}"
    if diagnosis:
        msg += f"。{diagnosis}"
    return msg


def _error_outcome(req: dict, *, status: str, message: str, retry: bool,
                   fetched_at: str = "", diagnosis: str = "", source: str = "") -> dict:
    _set_diagnosis(message)
    return _outcome(
        req, kind="error", ok=False, status=status, message=message,
        diagnosis=diagnosis, retry=retry, fetched_at=fetched_at or now_iso(),
        failed_sources=[source] if source else [], source_summary={},
    )


def _search_single(req: dict) -> dict:
    source = req["source"]
    tmp = _temp_out()
    res = None
    try:
        args = [req["keyword"], *_filter_args(req)]
        res = web_bridge.fetch(source, "search", *args, out=tmp, timeout=_TIMEOUT)
        data = _read_out(tmp) or (res.data if isinstance(res.data, dict) else {})
    finally:
        Path(tmp).unlink(missing_ok=True)
    status = data.get("status") or res.status
    fetched_at = data.get("fetched_at") or now_iso()
    diagnosis = str(data.get("diagnosis") or res.diagnosis or "")
    if res.exit_code == 10 or status == "shell_unavailable":
        return _error_outcome(req, status="shell_unavailable", message=_SHELL_MSG,
                              retry=True, fetched_at=fetched_at, diagnosis=diagnosis,
                              source=source)
    if res.exit_code == 9 or status == "timeout":
        return _error_outcome(req, status="timeout",
                              message="取数超时：数据源响应超时，请稍后重试。",
                              retry=True, fetched_at=fetched_at, diagnosis=diagnosis,
                              source=source)
    if res.exit_code != 0 or status not in ("ok", "empty_confirmed", "partial"):
        return _error_outcome(
            req, status=status, message=_status_message(status, diagnosis),
            retry=status in _RETRYABLE, fetched_at=fetched_at, diagnosis=diagnosis,
            source=source,
        )
    rows = _normalize_rows(data.get("rows") or res.rows, source)
    rows = common_filters.apply_filters(rows, req.get("filters"), req["keyword"])
    # 排序归属（Web 聚合模式不含日期排序；排序按官方支持口径）：
    # - ctaxnews：relevance=本地相关性分层，date=官方发布时间降序（取数层透传
    #   &sort=date，本地不重排）；
    # - shui5 / wechat：官方无排序参数，取数层按 relevance 本地分层；
    # - flk：站点端按 --sort relevance 或默认顺序返回，保留站点顺序；
    # - chinatax：站点按自身匹配顺序返回，默认复用聚合层 sort_rows 做关键词相关度重排
    #   （多词检索常把只命中部分词元的无关件排前），显式 --sort category 时尊重该原生排序；
    # - mof / local_tax：无源端排序，统一由 sort_rows 做相关度重排。
    sort_choice = str((req.get("filters") or {}).get("sort") or "relevance")
    if source not in _SOURCE_ORDERED and sort_choice != "category":
        rows = aggregator.sort_rows(rows, req["keyword"])
    tax = classify.resolve_tax_type(req["keyword"])
    if not rows:
        return _outcome(
            req, kind="empty", ok=True, status="empty_confirmed", tax=tax,
            message="上游已明确返回 0 条结果。", diagnosis=diagnosis,
            ok_sources=[source], source_summary={source: 0}, fetched_at=fetched_at,
        )
    return _outcome(
        req, kind="results", ok=True, status=status, tax=tax,
        rows=rows, total=len(rows), diagnosis=diagnosis,
        ok_sources=[source], source_summary={source: len(rows)}, fetched_at=fetched_at,
    )


def _fast_outcome(req: dict, groups: dict[str, list[dict]],
                  failed: list[str] | None = None) -> dict | None:
    if not any(groups.values()):
        return None  # 全源 0 命中：让位慢链路，不提前终止
    failed = [s for s in (failed or []) if s]
    f = req.get("filters") or {}
    raw = [r for g in groups.values() for r in g]
    rows = aggregator.sort_rows(common_filters.apply_filters(raw, f, req["keyword"]), req["keyword"])
    summary = {k: sum(1 for r in rows if r.get("source") == k) for k in groups}
    if not rows and raw:
        # 上游有结果但被筛选条件全部滤掉：转空态，供界面出现显式「放宽检索」入口
        return _outcome(req, kind="empty", ok=True, status="empty_confirmed",
                        message="上游已返回结果，但当前筛选条件下为 0 条。",
                        ok_sources=list(groups), source_summary=summary,
                        tax=classify.resolve_tax_type(req["keyword"]),
                        failed_sources=failed)
    if not rows:
        return _outcome(req, kind="empty", ok=True, status="empty_confirmed",
                        ok_sources=list(groups), source_summary=summary,
                        tax=classify.resolve_tax_type(req["keyword"]),
                        failed_sources=failed)
    return _outcome(req, rows=rows, total=len(rows), ok_sources=list(groups),
                    source_summary=summary, tax=classify.resolve_tax_type(req["keyword"]),
                    failed_sources=failed)


def fast_law_from_form(form) -> dict | None:
    """纯 HTTP 快速通道：零壳零子进程，亚秒级返回法律法规核心源；失败回退 CDP 链路。"""
    from scripts.fetch import fast_http
    req, err = parse_search_form(form)
    if err or req["mode"] != "aggregate":
        return None
    try:
        groups, failed = fast_http.fetch_law_status(req["keyword"], req.get("filters") or {})
    except (ImportError, OSError, ValueError, TimeoutError, RuntimeError):
        return None
    return _fast_outcome(req, groups, failed)


def fast_background_from_form(form, source: str = "mof") -> dict | None:
    """后台纯 HTTP 阶段：财政部（含 5xx 重试），零壳零子进程；失败返回 None。"""
    from scripts.fetch import fast_http
    req, err = parse_search_form(form)
    if err or req["mode"] != "aggregate":
        return None
    try:
        groups = fast_http.fetch_source(req["keyword"], source, req.get("filters") or {})
    except (ImportError, OSError, ValueError, TimeoutError, RuntimeError):
        return None
    return _fast_outcome(req, groups)


def cdp_source_from_form(form, source: str, timeout: int = 20) -> dict | None:
    """HTTP 快通道失败时的 CDP 兜底：复用源 CLI 与统一行归一口径。"""
    req, err = parse_search_form(form)
    if err or req["mode"] != "aggregate":
        return None
    data = aggregator.fetch_group(req["keyword"], [source], timeout=timeout)
    rows = common_filters.apply_filters(_normalize_rows(data.get("rows") or [], ""),
                                        req.get("filters"), req["keyword"])
    if not rows:
        return None
    return _outcome(req, rows=rows, total=len(rows), ok_sources=[source],
                    source_summary={source: len(rows)},
                    tax=classify.resolve_tax_type(req["keyword"]))


def fast_source_from_form(form, source: str, timeout: float = 15.0) -> dict | None:
    """单源重取：纯 HTTP 源零壳直连；CDP 源按单源硬超时串行取数。"""
    req, err = parse_search_form(form)
    if err or req["mode"] != "aggregate":
        return None
    from scripts.fetch import fast_http
    if source in fast_http.FAST_HTTP_SOURCES:
        return fast_background_from_form(form, source)
    data = aggregator.fetch_group(req["keyword"], [source], timeout=timeout)
    rows = _normalize_rows(data.get("rows") or [], "")
    rows = common_filters.apply_filters(rows, req.get("filters"), req["keyword"])
    if not rows:
        return None
    return _outcome(req, rows=rows, total=len(rows), ok_sources=[source],
                    source_summary={source: len(rows)},
                    tax=classify.resolve_tax_type(req["keyword"]))


def _search_aggregate(req: dict, sources=None, timeout: float = _TIMEOUT) -> dict:
    keyword = req["keyword"]
    data = aggregator.fetch_all(keyword, sources=sources, timeout=timeout)
    rows = _normalize_rows(data.get("rows") or [], "")
    rows = common_filters.apply_filters(rows, req.get("filters"), keyword)
    ok_sources = list(data.get("ok_sources") or [])
    failed_sources = list(data.get("failed_sources") or [])
    # 源标签计数以去重后实际可见的主记录为准，与点击标签后的卡片数严格一致；
    # 上游应答 0 条的源占位显示「0 条」，标签不再静默消失
    source_summary = {}
    for row in rows:
        src = str(row.get("source") or "")
        if src:
            source_summary[src] = source_summary.get(src, 0) + 1
    for src in ok_sources:
        source_summary.setdefault(str(src), 0)
    tax = classify.resolve_tax_type(keyword)
    fetched_at = now_iso()
    if rows:
        return _outcome(
            req, kind="results", ok=True, status="ok", tax=tax,
            rows=rows, total=int(data.get("total") or len(rows)),
            ok_sources=ok_sources, failed_sources=failed_sources,
            source_summary=source_summary, fetched_at=fetched_at,
        )
    if ok_sources:
        return _outcome(
            req, kind="empty", ok=True, status="empty_confirmed", tax=tax,
            message="各数据源已明确返回 0 条结果。",
            ok_sources=ok_sources, failed_sources=failed_sources,
            source_summary=source_summary, fetched_at=fetched_at,
        )
    return _outcome(
        req, kind="error", ok=False, status="upstream_bug", tax=tax, retry=True,
        message="聚合检索未取得任何结果：数据源可能未连接或暂不可用，请查看健康诊断后重试。",
        ok_sources=ok_sources, failed_sources=failed_sources,
        source_summary=source_summary, fetched_at=fetched_at,
    )


def search_from_form(form, *, group: str | None = None, timeout: float = _TIMEOUT) -> dict:
    req, err = parse_search_form(form)
    if req is None:
        return _outcome(
            {"mode": "aggregate", "keyword": "", "source": "", "filters": {}},
            kind="validation_error", ok=False, status="validation_error",
            message=err, retry=False,
        )
    try:
        if req["mode"] == "aggregate":
            sources = {"law": aggregator.LAW_SOURCES,
                       "practice": aggregator.PRACTICE_SOURCES,
                       "practice_cdp": aggregator.CDP_BACKGROUND_SOURCES}.get(group or "")
            return _search_aggregate(req, sources=sources, timeout=timeout)
        return _search_single(req)
    except (OSError, ValueError, TimeoutError, RuntimeError) as exc:
        return _error_outcome(
            req, status="internal_error", message=f"取数异常：{exc}", retry=True,
            source=req.get("source", ""),
        )


def _tool_outcome(tool: str, label: str, **kw) -> dict:
    base = {
        "tool": tool, "label": label, "ok": False, "status": "error",
        "exit_code": None, "message": "", "data": {}, "retry": False,
        "fetched_at": now_iso(),
    }
    base.update(kw)
    return base


def run_tool(tool: str, form) -> dict:
    spec = C.TOOLS.get(tool)
    if not spec:
        return _tool_outcome(str(tool), "", status="validation_error",
                             message=f"未知工具：{tool}")
    label = spec["label"]
    args: list[str] = []
    for field in spec.get("fields", []):
        raw = _val(form, field.get("form_name", field["name"])).strip()
        if not raw:
            if field.get("required"):
                return _tool_outcome(tool, label, status="validation_error", retry=False,
                                     message=f"请填写「{field['label']}」。")
            continue
        max_len = int(field.get("max_len", 200))
        if len(raw) > max_len:
            return _tool_outcome(tool, label, status="validation_error", retry=False,
                                 message=f"「{field['label']}」过长（最多 {max_len} 字）。")
        args += [field["flag"], raw]
    tmp = _temp_out()
    try:
        res = web_bridge.fetch(tool, spec["mode"], *args, out=tmp, timeout=_TIMEOUT)
        data = _read_out(tmp) or (res.data if isinstance(res.data, dict) else {})
    finally:
        Path(tmp).unlink(missing_ok=True)
    status = data.get("status") or res.status
    if res.exit_code == 10 or status == "shell_unavailable":
        _set_diagnosis(_SHELL_MSG)
        return _tool_outcome(tool, label, status="shell_unavailable", exit_code=res.exit_code,
                             message=_SHELL_MSG, data=data, retry=True)
    if res.exit_code != 0 or status not in STATUS_OK:
        message = _status_message(status, data.get("diagnosis") or res.diagnosis)
        _set_diagnosis(message)
        return _tool_outcome(tool, label, status=status, exit_code=res.exit_code,
                             message=message, data=data, retry=status in _RETRYABLE)
    return _tool_outcome(tool, label, ok=True, status=status, exit_code=res.exit_code,
                         message="", data=data, retry=False,
                         fetched_at=data.get("fetched_at") or now_iso())


def fetch_detail(source: str, url: str, meta: dict | None = None) -> dict:
    meta = meta if isinstance(meta, dict) else {}
    fetched_at = now_iso()
    src = source if source in C.SOURCE_LABELS else ""
    info = {
        "source": str(source or ""), "source_label": C.ALL_LABELS.get(source, ""),
        "title": str(meta.get("title") or "").strip(),
        "doc_no": str(meta.get("doc_no") or "").strip(),
        "date": str(meta.get("date") or "").strip(),
        "status": meta.get("status") or "unknown",
        "status_raw": str(meta.get("status_raw") or "").strip(),
        "tier": str(meta.get("tier") or meta.get("authority_tier")
                    or aggregator.authority_for(src)),
        "department": str(meta.get("department") or "").strip(),
        "snippet": str(meta.get("snippet") or "").strip(),
        "url": str(url or "").strip(),
        "read_ok": False, "body": "", "read_message": "", "fetched_at": fetched_at,
    }
    if not src:
        info["read_message"] = "数据源无效，无法读取原文。"
        return info
    if not _valid_url(url):
        info["read_message"] = "链接无效，无法读取原文。"
        return info
    # 直读资格由 fast_http 按源注册表判定；无正文时走既有详情路径。
    from scripts.fetch import fast_http
    body_http = fast_http.fetch_read(src, url) if fast_http.supports_http_read(src) else ""
    if len(body_http) > 20:
        info["body"] = body_http
        info["read_ok"] = True
        info["fetched_at"] = fetched_at
        return info
    tmp = _temp_out()
    try:
        res = web_bridge.fetch(source, "read", url, out=tmp, timeout=_TIMEOUT)
        data = _read_out(tmp) or (res.data if isinstance(res.data, dict) else {})
    finally:
        Path(tmp).unlink(missing_ok=True)
    status = data.get("status") or res.status
    if res.exit_code == 10 or status == "shell_unavailable":
        info["read_message"] = _SHELL_MSG
        _set_diagnosis(_SHELL_MSG)
        return info
    if res.exit_code != 0 or status not in ("ok",):
        info["read_message"] = _status_message(status, data.get("diagnosis") or res.diagnosis)
        return info
    body = _extract_body(data)
    rmeta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    if not info["title"]:
        info["title"] = str(rmeta.get("title") or data.get("title") or "").strip()
    info["body"] = body
    info["read_ok"] = True
    info["fetched_at"] = data.get("fetched_at") or fetched_at
    return info


def probe_shell(timeout: float = 6.0) -> dict:
    """健康检查必须与取数同口径：HTTP /json/version 200 不代表 CDP 握手可用。"""
    from scripts.core._common import Config
    endpoint = Config.cdp_endpoint()
    try:
        with urllib.request.urlopen(endpoint + "/json/version", timeout=timeout) as resp:
            raw = resp.read()
        info = json.loads(raw.decode("utf-8", "replace")) if raw else {}
        cdp = str(info.get("Browser") or info.get("webSocketDebuggerUrl") or "")
        # 以取数引擎同一条 CDP 连接作准，短超时且子进程隔离，避免误报与污染 Web 进程
        ok, reason = web_bridge.cdp_handshake_ok(timeout=min(timeout, 8.0))
        if not ok:
            return {"ok": False, "endpoint": endpoint, "cdp": "",
                    "message": f"壳已发现但取数通道不可用：{reason}"}
        return {"ok": True, "endpoint": endpoint, "cdp": cdp,
                "message": f"已连接 {endpoint} CDP 壳"}
    except (OSError, ValueError, TimeoutError, json.JSONDecodeError) as exc:
        return {"ok": False, "endpoint": endpoint, "cdp": "",
                "message": f"未连接：{exc}"}


def health() -> dict:
    probed = probe_shell()
    return {
        "ok": bool(probed.get("ok")),
        "endpoint": probed.get("endpoint", ""),
        "cdp": probed.get("cdp", ""),
        "message": probed.get("message", ""),
        "sources": list(web_bridge.list_sources()),
        "last_diagnosis": _last_diagnosis,
        "checked_at": now_iso(),
    }


