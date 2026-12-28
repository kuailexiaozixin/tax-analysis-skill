#!/usr/bin/env python3
"""flk/chinatax/ctaxnews 三源入口导航等待策略契约：search 入口用 commit。

以假引擎记录 navigate 调用参数（密闭、不依赖活壳），验证三源 search 的入口导航
采用 commit 策略——入口页仅为页内 fetch 的同源载体，首字节即返回可省整页 DOM 解析。
read/doc 模式不经此入口（走各自 DOM 提取路径），不受本契约约束。
"""
from fakes import FakeEngine as _FakeEngine
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "search_source"))
import scripts  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_src(fake, src):
    """以假引擎替换 _engine 后加载目标源 fetch.py。

    包导入下 `from scripts.fetch import _engine` 优先读 scripts 包属性（脏态缓存真实引擎），
    故须同时打桩包属性与 sys.modules；finally 还原属性，sys.modules 由 conftest 夹具还原。"""
    prev = getattr(scripts, "_engine", None)
    sys.modules["scripts.fetch._engine"] = fake
    scripts.fetch._engine = fake
    try:
        return _load(f"{src}_fetch_nav_test", ROOT / "search_source" / src / "fetch.py")
    finally:
        if prev is None:
            scripts.__dict__.pop("_engine", None)
        else:
            scripts.fetch._engine = prev


def test_flk_search_uses_commit():
    fake = _FakeEngine()
    S = _load_src(fake, "flk")
    S._search_driver("增值税", False, 1, 10)
    assert fake.navs[-1][2] == "commit", f"flk 最后一次导航非 commit: {fake.navs}"


def test_chinatax_search_uses_commit():
    fake = _FakeEngine()
    S = _load_src(fake, "chinatax")
    S._fetch(S._INP_SEARCH, {"kw": "增值税", "n": 10, "page": 0, "pages": 1})
    assert fake.navs[-1][2] == "commit", f"chinatax 最后一次导航非 commit: {fake.navs}"


def test_ctaxnews_search_uses_commit():
    fake = _FakeEngine()
    S = _load_src(fake, "ctaxnews")
    S._fetch(S._INP_SEARCH, {"kw": "增值税", "page": 0, "pages": 1})
    assert fake.navs[-1][2] == "commit", f"ctaxnews 最后一次导航非 commit: {fake.navs}"
