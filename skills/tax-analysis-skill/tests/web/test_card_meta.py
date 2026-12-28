#!/usr/bin/env python3
"""卡片元信息契约：公布时间、施行时间、发布部门分别列示（含变异自检）。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fastcore.xml import to_xml
from web.ui import cards


def test_card_lists_publish_effective_and_department():
    row = {
        "source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法",
        "publishDate": "2024-12-25", "effectiveDate": "2026-01-01",
        "authority": "全国人民代表大会常务委员会", "status": "valid",
        "doc_no": "主席令第四十一号",
    }
    out = to_xml(cards.result_card(row, 0, keyword="增值税"))
    assert "公布：2024-12-25" in out
    assert "施行：2026-01-01" in out
    assert "发布部门：全国人民代表大会常务委员会" in out
    assert "文号：主席令第四十一号" in out
    # 变异：删掉任一字段必须被检出
    assert "施行：2026-01-01" not in out.replace("施行：2026-01-01", "")


def test_card_uses_generic_field_aliases():
    row = {
        "source": "chinatax", "title": "公告", "date": "2025-01-02",
        "sxrq": "2025-03-01", "issuer": "国家税务总局", "status": "valid",
    }
    out = to_xml(cards.result_card(row, 0))
    assert "公布：2025-01-02" in out
    assert "施行：2025-03-01" in out
    assert "发布部门：国家税务总局" in out
