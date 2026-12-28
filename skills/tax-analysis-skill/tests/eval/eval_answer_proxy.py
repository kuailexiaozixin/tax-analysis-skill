#!/usr/bin/env python3
"""1001 题答题基线（非模型答题）：仅用检索证据与选项的字面重合度作答。

注意：这不是 tax-analysis-skill 的真实答对率（真实答题由 Agent 按阶段三规程完成）。
本脚本只给一个可复核的检索证据下界：若连证据匹配都无法选出标准答案，
说明检索覆盖或时效甄别还有缺口；真实答对率须在配置模型 CLI 后运行
eval_answer.py（evidence/blind 双组）测得。

新增：输出格式作为第四根轴（format_rate / parseable_rate / refused_rule / refused_unparsed），
用于评估模型答题时输出的格式合规情况。
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch import fast_http as FH  # noqa: E402
from eval_retrieval import extract_hints  # noqa: E402

EVAL = Path(__file__).resolve().parent
_STOP = {"的", "了", "是", "在", "和", "与", "或", "对", "不", "应", "为", "按", "由",
         "以", "其", "该", "税", "规定", "下列", "关于", "正确", "表述", "说法"}


def grams(s: str) -> set[str]:
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", s or "")
    return {s[i:i + 2] for i in range(len(s) - 1)} - _STOP


def probe_text(key: str) -> str:
    g = FH.fetch_law(key)
    return " ".join(" ".join(str(x.get(k) or "") for k in ("title", "snippet"))
                    for rows in g.values() for x in rows)


def classify_output_format(output: str) -> tuple[str, bool, bool]:
    """按输出文本判断输出格式及拒答归属。

    返回 (format_type, is_refused_rule, is_refused_unparsed)：
    - format_type: "json" / "regex" / "none"
    - is_refused_rule: 输出为合法 JSON，但按 PROMPT 第3条要求留空（answer 为空/无字母）
    - is_refused_unparsed: 既非 JSON 也非 "答案：X" 格式（拿不到字母）
    """
    parse_json = False
    try:
        parsed = json.loads(output)
        parse_json = True
    except (json.JSONDecodeError, ValueError):
        parse_json = False

    regex_match = re.search(r"答案[:：]\s*([A-Z]+)", output)
    parse_regex = regex_match is not None

    if parse_json:
        fmt = "json"
    elif parse_regex:
        fmt = "regex"
    else:
        fmt = "none"

    is_refused_rule = False
    is_refused_unparsed = False

    if parse_json:
        if isinstance(parsed, dict):
            ans = parsed.get("answer", "") or ""
            pick_letters = set(ans.replace(" ", "").split(",")) if ans else set()
            if not pick_letters:
                # 合法 JSON 但 answer 留空 -> 协议性留空
                is_refused_rule = True
        else:
            # JSON 但非对象（如数组/数字）-> 拿不到 answer 字段，按格式废品计
            is_refused_unparsed = True
    elif not parse_regex:
        # 既非 JSON 也非 regex -> 格式废品
        is_refused_unparsed = True

    return fmt, is_refused_rule, is_refused_unparsed


def make_synthetic_output(kind: str, picked: str = "") -> str:
    """根据 proxy 判定生成演示用合成输出。

    - kind == "abstain": 输出"无法确定"（parse_none）
    - kind == "strict": 输出 {"answer": picked}（parse_json）
    - kind == "partial": 输出 "答案：picked"（parse_regex）
    """
    if kind == "abstain":
        return "无法确定"
    if kind == "strict":
        return json.dumps({"answer": picked}, ensure_ascii=False)
    if kind == "partial":
        return f"答案：{picked}"
    raise ValueError(f"unknown kind {kind}")


def main():
    records = [json.loads(x) for x in
               (EVAL / "data" / "tax_eval_set.jsonl").read_text(encoding="utf-8").splitlines()
               if x.strip()]
    cache: dict[str, str] = {}
    strict = partial = abstain = 0
    valid_total = 0
    by_validity: dict[str, list[int]] = {}
    # format metrics counters
    fmt_json = fmt_regex = fmt_none = 0
    refused_rule = refused_unparsed = 0

    for r in records:
        hs = extract_hints(r["question"])
        for h in hs:
            if h not in cache:
                cache[h] = probe_text(h)
        ev = grams(" ".join(cache[h] for h in hs))
        gold = set(str(r["answer"]).replace(" ", "").split(",")) if r.get("answer") else set()
        opts = r.get("options") or {}
        scores = {k: len(grams(v) & ev) for k, v in opts.items()}
        best = max(scores.values()) if scores else 0
        pick = {k for k, v in scores.items() if v == best and best > 0} if best else set()

        # 判定 kind：abstain / strict / partial（与原计数器语义一致）
        if not pick:
            kind = "abstain"
            abstain += 1
        elif pick == gold:
            kind = "strict"
            strict += 1
        elif pick & gold:
            kind = "partial"
            partial += 1
        else:
            # 选了错误选项且与 gold 无交集：原语义不计入三项
            kind = "abstain"

        # 生成合成输出并分类
        picked = list(pick)[0] if pick else ""
        synthetic_output = make_synthetic_output(kind, picked)
        fmt, rr, ru = classify_output_format(synthetic_output)
        if fmt == "json":
            fmt_json += 1
        elif fmt == "regex":
            fmt_regex += 1
        else:
            fmt_none += 1
        refused_rule += rr
        refused_unparsed += ru

        if r.get("validity") == "ok":
            valid_total += 1
        v = r.get("validity", "ok")
        by_validity.setdefault(v, [0, 0])
        by_validity[v][0] += 1
        by_validity[v][1] += int(bool(pick) and pick == gold)

    n = len(records) or 1

    # === 第四根轴指标 ===
    # evaluation.md 定义：
    #   format_rate：整段 JSON 占比 = parse_json / n
    #   parseable_rate：真的拿到选项字母的占比 = (parse_json + parse_regex) / n
    format_rate = round(fmt_json / n, 3)
    parseable_rate = round((fmt_json + fmt_regex) / n, 3)

    print(json.dumps({
        "records": n, "probes": len(cache),
        "strict_accuracy_proxy": round(strict / n, 3),
        "partial_proxy": round(partial / n, 3),
        "abstain": abstain,
        "strict_on_current_validity_only": round(strict / (valid_total or 1), 3),
        "by_validity": {k: f"{v[1]}/{v[0]}" for k, v in by_validity.items()},
        # 第四根轴：输出格式指标
        "format": {
            "parse_json": fmt_json,
            "parse_regex": fmt_regex,
            "parse_none": fmt_none,
            "format_rate": format_rate,
            "parseable_rate": parseable_rate,
        },
        # 拒答两档拆分
        "refused": {
            "refused_rule": refused_rule,  # 协议性留空（按 PROMPT 第3条）
            "refused_unparsed": refused_unparsed,  # 格式废品（拿不到字母）
        },
        "note": "检索证据字面重合基线，非模型答题答对率；format 轴为 proxy 合成输出示例",
    }, ensure_ascii=False, indent=2))

    # evaluation.md：报告里只要有 refused_unparsed 就打出提醒
    if refused_unparsed > 0:
        print(f"[提醒] refused_unparsed={refused_unparsed}：存在非 JSON 且拿不到字母的输出，"
              f"属于格式废品，需修交付形态而非判据。", file=sys.stderr)


if __name__ == "__main__":
    main()