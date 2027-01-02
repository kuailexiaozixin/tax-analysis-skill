#!/usr/bin/env python3
"""跨源聚合与去重契约：归一化去重键、三层匹配、权威层保留、单源失败不阻塞。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch.web_bridge import FetchResult
spec = importlib.util.spec_from_file_location("aggregation_w", ROOT / "scripts" / "aggregate" / "aggregator.py")
W = importlib.util.module_from_spec(spec)
sys.modules["aggregation_w"] = W
spec.loader.exec_module(W)


def test_norm_doc_num():
    """文号归一：全角/半角括号、空格、六角括号统一为可比键。"""
    assert W.norm_doc_num("财税〔2019〕13号") == W.norm_doc_num("财税[2019]13号")
    assert W.norm_doc_num("财政部 税务总局公告2026年第28号") == W.norm_doc_num("财政部税务总局公告2026年第28号")


def test_norm_title():
    """标题归一：剥离私有区 U+E400–U+E4FF、去空白。"""
    assert W.norm_title("增值 税〔法〕\ue400解读") == "增值税〔法〕解读"


def test_dedup_key_url():
    """兜底键：完整 URL 含查询参数，仅去 fragment 与末尾斜杠。"""
    assert W.dedup_key_url("https://x.cn/a/b.html?sign=1&t=2#p") == W.dedup_key_url("https://x.cn/a/b.html?sign=1&t=2")
    assert W.dedup_key_url("https://x.cn/a/b.html?sign=1&t=2") != W.dedup_key_url("https://x.cn/a/b.html?sign=9&t=2")


def test_authority_rank():
    """权威层：T1 > T2 > T4；缺失层级按 source 补默认。"""
    assert W.authority_rank("T1") > W.authority_rank("T2") > W.authority_rank("T4")
    assert W.authority_for("flk") == "T1"
    assert W.authority_for("wechat") == "T4"


def test_merge_dedup_by_doc_num():
    """主键 doc_num 相同 → 合并，保留高权威层为主记录，provenance 记多源。"""
    a = {"source": "chinatax", "authority_tier": "T1", "title": "增值税法", "doc_num": "主席令第41号", "date": "2024-12-25", "url": "https://a.cn/1"}
    b = {"source": "wechat", "authority_tier": "T4", "title": "增值税法解读", "doc_num": "主席令第41号", "date": "2024-12-25", "url": "https://b.cn/2"}
    out = W.merge_rows([a, b])
    assert len(out) == 1
    assert out[0]["authority_tier"] == "T1"
    assert set(out[0]["provenance"]["sources"]) == {"chinatax", "wechat"}


def test_merge_by_title_dept_month():
    """副键：标题+机关+年月一致时合并（存疑保守：以互注形式保留）。"""
    a = {"source": "mof", "authority_tier": "T1", "title": "关于增值税的通知", "department": "财政部", "date": "2026-01-10", "url": "https://a.cn/x"}
    b = {"source": "ctaxnews", "authority_tier": "T2", "title": "关于增值税的通知", "department": "财政部", "date": "2026-01-15", "url": "https://b.cn/y"}
    out = W.merge_rows([a, b])
    assert len(out) == 1


def test_merge_keeps_distinct():
    """不同文号、不同标题、不同URL → 不合并。"""
    a = {"source": "chinatax", "authority_tier": "T1", "title": "增值税法", "date": "2024-12-25", "url": "https://a.cn/1"}
    b = {"source": "mof", "authority_tier": "T1", "title": "消费税法", "date": "2024-12-25", "url": "https://b.cn/2"}
    assert len(W.merge_rows([a, b])) == 2


def test_fetch_all_isolation(monkeypatch):
    """单源失败不阻塞其余源：mock fetch 返回一失败一成功。"""
    _force_shell(monkeypatch)
    calls = []
    import json as _json
    def fake_fetch(src, mode, *args, out=None, **kw):
        calls.append(src)
        if src == "wechat":
            return FetchResult(src, mode, 10, {"status": "shell_unavailable"})
        row = {"source": src, "title": "增值税"+src, "url": "https://x/"+src}
        if out:
            open(out, "w", encoding="utf-8").write(_json.dumps({"rows": [row]}))
        return FetchResult(src, mode, 0, {"status": "ok", "rows": [row]})
    # 用打桩验证聚合逻辑本身（不启动子进程）
    orig = W.fetch
    W.fetch = fake_fetch
    try:
        out = W.fetch_all("增值税", sources=["flk", "wechat"])
        assert out["ok_sources"] == ["flk"]
        assert out["failed_sources"] == ["wechat"]
        assert any(r["source"] == "flk" for r in out["rows"])
    finally:
        W.fetch = orig


def test_fetch_all_source_summary():
    """fetch_all 返回各源命中数汇总 source_summary。"""
    import json as _json
    def fake(src, mode, *args, out=None, **kw):
        rows = [{"source": src, "title": "增值税"+src+str(i), "url": "https://x/"+src+"/"+str(i)} for i in range(2)]
        if out:
            open(out, "w", encoding="utf-8").write(_json.dumps({"rows": rows}))
        return FetchResult(src, mode, 0, {"status": "ok", "rows": rows})
    old = W.fetch
    W.fetch = fake
    try:
        r = W.fetch_all("增值税", sources=["a", "b"])
        assert r["source_summary"] == {"a": 2, "b": 2}
    finally:
        W.fetch = old


def test_sort_rows_law_before_practice_and_by_hierarchy():
    """任务0：法律法规在前按层级降序；案例解读在后按权威性降序。"""
    rows = [
        {"source": "wechat", "authority_tier": "T4", "title": "公众号解读", "date": "2026-01-01"},
        {"source": "shui5", "authority_tier": "T4", "title": "实务问答", "date": "2026-01-01"},
        {"source": "ctaxnews", "authority_tier": "T2", "title": "中国税务报解读", "date": "2026-01-01"},
        {"source": "chinatax", "authority_tier": "T1", "title": "关于增值税的公告", "labels": ["税务规范性文件"], "date": "2026-01-01"},
        {"source": "chinatax", "authority_tier": "T1", "title": "税务部门规章", "labels": ["税务部门规章"], "date": "2026-01-01"},
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法", "date": "2024-12-25"},
        {"source": "mof", "authority_tier": "T1", "title": "中华人民共和国增值税法实施条例", "date": "2025-01-01"},
    ]
    out = W.sort_rows(rows)
    titles = [r["title"] for r in out]
    assert titles[:4] == ["中华人民共和国增值税法", "中华人民共和国增值税法实施条例", "税务部门规章", "关于增值税的公告"]
    assert titles[4] == "中国税务报解读"
    assert set(titles[5:]) == {"实务问答", "公众号解读"}


def test_fetch_all_has_no_result_limit():
    """任务0：聚合不设置条数上限，不向源传 -n，不截断合并结果。"""
    import inspect
    sig = inspect.signature(W.fetch_all)
    assert "n" not in sig.parameters


def test_dedup_url_keeps_query_params():
    """URL 兜底键保留查询参数：同路径不同文章不得误合并。"""
    a = {"source": "wechat", "title": "文章A", "url": "http://mp.weixin.qq.com/s?src=11&signature=AAA"}
    b = {"source": "wechat", "title": "文章B", "url": "http://mp.weixin.qq.com/s?src=11&signature=BBB"}
    assert W.dedup_key_url(a["url"]) != W.dedup_key_url(b["url"])
    out = W.merge_rows([a, b])
    assert len(out) == 2


def test_dedup_url_same_full_url_merges():
    """完整 URL 相同才合并。"""
    a = {"source": "wechat", "title": "文章A", "url": "http://mp.weixin.qq.com/s?src=11&signature=AAA#top"}
    b = {"source": "wechat", "title": "文章A", "url": "http://mp.weixin.qq.com/s?src=11&signature=AAA"}
    assert W.dedup_key_url(a["url"]) == W.dedup_key_url(b["url"])
    assert len(W.merge_rows([a, b])) == 1


# ---- 通用排序契约（不绑定具体检索词或具体法条）----

def test_relevance_requires_all_terms_present():
    """多词关键词要求全部词元共现；单字词元按标题命中计 2。"""
    assert W.relevance({"title": "alpha beta 规则", "source": "s"}, "alpha beta") == 2
    assert W.relevance({"title": "alpha 规则", "source": "s"}, "alpha beta") == 0
    assert W.relevance({"title": "beta 规则", "source": "s"}, "alpha beta") == 0
    assert W.relevance({"title": "alpha 规则", "source": "s"}, "alpha") == 2


def test_sort_relevance_precedes_block_and_hierarchy():
    """相关度是第一维：相关条目（法规或实务）整体先于无关条目，无关高层级法不霸顶。"""
    rows = [
        {"source": "flk", "authority_tier": "T1", "title": "无关上位法", "status": "有效", "date": "2026-01-01"},
        {"source": "shui5", "authority_tier": "T4", "title": "alpha beta 实务解读", "date": "2026-01-01"},
        {"source": "chinatax", "authority_tier": "T1", "title": "alpha beta 公告", "status": "有效", "date": "2026-01-01"},
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="alpha beta")]
    assert out == ["alpha beta 公告", "alpha beta 实务解读", "无关上位法"]


def test_sort_relevant_law_by_status_hierarchy_then_date():
    """相关法规内：现行有效优先 → 层级降序 → 同级日期新到旧。"""
    rows = [
        {"source": "flk", "authority_tier": "T1", "title": "alpha beta 旧法", "status": "已废止", "date": "2026-01-01"},
        {"source": "chinatax", "authority_tier": "T1", "title": "alpha beta 规章", "status": "有效", "date": "2025-01-01", "labels": ["税务部门规章"]},
        {"source": "flk", "authority_tier": "T1", "title": "alpha beta 法律", "status": "有效", "date": "2024-01-01"},
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="alpha beta")]
    assert out == ["alpha beta 法律", "alpha beta 规章", "alpha beta 旧法"]


def test_sort_raw_and_normalized_statuses_in_the_same_buckets():
    rows = [
        {"source": "chinatax", "status_raw": "全文废止", "date": "2026-01-04"},
        {"source": "chinatax", "status_raw": "站点自定义标注", "date": "2026-01-03"},
        {"source": "chinatax", "status_raw": "条款废止", "date": "2026-01-02"},
        {"source": "chinatax", "status": "revised", "date": "2026-01-01"},
    ]
    assert W.sort_rows(rows) == [rows[2], rows[3], rows[1], rows[0]]


def test_sort_practice_by_authority_then_date():
    """相关实务内：权威性降序，同级日期新到旧。"""
    rows = [
        {"source": "wechat", "authority_tier": "T4", "title": "alpha beta 公众号", "date": "2026-01-01"},
        {"source": "ctaxnews", "authority_tier": "T2", "title": "alpha beta 官媒", "date": "2025-01-01"},
        {"source": "shui5", "authority_tier": "T4", "title": "alpha beta 实务", "date": "2026-02-01"},
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="alpha beta")]
    assert out == ["alpha beta 官媒", "alpha beta 实务", "alpha beta 公众号"]


def test_sort_partial_term_beats_unrelated_high_level_law():
    """多词关键词下，命中一个词元的半相关件须排到未命中的高层级无关法之前（chinatax 70 条实况）。

    二值化相关度会把「只命中个人所得税（1/2 词元）」的公告与「零命中的环保税法」同档，
    退化成纯层级+日期排序，让无关高层级法霸顶；按命中词元数分级后，半相关稳排到无关前。"""
    rows = [
        {"source": "chinatax", "authority_tier": "T1", "title": "个人所得税综合所得汇算清缴管理办法",
         "status": "有效", "date": "2025-01-01", "labels": ["税务部门规章"]},
        {"source": "chinatax", "authority_tier": "T1", "title": "中华人民共和国环境保护税法",
         "status": "有效", "date": "2025-06-01"},
        {"source": "chinatax", "authority_tier": "T1", "title": "关于离岸信托个人所得税有关征管问题的公告",
         "status": "有效", "date": "2026-09-15"},
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="离岸信托 个人所得税")]
    assert out[0] == "关于离岸信托个人所得税有关征管问题的公告", out
    assert out.index("中华人民共和国环境保护税法") == 2, out


def test_sort_vat_implementation_not_pushed_below_high_flk_score_announcement():
    """搜「增值税」：flk 站点分（0..N 量纲）不得把层级 6 的实施条例挤出靠前位。

    相关度仅作门槛（相关>无关）；相关块内主序交还结构层级（母法7>实施条例6>公告/办法），
    低层级但 flk 文本分更高的公告不得靠站点分跨层级霸榜（对标 Web 实况：实施条例排到第二页）。
    """
    rows = [
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法",
         "date": "2024-12-25", "status": "有效", "doc_num": "主席令第41号", "score": 9.0},
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法实施条例",
         "date": "2026-01-01", "status": "有效", "doc_num": "国务院令第826号", "score": 4.0},
        {"source": "flk", "authority_tier": "T1", "title": "国家税务总局关于增值税优惠政策公告",
         "date": "2025-06-01", "status": "有效", "doc_num": "国家税务总局公告2025年第9号", "score": 8.0},
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="增值税")]
    impl = out.index("中华人民共和国增值税法实施条例")
    ann = out.index("国家税务总局关于增值税优惠政策公告")
    assert impl < ann, f"实施条例(层级6)被更高 flk 分的公告(层级3)压到其后: {out}"


def test_sort_vat_implementation_exactly_second_after_parent_law():
    """搜「增值税」：实施条例恰好第 2、紧随母法（硬契约，非"不被挤出"）。

    相关且现行件内主序交还结构层级：母法（法律，层级7）第 1、实施条例（行政法规，层级6）第 2，
    其后才是低层级的公告/办法（层级≤3）与实务。即便高 flk 站点分的低层级件存在，也不得插入前二。"""
    rows = [
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法",
         "date": "2024-12-25", "status": "有效", "doc_num": "主席令第41号", "score": 9.0},
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法实施条例",
         "date": "2026-01-01", "status": "有效", "doc_num": "国务院令第826号", "score": 4.0},
        {"source": "flk", "authority_tier": "T1", "title": "国家税务总局关于增值税优惠政策公告",
         "date": "2025-06-01", "status": "有效", "doc_num": "国家税务总局公告2025年第9号", "score": 8.0},
        {"source": "chinatax", "authority_tier": "T1", "title": "增值税一般纳税人登记管理办法",
         "date": "2026-03-01", "status": "有效", "doc_num": "国家税务总局令第43号"},
        {"source": "wechat", "authority_tier": "T4", "title": "增值税法相关政策即问即答", "date": "2026-02-10"},
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="增值税")]
    assert out[0] == "中华人民共和国增值税法", out
    assert out[1] == "中华人民共和国增值税法实施条例", out


def test_relevance_tiers_and_flk_score_passthrough():
    """相关度档位：flk 行透传站点 score；非 flk 行标题精确 > 文号/栏目命中 > 未命中。"""
    assert W.relevance({"title": "增值税法", "source": "flk", "score": 3.0}, "增值税") == 3
    assert W.relevance({"title": "增值税法", "source": "flk", "score": 1.0}, "增值税") == 1
    assert W.relevance({"title": "增值税暂行条例实施细则", "source": "flk"}, "增值税") == 2
    assert W.relevance({"title": "其他", "doc_num": "财税[2016]36号", "label": "增值税", "source": "chinatax"}, "增值税") == 1
    assert W.relevance({"title": "信托法"}, "增值税") == 0
    assert W.relevance({"title": "信托法"}, "") == 0  # 无关键词时不评分
    flk_rows = [
        {"source": "flk", "authority_tier": "T1", "title": "A", "publishDate": "2020-01-01"},
        {"source": "flk", "authority_tier": "T1", "title": "B", "publishDate": "2021-01-01", "score": 2.0},
        {"source": "flk", "authority_tier": "T1", "title": "C", "publishDate": "2019-01-01", "score": 5.0},
    ]
    assert [r["title"] for r in W.sort_rows(flk_rows, keyword="增值税")] == ["C", "B", "A"]


def test_merge_by_title_month_when_no_doc_num():
    """无文号时，同标题+同年月（部门不同）也合并（mof 行 doc_no 恒空、部门字段跨源不一致）。"""
    a = {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法",
         "authority": "全国人民代表大会常务委员会", "publishDate": "2024-12-25",
         "detailUrl": "https://flk.npc.gov.cn/detail.html?id=1", "status": "有效"}
    b = {"source": "mof", "authority_tier": "T1", "title": "中华人民共和国增值税法",
         "department": "税政司", "doc_no": "", "date": "2024-12-25",
         "url": "https://szs.mof.gov.cn/t20241225_1.htm", "status": "unknown"}
    out = W.merge_rows([a, b])
    assert len(out) == 1, [r["title"] for r in out]
    assert set(out[0]["provenance"]["sources"]) == {"flk", "mof"}


def test_merge_title_month_guards():
    """ttm 键边界：异年月不合并；短标题不合并；有文号的行不走 ttm（以文号主键为准）。"""
    base = {"title": "关于增值税征管的通知", "publishDate": "2024-12-25",
            "detailUrl": "https://flk.npc.gov.cn/detail.html?id=9", "source": "flk", "authority_tier": "T1"}
    other_month = dict(base, source="mof", department="税政司", doc_no="",
                       date="2025-01-05", url="https://szs.mof.gov.cn/t20250105_9.htm", publishDate=None)
    assert len(W.merge_rows([dict(base), other_month])) == 2, "非顶层法异年月不得合并"
    short_a = {"source": "flk", "authority_tier": "T1", "title": "通知", "publishDate": "2024-12-01",
               "detailUrl": "https://flk.npc.gov.cn/detail.html?id=1"}
    short_b = {"source": "mof", "authority_tier": "T1", "title": "通知", "department": "税政司",
               "doc_no": "", "date": "2024-12-02", "url": "https://szs.mof.gov.cn/t20241202_1.htm"}
    assert len(W.merge_rows([short_a, short_b])) == 2, "短标题跨源不得合并"
    doc_a = {"source": "flk", "authority_tier": "T1", "title": "通知甲", "doc_num": "财税[2024]1号",
             "publishDate": "2024-12-01", "detailUrl": "https://flk.npc.gov.cn/detail.html?id=2"}
    doc_b = {"source": "mof", "authority_tier": "T1", "title": "通知甲", "department": "税政司",
             "doc_no": "财税[2024]2号", "date": "2024-12-02", "url": "https://szs.mof.gov.cn/t20241202_2.htm"}
    assert len(W.merge_rows([doc_a, doc_b])) == 2, "文号不同的行不得因同标题同月合并"


def test_strip_highlight_tags_from_row_fields():
    """各源站点高亮 <span> 标签须剥除：标题/摘要/文号里的标签碎片不得参与相关度/去重/展示。

    chinatax 接口标题如「中华人民共和国<span>增</span><span>值</span><span>税</span>法」——逐字被标签夹碎，
    不剥除会使「增值税」标题命中判不中（相关度/贴合度被低估、母法被派生件压制），且跨源去重键错乱。"""
    row = {"source": "chinatax", "title": "中华人民共和国<span>增</span><span>值</span><span>税</span>法",
           "snippet": "缴纳<span>增值税</span>的单位和个人", "doc_no": "主席令第<span>41</span>号"}
    W.strip_html_tags_in_row(row)
    assert row["title"] == "中华人民共和国增值税法", row["title"]
    assert row["snippet"] == "缴纳增值税的单位和个人", row["snippet"]
    assert row["doc_no"] == "主席令第41号", row["doc_no"]
    # 幂等：已清洗行再洗不变
    W.strip_html_tags_in_row(row)
    assert row["title"] == "中华人民共和国增值税法"


def test_fetch_all_strips_tags_before_sort_and_merge(monkeypatch):
    """聚合取数后、排序与合并前必须清洗行字段：被标签夹碎的母法标题须能命中关键词并压过派生件。"""
    _force_shell(monkeypatch)
    import json as _json
    def fake_fetch(src, mode, *args, out=None, **kw):
        rows = {
            "flk": [
                {"source": "flk", "title": "中华人民共和国增值税法实施条例",
                 "date": "2026-01-01", "status": "有效", "doc_num": "国务院令第826号", "score": 4.0},
            ],
            "chinatax": [
                {"source": "chinatax", "title": "中华人民共和国<span>增</span><span>值</span><span>税</span>法",
                 "date": "2024-12-25", "status": "valid", "doc_num": "主席令第41号"},
            ],
        }.get(src, [])
        if out:
            Path(out).write_text(_json.dumps({"rows": rows}), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(W, "fetch", fake_fetch)
    res = W.fetch_all("增值税", sources=["flk", "chinatax"])
    titles = [r["title"] for r in res["rows"]]
    # 母法（清洗后标题命中）须先于派生件（实施条例）
    assert titles[0] == "中华人民共和国增值税法", titles
    assert titles[1] == "中华人民共和国增值税法实施条例", titles
    # 输出行字段无残留标签
    for r in res["rows"]:
        assert "<span>" not in str(r.get("title") or ""), r


def test_top_level_law_merges_across_sources_ignore_date():
    """顶层立法（中华人民共和国…法/条例）同名必为同文：各发布平台机关署名与转载年月常不一致，
    无文号时仍须跨源合并（去重实证：企业所得税法在 chinatax/flk/wechat 三源各一条未合并）。"""
    rows = [
        {"source": "chinatax", "authority_tier": "T1", "title": "中华人民共和国企业所得税法",
         "date": "2017-02-24", "url": "https://a.cn/1"},
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国企业所得税法",
         "publishDate": "2018-12-31", "detailUrl": "https://flk.npc.gov.cn/detail.html?id=2", "status": "有效"},
        {"source": "wechat", "authority_tier": "T4", "title": "中华人民共和国企业所得税法",
         "date": "2026-07-01", "url": "https://mp.weixin.qq.com/s?signature=x"},
    ]
    out = W.merge_rows(rows)
    assert len(out) == 1, [r["title"] for r in out]
    assert set(out[0]["provenance"]["sources"]) == {"chinatax", "flk", "wechat"}
    # 顶层实施条例（行政法规）同样跨源合并
    reg = [
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法实施条例",
         "publishDate": "2026-01-01", "detailUrl": "https://flk.npc.gov.cn/detail.html?id=3"},
        {"source": "mof", "authority_tier": "T1", "title": "中华人民共和国增值税法实施条例",
         "department": "税政司", "date": "2025-11-20", "url": "https://szs.mof.gov.cn/t20251120_1.htm"},
    ]
    assert len(W.merge_rows(reg)) == 1
    # 有文号的同名文件不得被纯标题键误合（异文号必为异文）
    diff_doc = [
        {"source": "flk", "authority_tier": "T1", "title": "关于增值税的通知", "doc_num": "财税[2024]1号",
         "publishDate": "2024-12-01", "detailUrl": "https://flk.npc.gov.cn/detail.html?id=4"},
        {"source": "mof", "authority_tier": "T1", "title": "关于增值税的通知", "doc_no": "财税[2024]2号",
         "date": "2024-12-02", "url": "https://szs.mof.gov.cn/t20241202_2.htm"},
    ]
    assert len(W.merge_rows(diff_doc)) == 2


def test_fetch_all_passes_relevance_sort_to_flk(monkeypatch):
    """聚合回退子进程调 flk 时显式要相关度排序（flk CLI 支持 --sort relevance）。"""
    _force_shell(monkeypatch)
    import json as _json
    calls = []

    def fake_fetch(src, mode, *args, out=None, **kw):
        calls.append((src, mode, args))
        if out:
            Path(out).write_text(_json.dumps({"rows": []}), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(W, "fetch", fake_fetch)
    W.fetch_all("增值税", sources=["flk"])
    assert calls and "--sort" in calls[0][2] and "relevance" in calls[0][2]


def test_fetch_all_ranks_related_law_before_unrelated_high_level_law(monkeypatch):
    """聚合结果必须按关键词相关度排序：相关法先于无关高层级法（对标 Web 实况：环保法压在增值税法之前）。

    病根：fetch_all 调 sort_rows 时漏传 keyword，terms 为空致相关度全部退化，排序退成纯层级+日期。
    修复后：标题命中的增值税法(rel=2) 须排到无关的环保税法(rel=0) 之前。
    """
    _force_shell(monkeypatch)
    import json as _json
    rows_by_src = {
        "chinatax": [
            {"source": "chinatax", "authority_tier": "T1", "title": "中华人民共和国环境保护税法",
             "status": "有效", "date": "2025-06-01", "url": "https://a.cn/1"},
            {"source": "chinatax", "authority_tier": "T1", "title": "中华人民共和国增值税法",
             "status": "有效", "date": "2024-12-25", "url": "https://a.cn/2"},
        ],
    }

    def fake_fetch(src, mode, *args, out=None, **kw):
        if out:
            Path(out).write_text(_json.dumps({"rows": rows_by_src.get(src, [])}), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(W, "fetch", fake_fetch)
    res = W.fetch_all("增值税", sources=["chinatax"])
    titles = [r["title"] for r in res["rows"]]
    assert titles[0] == "中华人民共和国增值税法", f"相关法未排最前: {titles[:4]}"
    assert titles[1] == "中华人民共和国环境保护税法", titles[:4]


def test_title_exactness_precedes_derivative_title():
    """通用相关度：标题越贴合检索词越靠前，短标题母法先于带派生后缀的条例。"""
    rows = [
        {"source": "flk", "authority_tier": "T1", "title": "alpha beta 法实施条例",
         "status": "有效", "date": "2026-01-01"},
        {"source": "flk", "authority_tier": "T1", "title": "关于 alpha beta 若干政策问题的公告",
         "status": "有效", "date": "2026-02-01"},
        {"source": "flk", "authority_tier": "T1", "title": "alpha beta 法",
         "status": "有效", "date": "2024-01-01"},
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="alpha beta")]
    assert out == ["alpha beta 法", "alpha beta 法实施条例", "关于 alpha beta 若干政策问题的公告"]


def test_revised_law_still_outranks_effective_regulation():
    """修订后的现行法仍具最高效力，不因「已修改」标注而低于现行有效下位法。"""
    rows = [
        {"source": "flk", "authority_tier": "T1", "title": "alpha beta 法实施条例",
         "status": "现行有效", "date": "2026-01-01"},
        {"source": "flk", "authority_tier": "T1", "title": "alpha beta 法",
         "status": "已修改", "date": "2018-01-01"},
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="alpha beta")]
    assert out == ["alpha beta 法", "alpha beta 法实施条例"]


def test_repealed_row_goes_after_valid():
    """已废止条目排在现行条目之后（通用时效门限）。"""
    rows = [
        {"source": "flk", "authority_tier": "T1", "title": "alpha beta 法暂行条例",
         "status": "已废止", "date": "2026-01-01"},
        {"source": "flk", "authority_tier": "T1", "title": "alpha beta 法",
         "status": "现行有效", "date": "2018-01-01"},
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="alpha beta")]
    assert out == ["alpha beta 法", "alpha beta 法暂行条例"]


def test_relevance_band_dominates_law_priority():
    """第一维是五档相关性分层：高相关实务解读必须排在低相关法规之前。

    法规优先仅在同档内生效，不许「仅摘要沾边」的法规压过「标题直接命中」的实务。
    """
    rows = [
        {"source": "chinatax", "authority_tier": "T1", "title": "关于税收征管有关问题的公告",
         "snippet": "个人所得税", "status": "有效", "date": "2026-12-01"},  # band 1 字段部分
        {"source": "flk", "authority_tier": "T1", "title": "关于税收政策适用问题的通知",
         "snippet": "离岸信托 个人所得税", "status": "有效", "date": "2026-11-01"},  # band 2 字段全命中
        {"source": "wechat", "authority_tier": "T4", "title": "个人所得税汇算清缴实务问答",
         "date": "2026-01-01"},  # band 3 标题部分
        {"source": "shui5", "authority_tier": "T4", "title": "离岸信托个人所得税实务解读",
         "date": "2026-01-01"},  # band 4 标题全命中
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="离岸信托 个人所得税")]
    assert out == [
        "离岸信托个人所得税实务解读",
        "个人所得税汇算清缴实务问答",
        "关于税收政策适用问题的通知",
        "关于税收征管有关问题的公告",
    ]


def test_law_precedes_practice_within_same_relevance_band():
    """同一相关性档位内，法律法规优先于实务解读。"""
    rows = [
        {"source": "wechat", "authority_tier": "T4", "title": "增值税实务解读", "date": "2026-12-01"},
        {"source": "shui5", "authority_tier": "T4", "title": "增值税实务问答", "date": "2026-12-02"},
        {"source": "chinatax", "authority_tier": "T1", "title": "增值税政策公告",
         "status": "有效", "date": "2025-01-01"},
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法",
         "status": "有效", "date": "2024-12-25"},
    ]
    out = [r["title"] for r in W.sort_rows(rows, keyword="增值税")]
    assert out[:2] == ["中华人民共和国增值税法", "增值税政策公告"], out
    assert set(out[2:]) == {"增值税实务解读", "增值税实务问答"}


def test_fetch_all_zero_confirmed_counts_as_ok(monkeypatch):
    """上游应答 0 条（empty_confirmed）：记入 ok_sources 与 0 计数，不进未取到。"""
    _force_shell(monkeypatch)
    import json as _json

    def fake(src, mode, *args, out=None, **kw):
        if src == "ctaxnews":
            if out:
                open(out, "w", encoding="utf-8").write(
                    _json.dumps({"status": "empty_confirmed", "rows": []}))
            return FetchResult(src, mode, 0, {"status": "empty_confirmed", "rows": []})
        row = {"source": src, "title": "消费税" + src, "url": "https://x/" + src}
        if out:
            open(out, "w", encoding="utf-8").write(_json.dumps({"rows": [row]}))
        return FetchResult(src, mode, 0, {"status": "ok", "rows": [row]})

    old = W.fetch
    W.fetch = fake
    try:
        r = W.fetch_all("消费税征收环节", sources=["flk", "ctaxnews"])
        assert r["ok_sources"] == ["flk", "ctaxnews"]
        assert r["failed_sources"] == []
        assert r["source_summary"] == {"flk": 1, "ctaxnews": 0}
    finally:
        W.fetch = old


def _force_shell(monkeypatch):
    """令纯 HTTP 快通道报告不可用，使既有子进程路径用例保持隔离可测。"""
    monkeypatch.setattr(W.FH, "fetch_source_confirmed", lambda kw, src, f=None: ([], False))


def test_fetch_all_prefers_pure_http_over_shell(monkeypatch):
    """默认聚合优先走零壳纯 HTTP：子进程不得被调用，行仍带来源/权威层/秩次。"""
    seen = []

    def fake_http(kw, src, f=None):
        seen.append((kw, src, f))
        title = "关于碳排放权交易等适用增值税政策的执行口径" if src == "chinatax" else "碳排放权交易管理暂行条例"
        return [{"source": src, "title": title, "url": "https://x/" + src}], True

    def boom(*a, **k):
        raise AssertionError("HTTP 已应答时不应回退子进程")

    monkeypatch.setattr(W.FH, "fetch_source_confirmed", fake_http)
    monkeypatch.setattr(W, "fetch", boom)
    res = W.fetch_all("碳排放权交易", sources=["chinatax", "flk"], filters={"scope": "title"})
    assert res["ok_sources"] == ["chinatax", "flk"] and res["failed_sources"] == []
    assert res["source_summary"] == {"chinatax": 1, "flk": 1}
    assert {(r["source"], r["authority_tier"]) for r in res["rows"]} == {("chinatax", "T1"), ("flk", "T1")}
    assert all(r["provenance"]["ranks"][r["source"]] == 1 for r in res["rows"])
    assert [s[2] for s in seen] == [{"scope": "title"}] * 2


def test_fetch_all_http_empty_confirmed_skips_shell(monkeypatch):
    """纯 HTTP 上游明确 0 条：记 ok 与 0 计数占位，不再回退子进程。"""
    monkeypatch.setattr(W.FH, "fetch_source_confirmed", lambda kw, src, f=None: ([], True))
    monkeypatch.setattr(W, "fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应回退")))
    res = W.fetch_all("碳排放权交易", sources=["ctaxnews"])
    assert res["ok_sources"] == ["ctaxnews"] and res["source_summary"] == {"ctaxnews": 0}
    assert res["failed_sources"] == []


def test_fetch_all_falls_back_to_shell_when_http_channel_unavailable(monkeypatch):
    """纯 HTTP 通道不可用（无壳/请求异常/节流）时单源回退子进程，不拖累其余源。"""
    import json as _json

    def fake_http(kw, src, f=None):
        return ([], src == "chinatax")

    def fake_shell(src, mode, *args, out=None, **kw):
        row = {"source": src, "title": "碳排放权交易管理暂行条例", "url": "https://x/" + src}
        if out:
            Path(out).write_text(_json.dumps({"status": "ok", "rows": [row]}), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(W.FH, "fetch_source_confirmed", fake_http)
    monkeypatch.setattr(W, "fetch", fake_shell)
    res = W.fetch_all("碳排放权交易", sources=["chinatax", "flk"])
    assert res["ok_sources"] == ["chinatax", "flk"]
    assert res["source_summary"] == {"chinatax": 0, "flk": 1}
    assert res["rows"][0]["source"] == "flk"
