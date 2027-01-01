#!/usr/bin/env python3
"""出口退税率查询（hd.chinatax.gov.cn 子域，chinatax 站群）。

统一取数路线：HTTP 优先直读官方 /service/findChukou.do JSON 接口，
解析与分页逻辑集中在 wantcheck.py，本脚本只作 CLI 包装与 open 结构入口。
  query  按商品代码或商品名称查询（0 基分页，可跨页合并）
  open   导航到服务页 → 返回渲染后页面结构（CDP）
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _qcommon as qd  # noqa: E402
import wantcheck as wc  # noqa: E402
import wantcheck_spec as S  # noqa: E402

SERVICE = "qrefund"
URL = S.EXPORT_PAGE
DEFAULTS = ("0101210010", "野马")  # 站点示例：改良种用濒危野马


def main():
    ap = argparse.ArgumentParser(description="出口退税率查询取数（hd.chinatax.gov.cn）")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)
    q = sub.add_parser("query")
    q.add_argument("--code", help="商品代码（与 --name 至少填一项；默认示例 %s）" % DEFAULTS[0])
    q.add_argument("--name", help="商品名称（与 --code 至少填一项；默认示例 %s）" % DEFAULTS[1])
    q.add_argument("--page", type=int, default=0, help="起始页（0 基）")
    q.add_argument("--pages", type=int, default=1, help="抓取页数（默认 1）")
    o = sub.add_parser("open")
    o.add_argument("url", nargs="?", default=URL)
    ns = ap.parse_args()

    if ns.mode == "query":
        code, name = ns.code or "", ns.name or ""
        if not code and not name:
            code, name = DEFAULTS
        data = wc.fetch_export_refund(code=code, name=name, page=ns.page, pages=ns.pages)
        data["mode"] = "query"
        data["service"] = SERVICE
        code = qd.emit(data, SERVICE, ns.mode, out=ns.out,
                       summary_keys=("service", "title", "url", "site_total", "note"))
    else:
        data = qd.open_driver(ns.url, SERVICE)
        code = qd.emit(data, SERVICE, ns.mode, out=ns.out,
                       summary_keys=("service", "title", "url", "inputs"))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
