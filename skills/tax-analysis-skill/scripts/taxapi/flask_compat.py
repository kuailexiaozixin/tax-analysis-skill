"""flask_compat —— 让 `scripts/tax_server.py` 的路由体不改一行就能跑在 ASGI 上。

这不是「通用 Flask 实现」，是 `tax_server.py` 用到的那一小格的替身，边界由测绘
决定（`pre63req.py`）：全文 `request.*` 只出现 7 处（`args` 4、`get_json` 3）、
`jsonify` 81 处全在 return 位置、`send_from_directory` 1 处，`errorhandler`／
`before_request`／`abort`／`make_response`／`render_template`／`redirect`／
`url_for` 零处。多一个都不做——做得越多，越容易在某个没人注意的分支上与原行为
分叉，而这一层存在的唯一理由就是不产生分叉。

三件要紧的事：

1. **同步 handler 进线程池**。路由体里有阻塞的网络与磁盘调用（取正文、解 docx）。
   直接在事件循环里跑会卡死整个服务，所以每条路由包一层 `run_in_threadpool`。

2. **`request` 是 contextvar 代理，不是线程局部**。包装器在事件循环里 set，
   线程池里读到的仍是同一条请求。16 线程 × 120 次并发实测零串号；换成
   `threading.local` 会在复用上出错，换成模块级全局会在并发下互相盖。

3. **元组返回要自己拆**。`return jsonify({...}), 400` 这种 Flask 形，若原样交给
   FastAPI，会被当成「一个两元素列表」序列化成 `[{"error":…},400]` 且 HTTP 200
   ——不报错，静悄悄地把状态码写进正文。`_to_response` 就是拦这一手的。

`app.run()` 与 `app.test_client()` 保留同名，为的是既有调用点（命令行直跑
`python scripts/tax_server.py`、以及测试里的 `tax_server.app.test_client()`）
不必同时改；两者内部都已不碰 Flask。
"""

import contextvars
import json
import re
from pathlib import Path
from urllib.parse import unquote

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request as _StarRequest
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

__all__ = [
    "BadRequest",
    "Flask",
    "UnsupportedMediaType",
    "install_routes",
    "jsonify",
    "request",
    "send_from_directory",
]


class FlaskHTTPError(Exception):
    """替身版的 werkzeug HTTPException：带状态码，由包装器转成 JSON 响应。

    `description` 是要发给客户端的正文，每条话术照 werkzeug 原文写死在类里。
    早先版拿类的 docstring 兜底，等于把我写的注释当错误话术发出去——2026-11-30
    双栈对跑真漏了一句「请求体不是 JSON（对齐 werkzeug…）」，所以不许再这么写。
    """

    code = 500
    DEFAULT_MESSAGE = "请求未成功"

    def __init__(self, code=None, description=None):
        if code is not None:
            self.code = code
        self.description = description or self.DEFAULT_MESSAGE
        super().__init__(self.description)


class BadRequest(FlaskHTTPError):
    """正文解不成 JSON（content-type 是 JSON 或 force），对齐 werkzeug 的 400。"""

    code = 400
    DEFAULT_MESSAGE = "Failed decoding JSON. Bad content"


class UnsupportedMediaType(FlaskHTTPError):
    """content-type 不是 JSON 却调了不带 silent 的 `get_json()`；werkzeug 这档 415。"""

    code = 415
    DEFAULT_MESSAGE = ("The browser (or proxy) sent a request that this server "
                       "could not understand.")


_MISS = object()
_current = contextvars.ContextVar("flask_compat_request", default=None)


class _Args:
    """`request.args` 的最小子集：get(key, default=None, type=None)／getlist／in。"""

    def __init__(self, pairs):
        self._pairs = pairs

    def get(self, key, default=None, type=None):  # noqa: A002 - 名字对齐 Flask
        for k, v in self._pairs:
            if k == key:
                if type is None:
                    return v
                try:
                    return type(v)
                except (TypeError, ValueError):
                    return default
        return default

    def getlist(self, key):
        return [v for k, v in self._pairs if k == key]

    def __contains__(self, key):
        return any(k == key for k, _ in self._pairs)

    def __iter__(self):
        return iter(k for k, _ in self._pairs)


class ShimRequest:
    def __init__(self, star_request, body, args_pairs):
        self._r = star_request
        self._body = body
        self._args = _Args(args_pairs)
        self._json = _MISS
        self._err = None

    @property
    def args(self):
        return self._args

    @property
    def form(self):
        return _Args([])

    @property
    def method(self):
        return self._r.method.upper()

    @property
    def path(self):
        return self._r.url.path

    @property
    def query_string(self):
        return (self._r.url.query or "").encode("utf-8")

    @property
    def headers(self):
        return self._r.headers

    @property
    def content_type(self):
        return self._r.headers.get("content-type")

    def get_json(self, silent=False, force=False):
        if self._json is _MISS:
            ctype = (self.content_type or "").split(";")[0].strip().lower()
            raw = self._body
            err = None
            parsed = None
            if not (ctype.endswith("json") or force):
                err = "type"                      # werkzeug：内容类型就不是 JSON
            elif not raw:
                err = "bad"                       # 空正文，与 Flask 同样算 400
            else:
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    err = "bad"
            self._err = err
            self._json = parsed
        if getattr(self, "_err", None) is not None and not silent:
            raise BadRequest() if self._err == "bad" else UnsupportedMediaType()
        return self._json


class _RequestProxy:
    """模块级 `request` 这个名字；实际对象在 contextvar 里。"""

    def __getattr__(self, name):
        cur = _current.get()
        if cur is None:
            raise RuntimeError("flask_compat: working outside of request context")
        return getattr(cur, name)

    def __bool__(self):
        return _current.get() is not None


request = _RequestProxy()


def jsonify(*args, **kwargs):
    """只出现在 return 位置（81 处实测），所以只需产出一个响应对象。"""
    if kwargs:
        if args:
            raise TypeError("jsonify() takes either args or kwargs, not both")
        return JSONResponse(content=kwargs)
    if len(args) == 1:
        return JSONResponse(content=args[0])
    return JSONResponse(content=list(args))


def send_from_directory(directory, path, **kwargs):
    """只用来发前端首页那一枚；仍挡住 `../`，不因为调用点是常量就省掉判据。"""
    if "%" in path:
        path = unquote(path)
    root = Path(directory).resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return JSONResponse(content={"error": "not found"}, status_code=404)
    return FileResponse(str(target))


class Flask:
    """登记路由的壳。真正的装配在 `install_routes`／`taxapi.app.create_app`。"""

    def __init__(self, import_name, **kwargs):
        self.import_name = import_name
        self.config = {}
        self.static_folder = kwargs.get("static_folder")
        self.registered = []      # (rule, methods, handler)，按登记顺序装进路由表

    def route(self, rule, methods=None, **kwargs):
        def deco(fn):
            ms = [m.upper() for m in (methods or ["GET"])]
            if "GET" in ms and "HEAD" not in ms:
                ms.append("HEAD")       # Flask 对 GET 自动带 HEAD，尺里不探这格
            self.registered.append((rule, ms, fn))
            return fn
        return deco

    # 这两个方法的存在只为让旧调用点原样可用；内部已无 Flask。
    def run(self, host=None, port=None, debug=False, **kwargs):
        from taxapi.app import serve

        serve(self, host=host, port=port)

    def test_client(self, **kwargs):
        from starlette.testclient import TestClient

        from taxapi.app import create_app

        return TestClient(create_app(self))


_PARAM = re.compile(r"<([A-Za-z_][A-Za-z0-9_]*)(?::[^>]*)?>")


def to_starlette_path(rule):
    """`/api/detail/<bbbs_id>` → `/api/detail/{bbbs_id}`；顺带丢掉 Flask 的 `<int:x>`。"""
    return _PARAM.sub(lambda m: "{%s}" % m.group(1), rule)


def _to_response(out):
    if isinstance(out, Response):
        return out
    if isinstance(out, tuple):
        body, status = out[0], out[1]
        if isinstance(body, Response):
            body.status_code = status
            return body
        return JSONResponse(content=body, status_code=status)
    return JSONResponse(content=out)


def install_routes(app, module):
    """把 Flask 形 app 登记的路由装进 FastAPI app（按登记顺序）。

    `module` 既可以是带 `.app` 的模块（tax_server），也可以是 Flask 实例本身
    （`Flask.test_client()` 那条路）。
    """
    target = getattr(module, "app", module)

    def make(handler):
        async def ep(request_obj):
            body = await request_obj.body()
            pairs = [(k, v) for k, v in request_obj.query_params.multi_items()]
            token = _current.set(ShimRequest(request_obj, body, pairs))
            try:
                kwargs = dict(request_obj.path_params)
                out = await run_in_threadpool(
                    lambda: handler(**kwargs) if kwargs else handler())
            except FlaskHTTPError as e:
                return JSONResponse(content={"error": e.description},
                                    status_code=e.code)
            finally:
                _current.reset(token)
            return _to_response(out)

        ep.__annotations__["request_obj"] = _StarRequest
        return ep

    for rule, methods, handler in target.registered:
        app.routes.append(Route(to_starlette_path(rule), make(handler),
                                methods=methods))
    return app
