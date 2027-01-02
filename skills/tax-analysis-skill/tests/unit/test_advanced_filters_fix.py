#!/usr/bin/env python3
"""高级筛选假功能修复契约（TDD）：条数控件、时效归一、文种/文号类型死选项。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fastcore.xml import to_xml
from web import catalog as C, filters as F
from web.ui import panels as FM


def test_no_decorative_count_control_and_dead_flag():
    """① 条数控件必须移除（不得保留 name="n" 的装饰输入），SOURCE_SIZE_FLAGS 死代码清除。"""
    src = (ROOT / "web" / "ui" / "blocks" / "filters.py").read_text(encoding="utf-8")
    assert 'name="n"' not in src, "filters.py 仍保留装饰性 name=\"n\" 输入"
    assert "条数" not in src, "filters.py 仍保留误导性「条数」控件"
    assert not hasattr(C, "SOURCE_SIZE_FLAGS"), "catalog.py 残留死代码 SOURCE_SIZE_FLAGS"


def test_expiry_is_normalized_across_sources():
    """② 时效筛选按归一后的 canonical status 比较，跨源中文/英文词汇均命中。"""
    flk = {"title": "法A", "status": "有效", "lawType": "法律", "authority_tier": "T1"}
    chinatax = {"title": "公告B", "status": "valid", "authority_tier": "T1"}
    mof_unknown = {"title": "财政部C", "status": "unknown", "authority_tier": "T1"}
    kept = F.apply_filters([flk, chinatax, mof_unknown], {"expiry": "valid"})
    titles = [r["title"] for r in kept]
    assert "法A" in titles, "flk 的 status='有效' 应归一为 valid 而被保留"
    assert "公告B" in titles
    assert "财政部C" not in titles, "status='unknown' 不应被归入 现行有效"
    # 反向：已修改归类 revised，与 现行有效 不混淆
    revised_row = {"title": "修订D", "status": "已修改", "authority_tier": "T1"}
    assert F.apply_filters([revised_row], {"expiry": "valid"}) == []
    assert len(F.apply_filters([revised_row], {"expiry": "revised"})) == 1


def test_doc_type_dead_options_removed():
    """③ 文种下拉不再含任何数据源都产不出的死选项。"""
    dead = {"工作通知", "文字政策解读", "政策指引", "经验案例", "专家意见", "总局12366"}
    assert not dead.intersection(C.DOC_TYPES), f"文种仍含死选项：{dead.intersection(C.DOC_TYPES)}"
    # 保留可产出的核心文种
    for good in ("法律", "行政法规", "税务部门规章", "税务规范性文件", "财税文件"):
        assert good in C.DOC_TYPES, f"误删可产出文种：{good}"


def test_doc_no_type_options_match_real_doc_no_corpus():
    """③ 文号类型：选项前缀须是接入源 doc_no 字段可产出的真实前缀，杜绝选必空的死选项。"""
    # 从各源真实检索结果采集的 doc_no 样本（不含仅存在于法律正文、源端未产出的主席令）
    corpus = [
        "国务院令第691号", "中华人民共和国国务院令第588号",
        "国家税务总局令第43号", "国家税务总局公告2026年第1号",
        "财政部税务总局公告2024年第1号", "财税〔2016〕36号", "国办发〔2000〕12号",
        "国发〔1994〕10号", "税总发〔2020〕5号",
    ]
    for pref in C.DOC_NO_TYPES:
        pn = pref.replace(" ", "")
        assert any(pn in d.replace(" ", "") for d in corpus), \
            f"文号类型「{pref}」在真实语料中无前缀命中（死选项）"
    # 主席令是法律公布令，flk/chinatax/ctaxnews 响应均无该文号字段，结果层无法真实筛选
    assert "主席令" not in C.DOC_NO_TYPES
    assert "中华人民共和国主席令" not in C.DOC_NO_TYPES
    assert "财政部 税务总局公告" not in C.DOC_NO_TYPES
