#!/usr/bin/env python3
"""topics/ 专题知识底座联动契约：动态发现、frontmatter match 匹配、联动告警。

背景：阶段二第 6 条「按专题联动」此前仅是文档软指令，真实任务三（研发费用冲减）
未载入 topics/R&D-Expenses，报告声明「未检索到类案」而本地案例库有 94 个案例。
本契约把联动做成代码可判定的机械步骤：新专题在 SKILL.md 写 match 行即零代码接入。"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.aggregate import topics as TP  # noqa: E402


@pytest.fixture
def lib(tmp_path):
    """在临时目录造 n 个专题（SKILL.md 含 match 行 + cases/*.md）。"""
    def make(name, match, cases=()):
        d = tmp_path / name
        (d / "cases").mkdir(parents=True)
        (d / "SKILL.md").write_text(
            f"---\nname: \"{name}\"\nmatch: {match}\n---\n# {name}\n", encoding="utf-8")
        for c in cases:
            (d / "cases" / f"{c}.md").write_text("案例", encoding="utf-8")
        return tmp_path
    return make


def test_match_topics_by_frontmatter_keywords(lib):
    root = lib("R&D-Expenses", "研发费用,研发支出,高企认定", ("101_德力佳", "102_埃夫特"))
    lib("Invoices", "发票,虚开")
    assert TP.match_topics("请解读研发费用加计扣除中的费用冲减规则", root) == ["R&D-Expenses"]
    assert TP.match_topics("取得虚开发票如何处理", root) == ["Invoices"]
    assert TP.match_topics("印花税怎么申报", root) == []


def test_new_topic_auto_integrates_without_code_change(lib):
    """后续新增专题：只写 SKILL.md match 行即自动纳入，无需改 topics.py。"""
    root = lib("Carbon", "碳排放,碳交易")
    assert TP.match_topics("请解读碳排放权交易的财税处理", root) == ["Carbon"]


def test_match_topics_tolerates_missing_dir(tmp_path):
    assert TP.match_topics("研发费用", tmp_path / "nope") == []


def test_topic_cases_lists_local_cases(lib):
    root = lib("R&D-Expenses", "研发费用", ("102_埃夫特", "101_德力佳"))
    assert TP.topic_cases(root / "R&D-Expenses") == ["101_德力佳", "102_埃夫特"]


def test_topic_cases_empty_or_missing_returns_empty(lib):
    root = lib("Bare", "研发费用")
    assert TP.topic_cases(root / "Bare") == []
    assert TP.topic_cases(root / "nope") == []


def test_warnings_flag_unloaded_topic_and_false_no_case(lib):
    """命中专题未标注联动出处 + 声明「未检索到类案」而本地案例库有案例 → 两类告警。"""
    root = lib("R&D-Expenses", "研发费用", ("101_德力佳", "102_埃夫特"))
    draft = "司法判例：本次实时取证未检索到冲减规则相关公开裁判案例，如实标注。"
    w = TP.warnings(draft, "请解读研发费用加计扣除中的费用冲减规则", root)
    assert any("未标注联动出处" in x and "topics/R&D-Expenses" in x for x in w)
    assert any("2 个本地案例" in x for x in w)


def test_warnings_silent_when_loaded_and_no_false_absent(lib):
    root = lib("R&D-Expenses", "研发费用", ("101_德力佳",))
    draft = "结合 topics/R&D-Expenses 案例库案例101（德力佳）印证冲减规则。"
    assert TP.warnings(draft, "研发费用冲减规则", root) == []


def test_warnings_silent_when_no_topic_hits(lib):
    root = lib("R&D-Expenses", "研发费用", ("101_德力佳",))
    assert TP.warnings("未检索到案例。", "印花税申报", root) == []


def test_rd_topic_declares_match_keywords():
    """真实库：R&D 专题须声明 match 关键词，且真实问句能命中。"""
    text = (ROOT / "topics" / "R&D-Expenses" / "SKILL.md").read_text(encoding="utf-8")
    assert re.search(r"^match:\s*\S", text, re.M)
    assert TP.match_topics("请解读研发费用加计扣除中的费用冲减规则",
                           ROOT / "topics") == ["R&D-Expenses"]
    assert TP.match_topics("请解读碳排放权交易的财税处理", ROOT / "topics") == []


def test_rd_topic_has_local_cases():
    assert len(TP.topic_cases(ROOT / "topics" / "R&D-Expenses")) > 50


def test_stage2_doc_mandates_mechanical_topic_linkage():
    """阶段二第 6 条须从软指令升级为机械步骤：match_topics 发现、topics/<名> 出处、warnings 告警。"""
    text = (ROOT / "references" / "阶段二-查找依据.md").read_text(encoding="utf-8")
    for mark in ("match_topics", "topics/", "topics.warnings", "警告级", "零代码接入"):
        assert mark in text, f"阶段二缺专题联动机械要点 {mark!r}"


def test_stage3_doc_adds_topic_linkage_release_condition():
    """阶段三放行条件须含「专题联动」：topics.warnings 判定，告警走补充分析分支。"""
    text = (ROOT / "references" / "阶段三-研究分析.md").read_text(encoding="utf-8")
    assert "专题联动" in text
    for mark in ("topics.warnings", "未标注联动出处", "未检索到类案"):
        assert mark in text, f"阶段三缺专题联动放行要点 {mark!r}"
