#!/usr/bin/env python3
"""发票查验平台（inv-veri.chinatax.gov.cn 子域，chinatax 站群）。

业务频控（站点写死，固化进本配置区）：每份发票每天最多查验 5 次，当日票当日可查，
可查最近 5 年内发票。查验需真实发票号码/开票日期，本管线只取结构与默认路径，
真实业务查验需补齐业务值；命中登录态/风控记 needs_human/blocked_antibot（见 SKILL.md 客观边界）。
  open   导航到查验页 → 返回渲染后页面结构（表单字段清单）
前置：scripts/shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _qcommon as qd  # noqa: E402

SERVICE = "qinvoice"
URL = "https://inv-veri.chinatax.gov.cn/"
FREQ_POLICY = "每份发票每天最多查验 5 次；当日票当日可查；可查最近 5 年内发票（站点业务频控，勿高频循环）"


def main():
    ap = argparse.ArgumentParser(description="发票查验取数（inv-veri.chinatax.gov.cn）")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)
    o = sub.add_parser("open")
    o.add_argument("url", nargs="?", default=URL)
    ns = ap.parse_args()
    data = qd.open_driver(ns.url, SERVICE, wait_ms=5000)  # 查验页表单渲染较晚，加长等待
    data["diagnosis"] = "发票查验需真实发票号码/开票日期；本管线仅作结构提取，业务频控：" + FREQ_POLICY
    code = qd.emit(data, SERVICE, ns.mode, out=ns.out,
                   summary_keys=("service", "title", "url", "inputs", "diagnosis"))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
