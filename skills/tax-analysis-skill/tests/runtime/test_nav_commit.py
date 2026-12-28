#!/usr/bin/env python3
"""导航等待策略契约测试：入口导航 commit 优先，正文提取仍 domcontentloaded。

经 monkeypatch 注入假页对象（自动还原，不依赖活壳，密闭确定）：
  - navigate 默认 wait_until='domcontentloaded'（read 正文提取的既定策略）
  - navigate(wait_until='commit') 透传给 pg.goto
  - run_inpage 入口导航默认 'commit'（入口页仅为页内 fetch 的同源载体）
"""
from fakes import FakePage as _FakePage
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "search_source"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ENG = _load("engine_mod", ROOT / "scripts" / "fetch" / "_engine.py")


def test_navigate_default_is_domcontentloaded(monkeypatch):
    pg = _FakePage()
    monkeypatch.setattr(ENG, "page", lambda: pg)
    ENG.navigate("http://example.test/")
    assert pg.goto_calls[0][1] == "domcontentloaded"


def test_navigate_commit_passthrough(monkeypatch):
    pg = _FakePage()
    monkeypatch.setattr(ENG, "page", lambda: pg)
    ENG.navigate("http://example.test/", wait_until="commit")
    assert pg.goto_calls[0][1] == "commit"


def test_run_inpage_entry_defaults_to_commit(monkeypatch):
    """入口导航默认 commit：页内 fetch 模式无需等入口页 DOM 解析完成。"""
    pg = _FakePage()
    monkeypatch.setattr(ENG, "page", lambda: pg)
    seen = []
    monkeypatch.setattr(
        ENG, "evaluate", lambda fn, *a: seen.append(fn) or {"status": "ok"})
    ENG.run_inpage("http://example.test/", "async cfg => 1", {"url": "x"})
    assert pg.goto_calls[0][1] == "commit"
    assert seen


def test_navigate_wait_ms_zero_skips_fixed_wait(monkeypatch):
    pg = _FakePage()
    monkeypatch.setattr(ENG, "page", lambda: pg)
    ENG.navigate("http://example.test/", wait_ms=0)
    assert pg.waits == []
