#!/usr/bin/env python3
"""跨源字段别名契约：大小写/下划线不敏感读取，文种筛选与层级识别一致。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from scripts.aggregate import aggregator as A
from web import filters as F


def test_flk_lawtype_is_recognized_by_doc_type_and_law_level():
    """flk 行 lawType='法律' 必须能通过文种=法律筛选，并被识别为最高层级。"""
    row = {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国企业所得税法",
           "lawType": "法律", "status": "有效", "publishDate": "2018-12-29"}
    assert F.apply_filters([row], {"doc_type": "法律"}, "企业所得税") == [row]
    assert A._law_level(row) == 7


def test_field_alias_is_case_and_underscore_insensitive():
    """字段名归一化：lawType/law_type/LAWTYPE 等价；筛选与排序共用同一读取口径。"""
    for key in ("lawType", "law_type", "LAWTYPE", "law-type"):
        row = {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国企业所得税法",
               key: "法律", "status": "有效"}
        assert F.apply_filters([row], {"doc_type": "法律"}, "企业所得税") == [row]
        assert A._law_level(row) == 7


def test_enterprise_income_tax_law_survives_doc_type_filter():
    """组合筛选：检索「企业所得税」+ 文种「法律」时，直接对应的法律条目必须保留并靠前。"""
    rows = [
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国企业所得税法",
         "lawType": "法律", "status": "有效", "publishDate": "2018-12-29"},
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国企业所得税法实施条例",
         "lawType": "行政法规", "status": "有效", "publishDate": "2019-04-23"},
        {"source": "chinatax", "authority_tier": "T1", "title": "关于企业所得税若干政策问题的公告",
         "effect_level": "税务规范性文件", "status": "有效", "date": "2026-01-01"},
    ]
    out = F.apply_filters(rows, {"doc_type": "法律", "sort": "relevance"}, "企业所得税")
    assert len(out) == 1 and out[0]["title"] == "中华人民共和国企业所得税法"
