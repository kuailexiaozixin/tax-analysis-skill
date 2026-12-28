#!/usr/bin/env python3
"""主指标 eval_answer 的判分口径契约。

覆盖规范（references/evaluation.md「答题正确率」节）的四组硬约束：
1. 输出协议两档解析：散落大写字母绝不拼成选项；
2. 拒答拆两档（refused_rule / refused_unparsed），调用失败不进分母；
3. 缺 parse 记录的旧批次报 None、不报 0%；
4. PROMPT_VERSION 守卫双向：不改版本号必须命中缓存（防烧钱开关），
   改了必须失配（防「改 prompt 无效」的零差异假象）；
5. 额度类错误整批中断（QuotaExhausted），本地 CLI 故障不重问不计费。
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "tests" / "eval"
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT))
import eval_answer as EA  # noqa: E402

PY = sys.executable


def _rec(question="下列关于契税的说法，正确的是（ ）。",
         options=None, answer="D", answer_type="single",
         key="测试题key-契税"):
    options = options or {"A": "甲", "B": "乙", "C": "丙", "D": "丁"}
    return {"question": question, "options": options, "answer": answer,
            "answer_type": answer_type, "key": key, "validity": "ok"}


def _resp(raw="", parse="json", letters=None, error=None):
    return {"raw": raw, "parse": parse, "letters": letters or [], "error": error}


# ---------------------------------------------------------------- 协议解析

def test_parse_choice_two_tiers_only():
    """整段 JSON 与「答案：ABD」明示写法两档；文里散落字母不拼选项。"""
    tier, letters = EA.parse_choice('{"answer": "ABD", "basis": "x", "reasoning": "y"}')
    assert tier == "json" and letters == ["A", "B", "D"]
    tier, letters = EA.parse_choice("答案：ABD")
    assert tier == "regex" and letters == ["A", "B", "D"]
    tier, letters = EA.parse_choice("答案：D ")
    assert tier == "regex" and letters == ["D"]
    # 实测教训：CLI 告警混着大写字母落进 [A-E]，绝不能拼成答案。
    tier, letters = EA.parse_choice("WARNING: Retried 3 times, maybe A or B failed")
    assert tier == "none" and letters == []
    tier, letters = EA.parse_choice("")
    assert tier == "none" and letters == []
    # JSON 但 answer 留空：parse 仍为 json（PROMPT 第 3 条的协议性留空）。
    tier, letters = EA.parse_choice('{"answer": "", "basis": "", "reasoning": "依据不足"}')
    assert tier == "json" and letters == []


def test_classify_cli_failure_detects_quota_marks():
    assert EA.classify_cli_failure("HTTP 402 Payment Required") == "402"
    assert EA.classify_cli_failure("insufficient balance in account") == "insufficient balance"
    assert EA.classify_cli_failure("上游返回：余额不足，请充值") == "余额不足"
    assert EA.classify_cli_failure("Traceback ... local error") is None


# ---------------------------------------------------------------- 判分与分母

def test_agg_refused_split_and_failure_denominator():
    records = [_rec(key=f"k{i}") for i in range(4)]
    responses = {
        ("k0", "evidence"): _resp('{"answer": "D"}', "json", ["D"]),
        ("k1", "evidence"): _resp('{"answer": ""}', "json", []),        # refused_rule
        ("k2", "evidence"): _resp("不太确定", "none", []),               # refused_unparsed
        ("k3", "evidence"): _resp(parse=None, error="本地 CLI 故障（rc=1）"),  # 调用失败
    }
    out = EA.agg(records, responses, "evidence")
    assert out["n"] == 4 and out["effective"] == 3          # 调用失败不进分母
    assert out["strict_accuracy"] == round(1 / 3, 3)
    assert out["refused"]["refused_rule"] == 1
    assert out["refused"]["refused_unparsed"] == 1
    assert out["format"] == {"parse_json": 2, "parse_regex": 0, "parse_none": 1}
    assert out["format_rate"] == round(2 / 3, 3)           # 整段 JSON 占比
    assert out["parseable_rate"] == round(2 / 3, 3)        # json+regex，真拿到字母
    assert "提醒" in out                                    # 有格式废品必须打提醒


def test_agg_old_batch_without_parse_reports_none():
    """缺 parse 字段的旧批次：合规率报 None，不报 0%（0% 是断言，缺字段只是没数据）。"""
    records = [_rec(key="k0")]
    responses = {("k0", "blind"): {"raw": '{"answer": "D"}', "parse": None,
                                    "letters": ["D"], "error": None}}
    out = EA.agg(records, responses, "blind")
    assert out["strict_accuracy"] == 1.0
    assert out["format_rate"] is None
    assert out["parseable_rate"] is None


def test_score_one_single_vs_multi_decomposition():
    """错选/漏选分解只对多选成立；单选选错记「答错」一档。"""
    single = EA.score_one(_rec(answer="D", answer_type="single"), ["C"])
    assert single["strict"] is False and single.get("答错") == 1
    assert "错选" not in single and "漏选" not in single
    multi = EA.score_one(_rec(answer="ABD", answer_type="multi"), ["AB"])
    assert multi["strict"] is False
    assert multi["错选"] == 0 and multi["漏选"] == 1


# ---------------------------------------------------------------- 健康度

def test_basis_health_four_mutual_exclusive_tiers():
    probes_ok = {"契税": [{"title": "中华人民共和国契税法", "snippet": "…"}]}
    r_routed = _rec(question="下列关于契税法的说法…")
    r_unrouted = _rec(question="会计职业道德规范要求下列说法正确的是…", key="k-u")
    r_no_ev = _rec(question="下列关于契税法的说法…", key="k-n")
    assert EA.basis_health(r_routed, probes_ok) == "on_topic"
    assert EA.basis_health(r_unrouted, {}) == "unrouted"
    assert EA.basis_health(r_no_ev, {"契税": []}) == "no_evidence"
    probes_off = {"契税": [{"title": "某解读：契税优惠事项问答", "snippet": "…"}]}
    assert EA.basis_health(r_routed, probes_off) == "off_topic"


# ---------------------------------------------------------------- 指纹与版本守卫

def test_cache_fingerprint_changes_on_any_of_four_inputs():
    q, o, ev = "题面", {"A": "甲"}, "依据块"
    base = EA.cache_fingerprint("v1", q, o, ev)
    assert EA.cache_fingerprint("v1", q, o, ev) == base            # 确定性
    assert EA.cache_fingerprint("v2", q, o, ev) != base            # 版本号变
    assert EA.cache_fingerprint("v1", q + "？", o, ev) != base      # 题面变
    assert EA.cache_fingerprint("v1", q, {"A": "乙"}, ev) != base   # 选项变
    assert EA.cache_fingerprint("v1", q, o, ev + "x") != base       # 依据块变


def test_prompt_version_guard_cache_hit_then_miss(tmp_path):
    """双向钉住：同版本命中缓存（不发起新调用）；改版本失配（数出新调用、闸门退出）。"""
    records = [_rec(key="guard-key")]
    fp = EA.cache_fingerprint(EA.PROMPT_VERSION, records[0]["question"],
                              records[0]["options"], "")
    cache_file = tmp_path / "llm_cache.jsonl"
    cache_file.write_text(json.dumps({
        "key": "guard-key", "arm": "blind", "prompt_v": EA.PROMPT_VERSION,
        "fingerprint": fp, "raw": '{"answer": "D"}', "parse": "json",
        "letters": ["D"], "error": None,
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    cache = EA.load_cache(cache_file)
    # 方向一：不改版本号 → 指纹命中 → 该题不需要新调用（防烧钱开关）。
    assert fp in cache
    assert EA.cache_fingerprint(EA.PROMPT_VERSION, records[0]["question"],
                                records[0]["options"], "") in cache
    # 方向二：改版本号 → 失配（防「改 prompt 无效」的零差异假象）。
    bumped = EA.cache_fingerprint("v2", records[0]["question"],
                                  records[0]["options"], "")
    assert bumped not in cache


def test_prompt_version_guard_end_to_end(tmp_path):
    """端到端：先经 --from-responses 落缓存；重跑同版本必须 rc=0 零新调用；
    monkeypatch 升版本后指纹失配，闸门重新数出调用并以 rc=2 退出。"""
    fixture = tmp_path / "resp.jsonl"
    fixture.write_text(json.dumps({
        "key": None, "arm": "blind", "output": '{"answer": "D"}',
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    # 用真实题库第一条的 key（指纹按题面/选项计算，必须真实记录）。
    data = (EVAL / "data" / "tax_eval_set.jsonl").read_text(encoding="utf-8").splitlines()
    real = json.loads(data[0])
    fixture.write_text(json.dumps({"key": real["key"], "arm": "blind",
                                   "output": json.dumps(
                                       {"answer": real["answer"]})},
                                  ensure_ascii=False) + "\n", encoding="utf-8")
    cache_file = tmp_path / "llm_cache.jsonl"
    env = {k: v for k, v in os.environ.items()
           if k not in ("TAX_ENABLE_PAID_LLM", "TAX_LLM_CMD")}
    cmd = [PY, str(EVAL / "eval_answer.py"), "--sample", "1", "--arms", "blind",
           "--from-responses", str(fixture), "--llm-cache", str(cache_file)]
    p1 = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                        errors="replace", env=env, cwd=str(EVAL))
    assert p1.returncode == 0, p1.stdout + p1.stderr
    # 同版本重跑：缓存命中，无需 from-responses 也无需闸门 → rc=0。
    p2 = subprocess.run([PY, str(EVAL / "eval_answer.py"), "--sample", "1",
                          "--arms", "blind", "--llm-cache", str(cache_file)],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", env=env, cwd=str(EVAL))
    assert p2.returncode == 0, p2.stdout + p2.stderr
    assert "new_calls" not in p2.stdout                     # 没有走闸门分支
    report = json.loads(p2.stdout)
    assert report["arms"]["blind"]["strict_accuracy"] == 1.0
    # 升版本：失配 → 闸门数出 1 次新调用、rc=2、一次都不调。
    # 副本必须放在 tests/eval 内：脚本按 __file__ 相对定位 ROOT 与评测数据。
    src = (EVAL / "eval_answer.py").read_text(encoding="utf-8")
    bumped_eval = EVAL / "_eval_answer_v2_tmp.py"
    try:
        bumped_eval.write_text(src.replace('PROMPT_VERSION = "v1"',
                                            'PROMPT_VERSION = "v2"'),
                                encoding="utf-8")
        p3 = subprocess.run([PY, str(bumped_eval), "--sample", "1", "--arms", "blind",
                             "--llm-cache", str(cache_file)],
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", env=env, cwd=str(EVAL))
    finally:
        if bumped_eval.exists():
            bumped_eval.unlink()
    assert p3.returncode == 2, p3.stdout + p3.stderr
    gate = json.loads(p3.stdout)
    assert gate["gated"] is True and gate["new_calls"] == 1
    # 落盘记录自带 prompt_v：事后能认出哪版 prompt 产出这条回答。
    cached = [json.loads(x) for x in cache_file.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert cached and all("prompt_v" in c for c in cached)


def test_rescore_uses_cache_only_no_calls(tmp_path):
    """--rescore 只用缓存重算分：环境未开闸也必须 rc=0，绝不发起调用。"""
    data = (EVAL / "data" / "tax_eval_set.jsonl").read_text(encoding="utf-8").splitlines()
    real = json.loads(data[0])
    fp = EA.cache_fingerprint(EA.PROMPT_VERSION, real["question"], real["options"], "")
    cache_file = tmp_path / "llm_cache.jsonl"
    cache_file.write_text(json.dumps({
        "key": real["key"], "arm": "blind", "prompt_v": EA.PROMPT_VERSION,
        "fingerprint": fp, "raw": '{"answer": "D"}', "parse": "json",
        "letters": ["D"], "error": None}, ensure_ascii=False) + "\n",
        encoding="utf-8")
    env = {k: v for k, v in os.environ.items()
           if k not in ("TAX_ENABLE_PAID_LLM", "TAX_LLM_CMD")}
    p = subprocess.run([PY, str(EVAL / "eval_answer.py"), "--sample", "1",
                        "--arms", "blind", "--rescore",
                        "--llm-cache", str(cache_file)],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env, cwd=str(EVAL))
    assert p.returncode == 0, p.stdout + p.stderr
    report = json.loads(p.stdout)
    assert report["arms"]["blind"]["strict_accuracy"] == (1.0 if real["answer"] == "D"
                                                          else 0.0)


# ---------------------------------------------------------------- 闸门与额度

def test_gated_external_quota_error_aborts_batch(tmp_path):
    """额度类错误 → QuotaExhausted 整批中断；本地故障 → 调用失败不进分母不写缓存。"""
    # CRLF 换行的 .bat（Windows 约定铁律）。
    quota_bat = tmp_path / "quota_cli.bat"
    quota_bat.write_bytes("@echo off\r\n@echo 402 insufficient balance\r\n".encode("gbk"))
    with pytest.raises(EA.QuotaExhausted):
        EA.gated_external_call("prompt", str(quota_bat))
    fail_bat = tmp_path / "fail_cli.bat"
    fail_bat.write_bytes("@echo off\r\n@echo local boom\r\n@exit /b 1\r\n".encode("gbk"))
    with pytest.raises(RuntimeError):
        EA.gated_external_call("prompt", str(fail_bat))


def test_gated_env_off_counts_calls_and_exits(tmp_path):
    """未开闸：数出新调用、报开启方法、rc=2、一次都不调（离线门禁可跑的原因）。"""
    env = {k: v for k, v in os.environ.items()
           if k not in ("TAX_ENABLE_PAID_LLM", "TAX_LLM_CMD")}
    p = subprocess.run([PY, str(EVAL / "eval_answer.py"), "--sample", "3",
                        "--arms", "evidence,blind",
                        "--llm-cache", str(tmp_path / "gate_cache.jsonl")],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env, cwd=str(EVAL))
    assert p.returncode == 2
    gate = json.loads(p.stdout)
    assert gate["gated"] is True and gate["new_calls"] == 6  # 3 题 × 2 组
    assert "TAX_ENABLE_PAID_LLM" in gate["how_to_enable"]
