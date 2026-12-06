#!/usr/bin/env python3
"""pywebview 桌面壳：把本技能的 Web 端装进一个原生窗口。

为什么要这一层：用户要的是「Web 网页套上 pywebview 壳」。窗口本身不产 HTML
——页面还是 `scripts/taxweb/app.py` 那个 FastAPI 应用在 `127.0.0.1:{port}` 上
服务出来的新页（3.65.3 起根路由 `/` 与 `/ui` 同一份实现）。壳只负责四件事：
挑端口、起服务、等就绪、开窗；窗口关掉，进程就走。

为什么不改成 `file://` 直接开那个 html：前端的 23 条 `/api/...` 是相对路径，
file:// 下会解析成 `file:///api/...`，一整面接口调用当场全断。所以必须给它
一个 http 源。

三处硬规则（来自 pywebview 与 FastHTML 桌面技能的本机实测条款）：
1. `webview.start()` 要在主线程，uvicorn 只能进后台线程，且该线程必须 daemon
   ——否则窗口关掉后解释器还等着那条线程，进程不退出。
2. 开窗前必须轮询等 HTTP 就绪，否则 WebView2 先拿到一个连接被拒的错误页。
3. URL 一律 `127.0.0.1`，不写 `localhost`（本机 hosts/IPv6 解析会多一跳，
   且离线测试里它不是回环字面量）。

`--no-window`（或环境变量 `SERVER_ONLY=1`）只起服务并打印地址，供脚本、测试与
没有 WebView2 运行时的机器使用。缺 WebView2 时窗口会一闪即退或空白，这里不做
猜测式探测：真起不来就退回系统浏览器并说明原因。
"""

import argparse
import ipaddress
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
# 引擎住在 scripts/{core,engines,service}/，import tax_srcpath 前先挂层目录。
_dir_s = [str(_ROOT), str(_HERE)] + [str(_ROOT / _n) for _n in ("core", "engines", "service")]
for _p in _dir_s:
    if Path(_p).is_dir() and _p not in sys.path:
        sys.path.insert(0, _p)

import tax_srcpath  # noqa: E402

tax_srcpath.install()

import tax_service  # noqa: E402
from taxweb.app import create_app  # noqa: E402

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5080
READY_TIMEOUT_S = 30.0


def is_loopback(host):
    """壳只该在回环上服务：非回环绑定要显式说出来，不能默认发生。

    空串不算回环——socket 语义里它是"所有接口"，正是这里要拦的那一档。
    """
    if host in ("localhost", "::1"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def pick_port(host=DEFAULT_HOST, want=DEFAULT_PORT, tries=20):
    """首选端口被占就往后找，别把「已经有服务在跑」当成失败。

    注意取的是「能 bind 上」的端口；若 5080 已被本机另一台 tax 服务占着，
    调用方应先探 /api/health 决定复用还是新起（`run()` 里做了这一步）。

    `want=0` 是「让 OS 分配」：bind(0) 成功后要回读 getsockname() 的真实端口，
    不能把 0 交回去——调用方拿它拼 health_url/开窗 URL 会指到不存在的端口。
    """
    for offset in range(tries):
        port = want + offset
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((host, port))
            except OSError:
                continue
            return probe.getsockname()[1] if port == 0 else port
    raise OSError("在 %d-%d 之间找不到可用端口" % (want, want + tries - 1))


def health_url(host, port):
    return "http://%s:%d/api/health" % (host, port)


def probe(host, port, timeout=1.0):
    """已就绪的服务返回其 /api/health 载荷，否则 None。"""
    try:
        with urllib.request.urlopen(health_url(host, port), timeout=timeout) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def server_is_current(payload, want=None):
    """端口上那台服务跑的是不是本构建。

    两枚都要看：先看 `/api/health` 的 `status`——不是 "ok" 的载荷不算就绪
    （哪怕 build 对得上）。`/api/health` 的 `status` 恒为 "ok" 是健康自述，
    它真报错时整条路由就是 500 而不是 status 别的词——所以这枚闸的作用是
    把「挂着本构建的身价、实际却不在就绪状态」的载荷挡掉（比如别人伪造的
    health JSON 恰好带对 build、或上层网关拼的假载荷），而不是把错误来源
    当数字签名。旧版本没 `build` 键，一律算「不是本构建」，那次「改了还是
    老样子」正是它在连。
    """
    if not isinstance(payload, dict):
        return False
    if payload.get("status") != "ok":
        return False
    from taxweb.page_css import fingerprint
    return payload.get("build") == (want or fingerprint())


def start_server(app, host, port):
    """uvicorn 进 daemon 线程；返回 Server 对象供收尾关停。"""
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(
        app, host=host, port=port, log_level="warning", reload=False))
    thread = threading.Thread(target=server.run, name="tax-uvicorn", daemon=True)
    thread.start()
    return server, thread


def wait_ready(host, port, timeout=READY_TIMEOUT_S):
    """等服务真起来：先看 uvicorn 自己的 started，再实打一次 health。

    只看 started 不够——它置位时监听套接字可能还没进 accept 循环。
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        if probe(host, port, timeout=1.0) is not None:
            return True
        time.sleep(0.2)
    return False


class _LinkBridge:
    """页面与壳之间的唯一桥：只开新窗这一件事（3.66.44 起的破例）。

    页面里的原文链接一律 `target="_blank"`，在 WebView2 里的默认行为取决于
    `OPEN_EXTERNAL_LINKS_IN_BROWSER`：True 就交给系统浏览器、False 就在同一个
    窗口里整窗替换，都不是「在应用里开一页新的」。所以这一条桥只干窗口这件
    页面自己干不了的事：点原文 ⇒ 壳层新开一窗（`create_window`），原窗不动。
    仍走 `safe_href` 的口径——只认 http/https，别的（含 schemes.md 里点拦的
    javascript: 等）返回 False，不建窗。只挂这一枚方法、返回布尔值，不往
    页面暴露文件、进程或本机数据。
    """

    def open_in_app(self, url):
        u = str(url or "")
        if not (u.startswith("https://") or u.startswith("http://")):
            return False
        import webview
        win = webview.create_window("原文 " + u[:40], u)
        return win is not None


def open_window(host, port, title, debug=False):
    """开主窗（`run()` 调起的那一窗）。返回 True 表示正常进过事件循环并退出；
    异常向上抛。
    点原文链接开的新窗走 `_LinkBridge.open_in_app`（直接 `create_window`，不经
    本函数），主窗桥在建时已挂好、新窗不再重复挂。
    """
    import webview

    # ?v= 是给 WebView2 的缓存之门：同 URL 的页面它可能整页缓存，
    # 改完界面重开还看到旧页面时，最容易误判成「改了没生效」。
    url = "http://%s:%d/?v=%d" % (host, port, int(time.time()))
    # 链接在应用内开：_blank 一律不许跳系统浏览器（pywebview 默认 True，落 True
    # 时 edgechromium 对 _blank 走 `webbrowser.open`）。此项必须在 create_window
    # 之前设——它是模块级设置、开窗时逐窗读下；放后面开的第一窗仍拾到默认值。
    # False 只把「交给系统浏览器」堵死，_blank 本身由页面脚本接住改走 js_api
    # 桥 `_LinkBridge.open_in_app` 新开一窗（ui.py `_page_doc` 尾部那段脚本）。
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    webview.create_window(title, url, width=1440, height=960,
                          js_api=_LinkBridge())
    webview.start(debug=debug)
    return True


def run(host=None, port=None, window=True, debug=False, quiet=False):
    """起服务（并按需开窗）。返回 0 表示正常结束。"""
    host = host or os.environ.get("TAX_BIND") or DEFAULT_HOST
    host = host.strip() or DEFAULT_HOST
    if not is_loopback(host) and window:
        # 桌面壳绑到对外地址＝把本机服务暴露到局域网，这不该是默认发生的。
        print("[WARN] 桌面壳只在回环上有意义；%s 视为有意对外，改用 --no-window "
              "跑该地址" % host)
        host = DEFAULT_HOST
    # 端口口径与 app 共用一枚 resolve_port：TAX_PORT 写坏了回落默认而不是炸在
    # 启动处；port=0 是「让 OS 分配」的有意值，不能被 or 吃掉（2026-12-05 修）。
    from taxweb.app import resolve_port
    want = resolve_port(port, DEFAULT_PORT)

    tax_service.configure(str(_ROOT))

    running = probe(host, want)
    if running is not None and server_is_current(running):
        # 已经有一台本构建在跑：直接开窗口指过去，不再起第二个服务进程。
        chosen = want
        server = None
        if not quiet:
            print("[INFO] 复用已在跑的服务 %s（构建 %s）"
                  % (health_url(host, want), running.get("build")))
    else:
        if running is not None and not quiet:
            print("[WARN] %s 上是一台旧构建（%s），不复用；另起一台"
                  % (health_url(host, want),
                     running.get("build") or "无 build 键"))
        chosen = pick_port(host, want)
        server, _thread = start_server(create_app(), host, chosen)
        if not wait_ready(host, chosen):
            print("[ERROR] 服务在 %.0f 秒内没就绪：%s" % (READY_TIMEOUT_S,
                                                          health_url(host, chosen)))
            server.should_exit = True
            return 1
    if not quiet:
        print("[OK] http://%s:%d/" % (host, chosen))

    if not window:
        # 无头模式：留在这里，直到 Ctrl-C。
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        if server is not None:
            server.should_exit = True
        return 0

    try:
        open_window(host, chosen, "税务分析技能", debug=debug)
    except KeyboardInterrupt:
        pass
    except Exception as e:  # noqa: BLE001 - 窗口起不来的原因太杂，一律退回浏览器
        print("[WARN] 原生窗口没起来（%s：%s）。常见原因是 WebView2 运行时缺失，"
              "已改用系统浏览器打开。" % (type(e).__name__, e))
        webbrowser.open("http://%s:%d/" % (host, chosen))
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    finally:
        if server is not None:
            server.should_exit = True
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="python scripts/taxweb/shell.py",
        description="税务分析技能桌面壳（pywebview + 本地 FastAPI 服务）")
    ap.add_argument("--host", default=None, help="绑定地址，默认 127.0.0.1")
    ap.add_argument("--port", type=int, default=None,
                    help="端口，默认取 TAX_PORT 或 5080；被占则顺延")
    ap.add_argument("--no-window", action="store_true",
                    help="只起服务不开窗（等价 SERVER_ONLY=1）")
    ap.add_argument("--debug", action="store_true", help="窗口带 DevTools")
    a = ap.parse_args(argv)
    window = not a.no_window and os.environ.get("SERVER_ONLY") != "1"
    return run(host=a.host, port=a.port, window=window, debug=a.debug)


if __name__ == "__main__":
    sys.exit(main())
