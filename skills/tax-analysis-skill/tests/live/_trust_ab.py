#!/usr/bin/env python3
"""离岸 信托 排序 A/B 实证（活壳 + 真实取数）：新 key（相关度第一维+分词共现）vs 旧行为（整串匹配+块优先）。
用法：python tests/live/_trust_ab.py   （前提：shell.py 开壳 9333）
"""
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def load(name, p):
    spec = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


NEW = load("agg_new", ROOT / "scripts" / "aggregate" / "aggregator.py")

# 旧行为复刻：整串匹配（不分词）+ 块优先（法规块恒在实务块前）。用于 A/B 对照，不依赖备份文件。
_WS = re.compile(r"\s+")


def _old_relevance(row, keyword):
    kw = str(keyword or "").strip()
    if not kw:
        return 0
    if str(row.get("source") or "") == "flk" and isinstance(row.get("score"), (int, float)):
        return int(row["score"])
    if kw in str(row.get("title") or ""):
        return 2
    for k in ("doc_num", "doc_no", "label", "category", "column", "snippet"):
        blob = " ".join(map(str, row.get(k))) if isinstance(row.get(k), (list, tuple)) else str(row.get(k) or "")
        if kw in blob:
            return 1
    return 0


def _old_key(NEW_):
    def key(row):
        tier = str(row.get("authority_tier") or NEW_.authority_for(row.get("source", "")))
        date = str(row.get("date") or row.get("publishDate") or row.get("publish_date") or "")
        rel = _old_relevance(row, "")  # 占位，下面按调用覆盖
        return None
    return key


def old_sort(rows, keyword):
    """旧行为：块优先（law 桶恒在 practice 前），桶内整串匹配相关度 + 时效 + 层级 + 日期升序。"""
    def key(row):
        tier = str(row.get("authority_tier") or NEW.authority_for(row.get("source", "")))
        date = str(row.get("date") or row.get("publishDate") or row.get("publish_date") or "")
        rel = _old_relevance(row, keyword)
        if NEW._is_law(row):
            return (0, -rel, NEW._status_rank(row), -NEW._law_level(row), date, "")
        return (1, -rel, -NEW.authority_rank(tier), date, "", str(row.get("title") or ""))
    return sorted(rows, key=key)


data = NEW.fetch_all("离岸 信托")
rows = list(data["rows"])
print("总行数:", len(rows), " ok:", data.get("ok_sources"), " failed:", data.get("failed_sources"))


def _show(label, rs):
    print(f"\n=== {label} top12 ===")
    for i, r in enumerate(rs[:12]):
        mark = "★" if ("离岸" in str(r.get("title", "")) and "信托" in str(r.get("title", ""))) else " "
        print(f" {i+1:>2} {mark} [{r.get('authority_tier')}] {str(r.get('title'))[:32]}  ({r.get('status_raw') or r.get('status') or ''})")


_show("新排序（相关度第一维 + 分词共现）", NEW.sort_rows(rows, keyword="离岸 信托"))
_show("旧排序（块优先 + 整串匹配）", old_sort(rows, "离岸 信托"))

# 新规位置对比
for label, rs in (("新", NEW.sort_rows(rows, keyword="离岸 信托")), ("旧", old_sort(rows, "离岸 信托"))):
    pos = next((i + 1 for i, r in enumerate(rs)
                if "离岸" in str(r.get("title", "")) and "信托" in str(r.get("title", ""))
                and ("个税" in str(r.get("title")) or "征管" in str(r.get("title")))), None)
    print(f"{label} 排序：离岸信托个税新规位于第 {pos} 位")
