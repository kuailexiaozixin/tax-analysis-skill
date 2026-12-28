#!/usr/bin/env python3
"""测试集隔离金丝雀：跨测试污染必须被 conftest 夹具自动还原。

历史上 test_shui5_pace_gate / test_multi_source_nav 以「sys.modules['_engine']=fake」
裸赋值且从不还原，跨文件顺序导致同一套件连跑结果漂移（偶发全失败）——
"全绿但不可信"的典型根因。conftest 的 autouse 夹具 _restore_interpreter_state
在每测试前后快照/还原 sys.modules 与 sys.path；本文件是金丝雀：
A 测试制造污染、B 测试验证已还原，任一环节破洞即红。
"""
import importlib
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))


def _pollute_like_production_loader():
    """复现会污染 _engine 的生产加载路径（裸赋值 fake 不还原，靠夹具清理）。

    自包含于 meta 层：不复用 runtime 层测试模块（分层后的跨层耦合即本次修正对象），
    直接复现与其同构的「sys.modules['scripts.fetch._engine']=fake + 加载源 fetch 模块」污染模式。"""
    from fakes import FakeEngine
    import importlib.util

    probe = ROOT / "tests" / ".pytest_tmp" / "isolation_probe"
    fake = FakeEngine()
    sys.modules["scripts.fetch._engine"] = fake  # 裸赋值、不还原；autouse 夹具负责清理

    spec = importlib.util.spec_from_file_location(
        "shui5_fetch_isolation_probe", ROOT / "search_source" / "shui5" / "fetch.py")
    S = importlib.util.module_from_spec(spec)
    sys.modules["shui5_fetch_isolation_probe"] = S
    sys.path.insert(0, str(ROOT / "search_source" / "shui5"))
    try:
        spec.loader.exec_module(S)
    finally:
        sys.path.remove(str(ROOT / "search_source" / "shui5"))
    S.PACE_FILE = probe / "shui5_pace.json"


def test_fixture_restores_engine_after_pollution(tmp_path):
    """A：本测试体内制造污染；测试结束夹具必须把 _engine 还原为真实模块。"""
    _pollute_like_production_loader()


def test_engine_is_real_module_after_polluting_test(tmp_path):
    """B：紧随污染测试之后，scripts.fetch._engine 必须是真实模块而非 FakeEngine（顺序敏感，A 先 B 后）。"""
    eng = sys.modules.get("scripts.fetch._engine")
    if eng is None:
        eng = importlib.import_module("scripts.fetch._engine")
    assert isinstance(eng, types.ModuleType), (
        f"sys.modules['scripts.fetch._engine'] 被污染为 {type(eng).__name__} 且未还原，隔离夹具失效")
    assert getattr(eng, "__file__", "").endswith("_engine.py")


def test_fixture_exists_in_conftest():
    """夹具本身是契约的一部分：conftest 必须声明 _restore_interpreter_state。"""
    import conftest
    assert hasattr(conftest, "_restore_interpreter_state"), "conftest 缺少解释器态还原夹具"
