#!/usr/bin/env python3
"""信封收敛：wechat 与 chinatax 工具子域均产出统一信封。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "search_source"))
sys.path.insert(0, str(ROOT / "search_source" / "chinatax"))
sys.path.insert(0, str(ROOT))

import _qcommon as Q
from scripts.core import _common as C


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_qcommon_emit_produces_unified_envelope(tmp_path):
    """_qcommon.emit 落盘统一信封：schema/fetched_at/provenance/status/source。"""
    out = tmp_path / "r.json"
    code = Q.emit({"resultText": "查询结果", "inputs": ["增值税"]},
                  "q12366", "query", str(out))
    import json
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["schema_version"] == C.SCHEMA_VERSION
    assert d["source"] == "q12366"
    assert d["mode"] == "query"
    assert d["fetched_at"]
    assert "provenance" in d
    assert d["status"] in C.STATUS_EXIT
    assert code == C.STATUS_EXIT[d["status"]]


def test_q_sources_use_emit():
    """四个工具子域脚本均改用 emit 收尾（静态收敛核验）。"""
    for name in ("q12366", "qetax", "qinvoice", "qrefund"):
        src = (ROOT / "search_source" / "chinatax" / f"{name}.py").read_text(encoding="utf-8")
        assert "qd.emit(" in src, f"{name} 未走统一 emit"


def test_wechat_uses_finalize():
    """wechat 改用 finalize 收尾。"""
    src = (ROOT / "search_source" / "wechat" / "fetch.py").read_text(encoding="utf-8")
    assert "finalize(" in src and "from scripts.core._common import" in src
