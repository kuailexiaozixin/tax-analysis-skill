#!/usr/bin/env python3
"""源内排序离线评测（四指标，零网络 / 零上游请求）。

用法：
    python tests/eval/eval_source_ranking.py --input before.json --keyword 增值税 --n 10
    python tests/eval/eval_source_ranking.py --input before.json --after after.json --keyword 增值税

before.json 可为统一信封（含 rows）或行数组；after.json 同上，省略时以 before 作输入、
用 scripts.core.ranking.rank_rows 现场排序作为 after，便于「改前上游顺序 vs 改后排序」对照。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.core.ranking import SORT_CHOICES, exact_hits, query_terms, rank_rows, relevance_band, truncation_loss  # noqa: E402


def _load(path: str | Path) -> list[dict]:
    obj = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = obj.get("rows", []) if isinstance(obj, dict) else obj
    return [r for r in rows if isinstance(r, dict)]


def _date_ordinal(row: dict) -> int | None:
    from datetime import date as _d
    from scripts.core.normalize import clean_date
    s = clean_date(row.get("date") or row.get("publishDate") or row.get("publish_date") or "",
                   require_full=True)
    try:
        return _d.fromisoformat(s).toordinal()
    except ValueError:
        return None


def title_hit_rate_at_n(rows: list[dict], keyword: str, n: int = 10) -> float:
    """前 n 条中标题命中全部检索词的比例（0..1）。"""
    top = rows[:n]
    if not top:
        return 0.0
    return round(exact_hits(top, keyword) / len(top), 4)


def tier_monotonicity(rows: list[dict], keyword: str) -> int:
    """相关性分层单调性：相邻逆序对数（越小越一致；不含日期排序）。"""
    bands = [relevance_band(r, keyword) for r in rows]
    return sum(1 for a, b in zip(bands, bands[1:]) if a < b)


def duplicate_rate(rows: list[dict]) -> float:
    """同 (标题归一, 日期) 重复占比（0..1）。"""
    seen, dups = set(), 0
    for r in rows:
        title = "".join(str(r.get("title") or "").split()).lower()
        if not title:
            continue
        key = (title, _date_ordinal(r))
        if key in seen:
            dups += 1
        else:
            seen.add(key)
    return round(dups / len(rows), 4) if rows else 0.0


def truncation_loss_at_n(rows: list[dict], keyword: str, n: int = 10) -> dict:
    """-n 截断损失：dropped 与 dropped_title_hits。"""
    return truncation_loss(rows[:n], rows[n:], keyword)


def evaluate(before: list[dict], after: list[dict], keyword: str, n: int = 10,
             sort: str = "relevance") -> dict:
    """产出改前/改后四指标对照。"""
    def metrics(rows):
        return {
            f"title_hit_rate@{n}": title_hit_rate_at_n(rows, keyword, n),
            "tier_monotonicity": tier_monotonicity(rows, keyword),
            "truncation_loss": truncation_loss_at_n(rows, keyword, n),
            "duplicate_rate": duplicate_rate(rows),
        }
    return {
        "keyword": keyword, "n": n, "sort": sort,
        "before": metrics(before),
        "after": metrics(after),
        "candidates": len(after),
        "terms": query_terms(keyword),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="源内排序离线四指标评测")
    ap.add_argument("--input", required=True, help="改前候选 JSON（信封或行数组）")
    ap.add_argument("--after", help="改后候选 JSON（省略则用 rank_rows 现场排序）")
    ap.add_argument("--keyword", required=True)
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--sort", default="relevance", choices=SORT_CHOICES)
    ns = ap.parse_args()
    before = _load(ns.input)
    after = _load(ns.after) if ns.after else rank_rows(before, ns.keyword, ns.sort)
    print(json.dumps(evaluate(before, after, ns.keyword, ns.n, ns.sort),
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
