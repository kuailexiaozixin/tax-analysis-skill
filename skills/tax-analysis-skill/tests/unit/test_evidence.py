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
    sources = [
        _source("", "第一条 在中华人民共和国境内销售货物或者加工、修理修配劳务，销售服务、无形资产、不动产以及进口货物的单位和个人，为增值税的纳税人，应当依照本条例规定缴纳增值税。"),
        _source("", "第二十条 增值税由税务机关征收，进口货物的增值税由海关代征。"),
        _source("财政部 税务总局公告2023年第16号", "第一条 对金融机构向小型企业、微型企业发放小额贷款取得的利息收入，免征增值税。"),
        _source("国家税务总局公告2025年第17号", "一、纳税人预缴申报时，应在A200000表附报事项明细行次选择填报。"),
        _source("国家税务总局公告2011年第25号", "企业发生的资产损失，应按规定的程序和要求向主管税务机关申报后方能在税前扣除。"),
    ]
    out = E.select_evidence("小微企业贷款利息免征增值税", sources)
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


def test_publication_errors_reports_each_missing_element_and_unverified_citation():
    sources = [_source("财政部 税务总局公告2023年第16号", "小微企业")]
    assert E.publication_errors(_draft(), sources) == []
    for omit in (("结论",), ("依据",), ("限制条件",), ("来源",)):
        errs = E.publication_errors(_draft(omit=omit), sources)
        assert errs and any(omit[0] in e for e in errs), omit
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


def test_semantic_delivery_keys_parse_and_assemble_without_misalignment():
    parsed = E.delivery_sections(_draft())
    assert set(parsed) == {"结论", "依据", "限制条件", "来源"}
    assert "2027-01-01" in parsed["来源"]
    assembled = E.assemble_delivery({"来源": "法规库", "结论": "免征增值税",
                                     "限制条件": "", "依据": "公告2023年第16号第一条"})
    assert assembled.index("**结论**") < assembled.index("**依据**") < assembled.index("**来源**")
    assert "**限制条件**" not in assembled and "None" not in assembled
    prose = "讨论结论的形成过程。依据材料如下，限制条件待补，来源见清单。"
    assert any("结论" in e for e in E.publication_errors(prose, []))

