"""页面层：文档骨架由 FastHTML 组件组装，CSS 与应用 JS 原样注入。

这一刀的分工与判据：

- **框架由 FastTag 生成**：`Html/Head/Body/Meta/Title/Style/Script` 与它们的属性顺序都走
  组件；换行用 `NotStr("\\n")` 显式注入（实测 `to_xml(indent=False)` 会原样带过 NotStr 里的
  换行，而 `indent=True` 会在每个元素内部插缩进、`indent=False` 会把整个 body 挤成一行——
  两种都会打坏按行取内容的判据）。目标是渲染结果与 `frontend/index.html` **逐字节相同**。
- **CSS 与应用 JS 两段不重写**（约 19,374 与 79,808 字符）。六枚尺文件
  （`tests/test_frontend_attr_escape.py`、`tests/test_frontend_aging_control.py`、
  `tests/test_frontend_province_ui.py`、`tests/test_server_routes.py`、
  `tests/test_source_defects.py`、`tests/test_date_window.py`）钉的是这两块的逐行字面与
  切片配对，其中 `addEventListener(`==3、`const round=beginRound(`==5 这类计数没有余量；
  把它们改写成组件等价于把契约一起改掉。
- **不用 `fast_app()` 的默认 hdrs**：实测那样渲染出来的文档里有 5 枚 `<script>`，头一枚是
  `htmx.js` 的 `<script src>`；尺取"文档第一枚 `<script>`"（现页面只有一枚内联 script），
  htmx 若插在前面这批判据会全指向错的块。

`scripts/tax_server.py` 的 `/` 路由改调本模块的 `page_response()`：路由条数仍是 26 枚，
`send_from_directory` 退回给兼容层自己的静态服务能力，页面不再由"直发文件"服务。
"""
from __future__ import annotations

import re
from pathlib import Path

import fasthtml.common as fh

_HERE = Path(__file__).resolve().parent
ROOT = _HERE.parents[1]
FRONTEND_DIR = ROOT / "frontend"
PAGE_FILE = FRONTEND_DIR / "index.html"

_STYLE_RE = re.compile(r"<style>(.*?)</style>", re.S)
_SCRIPT_RE = re.compile(r"<script[^>]*>(.*?)</script>", re.S)
_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
_VIEWPORT_RE = re.compile(r'<meta name="viewport" content="([^"]*)"')
_ICON_RE = re.compile(r"<!--.*?-->\s*<link [^>]*>", re.S)
_BODY_RE = re.compile(r"<body[^>]*>", re.S)
_NL = fh.NotStr("\n")


def source() -> str:
    return PAGE_FILE.read_text(encoding="utf-8")


def page_parts(text: str | None = None) -> dict:
    """把页面文件拆成组件拼装要用的六段；缺锚即报错，不静默补默认。"""
    src = source() if text is None else text
    style = _STYLE_RE.search(src)
    script = _SCRIPT_RE.search(src)
    body = _BODY_RE.search(src)
    if not style or not script or not body:
        raise ValueError("页面文件里找不到 <style>/<script>/<body>，拆分口径已经对不上")
    head_src = src[: body.start()]
    title = _TITLE_RE.search(src)
    viewport = _VIEWPORT_RE.search(src)
    if not title or not viewport:
        raise ValueError("页面文件里找不到 <title> 或 viewport，head 组装缺件")
    icon = _ICON_RE.search(head_src[title.end() : style.start()])
    return {
        "title": title.group(1),
        "viewport": viewport.group(1),
        "head_extra": (icon.group(0).strip() if icon else ""),
        "css": style.group(1),
        "body_html": src[body.end() : script.start()],
        "js": script.group(1),
    }


def render_page(text: str | None = None) -> str:
    """返回完整文档；与 `frontend/index.html` 逐字节相同是这一刀的验收条件。"""
    p = page_parts(text)
    head_children = [
        _NL,
        fh.Meta(charset="UTF-8"),
        _NL,
        fh.Meta(name="viewport", content=p["viewport"]),
        _NL,
        fh.Title(p["title"]),
        _NL,
    ]
    if p["head_extra"]:
        # 那枚 `<link rel="icon" href="data:,">` 连它上面解释用途的注释一起原样带过
        head_children += [fh.NotStr(p["head_extra"]), _NL]
    head_children += [fh.Style(fh.NotStr(p["css"])), _NL]
    doc = fh.Html(
        _NL,
        fh.Head(*head_children),
        _NL,
        fh.Body(fh.NotStr(p["body_html"]), fh.Script(fh.NotStr(p["js"])), _NL),
        _NL,
        **{"lang": "zh-CN"},
    )
    rendered = fh.to_xml(doc, indent=False)
    return "<!DOCTYPE html>\n" + rendered[rendered.index("<html") :] + "\n"


def page_response():
    """给路由用的响应对象（FastHTML 的 HTMLResponse，charset 显式 utf-8）。"""
    return fh.HTMLResponse(render_page(), media_type="text/html; charset=utf-8")
