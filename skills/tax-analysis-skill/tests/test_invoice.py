#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发票清单巡检 `subskills/tax-risk/scripts/tax_invoice.py` 的本地用例。不碰平台、只造 xlsx。

守七类失效路径，与 `test_ledger.py` 同一套纪律：
1. 注册表形状与词汇同源：字段清单、统计维度、状态值域逐处等于代码常量；九项口径代号钉住。
2. 骨架零数字：名称、作用、参数名与检索词里出现阿拉伯数字，载入即报错；代号不在此列。
3. 列名容错：别名按序精确匹配、再包含匹配，找不到就判不动，不猜列。
4. 词汇不另立：四态引 tax_coverage，缺口类型与动作引 tax_inspect。
5. 已知答案：造一张五行发票表，月度进销项、票种/状态分布、客商集中度按手算逐个对上。
6. 判不动与"没发生"分开：口径没回填整块停并列 pending；缺列报缺材料，不写成没有发生；
   红冲负数计入但单列；布尔/null 回填不算数。
7. 输出不越界：只出统计事实与口径引用，不含风险定性、税额结论、检查预测。

跑法：python tests/test_invoice.py
"""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
for _n in ("core", "engines", "service"):
    _p = ROOT / "scripts" / _n
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
sys.path.insert(0, str(ROOT / "subskills" / "tax-risk" / "scripts"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

import tax_coverage    # noqa: E402
import tax_inspect     # noqa: E402
import tax_invoice     # noqa: E402

REG = tax_invoice.load()
BY_CODE = {r["代号"]: r for r in REG["口径"]}
SOURCE = (ROOT / "subskills" / "tax-risk" / "scripts" / "tax_invoice.py").read_text(encoding="utf-8")
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")
SUBSKILL = (ROOT / "subskills" / "tax-risk" / "SKILL.md").read_text(encoding="utf-8")
COMMANDS = (ROOT / "subskills" / "tax-risk" / "references" / "commands.md").read_text(encoding="utf-8")

# 一张五行发票表：表头故意含别名干扰（金额列叫「不含税金额」而非默认「金额」）。
INVOICE_ROWS = [
    {"_行号": 2, "开票日期": "2024-06-03", "发票种类": "增值税专用发票", "发票状态": "正常",
     "购方名称": "甲公司", "不含税金额": 100000, "税额": 13000, "方向": "销项"},
    {"_行号": 3, "开票日期": "2024-06-11", "发票种类": "增值税专用发票", "发票状态": "正常",
     "购方名称": "乙公司", "不含税金额": 200000, "税额": 26000, "方向": "销项"},
    {"_行号": 4, "开票日期": "2024-06-15", "发票种类": "增值税普通发票", "发票状态": "正常",
     "购方名称": "丙供应商", "不含税金额": 50000, "税额": 6500, "方向": "进项"},
    {"_行号": 5, "开票日期": "2024-07-02", "发票种类": "增值税专用发票", "发票状态": "红冲",
     "购方名称": "甲公司", "不含税金额": -10000, "税额": -1300, "方向": "销项"},
    {"_行号": 6, "开票日期": "2024-07-08", "发票种类": "增值税专用发票", "发票状态": "正常",
     "购方名称": "丁公司", "不含税金额": 80000, "税额": 10400, "方向": "销项"},
]

PARAMS = {
    "金额列别名": ["不含税金额", "金额"],
    "税额列别名": ["税额"],
    "方向列别名": ["方向", "进项销项标志"],
    "销项标识词": "销项",
    "进项标识词": "进项",
    "红冲标识词": ["红冲"],
    "红冲计入方式": "单列",
    "票种列别名": ["发票种类"],
    "状态列别名": ["发票状态"],
    "客商列别名": ["购方名称", "销方名称"],
    "日期列别名": ["开票日期"],
    "月度粒度": "年月",
    "集中度家数": 5,
    "集中度分母": "同类总额",
}


def params(drop=(), sourceless=(), boolean=()):
    out = {k: {"值": v, "来源": "" if k in sourceless else "http://p/%s" % k}
           for k, v in PARAMS.items() if k not in drop}
    for k in boolean:
        if k in out:
            out[k]["值"] = True
    return tax_invoice._norm_params(out)


def run(rows=None, values=None, month=""):
    return tax_invoice.scan(INVOICE_ROWS if rows is None else rows,
                            REG, params() if values is None else values, month)


def mutate(fn):
    reg = copy.deepcopy(REG)
    fn(reg)
    try:
        tax_invoice.validate(reg)
    except ValueError as e:
        return str(e)
    raise AssertionError("注册表被改坏了，validate 却没报错——这条判据是空的")


class TestRegistryShape(unittest.TestCase):
    def test_nine_rules_are_the_named_list(self):
        self.assertEqual(sorted(BY_CODE),
                         ["INV01", "INV02", "INV03", "INV04", "INV05",
                          "INV06", "INV07", "INV08", "INV09"])

    def test_every_rule_carries_the_six_fields(self):
        for rule in REG["口径"]:
            for field in tax_invoice.RULE_KEYS:
                self.assertIn(field, rule, f"{rule['代号']} 缺『{field}』")
            self.assertTrue(rule["参数"], f"{rule['代号']} 一个参数都没有，那就是硬编码")
            self.assertTrue(rule["依据"], f"{rule['代号']} 没有依据")

    def test_note_lists_equal_code_constants(self):
        note = REG["_说明"]
        for field, const in (("口径字段", tax_invoice.RULE_KEYS),
                             ("参数字段", tax_invoice.PARAM_KEYS),
                             ("统计维度", tax_invoice.DIMENSIONS),
                             ("状态值域", tax_invoice.STATES),
                             ("不许出现数字的格子", tax_invoice.DIGIT_FREE)):
            self.assertEqual(note[field], list(const), f"『{field}』与代码常量不一致")

    def test_readers_all_exist(self):
        for who in REG["_说明"]["谁在读"]:
            rel = who.split("（")[0].strip()
            self.assertTrue((ROOT / rel).exists(), f"注册表说 {rel} 在读，文件却不在")


class TestValidateCatchesDrift(unittest.TestCase):
    def test_baseline_loads(self):
        tax_invoice.validate(copy.deepcopy(REG))

    def test_dropped_field_is_caught(self):
        self.assertIn("作用", mutate(lambda r: r["口径"][0].pop("作用")))

    def test_constant_drift_is_caught(self):
        self.assertIn("与代码常量不一致",
                      mutate(lambda r: r["_说明"].update(统计维度=[])))

    def test_duplicate_code_is_caught(self):
        self.assertIn("代号重复",
                      mutate(lambda r: r["口径"][1].update(代号="INV01")))

    def test_bad_code_shape_is_caught(self):
        self.assertIn("字母＋序号", mutate(lambda r: r["口径"][0].update(代号="I1")))

    def test_blank_cell_is_caught(self):
        self.assertIn("是空的", mutate(lambda r: r["口径"][0].update(名称="   ")))

    def test_param_missing_field_is_caught(self):
        self.assertIn("参数缺『law_hint』",
                      mutate(lambda r: r["口径"][0]["参数"][0].pop("law_hint")))

    def test_duplicate_param_name_is_caught(self):
        self.assertIn("两处都用",
                      mutate(lambda r: r["口径"][1]["参数"][0].update(名="金额列别名")))

    def test_digit_in_name_is_caught(self):
        self.assertIn("数字", mutate(lambda r: r["口径"][0].update(名称="取前5家口径")))

    def test_digit_in_param_name_is_caught(self):
        self.assertIn("数字",
                      mutate(lambda r: r["口径"][0]["参数"][0].update(名="金额列别名2")))

    def test_digit_in_search_term_is_caught(self):
        self.assertIn("数字",
                      mutate(lambda r: r["口径"][0]["参数"][0].update(检索词="金额 60%")))

    def test_no_rules_is_caught(self):
        self.assertIn("没有『口径』", mutate(lambda r: r.update(口径=[])))

    def test_source_holds_no_policy_number(self):
        # 代码里除了退码 0/1/2 与下标，不许出现硬编码数值常量。
        import ast
        seen = sorted({n.value for n in ast.walk(ast.parse(SOURCE))
                       if isinstance(n, ast.Constant)
                       and isinstance(n.value, (int, float))
                       and not isinstance(n.value, bool)
                       and n.value not in (0, 1, 2)})
        self.assertEqual(seen, [], f"代码里出现硬编码数值 {seen}")


class TestVocabularyIsShared(unittest.TestCase):
    def test_states_are_tax_coverage_own(self):
        self.assertIs(tax_invoice.STATES, tax_coverage.STATES)

    def test_gap_classes_and_actions_are_tax_inspect_own(self):
        self.assertIs(tax_invoice.GAP_ACTION, tax_inspect.GAP_ACTION)
        self.assertEqual((tax_invoice.GAP_MISSING, tax_invoice.GAP_CALIBER),
                         (tax_inspect.GAP_MISSING, tax_inspect.GAP_CALIBER))


class TestColumnMatching(unittest.TestCase):
    def test_exact_match_first(self):
        self.assertEqual(tax_invoice.find_column(INVOICE_ROWS, ["金额", "不含税金额"]),
                         "不含税金额")

    def test_contains_match_after_exact(self):
        self.assertEqual(tax_invoice.find_column(INVOICE_ROWS, ["开票"]), "开票日期")

    def test_unknown_column_returns_empty(self):
        self.assertEqual(tax_invoice.find_column(INVOICE_ROWS, ["不存在的列"]), "")

    def test_no_rows_returns_empty(self):
        self.assertEqual(tax_invoice.find_column([], ["金额"]), "")

    def test_boolean_is_not_a_number(self):
        with self.assertRaises(ValueError):
            tax_invoice._dec(True, "x")


class TestKnownAnswers(unittest.TestCase):
    def test_monthly_buckets_and_amounts(self):
        out = run()
        months = {m["月份"]: m for m in out["统计"]["按月统计"]}
        self.assertEqual(set(months), {"2024-06", "2024-07"})
        self.assertEqual(months["2024-06"]["不含税金额"], "350000")
        self.assertEqual(months["2024-06"]["税额"], "45500")
        self.assertEqual(months["2024-07"]["不含税金额"], "70000", "红冲负数应计入")

    def test_direction_split(self):
        jun = run()["统计"]["按月统计"][0]
        self.assertEqual((jun["销项"]["张数"], jun["进项"]["张数"]), (2, 1))
        self.assertEqual(jun["销项"]["金额"], "300000")

    def test_kind_and_status_distribution(self):
        jun = run()["统计"]["按月统计"][0]
        self.assertEqual(jun["票种分布"], {"增值税专用发票": 2, "增值税普通发票": 1})
        jul = run()["统计"]["按月统计"][1]
        self.assertEqual(jul["状态分布"], {"正常": 1, "红冲": 1})

    def test_party_concentration_is_ranked(self):
        conc = run()["统计"]["客商集中度"]
        self.assertEqual(conc["客商数"], 4)
        self.assertEqual(conc["取前几"], 5)
        self.assertEqual(conc["按金额排名"][0], {"客商": "乙公司", "金额": "200000"})
        self.assertEqual(conc["按金额排名"][-1], {"客商": "丙供应商", "金额": "50000"})

    def test_month_filter_scopes_rows(self):
        out = run(month="2024-06")
        self.assertEqual(out["本次范围"]["发票行数"], 3)
        self.assertEqual([m["月份"] for m in out["统计"]["按月统计"]], ["2024-06"])

    def test_chain_carries_sources(self):
        chain = run()["统计"]["列映射"]["口径链"]
        self.assertTrue(chain)
        self.assertTrue(all(x["来源"] for x in chain))


class TestUnjudgeableIsNotZero(unittest.TestCase):
    def test_pending_params_are_listed(self):
        p = tax_invoice.pending(REG, params(drop=("金额列别名",)))
        self.assertTrue(any(x["参数"] == "金额列别名" for x in p["参数"]))
        self.assertTrue(all(x["检索词"] and x["law_hint"] for x in p["参数"]))

    def test_sourceless_backfill_is_pending(self):
        out = run(values=params(sourceless=("金额列别名",)))
        self.assertIn("INV01", out["覆盖"]["说明"])
        self.assertGreater(out["缺口统计"]["政策口径不清"], 0)
        self.assertTrue(any("金额口径" in g["说明"] for g in out["缺口"]))

    def test_boolean_and_null_backfills_are_not_values(self):
        for bad in (True, None):
            out = run(values=params(boolean=("金额列别名",)) if bad is True
                      else {**params(), "金额列别名": {"值": None, "来源": "http://p/1"}})
            self.assertGreater(out["缺口统计"]["政策口径不清"], 0)

    def test_missing_column_reports_gap_not_zero_occurrence(self):
        rows = [{k: v for k, v in r.items() if k != "发票状态"} for r in INVOICE_ROWS]
        out = run(rows=rows)
        kinds = [m.get("状态分布") for m in out["统计"]["按月统计"]]
        self.assertTrue(all(k is None for k in kinds), "缺状态列时不该产出状态分布")
        self.assertIn("没有发生", tax_invoice.render(out))  # 只在边界纪律那句出现

    def test_no_invoice_file_is_refused(self):
        import tax_invoice as m
        with mock.patch.object(m, "load", return_value=REG):
            rc = m.main([])
        self.assertEqual(rc, 2)

    def test_no_rows_still_produces_empty_stats(self):
        out = run(rows=[])
        self.assertEqual(out["本次范围"]["发票行数"], 0)


class TestBoundary(unittest.TestCase):
    def test_render_carries_no_risk_verdict(self):
        text = tax_invoice.render(run())
        for phrase in ("高风险", "中风险", "低风险", "一定会被查", "必被查", "违法"):
            self.assertNotIn(phrase, text, f"统计层渲染越界说了风险定性：{phrase}")

    def test_boundary_says_no_risk_no_tax(self):
        text = tax_invoice.render(run())
        self.assertIn("不判风险", text)
        self.assertIn("不出税额", text)

    def test_only_reads_the_given_file(self):
        src = SOURCE
        for mod in ("requests", "urllib", "socket", "tax_llm"):
            self.assertNotIn("import " + mod, src, f"发票巡检不许联网取数：{mod}")


class TestDocsShareImplementation(unittest.TestCase):
    def test_skill_routes_to_engine_and_registry(self):
        self.assertIn("tax_invoice.py", SUBSKILL)
        self.assertIn("invoice_rules.json", SUBSKILL)

    def test_commands_documents_the_engine(self):
        self.assertIn("tax_invoice.py", COMMANDS)

    def test_gate_runs_this_file(self):
        sys.path.insert(0, str(ROOT / "tests"))
        import run_all
        listed = " ".join(" ".join(map(str, cmd)) for _n, cmd in run_all.OFFLINE_GROUP
                          if not callable(cmd))
        self.assertIn("test_invoice.py", listed,
                      "run_all 本地组没点名 test_invoice.py，这份用例一次都不会跑")


class TestCli(unittest.TestCase):
    def cli(self, *argv):
        return subprocess.run([sys.executable, str(ROOT / "subskills" / "tax-risk" /
                                                   "scripts" / "tax_invoice.py"), *argv],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", cwd=str(ROOT))

    def test_list_names_every_rule(self):
        r = self.cli("--list")
        self.assertEqual(r.returncode, 0, r.stderr)
        for code in BY_CODE:
            self.assertIn(code, r.stdout)
        self.assertIn("口径共 9 项", r.stdout)

    def test_pending_is_a_worklist(self):
        r = self.cli("--pending")
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertGreater(got["待检回参数数"], 0)
        self.assertTrue(all(x["检索词"] and x["law_hint"] for x in got["参数"]))

    def test_scan_via_files_matches_in_process(self):
        with tempfile.TemporaryDirectory() as td:
            import openpyxl
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.append(["开票日期", "发票种类", "发票状态", "购方名称",
                       "不含税金额", "税额", "方向"])
            for r in INVOICE_ROWS:
                ws.append([r["开票日期"], r["发票种类"], r["发票状态"], r["购方名称"],
                           r["不含税金额"], r["税额"], r["方向"]])
            xlsx = str(Path(td) / "book.xlsx")
            wb.save(xlsx)
            pfile = str(Path(td) / "p.json")
            Path(pfile).write_text(json.dumps({k: {"值": v, "来源": "http://p/x"}
                                               for k, v in PARAMS.items()},
                                              ensure_ascii=False), encoding="utf-8")
            r = self.cli("--invoice", xlsx, "--params", pfile, "--json")
            self.assertEqual(r.returncode, 0, r.stderr)
            got = json.loads(r.stdout)
            self.assertEqual(got["本次范围"]["发票行数"], 5)
            self.assertEqual(got["统计"]["按月统计"][0]["不含税金额"], "350000")


if __name__ == "__main__":
    unittest.main(verbosity=2)
