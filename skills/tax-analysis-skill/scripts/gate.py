#!/usr/bin/env python3
"""L0–L5 测试门禁 CLI 编排：各层实现见 scripts/quality/。

用法：
    python scripts/gate.py             # 全部门禁
    python scripts/gate.py --offline   # 仅 L0 静态契约 + L1 离线 pytest
    python scripts/gate.py --live      # 仅 L2–L5 真实链路、浏览器、关窗与回收
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.quality.browser import layer_browser, layer_close  # noqa: E402
from scripts.quality.runner import (  # noqa: E402
    cleanup_runtime, ensure_runtime, layer_live, layer_pytest, layer_static,
)


def main() -> int:
    ap = argparse.ArgumentParser(description="L0–L5 测试门禁")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="仅 L0+L1")
    mode.add_argument("--live", action="store_true", help="仅 L2–L5")
    ns = ap.parse_args()
    results = []
    if not ns.live:
        results += [layer_static(), layer_pytest()]
    if not ns.offline:
        try:
            results += [layer_close()]
            if ensure_runtime():
                results += [layer_live(), layer_browser()]
            else:
                results += [False]
        finally:
            results += [cleanup_runtime()]
    ok = all(results)
    print("=" * 60, flush=True)
    print("GATE " + ("PASS" if ok else "FAIL") + f" ({sum(results)}/{len(results)} 层)", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

