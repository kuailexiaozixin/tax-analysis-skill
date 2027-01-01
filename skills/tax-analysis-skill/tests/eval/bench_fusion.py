#!/usr/bin/env python3
"""跨源融合排序离线基准（合成多源候选 + 分级相关性标注；零网络）。

用途：在缺真实 qrels 的情况下，用可控模拟比较 legacy 与各融合/混合 profile：
    python tests/eval/bench_fusion.py --seeds 30 --out tests/eval/data/bench_fusion.json

模拟设定（全部确定性可复现）：
  - 每个查询（税种主题）生成一组候选文档：母法/实施条例/公告/实务解读/已废止旧法/无关文。
  - 分级标注（qrels）按文档「真实身份」给定：2=现行官方母法/实施条例，1=现行官方公告或实务解读，
    0=已废止或无关。
  - 6 个源各自的候选列表：覆盖约 70%（随机丢弃）、按「源偏好 + 噪声」排序（官方源偏好官方文件，
    实务源偏好文章），同一文档可出现在多个源（由 merge_rows 合并并累计 provenance.ranks）。
  - 每 seed 重新抽样噪声与覆盖，重复 seeds 次取均值/标准差。

指标（越大越好，除 repealed@3 越小越好）：
  ndcg@10、mrr（首条 grade>=2）、p@3（grade>=1）、top1_hit（首条 grade==2）、repealed@3、t1@3。
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.aggregate import aggregator as A  # noqa: E402
from scripts.aggregate.rank_profile import PROFILES, RankProfile  # noqa: E402

TOPICS = [
    ("增值税", "增值税"), ("消费税", "消费税"), ("企业所得税", "企业所得税"),
    ("个人所得税", "个人所得税"), ("印花税", "印花税"), ("关税", "关税"),
    ("契税", "契税"), ("房产税", "房产税"), ("土地增值税", "土地增值税"),
    ("城市维护建设税", "城市维护建设税"), ("资源税", "资源税"), ("车辆购置税", "车辆购置税"),
]
SOURCES = ["chinatax", "flk", "mof", "ctaxnews", "shui5", "wechat"]
OFFICIAL_SOURCES = {"chinatax", "flk", "mof"}
PRACTICE_SOURCES = {"ctaxnews", "shui5", "wechat"}
SOURCE_TIER = {"chinatax": "T1", "flk": "T1", "mof": "T1", "ctaxnews": "T2", "shui5": "T4", "wechat": "T4"}


def build_docs(topic: str, term: str) -> list[dict]:
    """为单查询生成候选文档（含 qrels grade）。"""
    t = term
    docs = [
        # 母法（现行）
        {"_id": f"{topic}:law", "title": f"中华人民共和国{t}法", "doc_num": f"主席令第{t}号",
         "status": "valid", "authority_tier": "T1", "label": "法律", "date": "2024-06-01",
         "snippet": f"{t}法关于征收范围、税率与纳税义务的规定", "_grade": 2, "_kind": "law"},
        # 实施条例（现行）
        {"_id": f"{topic}:reg", "title": f"中华人民共和国{t}法实施条例", "doc_num": f"国务院令第{t}号",
         "status": "valid", "authority_tier": "T1", "label": "行政法规", "date": "2024-07-01",
         "snippet": f"{t}法实施条例细化", "_grade": 2, "_kind": "reg"},
        # 官方公告
        {"_id": f"{topic}:notice", "title": f"财政部 税务总局关于{t}有关政策的公告", "doc_num": f"财政部 税务总局公告{ t }年第1号",
         "status": "valid", "authority_tier": "T1", "label": "规范性文件", "date": "2025-01-10",
         "snippet": f"就{t}政策有关问题公告如下", "_grade": 1, "_kind": "notice"},
        # 官方公告2
        {"_id": f"{topic}:notice2", "title": f"国家税务总局关于{t}征管事项的公告", "doc_num": f"国家税务总局公告{ t }年第2号",
         "status": "valid", "authority_tier": "T1", "label": "规范性文件", "date": "2025-03-15",
         "snippet": f"{t}申报与征管", "_grade": 1, "_kind": "notice"},
        # 实务解读
        {"_id": f"{topic}:practice1", "title": f"一文读懂{t}：政策要点与风险提示", "doc_num": "",
         "status": "valid", "authority_tier": "T4", "source_hint": "shui5", "date": "2025-06-01",
         "snippet": f"{t}实务解读与案例", "_grade": 1, "_kind": "practice"},
        {"_id": f"{topic}:practice2", "title": f"{t}实操问答汇编", "doc_num": "",
         "status": "valid", "authority_tier": "T4", "source_hint": "wechat", "date": "2025-08-01",
         "snippet": f"公众号解读{t}", "_grade": 1, "_kind": "practice"},
        # 已废止旧法（标题极贴合，陷阱）
        {"_id": f"{topic}:repealed", "title": f"中华人民共和国{t}暂行条例", "doc_num": f"国务院令第{t}号旧",
         "status": "repealed", "authority_tier": "T1", "label": "行政法规", "date": "1993-12-13",
         "snippet": f"{t}暂行条例（已废止）", "_grade": 0, "_kind": "repealed"},
        # 无关文（标题同税种但不该相关？无主题词更安全）
        {"_id": f"{topic}:offtopic", "title": "关于进一步规范税收征管档案管理的通知", "doc_num": f"税总发{ t }年第9号",
         "status": "valid", "authority_tier": "T4", "source_hint": "wechat", "date": "2025-02-01",
         "snippet": "档案管理要求", "_grade": 0, "_kind": "offtopic"},
    ]
    return docs


def simulate_sources(docs: list[dict], rng: random.Random) -> list[dict]:
    """为每个源生成带秩次的行列表（同文档跨源共用 doc_num → merge 会合并）。"""
    rows: list[dict] = []
    for src in SOURCES:
        # 覆盖：每源随机丢弃 ~30% 文档（母法/条例在官方源更可能保留）
        picked = []
        for d in docs:
            keep_p = 0.85 if (d["_kind"] in ("law", "reg") and src in OFFICIAL_SOURCES) else 0.7
            if rng.random() < keep_p:
                picked.append(d)
        if len(picked) < 3:
            picked = rng.sample(docs, 3)

        # 源内偏好 + 噪声打分（越大越靠前）
        def key(d):
            base = 0.0
            kind = d["_kind"]
            if src in OFFICIAL_SOURCES:
                base += {"law": 3.0, "reg": 2.6, "notice": 2.0, "notice2": 1.8,
                         "practice": 0.8, "repealed": 1.2, "offtopic": 0.2}[kind]
                if src == "flk":
                    base += 0.6 if kind in ("law", "reg") else 0
            else:
                base += {"law": 1.2, "reg": 1.0, "notice": 1.1, "notice2": 0.9,
                         "practice": 3.0, "repealed": 1.6, "offtopic": 0.4}[kind]
            return base + rng.gauss(0, 1.0)

        picked.sort(key=key, reverse=True)
        for rank, d in enumerate(picked, start=1):
            row = {k: v for k, v in d.items() if not k.startswith("_kind") and k != "source_hint"}
            row["source"] = src
            row["authority_tier"] = d.get("authority_tier") or SOURCE_TIER[src]
            row["provenance"] = {"sources": [src], "ranks": {src: rank}}
            rows.append(row)
    return rows


# ── 指标 ────────────────────────────────────────────────────────────────
def _dcg(grades: list[int]) -> float:
    return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(grades))


def ndcg_at_k(grades: list[int], k: int = 10) -> float:
    ideal = sorted(grades, reverse=True)[:k]
    idcg = _dcg(ideal)
    return 0.0 if idcg == 0 else _dcg(grades[:k]) / idcg


def evaluate(ordered: list[dict], grade_map: dict[str, int], k: int = 10) -> dict:
    grades = [grade_map.get(r.get("_id", ""), 0) for r in ordered]
    top = ordered[:3]
    first2 = next((i + 1 for i, g in enumerate(grades) if g >= 2), 0)
    return {
        "ndcg10": ndcg_at_k(grades, 10),
        "mrr": (1.0 / first2) if first2 else 0.0,
        "top1_hit": 1.0 if grades and grades[0] == 2 else 0.0,
        "p3": sum(1 for g in grades[:3] if g >= 1) / max(1, len(grades[:3])),
        "repealed3": sum(1 for r in top if A._status_rank(r) >= 2) / max(1, len(top)),
        "t1_3": sum(1 for r in top if str(r.get("authority_tier") or "") == "T1") / max(1, len(top)),
    }


def get_profiles() -> dict[str, RankProfile]:
    profs = dict(PROFILES)
    # k 扫描（用 rrf_equal 权重，单独命名）
    for k in (10, 30, 60, 100):
        profs[f"rrf_equal_k{k}"] = RankProfile(name=f"rrf_equal_k{k}", fusion="rrf", k=k)
    return profs


def run(seeds: int = 30) -> dict:
    profiles = get_profiles()
    results: dict[str, list[dict]] = {name: [] for name in profiles}
    for seed in range(seeds):
        rng = random.Random(1000 + seed)
        for topic, term in TOPICS:
            docs = build_docs(topic, term)
            grade_map = {d["_id"]: d["_grade"] for d in docs}
            rows = simulate_sources(docs, rng)
            merged = A.merge_rows(rows)
            for name, prof in profiles.items():
                ordered = A.sort_rows(merged, topic, profile=prof)
                results[name].append(evaluate(ordered, grade_map))
    summary = {}
    for name, recs in results.items():
        summary[name] = {
            m: round(statistics.mean(r[m] for r in recs), 4)
            for m in recs[0]
        }
        summary[name]["ndcg10_std"] = round(statistics.pstdev(r["ndcg10"] for r in recs), 4)
        summary[name]["runs"] = len(recs)
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    summary = run(args.seeds)
    # 排序打印：按 ndcg10 降序
    print(f"{'profile':<18}{'ndcg@10':>9}{'±std':>7}{'mrr':>8}{'top1':>7}{'p@3':>7}{'repealed@3':>12}{'t1@3':>7}")
    for name, s in sorted(summary.items(), key=lambda kv: (-kv[1]["ndcg10"], kv[0])):
        print(f"{name:<18}{s['ndcg10']:>9.4f}{s['ndcg10_std']:>7.4f}{s['mrr']:>8.4f}"
              f"{s['top1_hit']:>7.4f}{s['p3']:>7.4f}{s['repealed3']:>12.4f}{s['t1_3']:>7.4f}")
    if args.out:
        Path(args.out).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print("saved:", args.out)


if __name__ == "__main__":
    main()
