# 服务载体兼容判据

> 本文件记录 3.63.0 把后端从 Flask 换成 FastAPI（ASGI）时「什么变了、什么没变」的判据。
> 它不另立规则：路由体、取值闸门与响应体形状都是既有的那套，载体只是托着它们跑。

## 目录

- [路由体为什么原样保留](#路由体为什么原样保留)
- [兼容层只补四件](#兼容层只补四件)
- [保持不变的契约](#保持不变的契约)
- [登记过的偏离](#登记过的偏离)
- [怎么自检](#怎么自检)

## 路由体为什么原样保留

`scripts/tax_server.py` 的 26 条路由体一遍写就与三个既有的消费面之间会多出一整面偏差：

- `frontend/index.html` 的页面 JS 有 12 处按裸契约判定（`if(!res.ok)`、`if(r.error)throw new Error(r.error)`，error 是裸字符串）；
- `references/web_interface.md` 有 20 处按真状态码写接口说明（400/404/500/502/503 字面，含 `paid_llm_disabled`、`quota_exhausted` 两枚 503）；
- `tests/test_server_routes.py` 有 81 处状态码断言；
- 打桩面是硬契约：129 处 `mock.patch.object(tax_server, …)` 与 18 枚 `tax_server.<模块>.<名字>` 属性引用都挂在 `tax_server` 的命名空间里，路由体搬走这些名字就断。

实测 Flask 依赖面（写 `scripts/taxapi/flask_compat.py` 前的取数）：`request.*` 共 7 处、
`jsonify` 81 处且**全部在 return 位置**、`send_from_directory` 1 处（首页发 `index.html`）、
`errorhandler`/`before_request`/`abort`/`app.config`/`make_response`/`render_template`/`redirect`/`url_for`
零处。依赖面这么窄，最小替身就能 1:1 托住整套路由体，逐路由改写反而是在没有判据的面引入偏差。

## 兼容层只补四件

`scripts/taxapi/flask_compat.py` 提供且只提供 `Flask`/`request`/`jsonify`/`send_from_directory`
四件（`scripts/tax_server.py` L57 从这里 import，路由体零改）：

1. `Flask`：`route()` 把 `(rule, methods, handler)` 登记进 `.registered` 表，
   `install_routes()` 据此把 26 条路由挂进 FastAPI/ASGI（`<bbbs_id>` 转 `{bbbs_id}`，
   GET 自动补 HEAD）；`test_client()` 回 starlette `TestClient`。
2. `request`：模块级代理，底层 contextvar——async 包装器 set、线程池里的同步 handler
   读，按请求隔离（16 线程并发 120 次实测零串号）。
3. `jsonify`：出 `JSONResponse`；**元组返回 `(body, code)` 必须显式转状态码**——
   FastAPI 默认会把 `(dict, 404)` 序列化成 JSON 数组且 HTTP 200，这是 `_to_response()`
   的活，也是注入证伪必须打活分支（`body.status_code = status` 那条）的原因。
4. `send_from_directory`：先 `unquote`→`resolve()`→`is_relative_to(root)` 且 `is_file()`，
   否则回 404 JSON（不抛异常）。3.63.0 起首页改由 `scripts/taxweb/pages.py` 装配，
   路由面不再调它，但这四件之一仍是兼容层本体的一部分，由尺钉住路径穿越。

## 保持不变的契约

- 响应体是**裸契约**：真 HTTP 状态码＋`{"error": "<字符串>"}`＋各路由原字段名。
  不换信封（比如恒 200 的 `{code,message,data}` 或适配器仓的 `{data,…,meta}`），
  上面三个消费面全站在这一套上。
- 参数校验仍在 handler 里按原话术做（`keyword required`、`筛选参数不合法：…`、
  `source 只认 npc／chinatax／fgk／aggregated…`），不换成 pydantic 的 422。
- 端点不声明 `response_model`：换载体轮的判据是「响应逐字段与 Flask 时代一致」，
  声明模型是另一轮的重新设计。

## 登记过的偏离

三处与 Flask 真栈行为不同，都已被对跑实测、写入尺或注释：

1. **非 JSON 正文**：Flask 对 `text/plain` 调 `get_json()` 回 415，兼容层回
   400（`_json_body` 的原话术）。`test_server_routes.py` 那条用例只断 400，尺通过；
   形状差异登记在用例注释里。
2. **框架级错误页**：Flask 对未捕获的 HTTPException 回自带 HTML 错误页，兼容层回
   JSON（`{"detail":"Not Found"}`／405）。HTML 错误页不是契约面，前端只读
   `res.ok`/`status`，对跑时按「仅状态一致」归档。
3. **`/api/search` 传数组 500**：Flask 时代 `api_search` 用裸 `request.get_json()`
   不经 `_json_body`，数组到 `data.get(...)` 才炸——这是既有行为不是载体回归，
   载体尺改用经 `_json_body` 的 `/api/classify` 钉非对象正文。

## 怎么自检

- 常驻尺：`tests/test_api_carrier.py`（14 枚）——元组转真状态码、26 条路由表逐条核、
  打桩名字仍挂在 `tax_server`、`request` 按请求隔离、静态服务挡路径穿越、非 JSON
  正文 400、运行时不再 `from flask import`；已登记进 `tests/run_all.py`。
- 换载体当轮的对跑：Flask 真栈（基线副本放 `scripts/` 同目录再 import）与新栈
  逐档对 48 档（26 路由全覆盖＋404/405/PUT 负例＋坏正文坏参数），逐字段比对、
  时间戳键（`gathered_at` 等）白名单——结论「分歧 0」记录在 3.63.0 的提交信息。
