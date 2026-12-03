# 服务载体判据

> 本文件记录 3.63.0 把后端从 Flask 换到 FastAPI（ASGI）、3.64.0 把兼容层退役成
> FastAPI 原生件之后，「什么变了、什么没变」的判据。
> 它不另立规则：路由体、取值闸门与响应体形状都是既有的那套，载体只是托着它们跑。

## 目录

- [路由体为什么原样保留](#路由体为什么原样保留)
- [载体层提供什么](#载体层提供什么)
- [保持不变的契约](#保持不变的契约)
- [登记过的偏离](#登记过的偏离)
- [怎么自检](#怎么自检)

## 路由体为什么原样保留

`scripts/service/tax_server.py` 那 45 条路由体一遍写就与三个既有的消费面之间会多出一整面偏差：

- `scripts/taxweb/ui.py` 与 `scripts/taxweb/ui_panels.py` 的 HTMX 片段在 3.65.3 起替代原先 frontend/index.html 的页面 JS：裸契约那 12 处判定（`if(!res.ok)`、`if(r.error)throw new Error(r.error)`，error 是裸字符串）随旧页退役移除，取数失败改由 `_error`/`_fetch_failed` 落可诊断原话，仍以真状态码与 `{"error": "<字符串>"}` 为判据；
- `references/web_interface.md` 有 20 处按真状态码写接口说明（400/404/500/502/503 字面，含 `paid_llm_disabled`、`quota_exhausted` 两枚 503）；
- `tests/test_server_routes.py` 有 81 处状态码断言；
- 打桩面是硬契约：129 处 `mock.patch.object(tax_server, …)` 与 18 枚 `tax_server.<模块>.<名字>` 属性引用都挂在 `tax_server` 的命名空间里，路由体搬走这些名字就断。

3.63.0 换载体时实测旧栈依赖面：`request.*` 共 7 处、出 JSON 的调用 81 处且**全部在 return 位置**、
`errorhandler`/`before_request`/`abort`/`app.config`/`make_response`/`render_template`/`redirect`/`url_for`
零处。依赖面这么窄，逐路由改写反而是在没有判据的面引入偏差——所以两轮都保留了路由体原样，
只换载体托底。

## 载体层提供什么

3.64.0 起 `scripts/taxweb/webapi.py` 提供且只提供三件（`scripts/service/tax_server.py` L59 从这里 import）：

1. `Web`：`FastAPI` 子类。路由用原生 `@app.get/@app.post` 登记（路径参写 `{bbbs_id}`）；
   `run()`（起 uvicorn）与 `test_client()` 两枚调用面保留。挂三样：`_TupleRoute`
   （允许路由体 `return as_json({...}), 400` 这种元组、在序列化前拆成真状态码的
   `JSONResponse`——登记为「本项目有意的载体约定」）、`BodyError` 的异常处理器
   （没包 try 的路由也兜同一句 400）、`WebContextMiddleware`（每请求读一次体、建只读视图、
   set/reset `_current` contextvar；`MAX_BODY=8MB` 超限 413）。
2. `request`：模块级只读代理，底层 contextvar——中间件 set、线程池里的同步 handler 读，
   按请求隔离（16 线程并发 120 次实测零串号）。提供旧栈实际用过的面：`get_json(silent,force)`、
   `args.get/getlist`、`method`/`path`/`headers`/`content_type`。不用原生 `fastapi.Request`
   的理由：路由取数函数全同步，Starlette 读体是协程。
3. `as_json`：原样交回（不做实事），语义锚「交出去的是正文不是响应对象」——
   81 处调用点全在 return 位置。

## 保持不变的契约

- 响应体是**裸契约**：真 HTTP 状态码＋`{"error": "<字符串>"}`＋各路由原字段名。
  不换信封（比如恒 200 的 `{code,message,data}` 或适配器仓的 `{data,…,meta}`），
  上面三个消费面全站在这一套上。
- 参数校验仍在 handler 里按原话术做（`keyword required`、`筛选参数不合法：…`、
  `source 只认 npc／chinatax／fgk／aggregated…`），不换成 pydantic 的 422。
- 端点不声明 `response_model`：换载体轮的判据是「响应逐字段与旧栈时代一致」，
  声明模型是另一轮的重新设计。

## 登记过的偏离

两处与旧栈真行为不同，都已被对跑实测、写入尺或注释（3.64.0 起非 JSON 正文那档
两出口合成一个，偏离从三处减到两处）：

1. **框架级错误页**：旧栈对未捕获的 HTTPException 回自带 HTML 错误页，本层回
   JSON（`{"detail":"Not Found"}`／405）。HTML 错误页不是契约面，前端只读
   `res.ok`/`status`，对跑时按「仅状态一致」归档。
2. **`/api/search` 传数组 500**：旧栈时代 `api_search` 用裸 `get_json()`
   不经 `_json_body`，数组到 `data.get(...)` 才炸——这是既有行为不是载体回归，
   载体尺改用经 `_json_body` 的 `/api/classify` 钉非对象正文。

## 怎么自检

- 常驻尺：`tests/test_api_carrier.py`（17 枚）——元组拆真状态码、45 条路由表逐条核
  （3.64.5 起含 `/ui*` 面板片段那九条，通配那枚另核它指的 handler 挂在哪台模块上）、
  打桩名字仍挂在 `tax_server`、`request` 按请求隔离、非 JSON 正文 400 一句话、
  运行时文件零旧栈字面；已登记进 `tests/run_all.py`。
- 面板侧的档位口径不在这里，记在 `scripts/service/tax_server.py` 的 `_panel_error` 与
  `tests/test_frontend_ui.py` 的 docstring：交互框架默认把 4xx/5xx 记成不换屏，
  所以读者做得出的动作（留空搜索、算式不填、条目号留空）一律 200＋把原话渲进片段。
- 换载体当轮的对跑：旧栈真栈（基线副本放 `scripts/` 同目录再 import）与新栈
  逐档对 48 档（26 路由全覆盖＋404/405/PUT 负例＋坏正文坏参数），逐字段比对、
  时间戳键（`gathered_at` 等）白名单——结论「分歧 0」记录在 3.63.0 的提交信息；
  3.64.0 退役兼容层的同批冒烟读数（路由表 26 枚、health 200、坏正文 400 一句话、
  未知模板 404、首页 200）记录在 `scripts/taxweb/webapi.py` 的 docstring 与 3.64.0 提交信息。
