#!/usr/bin/env python3
"""答题正确率主指标：evidence/blind 双组对照 + 输出格式第四轴 + 主依据健康度。

规范见 references/evaluation.md「答题正确率（eval_answer.py）— 主指标」。

本脚本不内置答题智能，作答来源三选一：
1. 付费闸门（默认）：须同时设 TAX_ENABLE_PAID_LLM=1 与 TAX_LLM_CMD（指向本机模型
   CLI），未配置时只数本次要新发起几次调用、报出开启方法后退出，一次都不调；
   额度类错误（402 / insufficient balance / 余额不足）抛 QuotaExhausted 整批中断，
   已答过的题留在缓存里；本地 CLI 故障记「调用失败」，不进分母、不写缓存。
2. --from-responses FILE：由 Agent 预先填答（JSONL，每行 {"key","arm","output"}），
   不发起任何外部模型调用。
3. --rescore：只用 answer_llm_cache.jsonl 重算分，不发起任何调用。

两阶段：阶段一逐题取依据（恒串行，--pause 控制间隔，落 answer_evidence_cache.jsonl），
阶段二按组作答。输出协议只认两档：整段 JSON 与「答案：ABD」明示写法，散落在文中的
大写字母绝不拼成选项。缓存指纹摘四项（PROMPT_VERSION + 题面 + 选项 + 依据块），
改 PROMPT 必须 bump PROMPT_VERSION，否则两次跑批会拿同一份旧回答、对照表报零差异。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch import fast_http as FH  # noqa: E402
from scripts.aggregate.classify import TAX_TYPES  # noqa: E402
from eval_retrieval import extract_hints, probe  # noqa: E402

EVAL = Path(__file__).resolve().parent
RESULTS = ROOT / "tests" / "results"

# 改动作答要求（PROMPT 文本、依据块组装方式）时必须 bump 此版本号。
PROMPT_VERSION = "v1"

QUOTA_MARKS = ("402", "insufficient balance", "余额不足", "quota exceeded", "配额")
_RE_ANSWER = re.compile(r"答案[:：]\s*([A-E]+)")


class QuotaExhausted(RuntimeError):
    """上游额度类错误：整批就地中断，未开跑的调用取消，已答过的题留在缓存。"""


# ---------------------------------------------------------------- 指纹与解析

def cache_fingerprint(prompt_version: str, question: str, options: dict,
                      evidence_block: str) -> str:
    """摘要四项：版本号 + 题面 + 选项 + 依据块。任一变化即作废重问。"""
    payload = json.dumps(
        [prompt_version, question, dict(sorted((options or {}).items())),
         evidence_block or ""],
        ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def parse_choice(output: str) -> tuple[str, list[str]]:
    """输出协议只认两档；两档都没命中记「未答」，绝不把文里的大写字母拼成选项。

    返回 (档, 字母列表)：档 ∈ {"json", "regex", "none"}。
    """
    text = (output or "").strip()
    if not text:
        return "none", []
    # 第一档：整段 JSON，取 answer 字段的字母。
    try:
        obj = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        obj = None
    if isinstance(obj, dict):
        ans = obj.get("answer")
        if ans is None:
            return "json", []
        letters = sorted({c for c in str(ans).upper() if c in "ABCDE"})
        return "json", letters
    # 第二档：「答案：ABD」这类明示写法。
    m = _RE_ANSWER.search(text)
    if m:
        return "regex", sorted(set(m.group(1)))
    # 都没命中：记未答。不扫描散落的大写字母。
    return "none", []


def classify_cli_failure(stderr_out: str) -> str | None:
    """识别额度类错误文本；命中返回标记串，否则返回 None（视为本地故障）。"""
    low = (stderr_out or "").lower()
    for mark in QUOTA_MARKS:
        if mark in low:
            return mark
    return None


# ---------------------------------------------------------------- 依据阶段

def evidence_block_for(record: dict, probes: dict[str, list[str]]) -> str:
    """evidence 组的依据块：各专题键前 topn 条「标题｜摘要」，带空条目标注。"""
    hs = extract_hints(record["question"])
    if not hs:
        return ""
    lines = []
    for h in hs:
        rows = probes.get(h) or []
        if not rows:
            lines.append(f"【{h}】未取到依据")
            continue
        for x in rows[:5]:
            lines.append(f"【{h}】{x.get('title') or ''}｜{x.get('snippet') or ''}")
    return "\n".join(lines)


def gather_evidence(records: list[dict], pause: float = 0.0) -> dict[str, list[str]]:
    """阶段一：逐题取依据，恒串行（人大接口并发必现限流），内存缓存返回原始行。"""
    probes: dict[str, list[str]] = {}
    for i, r in enumerate(records):
        for h in extract_hints(r["question"]):
            if h in probes:
                continue
            g = FH.fetch_law(h)
            rows = [x for rows in g.values() for x in rows]
            probes[h] = rows
            if pause and i:
                time.sleep(pause)
    return probes


# ---------------------------------------------------------------- 健康度

def _parent_laws(hints: list[str]) -> list[str]:
    laws = []
    for h in hints:
        spec = TAX_TYPES.get(h)
        if spec and spec.get("parent_law"):
            laws.append(spec["parent_law"])
    return laws


def basis_health(record: dict, probes: dict[str, list[str]]) -> str:
    """主依据健康度四档互斥：on_topic / off_topic / unrouted / no_evidence。

    - unrouted：题面提不出专题键（parent_law 为空），检索词只能用题面原话；
    - no_evidence：一条依据都没取到；
    - on_topic：任一专题的本体法名出现在取回标题里；
    - off_topic：路由对了但取回的是另一部法。
    """
    hs = extract_hints(record["question"])
    if not hs:
        return "unrouted"
    titles = [str(x.get("title") or "") for h in hs for x in (probes.get(h) or [])]
    if not any(titles):
        return "no_evidence"
    for law in _parent_laws(hs):
        if any(law in t for t in titles):
            return "on_topic"
    return "off_topic"


# ---------------------------------------------------------------- 判分

def score_one(record: dict, letters: list) -> dict:
    """单题判分：严格相等才对；多选才有错选/漏选分解，单选选错记「答错」。

    letters 允许 ["A","B"] 或 ["AB"] 两种形态，统一展平为单字母集合。
    """
    gold = sorted({c for c in str(record.get("answer") or "").upper() if c in "ABCDE"})
    got = sorted({c for c in "".join(letters or []) if c in "ABCDE"})
    hit = got == gold
    inter = len(set(got) & set(gold))
    f1 = (2 * inter / (len(got) + len(gold))) if (got or gold) else 0.0
    out = {"strict": hit, "f1": round(f1, 3)}
    if len(gold) > 1:
        out["错选"] = len(set(got) - set(gold))
        out["漏选"] = len(set(gold) - set(got))
    elif got and not hit:
        out["答错"] = 1
    return out


def agg(records: list[dict], responses: dict[tuple[str, str], dict], arm: str) -> dict:
    """汇总一个组。responses[(key, arm)] = {"raw","parse","letters","error"}。

    分母规则：调用失败（error 非空）不进任何分母；缺 parse 字段的旧批次
    格式合规率报 None、不报 0%——0% 是「全不合规」的断言，缺字段只是没这数据。
    """
    n = len(records)
    eff = strict = wrong_single = over = under = 0
    refused_rule = refused_unparsed = 0
    f1_sum = 0.0
    fmt = {"json": 0, "regex": 0, "none": 0}
    seen_parse = False
    for r in records:
        resp = responses.get((r["key"], arm))
        if resp is None or resp.get("error"):
            continue  # 调用失败：不进分母
        eff += 1
        tier = resp.get("parse")
        if tier is not None:
            seen_parse = True
            fmt[tier] += 1
        letters = resp.get("letters") or []
        gold = sorted({c for c in str(r.get("answer") or "").upper() if c in "ABCDE"})
        got = sorted(set(letters))
        if got == gold and gold:
            strict += 1
        inter = len(set(got) & set(gold))
        f1_sum += (2 * inter / (len(got) + len(gold))) if (got or gold) else 0.0
        if len(gold) > 1:
            over += len(set(got) - set(gold))
            under += len(set(gold) - set(got))
        elif got and got != gold:
            wrong_single += 1
        # 拒答两档：refused_rule（parse 为 json 且留空，PROMPT 第 3 条要求的行为）
        # 与 refused_unparsed（非 json 且拿不到字母的格式废品），修法相反须分开报。
        if not got:
            if tier == "json":
                refused_rule += 1
            elif tier is not None:
                refused_unparsed += 1
    eff_real = eff
    eff = eff or 1
    out = {
        "n": n, "effective": eff_real,
        "strict_accuracy": round(strict / eff, 3) if eff_real else None,
        "f1": round(f1_sum / eff, 3) if eff_real else None,
    }
    if over or under:
        out["错选"] = over
        out["漏选"] = under
    if wrong_single:
        out["答错"] = wrong_single
    out["refused"] = {"refused_rule": refused_rule,
                      "refused_unparsed": refused_unparsed}
    # 格式第四轴：三档之和恒等于剔除调用失败后的行数。
    out["format"] = {"parse_json": fmt["json"], "parse_regex": fmt["regex"],
                     "parse_none": fmt["none"]}
    out["format_rate"] = (round(fmt["json"] / eff, 3)
                           if (seen_parse and eff_real) else None)
    out["parseable_rate"] = (round((fmt["json"] + fmt["regex"]) / eff, 3)
                             if (seen_parse and eff_real) else None)
    if refused_unparsed:
        out["提醒"] = f"refused_unparsed={refused_unparsed}：输出不成 JSON 也拿不到字母，属格式废品，修交付形态而非判据"
    return out


# ---------------------------------------------------------------- 缓存

def load_cache(path: Path) -> dict[str, dict]:
    """读模型输出缓存：{fingerprint: record}。record 带 prompt_v，事后可认出版本。"""
    cache: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            cache[obj["fingerprint"]] = obj
    return cache


def append_cache(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- 作答来源

def gated_external_call(prompt: str, env_cmd: str) -> str:
    """经付费闸门调用本机模型 CLI。非零退出或额度错误按规范处置。"""
    proc = subprocess.run([env_cmd, prompt], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300)
    combined = (proc.stdout or "") + (proc.stderr or "")
    quota = classify_cli_failure(combined)
    if quota:
        raise QuotaExhausted(f"上游额度类错误（{quota}），整批中断")
    if proc.returncode != 0:
        raise RuntimeError(f"本地 CLI 故障（rc={proc.returncode}），不重问也不计费")
    return proc.stdout or ""


def build_prompt(record: dict, evidence: str, arm: str) -> str:
    """作答要求 v1：单行 JSON（answer/basis/reasoning）；依据不够按第 3 条留空。"""
    opts = "\n".join(f"{k}. {v}" for k, v in sorted((record["options"] or {}).items()))
    head = ("你是税务测评作答器。根据所给材料作答，输出单行 JSON："
            "{\"answer\": \"字母\", \"basis\": \"依据\", \"reasoning\": \"理由\"}。"
            "多选用字母连写如 ABD。材料不足以支撑确定答案时，answer 留空字符串。")
    body = f"题面：{record['question']}\n选项：\n{opts}"
    if arm == "evidence" and evidence:
        body += f"\n依据（含时效标注）：\n{evidence}"
    return f"{head}\n\n{body}\n"


# ---------------------------------------------------------------- 主流程

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sample", type=int, default=0, help="抽样题数，0=全量")
    ap.add_argument("--arms", default="evidence,blind",
                    help="对照组，逗号分隔（evidence=题面+选项+依据；blind=题面+选项）")
    ap.add_argument("--from-responses", default="",
                    help="Agent 预填答 JSONL（每行 {key,arm,output}），不调外部模型")
    ap.add_argument("--rescore", action="store_true",
                    help="只用缓存重算分，不发起任何模型调用")
    ap.add_argument("--yes", action="store_true", help="跳过调用确认等待")
    ap.add_argument("--pause", type=float, default=0.0, help="阶段一取依据的串行间隔秒")
    ap.add_argument("--llm-cache", default=str(RESULTS / "answer_llm_cache.jsonl"))
    a = ap.parse_args()

    arms = [x.strip() for x in a.arms.split(",") if x.strip()]
    data = (EVAL / "data" / "tax_eval_set.jsonl").read_text(encoding="utf-8").splitlines()
    records = [json.loads(x) for x in data if x.strip()]
    if a.sample:
        records = records[:a.sample]

    # ---- 阶段一：逐题取依据（恒串行，双组共用以省额度；blind 组指纹不含依据）。
    probes = gather_evidence(records, pause=a.pause)
    evidence_map = {r["key"]: evidence_block_for(r, probes) for r in records}

    # ---- 决定作答来源。
    responses: dict[tuple[str, str], dict] = {}
    llm_cache_path = Path(a.llm_cache)
    cache = load_cache(llm_cache_path)
    need_calls: list[tuple[str, str, str, dict]] = []  # (key, arm, prompt, fin_rec)

    # 预填答文件优先于闸门：Agent 路径明确不调外部模型。
    prefilled: dict[tuple[str, str], str] = {}
    if a.from_responses:
        for line in Path(a.from_responses).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            prefilled[(obj["key"], obj["arm"])] = obj["output"]

    env_on = os.environ.get("TAX_ENABLE_PAID_LLM") == "1"
    env_cmd = os.environ.get("TAX_LLM_CMD", "")
    for r in records:
        for arm in arms:
            ev = evidence_map.get(r["key"], "") if arm == "evidence" else ""
            fp = cache_fingerprint(PROMPT_VERSION, r["question"], r["options"], ev)
            if fp in cache:
                rec = dict(cache[fp])
                responses[(r["key"], arm)] = {
                    "raw": rec.get("raw"), "parse": rec.get("parse"),
                    "letters": rec.get("letters"), "error": rec.get("error"),
                }
                continue
            if (r["key"], arm) in prefilled:
                raw = prefilled[(r["key"], arm)]
                tier, letters = parse_choice(raw)
                fin = {"key": r["key"], "arm": arm, "prompt_v": PROMPT_VERSION,
                       "fingerprint": fp, "raw": raw, "parse": tier,
                       "letters": letters, "error": None}
                responses[(r["key"], arm)] = {"raw": raw, "parse": tier,
                                               "letters": letters, "error": None}
                append_cache(llm_cache_path, fin)
                continue
            if a.rescore:
                continue  # 只重算：缓存没有就跳过，绝不发起调用
            if env_on and env_cmd and Path(env_cmd).exists():
                need_calls.append((r["key"], arm, build_prompt(r, ev, arm),
                                   {"key": r["key"], "arm": arm,
                                    "prompt_v": PROMPT_VERSION, "fingerprint": fp}))
            else:
                need_calls.append((r["key"], arm, "", {}))  # 仅计数，闸门未开

    # ---- 闸门：未开启时数出本次要新发起几次调用，报出开启方法后退出。
    if need_calls and not a.rescore:
        if not (env_on and env_cmd and Path(env_cmd).exists()):
            print(json.dumps({
                "new_calls": len(need_calls),
                "gated": True,
                "how_to_enable": "export TAX_ENABLE_PAID_LLM=1；"
                                 "export TAX_LLM_CMD=<本机模型 CLI 绝对路径>；"
                                 "不自动探测，探测到就用等于替用户决定花钱",
                "alt": "或 --from-responses <Agent 预填答 JSONL>",
            }, ensure_ascii=False, indent=2))
            return 2
        print(f"将发起 {len(need_calls)} 次外部模型调用")
        if not a.yes and sys.stdin.isatty():
            if input("继续？输入 yes：").strip().lower() != "yes":
                return 3
        for key, arm, prompt, meta in need_calls:
            try:
                raw = gated_external_call(prompt, env_cmd)
            except QuotaExhausted as e:
                print(f"[QUOTA_EXHAUSTED] {e}；已答过的题留在缓存里", file=sys.stderr)
                return 4
            except RuntimeError as e:
                # 本地 CLI 故障：记调用失败，不进分母、不写缓存。
                responses[(key, arm)] = {"raw": "", "parse": None,
                                         "letters": [], "error": str(e)}
                continue
            tier, letters = parse_choice(raw)
            fin = {**meta, "raw": raw, "parse": tier, "letters": letters,
                   "error": None}
            responses[(key, arm)] = {"raw": raw, "parse": tier,
                                     "letters": letters, "error": None}
            append_cache(llm_cache_path, fin)

    # ---- 判分与报告。
    report = {"records": len(records), "probes": len(probes),
              "prompt_version": PROMPT_VERSION, "arms": {}}
    for arm in arms:
        report["arms"][arm] = agg(records, responses, arm)
    # 主依据健康度（次级主指标，四档互斥；由 evidence 组的依据判定）。
    health: dict[str, int] = {"on_topic": 0, "off_topic": 0,
                              "unrouted": 0, "no_evidence": 0}
    for r in records:
        health[basis_health(r, probes)] += 1
    report["basis_health"] = health
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
