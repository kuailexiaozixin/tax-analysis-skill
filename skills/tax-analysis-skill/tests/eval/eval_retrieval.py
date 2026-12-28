#!/usr/bin/env python3
"""1001 题完整评测集的检索覆盖评测（内存探针缓存、33 个专题键、零磁盘）。

指标与旧版同口径：top1_hit（依据排首位）、found@N（前 N 条命中）、
covered@N（一题所有专题均命中），按时效档 ok/review/stale 分报。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch import fast_http as FH  # noqa: E402

EVAL = Path(__file__).resolve().parent
SURFACE_FORMS = json.loads((EVAL / "surface_forms.json").read_text(encoding="utf-8"))


def extract_hints(question: str) -> list[str]:
    """按表面词优先级提专题键、命中即遮蔽，避免「土地增值税」同时引出「增值税」。"""
    rest = question or ""
    hits = []
    for key, forms in SURFACE_FORMS:
        matched = [f for f in forms if f in rest]
        if not matched:
            continue
        hits.append(key)
        for f in matched:
            rest = rest.replace(f, "＊")
    return hits


def probe(key: str) -> list[str]:
    """按专题键查本项目检索链，返回标题列表（内存缓存，零磁盘）。"""
    term = key
    if key in ("税收协定", "常设机构", "受控外国企业", "非居民企业", "境外所得",
               "税收抵免", "转让定价", "反避税", "全球最低税", "纳税担保与信用",
               "税收争议救济", "税务行政处罚", "税收优惠", "税收立法权", "税收征管"):
        term = key
    g = FH.fetch_law(term)
    return [str(x.get("title") or "") for rows in g.values() for x in rows]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--topn", type=int, default=8)
    a = ap.parse_args()
    data = (EVAL / "data" / "tax_eval_set.jsonl").read_text(encoding="utf-8").splitlines()
    records = [json.loads(x) for x in data if x.strip()]
    if a.limit:
        records = records[:a.limit]
    cache: dict[str, list[str]] = {}
    top1 = found = covered = 0
    covered_topic = 0   # topic-level：可归类题里全部专题命中（分母 nrouted）
    nrouted = 0         # 可归类题数（提出专题键的题）
    by_validity: dict[str, list[int]] = {}       # 专题级：routed records 按 covered 分报
    by_validity_total: dict[str, int] = {}       # 各时效档全量记录数（题目级可归类率分母）
    for r in records:
        hs = extract_hints(r["question"])
        v = r.get("validity", "ok")
        by_validity_total[v] = by_validity_total.get(v, 0) + 1
        if not hs:
            continue
        nrouted += 1
        for h in hs:
            if h not in cache:
                cache[h] = probe(h)
        titles = {h: [t for t in cache[h][:a.topn]] for h in hs}
        hit = [any(h in t for t in titles[h]) for h in hs]
        first = [titles[h][0] if titles[h] else "" for h in hs]
        top1 += int(any(h in f for h, f in zip(hs, first)))
        found += int(any(hit))
        covered += int(all(hit))
        covered_topic += int(all(hit))
        v = r.get("validity", "ok")
        by_validity.setdefault(v, [0, 0])
        by_validity[v][0] += 1
        by_validity[v][1] += int(all(hit))
    n = len(records) or 1
    coverage_rate = round(nrouted / n, 3) if n else 0.0
    # 题目级 covered@N：可归类题里全部专题命中的比例（对外报数）
    covered_topic_rate = round(covered_topic / nrouted, 3) if nrouted else 0.0
    print(json.dumps({
        "records": len(records), "probes": len(cache), "topn": a.topn,
        # 专题级指标（路由表没坏，只代表路由正确；分母全量记录）
        "top1_hit": round(top1 / n, 3), "found@N": round(found / n, 3),
        "covered@N": round(covered / n, 3),
        # 题目级指标（对外报数；分母可归类题）
        "coverage_rate": coverage_rate,
        "covered@N_topic": covered_topic_rate,
        "covered_topic": covered_topic,
        "nrouted": nrouted,
        "by_validity": {k: f"{v[1]}/{v[0]}" for k, v in by_validity.items()},
        "by_validity_coverage": {k: f"{by_validity.get(k,[0,0])[0]}/{by_validity_total.get(k,0)}" for k in by_validity_total},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
