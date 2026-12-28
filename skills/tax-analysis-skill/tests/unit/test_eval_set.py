#!/usr/bin/env python3
"""评测集契约：离线评测可复跑、MANIFEST 可校验、1001 题构建入口可用。"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "tests" / "eval"
sys.path.insert(0, str(EVAL))
import eval_offline as EO
import build_eval_set as BES

def _record(question, options=None):
    options = options or {k: "" for k in "ABCD"}
    return {"question": question, "options": options, "raw_answer": "A"}

def test_eval_manifest_records_1001_questions_and_hashes():
    m = json.loads((EVAL / "data" / "MANIFEST.json").read_text(encoding="utf-8"))
    assert m["composition"]["records"] == 1001
    assert len(m["inputs"]) == 5
    assert all(len(v["sha256"]) == 64 for v in m["inputs"].values())

def test_offline_eval_runs_and_reports_metrics():
    cases = EO.load_jsonl(EVAL / "cases.jsonl")
    corpus = EO.load_jsonl(EVAL / "corpus.jsonl")
    assert len(cases) >= 10 and len(corpus) >= 10
    out = EO.evaluate(cases, corpus)
    assert out["cases"] == len(cases) and out["corpus"] == len(corpus)
    assert 0 <= out["top1_hit"] <= 1 and 0 <= out["found@3"] <= 1
    assert out["status_fabricated"] == 0

def test_full_1001_question_eval_set_is_verified():
    import hashlib
    m = json.loads((EVAL / "data" / "MANIFEST.json").read_text(encoding="utf-8"))
    data = (EVAL / "data" / "tax_eval_set.jsonl").read_bytes()
    assert len(data) == m["eval_set"]["bytes"]
    assert hashlib.sha256(data).hexdigest() == m["eval_set"]["sha256"]
    assert len([x for x in data.decode("utf-8").splitlines() if x.strip()]) == 1001

def test_live_retrieval_evaluator_cli():
    import subprocess
    p = subprocess.run([sys.executable, str(EVAL / "eval_retrieval.py"), "--limit", "30"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0 and '"covered@N"' in p.stdout
    out = json.loads(p.stdout)
    # P3：题目级可归类率与数值范围（0-1）校验
    assert 0 <= out["coverage_rate"] <= 1, "coverage_rate 越界"
    assert 0 <= out["top1_hit"] <= 1, "top1_hit 越界"
    assert 0 <= out["covered@N_topic"] <= 1, "covered@N_topic 越界"
    assert out["nrouted"] <= out["records"], "可归类题数不能超过总题数"
    # by_validity 须含 3 个有效性档位
    assert set(out["by_validity"]) == {"ok", "review", "stale"}, f"时效档位缺失: {out['by_validity'].keys()}"

def test_build_eval_set_cli_available():
    p = subprocess.run([sys.executable, str(EVAL / "build_eval_set.py"), "--help"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0 and "--verify" in p.stdout

# ==================== NEW TESTS ====================

def test_validity_rules_have_synthetic_hits():
    """每条 VALIDITY_RULES 必须有对应题面打中，否则规则被改坏时无声。"""
    cases = {
        "营业税": ("营业税", "下列关于营业税的说法正确的是？", {}),
        "增值税旧税率": ("增值税", "营业税改征后增值税的适用税率是？", {"A": "17%", "B": "13%", "C": "9%", "D": "6%"}),
        "过期年度": ("过期年度", "本题锁定 2019 年的税法", {}),
        "次近年份": ("次近年份", "本题锁定 2021 年的优惠政策", {}),
        "合并前征管主体": ("合并前征管主体", "地方税务局的征管主体", {}),
        "研发费用加计扣除旧比例": ("研发费用加计扣除旧比例", "研发费用按 50% 加计扣除", {}),
    }
    for marker, (_, question, options) in cases.items():
        rec = _record(question, options)
        validity, flags = BES.grade(rec)
        assert marker in flags, f"规则 {marker} 未被打中"
        expected_level = next(r[1] for r in BES.VALIDITY_RULES if r[0] == marker)
        assert validity == expected_level, f"规则 {marker} 打出 {validity}，应为 {expected_level}"

def test_validity_narrowings():
    """两条刻意的收窄边界。"""
    rec1 = _record("《营业税改征增值税试点实施办法》是什么法律级别？")
    _, flags1 = BES.grade(rec1)
    assert "营业税" not in flags1, "含改征的题面不应触发营业税过期档"

    rec2 = _record("下列哪些说法正确？", {"A": "2019年", "B": "2", "C": "3", "D": "4"})
    _, flags2 = BES.grade(rec2)
    assert "过期年度" not in flags2, "年份只扫题面不扫选项"

def test_out_of_scope_excludes_tax_history_questions():
    assert BES.out_of_scope("税制沿革的题目") is not None
    assert BES.out_of_scope("下列关于现行增值税规定？") is None

def test_make_key_distinguishes_questions_with_same_stem():
    q = "下列关于营改增值的说法正确的是？"
    o1 = {k: "A" for k in "ABCD"}
    o2 = {k: "B" for k in "ABCD"}
    k1 = BES.make_key(q, o1)
    k2 = BES.make_key(q, o2)
    assert k1 != k2, "选项不同的同题干题面不应误并"

def test_make_key_deterministic():
    q = "下列关于营改增值的说法正确的是？"
    o = {k: "A" for k in "ABCD"}
    assert BES.make_key(q, o) == BES.make_key(q, o)


# ==================== P2: 输出格式轴与拒答两档拆分 ====================

def test_classify_output_format_three_bins_and_refused_split():
    """输出格式第四根轴：三档分类与 refused 两档拆分（evaluation.md 第 198-208 行定义）。"""
    import eval_answer_proxy as EAP
    # valid JSON with answer -> json, not refused
    fmt, rr, ru = EAP.classify_output_format('{"answer": "D"}')
    assert (fmt, rr, ru) == ("json", False, False)
    # valid regex "答案：D" -> regex, not refused
    fmt, rr, ru = EAP.classify_output_format("答案：D")
    assert (fmt, rr, ru) == ("regex", False, False)
    # 无法确定 -> none + refused_unparsed
    fmt, rr, ru = EAP.classify_output_format("无法确定")
    assert (fmt, rr, ru) == ("none", False, True)
    # empty -> none + refused_unparsed
    fmt, rr, ru = EAP.classify_output_format("")
    assert (fmt, rr, ru) == ("none", False, True)
    # invalid json -> none + refused_unparsed
    fmt, rr, ru = EAP.classify_output_format("无效 json")
    assert (fmt, rr, ru) == ("none", False, True)
    # valid JSON but answer empty -> json + refused_rule（协议性留空）
    fmt, rr, ru = EAP.classify_output_format('{"answer": ""}')
    assert (fmt, rr, ru) == ("json", True, False)
    # JSON 非对象（数组）-> json 格式但拿不到 answer -> refused_unparsed
    fmt, rr, ru = EAP.classify_output_format('[1, 2, 3]')
    assert (fmt, rr, ru) == ("json", False, True)


def test_format_metrics_definitions():
    """format_rate = parse_json/n；parseable_rate = (parse_json+parse_regex)/n（evaluation.md 第 199 行）。"""
    import eval_answer_proxy as EAP
    kinds = ["abstain", "strict", "partial", "abstain"]
    picks = ["", "D", "B", ""]
    n = len(kinds)
    fmt_json = fmt_regex = fmt_none = 0
    refused_rule = refused_unparsed = 0
    for kind, picked in zip(kinds, picks):
        synthetic = EAP.make_synthetic_output(kind, picked)
        fmt, rr, ru = EAP.classify_output_format(synthetic)
        if fmt == "json":
            fmt_json += 1
        elif fmt == "regex":
            fmt_regex += 1
        else:
            fmt_none += 1
        refused_rule += rr
        refused_unparsed += ru
    assert fmt_json == 1 and fmt_regex == 1 and fmt_none == 2
    assert refused_rule == 0 and refused_unparsed == 2
    assert abs(fmt_json / n - 0.25) < 1e-9          # format_rate
    assert abs((fmt_json + fmt_regex) / n - 0.5) < 1e-9  # parseable_rate