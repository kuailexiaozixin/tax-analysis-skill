#!/usr/bin/env python3
"""各源 CLI 契约：子命令与帮助文本可执行。"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.core._common import SOURCES as _SOURCE_REGISTRY # noqa: E402

PY = sys.executable
SOURCES = [k for k, v in _SOURCE_REGISTRY.items() if v.default_aggregate]


def test_each_fetch_has_help():
    for s in SOURCES:
        p = ROOT / "search_source" / s / "fetch.py"
        assert p.exists(), f"{s} 缺 fetch.py"
        r = subprocess.run([PY, str(p), "--help"], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, f"{s} --help 失败: {r.stderr[:100]}"
        assert "search" in r.stdout, f"{s} 缺 search 子命令"


def test_tax_types_cli_real_queries():
    """真实问法经 classify.py --resolve 归一到标准税种（原 tax_types CLI 契约并入）。"""
    p = ROOT / "scripts" / "aggregate" / "classify.py"
    cases = [
        ("小微企业有什么税收优惠", "企业所得税"),
        ("发票丢失怎么处理", "税收征管"),
        ("留抵退税怎么办理", "增值税"),
        ("专项附加扣除怎么报", "个人所得税"),
    ]
    for query, expected in cases:
        r = subprocess.run([PY, str(p), "--resolve", query], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, f"classify --resolve 失败: {query} {r.stderr[:120]}"
        d = json.loads(r.stdout.strip())
        assert d and d["type"] == expected, f"{query} -> {d}, 期望 {expected}"


def test_web_bridge_lists_sources():
    p = ROOT / "scripts" / "fetch" / "web_bridge.py"
    r = subprocess.run([PY, str(p)], capture_output=True, text=True, timeout=30)
    assert r.returncode != 0 or "sources:" in r.stdout
    for s in SOURCES:
        assert s in r.stdout, f"web_bridge 未登记 {s}"


def test_init_cli_does_not_enable_flat_base_imports(monkeypatch):
    from argparse import ArgumentParser

    from scripts.core.cli import init_cli

    monkeypatch.setattr(sys, "path", [str(ROOT)])
    parser = ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("search")
    init_cli()
    init_cli(parser, sub)
    init_cli(parser, sub)
    assert str(ROOT / "scripts") not in sys.path
    assert parser.parse_args(["--out", "one.json", "search"]).out == "one.json"
    assert parser.parse_args(["search", "--out", "two.json"]).out == "two.json"
