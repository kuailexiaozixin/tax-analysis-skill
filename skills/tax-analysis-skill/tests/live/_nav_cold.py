#!/usr/bin/env python3
"""冷态实测脚手架（无 warmup，直接跑 commit 完整 _fetch 路径）"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "search_source"))

import importlib.util
spec = importlib.util.spec_from_file_location(
    "S", ROOT / "search_source" / "shui5" / "fetch.py")
S = importlib.util.module_from_spec(spec)
sys.modules["S"] = S
spec.loader.exec_module(S)

from scripts.fetch import _engine as eng

cfg = {"fields": S.SEARCH_FIELDS, "endpoint": S.SEARCH_ENDPOINT,
       "artRe": S.ARTICLE_RE, "site": S.SITE, "sel": S.BODY_SELECTORS,
       "status": S.STATUS_MARK, "tipMax": 300, "maxCont": S.MAX_CONT,
       "wafMarks": list(S.WAF_MARKS), "rateMark": S.RATE_LIMIT_MARK,
       "maxLen": 12000, "kw": "增值税", "n": 10, "page": 0, "pages": 1}

t0 = time.perf_counter()
data = S._fetch(S._INP_SEARCH, cfg, nav_wait="commit")
total = round((time.perf_counter() - t0) * 1000)
rows = len(data.get("rows") or [])
status = data.get("status")
cool = data.get("_cool")
print(f"cold commit 总耗时 {total}ms  行数 {rows}  status={status}  _cool={cool}")
