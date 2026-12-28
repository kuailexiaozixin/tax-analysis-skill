#!/usr/bin/env python3
"""高级筛选真功能契约：范围独立生效、无死选项、无省份假控件。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from fastcore.xml import to_xml
from web.config import catalog as C
from web.core import filters as F
from web.ui.blocks import filters as FB


def test_scope_alone_filters_title_without_match():
    """单独选「范围=标题」即生效，不依赖同时选匹配方式。"""
    rows = [
        {"source": "flk", "title": "中华人民共和国企业所得税法", "snippet": "销售货物"},
        {"source": "flk", "title": "关于进项税额的公告", "snippet": "企业所得税优惠"},
    ]
    out = F.apply_filters(rows, {"scope": "title"}, "企业所得税")
    assert len(out) == 1 and out[0]["title"] == "中华人民共和国企业所得税法"


def test_doc_types_have_no_dead_options():
    """文种选项与六源实际产出的 label 对齐，不含源产不出的死选项。"""
    for dead in ("工作通知", "文字政策解读", "政策指引", "经验案例", "专家意见", "总局12366"):
        assert dead not in C.DOC_TYPES


def test_no_province_select_in_filters():
    """ provinces 不作为筛选项：面板无省份下拉。 """
    assert "province" not in C.COMMON_FILTERS
    frag = to_xml(FB.filters_fragment({"mode": "aggregate"}))
    assert 'name="province"' not in frag
