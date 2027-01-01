#!/usr/bin/env python3
"""源内相关性分层与排序器（scripts.core.ranking）契约测试。

不含日期排序：相关性内部按五档分层（标题全词元/标题部分/字段全词元/字段部分/未命中）
逐层细化，同层按命中词元数 → 标题贴合度 → 账号分级 → 原始位次；
仅相关度排序：默认按 relevance，不含互动指标（reads/shares/favorites/likes/loves）分层。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.core import ranking as R  # noqa: E402


def _row(title, date="", **kw):
    d = {"title": title, "date": date}
    d.update(kw)
    return d


def test_query_terms_and_exact_hits():
    assert R.query_terms("增值税  留抵退税") == ["增值税", "留抵退税"]
    assert R.query_terms("") == []
    rows = [
        _row("增值税留抵退税政策"),
        _row("增值税政策解读"),
        _row("企业所得税汇算清缴"),
    ]
    assert R.exact_hits(rows, "增值税") == 2
    assert R.exact_hits(rows, "增值税 留抵退税") == 1
    assert R.exact_hits(rows, "") == 0


def test_relevance_band_and_tiers_five_layers():
    kw = "增值税 留抵退税"
    assert R.relevance_band(_row("增值税留抵退税新政"), kw) == 4
    assert R.relevance_tier(_row("增值税留抵退税新政"), kw) == "title_exact"
    assert R.relevance_band(_row("增值税新政"), kw) == 3
    assert R.relevance_tier(_row("增值税新政"), kw) == "title_partial"
    assert R.relevance_band(_row("关于退税的通知", snippet="增值税 留抵退税"), kw) == 2
    assert R.relevance_tier(_row("关于退税的通知", snippet="增值税 留抵退税"), kw) == "field_exact"
    assert R.relevance_band(_row("关于通知", snippet="增值税问答"), kw) == 1
    assert R.relevance_tier(_row("关于通知", snippet="增值税问答"), kw) == "field_partial"
    assert R.relevance_band(_row("物流企业税务风险点"), kw) == 0
    assert R.relevance_tier(_row("物流企业税务风险点"), kw) == "no_hit"
    assert R.relevance_band(_row("任意标题"), "") == 0
    assert R.relevance_tier(_row("任意标题"), "") == "no_hit"


def test_no_date_sort_and_no_date_tiebreak():
    assert "date" not in R.SORT_CHOICES and "date_asc" not in R.SORT_CHOICES
    rows = [
        _row("增值税问答", "2026-12-10"),
        _row("增值税政策解读", "2026-12-20"),
        _row("物流企业税务风险点", "2026-12-26"),
    ]
    out = R.rank_rows(rows, "增值税")
    assert [r["title"] for r in out] == ["增值税问答", "增值税政策解读", "物流企业税务风险点"]
    # 同一批行，日期整体翻转仍不改变排序 → 日期既不排序也不作 tie-break
    flipped = [dict(r, date="2020-01-01" if r["date"] == "2026-12-26" else "2027-12-31") for r in rows]
    assert [r["title"] for r in R.rank_rows(flipped, "增值税")] == [r["title"] for r in out]


def test_same_tier_hit_count_then_title_gap():
    rows = [
        _row("国家税务总局关于增值税征管有关事项的公告", "2026-12-20"),
        _row("增值税政策解读", "2026-12-20"),
        _row("增值税问答", "2026-12-25"),
    ]
    out = R.rank_rows(rows, "增值税")
    assert [r["title"] for r in out] == [
        "增值税问答",
        "增值税政策解读",
        "国家税务总局关于增值税征管有关事项的公告",
    ]
    # 多词元：标题命中词元数多者在同一分层内优先
    multi = [_row("增值税留抵退税政策"), _row("增值税一般政策"), _row("留抵退税问答")]
    out2 = R.rank_rows(multi, "增值税 留抵退税")
    assert out2[0]["title"] == "增值税留抵退税政策"
    assert out2[1]["title"] == "增值税一般政策"  # title_partial(1) > field_exact


def test_apply_rank_and_limit_ordered_preserves_upstream_order():
    """ordered=True 时仅去重与截断，保留上游官方顺序，不做本地相关性重排。"""
    data = {
        "rows": [
            {"title": "B 篇", "date": "2026-01-01"},
            {"title": "增值税政策解读", "date": "2026-01-02"},
            {"title": "A 篇", "date": "2026-01-03"},
        ],
        "warnings": [],
    }
    R.apply_rank_and_limit(data, "增值税", sort="relevance", n=0, ordered=True)
    assert [r["title"] for r in data["rows"]] == ["B 篇", "增值税政策解读", "A 篇"]
    assert data["candidates"] == 3
    assert data["truncation_loss"] == {"dropped": 0, "dropped_title_hits": 0}

    data2 = {
        "rows": [
            {"title": "B 篇", "date": "2026-01-01"},
            {"title": "增值税政策解读", "date": "2026-01-02"},
            {"title": "A 篇", "date": "2026-01-03"},
        ],
        "warnings": [],
    }
    R.apply_rank_and_limit(data2, "增值税", sort="relevance", n=2, ordered=True)
    assert [r["title"] for r in data2["rows"]] == ["B 篇", "增值税政策解读"]
    assert data2["truncation_loss"] == {"dropped": 1, "dropped_title_hits": 0}


def test_account_tier_only_tie_break():
    rows = [
        _row("增值税实务问答", "2026-12-20", account="某实务号", snippet="增值税"),
        _row("增值税政策解读", "2026-12-20", account="国家税务总局", snippet="增值税"),
        _row("物流企业税务风险点", "2026-12-26", account="国家税务总局", snippet="税务风险"),
    ]
    out = R.rank_rows(rows, "增值税")
    assert out[0]["title"] == "增值税政策解读"
    assert out[1]["title"] == "增值税实务问答"
    assert out[2]["title"] == "物流企业税务风险点"
    assert R.account_tier({"account": "国家税务总局"}) == "official"
    assert R.account_tier({"account": "第一财经"}) == "media"
    assert R.account_tier({"account": "某实务号"}) == "practice"
    assert R.account_tier({}) == "unknown"


def test_invalid_sort_rejected():
    for bad in ("reads", "shares", "favorites", "likes", "loves", "date", "date_asc", "bogus"):
        try:
            R.rank_rows([_row("增值税问答")], "增值税", sort=bad)
        except ValueError:
            continue
        raise AssertionError(f"非法 sort={bad!r} 应抛 ValueError")


def test_rank_rows_stable_and_no_mutation():
    rows = [_row("增值税问答", "2026-12-20"), _row("增值税政策解读", "2026-12-20")]
    snapshot = [dict(r) for r in rows]
    out = R.rank_rows(rows, "增值税")
    assert rows == snapshot
    assert out[0]["title"] == "增值税问答"  # 标题贴合度：剩余字符更少
    assert R.rank_rows(rows, "") == rows


def test_dedup_title_date():
    rows = [
        _row("增值税问答", "2026-12-20", url="a"),
        _row("增值税问答", "2026-12-20", url="b"),
        _row("增值税问答", "2026-12-21", url="c"),
    ]
    out = R.dedup_title_date(rows)
    assert len(out) == 2
    assert out[0]["url"] == "a" and out[1]["url"] == "c"


def test_apply_rank_and_limit_metrics():
    data = {
        "rows": [
            _row("物流企业税务风险点", "2026-12-26"),
            _row("增值税政策解读", "2026-12-20"),
            _row("增值税问答", "2026-12-25"),
            _row("增值税问答", "2026-12-25", url="dup"),
        ],
        "warnings": [],
    }
    R.apply_rank_and_limit(data, "增值税", sort="relevance", n=2)
    assert [r["title"] for r in data["rows"]] == ["增值税问答", "增值税政策解读"]
    assert data["candidates"] == 3
    assert data["exactHits"] == 2
    assert data["truncation_loss"] == {"dropped": 1, "dropped_title_hits": 0}
    assert data["sort"] == "relevance"
    assert any(w["code"] == "limit_cap" for w in data["warnings"])
    assert data["capped"] is True


def test_apply_rank_and_limit_no_truncation():
    data = {"rows": [_row("增值税问答", "2026-12-20")], "warnings": []}
    R.apply_rank_and_limit(data, "增值税", sort="relevance", n=0)
    assert data["truncation_loss"] == {"dropped": 0, "dropped_title_hits": 0}
    assert data["warnings"] == []
    assert data["capped"] is False


def test_highlight_tags_do_not_break_relevance():
    """站点逐字高亮标签不得把连续检索词打散（与聚合层 strip_html_tags_in_row 同口径）。"""
    rows = [
        _row("中华人民共和国环境保护税法", "2025-06-01"),
        _row("<span>增</span><span>值</span><span>税</span>法", "2024-12-25"),
    ]
    raw_titles = [r["title"] for r in rows]
    assert R.relevance_band(rows[1], ["增值税"]) == 4
    assert R.title_gap(rows[1], ["增值税"]) == 1
    assert R.relevance_band(rows[0], ["增值税"]) == 0
    assert R.exact_hits(rows, "增值税") == 1
    out = R.rank_rows(rows, "增值税")
    assert [r["title"] for r in out] == [rows[1]["title"], rows[0]["title"]]
    assert [r["title"] for r in rows] == raw_titles  # 打分不改写入参行
    data = {"rows": list(rows), "warnings": []}
    R.apply_rank_and_limit(data, "增值税", n=1)
    assert data["exactHits"] == 1
    assert data["rows"][0]["title"] == rows[1]["title"]


def test_highlight_tags_in_fields():
    row = _row("关于政策适用问题的公告", "2026-01-01",
               snippet="<span>增</span><span>值</span><span>税</span>小规模纳税人")
    assert R.relevance_band(row, ["增值税"]) == 2
    assert R.relevance_band(_row("无关公告", "2026-01-01"), ["增值税"]) == 0


