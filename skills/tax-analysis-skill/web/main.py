#!/usr/bin/env python3
"""本地应用入口：双击 启动.bat 即自动起 Web 服务并弹出 pywebview 窗口，无需手开终端或输网址。"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))
from scripts.core._common import Config  # noqa: E402


def _wait_server_started(server, thread: threading.Thread, timeout: float = 15.0) -> bool:
    """确认当前 Uvicorn 实例已成功绑定端口；不能用端口可连接代替进程就绪。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.started:
            return True
        if not thread.is_alive():
            return False
        time.sleep(0.05)
    return bool(server.started)


def _open_desktop_window(url: str, port: int, server=None, title: str = "税法依据实时检索") -> None:
    """主线程打开 pywebview 独立应用窗口；锚页永不导航，取数另开 worker 页。"""
    import webview
    from scripts import shell as shell_mod
    from web.ui.original import Api

    try:
        shell_mod.main(api=Api(), text_select=True, url=url, port=port,
                       title=title, visible=True)
    finally:
        if server is not None:
            server.should_exit = True


def main() -> None:
    ap = argparse.ArgumentParser(description="税法依据实时检索本地应用")
    ap.add_argument("--host", default=os.environ.get("TAX_WEB_HOST", "127.0.0.1"),
                    help="监听地址（默认 127.0.0.1，仅本机访问）")
    ap.add_argument("--port", type=int, default=Config.web_port(),
                    help="监听端口（默认由 Config.web_port 提供，避开取数壳端口）")
    ap.add_argument("--server", action="store_true", help="仅启动服务，不打开桌面窗口")
    ap.add_argument("--title", default="税法依据实时检索", help="桌面窗口标题")
    ns = ap.parse_args()

    from web.app import create_app
    from web.bootstrap import ensure_shell_port

    app = create_app()
    server = uvicorn.Server(uvicorn.Config(app, host=ns.host, port=ns.port, reload=False))
    url = f"http://{ns.host}:{ns.port}"

    if ns.server or os.environ.get("SERVER_ONLY") == "1":
        print(f"[OK] 服务启动：{url}", flush=True)
        server.run()
        return

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    if not _wait_server_started(server, thread):
        server.should_exit = True
        thread.join(timeout=1.0)
        raise SystemExit(1)
    print(f"[OK] 服务启动：{url}", flush=True)

    port, _reused = ensure_shell_port(Config.cdp_port())
    os.environ["TAX_CDP_ENDPOINT"] = f"http://127.0.0.1:{port}"
    _open_desktop_window(url, port, server, ns.title)


if __name__ == "__main__":
    main()
