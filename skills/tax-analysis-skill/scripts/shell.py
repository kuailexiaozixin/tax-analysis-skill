#!/usr/bin/env python3
"""打开任意网页并暴露 CDP 端口，供 Playwright 经 connect_over_cdp 进程内直连操作。

本壳与具体站点无关：URL 由调用方（各搜索源 fetch.py）传入，不预设任何站点。
取数经 scripts/fetch/_engine.py 进程内 CDP 附着本壳。
壳须保持运行：worker 崩溃由引擎重建、连接断开由引擎重连；仅壳进程死亡时需重开。
端口默认 9333，由 pywebview 的 REMOTE_DEBUGGING_PORT 单处配置。

形态固定为 pywebview 独立应用（WinForms + WebView2 控件），严禁启动 Edge 浏览器。
CDP origin 收敛为固定本地 http://127.0.0.1，不用通配符；保持 WebView2 沙箱启用。
WebView2 Runtime 159 的官方发布说明涉及 app-managed Fixed Version 部署的 ACL 要求，
不能据此推断 Evergreen Runtime 159 必然白屏；遇到白屏须按进程启动错误、ACL、运行时版本、
宿主权限和页面级 CDP 求值分别取证，不得按主版本号关闭沙箱。
"""

import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path


_CDP_ALLOWED_ORIGIN = "http://127.0.0.1"
_NO_SANDBOX_FLAG = "--no-sandbox"
_BLOCKED_EXIT = 77      # 探测到沙箱阻断时的专用退出码，启动器据此降级重跑
_CACHE_MARK = "sandbox_blocked"


def _webview2_targets(port: int, timeout: float = 2.0) -> list[dict]:
    """读取 CDP 目标列表；不可达返回空表（不视为阻断证据）。"""
    import json
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _eval_ok(port: int, timeout: float = 3.0) -> bool:
    """在独立子进程经 CDP 对真实页面求值，证实 WebView2 renderer 已起。"""
    root = str(Path(__file__).resolve().parents[1])
    code = ("import sys; sys.path.insert(0, r'" + root + "'); "
            "from scripts.fetch import _engine as e; "
            "b = e._connect(timeout=" + str(timeout) + "); "
            "assert b.contexts[0].pages[0].evaluate('() => 1 + 1') == 2")
    env = dict(os.environ, TAX_CDP_ENDPOINT=f"http://127.0.0.1:{int(port)}")
    try:
        r = subprocess.run([sys.executable, "-c", code], cwd=root, env=env,
                           capture_output=True, timeout=timeout + 4)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _renderer_alive(port: int = 9333, timeout: float = 3.0) -> bool:
    """运行态判据：CDP 页面能求值即为 renderer 正常。

    WebView2 159 的 /json/list page 目标不含 pid 字段，不能以 pid 缺失判阻断；
    只有真实页面求值失败才说明渲染进程未起。
    """
    return _eval_ok(port, timeout)


def _cache_file() -> Path:
    return Path(_storage_override() or _default_storage()) / _CACHE_MARK


def _storage_override() -> str:
    return (os.environ.get("TAX_WEBVIEW_DATA_DIR") or "").strip()


def _default_storage() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return str(Path(base) / "tax-analysis-skill" / "webview2")


def sandbox_blocked_cached() -> bool:
    """上次启动是否判出沙箱阻断（落盘记忆，避免每次重新探测；无文件视为 False）。"""
    try:
        return _cache_file().exists()
    except OSError:
        return False


def remember_sandbox_blocked(blocked: bool) -> None:
    """记录运行态判定；解除阻断后删除记忆，回到默认安全配置。"""
    try:
        path = _cache_file()
        if blocked:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("1", encoding="utf-8")
        elif path.exists():
            path.unlink()
    except OSError:
        pass


def _watch_renderer(window=None, port: int = 9333, deadline: float = 12.0,
                    settle: float = 3.0) -> None:
    """主窗起来后有界轮询 CDP 目标状态，按层判定，不再盲等固定时长。

    目标出现且页面 CDP 求值成功 → 正常，清除历史阻断记忆；
    目标已建但页面求值持续失败超过 settle 秒 → 判沙箱阻断：记账并以
    退出码 77 结束，交启动器降级重跑（已显式降级的进程只记账不退出，防死循环）；
    截止时间内始终无目标 → 无证据不下结论，不改动既有记忆。
    """
    deadline, settle = max(deadline, 0.0), max(settle, 0.0)
    end = time.monotonic() + deadline
    blocked_since: float | None = None
    while True:
        targets = [t for t in _webview2_targets(port) if t.get("type") == "page"]
        if targets and _renderer_alive(port):
            remember_sandbox_blocked(False)  # renderer 已归属：正常，顺带清历史记忆
            return
        if targets:
            blocked_since = time.monotonic() if blocked_since is None else blocked_since
            if time.monotonic() - blocked_since >= settle:
                remember_sandbox_blocked(True)
                if os.environ.get("TAX_WEBVIEW_NO_SANDBOX") != "1":
                    print("[shell] WebView2 渲染进程未启动（沙箱阻断），交由启动器降级重试",
                          file=sys.stderr)
                    os._exit(_BLOCKED_EXIT)  # 立即退出：主窗已白屏，留着也无用
                return
        if time.monotonic() >= end:
            print(f"[shell] {deadline:.0f}s 内未见 CDP 目标，跳过沙箱判定（保持既有配置）",
                  file=sys.stderr)
            return
        time.sleep(0.5)


def webview_env(no_sandbox: bool = False) -> dict[str, str]:
    """WebView2 初始化前注入的浏览器参数。

    端口交给 webview.settings["REMOTE_DEBUGGING_PORT"]，此处只收敛 origin；
    沙箱降级只在探测确认渲染进程起不来时才由调用方传 no_sandbox=True。
    """
    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
        f"--remote-allow-origins={_CDP_ALLOWED_ORIGIN}"
        + (f" {_NO_SANDBOX_FLAG}" if no_sandbox else "")
    )
    return env


def _storage_path() -> str:
    override = (os.environ.get("TAX_WEBVIEW_DATA_DIR") or "").strip()
    if override:
        path = Path(override)
    else:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        path = Path(base) / "tax-analysis-skill" / "webview2"
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def _port_in_use(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _reusable_shell(port: int, timeout: float = 3.0) -> tuple[bool, str]:
    """与取数同口径实测 CDP 握手：/json/version 200 不足以证明不是白屏旧壳。"""
    from scripts.fetch import web_bridge

    old = os.environ.get("TAX_CDP_ENDPOINT")
    os.environ["TAX_CDP_ENDPOINT"] = f"http://127.0.0.1:{port}"
    try:
        return web_bridge.cdp_handshake_ok(timeout)
    finally:
        if old is None:
            os.environ.pop("TAX_CDP_ENDPOINT", None)
        else:
            os.environ["TAX_CDP_ENDPOINT"] = old


def main(api=None, text_select: bool = True, *, url: str | None = None,
         port: int | None = None, title: str | None = None,
         visible: bool | None = None) -> int:
    """启动 pywebview 独立应用；程序内调用可显式传参，避免临时改写全局 sys.argv。"""
    ap = argparse.ArgumentParser(description="打开网页并暴露 CDP 端口（pywebview 独立应用）")
    ap.add_argument("url", nargs="?" if url is not None else None,
                    help="要打开的网页地址（由搜索源传入）")
    ap.add_argument("--port", type=int, default=9333, help="CDP 端口")
    ap.add_argument("--title", default="WebView", help="窗口标题")
    ap.add_argument("--visible", action="store_true", help="显示窗口；Web 应用主窗口传此参数，取数壳默认隐藏")
    ns = ap.parse_args()
    target_url = url if url is not None else ns.url
    cdp_port = port if port is not None else ns.port
    win_title = title if title is not None else ns.title
    is_visible = visible if visible is not None else ns.visible

    ok, why = _reusable_shell(cdp_port)
    if ok and not is_visible:
        # 取数壳场景：已有可用壳则复用，不起第二窗口（主窗口场景除外，见下）。
        print(f"[shell] 端口 {cdp_port} 已有可用 pywebview CDP 壳，直接复用（取数会自行导航）")
        return 0
    if not ok and _port_in_use(cdp_port):
        # 壳不可用但端口被失效旧壳占用：报错退出，不静默叠加双壳。
        print(f"[shell] 端口 {cdp_port} 被失效的旧壳占用（{why}）。请先关闭旧 WebView 窗口后重试。")
        return 2
    # --visible（桌面应用主进程）：即便 9333 已有可复用取数壳，可见主窗口仍须创建——
    # 此前复用快路径直接 return 0 跳过建窗，导致主窗口不开、服务随进程退出（启动.bat 闪退）。
    # 主窗口纯展示 App UI，取数附着既有壳（CDP 端口首绑者为准，数据自行导航）。

    import webview

    override = (os.environ.get("TAX_WEBVIEW_NO_SANDBOX") or "").strip().lower()
    no_sandbox = override == "1" if override in ("0", "1") else sandbox_blocked_cached()
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = webview_env(no_sandbox)[
        "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"
    ]
    webview.settings["REMOTE_DEBUGGING_PORT"] = cdp_port
    # 外链不交由系统浏览器，全部在应用内窗口打开。
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    webview.settings["OPEN_DEVTOOLS_IN_DEBUG"] = False
    win = webview.create_window(win_title, target_url, hidden=not is_visible,
                                js_api=api, text_select=text_select)
    if hasattr(api, "precreate_window"):
        # 预建原文窗口：首次点击若从 JS API 回调里同步 create_window 会与 pywebview 死锁
        api.precreate_window()
    # gui="edgechromium" 是 pywebview 内置的 WebView2 控件后端名，不启动 Edge 浏览器。
    # private_mode=False：关闭窗口时 pywebview 不再 rmtree 整个 WebView2 用户数据目录
    # （批量删除会被安全策略拦截，导致 FormClosed CLR 回调抛出 PythonException: 1 弹窗），
    # 同时保留用户态 cookie / 登录态，下次启动沿用。
    if is_visible:
        webview.start(gui="edgechromium", storage_path=_storage_path(), private_mode=False,
                      func=lambda: _watch_renderer(win, cdp_port))
    else:
        webview.start(gui="edgechromium", storage_path=_storage_path(), private_mode=False)
    return 0


if __name__ == "__main__":
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    raise SystemExit(main())
