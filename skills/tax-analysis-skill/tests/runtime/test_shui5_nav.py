#!/usr/bin/env python3
"""shui5 导航等待策略契约：search/doc/list 入口 commit，read 保持 domcontentloaded。

以假引擎替换 _engine 后加载 shui5.fetch（密闭、不依赖活壳），记录 navigate 调用参数，
验证 T4 导航优化在生产路径上的行为：
  - search/doc/list 仅页内 fetch：入口导航 commit（首字节即返回，省整页 DOM 解析）
  - read 从 DOM 提取正文：入口导航仍 domcontentloaded
"""
from fakes import FakeEngine as _FakeEngine
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "search_source"))



def _load_shui5(fake, monkeypatch):
    """以假引擎替换 _engine 后加载 shui5.fetch 模块。

    包导入下 `from scripts.fetch import _engine` 读取的是 scripts.fetch 包的
    _engine 属性（而非仅 sys.modules），故须同时打桩包属性与 sys.modules；
    monkeypatch 自动还原。"""
    import scripts.fetch
    monkeypatch.setitem(sys.modules, "scripts.fetch._engine", fake)
    monkeypatch.setattr(scripts.fetch, "_engine", fake, raising=False)
    spec = importlib.util.spec_from_file_location(
        "shui5_fetch_nav_test", ROOT / "search_source" / "shui5" / "fetch.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["shui5_fetch_nav_test"] = mod
    spec.loader.exec_module(mod)
    return mod


_INP_ATTRS = {"search": "_INP_SEARCH", "doc": "_INP_DOC",
              "list": "_INP_LIST", "read": "_INP_READ"}


def test_search_doc_list_use_commit(monkeypatch):
    """三个仅页内 fetch 的模式：入口导航 commit。"""
    for mode in ("search", "doc", "list"):
        fake = _FakeEngine()
        S = _load_shui5(fake, monkeypatch)
        S._fetch(getattr(S, _INP_ATTRS[mode]), {"kw": "增值税"})
        assert fake.navs == [(S.SITE, 1000, "commit")], mode


def test_read_keeps_domcontentloaded(monkeypatch):
    """read 从 DOM 提取正文：入口导航仍 domcontentloaded。"""
    fake = _FakeEngine()
    S = _load_shui5(fake, monkeypatch)
    S._fetch(S._INP_READ, {"url": "https://www.shui5.cn/article/x/1.html"},
             nav_wait="domcontentloaded")
    assert fake.navs == [(S.SITE, 1000, "domcontentloaded")]
