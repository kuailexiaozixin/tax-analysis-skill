#!/usr/bin/env python3
"""浏览器验收层：真实点击与留证校验。"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from scripts.core.config import Config
from scripts.core.envelope import runtime_errors

from .rules import _browser_result_ok, _extract_json
from .settings import ACC, BASE, ROOT, _report


def _run_playwright(args: list[str]) -> str:
    cli = shutil.which("playwright-cli") or "playwright-cli"
    cmd = [cli, "-s=taxverify", *args]
    p = subprocess.run(cmd, cwd=ROOT / "web", capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800)
    out = (p.stdout or "") + ("\n" + p.stderr if p.returncode else "")
    return out



def layer_close() -> bool:
    """L4 真实窗口生命周期：开窗 → 关窗 → 零 .NET 异常弹窗 → 进程干净退出。

    专门封堵 pywebview private_mode 引发 FormClosed 批量删除用户数据目录、
    在 CLR 回调抛出 PythonException: 1 的弹窗缺陷；使用隔离端口，不影响正在运行的服务。
    """
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    log = ACC / "result_close.log"

    def visible() -> list[tuple[int, str]]:
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _):
            if u.IsWindowVisible(h):
                n = u.GetWindowTextLengthW(h)
                if n:
                    b = ctypes.create_unicode_buffer(n + 1)
                    u.GetWindowTextW(h, b, n + 1)
                    found.append((h, b.value))
            return True

        u.EnumWindows(cb, 0)
        return found

    py = str(ROOT / "web" / ".venv" / "Scripts" / "python.exe")
    if not Path(py).exists():
        py = sys.executable
    title = "税法依据实时检索-关窗门禁"
    # 与用户已打开的应用并行时必须隔离 WebView2 数据目录，否则 profile 占用导致初始化失败
    close_profile = ROOT / "tests" / ".close_webview"
    shutil.rmtree(close_profile, ignore_errors=True)
    env = {**os.environ, "TAX_WEB_PORT": str(Config.bootstrap_web_port()),
           "TAX_CDP_PORT": str(Config.bootstrap_cdp_port()),
           "TAX_WEBVIEW_DATA_DIR": str(close_profile)}
    hwnd, dialog, rc = None, "", -1
    with log.open("wb") as f:
        p = subprocess.Popen([py, str(ROOT / "web" / "main.py"), "--title", title],
                             cwd=ROOT / "web", stdout=f, stderr=subprocess.STDOUT, env=env)
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline and hwnd is None:
                wins = [w for w in visible() if w[1] == title]
                if wins:
                    hwnd = wins[0][0]
                    break
                if p.poll() is not None:
                    break
                time.sleep(0.2)
            if hwnd is not None:
                time.sleep(1.0)
                u.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
                deadline = time.monotonic() + 25
                while time.monotonic() < deadline:
                    bad = [w[1] for w in visible()
                           if "Microsoft .NET Framework" in w[1] or "未处理的异常" in w[1]]
                    if bad:
                        dialog = bad[0]
                        break
                    if p.poll() is not None:
                        break
                    time.sleep(0.2)
            try:
                rc = p.wait(timeout=5) if p.poll() is None else p.returncode
            except subprocess.TimeoutExpired:
                rc = -1
        finally:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except (subprocess.TimeoutExpired, *runtime_errors()):
                    p.kill()
    shutil.rmtree(close_profile, ignore_errors=True)
    text = log.read_text(encoding="utf-8", errors="replace")
    dirty = [m for m in ("safe-delete", "PythonException", "Traceback", "未处理的异常")
             if m in text]
    ok = hwnd is not None and dialog == "" and rc == 0 and not dirty
    detail = f"hwnd={bool(hwnd)} dialog={dialog!r} rc={rc} dirty={dirty}"
    return _report("L4 真实开窗/关窗零异常弹窗", ok, detail)



def layer_browser() -> bool:
    all_ok = True
    out = _run_playwright(["open", "--browser", "msedge", BASE + "/"])
    if "Error" in out and "http" not in out:
        return _report("L3 浏览器会话准备", False, out[-200:])

    for name, result_name in (
        ("01_home_keyboard_toggle_aggregate.js", "result_01.json"),
        ("02_results_detail_links_copy_scroll.js", "result_02.json"),
        ("03_filters_single_source_search.js", "result_03.json"),
        ("04_all_controls_real_clicks.js", "result_04.json"),
    ):
        script = ACC / name
        if not script.exists():
            all_ok &= _report(f"L3 {name}", False, "脚本缺失")
            continue
        output = _run_playwright(["run-code", "--filename=" + str(script)])
        raw = _extract_json(output)
        (ACC / result_name).write_text(raw or output, encoding="utf-8")
        ok = _browser_result_ok(raw)
        all_ok &= _report(f"L3 {name}（留证 {result_name}）", ok,
                          "" if ok else (raw[:160] or "无有效 JSON 输出"))
    return all_ok



