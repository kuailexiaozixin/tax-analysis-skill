#!/usr/bin/env python3
"""公共底座兼容转发层：按关注点拆分，对外签名与符号身份保持不变。

拆分后的单点权威：
  - ``envelope.py``：统一结果信封（finalize/fail）、退出码（STATUS_EXIT）、状态含义与异常；
  - ``normalize.py``：日期、时效、文号归一与页内 JS 公共归一函数（COMMON_JS）；
  - ``config.py``：运行配置（Config）、源注册表（SOURCES/SourceSpec）与壳端口选择；
  - ``cli.py``：CLI 公共装配（--out 参数与 sys.path 引导）；
  - ``ranking.py``：源内相关性排序单一权威（rank_rows / apply_rank_and_limit）。

统一结果信封（finalize 产出）字段：
  schema_version / ok / status / source / authority_tier / mode / capability / query /
  fetched_at / ms / returned / site_total / capped / warnings / errors / provenance / rows。
- returned = len(rows)；read/单篇正文类输出 returned:1。
- warnings/errors 元素为 {code, message}；errors 另含 retryable 布尔。
- 行级 status 统一为五值 canonical（见 CANONICAL_STATUSES）；站点原始标注保留在 status_raw，
  未标注一律 unknown，不默认为有效。
- 空结果须上游明确确认为空才 empty_confirmed（退出码 0），否则 upstream_bug（退出码 3），
  杜绝「0 条 exit 0 静默」。

各源 README 与 SKILL.md 对「输出信封、状态、退出码」的说明一律指向本模块，不另立一份。
"""
from __future__ import annotations

import sys
from pathlib import Path

# 兼容转发层：包导入 scripts.core.cli/config/envelope/normalize 须由项目根解析，
# 故注入项目根（scripts/ 的上一级），而非 scripts/ 目录本身（双份模块成因）。
_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scripts.core.cli import * # noqa: E402,F401,F403
from scripts.core.config import * # noqa: E402,F401,F403
from scripts.core.envelope import * # noqa: E402,F401,F403
from scripts.core.normalize import * # noqa: E402,F401,F403
from scripts.core.ranking import * # noqa: E402,F401,F403
from scripts.core.envelope import _RUNTIME_ERRORS # noqa: E402,F401
from scripts.core.normalize import _CANON_RULES # noqa: E402,F401
