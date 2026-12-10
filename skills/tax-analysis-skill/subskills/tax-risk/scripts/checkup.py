#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""整体体检编排（3.63.2 起，母技能工具，本地）。

这是一条**编排线**，不是第五种输出形态：读一份「这次交来了哪些材料」的清单，说出
⑥ 那五条既有模块线里哪几条现在能跑、按什么顺序跑、每块的落点在哪一节，以及缺材料的
块「缺什么、补回来交给谁」。它自己不判风险、不算分、不下结论——判据全在五引擎与
⑦ 那份清单里，本脚本只负责把「本块未执行」这件事机械地摆出来（⑦ 第 25 条的落地形态）。

为什么不让 Agent 自己临时串：五块的先后与「无诊断就没有处方」这类闸门是固定的，
固定流程该由脚本管；哪些缺口要紧、怎么向读者解释，才是语义判断，留给 Agent。

因此本脚本刻意不做的事（`tests/test_risk_checkup.py` 逐条钉住）：
- 不读 `data/` 注册表、不含任何政策数值（税率、阈值、限额都不在这里）；
- 不写盘（清单从文件读进来，结果只 print）；
- 不输出「无风险／通过／正常」这类收口话术——出现就等于替读者下了结论；
- 不输出分数、等级、条数统计：数字只许是年份、步序与「第 N 条」这种引用。

跑法：
    python subskills/tax-risk/scripts/checkup.py --schema
    python subskills/tax-risk/scripts/checkup.py --manifest m.json
    python subskills/tax-risk/scripts/checkup.py --manifest m.json --json
"""
from __future__ import annotations

import argparse
import json
import sys

MATERIAL_KEYS = (
    "contracts",
    "ledger_rows",
    "ledger_params",
    "invoice_files",
    "inspection_domains",
    "inspection_answers",
    "prior_diagnosis",
)

SCHEMA = {
    "_说明": "体检材料清单；缺哪类就不给哪个键——不给不等于不涉及",
    "target": {"year": 2025, "entity": "受检主体", "place": "受检地"},
    "materials": {
        "contracts": ["一次交来的合同标识或文件名"],
        "ledger_rows": ["账套里的结构化行：科目＋金额"],
        "ledger_params": {"参数名": {"值": "...", "来源": "URL 或文号"}},
        "invoice_files": ["原始发票 Excel 文件路径"],
        "inspection_domains": ["检查域代号，取自 tax_inspect.py --list"],
        "inspection_answers": {
            "问询单元代号": {"材料": "...", "回答": "...", "数值": "...",
                          "口径年度": "...", "口径依据": "..."}
        },
        "prior_diagnosis": ["上一轮盘出的缺口，tax_inspect 或 tax_ledger 的输出"],
    },
}


def _bad(msg: str) -> int:
    print("用法：python subskills/tax-risk/scripts/checkup.py --schema | --manifest m.json [--json]",
          file=sys.stderr)
    print("[ERROR] " + msg, file=sys.stderr)
    return 2


def load_manifest(path: str):
    try:
        with open(path, encoding="utf-8") as fh:
            raw = fh.read()
    except OSError as e:
        return None, f"读不到清单文件：{e}"
    try:
        doc = json.loads(raw)
    except ValueError as e:
        return None, f"清单不是合法 JSON：{e}"
    if not isinstance(doc, dict):
        return None, "清单顶层要是一个 JSON 对象"
    materials = doc.get("materials")
    if materials is None:
        return None, "清单里缺 materials 这一块（整块缺失不等于每类都没有）"
    if not isinstance(materials, dict):
        return None, "materials 要是一个 JSON 对象"
    unknown = [k for k in materials if k not in MATERIAL_KEYS]
    if unknown:
        return None, ("materials 里有认不出的材料项：" + "、".join(sorted(unknown))
                      + "。认识的只有这些：" + "、".join(MATERIAL_KEYS))
    return doc, None


def has(materials: dict, key: str) -> bool:
    got = materials.get(key)
    return bool(got) if isinstance(got, (list, dict, str)) else got is not None


def plan(doc: dict) -> dict:
    materials = doc.get("materials") or {}
    target = doc.get("target") if isinstance(doc.get("target"), dict) else {}
    got = {k: has(materials, k) for k in MATERIAL_KEYS}

    steps = []
    pending = []

    def add(order, env, module, applicable, command, landing, reason="", note="",
           next_command=""):
        row = {"order": order, "环节": env, "module": module,
               "applicable": applicable, "landing": landing}
        if command:
            row["command"] = command
        if next_command:
            row["next_command"] = next_command
        if not applicable:
            row["reason"] = reason
            row["landing_note"] = note
        steps.append(row)

    # 1 多合同受理
    add(1, "多合同受理", "tax_intake", got["contracts"],
        "python subskills/tax-risk/scripts/tax_intake.py --blank",
        "「风险自检专用输出」多合同受理条件块",
        reason="未提供合同",
        note="本块未执行：缺一次交来的合同文本（含主体、标的、价款与履行节点）",
        next_command="python subskills/tax-risk/scripts/tax_intake.py --intake contracts.json")

    # 2 账套巡检
    ledger_ready = got["ledger_rows"]
    add(2, "账套巡检", "tax_ledger", ledger_ready,
        "python subskills/tax-risk/scripts/tax_ledger.py --ledger ledger.json" if ledger_ready else "",
        "「风险自检专用输出」账套巡检条件块",
        reason="未提供账套行",
        note="本块未执行：缺账套科目＋金额的结构化行")
    if ledger_ready and not got["ledger_params"]:
        pending.append({"module": "tax_ledger",
                        "command": "python subskills/tax-risk/scripts/tax_ledger.py --pending",
                        "hand_to": "母技能 ③ 检回带来源的参数，再用 --params 传回"})

    # 3 发票清单巡检（第五块引擎；只读用户给的 Excel，不依赖平台、不判风险）
    add(3, "发票清单巡检", "tax_invoice", got["invoice_files"],
        "python subskills/tax-risk/scripts/tax_invoice.py --invoice invoices.xlsx --params p.json"
        if got["invoice_files"] else "",
        "「风险自检专用输出」发票清单巡检条件块",
        reason="未提供发票文件",
        note="本块未执行：缺原始发票 Excel；口径参数取 tax_invoice.py --pending")
    if got["invoice_files"]:
        pending.append({"module": "tax_invoice",
                        "command": "python subskills/tax-risk/scripts/tax_invoice.py --pending",
                        "hand_to": "按检索词取带来源的统计口径，再用 --params 传回"})

    # 4 稽查模拟
    inspect_ready = got["inspection_domains"] and got["inspection_answers"]
    add(4, "稽查模拟", "tax_inspect", inspect_ready,
        "python subskills/tax-risk/scripts/tax_inspect.py --scenario 常规 --domain <检查域> --answers a.json"
        if inspect_ready else "",
        "「风险自检专用输出」稽查模拟问询式",
        reason="缺检查域与回答的配对" if not inspect_ready else "",
        note="本块未执行：缺检查域代号或对应的回答（只给一边就是一场单边检查）")
    if got["inspection_domains"] and not got["inspection_answers"]:
        pending.append({"module": "tax_inspect",
                        "command": "python subskills/tax-risk/scripts/tax_inspect.py --list --domain <检查域>",
                        "hand_to": "母技能 ② 向委托人补材料，取回答的出处与口径年度"})

    # 5 内控生成（环节名与 SKILL ⑥ 那条粗体模块线逐字一致；无诊断就没有处方）
    add(5, "内控生成", "tax_control", got["prior_diagnosis"],
        "python subskills/tax-risk/scripts/tax_control.py --diagnosis gaps.json" if got["prior_diagnosis"] else "",
        "六段式的「制度与流程」条件块",
        reason="未提供上一轮盘出的缺口",
        note="本块未执行：缺上一轮盘出的缺口——无诊断不生成"
             "（tax_control.NeedsDiagnosis）；只要通用模板须另写明假设")
    if not got["prior_diagnosis"]:
        pending.append({"module": "tax_control",
                        "command": "python subskills/tax-risk/scripts/tax_control.py --list",
                        "hand_to": "先跑上面的巡检与问询取缺口，缺口确认后才谈整改"})

    return {"target": target, "steps": steps, "pending": pending,
            "checkpoint_required": True, "disclaimer_required": True}


def render_human(out: dict) -> str:
    lines = []
    t = out.get("target") or {}
    who = "／".join(x for x in (str(t.get("entity") or ""), str(t.get("place") or "")) if x)
    head = "整体体检执行计划"
    if t.get("year"):
        head += f"（年度 {t['year']}）"
    if who:
        head += f"：{who}"
    lines.append(head)
    lines.append("")
    for s in out["steps"]:
        mark = "可跑" if s["applicable"] else "未执行"
        lines.append(f"{s['order']}. {s['环节']}（{s['module']}）——{mark}")
        if s.get("command"):
            lines.append(f"   命令：{s['command']}")
        if s.get("next_command"):
            lines.append(f"   续：{s['next_command']}")
        if not s["applicable"]:
            lines.append(f"   原因：{s['reason']}")
            lines.append(f"   {s['landing_note']}")
        lines.append(f"   落点：{s['landing']}")
    lines.append("")
    if out["pending"]:
        lines.append("待补（本脚本不代跑，也不代填）：")
        for p in out["pending"]:
            lines.append(f"- {p['module']}：{p['command']} → {p['hand_to']}")
    else:
        lines.append("待补：无——五块的输入材料都给齐了，仍逐块独立判定，不折合总分。")
    lines.append("")
    lines.append("提示：中／高等级条目前要先落 CHECKPOINT（⑥ 的确认闸门）；"
                 "每条要带依据链与来源；各块条目各判各的，不折成总分或单一等级（⑦ 第 28 条）。")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="checkup.py", add_help=True,
        description="税务风险整体体检的编排器：说清该跑哪几块、缺什么、落点在哪，不判风险。")
    ap.add_argument("--schema", action="store_true", help="打印材料清单的结构")
    ap.add_argument("--manifest", metavar="PATH", help="体检材料清单（JSON 文件）")
    ap.add_argument("--json", action="store_true", dest="as_json",
                    help="以 JSON 输出执行计划")
    args = ap.parse_args(argv)

    if args.schema:
        print(json.dumps(SCHEMA, ensure_ascii=False, indent=2))
        return 0
    if not args.manifest:
        return _bad("既没给 --schema 也没给 --manifest")

    doc, err = load_manifest(args.manifest)
    if err:
        return _bad(err)
    out = plan(doc)
    if args.as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(render_human(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
