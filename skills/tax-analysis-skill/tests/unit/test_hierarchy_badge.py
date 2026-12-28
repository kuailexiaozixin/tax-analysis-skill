#!/usr/bin/env python3
"""结果展示「依据层级+时效状态」与阶段二按问题类型检索策略契约。"""
from pathlib import Path

from fastcore.xml import to_xml

ROOT = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(ROOT))
from web.ui import cards  # noqa: E402


def _row(**kw):
    base = {"source": "chinatax", "title": "关于增值税的公告", "url": "https://fgk.chinatax.gov.cn/a.html",
            "status": "valid"}
    base.update(kw)
    return base


def test_hierarchy_meta_from_real_upstream_fields():
    assert cards.hierarchy_meta(_row(effect_level="法律"))["label"] == "法律"
    assert cards.hierarchy_meta(_row(effect_level="税务部门规章"))["label"] == "部门规章"
    assert cards.hierarchy_meta(_row(effect_level="税务规范性文件"))["label"] == "规范性文件"
    assert cards.hierarchy_meta(_row(effect_level="行政法规"))["label"] == "行政法规"
    assert cards.hierarchy_meta(_row(source="flk", lawType="司法解释"))["label"] == "司法解释"
    assert cards.hierarchy_meta(_row(source="flk", lawType="有关法律问题和重大问题的决定（部分）"))["label"] == "法律（决定）"


def test_hierarchy_meta_never_fabricates():
    assert cards.hierarchy_meta(_row(effect_level="专家观点"))["label"] == "依据层级未标注"
    assert cards.hierarchy_meta(_row(source="chinatax"))["label"] == "依据层级未标注"
    assert cards.hierarchy_meta(_row(source="shui5", source_type="practice"))["label"] == "实务参考（非法规）"
    assert cards.hierarchy_meta(_row(source="ctaxnews", source_type="regulation"))["label"] == "依据层级未标注"


def test_result_card_shows_hierarchy_and_status_in_order():
    html = to_xml(cards.result_card(_row(effect_level="税务部门规章", status="repealed"), 0))
    assert 'class="badge status-repealed"' in html
    assert 'class="badge badge-level"' in html
    assert "依据层级：部门规章" in html and "已废止" in html
    # 浏览器验收契约：首个 .badge 必须是时效徽章，层级徽章在其后
    assert html.index('class="badge status-repealed"') < html.index('class="badge badge-level"')
    assert 'data-status="repealed"' in html and 'data-hierarchy="部门规章"' in html


def test_result_card_unknown_hierarchy_and_status():
    html = to_xml(cards.result_card(_row(source="flk", status="unknown"), 1))
    assert "依据层级未标注" in html and "时效未标注" in html
    assert 'data-status="unknown"' in html and 'data-hierarchy="依据层级未标注"' in html


def test_stage2_doc_type_strategy_and_hierarchy_display():
    text = (ROOT / "references" / "阶段二-查找依据.md").read_text(encoding="utf-8")
    for term in ("法律法规类", "税务总局公告", "财政部政策", "实务咨询", "不阻塞首屏",
                 "依据层级", "时效状态", "部门规章", "已废止"):
        assert term in text, f"阶段二文档缺少 {term}"
