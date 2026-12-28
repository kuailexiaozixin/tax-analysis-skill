"""统一结果信封、退出码与状态含义（各源与 Web 桥接共用）。"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

__all__ = ["SCHEMA_VERSION", "STATUS_EXIT", "STATUS_MEANING", "STATUS_OK", "FetchError",
           "setup_stdio", "now_iso", "write_json", "finalize", "fail", "runtime_errors"]

SCHEMA_VERSION = "1.0"

STATUS_EXIT = {
    "ok": 0,
    "empty_confirmed": 0,
    "partial": 2,
    "upstream_bug": 3,
    "blocked_antibot": 4,
    "needs_human": 4,
    "needs_sync": 5,
    "unsupported": 6,
    "parse_error": 7,
    "network_error": 8,
    "timeout": 9,
    "shell_unavailable": 10,
}

STATUS_MEANING = {
    "ok": "正常",
    "empty_confirmed": "上游明确确认为空（无结果文案且无有效候选）",
    "partial": "部分成功（如站点单次上限截断，capped=true + result_capped 告警）",
    "upstream_bug": "上游故障（接口 200 但恒 0 条、5xx 重试耗尽等），不静默、不伪造",
    "blocked_antibot": "命中反爬/验证码/WAF 挑战，本管线取不到该数据",
    "needs_human": "命中登录态/扫码/业务频控等客观边界",
    "needs_sync": "站点选择器/接口结构变更，需同步脚本",
    "unsupported": "该模式该源不支持",
    "parse_error": "响应解析失败",
    "network_error": "网络层失败",
    "timeout": "超时",
    "shell_unavailable": "壳未就绪（CDP 连不上），调用方重开壳重试一次",
}

STATUS_OK = {"ok", "empty_confirmed"}

class FetchError(RuntimeError):
    """取数链路错误（进程、输出解析、超时等）。"""

    def __init__(self, status: str, message: str, detail: dict[str, Any] | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.detail = detail or {}

def setup_stdio() -> None:
    """统一使用 UTF-8 输出，避免中文 Windows 的 GBK 编码崩溃。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")

def write_json(path: str | os.PathLike[str], data: dict[str, Any]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def finalize(
    data: dict[str, Any],
    source: str,
    mode: str,
    out: str | None = None,
    authority_tier: str = "T1",
    summary_keys: tuple[str, ...] = (),
) -> int:
    """补全统一信封、落盘、打印摘要；返回 CLI 退出码。"""
    data.setdefault("schema_version", SCHEMA_VERSION)
    data["source"] = source
    data["authority_tier"] = data.get("authority_tier") or authority_tier
    data["mode"] = mode
    data["capability"] = mode
    data["fetched_at"] = data.get("fetched_at") or now_iso()

    rows = data.get("rows")
    if isinstance(rows, list):
        data["returned"] = len(rows)
    else:
        data.setdefault("returned", 0)
    data.setdefault("capped", False)
    data.setdefault("warnings", [])
    data.setdefault("errors", [])
    data.setdefault("provenance", {})
    data.setdefault("site_total", data.get("site_total_reported"))
    if "query" not in data:
        raw = data.get("keyword") or data.get("doc_number") or data.get("article_id") or data.get("url") or ""
        data["query"] = {"raw": raw, "normalized": raw, "limit": data.get("limit")}

    status = data.get("status")
    if not status:
        status = "ok" if data.get("returned") else "empty_confirmed"
    # 杜绝“0 条 exit 0 静默”：search/doc/list 空结果必须由源显式确认为空
    if status == "ok" and isinstance(rows, list) and len(rows) == 0 and mode in ("search", "doc", "list"):
        status = "empty_confirmed" if data.get("confirmed_empty") else "upstream_bug"
        if status == "upstream_bug":
            data["warnings"].append(
                {"code": "empty_unconfirmed", "message": "上游未返回结果且未明确确认为空"}
            )
    if status == "empty_confirmed" and isinstance(rows, list) and rows:
        status = "ok"
    data["status"] = status
    data["ok"] = status in STATUS_OK

    if out:
        write_json(out, data)

    summary: dict[str, Any] = {"source": source, "mode": mode}
    for key in ("keyword", "doc_number", "article_id", "short_id", "channelId", "url"):
        if data.get(key) is not None:
            summary[key] = data[key]
    for key in (
        "status", "total", "site_total", "site_total_approx", "found_num",
        "candidates", "exactHits", "matched", "returned", "capped",
        "page", "searchid", "ms", "elapsed_ms", "body_length", "content_level",
        "count", "found",
    ):
        if key in data:
            summary[key] = data[key]
    summary["rows"] = len(rows) if isinstance(rows, list) else data.get("returned", 0)
    summary["warnings"] = len(data["warnings"])
    summary["errors"] = len(data["errors"])
    for key in summary_keys:
        if key in data:
            summary[key] = data[key]
    print(json.dumps(summary, ensure_ascii=False))
    return STATUS_EXIT.get(status, 2)

def fail(
    source: str,
    mode: str,
    out: str | None,
    status: str,
    message: str,
    detail: dict[str, Any] | None = None,
    authority_tier: str = "T1",
) -> None:
    data: dict[str, Any] = {
        "mode": mode,
        "status": status,
        "error": {"code": status, "message": message, "detail": detail or {}},
        "rows": [],
        "warnings": [],
        "errors": [{"code": status, "message": message, "retryable": status in ("timeout", "network_error", "shell_unavailable")}],
    }
    code = finalize(data, source, mode, out, authority_tier)
    raise SystemExit(code)

_RUNTIME_ERRORS = None

def runtime_errors() -> tuple[type[BaseException], ...]:
    """统一预期运行时故障契约：覆盖 I/O、超时、浏览器运行时，不含编程错误。"""
    global _RUNTIME_ERRORS
    if _RUNTIME_ERRORS is None:
        base = (OSError, ValueError, TimeoutError, RuntimeError, FetchError)
        try:
            from playwright.sync_api import Error as _PwError
            base += (_PwError,)
        except ImportError:
            pass
        _RUNTIME_ERRORS = base
    return _RUNTIME_ERRORS

