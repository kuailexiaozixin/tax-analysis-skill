"""web 端承载层（3.64.0 起：API 载体与桌面壳合进这一份包，旧栈退役）。

3.63.0–3.63.8 期间这里与 `scripts/taxapi/` 是两个包；3.64.0 按用户令（m48768）
合并为一份。同一批（用户令 m48861：整个技能移除旧栈、改用 FastAPI）里，供旧写法
跑在 ASGI 上的那层替身整体删除，换成 `webapi.py` 的 FastAPI 原生件——旧栈的名字
与文件名在本包里不再出现，退役记录在 references/compatibility.md。

包内分工：

- `webapi.py`：FastAPI 原生件。`Web`（`route_class=_TupleRoute`，允许路由体
  `return as_json({...}), 400`）、按请求隔离的 `request` 代理、`as_json`。
- `app.py`：ASGI 载体。`create_app()` 返回挂好 26 条路由的应用
  （路由体仍住在 `scripts/service/tax_server.py`，判据没搬走）。
- `ui.py`：新页检索面装配层（FastHTML 组件）。`page_html()` 出整页，
  `css_text()` 走 `page_css.emit_css()`。3.65.3 起根路由 `/` 与 `/ui` 由此
  同一份实现供，旧页 `frontend/index.html` 与逐字节装配层已退役。
- `ui_panels.py`：新页三块面板、弹窗与既有引擎的接线，同样零标记字面/零样式
  字面/零脚本字面。
- `page_css.py`：样式数据表（`CSS_ITEMS`／`emit_css()`），新页沿用。
- `shell.py`：pywebview 原生窗口壳（起服务 → 等就绪 → 开窗 → 关窗即退）。
- `start_local.bat`：一键启动（起服务 → 探活 → 开窗）。

模块级 `request` 仍是 contextvar 传递：中间件 set、线程池里的同步 handler 读
（16 线程 × 120 次并发实测零串号，`tests/test_api_carrier.py` 钉并发 8×4）。

守卫（本模块剩下的唯一一道关卡）：这一层的 `request` 代理读 `_current`
contextvar。模块若被载成两份（比如有人退回裸 `import webapi`／把
`scripts/taxweb` 直接挂上 sys.path），会各持一只 contextvar——包装器 set 的
那只没人读，路由永远取不到正文（2026-12-01 实测过整台服务 POST 全 500 而测试
侧全绿）。所以：出现第二份时宁可在导入期炸出来，也不要静默半瘫。
"""

import sys as _sys

from .webapi import Web, request, as_json  # noqa: F401  (re-export)

# 载体只许一台：`tax_server.app` 是模块级单例，129 处 mock.patch 打桩面、
# 路由表尺都靠「就这一份」成立。谁把 taxweb 载成两份，谁就得到两台互不相识的
# 应用——宁可在导入期炸，也不要让整台服务静默半瘫。
_bare = _sys.modules.get("webapi")
if _bare is not None and _bare is not _sys.modules[__name__ + ".webapi"]:
    raise ImportError(
        "taxweb 被载了两份：`webapi` 与 `taxweb.webapi` 不是同一枚模块，"
        "两枚 contextvar 会让 request 代理读不到请求。请统一用 "
        "`from taxweb.webapi import …`（或包名 `taxweb.app`）。")

__all__ = ["Web", "request", "as_json"]
