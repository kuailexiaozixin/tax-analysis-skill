#!/usr/bin/env python3
"""一键自举：自动选定可用的 pywebview CDP 壳端口，失效旧壳静默避让，用户零命令行操作。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts import shell  # noqa: E402
from scripts.core._common import pick_shell_port  # noqa: E402


def ensure_shell_port(preferred: int | None = None, span: int = 12) -> tuple[int, bool]:
    """返回 (CDP 端口, 是否复用已有可用壳)；端口策略由 scripts.core._common 统一提供。"""
    return pick_shell_port(preferred, span,
                           reusable=shell._reusable_shell, in_use=shell._port_in_use)
