#!/usr/bin/env python3
"""12366 纳税服务平台咨询（12366.chinatax.gov.cn 子域，chinatax 站群）。

确定性规则：入口/字段选择器/默认值全部固化，不临场判断。问答结果非确定性，
输出附「需人工核对」提示（本管线不代判断，只如实返回页面信息）。
  query  填咨询内容 → 提交 → 提取结果（默认值 增值税）
  open   导航到服务页 → 返回渲染后页面结构
前置：scripts/shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _qcommon as qd  # noqa: E402

SERVICE = "q12366"
URL = "https://12366.chinatax.gov.cn/"
FIELDS = ['input[placeholder="请输入要咨询的内容"]']
FIELD_NAMES = ["question"]
DEFAULTS = ["增值税"]
SUBMIT = ""  # 回车提交
PRE_WAIT, WAIT = 3000, 4500
ANCHOR, STOP = "", ""


def main():
    ap = argparse.ArgumentParser(description="12366 咨询取数（12366.chinatax.gov.cn）")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)
    q = sub.add_parser("query")
    q.add_argument("--question", help="咨询内容（默认 %s）" % DEFAULTS[0])
    q.add_argument("--wait", type=int, default=None)
    o = sub.add_parser("open"); o.add_argument("url", nargs="?", default=URL)
    ns = ap.parse_args()

    if ns.mode == "query":
        data = qd.query_driver({"url": URL, "service": SERVICE, "fields": FIELDS,
                                "fieldNames": FIELD_NAMES, "values": [ns.question or DEFAULTS[0]],
                                "submit": SUBMIT, "preWait": PRE_WAIT,
                                "wait": ns.wait or WAIT, "anchor": ANCHOR, "stop": STOP})
        data["note"] = "12366 问答非确定性结果，需人工核对后使用"
    else:
        data = qd.open_driver(ns.url, SERVICE, wait_ms=4000)  # 12366 首页为 SPA，加长等待再提取
    if data.get("resultText"):
        data["resultText"] = data["resultText"][:160]
    code = qd.emit(data, SERVICE, ns.mode, out=ns.out,
                   summary_keys=("service", "title", "url", "filled", "note", "inputs", "diagnosis"))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
