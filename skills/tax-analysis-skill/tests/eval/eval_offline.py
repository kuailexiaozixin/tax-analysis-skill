#!/usr/bin/env python3
"""离线评测：零联网，报 top1_hit / found@3 / covered@3 / 不臆造率。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from scripts.aggregate import aggregator as A # noqa: E402
from web.core import filters as F  # noqa: E402

EVAL = Path(__file__).resolve().parent


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def evaluate(cases: list[dict], corpus: list[dict]) -> dict:
    top1 = found = covered = fabricated = 0
    for c in cases:
        kw = c["query"]
        rows = A.sort_rows(F.apply_filters(corpus, {"match": "fuzzy"}, kw), kw)
        titles = [str(r.get("title") or "") for r in rows]
        terms = c["expected_terms"]
        hit = [any(t in title for title in titles[:3]) for t in terms]
        covered += int(all(hit))
        if any(t in (titles[0] if titles else "") for t in terms):
            top1 += 1
        if any(hit):
            found += 1
        for r in rows:
            if r.get("status") not in ("valid", "revised", "repealed",
                                       "not_yet_effective", "unknown"):
                fabricated += 1
    n = len(cases) or 1
    return {"cases": len(cases), "corpus": len(corpus),
            "top1_hit": round(top1 / n, 3), "found@3": round(found / n, 3),
            "covered@3": round(covered / n, 3), "status_fabricated": fabricated}


def main():
    out = evaluate(load_jsonl(EVAL / "cases.jsonl"), load_jsonl(EVAL / "corpus.jsonl"))
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
