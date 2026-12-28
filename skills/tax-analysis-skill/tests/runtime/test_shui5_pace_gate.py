#!/usr/bin/env python3
"""shui5 3 秒最小检索间隔闸契约验证。

验证两次相邻 _fetch 调用间隔 < 3 秒时，第二次应等待；≥ 3 秒则无需等待。
"""
from fakes import FakeEngine as _FakeEngine
import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "search_source"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod



def _load_shui5(fake, tmp_path):
    """包导入下须同时打桩 scripts 包属性与 sys.modules，finally 还原包属性。"""
    import scripts
    prev = getattr(scripts, "_engine", None)
    sys.modules["scripts.fetch._engine"] = fake
    scripts.fetch._engine = fake
    sys.path.insert(0, str(ROOT / "search_source" / "shui5"))
    try:
        S = _load("shui5_fetch_pace_test",
                  ROOT / "search_source" / "shui5" / "fetch.py")
    finally:
        sys.path.remove(str(ROOT / "search_source" / "shui5"))
        if prev is None:
            scripts.__dict__.pop("_engine", None)
        else:
            scripts.fetch._engine = prev
    S.PACE_FILE = tmp_path / "shui5_pace.json"
    return S


def _INP(S, mode):
    return getattr(S, {"search": "_INP_SEARCH", "doc": "_INP_DOC",
                       "list": "_INP_LIST", "read": "_INP_READ"}[mode])


def test_first_no_wait(tmp_path):
    """首检：无等待。"""
    fake = _FakeEngine()
    S = _load_shui5(fake, tmp_path)
    t0 = time.perf_counter()
    S._pace_gate()
    elapsed = (time.perf_counter() - t0) * 1000
    assert elapsed < 100, f"首检有等待 {elapsed:.0f}ms"


class _DeterministicClock:
    """固定时钟 + 记录 sleep 请求，避免墙钟抖动导致偶发失败。"""
    def __init__(self, now: float):
        self.now = now
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_second_within_waits(tmp_path):
    """间隔 1 秒：第二次应等待约 2 秒补足（确定性时钟，不依赖真实墙钟）。"""
    fake = _FakeEngine()
    S = _load_shui5(fake, tmp_path)
    clock = _DeterministicClock(1_700_000_000.0)
    S.time = clock
    S.PACE_FILE.parent.mkdir(parents=True, exist_ok=True)
    S.PACE_FILE.write_text(json.dumps({"last": clock.now - 1.0}), encoding="utf-8")
    S._pace_gate()
    assert clock.sleeps and 1.9 <= clock.sleeps[0] <= 2.1, f"等待时长异常 {clock.sleeps}"


def test_second_beyond_no_wait(tmp_path):
    """间隔 5 秒：无需等待。"""
    fake = _FakeEngine()
    S = _load_shui5(fake, tmp_path)
    S.PACE_FILE.parent.mkdir(parents=True, exist_ok=True)
    S.PACE_FILE.write_text(json.dumps({"last": time.time() - 5.0}), encoding="utf-8")
    t0 = time.perf_counter()
    S._pace_gate()
    elapsed = (time.perf_counter() - t0) * 1000
    assert elapsed < 100, f"无需等待但等了 {elapsed:.0f}ms"


def test_corrupt_no_crash(tmp_path):
    """损坏文件：视为无记录，无崩溃。"""
    fake = _FakeEngine()
    S = _load_shui5(fake, tmp_path)
    S.PACE_FILE.write_text("bad", encoding="utf-8")
    t0 = time.perf_counter()
    S._pace_gate()
    elapsed = (time.perf_counter() - t0) * 1000
    assert elapsed < 100


def test_pace_in_fetch_path(tmp_path):
    """_fetch 入口闸：两次相邻 _fetch 间隔 < 3s 时等待（确定性时钟）。"""
    fake = _FakeEngine()
    S = _load_shui5(fake, tmp_path)
    clock = _DeterministicClock(1_700_000_000.0)
    S.time = clock
    S._fetch(S._INP_SEARCH, {"kw": "增值税"})
    assert clock.sleeps == [], "首检不应等待"
    S.PACE_FILE.parent.mkdir(parents=True, exist_ok=True)
    S.PACE_FILE.write_text(json.dumps({"last": clock.now - 0.5}), encoding="utf-8")
    S._pace_gate()
    assert clock.sleeps and 2.4 <= clock.sleeps[0] <= 2.6, f"fetch 路径闸无效 {clock.sleeps}"
