#!/usr/bin/env python3
"""打开任意网页并暴露 CDP 端口，供 Playwright 经 connect_over_cdp 进程内直连操作。

本壳与具体站点无关：URL 由调用方（各搜索源 fetch.py）传入，不预设任何站点。
取数经 scripts/fetch/_engine.py 进程内 CDP 附着本壳。
壳须保持运行：worker 崩溃由引擎重建、连接断开由引擎重连；仅壳进程死亡时需重开。
端口默认 9333。

形态固定为 pywebview 独立应用（WinForms + WebView2 控件），严禁启动 Edge 浏览器。
本机 WebView2 159 的沙箱会阻断渲染进程启动，表现为窗口白屏且页面级 CDP 全部超时；
仅在运行时命中该已知受影响主版本时，才通过 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS
**条件注入** --no-sandbox（安全降级，禁止无条件关闭沙箱；可用 TAX_WEBVIEW_NO_SANDBOX=0/1
显式关闭/开启）。CDP origin 收敛为固定本地 http://127.0.0.1，不用通配符。
"""

import argparse
import os
import socket
import sys
from pathlib import Path


_WEBVIEW2_CLIENTS_KEY = (
    r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients"
    r"\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
)
# 已知会阻断 WebView2 渲染进程的沙箱缺陷主版本（本机实测 159.0.4402.78 白屏）
_SANDBOX_BROKEN_RUNTIME_MAJOR = 159
_CDP_ALLOWED_ORIGIN = "http://127.0.0.1"


def _webview2_runtime_major() -> int | None:
    """从注册表读取 WebView2 Runtime 主版本号；不可判定时返回 None（不降级）。"""
    if os.name != "nt":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _WEBVIEW2_CLIENTS_KEY) as k:
            pv, _ = winreg.QueryValueEx(k, "pv")
        return int(str(pv).split(".")[0])
    except (OSError, ValueError, TypeError):
        return None


def _needs_no_sandbox() -> bool:
    """仅对已知受影响版本条件注入 --no-sandbox；环境变量 TAX_WEBVIEW_NO_SANDBOX 可覆写。"""
    override = (os.environ.get("TAX_WEBVIEW_NO_SANDBOX") or "").strip().lower()
    if override == "1":
        return True
    if override == "0":
        return False
    return _webview2_runtime_major() == _SANDBOX_BROKEN_RUNTIME_MAJOR


def webview_env(port: int) -> dict[str, str]:
    """WebView2 初始化前注入的浏览器参数（必须在 WebView2 控件创建前设置）。

    --remote-allow-origins 收敛到固定本地 origin，避免任意本机页面经 CDP 操控窗口；
    --no-sandbox 仅在命中已知缺陷版本时条件注入，属于安全降级而非默认配置。
    """
    args = f"--remote-debugging-port={port} --remote-allow-origins={_CDP_ALLOWED_ORIGIN}"
    if _needs_no_sandbox():
        args += " --no-sandbox"
    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = args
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

    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = webview_env(cdp_port)[
        "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"
    ]
    webview.settings["REMOTE_DEBUGGING_PORT"] = cdp_port
    # 外链不交由系统浏览器，全部在应用内窗口打开。
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    webview.settings["OPEN_DEVTOOLS_IN_DEBUG"] = False
    webview.create_window(win_title, target_url, hidden=not is_visible,
                          js_api=api, text_select=text_select)
    if hasattr(api, "precreate_window"):
        # 预建原文窗口：首次点击若从 JS API 回调里同步 create_window 会与 pywebview 死锁
        api.precreate_window()
    # gui="edgechromium" 是 pywebview 内置的 WebView2 控件后端名，不启动 Edge 浏览器。
    # private_mode=False：关闭窗口时 pywebview 不再 rmtree 整个 WebView2 用户数据目录
    # （批量删除会被安全策略拦截，导致 FormClosed CLR 回调抛出 PythonException: 1 弹窗），
    # 同时保留用户态 cookie / 登录态，下次启动沿用。
    webview.start(gui="edgechromium", storage_path=_storage_path(), private_mode=False)
    return 0


if __name__ == "__main__":
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    raise SystemExit(main())
