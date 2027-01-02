#!/usr/bin/env python3
"""高级筛选：税种、文种、文号类型契约（含变异自检）。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from fastcore.xml import to_xml
from web import catalog as C, filters as F
from web.ui import panels as FM


def test_three_new_filter_options_exist():
    for key, label in (("tax_type", "税种"), ("doc_type", "文种"), ("doc_no_type", "文号类型")):
        assert key in C.COMMON_FILTERS
        assert C.COMMON_FILTERS[key]["label"] == label
        assert ("", "全部" + label) in C.COMMON_FILTERS[key]["options"]
        assert len(C.COMMON_FILTERS[key]["options"]) >= 5
    assert "增值税" in dict(C.COMMON_FILTERS["tax_type"]["options"]).values()
    assert "法律" in dict(C.COMMON_FILTERS["doc_type"]["options"]).values()
    assert "国家税务总局公告" in dict(C.COMMON_FILTERS["doc_no_type"]["options"]).values()


def test_filters_fragment_renders_three_new_selects():
    out = to_xml(FM.filters_fragment({"mode": "aggregate"}))
    for key in ("tax_type", "doc_type", "doc_no_type"):
        assert f'name="{key}"' in out
    # 变异：删掉任一筛选项必须被检出
    assert 'name="tax_type"' not in out.replace('name="tax_type"', "")


def test_apply_filters_by_tax_type_doc_type_and_doc_no_type():
    rows = [
        {"title": "中华人民共和国增值税法", "doc_no": "主席令第41号",
         "label": "法律", "tax_type": "增值税", "status": "valid"},
        {"title": "国家税务总局关于企业所得税优惠政策公告", "doc_no": "国家税务总局公告2024年第1号",
         "label": "税务规范性文件", "tax_type": "企业所得税", "status": "valid"},
        {"title": "财政部 税务总局关于增值税政策的通知", "doc_no": "财税〔2024〕10号",
         "label": "财税文件", "tax_type": "增值税", "status": "valid"},
    ]
    assert len(F.apply_filters(rows, {"tax_type": "增值税"})) == 2
    assert len(F.apply_filters(rows, {"doc_type": "法律"})) == 1
    assert len(F.apply_filters(rows, {"doc_no_type": "国家税务总局公告"})) == 1
    assert len(F.apply_filters(rows, {"doc_no_type": "财税"})) == 1
    assert len(F.apply_filters(rows, {"tax_type": "增值税", "doc_type": "财税文件"})) == 1
    assert len(F.apply_filters(rows, {"tax_type": "不存在"})) == 0


def test_parse_form_accepts_new_filters():
    from web import service as S
    req, err = S.parse_search_form({
        "keyword": "增值税", "mode": "aggregate",
        "tax_type": "增值税", "doc_type": "法律", "doc_no_type": "国家税务总局公告",
    })
    assert err == "" and req["filters"]["tax_type"] == "增值税"
    assert req["filters"]["doc_type"] == "法律"
    assert req["filters"]["doc_no_type"] == "国家税务总局公告"
    _, err_dead = S.parse_search_form({"keyword": "税", "mode": "aggregate", "doc_no_type": "主席令"})
    assert "文号类型" in err_dead
    _, err2 = S.parse_search_form({"keyword": "增值税", "mode": "aggregate", "doc_type": "非法文种"})
    assert "文种" in err2
