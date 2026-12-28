#!/usr/bin/env python3
"""门禁路径、隔离端口、通过数下限与报告输出。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from scripts.core.config import Config

ROOT = Path(__file__).resolve().parents[2]

PY = sys.executable
ACC = ROOT / "tests" / "browser"
VERIFY_PORT = Config.verify_web_port()
CDP_PORT = Config.verify_cdp_port()
BASE = f"http://127.0.0.1:{VERIFY_PORT}"
PYTEST_TMP = ROOT / "tests" / ".pytest_tmp"
MIN_PASSED = int(os.environ.get("TAX_GATE_MIN_PASSED", "120"))  # 防止全 skip 仍显示绿色


def _report(name: str, ok: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" :: {detail}" if detail else ""), flush=True)
    return ok
