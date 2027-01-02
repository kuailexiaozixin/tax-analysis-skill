#!/usr/bin/env python3
"""阶段三证据工程化 TDD 契约（先红后绿：每个测试捕获一类具体缺陷）。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.aggregate import evidence as E  # noqa: E402


def _source(doc_no: str, snippet: str, **kw) -> dict:
    row = {"uid": "chinatax:x", "source": "chinatax", "authority_tier": "T1",
           "title": kw.pop("title", "关于税收政策的公告"), "doc_no": doc_no,
           "doc_no_norm": doc_no, "snippet": snippet, "status": kw.pop("status", "valid"),
           "url": kw.pop("url", "https://fgk.chinatax.gov.cn/c1/content.html"),
           "date": "2023-01-01", "fetched_at": "2027-01-01T20:00:00+08:00"}
    row.update(kw)
    return row


def _draft(**kw) -> str:
    parts = ["结论：小微企业贷款利息免征增值税。",
             "依据：财政部 税务总局公告2023年第16号第一条。",
             "限制条件：仅适用于金融机构向小型企业、微型企业发放小额贷款。",
             "来源：国家税务总局政策法规库，取证时间 2027-01-01。"]
    parts = [p for p in parts if not kw.get("omit") or not any(k in p for k in kw["omit"])]
    return kw.get("extra", "") + "\n".join(parts)


def test_cjk_bigrams_and_bm25_rank_relevant_tax_article():
    passages = [
        "第一条 在中华人民共和国境内销售货物或者加工、修理修配劳务，销售服务、无形资产、不动产以及进口货物的单位和个人，为增值税的纳税人，应当依照本条例规定缴纳增值税。",
        "第二十条 增值税由税务机关征收，进口货物的增值税由海关代征。个人携带或者邮寄进境自用物品的增值税，连同关税一并计征。",
        "关于金融机构小微企业贷款利息收入免征增值税政策的公告 财政部 税务总局公告2023年第16号 第一条 对金融机构向小型企业、微型企业发放小额贷款取得的利息收入，免征增值税。",
        "国家税务总局关于优化企业所得税预缴纳税申报有关事项的公告 2025年第17号 一、纳税人预缴申报时，应在A200000表附报事项明细行次选择填报。",
        "资产损失税前扣除管理办法 国家税务总局公告2011年第25号 企业发生的资产损失，应按规定的程序和要求向主管税务机关申报后方能在税前扣除。",
    ]
    scores = E._bm25_scores("小微企业贷款利息免征增值税", passages)
    assert len(scores) == 5
    assert scores[2] > 10 and scores[2] > max(scores[0], scores[1], scores[3], scores[4]) * 5
    assert E._tokenize("小微企业")[0] == "小微"


def test_bm25_empty_passages_returns_empty():
    assert E._bm25_scores("增值税", []) == []
    assert E._bm25_scores("", ["增值税"]) == [0.0]


def test_select_evidence_relative_threshold_keeps_only_relevant_row():
    """显式高阈值只留直接命中块；默认低阈值行为由下一条测试覆盖。"""
    sources = [
        _source("", "第一条 在中华人民共和国境内销售货物或者加工、修理修配劳务，销售服务、无形资产、不动产以及进口货物的单位和个人，为增值税的纳税人，应当依照本条例规定缴纳增值税。"),
        _source("", "第二十条 增值税由税务机关征收，进口货物的增值税由海关代征。"),
        _source("财政部 税务总局公告2023年第16号", "第一条 对金融机构向小型企业、微型企业发放小额贷款取得的利息收入，免征增值税。"),
        _source("国家税务总局公告2025年第17号", "一、纳税人预缴申报时，应在A200000表附报事项明细行次选择填报。"),
        _source("国家税务总局公告2011年第25号", "企业发生的资产损失，应按规定的程序和要求向主管税务机关申报后方能在税前扣除。"),
    ]
    out = E.select_evidence("小微企业贷款利息免征增值税", sources, relative_threshold=0.5)
    assert out["reason_code"] is None
    assert out["selected_chunks"] == 1
    assert out["rows"][0]["doc_no"] == "财政部 税务总局公告2023年第16号"
    assert out["selected"][0]["score"] > 0


def test_select_evidence_reason_codes_and_receipt_has_no_body():
    assert E.select_evidence("增值税", [])["reason_code"] == "NO_DOCUMENTS"
    assert E.select_evidence("增值税", [_source("", "   ", title="")])["reason_code"] == "NO_CONTENT"
    out = E.select_evidence("离岸信托", [_source("", "增值税由税务机关征收")])
    assert out["reason_code"] == "NO_CHUNKS_SELECTED"
    assert out["rows"] == []
    hit = E.select_evidence("小微企业贷款", [_source("财政部 税务总局公告2023年第16号", "金融机构向小微企业发放小额贷款取得的利息收入免征增值税")])
    receipt = str(hit["selected"])
    assert "小微" not in receipt and "利息收入" not in receipt
    assert set(hit["selected"][0]) == {"uid", "doc_no", "no", "anchor", "rank", "start", "length", "score"}


def test_select_evidence_splits_article_body_with_anchors():
    body = "第一条 纳税人销售货物应当缴纳增值税。\n第二条 小型微利企业减免企业所得税。"
    out = E.select_evidence("小型微利企业减免企业所得税", [_source("", "", body=body)])
    assert out["candidate_chunks"] == 2
    assert out["rows"][0]["no"] == "第二条" and out["rows"][0]["anchor"] == "sec-2"


def test_audit_citations_detects_hallucinated_and_normalized_doc_no():
    sources = [_source("财政部 税务总局公告2023年第16号", "小微企业贷款利息免征增值税")]
    draft = _draft(extra="幻觉依据：财政部税务总局公告2023年第999号。")
    out = E.audit_citations(draft, sources)
    assert "财政部 税务总局公告2023年第16号" in out["verified_doc_nos"]
    assert any("999" in x for x in out["unverified_doc_nos"])
    assert out["verification_rate"] < 1.0


def test_audit_citations_normalizes_protocol_case_fragment_and_utm():
    sources = [_source("财政部 税务总局公告2023年第16号", "小微企业",
                       url="http://FGK.chinatax.gov.cn/c1/content.html")]
    draft = _draft(extra="详见 [公告](https://fgk.chinatax.gov.cn/c1/content.html?utm_source=x#top)"
                         "与 [伪造](https://fgk.chinatax.gov.cn/fake/999.html)。")
    out = E.audit_citations(draft, sources)
    assert "https://fgk.chinatax.gov.cn/c1/content.html?utm_source=x#top" in out["verified_urls"]
    assert "https://fgk.chinatax.gov.cn/fake/999.html" in out["unverified_urls"]
    assert out["uncited_sources"] == []


def test_audit_citations_ignores_code_blocks_and_reports_uncited_sources():
    sources = [_source("财政部 税务总局公告2023年第16号", "小微企业"),
               _source("国家税务总局公告2025年第17号", "预缴申报")]
    draft = _draft(extra="```\n财政部税务总局公告2023年第999号\n```\n`inline code`\n")
    out = E.audit_citations(draft, sources)
    assert out["unverified_doc_nos"] == []
    assert "国家税务总局公告2025年第17号" in out["uncited_sources"]


def test_publication_errors_imposes_no_structure_ceiling_and_binds_citations():
    """交付层不设结构上限：缺任意"要件"不再报错，稿子由分析端按体裁自定骨架。"""
    sources = [_source("财政部 税务总局公告2023年第16号", "小微企业")]
    assert E.publication_errors(_draft(), sources) == []
    for omit in (("结论",), ("依据",), ("限制条件",), ("来源",)):
        errs = E.publication_errors(_draft(omit=omit), sources)
        assert not any("交付要件" in e for e in errs), (omit, errs)
    errs = E.publication_errors(_draft(extra="财政部税务总局公告2023年第999号"), sources)
    assert any("999" in e for e in errs)


def test_publication_errors_rejects_repealed_or_not_yet_effective_basis():
    sources = [_source("财政部 税务总局公告2023年第16号", "小微企业", status="repealed")]
    errs = E.publication_errors(_draft(), sources)
    assert any("已废止" in e or "尚未生效" in e for e in errs)


def test_bounded_review_state_stops_at_limit():
    state = E.review_state({})
    assert state["round"] == 1 and state["stop_reason"] is None
    state = E.review_state(state)
    assert state["round"] == 2 and state["stop_reason"] is None
    state = E.review_state(state)
    assert state["round"] == 2 and state["stop_reason"] == "round_limit"
    done = E.review_state({"round": 1}, passed=True)
    assert done["stop_reason"] == "passed"
    stopped = E.review_state({"round": 1, "targeted_retries": 3, "stop_reason": None},
                             targeted_retry=True)
    assert stopped["targeted_retries"] == 3 and stopped["stop_reason"] == "retry_limit"


def test_abstain_on_no_usable_evidence_only_for_empty_reasons():
    out = E.abstain("NO_CHUNKS_SELECTED", "小微企业贷款利息免征增值税")
    assert "小微企业贷款利息免征增值税" in out and "缺口清单" in out
    assert "结论：" not in out
    assert E.abstain(None, "增值税") == ""
    assert E.abstain("other", "增值税") == ""


def test_assertion_basis_binds_each_citation_to_doc_no_and_article():
    sources = [_source("财政部 税务总局公告2023年第16号", "小微企业"),
               _source("国家税务总局公告2025年第17号", "预缴申报")]
    assert E.publication_errors(_draft(), sources) == []
    missing_article = _draft().replace("第一条。", "。")
    assert any("条文" in e for e in E.publication_errors(missing_article, sources))
    missing_doc = _draft().replace("财政部 税务总局公告2023年第16号", "")
    assert any("文号" in e for e in E.publication_errors(missing_doc, sources))
    two_lines = _draft().replace(
        "依据：财政部 税务总局公告2023年第16号第一条。",
        "依据：财政部 税务总局公告2023年第16号第一条；国家税务总局公告2025年第17号。")
    assert any("国家税务总局公告2025年第17号" in e for e in E.publication_errors(two_lines, sources))


def test_delivery_layer_has_no_structural_ceiling_or_shape_api():
    """交付层零结构约束：任意章节骨架、任意篇幅的稿子不产生结构类错误；旧装配 API 已移除。"""
    deep_report = (
        "# 某文件解读报告\n\n"
        "## 一、问题定性\n该文件为部门规章修订，属政策衔接清理。\n\n"
        "## 二、税要素解剖\n纳税人、课税对象、计税依据、税率、纳税义务发生时间逐项拆解。\n\n"
        "## 三、历史沿革\n自1993年156号文以来的演变对照。\n\n"
        "## 四、立法意图与设计原理\n衔接2027年征收环节调整。\n\n"
        "## 五、争议与疑难点\n口径差异如实列示。\n\n"
        "## 六、案例分析\n未检索到类案，如实说明。\n\n"
        "**依据**：一、《财政部 税务总局公告2023年第16号》第一条：免征增值税；\n"
        "二、国家税务总局公告2025年第17号第一条：预缴申报填报。\n\n"
        "**来源**：国家税务总局政策法规库，取证时间 2027-01-01。"
    )
    sources = [_source("财政部 税务总局公告2023年第16号", "小微企业"),
               _source("国家税务总局公告2025年第17号", "预缴申报")]
    assert E.publication_errors(deep_report, sources) == []
    for name in ("delivery_sections", "assemble_delivery", "_DELIVERY_KEYS", "_SECTION_RE"):
        assert not hasattr(E, name), name


def test_basis_headline_forms_still_bound_to_fetched_docs():
    """依据段两种常见写法（**依据**：… 与 依据：…）逐项仍须落到实取文号。"""
    sources = [_source("财政部 税务总局公告2023年第16号", "小微企业")]
    bold = ("**依据**：一、《财政部 税务总局公告2023年第16号》第一条：免征增值税；\n"
            "二、国家税务总局公告9999年第1号第一条：虚构。\n\n"
            "**来源**：法规库，取证时间 2027-01-01。")
    assert any("9999" in e for e in E.publication_errors(bold, sources))
    plain = ("结论：免征。\n依据：国家税务总局公告9999年第1号第一条。\n"
             "来源：法规库，取证时间 2027-01-01。")
    assert any("9999" in e for e in E.publication_errors(plain, sources))



# ============================================================================
# 真实任务测试暴露缺陷回归（TDD 先红后绿）：文号识别、部门规章/解读校验、
# “一、二、三”切条、证据阈值与多法源覆盖
# ============================================================================

def test_doc_num_regex_covers_rule_orders_laws_and_accounting_numbers():
    from scripts.core.normalize import DOC_NUM_RE
    cases = [
        ("国家税务总局令第65号", "国家税务总局令第65号"),
        ("国税发〔1993〕156号", "国税发〔1993〕156号"),
        ("财会〔2019〕22号", "财会〔2019〕22号"),
        ("国务院令第826号", "国务院令第826号"),
        ("中华人民共和国企业所得税法", "中华人民共和国企业所得税法"),
        ("中华人民共和国企业所得税法实施条例", "中华人民共和国企业所得税法实施条例"),
    ]
    for text, want in cases:
        m = DOC_NUM_RE.search(text)
        assert m and m.group() == want, (text, m and m.group())


def test_split_articles_enumerated_items_only_without_article_structure():
    from scripts.aggregate.structured_text import split_articles
    body = ("碳排放权交易有关会计处理暂行规定\n"
            "一、适用范围\n本规定适用于重点排放单位。\n"
            "二、会计处理原则\n购入配额确认为碳排放权资产。\n"
            "三、会计科目设置\n设置“1489碳排放权资产”科目。")
    secs = split_articles(body)
    assert [s["no"] for s in secs if s["type"] == "item"] == ["一、", "二、", "三、"]
    assert any("购入配额确认为碳排放权资产" in s["text"] for s in secs)
    # 有“第X条”结构的法规不把条内“一、二、”当新节
    body2 = "第一条 规定如下：\n一、第一项内容\n二、第二项内容\n第二条 其他。"
    assert [s["no"] for s in split_articles(body2)] == ["第一条", "第二条"]


def test_select_evidence_lowers_threshold_and_covers_multiple_sources():
    """单一长篇法源不得霸占名额：阈值不过严，且各法源至少贡献最相关条文块。"""
    reg_text = "\n".join(
        f"第{n}条 碳排放权交易应当遵守本条例规定，重点排放单位可以购买、出售碳排放配额，"
        f"碳排放权交易、碳排放配额交易活动应当接受监督管理。"
        for n in ("一", "二", "三", "四", "五", "六", "七", "八"))
    sources = [
        _source("", "", uid="tl", title="碳排放权交易管理暂行条例", body=reg_text),
        _source("", "", uid="cit", title="中华人民共和国企业所得税法",
                body="第六条 企业以货币形式和非货币形式从各种来源取得的收入，为收入总额。"
                     "包括：（三）转让财产收入。\n第七条 收入总额中的下列收入为不征税收入。"),
        _source("", "", uid="vat", title="中华人民共和国增值税法",
                body="第十条 增值税税率：纳税人销售服务、无形资产，除本条第一项至第五项规定外，税率为百分之六。"),
        _source("", "", uid="kj", title="关于碳排放权交易等适用增值税政策的执行口径",
                body="碳排放权交易、核证自愿减排量交易，应按销售无形资产—其他权益性无形资产—配额计算缴纳增值税。"),
    ]
    q = ("碳排放权交易中转让碳排放配额的增值税税率，以及企业所得税上转让财产收入如何确认？")
    out = E.select_evidence(q, sources, limit=4)
    uids = {r["uid"] for r in out["rows"]}
    assert out["selected_chunks"] >= 2
    assert "tl" in uids and "cit" in uids and "vat" in uids, uids


def test_publication_errors_accepts_rule_order_and_official_interpretation():
    sources = [
        _source("国家税务总局令第65号", "", uid="cx-65",
                title="国家税务总局关于修改《消费税若干具体问题的规定》的决定",
                effect_level="税务部门规章"),
        _source("", "", uid="jd", title="关于《国家税务总局关于修改〈消费税若干具体问题的规定〉的决定》的解读",
                effect_level="官方解读"),
        _source("国税发〔1993〕156号", "", uid="old",
                title="国家税务总局关于印发《消费税若干具体问题的规定》的通知",
                effect_level="税务部门规章", status="revised"),
    ]
    draft = ("结论：修改自2027年1月1日起施行。\n"
             "依据：一、《国家税务总局关于修改〈消费税若干具体问题的规定〉的决定》"
             "（国家税务总局令第65号）：删去原《规定》第二条第一项；"
             "二、《关于〈国家税务总局关于修改〈消费税若干具体问题的规定〉的决定〉的解读》"
             "（国家税务总局货物和劳务税司）：修改背景为政策衔接；"
             "三、国税发〔1993〕156号第一条：原规定内容。\n"
             "限制条件：以现行有效文本为准。\n来源：税务总局政策法规库，取证时间 2027-01-02。")
    assert E.publication_errors(draft, sources) == []


def test_publication_errors_accepts_laws_orders_and_no_doc_official_guidance():
    sources = [
        _source("", "", uid="vat-law", title="中华人民共和国增值税法", effect_level="法律"),
        _source("", "", uid="vat-reg", title="中华人民共和国增值税法实施条例",
                effect_level="行政法规"),
        _source("", "", uid="vat-kj", title="关于碳排放权交易等适用增值税政策的执行口径",
                effect_level="官方口径"),
        _source("财会〔2019〕22号", "", uid="kj22",
                title="财政部关于印发《碳排放权交易有关会计处理暂行规定》的通知",
                effect_level="会计规范性文件"),
        _source("国务院令第775号（2026年修订）", "", uid="tl",
                title="碳排放权交易管理暂行条例", effect_level="行政法规"),
        _source("", "", uid="case",
                title="破解碳排放交易“开票难” 助推绿色低碳发展——税务总局指导重庆税务探索解决碳排放配额交易开票难案例",
                effect_level="官方案例"),
    ]
    draft = ("结论：按无形资产6%缴纳增值税。\n"
             "依据：一、《中华人民共和国增值税法》第十条：销售无形资产适用6%税率；"
             "二、《中华人民共和国增值税法实施条例》第二十二条：不得抵扣非应税交易；"
             "三、国家税务总局货物和劳务税司《关于碳排放权交易等适用增值税政策的执行口径》"
             "（2025年2月7日）：按配额计算缴纳增值税；"
             "四、《财政部关于印发〈碳排放权交易有关会计处理暂行规定〉的通知》（财会〔2019〕22号）第二至六部分：设置碳排放权资产科目；"
             "五、《碳排放权交易管理暂行条例》（国务院令第775号）第十四条：可以购买或者出售碳排放配额；"
             "六、国家税务总局办公厅《破解碳排放交易“开票难” 助推绿色低碳发展——税务总局指导重庆税务探索解决碳排放配额交易开票难案例》：销售方应开具发票。\n"
             "限制条件：以现行有效文本为准。\n来源：官方渠道，取证时间 2027-01-02。")
    errs = E.publication_errors(draft, sources)
    assert errs == [], errs


def test_publication_errors_item_numbering_is_not_clause_location():
    sources = [_source("财政部 税务总局公告2023年第16号", "小微企业")]
    draft = ("结论：免税。\n依据：一、财政部 税务总局公告2023年第16号；二、第一条。\n"
             "限制条件：略。\n来源：政策库，取证时间 2027-01-02。")
    errs = E.publication_errors(draft, sources)
    assert any("条文" in e and "2023年第16号" in e for e in errs), errs
    assert any("未落到已取证文号" in e and "第一条" in e for e in errs), errs


def test_audit_citations_extracts_and_verifies_law_names_and_orders():
    sources = [
        _source("", "", uid="law", title="中华人民共和国增值税法"),
        _source("国务院令第775号（2026年修订）", "", uid="tl", title="碳排放权交易管理暂行条例"),
    ]
    draft = "依据：《中华人民共和国增值税法》第十条、国务院令第775号第十四条。"
    out = E.audit_citations(draft, sources)
    assert "中华人民共和国增值税法" in out["verified_doc_nos"]
    assert "国务院令第775号" in out["verified_doc_nos"]
    assert out["unverified_doc_nos"] == []


def test_publication_errors_semicolon_inside_basis_item_is_not_split():
    """依据条目内部用分号分隔解释性分句时，不得把后半句当成新的依据条目。"""
    sources = [
        _source("", "", uid="vat-reg", title="中华人民共和国增值税法实施条例",
                effect_level="行政法规"),
    ]
    draft = ("结论：按6%计税。\n"
             "依据：一、《中华人民共和国增值税法实施条例》第二条、第二十二条："
             "无形资产包括技术；购进货物用于非应税交易的不得抵扣；"
             "二、《中华人民共和国增值税法实施条例》第十条：其他规定。\n"
             "限制条件：略。\n来源：官方渠道，取证时间 2027-01-02。")
    assert E.publication_errors(draft, sources) == []


def test_audit_citations_accepts_order_number_parenthesized_after_verified_law():
    """已取证法规标题后括号注明其公布令号（如《实施条例》（国务院令第826号））按主文件校验。"""
    sources = [_source("", "", uid="vat-reg", title="中华人民共和国增值税法实施条例")]
    draft = "依据：《中华人民共和国增值税法实施条例》（国务院令第826号）第二条。"
    out = E.audit_citations(draft, sources)
    assert out["unverified_doc_nos"] == []
    assert "国务院令第826号" in out["verified_doc_nos"]
    # 不在任何已取证法规名后的令号仍按未取证拒绝
    bad = E.audit_citations("依据：国务院令第9999号第一条。", sources)
    assert "国务院令第9999号" in bad["unverified_doc_nos"]


def test_coverage_report_lists_nine_dimensions_with_three_states():
    """解读研究型深度覆盖自检：九维度三态（covered/declared_absent/missing），缺维=分析性缺口（警告级）。"""
    draft = (
        "# 解读报告\n\n"
        "## 一、税要素解剖\n纳税人、课税对象、计税依据、税率逐项拆解。\n\n"
        "## 二、历史沿革\n前身文件与历次修改对照。\n\n"
        "## 三、案例分析\n未检索到类案，如实说明。\n"
    )
    rep = E.coverage_report(draft, genre="interpretive")
    assert rep["genre"] == "interpretive" and len(rep["dimensions"]) == 9
    dims = rep["dimensions"]
    assert dims["税要素解剖"] == "covered" and dims["历史沿革"] == "covered"
    assert dims["案例分析"] == "declared_absent"
    assert dims["条文解读"] == "missing" and dims["推理过程"] == "missing"
    assert set(rep["missing"]) == {d for d, s in dims.items() if s == "missing"}
    assert rep["analysis_gap"] is True
    # 缺失维度不作报错、不裁剪：结果只是覆盖清单与缺口标记
    assert "errors" not in rep


def test_coverage_report_practical_genre_has_no_dimension_floor():
    """实务问询型不套九维度下限：覆盖清单为空、无分析性缺口。"""
    rep = E.coverage_report("结论：免征。\n依据：公告第一条。", genre="practical")
    assert rep["dimensions"] == {} and rep["missing"] == [] and rep["analysis_gap"] is False


def test_review_state_allows_extra_round_for_interpretive_genre():
    """解读研究型复核轮次上限放宽到 3（骨架轮+深化轮），防死循环上限保留。"""
    s = E.review_state({}, genre="interpretive")
    assert s["max_rounds"] == 3 and s["stop_reason"] is None
    grown = E.review_state({"round": 2}, genre="interpretive")
    assert grown["round"] == 3 and grown["stop_reason"] is None
    capped = E.review_state({"round": 3}, genre="interpretive")
    assert capped["stop_reason"] == "round_limit"
    assert E.review_state({})["max_rounds"] == 2  # 实务问询型维持原预算


def test_coverage_report_detects_dimensions_by_content_not_headings():
    """覆盖判定按素材实质内容而非标题字面：章节名任意照样 covered，空标题不计数。"""
    filled = (
        "# 某决定解读\n\n"
        "## 一、修改了什么\n本决定修订了两处条款，纳税人范围与税率适用的构成要件随之调整。\n\n"
        "## 二、为什么改\n前身文件口径不一，立法意图在于统一执行；沿革上历经历次调整。\n\n"
        "## 三、怎么执行\n申报与发票开具按新口径；对纳税人税负的影响如下；台账设置要求……\n\n"
        "## 四、疑点\n存在争议与规定空白，待核实。\n\n"
        "## 五、推演\n按大前提、小前提、结论三段论推演。\n\n"
        "## 六、案例\n官方典型案例印证执行口径。\n"
    )
    rep = E.coverage_report(filled, genre="interpretive")
    assert rep["missing"] == [] and rep["analysis_gap"] is False, rep
    assert set(rep["dimensions"].values()) == {"covered"}

    # 仅有维度名标题、无实质内容：一律 missing（旧实现按标题字面会误判 covered）
    hollow = "# 报告\n\n## 税要素解剖\n\n## 条文解读\n\n## 推理过程\n"
    rep2 = E.coverage_report(hollow, genre="interpretive")
    assert rep2["dimensions"]["税要素解剖"] == "missing"
    assert rep2["dimensions"]["条文解读"] == "missing"
    assert rep2["dimensions"]["推理过程"] == "missing"


def test_coverage_report_declared_absent_works_in_narrative_sections():
    """如实标注（未检索到类案）出现在任意章节名下仍记 declared_absent，实质内容记 covered。"""
    draft = (
        "# 报告\n\n"
        "## 一、规则\n条文构成要件如下，纳税人范围与税率明确。\n\n"
        "## 二、类案\n经官方渠道检索，未检索到类案。\n"
    )
    rep = E.coverage_report(draft, genre="interpretive")
    assert rep["dimensions"]["税要素解剖"] == "covered"
    assert rep["dimensions"]["案例分析"] == "declared_absent"
