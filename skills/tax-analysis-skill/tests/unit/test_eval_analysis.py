#!/usr/bin/env python3
"""分析质量四项诊断（eval_analysis.py）的判据契约。

核心守卫：test_scorer_reads_the_table——把 data/evidence_requirements.json 表里
一项删掉，sufficient 打分输出的必备清单必须跟着少一项。跟着变才证明打分函数
没有自己留一份副本（历史上那串 if 是表格的第三份副本，改表不会通知它）。
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "tests" / "eval"
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT))
import eval_analysis as EAN  # noqa: E402

PY = sys.executable


def _rec(question, answer_type="single"):
    return {"question": question, "options": {"A": "", "B": ""},
            "answer": "A", "answer_type": answer_type, "key": question[:20],
            "validity": "ok"}


class TestEvalScorerReadsTheTable:
    """sufficient 的必备项清单唯一来源是注册表。"""

    def test_scorer_reads_the_table(self, tmp_path):
        req = EAN.load_requirements()
        assert "policy_query" in req and len(req["policy_query"]) >= 3
        rec = _rec("增值税一般纳税人销售货物，税率是多少？")
        # 完整表：required 等于表里 policy_query 的全部项。
        s = EAN.assess_sufficient(rec, req, {"增值税": [{"title": "x"}]})
        assert s["required"] == req["policy_query"]
        # 删掉表里一项 → 打分输出的必备清单跟着少一项（无本地副本的铁证）。
        shrunk = {k: list(v) for k, v in req.items()}
        removed = shrunk["policy_query"].pop()
        s2 = EAN.assess_sufficient(rec, shrunk, {"增值税": [{"title": "x"}]})
        assert removed not in s2["required"]
        assert len(s2["required"]) == len(s["required"]) - 1

    def test_registry_file_is_the_single_source(self):
        """打分函数源码里不得内嵌必备项字面量清单（防第三份副本回潮）。"""
        req = EAN.load_requirements()
        src = (EVAL / "eval_analysis.py").read_text(encoding="utf-8")
        for items in req.values():
            for item in items:
                assert f'"{item}"' not in src, f"必备项 {item} 被硬编码进打分函数"


class TestTyping:
    def test_multi_marker_with_multi_answer_is_ok(self):
        rec = _rec("下列关于契税的说法中，正确的有（ ）。", answer_type="multi")
        assert EAN.assess_typing(rec) == "ok"

    def test_multi_marker_with_single_answer_is_pending(self):
        """逐条比对句式配单选：本地判不动（部分题库用单选包装），记待核。"""
        rec = _rec("下列关于契税的说法中，正确的有（ ）。", answer_type="single")
        assert EAN.assess_typing(rec) == "待核"

    def test_policy_query_stem_single_answer_ok(self):
        rec = _rec("增值税的标准税率是多少？", answer_type="single")
        assert EAN.assess_typing(rec) == "ok"


class TestPrimary:
    def test_on_topic_ok_off_topic_fail_rest_pending(self):
        probes_ok = {"契税": [{"title": "中华人民共和国契税法", "snippet": ""}]}
        probes_off = {"契税": [{"title": "某解读：契税实务问答", "snippet": ""}]}
        rec = _rec("下列关于契税法的说法…")
        assert EAN.assess_primary(rec, probes_ok) == "ok"
        # 命中了《契税法》却取回解读文章 → primary 不合格。
        assert EAN.assess_primary(rec, probes_off) == "fail"
        # unrouted / no_evidence 本地判不动层级：待核，不记不合格。
        assert EAN.assess_primary(
            _rec("会计职业道德规范要求下列说法…"), probes_ok) == "待核"
        assert EAN.assess_primary(rec, {"契税": []}) == "待核"


class TestCaveat:
    def test_four_axes_and_amount_without_subject(self):
        # 四轴全给：无缺轴。
        c = EAN.assess_caveat(_rec(
            "上海市某企业2024年3月取得收入100万元，如何处理？"))
        assert c["missing_axes"] == [] and c["amount_without_subject"] is False
        # 题面给金额却缺主体 → 「没交代主体就给具体数额」，真到手上撑不起结论。
        c2 = EAN.assess_caveat(_rec("2024年取得收入100万元，税率是多少？"))
        assert "主体" in c2["missing_axes"]
        assert c2["amount_without_subject"] is True

    def test_missing_axes_counted_individually(self):
        c = EAN.assess_caveat(_rec("下列属于税法基本要素的是（ ）。"))
        assert set(c["missing_axes"]) >= {"金额", "时点"}
        assert c["amount_without_subject"] is False


class TestSufficientPendingNotMissing:
    def test_evidence_items_pending_never_missing(self):
        """依据要件本地判不动：一律记待核（待核≠缺），防止检索故障被读成
        「这类题不需要依据」。"""
        req = EAN.load_requirements()
        rec = _rec("增值税一般纳税人销售货物，税率是多少？")
        s = EAN.assess_sufficient(rec, req, {})
        assert s["待核"] == s["required"]
        assert "缺" not in s


class TestCli:
    def test_cli_runs_and_reads_registry(self, tmp_path):
        env = {k: v for k, v in __import__("os").environ.items()}
        p = subprocess.run([PY, str(EVAL / "eval_analysis.py"), "--sample", "5"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env, cwd=str(EVAL))
        assert p.returncode == 0, p.stdout + p.stderr
        out = json.loads(p.stdout)
        assert out["records"] == 5
        assert set(out["typing"]) == {"ok", "fail", "待核"}
        assert "reachable" in out["sufficient"]
        assert out["sufficient"]["note"].find("evidence_requirements.json") > 0
