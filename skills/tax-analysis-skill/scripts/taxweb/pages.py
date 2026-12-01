"""页面层：文档骨架与 body 结构由 Python 装配，应用 JS 原样注入。

这一刀的分工与判据：

- **框架由 FastTag 生成**：`Html/Head/Body/Meta/Title/Style/Script` 与它们的属性顺序都走
  组件；换行用 `NotStr("\\n")` 显式注入（实测 `to_xml(indent=False)` 会原样带过 NotStr 里的
  换行，而 `indent=True` 会在每个元素内部插缩进、`indent=False` 会把整个 body 挤成一行——
  两种都会打坏按行取内容的判据）。目标是渲染结果与 `frontend/index.html` **逐字节相同**。
- **CSS 已从文件里搬进数据表**：本模块不再从页面文件取样式，改取
  `page_css.emit_css()`（207 个规则块、578 条声明、171 段裸规则的结构表，见该文件 docstring）。
  等价性由 `tests/test_frontend_assembly.py` 钉：发射结果必须与页面文件那段
  `<style>` **逐字节相同**。CSS 没有引号形状问题，所以这一段保得住逐字节。
- **body 结构同样已搬进数据表**（3.64.3）：改取 `page_body.emit_body()`——516 个节点
  （202 元素＋303 段文本＋8 条注释＋3 枚空 `textarea`），属性表连「属性前的空白」一起存，
  所以原文件里折行写的长标签也逐字节保得住。判据同 CSS：发射结果与页面文件那段 body
  逐字节相同（12,583 字符）。
- **应用 JS 那一段（约 79,808 字符）仍按原样注入**。六枚尺文件
  （`tests/test_frontend_attr_escape.py`、`tests/test_frontend_aging_control.py`、
  `tests/test_frontend_province_ui.py`、`tests/test_server_routes.py`、
  `tests/test_source_defects.py`、`tests/test_date_window.py`）钉的是它的逐行字面与
  切片配对，其中 `addEventListener(`==3、`const round=beginRound(`==5 这类计数没有余量；
  把它们改写成组件等价于把契约一起改掉——那一刀另起版本，见
  `references/source_defects.md` 的 3.64.2 行。
- **不用 `fast_app()` 的默认 hdrs**：实测那样渲染出来的文档里有 5 枚 `<script>`，头一枚是
  `htmx.js` 的 `<script src>`；尺取"文档第一枚 `<script>`"（现页面只有一枚内联 script），
  htmx 若插在前面这批判据会全指向错的块。

`scripts/tax_server.py` 的 `/` 路由调本模块的 `page_response()`：路由条数仍是 26 枚。
3.64.0 起旧栈兼容层整体退役，页面不再由「直发文件」服务，也不再有静态目录那一路。
"""
from __future__ import annotations

import re
from pathlib import Path

import fasthtml.common as fh

from taxweb.page_body import emit_body
from taxweb.page_css import emit_css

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
    """把页面拆成组件拼装要用的六段；缺锚即报错，不静默补默认。

    不传 `text` 时走发货路径：CSS 由 `page_css.emit_css()` 现拼、body 内层由
    `page_body.emit_body()` 现拼，其余四段仍取自页面文件。传 `text`（测试给的样本页）
    时六段都从那段文本里取——这样两侧都用同一套拆分口径，而
    `tests/test_frontend_assembly.py` 负责钉住「现拼的那两段与该文件里的
    `<style>`／`<body>` 内层逐字节相同」。
    """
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
    shipped = text is None
    return {
        "title": title.group(1),
        "viewport": viewport.group(1),
        "head_extra": (icon.group(0).strip() if icon else ""),
        "css": emit_css() if shipped else style.group(1),
        "body_html": emit_body() if shipped else src[body.end() : script.start()],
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
