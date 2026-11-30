"""taxapi —— 3.63.0 起的内嵌 API 端（FastAPI/ASGI 载体的取数层）。

原先这份技能的后端是 Flask（`scripts/tax_server.py`）。Flask 在全文里只用到四件
东西（`pre63req.py` 实测：`request.*` 7 处、`jsonify` 81 处且全在 return 位置、
`send_from_directory` 1 处、errorhandler/before_request/abort/app.config 零处），
所以换成 FastAPI 载体时**不重写 26 条路由体**——路由体一遍写就与那 81 处状态码
断言之间多出一整面偏差。这里给的是那一层的最小替身：同样的 `request` /
`jsonify` / `send_from_directory` 形，底下走 starlette/FastAPI。

为什么不用 monkeypatch `sys.modules["flask"]`：那会让「装了 flask 的机器」与
「没装的机器」走出两份行为，也让人读代码时看不出这文件其实不在 Flask 上跑。
本模块是显式依赖，`scripts/tax_server.py` 从这儿 import。

模块级 `request` 用 contextvar 传递：async 包装器 set、线程池里的同步 handler
读（120 并发实测零串号）。

偏离登记（写进 references/，不只留在这里）：
- 路由是 Flask 形（返回 `(body, status)` 元组或 `JSONResponse`），不声明
  pydantic response_model，所以 OpenAPI 里的响应体是通用 JSON；参数校验仍在
  handler 里按原话术做（`筛选参数不合法：…`），不换成 422。理由：接口契约是
  前端与 `references/web_interface.md` 已经在用的那一套，本轮换的是载体。
"""

from .flask_compat import Flask, jsonify, request, send_from_directory

__all__ = ["Flask", "jsonify", "request", "send_from_directory"]
