#!/usr/bin/env python3
"""「我要查」模块化边界契约（TDD：先红后绿）。

关注点分离：规格表（spec）不含解析/I/O；解析层（parse）为纯函数不碰网络；
编排层（wantcheck）负责 HTTP 取数、信封组装与服务分发。
"""
from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHINATAX = ROOT / "search_source" / "chinatax"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(CHINATAX))


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_wantcheck_layers_separate_spec_parse_and_io():
    spec = _load("wc_spec", CHINATAX / "wantcheck_spec.py")
    parse = _load("wc_parse", CHINATAX / "wantcheck_parse.py")
    io = _load("wc_io", CHINATAX / "wantcheck.py")
    assert len(spec.SERVICES) == 8
    assert spec.service_list()[0]["source"] == "chinatax"
    assert callable(parse.parse_cit_pdf) and callable(parse.parse_index)
    assert callable(io.fetch_service) and callable(io.fetch_index)


def test_parse_layer_has_no_network_imports():
    tree = ast.parse((CHINATAX / "wantcheck_parse.py").read_text(encoding="utf-8"))
    imported = {n.module.split(".")[0] for n in ast.walk(tree)
                if isinstance(n, ast.ImportFrom) and n.module} | {
                a.name.split(".")[0] for n in ast.walk(tree)
                if isinstance(n, ast.Import) for a in n.names}
    assert "requests" not in imported and "wantcheck" not in imported


def test_spec_layer_declares_no_io_imports():
    tree = ast.parse((CHINATAX / "wantcheck_spec.py").read_text(encoding="utf-8"))
    imported = {n.module.split(".")[0] for n in ast.walk(tree)
                if isinstance(n, ast.ImportFrom) and n.module} | {
                a.name.split(".")[0] for n in ast.walk(tree)
                if isinstance(n, ast.Import) for a in n.names}
    assert not (imported & {"requests", "pypdf", "wantcheck", "wantcheck_parse"})
