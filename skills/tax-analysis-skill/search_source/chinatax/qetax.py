#!/usr/bin/env python3
"""电子税务局公众查询（etax.chinatax.gov.cn 子域，chinatax 站群）。

公众查询入口需登录态。命中登录态记 needs_human
（见 SKILL.md 客观边界），仅取页面结构与登录入口提示。
  open   导航到服务页 → 返回渲染后页面结构 + 登录态提示
前置：scripts/shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _qcommon as qd  # noqa: E402

SERVICE = "qetax"
URL = "https://etax.chinatax.gov.cn/"


def main():
    ap = argparse.ArgumentParser(description="电子税务局公众查询取数（etax.chinatax.gov.cn）")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)
    o = sub.add_parser("open")
    o.add_argument("url", nargs="?", default=URL)
    ns = ap.parse_args()
    data = qd.open_driver(ns.url, SERVICE)
    data["diagnosis"] = "电子税务局公众查询需登录态；命中登录记 needs_human（见 SKILL.md 客观边界）"
    code = qd.emit(data, SERVICE, ns.mode, out=ns.out,
                   summary_keys=("service", "title", "url", "inputs", "diagnosis"))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
