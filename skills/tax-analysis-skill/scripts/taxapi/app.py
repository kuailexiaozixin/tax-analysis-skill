"""taxapi.app —— 把 `scripts/tax_server.py` 的路由装成 ASGI 应用（FastAPI 宿主）。

3.63.0 的内嵌 API 端入口。三种用法共用这一枚应用：

- 起服务：`python scripts/taxapi/app.py`（或 `python scripts/tax_server.py`，
  它现在也走这里），默认 `http://127.0.0.1:5080`，跟随 `TAX_BIND`/`TAX_PORT`。
- 桌面壳：`scripts/taxweb/shell.py` 在子线程里跑 `serve()`，等端口通了再开窗。
- 测试：`from taxapi.app import create_app` → `TestClient(create_app())`；
  既有 `tax_server.app.test_client()` 的写法同样可用（见 flask_compat.Flask）。

宿主关系是实测定的（2026-11-30）：**FastAPI 作外层，先注册 `/api/*`，再
`mount("/", fasthtml_app)`**。反过来把 FastAPI 的路由塞进 FastHTML，会在第一个
请求上炸 `AssertionError: fastapi_middleware_astack not found in request scope`；
而先挂 FastHTML 再注册 API 会让 `/api/*` 全 404。所以这层只管 API，页面挂载留给
`scripts/taxweb`，由它按这个顺序并进来。

`tax_service.configure(ROOT)` 在这里做一次：三仓时代的 engine.py 负责调它，内嵌后
没有那枚文件了，不配就每次取模板都 500。ROOT 取仓库根，模板路径因此落在
`references/output_templates.md`。
"""

import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[1]
if str(_REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import tax_srcpath as _shared_path  # noqa: E402

_shared_path.install()

from fastapi import FastAPI  # noqa: E402

import tax_server  # noqa: E402
import tax_service  # noqa: E402

# 一律按包名导入，**不许**退回裸 `import flask_compat`：直跑
# （`python scripts/taxapi/app.py`，start_local.bat 用的就是这条）时本文件是
# `__main__`，裸导入会把 `flask_compat` 载成第二枚模块对象，而 `tax_server.py`
# 用的是 `taxapi.flask_compat` 那一枚——两份各有一只 contextvar，包装器 set 的
# 那只没人读，凡碰 `request.*` 的路由全 500（2026-12-01 实测：GET 全 200、
# POST 全 500，六套尺因为都走包内导入而全绿）。`scripts/` 在 L28 已经挂上了，
# 所以包名导入在两种启动路径下都成立。
try:
    from taxapi.flask_compat import install_routes  # noqa: E402
except ImportError:                 # 极端情况：scripts/ 不在 sys.path（例如被别的
    from .flask_compat import install_routes      # 程序用路径外的 loader 载入），
                                                  # 退回同目录那份，仍是同一个包

DEFAULT_TITLE = "tax-analysis-skill"


def create_app(source=None, *, title=DEFAULT_TITLE):
    """返回挂着 26 条路由的 FastAPI 应用。

    `source` 默认取 `tax_server`（它在自己模块里用装饰器登记路由）。传别的
    Flask 形模块只是为了让 `tax_server.app.test_client()` 这类旧写法不用改。
    """
    module = source if source is not None else tax_server
    tax_service.configure(_REPO_ROOT)
    app = FastAPI(title=title, version=getattr(tax_server, "API_VERSION", None) or _version())
    install_routes(app, module)
    return app


def _version():
    try:
        text = (_REPO_ROOT / "SKILL.md").read_text(encoding="utf-8")
    except OSError:
        return "0.0.0"
    for line in text.splitlines():
        if line.startswith("version:"):
            return line.split(":", 1)[1].strip().strip('"')
    return "0.0.0"


def bind_host():
    return (os.getenv("TAX_BIND", "127.0.0.1").strip() or "127.0.0.1")


def bind_port(default=5080):
    try:
        return int(os.getenv("TAX_PORT", default))
    except (TypeError, ValueError):
        return default


def serve(source=None, host=None, port=None, *, app=None):
    """跑起来。`reload=False` 是 fasthtml-desktop 的硬条款：带 reload 会让窗口
    与服务的父子关系在热重载时断掉。"""
    import uvicorn

    if app is None:
        app = create_app(source)
    return uvicorn.run(app, host=host or bind_host(),
                       port=int(port if port is not None else bind_port()),
                       reload=False, log_level="info")


# `uvicorn taxapi.app:app` 用得到；不在 import 期建应用会省一次 configure，但
# 留着它更省事，configure 是幂等的。
app = create_app()

if __name__ == "__main__":
    serve(app=app)
