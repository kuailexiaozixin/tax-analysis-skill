#!/usr/bin/env python3
"""L0–L5 门禁实现：静态契约、离线测试、运行态自举与真实链路。"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from scripts import contract_checks as K
from scripts.core.config import SOURCES
from scripts.core.envelope import runtime_errors

from .rules import _clean_body, _original_body_text, _original_link, _pytest_ok
from .settings import ACC, BASE, CDP_PORT, MIN_PASSED, PY, PYTEST_TMP, ROOT, VERIFY_PORT, _report

_RUNTIME_PROC = None  # 门禁自举的隔离运行态进程，退出时负责关窗回收
_RUNTIME_PROFILE = ROOT / "tests" / ".runtime_webview"  # 隔离 WebView2 数据目录，避免与用户应用抢 profile



def layer_static() -> bool:
    bad = {k: v for k, v in K.run_all(ROOT).items() if v}
    return _report("L0 静态契约与文件落点", not bad,
                   "" if not bad else "; ".join(f"{k}={v}" for k, v in bad.items()))



def _collected_test_count(env: dict[str, str]) -> int:
    """动态推导用例总数基线，防止用例被删减后固定下限仍显示绿色。"""
    p = subprocess.run(
        [PY, "-m", "pytest", "tests/", "--collect-only", "-q",
         "-p", "no:cacheprovider"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=env,
    )
    m = re.search(r"(\d+) tests? collected", p.stdout)
    return int(m.group(1)) if m else 0


def layer_pytest() -> bool:
    import uuid
    env = {**os.environ, "PYTHONUTF8": "1"}
    # 每轮使用项目内唯一 basetemp：既不触碰共享 %TEMP%，也不清理历史轮次目录而触发批量删除保护
    basetemp = PYTEST_TMP / ("run_" + uuid.uuid4().hex[:8])
    cmd = [PY, "-m", "pytest", "tests/", "-q", "-p", "no:cacheprovider",
           "--basetemp=" + str(basetemp)]
    floor = max(MIN_PASSED, _collected_test_count(env))
    for attempt in range(2):
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        lines = p.stdout.strip().splitlines()
        out = p.stdout + "\n" + p.stderr
        detail = lines[-1] if lines else p.stderr[-200:]
        if _pytest_ok(p.returncode, out, floor):
            return _report("L1 离线单测与变异自检", True, detail + ("（重试通过）" if attempt else ""))
        fails = [ln for ln in lines if ln.startswith(("FAILED ", "ERROR "))]
        detail += f" rc={p.returncode} | " + (
            "; ".join(fails[:5]) or " | ".join(lines[-8:]) or p.stderr[-400:])
        if fails:
            break  # 真实用例失败，不重试
    return _report("L1 离线单测与变异自检", False, detail)



def _post(path: str, data: dict, timeout: float = 180.0) -> str:
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=body, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")



def _get(path: str, timeout: float = 120.0) -> str:
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")



def layer_live() -> bool:
    all_ok = True
    try:
        health = json.loads(_get("/health", timeout=20))
        all_ok &= _report("L2.1 /health 真实握手", bool(health.get("ok")), health.get("message", ""))
    except runtime_errors() as e:
        return _report("L2.1 /health 真实握手", False, str(e))

    try:
        agg = _post("/search", {"keyword": "增值税", "mode": "aggregate", "n": "10"})
        cards = len(re.findall(r'class="result-card"', agg))
        ok = "检索结果" in agg and cards >= 1 and "未取得任何结果" not in agg
        ok, detail = _clean_body(agg, ok, f"cards={cards}")
        all_ok &= _report("L2.2 真实六源聚合检索", ok, detail)
        original_url = _original_link(agg)
    except runtime_errors() as e:
        return _report("L2.2 真实六源聚合检索", False, str(e))
    if not original_url:
        return _report("L2.3 真实详情正文", False, "聚合结果无原文入口")

    try:
        detail_html = _get(original_url)
        body_text = _original_body_text(detail_html)
        body_len = len(body_text)
        read_err = len(re.findall(r'class="notice notice-error"', detail_html))
        if "未能读取原文正文" in detail_html:
            read_err += 1
        ok, detail = _clean_body(detail_html,
                                 body_len > 20 and read_err == 0,
                                 f"bodyLen={body_len} readErr={read_err}")
        all_ok &= _report("L2.3 真实详情正文（>20字且无错误）", ok, detail)
    except runtime_errors() as e:
        all_ok &= _report("L2.3 真实详情正文（>20字且无错误）", False, str(e))

    try:
        single = _post("/search", {"keyword": "增值税", "mode": "single", "source": next(k for k, v in SOURCES.items() if v.tier == "T1"),
                                   "n": "5", "status": "现行有效", "sort": "relevance"})
        cards = len(re.findall(r'class="result-card"', single))
        ok, detail = _clean_body(single, cards >= 1 and "检索未完成" not in single,
                                 f"cards={cards}")
        all_ok &= _report("L2.4 真实单源筛选检索", ok, detail)
    except runtime_errors() as e:
        all_ok &= _report("L2.4 真实单源筛选检索", False, str(e))

    try:
        tool = _post("/tool/q12366", {"question": "小规模纳税人增值税减免如何适用？",
                                      "code": "", "goods_name": ""})
        ok, detail = _clean_body(tool, "数据源未连接" not in tool and "tool-result" in tool,
                                 "真实业务工具响应")
        all_ok &= _report("L2.5 真实业务工具响应", ok, detail)
    except runtime_errors() as e:
        all_ok &= _report("L2.5 真实业务工具响应", False, str(e))

    try:
        # 直接使用隔离验收端口；父进程环境未设置 TAX_CDP_ENDPOINT 时不能回落到用户 9333
        ep = f"http://127.0.0.1:{CDP_PORT}"
        with urllib.request.urlopen(ep + "/json/list", timeout=5) as r:
            tabs = json.loads(r.read().decode("utf-8", "replace"))
        pages = [t for t in tabs if t.get("type") == "page"]
        ok = len(pages) <= 12
        all_ok &= _report("L2.6 取数后台标签页无泄漏", ok, f"pages={len(pages)}")
    except runtime_errors() as e:
        all_ok &= _report("L2.6 取数后台标签页无泄漏", False, str(e))
    return all_ok



def ensure_runtime(timeout: float = 90.0) -> bool:
    """门禁自举：服务/取数壳不在线时自动拉起，避免前置条件缺失导致假失败。"""
    try:
        with urllib.request.urlopen(BASE + "/health", timeout=3) as r:
            if json.loads(r.read().decode("utf-8", "replace")).get("ok"):
                return True
    except runtime_errors():
        pass
    py = str(ROOT / "web" / ".venv" / "Scripts" / "python.exe")
    if not Path(py).exists():
        py = sys.executable

    # 自举进程必须脱离门禁进程树，否则门禁结束后用户窗口会被一并回收
    detached = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        with urllib.request.urlopen(BASE + "/health", timeout=10) as r:
            if json.loads(r.read().decode("utf-8", "replace")).get("ok"):
                return _report("L2.0 运行态自举", True, "隔离运行态已就绪")
    except runtime_errors():
        pass

    # Windows Popen 的 argv/env 值必须为字符串；隔离端口不得以 int 直接传入
    # 同时隔离 WebView2 数据目录，否则会与正在运行的用户应用共用 profile 而初始化失败（0x8007139F）
    shutil.rmtree(_RUNTIME_PROFILE, ignore_errors=True)
    _RUNTIME_PROFILE.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "TAX_CDP_PORT": str(CDP_PORT),
           "TAX_CDP_ENDPOINT": f"http://127.0.0.1:{CDP_PORT}",
           "TAX_WEBVIEW_DATA_DIR": str(_RUNTIME_PROFILE)}
    log = ACC / "result_runtime.log"
    global _RUNTIME_PROC
    with log.open("ab") as f:
        _RUNTIME_PROC = subprocess.Popen([py, str(ROOT / "web" / "main.py"), "--port", str(VERIFY_PORT)],
                         cwd=ROOT / "web", stdout=f, stderr=subprocess.STDOUT,
                         env=env, creationflags=detached)
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(BASE + "/health", timeout=10) as r:
                h = json.loads(r.read().decode("utf-8", "replace"))
                if h.get("ok"):
                    return _report("L2.0 运行态自举", True,
                                   f"已拉起隔离运行态 {VERIFY_PORT}/{CDP_PORT}")
                last = h.get("message", "")
        except runtime_errors() as e:
            last = str(e)
        time.sleep(0.5)
    return _report("L2.0 运行态自举", False, f"隔离运行态握手超时：{last[:120]}")



def cleanup_runtime() -> bool:
    """门禁结束后按用户要求及时关窗，避免残留进程与窗口。"""
    global _RUNTIME_PROC
    try:
        p = _RUNTIME_PROC
        _RUNTIME_PROC = None
        if p is None or p.poll() is not None:
            return True
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _):
            if u.IsWindowVisible(h):
                pid = wintypes.DWORD()
                u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                if pid.value == p.pid:
                    found.append(h)
            return True

        u.EnumWindows(cb, 0)
        for h in found:
            u.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE
        try:
            p.wait(timeout=25)
            return _report("L5 隔离运行态关窗回收", True, "WM_CLOSE 后干净退出")
        except subprocess.TimeoutExpired:
            p.terminate()
            try:
                p.wait(timeout=5)
            except (subprocess.TimeoutExpired, *runtime_errors()):
                p.kill()
            # 回收成功且无残留即为达标；超时仅记为提示，不把清理动作本身当成业务失败
            return _report("L5 隔离运行态关窗回收", p.poll() is not None,
                           "WM_CLOSE 超时，已强制回收，无窗口/进程残留")
    finally:
        shutil.rmtree(_RUNTIME_PROFILE, ignore_errors=True)


