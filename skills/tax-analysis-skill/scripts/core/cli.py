"""CLI 公共装配：统一 sys.path 引导与 --out 参数契约。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

__all__ = ["add_out_argument", "init_cli"]


def add_out_argument(parser, subparser=None) -> None:
    """统一 --out 参数契约：子命令前后均可写，消除各源位置差异；幂等。"""
    for p in (parser, subparser):
        if p is not None and "--out" not in p._option_string_actions:
            p.add_argument("--out", default=argparse.SUPPRESS,
                           help="结果落盘 JSON 路径（也可写在子命令前）")

def init_cli(ap=None, sub=None):
    """CLI 公共装配：统一 sys.path 引导与 --out 参数（顶层与各子命令）。"""
    source_dir = str(Path(__file__).resolve().parents[2] / "search_source")
    if source_dir not in sys.path:
        sys.path.insert(0, source_dir)
    if ap is not None:
        add_out_argument(ap)
    if sub is not None:
        for sp in sub.choices.values():
            add_out_argument(sp)

