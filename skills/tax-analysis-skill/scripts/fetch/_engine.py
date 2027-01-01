#!/usr/bin/env python3
"""进程内 CDP 取数引擎：以 connect_over_cdp 直连 pywebview 壳，驱动页面并取数。

取数分两档：
  - 页内 fetch 档（默认）：Python 驱动（goto/填表/提交/等待）+ 页内
    `page.evaluate(页内 fetch/DOM JS, cfg)`；页内 JS 片段由各源提供，经本层在壳页执行。
  - DOM 交互档：页面内交互并捕获浏览器自然响应；命中验证码/登录态记
    needs_human/blocked_antibot。

页面模型（锚页 + worker 页 + 三级自愈）：
  - 连接建立时保留壳的初始页为锚页（anchor），永不导航、永不关闭——锚页存在时
    context.new_page() 可在壳内新建页；若壳内无任何页，新建页会挂起。
  - 取数在专用 worker 页进行；worker 崩溃（TargetClosedError/is_closed）时在同 context
    重建，壳与 CDP 连接不动。
  - 三级自愈由轻到重：页级（重建 worker）→ 连接级（重连 CDP，壳仍活）→ 壳级
    （端点不可达，抛 ShellNotReady 由调用方重开壳）。
  - 单 worker 串行：sync_playwright 线程亲和；实测多页并发无收益且更慢，保持串行。

端点现读不写死：默认 http://localhost:9333（shell.py 的 REMOTE_DEBUGGING_PORT），
可用环境变量 TAX_CDP_ENDPOINT 覆盖。不引入第三方 HTTP 库。
"""

from __future__ import annotations

import atexit
import json
import re
from typing import Any

from scripts.core._common import Config, runtime_errors
from scripts.fetch._winhide import hide_new, visible_hwnds

_pw = None      # 模块级惰性单例：一个进程一个 engine（线程亲和）
_browser = None
_anchor = None  # 壳初始页：永不导航、永不关闭，维持壳的 target 创建能力
_worker = None  # 专用取数页：崩溃后在同 context 重建


class ShellNotReady(RuntimeError):
    pass


def _endpoint() -> str:
    return Config.cdp_endpoint()


def check_handshake(timeout: float = 3.0) -> tuple[bool, str]:
    """公开 CDP 握手健康检查入口（供网关与 Web 桥接子进程调用）。"""
    try:
        _connect(timeout=timeout)
        return True, ""
    except ShellNotReady as e:
        return False, str(e)
    except runtime_errors() as e:
        return False, f"{type(e).__name__}: {e}"


def _shell_reachable() -> bool:
    """壳级探测：CDP 端点可达（壳进程活着）。标准库实现，不引入第三方依赖。"""
    import urllib.request
    try:
        with urllib.request.urlopen(_endpoint() + "/json/version", timeout=3) as r:
            return r.status == 200
    except runtime_errors():
        return False


def _connect(timeout: float = 20.0):
    """惰性建立进程内 CDP 连接；连接断开且壳仍活时重连（连接级自愈）。"""
    global _pw, _browser, _anchor, _worker
    if _browser is not None:
        try:
            if _browser.is_connected():
                return _browser
        except runtime_errors():
            pass
        # 连接已断：释放失效单例，壳活着则重连
        _browser = _anchor = _worker = None
    if _pw is None:
        from playwright.sync_api import sync_playwright
        _pw = sync_playwright().start()
    ep = _endpoint()
    if not _shell_reachable():
        raise ShellNotReady(
            f"壳未就绪（CDP 端点 {ep} 不可达）：请先 shell.py 开壳并保持运行"
        )
    try:
        _browser = _pw.chromium.connect_over_cdp(ep, timeout=int(timeout * 1000))
    except runtime_errors():
        raise ShellNotReady(
            f"CDP 连接失败（{ep}）：壳可能正在启动或已退出"
        )
    return _browser


def close_worker() -> None:
    """仅释放本进程对共享 worker 页的引用；worker 页跨子进程复用，不关闭。

    取数经独立子进程执行，若每进程退出都关闭并重建 worker 页，WebView2 宿主会
    反复弹出新顶层窗口再隐藏，造成搜索过程瞬闪。共享 worker 页由壳长期保持，
    只在崩溃时由 _ensure_pages 重建。
    """
    global _worker
    _worker = None


def _shutdown() -> None:
    """进程退出时先关 worker 页，再优雅断开浏览器级 CDP WebSocket。"""
    close_worker()
    global _pw, _browser, _anchor
    if _pw is not None:
        try:
            _pw.stop()
        except runtime_errors():
            pass
    _pw = _browser = _anchor = None


atexit.register(close_worker)
atexit.register(_shutdown)


def _ensure_pages():
    """确立锚页与 worker 页。锚页=壳初始页，永不导航；worker 专用取数。"""
    global _anchor, _worker
    b = _connect()
    ctxs = b.contexts
    if not ctxs:
        raise ShellNotReady("CDP 连接无浏览器上下文")
    ctx = ctxs[0]
    # 锚页：连接建立时 context 里的第一个页；若已被外部关闭则取现存页或新建
    if _anchor is None or _anchor.is_closed():
        _anchor = ctx.pages[0] if ctx.pages else ctx.new_page()
    # worker：跨子进程复用同一个隐藏页；仅首次或崩溃时新建（避免反复弹窗瞬闪）
    if _worker is None or _worker.is_closed():
        _worker = None
        # window.name 在同一标签页跨导航持久（HTML 标准），比注入全局变量更适合
        # 跨子进程识别 worker：worker 导航到搜狗/元宝后仍可被准确定位。
        _mark_js = "() => window.__tax_worker === 1 || window.name === '__tax_worker__'"
        _set_js = "() => { window.__tax_worker = 1; window.name = '__tax_worker__'; }"
        for p in ctx.pages:
            if p is _anchor:
                continue
            try:
                if p.evaluate(_mark_js):
                    _worker = p
                    break
            except runtime_errors():
                continue
        if _worker is None:
            before = visible_hwnds()
            _worker = ctx.new_page()
            hide_new(before)  # WebView2 新页会弹顶层窗口，立即隐藏以免干扰用户
        try:
            _worker.evaluate(_set_js)
        except runtime_errors():
            pass
    return _worker


def page() -> Any:
    """返回专用 worker 页；崩溃自动重建（页级自愈），壳与连接不动。"""
    try:
        return _ensure_pages()
    except ShellNotReady:
        raise
    except runtime_errors() as e:
        # 页级重建失败（如 context 已毁）——重置连接态，下一轮走连接级自愈
        global _browser, _anchor, _worker
        _browser = _anchor = _worker = None
        raise ShellNotReady(f"取数页不可用：{type(e).__name__}: {e}")


# ---- 驱动侧原语（Python 驱动的页面操作）----

def navigate(url: str, wait_ms: int = 1200, ok_status: bool = False,
            wait_until: str = "domcontentloaded") -> int:
    """worker 页 goto + 固定等待；页崩溃时重建重试一次。返回 HTTP 状态（0=未知/失败）。

    wait_until：goto 等待策略。'domcontentloaded'（默认，read 正文提取需要 DOM 完成）；
    'commit'（仅收到响应首字节即返回，页内 fetch 模式的入口导航用，省去 DOM 解析等待）。
    """
    global _worker
    status = 0
    for attempt in range(2):
        pg = page()
        try:
            resp = pg.goto(url, wait_until=wait_until, timeout=30000)
            status = resp.status if resp else 0
            break
        except runtime_errors() as e:
            if attempt == 0 and _is_page_lost(e):
                _worker = None
                continue
            status = 0
            break
    try:
        if wait_ms:
            page().wait_for_timeout(wait_ms)
    except runtime_errors():
        pass
    return status


def wait(ms: int) -> None:
    if ms:
        page().wait_for_timeout(ms)


def fill(selector: str, value: str, timeout_ms: int = 6000) -> bool:
    """locator(selector).first.fill(value)。成功 True，特征变化/超时 False（如实记录）。

    注：当前 Playwright 版本中 Locator.first 为属性（.first.fill(...)），非方法。
    """
    pg = page()
    try:
        pg.locator(selector).first.fill(str(value), timeout=timeout_ms)
        return True
    except runtime_errors():
        return False


def press(key: str = "Enter") -> None:
    try:
        page().keyboard.press(key)
    except runtime_errors():
        pass


def click(selector: str, timeout_ms: int = 6000) -> bool:
    pg = page()
    try:
        pg.locator(selector).first.click(timeout=timeout_ms)
        return True
    except runtime_errors():
        return False


def last_page() -> Any:
    """多跳后的目标页（ctx.pages 末位），否则返回当前壳页。"""
    ctx = page().context
    pages = ctx.pages
    return pages[-1] if pages else page()


def settle_load(timeout_ms: int = 10000, wait_ms: int = 2500) -> Any:
    """等目标页 load 完成 + 固定等待（wait_for_load_state('load') + wait_for_timeout）。"""
    t = last_page()
    try:
        t.wait_for_load_state("load", timeout=timeout_ms)
    except runtime_errors():
        pass
    if wait_ms:
        t.wait_for_timeout(wait_ms)
    return t


def evaluate(fn_js: str, *args) -> Any:
    """在 worker 页执行页内 JS；页崩溃（TargetClosedError）时重建 worker 重试一次。

    页内 fetch/DOM 逻辑由各源原样提供，本层只负责 CDP 会话内的 page.evaluate。
    """
    global _worker
    for attempt in range(2):
        pg = page()
        try:
            if args:
                return pg.evaluate(fn_js, *args)
            return pg.evaluate(fn_js)
        except runtime_errors() as e:
            if attempt == 0 and _is_page_lost(e):
                _worker = None          # 页级自愈：下一轮 page() 重建 worker
                continue
            raise


def _is_page_lost(exc: Exception) -> bool:
    """判定是否为「页/上下文已关闭」类错误（页级自愈触发条件）。"""
    name = type(exc).__name__
    msg = str(exc)
    return ("TargetClosedError" in name
            or "execution context was destroyed" in msg.lower()
            or "target page, context or browser has been closed" in msg.lower())


def evaluate_on(pg: Any, fn_js: str, *args) -> Any:
    """在指定页（如多跳目标页）执行页内 JS。"""
    if args:
        return pg.evaluate(fn_js, *args)
    return pg.evaluate(fn_js)


def run_inpage(entry: str, fn_js: str, arg: Any = None, wait_ms: int = 1500) -> Any:
    """页内取数通用流程：导航到 entry（驱动侧）→ 页内执行 fn_js(arg)（页内 fetch/DOM）。

    fn_js 形如 "async cfg => {...}" 或 "cfg => {...}"；arg 为注入的 cfg 对象。
    返回页内 JS 的结果（各源的行/诊断/信封数据）。

    入口导航 wait_until='commit'：入口页本身不被解析提取，仅作为页内 fetch 的同源载体；
    首字节即返回省去整页 DOM 解析（实测省约 2.9s）。WAF JS 挑战依赖页面脚本执行，
    commit 时尚未执行——因此本函数仅用于确无 WAF 挑战链的入口，或挑战已完成后的重取。
    """
    navigate(entry, wait_ms, wait_until="commit")
    if arg is not None:
        return evaluate(fn_js, arg)
    return evaluate(fn_js)


# ---- 响应捕获（T3 交互源：记录浏览器自然发出的 XHR/fetch 响应，不主动发请求）----

class ResponseCapture:
    def __init__(self, matcher: str | None = None, max_items: int = 20, max_body: int = 4000):
        self.matcher = matcher
        self.max_items = max_items
        self.max_body = max_body
        self.items: list[dict[str, Any]] = []
        self._pg = None

    def _handler(self, resp):
        try:
            if resp.request.method == "OPTIONS":
                return
            url = resp.url
            if self.matcher and not re.search(self.matcher, url, re.I):
                return
            entry: dict[str, Any] = {"url": url[:200], "status": resp.status}
            try:
                ct = (resp.headers or {}).get("content-type", "")
                if "json" in ct.lower():
                    entry["json"] = resp.json()
                else:
                    entry["text"] = resp.text()[: self.max_body]
            except runtime_errors():
                pass
            if len(self.items) < self.max_items:
                self.items.append(entry)
        except runtime_errors():
            pass

    def __enter__(self):
        self._pg = page()
        self._pg.on("response", self._handler)
        return self

    def __exit__(self, *exc):
        if self._pg is not None:
            try:
                self._pg.off("response", self._handler)
            except runtime_errors():
                pass
        return False


def capture(matcher: str | None = None, max_items: int = 20, max_body: int = 4000) -> ResponseCapture:
    """上下文管理器：with capture(r'search|list') as cap: ...；matcher 为正则（忽略大小写）。"""
    return ResponseCapture(matcher, max_items, max_body)


_JS_EXTRACT_INPAGE = r"""() => {
    const out = {title:document.title, url:location.href, links:[], blocks:[], inputs:[]};
    const host = location.host;
    document.querySelectorAll('a[href]').forEach(a => {
      const t = (a.innerText||a.textContent||'').trim();
      const h = a.href || '';
      if (!h || h.startsWith('javascript:')) return;
      let same = false; try { same = new URL(h).host===host; } catch(e) {}
      out.links.push({t:t.slice(0,80), h, same});
    });
    document.querySelectorAll('div,article,section').forEach(el => {
      const tx = (el.innerText||'').trim();
      const p = el.querySelectorAll('p').length;
      if (tx.length>=150 && p>=2) out.blocks.push({cls:(el.className||'').toString().slice(0,60), len:tx.length, p, txt:tx.slice(0,200)});
    });
    out.blocks.sort((a,b)=>b.len-a.len);
    out.blocks = out.blocks.slice(0,12);
    document.querySelectorAll('input,textarea').forEach(i => {
      out.inputs.push({tag:i.tagName, type:i.type||'', ph:i.placeholder||'', name:i.name||'', id:i.id||''});
    });
    return out;
}"""


_JS_BODY_INPAGE = r"""maxLen => {
    const cands = [...document.querySelectorAll('div,article,section')].map(el => ({
      el, tx:(el.innerText||'').trim(), p:el.querySelectorAll('p').length
    })).filter(x => x.tx.length>=150 && x.p>=2).sort((a,b)=>b.tx.length-a.tx.length);
    const best = cands[0];
    const paras = best ? [...best.el.querySelectorAll('p')].map(p=>(p.innerText||'').trim()).filter(t=>t.length>8) : [];
    const body = paras.length ? paras.join('\n') : (best?best.tx:'');
    return {title:document.title, url:location.href,
      container:best?(best.el.className||'').toString().slice(0,60):'',
      body:body.slice(0,maxLen), chars:body.length};
}"""



def open_page(session="tax", url="", wait=1200, out=None):
    """真实导航到 URL，返回渲染后页面结构（链接/正文候选/表单）。"""
    navigate(url, wait)
    return evaluate(_JS_EXTRACT_INPAGE)


def read_body(session="tax", url="", max_len=12000, wait=1000, out=None):
    """真实导航到文章 URL，从渲染后 DOM 提取正文（段落密度定位容器）。"""
    navigate(url, wait)
    return evaluate(_JS_BODY_INPAGE, max_len)
