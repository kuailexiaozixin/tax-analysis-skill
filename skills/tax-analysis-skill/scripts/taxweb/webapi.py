# -*- coding: utf-8 -*-
"""Web 载体层：FastAPI 原生件（3.64.0 起取代原替身层）。

来历：3.63.0 起这一层叫「兼容层」，把 `tax_server.py` 的旧写法搬到 FastAPI 上；
3.64.0 按用户令（m48861「整个技能移除旧栈，改用 FastAPI」）整份重写，旧名字与
旧语义一并退役——那个旧名字本层不再出现，来历只留在 `references/compatibility.md`。
这一层只剩三件运行时必需的东西：

1. `Web`——`FastAPI` 子类，路由用原生 `@app.get/@app.post` 登记（路径参写
   `{bbbs_id}`）。`run()`／`test_client()` 两枚调用面留着：前者给
   `python scripts/service/tax_server.py` 直跑，后者给载体尺与桌面壳。
2. `request`——**按请求隔离**的只读视图代理（`_current` contextvar，
   `WebContextMiddleware` 每请求 set/reset）。它只提供 `tax_server.py` 实际用到的
   面：`get_json(silent=…)`、`args.get(…)`、`method`、`path`、`headers`、
   `content_type`。为什么不用原生 `fastapi.Request`：26 条路由的取数函数全是同步的
   （`tests/` 里 129 处 `mock.patch.object(tax_server, …)` 钉的就是这套同步函数），
   而 Starlette 读体是协程——所以体在中间件里读一次、每请求一份交给端点，
   机制与 3.63.0 换载体那轮相同。并发隔离由
   `tests/test_api_carrier.py::TestRequestIsPerRequest` 钉（8 词×4 并发）。
3. 状态码元组——路由体照旧写 `return as_json({...}), 400`。FastAPI 原生会把这种
   返回序列化成 `[{...}, 400]`（状态码掉进正文、HTTP 状态还是 200，正是载体尺
   「状态码是真码不是数组」防的形状），所以 `_TupleRoute` 在序列化之前把二元组
   拆成真状态码的 `JSONResponse`。这是本项目的一处**有意的载体约定**，
   登记在 `references/compatibility.md`。

与旧替身的三处**刻意不同**（都是往 FastAPI 靠，不是行为漂移）：

- 不再有旧名字：正文 helper 改叫 `as_json`（旧名那枚，81 处全在 return 位置），
  静态目录服务与 `app.config`／`before_request`／`errorhandler` 一并删——
  `tax_server.py` 一处没用（grep 实测零处调用），留着只会让人以为还有这套钩子。
- 正文解不开时统一 **400**＋`{"error": "请求体要是一个 JSON 对象"}`，不再有
  **415** 这一档（旧替身只在带 `silent` 的路径上对齐过 400，不带的回旧栈那档
  415；两个出口合成一个，`web_interface.md` 少一档）。
- 抛的是 `BodyError`（**故意继承 `ValueError`**），顺着路由里既有的
  `except ValueError` 走成 400；没包 try 的路由由 `Web` 上的异常处理器兜住
  同一句话。

登记过的既有偏离（不是本层引入）：`POST /api/search` 传 JSON 数组回 500——
`api_search` 用不带 `silent` 的 `get_json()` 而不经 `_json_body`，数组在
`data.get(...)` 上才炸；这是换载体之前就有的行为，见
`references/compatibility.md`「登记过的偏离」。
"""
from __future__ import annotations

import contextlib
import contextvars
import functools
import inspect
import json
from typing import Any, Iterable, Optional, Tuple

from fastapi import FastAPI, Request as StarRequest
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool

__all__ = [
    "Web",
    "WebContextMiddleware",
    "request",
    "as_json",
    "json_body",
    "BodyError",
    "WEB_ERROR",
    "WEB_MSG_BODY",
]

#: 错误正文的键——全项目统一 `{"error": "…"}`，换信封会打断前端与两端适配器。
WEB_ERROR = "error"

#: 正文解不开时那唯一一句话。`_json_body` 用的也是它，一处改两处生效。
WEB_MSG_BODY = "请求体要是一个 JSON 对象"


class BodyError(ValueError):
    """请求体不是可消费的 JSON。

    **故意继承 `ValueError`**：`tax_server.py` 里每处校验都是
    `try: … except ValueError as e: return as_json({"error": str(e)}), 400`，
    继承它就能顺着既有那条路走成 400；万一某条路由没包 try（`/api/search` 就是），
    再由 `Web` 上登记的异常处理器兜住同一句话，两个出口话术一致。
    """


class _Unset:
    __slots__ = ()


_UNSET = _Unset()


class _Args:
    """`request.args` 的最小面：`get(key, default=None, type=None)`／`getlist`／`in`。

    重复键按 Starlette `multi_items()` 的顺序取第一枚——旧替身同口径，
    四枚 `request.args.get("keyword"/"province", "")` 只可能撞见这一种差异。
    """

    __slots__ = ("_pairs",)

    def __init__(self, pairs: Iterable[Tuple[str, str]]):
        self._pairs = list(pairs)

    def get(self, key, default=None, type=None):  # noqa: A002 - 对齐既有调用名
        found: Optional[str] = None
        hit = False
        for k, v in self._pairs:
            if k == key:
                found, hit = v, True
                break
        if not hit:
            return default
        if type is None:
            return found
        try:
            return type(found)
        except (TypeError, ValueError):
            return default

    def getlist(self, key):
        return [v for k, v in self._pairs if k == key]

    def items(self):
        return list(self._pairs)

    def __contains__(self, key):
        return any(k == key for k, v in self._pairs)

    def __iter__(self):
        return iter(self._pairs)


class _View:
    """一枚请求的只读视图。体在中间件里读过，端点侧不再碰协程。"""

    __slots__ = ("method", "path", "query_string", "headers", "content_type",
                 "args", "_body", "_parsed", "_failed", "_form")

    def __init__(self, req: StarRequest, body: bytes):
        self.method = req.method
        self.path = req.url.path
        self.query_string = req.url.query
        self.headers = req.headers
        self.content_type = req.headers.get("content-type") or ""
        self.args = _Args(req.query_params.multi_items())
        self._body = body
        self._parsed: Any = _UNSET
        self._failed = False
        self._form: Optional[_Args] = None

    @property
    def form(self) -> _Args:
        """`application/x-www-form-urlencoded` 的正文，HTMX 的默认发法。

        旧替身没有这一枚（旧栈侧的表单入口另叫一名），3.64.4 加它只为一件事：
        `/ui/results` 收的是表单，要能归一到与 `POST /api/search` 同形的 dict，
        两个入口共用同一套校验，而不是让界面自己拼 JSON。
        """
        if self._form is None:
            ctype = (self.content_type or "").lower()
            pairs: list = []
            if "urlencoded" in ctype and self._body:
                from urllib.parse import parse_qsl
                pairs = parse_qsl(self._body.decode("utf-8", "replace"),
                                  keep_blank_values=True)
            self._form = _Args(pairs)
        return self._form

    def get_json(self, silent: bool = False, force: bool = False):
        """解析请求体。`silent=True` 失败回 None；否则抛 `BodyError`。

        同一请求里重复调用只解一次（结果缓存在 `_parsed`）：路由体里那种
        「先 `_json_body()` 再 `data.get()`」的写法不会二次付解析成本。
        """
        if self._parsed is not _UNSET:
            if self._failed:
                if silent:
                    return None
                raise BodyError(WEB_MSG_BODY)
            return self._parsed
        ctype = (self.content_type or "").lower()
        raw = self._body or b""
        bad = True
        data: Any = None
        if raw:
            if "json" in ctype or force:
                try:
                    data = json.loads(raw.decode("utf-8", "replace"))
                except (ValueError, UnicodeDecodeError):
                    bad = True
                else:
                    bad = False
        if bad:
            self._parsed = None
            self._failed = True
            if silent:
                return None
            raise BodyError(WEB_MSG_BODY)
        self._parsed = data
        return data

    def json(self):
        """原生 `Request` 的同名入口，语义与 `get_json()` 一致。"""
        return self.get_json()


class _Proxy:
    """模块级 `request`：转发到当前请求的视图。取不到就是编程错误，不含糊。"""

    __slots__ = ()

    def _view(self) -> _View:
        view = _current.get()
        if view is None:
            raise RuntimeError(
                "taxweb.request 只能在请求处理中读取；取不到请求上下文，"
                "要么是这一层被载了两份（各持一只 contextvar），"
                "要么是在请求外调了它")
        return view

    def __getattr__(self, name):
        return getattr(self._view(), name)

    def __bool__(self):
        return _current.get() is not None


_current: "contextvars.ContextVar[Optional[_View]]" = contextvars.ContextVar(
    "taxweb_request", default=None)

request = _Proxy()


class _SealedView:
    """把一份现成的 dict 冒充成本次的请求体，只透出 `get_json`，`args` 可换可不换。

    3.64.4 的面板路由用得上：`/ui/wb/*` 收的是表单，归一成 dict 之后要交给
    `/api/*` 那批 handler 原样跑——校验与话术必须只有一份。直接调 handler 的话，
    handler 里的 `_json_body()` 会去读那份表单正文（`get_json` 解不出 JSON 就抛
    BodyError），所以这里换一只视图进去，让那一读拿到的是归好的 dict。
    `args` 给了就换成面板带回来的查询值（旧页把 keyword 挂在 URL 上，面板把它收
    在表单里，`api_interpretations` 那一类读 `request.args.get` 的路由要跟同一
    口径）；不给仍旧读真请求，免得别的取值跟着漂。`form`/`method`/`path` 一律读
    真请求。
    """

    def __init__(self, real, data, args=None):
        self._real = real
        self._data = data
        self._args = args

    def get_json(self, silent=False, force=False):   # noqa: A002 - 口径对齐 _View
        return self._data

    @property
    def args(self):
        return _Args(self._args.items()) if self._args is not None \
            else self._real.args

    def __getattr__(self, name):
        return getattr(self._real, name)


@contextlib.contextmanager
def json_body(data, args=None):
    """在 `with json_body(payload):` 里调用 handler，它读到的正文就是这份 payload。

    只在请求上下文之内有效——出了请求就没有 `_current` 可换，这时直接抛错而不是
    悄悄建一只空视图，免得「面板路由在测试里能跑、真机上取不到上下文」这种坑
    再走一遍（3.63.0 那条双份模块的坑就是这么爆的）。
    """
    real = _current.get()
    if real is None:
        raise RuntimeError("json_body 只能在请求处理中使用；这里没有请求上下文")
    token = _current.set(_SealedView(real, data, args))
    try:
        yield data
    finally:
        _current.reset(token)


def as_json(payload):
    """把路由体的返回值标成「这是 JSON 正文」，原样交回。

    FastAPI 的默认响应类会把 dict／list 序列化成 `application/json`，所以这一枚
    不做实事；留着是因为路由体里有 81 处这个写法，比裸 return 一个 dict 更清楚
    ——交出去的是正文，不是响应对象。
    """
    return payload


def _unwrap_tuple(out):
    """`(正文, 状态码)` → 真状态码的 `JSONResponse`；其它形状原样返回。

    只认「dict 或 list ＋ 一个 int」的二元组。`bool` 是 `int` 的子类，挡掉，
    免得哪天有人 return 两个布尔值被误判成状态码。三元组及以上不猜，原样交回
    （FastAPI 会序列化成数组，那是调用方写错了，载体尺会红）。
    """
    if (isinstance(out, tuple) and len(out) == 2
            and isinstance(out[1], int) and not isinstance(out[1], bool)
            and isinstance(out[0], (dict, list))):
        return JSONResponse(out[0], status_code=out[1])
    return out


class _TupleRoute(APIRoute):
    """`APIRoute` 子类：允许端点 `return 正文, 状态码`。见模块 docstring 第 3 条。

    包装点在**端点**上而不是响应之后：FastAPI 一旦把返回值当成正文走序列化，
    元组就已经变成数组了。同步端点仍然过 `run_in_threadpool`（与 FastAPI 自己的
    选择一致），不然路由里那些联网取数的同步函数会把事件循环堵住。
    """

    def __init__(self, path, endpoint, **kwargs):
        if inspect.iscoroutinefunction(endpoint):

            @functools.wraps(endpoint)
            async def wrapped(*args, **kw):
                return _unwrap_tuple(await endpoint(*args, **kw))
        else:

            @functools.wraps(endpoint)
            async def wrapped(*args, **kw):
                return _unwrap_tuple(await run_in_threadpool(endpoint, *args, **kw))

        super().__init__(path, wrapped, **kwargs)


async def _body_error_handler(_request, exc: BodyError):
    return JSONResponse({WEB_ERROR: str(exc)}, status_code=400)


class Web(FastAPI):
    """FastAPI 本体＋两枚调用面：`run()`（起 uvicorn）与 `test_client()`。

    `route_class` 挂 `_TupleRoute`，所以本项目的路由体可以写
    `return as_json({...}), 400`；`BodyError` 有全局异常处理器兜底，
    没包 try 的路由也只会出 400，不会漏成 500。
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("default_response_class", JSONResponse)
        kwargs.pop("route_class", None)      # FastAPI 不吃这枚形参，下面挂 router
        super().__init__(*args, **kwargs)
        # `@app.get/@app.post` 最终走 `self.router.add_api_route`，那里取
        # `router.route_class`——所以换路由类要挂在这里，不是传给 FastAPI()。
        self.router.route_class = _TupleRoute
        self.add_exception_handler(BodyError, _body_error_handler)
        # 中间件在构造期就挂上：`request` 代理只能读 `_current`，谁的实例少了这一层，
        # 那台应用上所有取正文的路由都会报「取不到请求上下文」。
        self.add_middleware(WebContextMiddleware)

    def run(self, host="127.0.0.1", port=5080, debug=False, **kwargs):
        from taxweb.app import serve

        serve(host=host, port=port, app=self, **kwargs)

    def test_client(self, **kwargs):
        from fastapi.testclient import TestClient

        return TestClient(self, **kwargs)


class WebContextMiddleware:
    """纯 ASGI 中间件：读一次体、建 `_View`、塞进 contextvar，请求结束即 reset。

    写成纯 ASGI 而不是 `BaseHTTPMiddleware`，因为后者会为每次读体再套一层 anyio
    流包装；这里只要「读一次、交给端点」。异常不在这里吞——错误档位由路由自己
    （或 `Web` 上的 `BodyError` 处理器）决定。
    """

    MAX_BODY = 8 * 1024 * 1024      # 8MB。正文都是小 JSON；超限直接 413，不读第二眼。

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        req = StarRequest(scope, receive=receive)
        body = await req.body()
        if len(body) > self.MAX_BODY:
            await JSONResponse(
                {WEB_ERROR: "请求体超过上限（%d 字节）" % self.MAX_BODY},
                status_code=413)(scope, receive, send)
            return
        view = _View(req, body)
        token = _current.set(view)
        try:
            await self.app(scope, _replay(receive, body), send)
        finally:
            _current.reset(token)


def _replay(receive, body):
    """体已被本层读过：把同一份体再交一次，之后原样透传给下游。

    端点里的同步函数不会再读体（`_View` 已缓存），但 FastAPI 在少数路径上仍可能
    再取一次；给一个可回放的 receive 比给一个只会报断开的 receive 更稳。
    """
    sent = False

    async def wrapped():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return wrapped
