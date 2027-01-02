#!/usr/bin/env python3
"""排序 profile 与「融合 → 领域先验 → 护栏」管道。

profile 一览（均纯函数、零 I/O，不修改入参行，输出为浅拷贝列表）：
- legacy       ：兼容基线 profile（逐位复刻旧版 sort_rows；TAX_RANK_PROFILE=legacy 可回退）；
- guard_band   ：★默认生效。相关度档仍是第一维，仅在同档内把废止件沉到
                 现行/未标注件之后（法规与实务分支同享，修掉 legacy 实务分支不看时效的缺口）；
- legacy_guard ：legacy 键序 + 废止件全局沉底（跨档沉底，会压过相关度档）；
- rrf_equal    ：等权 RRF 融合（k=60），同分按 legacy 键兜底；
- rrf_weighted ：按源静态权重的 RRF 融合；
- borda        ：Borda 计数；combmnz：CombMNZ（命中源数 × 得分和）；
- weighted     ：按源权重的秩归一得分求和；
- hybrid       ：0.65 加权 RRF 融合 + 0.35 领域先验，废止件沉底；
- hybrid_band  ：legacy 结构（band 硬分层 + 同档法规优先）为主序，
                 融合+先验分数仅在同档内作 tie-break，废止件沉底。

选型依据（tests/eval/bench_fusion.py，30 seeds × 12 主题，结果存 tests/eval/data/bench_fusion.json）：
  纯融合组（rrf_*/borda/combmnz）ndcg@10 0.83–0.89，混合组 0.77–0.87，均低于 legacy 的 0.92；
  guard_band / legacy_guard 双双 1.00 且 repealed@3 归零；硬契约 41 条仅前者与 legacy 全绿。
故默认启用 guard_band（Config.rank_profile 缺省值，TAX_RANK_PROFILE=legacy 逐位回退）；
纯融合与 soft hybrid 仅留作 A/B 对照，不建议上线。

诊断解释独立于结果行：`explain_ranking(rows, keyword, profile)` 返回与排好序结果
逐位对应的诊断字典列表（不注入到行内，避免污染可序列化载荷与相等断言）。
"""
from __future__ import annotations

from dataclasses import dataclass

from scripts.aggregate import fusion as _fusion

# 各源静态权重（可按查询类型画像扩展；此处先给「法规检索偏官方源」的保守默认）
_SOURCE_WEIGHTS_CONSERVATIVE = (
    ("chinatax", 1.2), ("flk", 1.2), ("mof", 1.1), ("local_tax", 1.0),
    ("ctaxnews", 0.8), ("shui5", 0.7), ("wechat", 0.6),
)
_HYBRID_DOMAIN_WEIGHTS = (
    ("band", 0.35), ("gap", 0.15), ("status", 0.15),
    ("law_level", 0.10), ("authority", 0.15), ("consensus", 0.10),
)


@dataclass(frozen=True)
class RankProfile:
    name: str
    version: str = "1"
    fusion: str = "legacy"            # legacy | legacy_guard | rrf | borda | combmnz | hybrid | hybrid_band
    k: int = 60
    weights: tuple = ()               # ((source, weight), ...)
    domain_weights: tuple = ()        # ((feature, weight), ...) 仅 hybrid* 使用
    guardrails: tuple = ()            # ("repealed_last",)
    diversity: str = "none"

    def weight_map(self) -> dict[str, float]:
        return dict(self.weights)


DEFAULT_PROFILE = RankProfile(name="legacy", version="1", fusion="legacy")
# 兼容基线（旧版逐位行为）；TAX_RANK_PROFILE=legacy 可回退到此 profile
# 默认生效（Config.rank_profile 缺省）；见模块文档「选型依据」
RECOMMENDED_PROFILE = "guard_band"

PROFILES: dict[str, RankProfile] = {
    "legacy": DEFAULT_PROFILE,
    "rrf_equal": RankProfile(name="rrf_equal", fusion="rrf", k=60),
    "rrf_weighted": RankProfile(name="rrf_weighted", fusion="rrf", k=60,
                                weights=_SOURCE_WEIGHTS_CONSERVATIVE),
    "borda": RankProfile(name="borda", fusion="borda"),
    "combmnz": RankProfile(name="combmnz", fusion="combmnz"),
    "weighted": RankProfile(name="weighted", fusion="weighted", k=60,
                            weights=_SOURCE_WEIGHTS_CONSERVATIVE),
    "hybrid": RankProfile(
        name="hybrid", fusion="hybrid", k=60,
        weights=_SOURCE_WEIGHTS_CONSERVATIVE,
        domain_weights=_HYBRID_DOMAIN_WEIGHTS,
        guardrails=("repealed_last",),
    ),
    "legacy_guard": RankProfile(name="legacy_guard", fusion="legacy_guard",
                               guardrails=("repealed_last",)),
    "guard_band": RankProfile(name="guard_band", fusion="guard_band",
                              guardrails=("repealed_in_band",)),
    "hybrid_band": RankProfile(
        name="hybrid_band", fusion="hybrid_band", k=60,
        weights=_SOURCE_WEIGHTS_CONSERVATIVE,
        domain_weights=_HYBRID_DOMAIN_WEIGHTS,
        guardrails=("repealed_last",),
    ),
}


def get_profile(name: str | RankProfile) -> RankProfile:
    if isinstance(name, RankProfile):
        return name
    if name not in PROFILES:
        raise ValueError(f"未知 profile {name!r}，须为 {tuple(PROFILES)} 之一")
    return PROFILES[name]


def _minmax_norm(values: list[float]) -> list[float]:
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi <= lo:
        return [1.0 if hi > 0 else 0.0 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


def _is_repealed(row: dict) -> bool:
    from scripts.aggregate.aggregator import _status_rank  # 延迟导入避免循环
    return _status_rank(row) >= 2


def _prior_vector(rows: list[dict], keyword: str) -> dict[str, list[float]]:
    """领域先验：每个特征的逐行原始值（均越大越好），由调用方按 domain_weights 加权。"""
    from scripts.aggregate.aggregator import (  # 延迟导入避免循环
        _is_law, _law_level, _status_rank, _title_gap, authority_for, authority_rank,
    )
    from scripts.core.ranking import relevance_band

    feats: dict[str, list[float]] = {
        "band": [], "gap": [], "status": [], "law_level": [], "authority": [], "consensus": [],
    }
    terms = [t for t in keyword.split() if t]
    for row in rows:
        band = relevance_band(row, terms)
        gap = _title_gap(row, terms)
        gap_score = 0.0 if gap >= 999 else 1.0 / (1.0 + gap)
        # status: valid/revised(0)->1, unknown/not_yet(1)->0.5, repealed(2)->0.1
        status_score = {0: 1.0, 1: 0.5, 2: 0.1}.get(_status_rank(row), 0.5)
        law_level = _law_level(row) / 7.0 if _is_law(row) else 0.35
        authority = authority_rank(authority_for(row.get("source", ""))) / 3.0
        ranks = _fusion.source_ranks(row)
        consensus = min(1.0, len(ranks) / 3.0)
        feats["band"].append(band / 4.0)
        feats["gap"].append(gap_score)
        feats["status"].append(status_score)
        feats["law_level"].append(law_level)
        feats["authority"].append(authority)
        feats["consensus"].append(consensus)
    return feats


def _legacy_key_factory(keyword: str):
    from scripts.aggregate.aggregator import (  # 延迟导入避免循环
        _date_key, _flk_site, _is_law, _law_level, _status_rank, _title_gap,
        authority_for, authority_rank,
    )
    from scripts.core.ranking import relevance_band

    terms = [t for t in keyword.split() if t]

    def key(row):
        tier = str(row.get("authority_tier") or authority_for(row.get("source", "")))
        band = -relevance_band(row, terms)
        gap = _title_gap(row, terms)
        site = _flk_site(row)
        if _is_law(row):
            return (band, 0, gap, _status_rank(row), -_law_level(row), -site, _date_key(row), "")
        return (band, 1, -authority_rank(tier), gap, -site, _date_key(row), "", str(row.get("title") or ""))

    return key


def _composite(rows: list[dict], keyword: str, prof: RankProfile):
    """加权 RRF 融合分 + 领域先验分 → (fusion 原始分, 融合归一, 先验归一, final, contribs)。"""
    wmap = prof.weight_map() or None
    f_scores, contribs = _fusion.fuse(rows, method="rrf", k=prof.k, weights=wmap)
    f_norm = _minmax_norm(list(f_scores))
    feats = _prior_vector(rows, keyword)
    dw = dict(prof.domain_weights)
    prior = [0.0] * len(rows)
    for name, w in dw.items():
        vals = feats[name]
        for i in range(len(rows)):
            prior[i] += w * vals[i]
    p_norm = _minmax_norm(prior)
    final = [0.65 * f_norm[i] + 0.35 * p_norm[i] for i in range(len(rows))]
    return f_scores, contribs, final


def _order_and_trace(rows: list[dict], keyword: str, prof: RankProfile):
    """返回 (排序后的原下标列表, 每行诊断字典)。行本身不被修改、不带诊断字段。"""
    n = len(rows)
    if n == 0:
        return [], []
    legacy_key = _legacy_key_factory(keyword)
    base_trace = {"profile": prof.name, "version": prof.version}

    if prof.fusion == "legacy_guard":
        order = sorted(range(n), key=lambda i: (1 if _is_repealed(rows[i]) else 0, legacy_key(rows[i])))
        return order, [dict(base_trace, guardrail="repealed_last") for _ in order]

    if prof.fusion == "guard_band":
        # 相关度档仍是第一维；仅在同档内把废止件沉到现行/未标注件之后
        from scripts.core.ranking import relevance_band
        terms = [t for t in keyword.split() if t]
        order = sorted(range(n), key=lambda i: (
            -relevance_band(rows[i], terms),
            1 if _is_repealed(rows[i]) else 0,
            legacy_key(rows[i]),
        ))
        return order, [dict(base_trace, guardrail="repealed_in_band") for _ in order]

    if prof.fusion in ("hybrid", "hybrid_band"):
        from scripts.aggregate.aggregator import _is_law
        from scripts.core.ranking import relevance_band
        terms = [t for t in keyword.split() if t]
        f_scores, contribs, final = _composite(rows, keyword, prof)
        if prof.fusion == "hybrid_band":
            key = lambda i: (
                1 if ("repealed_last" in prof.guardrails and _is_repealed(rows[i])) else 0,
                -relevance_band(rows[i], terms),
                0 if _is_law(rows[i]) else 1,
                -final[i],
                legacy_key(rows[i]),
            )
        else:
            key = lambda i: (
                1 if ("repealed_last" in prof.guardrails and _is_repealed(rows[i])) else 0,
                -final[i],
                legacy_key(rows[i]),
            )
        order = sorted(range(n), key=key)
        trace = [dict(base_trace, fusion_score=round(f_scores[i], 8),
                      final_score=round(final[i], 6), contrib=contribs[i],
                      ranks=_fusion.source_ranks(rows[i])) for i in order]
        return order, trace

    wmap = prof.weight_map() or None
    scores, contribs = _fusion.fuse(rows, method=prof.fusion, k=prof.k, weights=wmap)
    order = sorted(range(n), key=lambda i: (-scores[i], legacy_key(rows[i])))
    trace = [dict(base_trace, fusion_score=round(scores[i], 8),
                  contrib=contribs[i], ranks=_fusion.source_ranks(rows[i])) for i in order]
    return order, trace


def rank_with_profile(rows: list[dict], keyword: str, profile: str | RankProfile = "legacy") -> list[dict]:
    """按 profile 排序，返回浅拷贝行列表（行内不注入诊断字段）。"""
    prof = get_profile(profile)
    if prof.fusion == "legacy":
        from scripts.aggregate import aggregator as _agg  # 延迟导入
        # 显式传 "legacy"，避免 TAX_RANK_PROFILE 环境变量导致递归委托
        return _agg.sort_rows(rows, keyword, "legacy")
    order, _ = _order_and_trace(list(rows), keyword, prof)
    src = list(rows)
    return [dict(src[i]) for i in order]


def explain_ranking(rows: list[dict], keyword: str, profile: str | RankProfile = "legacy") -> list[dict]:
    """诊断：返回与 rank_with_profile 输出逐位对齐的解释列表（不进入结果行载荷）。"""
    prof = get_profile(profile)
    if prof.fusion == "legacy":
        return []
    _, trace = _order_and_trace(list(rows), keyword, prof)
    return trace
