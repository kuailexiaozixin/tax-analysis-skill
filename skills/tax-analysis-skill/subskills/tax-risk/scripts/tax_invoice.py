#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发票清单巡检：读原始发票 Excel，产出按月的进项/销项/票种/状态/客商统计。

这一层是账套巡检（`tax_ledger`）之外的第五块能力：账套给的是科目＋金额的结构化行，
发票给的是开票明细——要把明细聚成「这个月进了多少、销了多少、几个票种、几家客商」的
统计事实，才谈得上进销项层的规则。它只出**统计事实与口径引用**，不判风险、不出税额：
税负率、红冲率、集中度这些判据住在 `ledger_rules.json`，由 `tax_ledger` 去判。

守三条本地纪律：
- **不依赖平台**：只读用户给的 xlsx 文件（openpyxl），不联网、不调任何平台接口。
- **参数带来源**：所有统计口径（哪列是金额、红冲算不算、集中度取几家）都在
  `invoice_rules.json` 里带检索词与 law_hint，值由用户/③检回并带来源喂进来；口径没回填
  的那一块整块不统计，状态记「待核」并回吐该补什么，绝不拿就近列顶位。
- **零数值**：注册表与代码里都不存政策数值；金额、家数都来自参数或数据本身。

四态引用 `tax_coverage.STATES`，两类缺口与动作引用 `tax_inspect`，与本子技能其余四枚同源。

用法：
    python subskills/tax-risk/scripts/tax_invoice.py --list
    python subskills/tax-risk/scripts/tax_invoice.py --pending
    python subskills/tax-risk/scripts/tax_invoice.py --invoice book.xlsx --params params.json
    python subskills/tax-risk/scripts/tax_invoice.py --invoice book.xlsx --params params.json \
        --month 2024-06 --json
"""

import argparse
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
# 3.65.0 共置：tax_inspect 是同目录兄弟；tax_coverage 在母技能 scripts/engines/。
# 两段都挂上，让命令行单跑也能 import（与 tax_ledger 的引导层同一意图，补齐 engines 那一段）。
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
sys.path.insert(0, str(HERE.parents[2] / "scripts" / "engines"))

import tax_coverage    # noqa: E402
import tax_inspect     # noqa: E402

REGISTRY_PATH = HERE.parent / "data" / "invoice_rules.json"

RULE_KEYS = ("代号", "名称", "作用", "参数", "law_hint", "依据")
PARAM_KEYS = ("名", "检索词", "law_hint")
DIMENSIONS = ("月度进项", "月度销项", "票种分布", "状态分布", "客商集中度")
# 口径项名里塞「取前5家」等于把数抄进骨架，这几格禁阿拉伯数字；
# 代号（INV01 这种序号）与依据里的文号是标识不是政策数值，不在禁列。
DIGIT_FREE = ("名称", "作用", "参数.名", "参数.检索词")

STATES = tax_coverage.STATES
VERIFIED, LACK, NA, TO_VERIFY = (tax_coverage.SATISFIED, tax_coverage.LACK,
                                 tax_coverage.NA, tax_coverage.TO_VERIFY)
GAP_MISSING, GAP_CALIBER = tax_inspect.GAP_MISSING, tax_inspect.GAP_CALIBER
GAP_ACTION = tax_inspect.GAP_ACTION
COVERAGE_COMPLETE, COVERAGE_PARTIAL = (tax_inspect.COVERAGE_COMPLETE,
                                       tax_inspect.COVERAGE_PARTIAL)
NO_COLUMN_NOTE = ("发票表里没有这一列或这类取值，只能说『未提供，无法统计』，"
                  "不写成『没有发生』")


class NeedsInvoice(Exception):
    """没给发票文件就不统计：这一层不拿题面推断票面上的数。"""


class NoOpenpyxl(Exception):
    """读 xlsx 需要 openpyxl；缺了就说明怎么装，不静默改用别的方式读。"""


def _scan_no_digits(value, where, field):
    blob = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    hit = sorted({c for c in blob if c.isdigit()})
    if hit:
        raise ValueError(f"{where} 的『{field}』里出现数字 {''.join(hit)}："
                         f"口径的家数、门槛一律走参数，注册表与代码都不存")


def _nonempty(value, where, field):
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{where} 的『{field}』是空的——空格子看起来有内容其实判不动")
    return text


def validate(reg: dict) -> None:
    note = reg.get("_说明") or {}
    for field, want in (("口径字段", RULE_KEYS), ("参数字段", PARAM_KEYS),
                        ("统计维度", DIMENSIONS), ("状态值域", STATES),
                        ("不许出现数字的格子", DIGIT_FREE)):
        if note.get(field) != list(want):
            raise ValueError(f"注册表『_说明.{field}』与代码常量不一致：\n"
                             f"  代码   = {list(want)}\n  注册表 = {note.get(field)}")
    rules = reg.get("口径")
    if not isinstance(rules, list) or not rules:
        raise ValueError("注册表里没有『口径』清单")
    codes = [r.get("代号") for r in rules]
    if len(set(codes)) != len(codes):
        raise ValueError(f"口径代号重复：{codes}")
    seen = {}
    for rule in rules:
        code = str(rule.get("代号") or "（无代号）")
        where = f"口径 {code}"
        for field in RULE_KEYS:
            if field not in rule:
                raise ValueError(f"{where} 缺『{field}』这一格")
        if not re.fullmatch(r"[A-Z]{2,4}\d+", code):
            raise ValueError(f"口径代号 {code} 不是「字母＋序号」的形态（如 INV01）")
        for field in ("名称", "作用"):
            _nonempty(rule[field], where, field)
        for field in ("名称", "作用"):
            _scan_no_digits(rule[field], where, field)
        param_names = [p["名"] for p in rule["参数"]]
        for p in rule["参数"]:
            for key in PARAM_KEYS:
                if key not in p:
                    raise ValueError(f"{where} 的参数缺『{key}』这一格")
            _nonempty(p["law_hint"], where, "参数的 law_hint")
            _scan_no_digits(p["名"], where, "参数.名")
            _scan_no_digits(p["检索词"], where, "参数.检索词")
            if p["名"] in seen:
                raise ValueError(f"参数名「{p['名']}」在 {where} 与 {seen[p['名']]} "
                                 f"两处都用——回填的是一张扁平参数表，同名会共用一个值")
            seen[p["名"]] = where
        # 列参数是「这一项认哪一列」的指针，必须是本项声明过的参数名；写错了引擎找不到列。
        colp = rule.get("列参数")
        if colp is not None and colp not in param_names:
            raise ValueError(f"{where} 的『列参数』指向「{colp}」，但它不在本项参数清单里")
        for text in rule["依据"]:
            _nonempty(text, where, "依据")


def load(path: Path = None) -> dict:
    reg = json.loads((path or REGISTRY_PATH).read_text(encoding="utf-8"))
    validate(reg)
    return reg


def _norm_params(data: dict) -> dict:
    out = {}
    for k, v in (data or {}).items():
        out[k] = v if isinstance(v, dict) and "值" in v else {"值": v, "来源": ""}
    return out


def _pending_params(rule: dict, params: dict) -> list:
    out = []
    for p in rule["参数"]:
        got = params.get(p["名"])
        if not isinstance(got, dict) or "值" not in got \
                or not str(got.get("来源") or "").strip():
            out.append(p)
        elif isinstance(got["值"], bool) or got["值"] is None:
            out.append(p)
    return out


def pending(reg: dict = None, params: dict = None) -> dict:
    reg = reg or load()
    params = params or {}
    items = []
    for rule in reg["口径"]:
        for p in _pending_params(rule, params):
            items.append({"口径代号": rule["代号"], "口径名称": rule["名称"],
                          "参数": p["名"], "检索词": p["检索词"],
                          "law_hint": p["law_hint"],
                          "回填形态": json.dumps({p["名"]: {"值": "…", "来源": "http://…"}},
                                                 ensure_ascii=False)})
    return {"待检回参数数": len(items), "参数": items,
            "怎么用": "按检索词取现行口径与列名，写成参数 JSON 再连同 --invoice 重跑；"
                      "取不到就让那一块留在『待核』，不猜列、不猜家数",
            "不猜的理由": "口径值写进表里就答不出这个口径出自哪、由谁定的"}


def _read_invoice(path: str, sheet=None) -> list:
    """openpyxl 读第一张表（或指定表），首行做表头，返回行字典清单。"""
    try:
        import openpyxl
    except ImportError:
        raise NoOpenpyxl("读发票 xlsx 需要 openpyxl："
                         "pip install openpyxl（本子技能不自带该依赖）") from None
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    out = []
    for i, raw in enumerate(rows[1:], 2):
        if not any(v not in (None, "") for v in raw):
            continue
        row = {header[j]: raw[j] for j in range(min(len(header), len(raw))) if header[j]}
        row["_行号"] = i
        out.append(row)
    return out


def find_column(rows: list, aliases) -> str:
    """列名容错：在别名清单里按序找，先精确、再包含；找不到返回空串。"""
    if not rows:
        return ""
    cols = [k for k in rows[0] if k != "_行号"]
    wanted = aliases if isinstance(aliases, list) else [aliases]
    for w in wanted:
        w = str(w).strip()
        if not w:
            continue
        for c in cols:
            if c == w:
                return c
        for c in cols:
            if w in c or c in w:
                return c
    return ""


def _dec(value, where):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValueError(f"{where} 读到 true/false，不是数值")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _sum(rows, col):
    total = Decimal(0)
    for r in rows:
        v = _dec(r.get(col), col)
        if v is not None:
            total += v
    return total


def _month(value) -> str:
    text = str(value or "").strip()
    m = re.match(r"^(\d{4})[-/年](\d{1,2})", text)
    return f"{m.group(1)}-{int(m.group(2)):02d}" if m else ""


def _chain(params, used_names) -> list:
    out = []
    for name in used_names:
        got = params.get(name) or {}
        out.append({"项": name, "值": got.get("值"), "来源": got.get("来源", ""),
                    "口径": "带来源的参数"})
    return out


def _param_like(reg, keyword):
    """按参数名里的关键词找参数值——不在代码里写死参数全名，注册表改名也能跟上。

    返回第一个「参数名包含 keyword」的值；找不到返回空串。这样销项/进项标识词、集中度
    家数这类语义参数，引擎只认语义关键词，具体参数名叫「销项标识词」还是「销售方向词」
    都由注册表定，改表不改码。
    """
    for r in reg["口径"]:
        for p in r["参数"]:
            if keyword in p["名"]:
                return _VALUES.get(p["名"], "")
    return ""

def scan(rows: list, reg: dict, params: dict, month: str = "") -> dict:
    """按口径统计。某口径参数没回填，就整块不统计并列缺口，不用就近列顶。

    齐备检查与列映射都从注册表自动推导：每个口径项的参数清单决定它「齐不齐」，`列参数`
    指明它认哪一列。加一项口径、改一个参数名都只动注册表，不动这段代码。
    """
    global _VALUES
    params = _norm_params(params)
    # params 已经 norm 成 {名: {"值":…, "来源":…}}，抽一层取到值本身；
    # 不重复套 _norm_params，否则值变成整个 dict。
    values = {k: v["值"] for k, v in params.items()}
    _VALUES = values          # 供 _param_like 按语义关键词取值
    blocks, gaps, used = {}, [], set()

    # 逐口径做齐备检查：缺任一参数，整块不统计并记一条政策口径缺口。
    ready = {}
    for rule in reg["口径"]:
        code = rule["代号"]
        missing = _pending_params(rule, params)
        ready[code] = not missing
        if missing:
            p = missing[0]
            gaps.append({"类": GAP_CALIBER, "对象": code,
                         "说明": f"口径「{rule['名称']}」的参数「{p['名']}」没回填或没给来源，"
                                 f"这一块整块没统计。检索词：{p['检索词']}｜提示：{p['law_hint']}",
                         "动作": GAP_ACTION[GAP_CALIBER]})

    # 列映射从注册表的「列参数」自动取：哪个口径认哪一列由表定，不写死代号→列名。
    cols = {}
    for rule in reg["口径"]:
        col_param = rule.get("列参数")
        if not col_param:
            continue
        code = rule["代号"]
        aliases = values.get(col_param, [])
        found = find_column(rows, aliases) if ready[code] else ""
        cols[code] = found
        if found:
            used.add(code)
        elif rows and code not in {g["对象"] for g in gaps}:
            gaps.append({"类": GAP_MISSING, "对象": code,
                         "说明": f"口径「{rule['名称']}」给的列名在发票表里找不到——{NO_COLUMN_NOTE}",
                         "动作": GAP_ACTION[GAP_MISSING]})

    # 语义键：日期列与七个统计列都由注册表的列参数名按关键词定位，不写死全名。
    def col_of(keyword):
        for rule in reg["口径"]:
            cp = rule.get("列参数")
            if cp and keyword in cp:
                return cols.get(rule["代号"], "")
        return ""

    month_col = col_of("日期")
    amount_col = col_of("金额")
    tax_col = col_of("税额")
    dir_col = col_of("方向")
    kind_col = col_of("票种")
    status_col = col_of("状态")
    party_col = col_of("客商")
    conc_ready = ready.get("INV09", False)

    scoped = rows
    if month and month_col:
        scoped = [r for r in rows if _month(r.get(month_col)) == month]
    elif month and not month_col:
        gaps.append({"类": GAP_MISSING, "对象": "INV08",
                     "说明": f"按 --month {month} 筛需要日期列，但口径没给出可用列名——{NO_COLUMN_NOTE}",
                     "动作": GAP_ACTION[GAP_MISSING]})

    out_cols = {"金额列": amount_col, "税额列": tax_col, "方向列": dir_col,
                "票种列": kind_col, "状态列": status_col, "客商列": party_col,
                "日期列": month_col}
    blocks["列映射"] = {"找到的列": out_cols,
                      "口径链": _chain(params, [p["名"] for r in reg["口径"]
                                                for p in r["参数"]])}

    by_month = {}
    for r in scoped:
        key = _month(r.get(month_col)) if month_col else "（未按月度分桶）"
        by_month.setdefault(key or "（日期缺失）", []).append(r)

    monthly = []
    for mk in sorted(by_month):
        group = by_month[mk]
        entry = {"月份": mk, "张数": len(group)}
        if amount_col:
            entry["不含税金额"] = str(_sum(group, amount_col))
        if tax_col:
            entry["税额"] = str(_sum(group, tax_col))
        if dir_col:
            # 按语义关键词从参数取标识词——参数全名由注册表定，代码不写死。
            out_mark = str(_param_like(reg, "销项") or "")
            in_mark = str(_param_like(reg, "进项") or "")
            outs = [r for r in group if out_mark and out_mark in str(r.get(dir_col, ""))]
            ins = [r for r in group if in_mark and in_mark in str(r.get(dir_col, ""))]
            entry["销项"] = {"张数": len(outs),
                            "金额": str(_sum(outs, amount_col)) if amount_col else None,
                            "税额": str(_sum(outs, tax_col)) if tax_col else None}
            entry["进项"] = {"张数": len(ins),
                            "金额": str(_sum(ins, amount_col)) if amount_col else None,
                            "税额": str(_sum(ins, tax_col)) if tax_col else None}
            entry["未标方向的张数"] = len(group) - len(outs) - len(ins)
        if kind_col:
            agg = {}
            for r in group:
                k = str(r.get(kind_col) or "（空）")
                agg[k] = agg.get(k, 0) + 1
            entry["票种分布"] = dict(sorted(agg.items()))
        if status_col:
            agg = {}
            for r in group:
                k = str(r.get(status_col) or "（空）")
                agg[k] = agg.get(k, 0) + 1
            entry["状态分布"] = dict(sorted(agg.items()))
        monthly.append(entry)
    blocks["按月统计"] = monthly

    if party_col and amount_col and conc_ready:
        agg = {}
        for r in scoped:
            k = str(r.get(party_col) or "（空）")
            v = _dec(r.get(amount_col), amount_col) or Decimal(0)
            agg[k] = agg.get(k, Decimal(0)) + v
        ranked = sorted(agg.items(), key=lambda kv: kv[1], reverse=True)
        top_n_raw = _param_like(reg, "集中度家数")
        top_n = None
        if top_n_raw not in (None, ""):
            try:
                top_n = int(Decimal(str(top_n_raw)))
            except (InvalidOperation, ValueError, TypeError):
                top_n = None
        conc_rule = next((r for r in reg["口径"] if "集中度" in r["名称"]), {})
        blocks["客商集中度"] = {
            "客商数": len(agg),
            "取前几": top_n,
            "分母口径": _param_like(reg, "集中度分母"),
            "按金额排名": [{"客商": k, "金额": str(v)} for k, v in ranked],
            "口径链": _chain(params, [p["名"] for p in conc_rule.get("参数", [])]),
        }
    elif not conc_ready:
        blocks["客商集中度"] = {"状态": TO_VERIFY, "说明": "集中度口径没回填，整块没统计"}

    pending_codes = "、".join(sorted({g["对象"] for g in gaps}))
    return {
        "本次范围": {"发票行数": len(scoped), "筛选月份": month or "全部",
                     "统计维度": list(DIMENSIONS)},
        "覆盖": {"状态": COVERAGE_COMPLETE if not gaps else COVERAGE_PARTIAL,
                 "说明": (f"读进 {len(scoped)} 行发票；"
                          + (f"{len(gaps)} 处缺列或口径没回填，相关块没统计"
                             f"（{pending_codes}）；具体口径名见各条缺口"
                             if gaps else "所需口径齐备，统计块都已产出"))},
        "缺口": gaps,
        "缺口统计": {g: sum(1 for x in gaps if x["类"] == g)
                   for g in (GAP_MISSING, GAP_CALIBER)},
        "统计": blocks,
        "边界": ("本层只读用户给的发票文件，按带来源的口径聚合成统计事实，"
                 "不判风险、不出税额、不预测检查结果；口径没回填或列找不到就整块留在缺口里，"
                 "不拿就近列顶位、不写成『没有发生』。进销项层的判据见账套巡检的进销项规则。"),
    }


def render(out: dict) -> str:
    scope = out["本次范围"]
    L = [f"发票清单巡检：读进 {scope['发票行数']} 行，筛选月份 {scope['筛选月份']}",
         f"覆盖状态：{out['覆盖']['状态']}｜{out['覆盖']['说明']}",
         "缺口统计：" + "｜".join(f"{k} {v}" for k, v in out["缺口统计"].items())]
    cols = out["统计"].get("列映射", {}).get("找到的列", {})
    L.append("列映射：" + "；".join(f"{k}={v or '（未找到）'}" for k, v in cols.items()))
    for m in out["统计"].get("按月统计", []):
        L.append(f"\n【{m['月份']}】{m['张数']} 张"
                 + (f"｜不含税金额 {m['不含税金额']}" if "不含税金额" in m else "")
                 + (f"｜税额 {m['税额']}" if "税额" in m else ""))
        if "销项" in m:
            L.append(f"  销项 {m['销项']['张数']} 张｜进项 {m['进项']['张数']} 张"
                     f"｜未标方向 {m['未标方向的张数']} 张")
        for key in ("票种分布", "状态分布"):
            if key in m:
                L.append(f"  {key}：" + "、".join(f"{k} {v}" for k, v in m[key].items()))
    conc = out["统计"].get("客商集中度", {})
    if "按金额排名" in conc:
        L.append(f"\n客商集中度：客商 {conc['客商数']} 家｜取前 {conc['取前几']}｜"
                 f"分母 {conc['分母口径'] or '（未给）'}")
        for x in conc["按金额排名"]:
            L.append(f"  {x['客商']}：{x['金额']}")
    for g in out["缺口"]:
        L.append(f"\n[缺口·{g['类']}] {g['对象']}：{g['说明']}")
        L.append(f"  动作：{g['动作']}")
    L.append(f"\n{out['边界']}")
    return "\n".join(L)


def _read_json(path: str):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="发票清单巡检（本地，不含政策数值）")
    ap.add_argument("--list", action="store_true", help="列口径、参数与检索词")
    ap.add_argument("--pending", action="store_true", help="列还没检回的口径与检索词")
    ap.add_argument("--invoice", default="", metavar="XLSX", help="原始发票 Excel 文件")
    ap.add_argument("--sheet", default="", help="工作表名，默认第一张")
    ap.add_argument("--params", default="", metavar="JSON",
                    help='口径参数：{"参数名": {"值": …, "来源": "…"}}')
    ap.add_argument("--month", default="", metavar="YYYY-MM", help="只统计这个月")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args(argv)

    reg = load()
    if args.list:
        for r in reg["口径"]:
            print(f"{r['代号']} {r['名称']}｜{r['作用']}")
            print(f"  参数：{'、'.join(p['名'] for p in r['参数'])}")
        print(f"\n口径共 {len(reg['口径'])} 项；统计维度 "
              + "｜".join(DIMENSIONS))
        return 0

    params = _norm_params(_read_json(args.params)) if args.params else {}
    if args.pending:
        print(json.dumps(pending(reg, params), ensure_ascii=False, indent=1))
        return 0
    if not args.invoice:
        print(json.dumps({
            "error": "没给发票文件就不统计：这一层不拿题面推断票面上的数",
            "先跑": "python subskills/tax-risk/scripts/tax_invoice.py --pending"
                    "     # 拿口径工作清单，按检索词取列名与家数并带来源",
            "再跑": "python subskills/tax-risk/scripts/tax_invoice.py --invoice book.xlsx --params params.json",
        }, ensure_ascii=False, indent=1))
        return 2
    try:
        rows = _read_invoice(args.invoice, args.sheet or None)
    except (OSError, ValueError, NoOpenpyxl) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False, indent=1))
        return 2
    try:
        out = scan(rows, reg, params, args.month)
    except (ValueError, KeyError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False, indent=1))
        return 2
    print(json.dumps(out, ensure_ascii=False, indent=1) if args.json else render(out))
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
