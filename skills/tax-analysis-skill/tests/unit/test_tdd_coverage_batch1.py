#!/usr/bin/env python3
"""TDD 全覆盖补测批次一：门禁编排、依赖安装、chinatax q* 子域工具。

测试行为（不测 mock 自身）：真实执行 CLI 参数分发与驱动逻辑，
仅在系统边界（CDP 引擎、pip 子进程、门禁层函数）注入可控替身。
"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gate = _load("tdd_gate", "scripts/gate.py")
inst = _load("tdd_install_dependencies", "scripts/install_dependencies.py")
qcommon = _load("tdd_qcommon", "search_source/chinatax/_qcommon.py")
# 先登记再加载 q*.py，保证 `import _qcommon as qd` 绑定到同一模块对象
sys.modules["_qcommon"] = qcommon
q12366 = _load("tdd_q12366", "search_source/chinatax/q12366.py")
qetax = _load("tdd_qetax", "search_source/chinatax/qetax.py")
qinvoice = _load("tdd_qinvoice", "search_source/chinatax/qinvoice.py")
qrefund = _load("tdd_qrefund", "search_source/chinatax/qrefund.py")


# ---- scripts/gate.py -------------------------------------------------------
def test_gate_offline_runs_only_l0_l1(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(gate, "layer_static", lambda: calls.append("static") or True)
    monkeypatch.setattr(gate, "layer_pytest", lambda: calls.append("pytest") or True)
    monkeypatch.setattr(gate, "layer_close", lambda: calls.append("close") or True)
    monkeypatch.setattr(gate, "ensure_runtime", lambda: calls.append("ensure") or True)
    monkeypatch.setattr(gate, "layer_live", lambda: calls.append("live") or True)
    monkeypatch.setattr(gate, "layer_browser", lambda: calls.append("browser") or True)
    monkeypatch.setattr(gate, "cleanup_runtime", lambda: calls.append("cleanup") or True)
    monkeypatch.setattr(sys, "argv", ["gate.py", "--offline"])
    assert gate.main() == 0
    assert calls == ["static", "pytest"]
    assert "GATE PASS (2/2 层)" in capsys.readouterr().out


def test_gate_live_runs_l2_to_l5_and_cleanup(monkeypatch):
    calls = []
    monkeypatch.setattr(gate, "layer_static", lambda: calls.append("static") or True)
    monkeypatch.setattr(gate, "layer_pytest", lambda: calls.append("pytest") or True)
    monkeypatch.setattr(gate, "layer_close", lambda: calls.append("close") or True)
    monkeypatch.setattr(gate, "ensure_runtime", lambda: calls.append("ensure") or True)
    monkeypatch.setattr(gate, "layer_live", lambda: calls.append("live") or True)
    monkeypatch.setattr(gate, "layer_browser", lambda: calls.append("browser") or True)
    monkeypatch.setattr(gate, "cleanup_runtime", lambda: calls.append("cleanup") or True)
    monkeypatch.setattr(sys, "argv", ["gate.py", "--live"])
    assert gate.main() == 0
    assert calls == ["close", "ensure", "live", "browser", "cleanup"]


def test_gate_live_without_runtime_marks_fail(monkeypatch):
    calls = []
    monkeypatch.setattr(gate, "layer_close", lambda: calls.append("close") or True)
    monkeypatch.setattr(gate, "ensure_runtime", lambda: calls.append("ensure") or False)
    monkeypatch.setattr(gate, "layer_live", lambda: calls.append("live") or True)
    monkeypatch.setattr(gate, "cleanup_runtime", lambda: calls.append("cleanup") or True)
    monkeypatch.setattr(sys, "argv", ["gate.py", "--live"])
    assert gate.main() == 1
    assert calls == ["close", "ensure", "cleanup"]


def test_gate_default_runs_all_layers(monkeypatch):
    calls = []
    for attr in ("layer_static", "layer_pytest", "layer_close", "layer_live",
                 "layer_browser", "cleanup_runtime"):
        monkeypatch.setattr(gate, attr, (lambda n: lambda: calls.append(n) or True)(attr))
    monkeypatch.setattr(gate, "ensure_runtime", lambda: True)
    monkeypatch.setattr(sys, "argv", ["gate.py"])
    assert gate.main() == 0
    assert calls == ["layer_static", "layer_pytest", "layer_close", "layer_live",
                     "layer_browser", "cleanup_runtime"]


# ---- scripts/install_dependencies.py ---------------------------------------
def test_install_dependencies_ensure_existing(monkeypatch, capsys):
    assert inst.ensure("json", "json") is True
    assert "[ok] json 已安装" in capsys.readouterr().out


def test_install_dependencies_ensure_playwright_skip_browser(monkeypatch, capsys):
    seen = {}
    real_import = __import__

    def fake_import(name, *a, **kw):
        if name == "playwright":
            raise ImportError("missing")
        return real_import(name, *a, **kw)

    class Run:
        returncode = 0
        stderr = ""

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        seen["env"] = kw["env"]
        return Run()

    monkeypatch.setattr("builtins.__import__", fake_import)
    monkeypatch.setattr(inst.subprocess, "run", fake_run)
    assert inst.ensure("playwright", "playwright") is True
    assert seen["env"]["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] == "1"
    assert "-m pip install playwright" in seen["cmd"]
    assert "[ok] playwright 安装完成" in capsys.readouterr().out


def test_install_dependencies_ensure_failure(monkeypatch, capsys):
    real_import = __import__

    def fake_import(name, *a, **kw):
        if name == "nonexistent_pkg_xyz":
            raise ImportError("missing")
        return real_import(name, *a, **kw)

    class Run:
        returncode = 1
        stderr = "No matching distribution"

    monkeypatch.setattr("builtins.__import__", fake_import)
    monkeypatch.setattr(inst.subprocess, "run", lambda *a, **kw: Run())
    assert inst.ensure("nonexistent_pkg_xyz", "nonexistent-pkg-xyz") is False
    assert "[fail]" in capsys.readouterr().out


def test_install_dependencies_declared_and_main(monkeypatch, capsys, tmp_path):
    manifest = tmp_path / "requirements.txt"
    manifest.write_text("# comment\nfastapi>=0.100\nuvicorn==0.30.0\n; --extra-index-url ignored\n",
                        encoding="utf-8")
    assert inst._declared_deps(manifest) == ["fastapi>=0.100", "uvicorn==0.30.0"]
    seen = []
    monkeypatch.setattr(inst, "_declared_deps", lambda: ["requests>=2.0", "playwright"])
    monkeypatch.setattr(inst, "ensure", lambda mod, name: seen.append((mod, name)) or True)
    inst.main()
    assert seen == [("requests", "requests>=2.0"), ("playwright", "playwright")]
    assert "开壳取数链路" in capsys.readouterr().out
    monkeypatch.setattr(inst, "ensure", lambda mod, name: False)
    with pytest.raises(SystemExit, match="依赖安装失败"):
        inst.main()


def test_install_dependencies_ignores_marker_only_lines(tmp_path):
    manifest = tmp_path / "requirements.txt"
    manifest.write_text("fastapi>=0.100\n; standalone marker comment\n-x option\n", encoding="utf-8")
    assert inst._declared_deps(manifest) == ["fastapi>=0.100"]


# ---- search_source/chinatax/_qcommon.py -----------------------------------
def _fake_engine(monkeypatch, *, filled=True, result=None):
    calls = []

    def navigate(url, wait_ms=0):
        calls.append(("navigate", url, wait_ms))

    def fill(sel, val):
        calls.append(("fill", sel, val))
        return filled

    def click(sel):
        calls.append(("click", sel))

    def press(key):
        calls.append(("press", key))

    def wait(ms):
        calls.append(("wait", ms))

    def evaluate(js, arg=None):
        calls.append(("evaluate", arg))
        return result if result is not None else {"title": "t", "url": "u", "tables": [], "resultText": ""}

    for name, fn in (("navigate", navigate), ("fill", fill), ("click", click),
                     ("press", press), ("wait", wait), ("evaluate", evaluate)):
        monkeypatch.setattr(qcommon.eng, name, fn)
    return calls


def test_qcommon_query_driver_submit_and_silent_zero(monkeypatch):
    calls = _fake_engine(monkeypatch)
    out = qcommon.query_driver({"url": "https://x", "service": "qrefund",
                                "fields": [".a", ".b"], "fieldNames": ["code", "name"],
                                "values": ["0101", "野马"], "submit": ".go",
                                "anchor": "查询结果", "wait": 100})
    assert out["mode"] == "query" and out["service"] == "qrefund"
    assert out["filled"] == ["code", "name"]
    assert "未捕获结果块" in out["diagnosis"]
    assert ("click", ".go") in calls
    assert ("fill", ".b", "野马") in calls


def test_qcommon_query_driver_enter_and_open_only(monkeypatch):
    _fake_engine(monkeypatch, filled=False,
                 result={"title": "t", "url": "u", "tables": [], "resultText": "内容"})
    out = qcommon.query_driver({"url": "https://x", "service": "qinvoice",
                                "fields": [".a"], "values": [""], "openOnly": True})
    assert out["filled"] == []
    assert "仅作结构提取" in out["diagnosis"]


def test_qcommon_open_driver_and_emit(monkeypatch, tmp_path):
    _fake_engine(monkeypatch, result={"title": "t", "url": "u", "inputs": []})
    out = qcommon.open_driver("https://x", "qetax", 2000)
    assert out["mode"] == "open" and out["service"] == "qetax"
    target = tmp_path / "q.json"
    code = qcommon.emit(out, "qetax", "open", out=str(target), summary_keys=("service",))
    assert code == 0 and json.loads(target.read_text(encoding="utf-8"))["source"] == "qetax"


# ---- q*.py CLI wrappers ----------------------------------------------------
def test_q12366_query_and_open(monkeypatch, tmp_path):
    seen = {}

    def query_driver(cfg):
        seen["cfg"] = cfg
        return {"resultText": "答" * 300, "status": "ok"}

    def open_driver(url, service, wait_ms=0):
        seen["open"] = (url, service, wait_ms)
        return {"status": "ok"}

    monkeypatch.setattr(qcommon, "query_driver", query_driver)
    monkeypatch.setattr(qcommon, "open_driver", open_driver)
    monkeypatch.setattr(qcommon, "emit", lambda *a, **kw: 0)
    out = tmp_path / "out.json"
    monkeypatch.setattr(sys, "argv", ["q12366.py", "--out", str(out), "query", "--question", "留抵退税"])
    with pytest.raises(SystemExit) as exc:
        q12366.main()
    assert exc.value.code == 0
    assert seen["cfg"]["values"] == ["留抵退税"] and len(seen["cfg"]) >= 6
    monkeypatch.setattr(sys, "argv", ["q12366.py", "open"])
    with pytest.raises(SystemExit) as exc:
        q12366.main()
    assert exc.value.code == 0 and seen["open"][2] == 4000


def test_qetax_open_diagnosis(monkeypatch):
    seen = {}
    monkeypatch.setattr(qcommon, "open_driver",
                        lambda url, service: seen.update(url=url, service=service) or {"status": "ok"})
    monkeypatch.setattr(qcommon, "emit", lambda data, *a, **kw: (
        seen.update(diagnosis=data["diagnosis"]) or 0))
    monkeypatch.setattr(sys, "argv", ["qetax.py", "open"])
    with pytest.raises(SystemExit) as exc:
        qetax.main()
    assert exc.value.code == 0 and seen["service"] == "qetax"
    assert "needs_human" in seen["diagnosis"]


def test_qinvoice_open_frequency_policy(monkeypatch):
    seen = {}
    monkeypatch.setattr(qcommon, "open_driver",
                        lambda url, service, wait_ms=0: seen.update(wait_ms=wait_ms) or {"status": "ok"})
    monkeypatch.setattr(qcommon, "emit", lambda data, *a, **kw: (
        seen.update(diagnosis=data["diagnosis"]) or 0))
    monkeypatch.setattr(sys, "argv", ["qinvoice.py", "open"])
    with pytest.raises(SystemExit) as exc:
        qinvoice.main()
    assert exc.value.code == 0 and seen["wait_ms"] == 5000
    assert "每份发票每天最多查验 5 次" in seen["diagnosis"]


def test_qrefund_query_defaults_and_open(monkeypatch):
    seen = {}

    def fetch_export_refund(code="", name="", page=0, pages=1):
        seen["args"] = (code, name, page, pages)
        return {"status": "ok", "rows": [{"商品名称": name, "商品编码": code}]}

    def open_driver(url, service):
        seen["open"] = service
        return {"status": "ok"}

    monkeypatch.setattr(qrefund.wc, "fetch_export_refund", fetch_export_refund)
    monkeypatch.setattr(qcommon, "open_driver", open_driver)
    monkeypatch.setattr(qcommon, "emit", lambda *a, **kw: 0)
    monkeypatch.setattr(sys, "argv", ["qrefund.py", "query"])
    with pytest.raises(SystemExit) as exc:
        qrefund.main()
    assert exc.value.code == 0 and seen["args"] == ("0101210010", "野马", 0, 1)
    monkeypatch.setattr(sys, "argv", ["qrefund.py", "open"])
    with pytest.raises(SystemExit) as exc:
        qrefund.main()
    assert exc.value.code == 0 and seen["open"] == "qrefund"
