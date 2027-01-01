#!/usr/bin/env python3
"""跨源秩融合与排序 profile 契约（scripts.aggregate.fusion / rank_profile / Config.rank_profile）。

覆盖：
  - 融合公式与手算一致（rrf / borda / combmnz / weighted，权重、k、空输入、无 provenance、平票）；
  - profile 分派：缺省与环境变量灰度、非法名报错、legacy 逐位不变、不改入参行、不注入诊断字段；
  - 护栏：guard_band 同档废止沉底且相关度档仍第一维；legacy_guard 全局沉底；
  - merge_rows 跨源合并时 provenance.ranks 逐源累积。
"""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.aggregate import aggregator as A  # noqa: E402
from scripts.aggregate import fusion as F  # noqa: E402
from scripts.aggregate import rank_profile as RP  # noqa: E402
from scripts.core.config import Config  # noqa: E402


def _row(title, ranks=None, src="chinatax", tier="T1", **kw):
    row = {"source": src, "authority_tier": tier, "title": title}
    if ranks is not None:
        row["provenance"] = {"sources": list(ranks), "ranks": dict(ranks)}
    row.update(kw)
    return row


# ---------------- 融合公式 ----------------

def test_rrf_manual_formula():
    rows = [
        _row("A", {"chinatax": 1, "flk": 2}),
        _row("B", {"chinatax": 2}),
    ]
    scores, contrib = F.rrf(rows, k=60), F.fuse(rows, method="rrf", k=60)[1]
    assert scores[0] == pytest.approx(1 / 61 + 1 / 62, abs=1e-7)
    assert scores[1] == pytest.approx(1 / 62, abs=1e-7)
    assert contrib[0] == {"chinatax": pytest.approx(1 / 61, abs=1e-7),
                          "flk": pytest.approx(1 / 62, abs=1e-7)}


def test_rrf_k_and_weights():
    rows = [_row("A", {"chinatax": 1}), _row("B", {"chinatax": 2})]
    lower = F.rrf(rows, k=1)
    higher = F.rrf(rows, k=100)
    assert lower[0] > higher[0] and lower[0] > lower[1]
    w = F.rrf(rows, k=60, weights={"chinatax": 2.0})
    assert w[0] == pytest.approx(2 / 61, abs=1e-7)
    # 缺省权重按 1.0；未登记源不惩罚
    assert F.rrf(rows, k=60)[1] == pytest.approx(1 / 62, abs=1e-7)


def test_borda_combmnz_weighted_manual():
    rows = [
        _row("A", {"chinatax": 1, "flk": 2}),   # 两源各 2 条
        _row("B", {"chinatax": 2}),
    ]
    # borda: (2+1-1) + (2+1-2) = 3 ; 第二条 2+1-2 = 1
    b = F.borda(rows)
    assert b[0] == pytest.approx(3.0) and b[1] == pytest.approx(1.0)
    # combmnz: 归一得分 (chinatax 1.0 + flk 0.5)=1.5 × 命中源数 2 = 3.0 ; 第二条 0.5 × 1
    c = F.combmnz(rows)
    assert c[0] == pytest.approx(3.0) and c[1] == pytest.approx(0.5)
    # weighted: 归一得分求和（不乘命中源数）
    w = F.weighted(rows)
    assert w[0] == pytest.approx(1.5) and w[1] == pytest.approx(0.5)
    # 权重作用于各源贡献
    bw = F.borda(rows, weights={"chinatax": 2.0, "flk": 1.0})
    assert bw[0] == pytest.approx(2 * 2 + 1 * 1)


def test_fusion_empty_and_missing_provenance():
    assert F.fuse([], method="rrf") == ({}, {})
    for m in F.FUSION_METHODS:
        scores, contrib = F.fuse([{"title": "无 provenance"}], method=m)
        assert scores[0] == 0.0 and contrib[0] == {}
    rows = [_row("A", {"chinatax": 1}), _row("无来源")]
    assert F.rrf(rows)[0] > F.rrf(rows)[1] == 0.0


def test_source_ranks_filters_invalid():
    row = {"provenance": {"ranks": {"a": 1, "b": 0, "c": -3, "d": "x", "e": "2", "f": 2.0}}}
    assert F.source_ranks(row) == {"a": 1, "e": 2, "f": 2}
    assert F.source_ranks({}) == {}


def test_unknown_fusion_method_raises():
    with pytest.raises(ValueError):
        F.fuse([_row("A", {"chinatax": 1})], method="nope")


# ---------------- profile 与灰度分派 ----------------

def _sample_rows():
    return [
        _row("增值税法", {"chinatax": 1, "flk": 1}, status="有效", date="2024-12-25"),
        _row("增值税法实施条例", {"chinatax": 3, "flk": 2}, status="有效", date="2026-01-01"),
        _row("增值税优惠政策公告", {"flk": 3}, status="有效", date="2025-06-01"),
        _row("增值税实务解读", {"shui5": 1, "wechat": 1}, src="wechat", tier="T4", date="2026-02-01"),
    ]


def test_config_default_profile_is_guard_band(monkeypatch):
    monkeypatch.delenv("TAX_RANK_PROFILE", raising=False)
    assert Config.rank_profile() == "guard_band"
    assert RP.RECOMMENDED_PROFILE == "guard_band"


def test_env_profile_grayscale_dispatch(monkeypatch):
    rows = _sample_rows()
    monkeypatch.setenv("TAX_RANK_PROFILE", "guard_band")
    got = A.sort_rows(rows, "增值税")
    assert [r["title"] for r in got] == [r["title"] for r in RP.rank_with_profile(rows, "增值税", "guard_band")]
    assert RP.get_profile("guard_band").name == "guard_band"


def test_invalid_env_profile_raises(monkeypatch):
    monkeypatch.setenv("TAX_RANK_PROFILE", "rrf_bogus")
    with pytest.raises(ValueError):
        A.sort_rows(_sample_rows(), "增值税")


def test_explicit_profile_overrides_env(monkeypatch):
    """显式 profile 参数优先于环境变量；legacy 可逐位回退旧行为。"""
    monkeypatch.setenv("TAX_RANK_PROFILE", "guard_band")
    rows = [
        _row("中华人民共和国增值税暂行条例", status="全文废止", date="1993-12-13", label="行政法规"),
        _row("中华人民共和国增值税法实施条例", status="有效", date="2026-01-01", label="行政法规"),
    ]
    default_order = [r["title"] for r in A.sort_rows(rows, "增值税")]
    legacy_order = [r["title"] for r in A.sort_rows(rows, "增值税", "legacy")]
    assert default_order == ["中华人民共和国增值税法实施条例", "中华人民共和国增值税暂行条例"]
    assert legacy_order == ["中华人民共和国增值税暂行条例", "中华人民共和国增值税法实施条例"]


def test_env_legacy_rollback(monkeypatch):
    monkeypatch.setenv("TAX_RANK_PROFILE", "legacy")
    rows = [
        _row("中华人民共和国增值税暂行条例", status="全文废止", date="1993-12-13", label="行政法规"),
        _row("中华人民共和国增值税法实施条例", status="有效", date="2026-01-01", label="行政法规"),
    ]
    assert Config.rank_profile() == "legacy"
    assert [r["title"] for r in A.sort_rows(rows, "增值税")] == [
        "中华人民共和国增值税暂行条例", "中华人民共和国增值税法实施条例"]


def test_legacy_profile_identical_when_no_repealed(monkeypatch):
    monkeypatch.delenv("TAX_RANK_PROFILE", raising=False)
    rows = _sample_rows()  # 无废止件时 guard_band 与 legacy 逐位一致
    assert A.sort_rows(rows, "增值税") == A.sort_rows(rows, "增值税", "legacy")
    assert RP.rank_with_profile(rows, "增值税", "legacy") == A.sort_rows(rows, "增值税", "legacy")


@pytest.mark.parametrize("name", ["guard_band", "legacy_guard", "rrf_equal", "rrf_weighted",
                                   "borda", "combmnz", "hybrid", "hybrid_band"])
def test_profile_does_not_mutate_or_pollute_rows(name):
    rows = _sample_rows()
    before = copy.deepcopy(rows)
    out = RP.rank_with_profile(rows, "增值税", name)
    assert rows == before, f"{name} 修改了入参行"
    assert len(out) == len(rows)
    assert all("_rank_explain" not in r for r in out)
    # 输出是浅拷贝：改输出行不影响入参
    out[0]["title"] = "被改"
    assert rows == before


@pytest.mark.parametrize("name", ["guard_band", "legacy_guard", "rrf_equal", "borda",
                                   "combmnz", "weighted", "hybrid", "hybrid_band"])
def test_profiles_are_total_and_stable(name):
    rows = _sample_rows()
    a = [id(r) for r in rows]
    first = [r["title"] for r in RP.rank_with_profile(rows, "增值税", name)]
    second = [r["title"] for r in RP.rank_with_profile(rows, "增值税", name)]
    assert first == second
    assert sorted(first) == sorted(r["title"] for r in rows)
    assert a == [id(r) for r in rows]


def test_profile_empty_and_single_row():
    for name in RP.PROFILES:
        assert RP.rank_with_profile([], "增值税", name) == []
        single = _sample_rows()[:1]
        assert RP.rank_with_profile(single, "增值税", name) == single


def test_explain_ranking_aligned_without_injection():
    rows = _sample_rows()
    assert RP.explain_ranking(rows, "增值税", "legacy") == []
    out = RP.rank_with_profile(rows, "增值税", "rrf_weighted")
    trace = RP.explain_ranking(rows, "增值税", "rrf_weighted")
    assert len(trace) == len(out)
    assert trace[0]["profile"] == "rrf_weighted"
    assert set(trace[0]) >= {"fusion_score", "contrib", "ranks"}
    # 解释中的源秩与行 provenance 对应
    for item, exp in zip(out, trace):
        assert exp["ranks"] == F.source_ranks(item)


# ---------------- 护栏语义（选定方案 guard_band） ----------------

def test_guard_band_sinks_repealed_within_same_band_law():
    """同档法规：废止件不再凭更短标题（gap）压过现行实施条例。"""
    rows = [
        _row("中华人民共和国增值税暂行条例", status="全文废止", date="1993-12-13", label="行政法规"),
        _row("中华人民共和国增值税法实施条例", status="有效", date="2026-01-01", label="行政法规"),
    ]
    legacy = [r["title"] for r in A.sort_rows(rows, "增值税", "legacy")]
    assert legacy[0] == "中华人民共和国增值税暂行条例"  # legacy：gap 4 < 5，废止件反而在前
    guarded = [r["title"] for r in A.sort_rows(rows, "增值税", "guard_band")]
    assert guarded == ["中华人民共和国增值税法实施条例", "中华人民共和国增值税暂行条例"]


def test_guard_band_sinks_repealed_within_same_band_practice():
    """同档实务：legacy 实务分支不看时效，guard_band 把废止解读沉底。"""
    rows = [
        _row("增值税实务解读", src="wechat", tier="T4", status="全文废止", date="2026-06-01"),
        _row("增值税实务问答", src="wechat", tier="T4", status="有效", date="2025-01-01"),
    ]
    legacy = [r["title"] for r in A.sort_rows(rows, "增值税", "legacy")]
    assert legacy[0] == "增值税实务解读"  # legacy：实务分支按日期新→旧
    guarded = [r["title"] for r in A.sort_rows(rows, "增值税", "guard_band")]
    assert guarded == ["增值税实务问答", "增值税实务解读"]


def test_guard_band_keeps_relevance_band_first():
    """相关度档仍是第一维：精确命中的废止件不会被无关现行件压过（区别于 legacy_guard 全局沉底）。"""
    rows = [
        _row("中华人民共和国增值税暂行条例", status="全文废止", date="1993-12-13", label="行政法规"),
        _row("中华人民共和国企业所得税法", status="有效", date="2024-01-01"),
    ]
    band = [r["title"] for r in A.sort_rows(rows, "增值税", "guard_band")]
    assert band[0] == "中华人民共和国增值税暂行条例"
    global_sink = [r["title"] for r in A.sort_rows(rows, "增值税", "legacy_guard")]
    assert global_sink[0] == "中华人民共和国企业所得税法"


def test_guard_band_equals_legacy_when_nothing_repealed():
    rows = [
        _row("增值税法", {"chinatax": 1}, status="有效", date="2024-12-25"),
        _row("增值税法实施条例", {"chinatax": 2}, status="有效", date="2026-01-01"),
        _row("增值税实务问答", src="shui5", tier="T4", date="2026-02-01"),
        _row("增值税优惠政策公告", {"flk": 1}, status="有效", date="2025-06-01"),
    ]
    assert ([r["title"] for r in A.sort_rows(rows, "增值税")]
            == [r["title"] for r in A.sort_rows(rows, "增值税", "legacy")])


def test_default_sort_handles_highlight_tags_without_preclean(monkeypatch):
    """聚合展示排序直接收到未清洗的高亮行时，相关度与贴合度同样不受标签切碎影响。"""
    monkeypatch.delenv("TAX_RANK_PROFILE", raising=False)
    rows = [
        _row("中华人民共和国环境保护税法", status="有效", date="2025-06-01"),
        _row("<span>增</span><span>值</span><span>税</span>法", status="有效", date="2024-12-25"),
    ]
    out = A.sort_rows(rows, "增值税")
    assert out[0]["title"] == "<span>增</span><span>值</span><span>税</span>法"
    assert A._title_gap(rows[1], ["增值税"]) == 1


def test_unknown_profile_raises():
    assert RP.DEFAULT_PROFILE.name == "legacy"
    assert RP.get_profile("guard_band").fusion == "guard_band"
    with pytest.raises(ValueError):
        RP.get_profile("no-such-profile")


# ---------------- merge_rows 保留各源秩次 ----------------

def test_merge_rows_accumulates_provenance_ranks():
    rows = [
        _row("中华人民共和国增值税法", {"chinatax": 2}, src="chinatax", doc_num="主席令第41号", date="2024-12-25"),
        _row("中华人民共和国增值税法", {"flk": 1}, src="flk", doc_num="主席令第41号", date="2024-12-25"),
        _row("中华人民共和国增值税法", {"mof": 4}, src="mof", doc_num="主席令第41号", date="2024-12-25"),
    ]
    merged = A.merge_rows(rows)
    assert len(merged) == 1
    prov = merged[0]["provenance"]
    assert sorted(prov["sources"]) == ["chinatax", "flk", "mof"]
    assert prov["ranks"] == {"chinatax": 2, "flk": 1, "mof": 4}
    assert F.source_ranks(merged[0]) == prov["ranks"]


def test_merge_rows_keeps_ranks_when_authority_upgrades():
    rows = [
        _row("增值税优惠政策公告", {"shui5": 1}, src="shui5", tier="T4", doc_num="财税〔2099〕1号",
             date="2099-01-01", snippet="汇总"),
        _row("增值税优惠政策公告", {"chinatax": 3}, src="chinatax", tier="T1", doc_num="财税〔2099〕1号",
             date="2099-01-01", snippet="官方原文"),
    ]
    merged = A.merge_rows(rows)
    assert len(merged) == 1
    assert merged[0]["source"] == "chinatax"  # 更高权威层为主记录
    assert merged[0]["provenance"]["ranks"] == {"shui5": 1, "chinatax": 3}
