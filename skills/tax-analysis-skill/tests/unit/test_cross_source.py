#!/usr/bin/env python3
"""跨源同文补齐契约：仅归一文号完全一致时补时效/施行日期，不冒充原字段。"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from scripts.aggregate import cross_source as CS
from fastcore.xml import to_xml
from web.ui.cards import result_card
from scripts.aggregate.aggregator import norm_doc_num


def test_same_doc_requires_exact_normalized_doc_no():
    a = {"doc_no": "财政部 税务总局公告2023年第19号"}
    assert CS.same_doc(a, {"doc_no": "财政部税务总局公告2023年第19号"})
    assert CS.same_doc({"doc_no": "财税〔2018〕32号"}, {"doc_no": "财税[2018]32号"})
    assert not CS.same_doc(a, {"doc_no": "财政部 税务总局公告2023年第1号"})
    assert not CS.same_doc(a, {"doc_no": ""})
    assert not CS.same_doc({"doc_no": ""}, {"doc_no": ""})


def test_doc_no_from_shui5_title():
    assert CS.doc_no_from_text(
        "财政部 税务总局公告2023年第19号 财政部 税务总局关于增值税小规模纳税人减免增值税政策的公告[条款失效]"
    ) == "财政部税务总局公告2023年第19号"
    assert CS.doc_no_from_text("财税[2018]32号 关于调整增值税税率的通知") == "财税[2018]32号"


def test_parse_ctaxnews_detail_explicit_fields_only():
    html = """<html><body>
      财政部 税务总局公告2023年第1号 有效级别：全文有效 发文日期：2023年1月9日 生效日期：2023年1月1日
      一、自2023年1月1日至2023年12月31日，对月销售额10万元以下免征增值税。
    </body></html>"""
    info = CS.parse_ctaxnews_detail(html)
    assert info["status"] == "valid" and info["status_raw"] == "全文有效"
    assert info["effective_date"] == "2023-01-01"
    assert info["publish_date"] == "2023-01-09"
    # 适用期与失效/废止字样不得被误认成生效日期或时效
    html2 = "<html><body>一、自2023年1月1日至2023年12月31日执行。</body></html>"
    assert CS.parse_ctaxnews_detail(html2) == {"status_raw": "", "status": "unknown",
                                               "effective_date": "", "publish_date": ""}


def test_build_enrichments_only_for_unknown_chinatax_exact_doc():
    rows = [
        {"source": "chinatax", "title": "关于增值税小规模纳税人减免增值税政策的公告",
         "doc_no": "财政部 税务总局公告2023年第19号", "status": "unknown", "status_raw": ""},
        {"source": "chinatax", "title": "已有原文时效的公告",
         "doc_no": "国家税务总局公告2023年第1号", "status": "valid", "status_raw": "全文有效"},
        {"source": "shui5", "title": "财政部 税务总局公告2023年第19号 关于增值税小规模纳税人减免增值税政策的公告[条款失效]",
         "status": "revised", "statusMark": "条款失效"},
        {"source": "ctaxnews", "title": "关于明确增值税小规模纳税人减免增值税等政策的公告",
         "doc_no": "财政部 税务总局公告2023年第1号",
         "url": "https://www.ctaxnews.com.cn/law/2023-01/10/content_1015506.html"},
    ]
    enr = CS.build_enrichments(rows, fetch_detail=lambda url: {
        "status_raw": "全文有效", "status": "valid", "effective_date": "2023-01-01", "publish_date": ""})
    key = norm_doc_num("财政部 税务总局公告2023年第19号")
    assert enr[key]["status"] == "revised" and enr[key]["status_raw"] == "条款失效"
    assert enr[key]["verified_by"] == "经税屋同文核对"
    assert norm_doc_num("国家税务总局公告2023年第1号") not in enr


def test_apply_enrichments_marks_verified_source_and_effective_date():
    row = {"source": "chinatax", "title": "公告", "doc_no": "财政部 税务总局公告2023年第19号",
           "status": "unknown", "status_raw": "", "url": "https://fgk.chinatax.gov.cn/a.html"}
    enr = {CS.doc_key(row): {"status": "revised", "status_raw": "条款失效",
                             "effective_date": "2023-08-01", "verified_by": "经税屋同文核对",
                             "status_source": "shui5"}}
    out = CS.apply_enrichments([row], enr)
    r = out[0]
    assert r["status"] == "revised" and r["status_raw"] == "条款失效"
    assert r["effective_date"] == "2023-08-01" and r["verified_by"] == "经税屋同文核对"
    assert r["status_source"] == "shui5" and "original_status_raw" in r
    assert row["status"] == "unknown"  # 原行未被原地篡改


def test_attach_enrich_urls_matches_exact_doc_only():
    rows = [
        {"source": "chinatax", "title": "公告", "doc_no": "财政部 税务总局公告2023年第1号",
         "status": "unknown", "url": "https://fgk.chinatax.gov.cn/a.html"},
        {"source": "chinatax", "title": "公告2", "doc_no": "财政部 税务总局公告2023年第19号",
         "status": "unknown", "url": "https://fgk.chinatax.gov.cn/b.html"},
        {"source": "ctaxnews", "title": "关于明确增值税小规模纳税人减免增值税等政策的公告",
         "doc_no": "财政部 税务总局公告2023年第1号",
         "url": "https://www.ctaxnews.com.cn/law/2023-01/10/content_1015506.html"},
    ]
    CS.attach_enrich_urls(rows)
    assert rows[0]["enrich_url"].endswith("content_1015506.html")
    assert "enrich_url" not in rows[1]


def test_card_shows_verified_note_and_effective_date():
    row = {"source": "chinatax", "title": "关于增值税小规模纳税人减免增值税政策的公告",
           "doc_no": "财政部 税务总局公告2023年第19号", "status": "revised", "status_raw": "条款失效",
           "effective_date": "2023-08-01", "verified_by": "经税屋同文核对",
           "url": "https://fgk.chinatax.gov.cn/a.html"}
    html = to_xml(result_card(row, 3))
    assert "经税屋同文核对" in html and "施行：2023-08-01" in html
    assert 'class="verified-note"' in html
    plain = to_xml(result_card({"source": "chinatax", "title": "无标注", "status": "unknown"}, 0))
    assert "同文核对" not in plain and "施行：" not in plain
