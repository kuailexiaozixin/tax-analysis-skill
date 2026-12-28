#!/usr/bin/env python3
"""精确诊断：dump 每行真实 relevance_band、完整排序 key、score、status，定位无关高层级法为何霸顶。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.aggregate import aggregator # noqa: E402

# 若已有落盘数据则直接读（避免重复打活壳）
DUMP = ROOT / "tests" / "live" / "_vat_six.json"
if DUMP.exists():
    import json
    res = json.loads(DUMP.read_text(encoding="utf-8"))
    print("[offline] loaded", DUMP.name, "total", res["total"])
else:
    res = aggregator.fetch_all("增值税", timeout=150)
    DUMP.parent.mkdir(parents=True, exist_ok=True)
    DUMP.write_text(__import__("json").dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[live] fetched & dumped", res["total"])

terms = ["增值税"]
rows = res["rows"]
print("\n== 逐行真实 relevance_band + 完整 key + score ==")
for i, r in enumerate(rows[:14], 1):
    band = -aggregator.relevance_band(r, terms)
    site = aggregator._flk_site(r)
    tier = str(r.get("authority_tier") or aggregator.authority_for(r.get("source", "")))
    date = str(r.get("date") or r.get("publishDate") or r.get("publish_date") or "")
    gap = aggregator._title_gap(r, terms)
    if aggregator._is_law(r):
        key = (band, 0, gap, aggregator._status_rank(r), -aggregator._law_level(r), -site, aggregator._date_key(r), "")
    else:
        key = (band, 1, -aggregator.authority_rank(tier), gap, -site, aggregator._date_key(r), "", str(r.get("title") or ""))
    # 命中字段定位
    hit = []
    if all(t in str(r.get("title") or "") for t in terms):
        hit.append("title")
    for k in ("doc_num", "doc_no", "label", "category", "column", "snippet", "tax_type", "tax_types"):
        v = r.get(k)
        blob = " ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v or "")
        if all(t in blob for t in terms):
            hit.append(k)
    print(f"{i:2} rel={rel} hits={hit} score={str(r.get('score'))[:8]:8} tier={tier} lvl={aggregator._law_level(r)} status={str(r.get('status'))[:6]:6}")
    print(f"     key={key}")
    print("     " + str(r.get("title", ""))[:44])
