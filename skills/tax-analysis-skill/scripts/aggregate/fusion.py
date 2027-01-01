#!/usr/bin/env python3
"""跨源融合打分（纯函数、零 I/O）。

设计依据：
  - 各路分数不可比（flk 站点 score 0..N；其它源只有词元命中档位），跨源只融合「秩」；
  - 输入为已合并行：每行 ``provenance["ranks"] = {source: rank(1-based)}``，
    由 aggregator.fetch_group 按各源返回顺序登记；无 ranks 的行不参与融合；
  - 所有方法产出 {id(row): score} 与 contrib（各源贡献，供排序解释），不修改入参。

方法：
  rrf（默认）：score = Σ_s w_s / (k + rank_s)          —— 只用位置、抗量纲
  borda      ：score = Σ_s w_s * (N_s + 1 - rank_s)    —— 序类投票
  combmnz    ：CombSUM × 命中源数，CombSUM = Σ_s w_s * norm_s(rank)  —— 奖励跨源共识
  weighted   ：Σ_s w_s * norm_s                            —— 需归一化，秩归一化等价加权 Borda
"""
from __future__ import annotations

from typing import Iterable, Mapping

__all__ = [
    "FUSION_METHODS", "DEFAULT_K",
    "source_ranks", "rrf", "borda", "combmnz", "weighted", "fuse",
]

FUSION_METHODS = ("rrf", "borda", "combmnz", "weighted")
DEFAULT_K = 60


def source_ranks(row: dict) -> dict[str, int]:
    """取一行的各源秩次（1-based），无 provenance 时返回空字典。"""
    prov = row.get("provenance") or {}
    ranks = prov.get("ranks") or {}
    out: dict[str, int] = {}
    for src, r in ranks.items():
        try:
            ri = int(r)
        except (TypeError, ValueError):
            continue
        if ri >= 1:
            out[str(src)] = ri
    return out


def _weights(weights: Mapping[str, float] | None) -> Mapping[str, float]:
    return weights or {}


def _w(weights: Mapping[str, float] | None, src: str) -> float:
    return float((weights or {}).get(src, 1.0))


def _list_sizes(rows: Iterable[dict]) -> dict[str, int]:
    """各源候选列表长度（取该源出现过的最大秩）。"""
    sizes: dict[str, int] = {}
    for row in rows:
        for src, r in source_ranks(row).items():
            if r > sizes.get(src, 0):
                sizes[src] = r
    return sizes


def _row_score(row: dict, method: str, *, k: int, weights, sizes) -> tuple[float, dict[str, float]]:
    ranks = source_ranks(row)
    if not ranks:
        return 0.0, {}
    contrib: dict[str, float] = {}
    if method == "rrf":
        for src, r in ranks.items():
            contrib[src] = round(_w(weights, src) / (k + r), 8)
        return round(sum(contrib.values()), 8), contrib
    if method == "borda":
        for src, r in ranks.items():
            n_s = max(sizes.get(src, 0), r)
            contrib[src] = round(_w(weights, src) * (n_s + 1 - r), 8)
        return round(sum(contrib.values()), 8), contrib
    if method == "combmnz":
        for src, r in ranks.items():
            n_s = max(sizes.get(src, 0), r)
            norm_score = (n_s + 1 - r) / n_s
            contrib[src] = round(_w(weights, src) * norm_score, 8)
        total = sum(contrib.values()) * len(ranks)
        return round(total, 8), contrib
    if method == "weighted":
        for src, r in ranks.items():
            n_s = max(sizes.get(src, 0), r)
            norm_score = (n_s + 1 - r) / n_s
            contrib[src] = round(_w(weights, src) * norm_score, 8)
        return round(sum(contrib.values()), 8), contrib
    raise ValueError(f"未知融合方法 {method!r}，须为 {FUSION_METHODS} 之一")


def fuse(rows: Iterable[dict], *, method: str = "rrf", k: int = DEFAULT_K,
         weights: Mapping[str, float] | None = None) -> tuple[dict[int, float], dict[int, dict[str, float]]]:
    """对已合并行做跨源融合。返回 (scores, contrib)，键为行列表下标。

    rows 中无 provenance.ranks 的行得 0 分、contrib 为空（不丢弃）。
    """
    rows = list(rows)
    sizes = _list_sizes(rows)
    scores: dict[int, float] = {}
    contribs: dict[int, dict[str, float]] = {}
    for i, row in enumerate(rows):
        s, c = _row_score(row, method, k=k, weights=weights, sizes=sizes)
        scores[i] = s
        contribs[i] = c
    return scores, contribs


# 便捷别名：单指标直接返回 {行下标: score}
def rrf(rows, *, k: int = DEFAULT_K, weights=None):
    """RRF：score = Σ_s w_s / (k + rank_s)。"""
    return fuse(rows, method="rrf", k=k, weights=weights)[0]


def borda(rows, *, weights=None):
    return fuse(rows, method="borda", weights=weights)[0]


def combmnz(rows, *, weights=None):
    return fuse(rows, method="combmnz", weights=weights)[0]


def weighted(rows, *, weights=None):
    return fuse(rows, method="weighted", weights=weights)[0]
