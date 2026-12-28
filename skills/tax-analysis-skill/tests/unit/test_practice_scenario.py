#!/usr/bin/env python3
"""面向实务场景的契约：实务问询判定与追问、实务交付结构、评测集仅开发期定位。

用户真正使用时以实务问询（口语化、缺要素、要结论）提问，而非考试题；
技能须先按合理情形作答并标注假设与追问，而不是一律停下；
评测集（CPA/税务师真题）仅作开发阶段有效性度量，不进入用户流程。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_stage1_practice_inquiry_path():
    """阶段一须区分「影响结论的缺失（必确认）」与「可合理推断的缺失（先答＋标注＋追问）」。"""
    text = (ROOT / "references" / "阶段一-判定问题性质与明确检索词.md").read_text(encoding="utf-8")
    for mark in ("实务问询", "可合理推断", "标注假设", "追问"):
        assert mark in text, f"阶段一缺实务问询处理要点 {mark!r}"
    # 仍须保留不推测红线：合理推断不等于臆造前提
    assert "不推测" in text and "不得以默认值" in text


def test_stage3_practice_delivery_structure():
    """阶段三交付步须给出实务交付结构：结论前置、依据、适用边界、待核实与追问。"""
    text = (ROOT / "references" / "阶段三-研究分析.md").read_text(encoding="utf-8")
    for mark in ("实务交付结构", "结论前置", "适用边界", "待核实", "追问"):
        assert mark in text, f"阶段三缺实务交付结构要点 {mark!r}"


def test_eval_set_is_dev_only():
    """评测集定位：仅开发阶段内部有效性度量，不进入用户流程（docs/ 已移除，仅校验用户流程文档）。"""
    # 用户流程文档（SKILL.md 与三份阶段文档）不得把评测集写成用户使用步骤
    for rel in ("SKILL.md", "references/阶段一-判定问题性质与明确检索词.md",
                "references/阶段三-研究分析.md"):
        body = (ROOT / rel).read_text(encoding="utf-8")
        assert "tax_eval_set.jsonl" not in body, f"{rel} 不应把评测集产物写进用户流程"
