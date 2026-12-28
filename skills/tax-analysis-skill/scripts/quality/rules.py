#!/usr/bin/env python3
"""门禁纯判定函数：留证复核、结果守卫与正文提取，与执行编排分离，供门禁与测试直接调用。"""
from __future__ import annotations

import html as _html
import json
import re

from scripts.core.envelope import runtime_errors

from .settings import MIN_PASSED

def _extract_json(out: str) -> str:
    """从 playwright-cli 输出中提取 ### Result 后的 JSON 字符串（可能为双层编码）。

    出现 ### Error 时直接返回空串，由调用方判失败并留证原始错误文本。
    """
    if "### Error" in out:
        return ""
    m = re.search(r"### Result\n(.+?)\n(?:###|$)", out, re.S)
    if not m:
        return ""
    raw = m.group(1).strip()
    if raw.startswith('"') and raw.endswith('"'):
        try:
            return json.loads(raw)
        except runtime_errors():
            return ""
    return raw

def _browser_result_ok(raw: str) -> bool:
    """门禁侧独立复核浏览器留证：不只看脚本内断言，字段缺失或控制台/网络错误一律失败。"""
    if not raw or "FAIL " in raw or "not open" in raw:
        return False
    try:
        d = json.loads(raw)
    except runtime_errors():
        return False
    if not isinstance(d, dict):
        return False
    try:
        if "bodyLen" in d and not (int(d["bodyLen"]) > 20 and int(d.get("readErr", 0)) == 0):
            return False
        if "clipboard_match" in d and not bool(d["clipboard_match"]):
            return False
        if "checkCount" in d and int(d["checkCount"]) < 40:
            return False
    except (TypeError, ValueError):
        return False
    checks = d.get("checks")
    if not isinstance(checks, list) or len(checks) < 20:
        return False
    for field in ("consoleErrors", "localBad"):
        if field not in d or d[field]:
            return False
    return True

def _pytest_ok(rc: int, out: str, min_passed: int | None = None) -> bool:
    """只有「退出码 0 且真实通过数达到基线」才算通过；空跑、全 skip 一律判失败。"""
    m = re.search(r"(\d+) passed", out)
    floor = MIN_PASSED if min_passed is None else min_passed
    return rc == 0 and bool(m) and int(m.group(1)) >= floor and " failed" not in out

def _clean_body(html: str, ok: bool, detail: str = "") -> tuple[bool, str]:
    dirty = re.findall(r"=undefined\b|\[object HTML", html)
    return (ok and not dirty), (detail + (f" 脏字段={dirty[:3]}" if dirty else ""))

def _original_link(html: str) -> str:
    """从结果卡提取 /original 原文入口（当前 UI 契约：data-original 或 data-open-original）。"""
    m = re.search(r'data-original="(/original\?[^"]+)"', html or "")
    if not m:
        m = re.search(r'href="(/original\?[^"]+)"[^>]*data-open-original', html or "")
    return _html.unescape(m.group(1)) if m else ""

def _original_body_text(html: str) -> str:
    """提取原文页 .orig-body 纯文本；无正文或错误态返回空串。"""
    m = re.search(r'<div class="orig-body">(.*?)</div>', html or "", re.S)
    if not m:
        return ""
    text = re.sub(r"<[^>]+>", "", m.group(1))
    text = _html.unescape(text)
    if "未能读取原文正文" in text:
        return ""
    return re.sub(r"\s+", "", text)

