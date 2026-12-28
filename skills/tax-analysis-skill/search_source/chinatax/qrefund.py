#!/usr/bin/env python3
"""出口退税率查询（hd.chinatax.gov.cn 子域，chinatax 站群）。

确定性规则：入口/字段选择器/默认值/提交按钮/结果锚点全部固化，不临场判断。
  query  按固化配置填表 → 提交 → 按锚点提取结果表（默认查 野马 0101210010：征税 9%/退税率 0%）
  open   导航到服务页 → 返回渲染后页面结构
前置：scripts/shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _qcommon as qd  # noqa: E402

SERVICE = "qrefund"
URL = "https://hd.chinatax.gov.cn/nszx2023/cktslcx2023.html"
FIELDS = [".layui-input.shadow.code", ".layui-input.shadow.name"]
FIELD_NAMES = ["code", "name"]
DEFAULTS = ["0101210010", "野马"]  # 站点示例：改良种用濒危野马
SUBMIT = ".layui-btn-submit"
PRE_WAIT, WAIT = 3000, 3500
ANCHOR, STOP = "查询结果", "注："


def main():
    ap = argparse.ArgumentParser(description="出口退税率查询取数（hd.chinatax.gov.cn）")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)
    q = sub.add_parser("query")
    q.add_argument("--code", help="商品代码（默认 %s）" % DEFAULTS[0])
    q.add_argument("--name", help="商品名称（默认 %s）" % DEFAULTS[1])
    q.add_argument("--wait", type=int, default=None)
    o = sub.add_parser("open"); o.add_argument("url", nargs="?", default=URL)
    ns = ap.parse_args()

    if ns.mode == "query":
        values = [ns.code or DEFAULTS[0], ns.name or DEFAULTS[1]]
        data = qd.query_driver({"url": URL, "service": SERVICE, "fields": FIELDS,
                                "fieldNames": FIELD_NAMES, "values": values,
                                "submit": SUBMIT, "preWait": PRE_WAIT,
                                "wait": ns.wait or WAIT, "anchor": ANCHOR, "stop": STOP})
    else:
        data = qd.open_driver(ns.url, SERVICE)
    if data.get("resultText"):
        data["resultText"] = data["resultText"][:160]
    code = qd.emit(data, SERVICE, ns.mode, out=ns.out,
                   summary_keys=("service", "title", "url", "filled", "diagnosis"))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
