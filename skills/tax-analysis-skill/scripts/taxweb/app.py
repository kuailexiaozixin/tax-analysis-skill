"""taxweb.app —— 把 `scripts/service/tax_server.py` 的路由交成 ASGI 应用（FastAPI 宿主）。

3.64.0 的内嵌 API 端入口。三种用法共用这一枚应用：

- 起服务：`python scripts/taxweb/app.py`（桌面壳与 `start_local.bat` 用的就是这条，
  或 `python scripts/service/tax_server.py`，它现在也走这里），默认
  `http://127.0.0.1:5080`，跟随 `TAX_BIND`/`TAX_PORT`。
- 桌面壳：`scripts/taxweb/shell.py` 在子线程里跑 `serve()`，等端口通了再开窗。
- 测试：`from taxweb.app import create_app` → `TestClient(create_app())`。

3.64.0 起这里不再「把路由装进应用」——`tax_server.py` 自己就是用
`@app.get/@app.post` 登记的原生 FastAPI 应用（`taxweb.webapi.Web`），本文件只剩
三件事：挂 sys.path、配 `tax_service`、起 uvicorn。宿主次序那句实测结论仍然成立
（**FastAPI 作外层，先注册 `/api/*`，再 `mount("/", fasthtml_app)`**；反装会在第一个
请求上炸 `AssertionError: fastapi_middleware_astack not found in request scope`）。

导入路径的坑保留在 `taxweb/__init__.py` 的守卫里：这一层的 `request` 靠 contextvar
传递，模块被载成两份就会让路由集体取不到正文（2026-12-01 实测 GET 全 200、
POST 全 500）。所以本文件一律用包名导入，直跑也不退回相对导入之外的第三条路。

`tax_service.configure(ROOT)` 在这里做一次：三仓时代的 engine.py 负责调它，内嵌后
没有那枚文件了，不配就每次取模板都 500。ROOT 取仓库根，模板路径因此落在
`references/output_templates.md`。
"""

import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[1]
# 引擎住在 scripts/{core,engines,service}/，import tax_srcpath 前先挂层目录。
for _d in ("core", "engines", "service"):
    _p = _REPO_ROOT / "scripts" / _d
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tax_srcpath as _shared_path  # noqa: E402

_shared_path.install()

import tax_server  # noqa: E402
import tax_service  # noqa: E402

DEFAULT_TITLE = "tax-analysis-skill"


def create_app(source=None, *, title=DEFAULT_TITLE):
    """返回挂着 26 条路由的 FastAPI 应用。

    路由体住在 `tax_server`，应用对象就是 `tax_server.app`（模块级单例——
    129 处 `mock.patch.object(tax_server, …)` 打桩面与「路由从那儿登记」这条
    契约靠它）。`source` 留着是为了兼容旧写法（传一枚已登记路由的载体进来就用
    它），默认那条路不碰它。
    """
    tax_service.configure(_REPO_ROOT)
    app = source if source is not None else tax_server.app
    if title and getattr(app, "title", None) in (None, ""):
        app.title = title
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


def resolve_port(want=None, default=5080):
    """端口口径一枚（2026-12-05，由 app.serve 与 shell.run 共用）：

    - `want` 给了就用它，包括 0——0 是「让 OS 分配」的有意值，别被 `or` 吃掉。
    - `want` 是 None：读 TAX_PORT，读不出或写坏了回落 `default`，不炸在启动处。
    """
    if want is not None:
        return int(want)
    try:
        return int(os.getenv("TAX_PORT", default))
    except (TypeError, ValueError):
        return default


def bind_port(default=5080):
    return resolve_port(None, default)


def serve(source=None, host=None, port=None, *, app=None):
    """跑起来。`reload=False` 是 fasthtml-desktop 的硬条款：带 reload 会让窗口
    与服务的父子关系在热重载时断掉。"""
    import uvicorn

    if app is None:
        app = create_app(source)
    return uvicorn.run(app, host=host or bind_host(),
                       port=int(port if port is not None else bind_port()),
                       reload=False, log_level="info")


# `uvicorn taxweb.app:app` 用得到；不在 import 期建应用会省一次 configure，但
# 留着它更省事，configure 是幂等的。
app = create_app()

if __name__ == "__main__":
    serve(app=app)
