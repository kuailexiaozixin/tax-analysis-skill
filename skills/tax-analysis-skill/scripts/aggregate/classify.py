#!/usr/bin/env python3
"""取数/结果层辅助归一：兼容导出与 --resolve CLI。

问题性质判定已改为按 references/阶段一-判定问题性质与明确检索词.md 作语义分析，
本脚本不承担判定入口；税种别名表与母法映射的唯一权威已下沉至
scripts/core/tax_types.py（供 fetch 层母法保底与 aggregate/web 层共用），
本模块保留兼容导出与 --resolve 子命令供复核。时效词汇归一统一见 _common.py::canonical_status。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.core.tax_types import TAX_TYPES, resolve_tax_type  # noqa: E402,F401


def main() -> None:
    ap = argparse.ArgumentParser(description="税种别名归一辅助（--resolve 输出 JSON）")
    ap.add_argument("--resolve", required=True, metavar="QUERY",
                    help="仅做税种别名归一：输出 resolve_tax_type(QUERY) 的 JSON，未命中为 null")
    ns = ap.parse_args()
    print(json.dumps(resolve_tax_type(ns.resolve), ensure_ascii=False))


if __name__ == "__main__":
    main()
