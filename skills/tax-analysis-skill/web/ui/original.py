#!/usr/bin/env python3
"""原文窗口：基于已取回正文提供条文切分、条号目录与关键词高亮，由 pywebview 独立窗口承载。"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import webview
from fasthtml.common import A, Button, Div, H1, Li, NotStr, P, Script, Section, Span, Style, Ul

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.aggregate import structured_text as ST # noqa: E402

from web.config import catalog as C  # noqa: E402
from web.core.filters import is_official_interpretation  # noqa: E402


def is_allowed_href(href: str, base_url: str = "") -> bool:
    """原文窗口 URL 白名单校验：仅允许本机回环地址与已登记官方/来源域。

    防页面脚本诱导 js_api 打开任意外部 URL；拒绝非 http(s) 协议、内嵌凭据与控制字符。
    """
    href = str(href or "").strip()
    if not href or any(c in href for c in "\r\n\0"):
        return False
    # 显式非 http(s) 协议（javascript:/data:/file: 等）一律拒绝，不得当作相对路径补全
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", href) and not href.startswith(("http://", "https://")):
        return False
    if not href.startswith(("http://", "https://")):
        from scripts.core._common import Config
        base = (base_url or f"http://127.0.0.1:{Config.web_port()}").rstrip("/")
        href = base + "/" + href.lstrip("/")
    try:
        u = urlparse(href)
    except ValueError:
        return False
    if u.scheme not in ("http", "https") or u.username or u.password:
        return False
    host = (u.hostname or "").lower()
    if not host:
        return False
    local_hosts, domains = C.ALLOWED_ORIGINS
    return host in local_hosts or any(host == d or host.endswith("." + d) for d in domains)


class Api:
    """暴露给前端的窗口 API：点击卡片在应用内打开带原生控件的原文窗口。"""

    def __init__(self, base_url: str = ""):
        from scripts.core._common import Config
        self.base_url = (base_url or f"http://127.0.0.1:{Config.web_port()}").rstrip("/")
        self._window = None
        self._tool_window = None

    def precreate_window(self):
        """在 webview.start 前预建隐藏原文/工具窗口，后续点击仅 load_url + show。"""
        import webview
        self._window = webview.create_window(
            "原文正文", "about:blank", hidden=True, text_select=True,
            resizable=True, js_api=self,
        )
        self._tool_window = webview.create_window(
            "官网工具", "about:blank", hidden=True, text_select=True,
            resizable=True, js_api=self,
        )
        return self._window

    def open_original(self, href: str, token: str = "") -> bool:
        """打开原文窗口；先校验 pywebview token，再校验域名白名单（最小暴露面）。"""
        expected = getattr(webview, "token", "")
        if expected and str(token or "") != str(expected):
            print("[original] 拒绝跨窗口 js_api 调用：token 不匹配", file=sys.stderr)
            return False
        href = str(href or "")
        if not is_allowed_href(href, self.base_url):
            print(f"[original] 拒绝加载非白名单 URL：{href[:120]}", file=sys.stderr)
            return False
        # pywebview/WebView2 不接受相对路径，必须补全为绝对 URL，否则窗口白屏。
        if not href.startswith(("http://", "https://")):
            href = self.base_url + "/" + href.lstrip("/")
        q = urlparse(href).query
        title = "原文正文"
        t = parse_qs(q).get("title") or []
        if t and t[0].strip():
            title = t[0].strip()[:40]
        from scripts.core._common import runtime_errors
        w = self._window
        if w is not None and not getattr(w, "closed", False):
            try:
                w.load_url(href)
                w.title = title
                w.show()
                return True
            except runtime_errors():
                self._window = None
        self._window = webview.create_window(
            title, href, text_select=True, width=1000, height=760,
            resizable=True,
        )
        return True

    def open_external(self, href: str, token: str = "") -> bool:
        """官网工具在独立原生窗口打开，关闭即可回主检索页，不覆盖当前页面。"""
        expected = getattr(webview, "token", "")
        if expected and str(token or "") != str(expected):
            print("[original] 拒绝跨窗口 js_api 调用：token 不匹配", file=sys.stderr)
            return False
        href = str(href or "")
        if not is_allowed_href(href, self.base_url):
            print(f"[original] 拒绝加载非白名单 URL：{href[:120]}", file=sys.stderr)
            return False
        if not href.startswith(("http://", "https://")):
            href = self.base_url + "/" + href.lstrip("/")
        from scripts.core._common import runtime_errors
        w = self._tool_window
        if w is not None and not getattr(w, "closed", False):
            try:
                w.load_url(href)
                w.show()
                return True
            except runtime_errors():
                self._tool_window = None
        self._tool_window = webview.create_window(
            "官网工具", href, text_select=True, width=1000, height=760,
            resizable=True,
        )
        return True


def interpretations_panel(rows: list[dict]) -> str:
    """官方解读标签内容：官方解读 badge + 标题 + 直达原文链接。"""
    import html
    if not rows:
        return '<p class="orig-interp-empty">未找到该法规的官方解读。</p>'
    items = []
    for r in rows:
        href = str(r.get("url") or "")
        title = str(r.get("title") or "")
        meta = " · ".join(x for x in (r.get("source"), r.get("date")) if x)
        items.append(
            '<div class="orig-interp-item">'
            '<span class="badge badge-official">官方解读</span>'
            '<a href="' + html.escape(href, quote=True) + '" data-original="'
            + html.escape(href, quote=True) + '" data-open-original="1" '
            'class="orig-interp-link">' + html.escape(title) + '</a>'
            + ('<span class="orig-interp-meta">' + html.escape(meta) + '</span>' if meta else '')
            + '</div>'
        )
    return '<div class="orig-interp-list">' + ''.join(items) + '</div>'


def original_page(info: dict, keyword: str = ""):
    """结构化原文页：条号目录 + 条文切分 + 检索词高亮 + 官方解读标签。"""
    info = info if isinstance(info, dict) else {}
    title = str(info.get("title") or "（无标题）")
    body = str(info.get("body") or "")
    doc_no = str(info.get("doc_no") or "")
    date = str(info.get("date") or "")
    source = C.ALL_LABELS.get(str(info.get("source") or ""), "") or str(info.get("source") or "")
    meta = " · ".join(x for x in (source, doc_no, date) if x)
    official_badge = Span(
        "官方解读", cls="badge badge-official",
    ) if is_official_interpretation(info) else None
    sections = ST.split_articles(body)
    toc = ST.article_toc(sections)
    paras = []
    for s in sections:
        cls = f"orig-p orig-{s['type']}"
        head = (Span(s["no"] + " ", cls="orig-art-no") if s["no"] else None)
        paras.append(P(head, NotStr(ST.highlight_text(s["text"], keyword)),
                       id=s["anchor"], cls=cls))
    toc_node = (Div(
        P("条号目录", cls="orig-toc-title"),
        Ul(*[Li(A(ST.highlight_text(item["no"], keyword),
                  href="#" + item["anchor"], cls="orig-toc-link"),
                cls="orig-toc-item") for item in toc], cls="orig-toc-list"),
        cls="orig-toc",
    ) if len(toc) >= 2 else None)
    return Section(
        Style("body{background:#fff;color:#111;margin:0;padding:24px 32px;line-height:1.9;"
              "font:16px/1.9 'Microsoft YaHei',sans-serif;"
              "user-select:text;-webkit-user-select:text;}"
              ".orig-wrap{max-width:960px;margin:0 auto}.orig-title{font-size:24px;margin:0 0 10px}"
              ".orig-meta{color:#555;font-size:14px;margin:0 0 20px}"
              ".orig-p{margin:0 0 14px;user-select:text}"
              ".orig-article{padding-left:2em;text-indent:-2em}.orig-toc{background:#f6f9fb;"
              "border:1px solid #dce6ee;border-radius:8px;padding:10px 16px;margin:0 0 20px}"
              ".orig-toc-title{font-weight:600;margin:0 0 8px;font-size:14px}"
              ".orig-toc-list{display:flex;flex-wrap:wrap;gap:6px 14px;list-style:none;"
              "margin:0;padding:0}.orig-toc-link{color:#0b5d81;text-decoration:none;font-size:14px}"
              ".orig-art-no{font-weight:600}mark{background:#fff2a8;color:#111;padding:0 1px}"
              ".badge-official{display:inline-block;color:#1b5e20;background:#e9f5ea;"
              "border:1px solid #b9dfbd;border-radius:6px;padding:2px 8px;font-size:13px}"
              ".orig-tabs{display:flex;gap:8px;margin:0 0 16px;border-bottom:1px solid #dce6ee}"
              ".orig-tab{border:0;background:none;padding:8px 14px;cursor:pointer;font-size:15px;"
              "color:#0b5d81;border-bottom:2px solid transparent}"
              ".orig-tab.active{font-weight:600;border-bottom-color:#0b5d81}"
              ".orig-interp-item{display:flex;flex-wrap:wrap;gap:8px;align-items:center;"
              "padding:10px 0;border-bottom:1px solid #eef2f6}"
              ".orig-interp-link{color:#0c4368;text-decoration:none;font-size:15px}"
              ".orig-interp-meta{color:#666;font-size:13px}"
              ".orig-interp-empty{color:#666;font-size:14px}"),
        Script(
            "document.addEventListener('click',function(e){var b=e.target&&e.target.closest&&"
            "e.target.closest('.orig-tab');if(!b)return;document.querySelectorAll('.orig-tab')"
            ".forEach(function(x){x.classList.toggle('active',x===b)});"
            "document.querySelectorAll('.orig-panel').forEach(function(p){p.hidden=p.id!==b.dataset.panel});});"
            "document.addEventListener('click',function(e){var a=e.target&&e.target.closest&&"
            "e.target.closest('[data-original]');if(!a)return;var h=a.getAttribute('data-original');"
            "if(!h)return;e.preventDefault();if(window.pywebview&&window.pywebview.api&&"
            "window.pywebview.api.open_original){"
            "window.pywebview.api.open_original(h, window.pywebview.token||'');}"
            "else if(window.open){window.open(h,'_blank','noopener');}else{location.href=h;}});"
        ),
        Div(
            official_badge,
            H1(NotStr(ST.highlight_text(title, keyword)), cls="orig-title"),
            P(meta, cls="orig-meta") if meta else None,
            Div(
                Button("法规原文", type="button", cls="orig-tab active",
                       **{"data-panel": "orig-panel-body"}),
                Button("官方解读", type="button", cls="orig-tab",
                       **{"data-panel": "orig-panel-interp"}),
                cls="orig-tabs",
            ),
            Div(
                toc_node,
                Div(*paras, cls="orig-body") if paras else P("未能读取原文正文，请稍后重试。", cls="orig-p"),
                id="orig-panel-body", cls="orig-panel",
            ),
            Div(
                P("正在检索官方解读…", cls="orig-interp-empty"),
                id="orig-panel-interp", cls="orig-panel", hidden=True,
                **{"hx-get": "/original/interpretations?" + urlencode(
                    {"title": title, "keyword": keyword}),
                   "hx-trigger": "load"},
            ),
            id="orig-root", cls="orig-wrap",
        ),
        id="original-page",
    )
