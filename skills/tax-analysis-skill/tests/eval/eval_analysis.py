#!/usr/bin/env python3
"""分析质量四项诊断：typing / primary / sufficient / caveat。

规范见 references/evaluation.md「分析质量（eval_analysis.py）— 诊断」。这四项不判
答案对错（答对率归 eval_answer.py 管），用处是**正确率掉下去时指出掉在哪一环**。

判据要点：
- typing：判型对不对。逐条比对题面（「正确的有」类句式）被当政策查询去答即不合格。
- primary：主依据层级够不够。命中本体法为 ok，路由对了却取回解读文章即不合格；
  本地判不动的（unrouted / no_evidence）记待核，不记不合格。
- sufficient：依据够不够支撑该类型的结论。必备项清单取自
  data/evidence_requirements.json 注册表（唯一修改源，打分函数不留副本）；
  本地只有一根判得动的可达性判据——本轮计划有没有为该题装配出打得到依据层的
  检索词。依据要件一律记**待核**而不是**缺**：待核是「这一轮还没检」，
  缺是「检了一圈没有」，两者合成一个数，检索故障会被读成「这类题不需要依据」。
- caveat：限制条件处理。题面前提四轴（地区/主体/时点/金额）逐一查，
  缺哪根轴记哪根；题面给金额却缺主体的题，真到手上必然撑不起结论。

标注以题面为键存 tests/analysis_labels.json（各题库子集的 id 各自从 1 开始，
同一个 id 指向多道完全不同的题，不能用 id）。--labeled-only 先按标注筛、再抽样。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch import fast_http as FH  # noqa: E402
from eval_answer import basis_health  # noqa: E402
from eval_retrieval import extract_hints  # noqa: E402

EVAL = Path(__file__).resolve().parent
REGISTRY = EVAL / "data" / "evidence_requirements.json"
LABELS = ROOT / "tests" / "analysis_labels.json"

# 逐条比对句式：判型依据「题面连选项一起看」，这类句式只出现在逐条比对题里。
_MULTI_MARKERS = ("正确的有", "不正确的有", "错误的有", "表述正确的有")
# 前提四轴的本地可判词面。
_AXES = {
    "地区": re.compile(r"(?:北京|天津|上海|重庆|自治区|特别行政区|所在地|当地|"
                       r"本地区|[\u4e00-\u9fa5]{2,3}省)"),
    "主体": re.compile(r"企业|公司|个人|单位|张某|李某|王某|纳税人|居民|商户|个体"),
    "时点": re.compile(r"\d{4}\s*年|\d{1,2}\s*月|当月|当年|本年度|次年|自.{0,6}起"),
    "金额": re.compile(r"\d+(?:\.\d+)?\s*(?:万?元|万元|%|百分之)"),
}


def load_requirements(path: Path = REGISTRY) -> dict[str, list[str]]:
    """必备项清单唯一入口。读取失败即中止：sufficient 不允许无表运行。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


def classify_type(question: str) -> str:
    """本地判型基线：逐条比对句式 → option_judge，其余 → policy_query。"""
    return "option_judge" if any(m in (question or "") for m in _MULTI_MARKERS) \
        else "policy_query"


def assess_typing(record: dict) -> str:
    """typing：句式与作答路径的类型是否一致（ok / fail / 待核）。

    不合格的样子：题面是「下列…正确的有」逐条比对，作答路径却按单点政策查询处理。
    """
    q = record["question"]
    declared = classify_type(q)
    answer_type = record.get("answer_type") or "single"
    if declared == "option_judge" and answer_type != "multi":
        # 逐条比对句式却被当单点查询：待核（部分题库确实用单选包装逐条比对），
        # 只有人工标注能定夺；标了 labels 的题在汇总里按标注复核。
        return "待核"
    if declared == "option_judge" and answer_type == "multi":
        return "ok"
    return "ok" if answer_type == "single" else "待核"


def assess_primary(record: dict, probes: dict[str, list[str]]) -> str:
    """primary：主依据层级（ok / fail / 待核）。on_topic 才算够层级。"""
    h = basis_health(record, probes)
    if h == "on_topic":
        return "ok"
    if h == "off_topic":
        return "fail"
    return "待核"  # unrouted / no_evidence：本地判不动层级，不记不合格


def assess_sufficient(record: dict, requirements: dict[str, list[str]],
                      probes: dict[str, list[str]]) -> dict:
    """sufficient：必备项清单取自注册表；本地只判一根可达性。

    返回 {type, required, reachable, 待核}：
    - required：注册表给该题型开的必备项（删表项 → 这里跟着少，无本地副本）；
    - reachable：本地判得动的可达性（装配出了打得到依据层的检索词）；
    - 依据要件一律待核，不记缺。
    """
    qtype = classify_type(record["question"])
    required = list(requirements.get(qtype) or [])
    hints = extract_hints(record["question"])
    # 唯一本地可达性判据：本轮计划有没有为该题装配出打得到依据层的检索词。
    reachable = bool(hints) and any(probes.get(h) for h in hints)
    pending = [item for item in required]  # 依据要件本地判不动，一律待核
    return {"type": qtype, "required": required,
            "reachable": reachable, "待核": pending}


def assess_caveat(record: dict) -> dict:
    """caveat：题面前提四轴（地区/主体/时点/金额）缺哪根记哪根。

    「题面没交代主体就给具体数额」的题：金额轴在、主体轴缺，
    真到手上光题面撑不起结论，答的时候必须先声明假设或拒答。
    """
    q = record["question"]
    missing = [axis for axis, pat in _AXES.items() if not pat.search(q)]
    has_amount = not ("金额" in missing)
    risk = has_amount and "主体" in missing
    return {"missing_axes": missing, "amount_without_subject": risk}


# ---------------------------------------------------------------- 主流程

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sample", type=int, default=0, help="抽样题数，0=全量")
    ap.add_argument("--validity", default="ok", help="时效档过滤：ok / review / stale / all")
    ap.add_argument("--labeled-only", action="store_true",
                    help="只在有标注的题上跑（先按标注筛、再抽样）")
    ap.add_argument("--dump-labels", action="store_true",
                    help="导出 {question, type} 供人工核对标注")
    ap.add_argument("--json", action="store_true", help="逐题明细 JSON 输出")
    a = ap.parse_args()

    requirements = load_requirements()
    labels: dict[str, str] = {}
    if LABELS.exists():
        labels = json.loads(LABELS.read_text(encoding="utf-8"))

    records = [json.loads(x) for x in
               (EVAL / "data" / "tax_eval_set.jsonl").read_text(encoding="utf-8").splitlines()
               if x.strip()]
    if a.validity != "all":
        records = [r for r in records if r.get("validity", "ok") == a.validity]
    if a.labeled_only:
        records = [r for r in records if r["question"] in labels]
    if a.sample:
        records = records[:a.sample]

    if a.dump_labels:
        for r in records:
            print(json.dumps({"question": r["question"],
                              "auto_type": classify_type(r["question"]),
                              "label": labels.get(r["question"])},
                             ensure_ascii=False))
        return 0

    probes: dict[str, list[str]] = {}
    for r in records:
        for h in extract_hints(r["question"]):
            if h not in probes:
                g = FH.fetch_law(h)
                probes[h] = [x for rows in g.values() for x in rows]

    tally = {"typing": {"ok": 0, "fail": 0, "待核": 0},
             "primary": {"ok": 0, "fail": 0, "待核": 0}}
    caveat_missing: dict[str, int] = {}
    caveat_risk = 0
    sufficient_reachable = sufficient_total = 0
    details = []
    for r in records:
        t = assess_typing(r)
        p = assess_primary(r, probes)
        s = assess_sufficient(r, requirements, probes)
        c = assess_caveat(r)
        tally["typing"][t if t in tally["typing"] else "待核"] += 1
        tally["primary"][p if p in tally["primary"] else "待核"] += 1
        for axis in c["missing_axes"]:
            caveat_missing[axis] = caveat_missing.get(axis, 0) + 1
        caveat_risk += int(c["amount_without_subject"])
        sufficient_total += 1
        sufficient_reachable += int(bool(s["reachable"]))
        if a.json:
            details.append({"key": r["key"][:30], "typing": t, "primary": p,
                            "sufficient": s, "caveat": c,
                            "label": labels.get(r["question"])})
    n = len(records) or 1
    print(json.dumps({
        "records": len(records),
        "typing": tally["typing"],
        "primary": tally["primary"],
        "sufficient": {"reachable": f"{sufficient_reachable}/{sufficient_total}",
                       "note": "必备项清单取自 data/evidence_requirements.json；"
                               "依据要件本地判不动一律记待核，不记缺"},
        "caveat": {"missing_axes": caveat_missing,
                   "amount_without_subject": caveat_risk},
        "labels_loaded": len(labels),
    }, ensure_ascii=False, indent=2))
    if a.json:
        for d in details:
            print(json.dumps(d, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
