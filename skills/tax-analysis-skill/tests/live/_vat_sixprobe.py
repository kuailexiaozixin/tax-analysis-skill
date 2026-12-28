#!/usr/bin/env python3
"""取证：六源聚合搜「增值税」，转储每行排序相关字段（source/层级/时效/站点分/相关度档位）。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.aggregate import aggregator # noqa: E402

res = aggregator.fetch_all("增值税", timeout=150)
print("ok:", res["ok_sources"])
print("failed:", res["failed_sources"])
print("total:", res["total"])
print()
for i, r in enumerate(res["rows"][:16], 1):
    src = r.get("source") or ""
    tier = r.get("authority_tier") or ""
    ll = aggregator._law_level(r)
    terms = ["增值税"]
    t2 = all(t in str(r.get("title") or "") for t in terms)
    t1 = False
    if not t2:
        for k in ("doc_num", "doc_no", "label", "category", "column", "snippet", "tax_type", "tax_types"):
            v = r.get(k)
            blob = " ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v or "")
            if all(t in blob for t in terms):
                t1 = True
                break
    print("%2d | %-8s %s lvl=%d st=%-6s site=%-8s title_hit=%s other_hit=%s"
          % (i, src, tier, ll, str(r.get("status"))[:6], str(r.get("score"))[:8], t2, t1))
    print("     " + str(r.get("title", ""))[:46])
