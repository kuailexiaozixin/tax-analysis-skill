#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""整体体检编排（`subskills/tax-risk/scripts/checkup.py`）的形状尺（3.63.2 起，本地）。

`checkup.py` 只串既有四引擎，不新增判据：它读一份材料清单，说这四块里哪些现在能跑、
哪些要先把材料或参数补回来、每块的落点是哪一节。它一旦能自己下结论，就成了第五种
输出形态——所以这把尺钉的全是"它不许做什么"：

  1. 四块齐全地列出，缺一块就是编排线断了；空材料时四块全部不适用而不是报错退出；
  2. 不许出现「无风险／通过／正常」这三个词——出现就等于替读者下了结论；
  3. 输出里的数字只许是年份、「第 N 条」红线引用与步序；出现别的数字就是折合了分数；
  4. 不写盘、不碰付费模型：源码里没有那些 import，也没有 'w' 模式的 open；
  5. 材料项认不出来要报错，不许默默忽略（默默忽略会让一份打错字的清单看起来像空清单）；
  6. 「无诊断就没有处方」这条既有红线要在整改块的落点说明里逐字留着。

跑法：python tests/test_risk_checkup.py
"""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("TAX_CACHE_DIR", tempfile.mkdtemp(prefix="tax-pytest-cache-"))

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "subskills" / "tax-risk" / "scripts"
CHECKUP = SCRIPTS / "checkup.py"

MODULES = ("tax_intake", "tax_ledger", "tax_invoice", "tax_inspect", "tax_control")
MATERIALS = ("contracts", "ledger_rows", "ledger_params", "invoice_files",
             "inspection_domains", "inspection_answers", "prior_diagnosis")
TOP_KEYS = {"target", "steps", "pending", "checkpoint_required", "disclaimer_required"}
FORBIDDEN = ("无风险", "通过", "正常")
# 收口话术：落点串里带「风险自检专用输出」，所以只钉完整的等级词。
LEVELS = ("高风险", "中风险", "低风险", "总体风险", "风险等级")
# 数字只许三副面孔：年份、「第 N 条／N 步」这种引用、步序本身。
DIGITS_OK = re.compile(r"(?:第\s*\d+\s*(?:条|步|环)|(?<!\d)(?:19|20)\d{2}(?!\d))")


def run(*args, manifest=None, expect_rc=0):
    """真起子进程跑一遍——这枚脚本的存在方式就是命令行，不能只在 import 层面验。"""
    path = None
    if manifest is not None:
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                        encoding="utf-8")
        f.write(manifest if isinstance(manifest, str) else json.dumps(manifest,
                                                                      ensure_ascii=False))
        f.close()
        path = f.name
    cmd = [sys.executable, str(CHECKUP)] + list(args) + (["--manifest", path] if path else [])
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           cwd=str(ROOT), timeout=120)
    finally:
        if path:
            os.unlink(path)
    if expect_rc is not None:
        assert p.returncode == expect_rc, f"rc={p.returncode}\nSTDOUT:{p.stdout}\nSTDERR:{p.stderr}"
    return p


def result(**materials):
    """跑一遍 --json，返回解出来的对象。"""
    m = {"_说明": "尺内样本", "target": {"year": 2025, "entity": "", "place": ""},
         "materials": materials}
    p = run("--json", manifest=m)
    return json.loads(p.stdout)


LEAF_OK = re.compile(r"\.(?:order|target\.year)$")


def all_digit_runs(obj, trail=""):
    """把 JSON 里每个数字挖出来，供第 3 条不变量用。

    字符串里的数字片段按上下文放行「第 N 条／步／环」与年份；**数值型叶子另判**——
    分数最省事的写法就是一个数字字段（`"score": 62`），只扫字符串会让它整片漏掉
    （变异核验第一版就在这儿绿了）。允许的数值叶子只有步序与目标年份。
    """
    out = []
    if isinstance(obj, bool):
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += all_digit_runs(v, f"{trail}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += all_digit_runs(v, trail)
    elif isinstance(obj, (int, float)):
        if not LEAF_OK.search(trail):
            out.append((trail, "数值叶子 %s" % obj))
    elif isinstance(obj, str):
        for m in re.finditer(r"\d+", obj):
            lo = max(0, m.start() - 3)
            ctx = obj[lo:m.end() + 3]
            if not DIGITS_OK.search(ctx):
                out.append((trail, ctx))
    return out


class TestScriptExists(unittest.TestCase):
    def _imports(self):
        tree = ast.parse(CHECKUP.read_text(encoding="utf-8"))
        got = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                got.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                got.add(node.module.split(".")[0])
        return got

    def test_file_is_there_and_stdlib_only(self):
        self.assertTrue(CHECKUP.exists(), f"缺 {CHECKUP}——编排层没落盘")
        for mod in ("requests", "urllib", "tax_llm", "socket"):
            self.assertNotIn(mod, self._imports(), f"编排层不许碰 {mod}（它只串命令，不取数）")

    def test_never_opens_a_file_for_writing(self):
        """不写盘这条要按调用点判，不能按字面：`json.dumps` 里没有 open，
        但一句 `open(path, encoding=...)` 的读模式是允许的（清单得从文件读进来）。"""
        tree = ast.parse(CHECKUP.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "open":
                mode = node.args[1] if len(node.args) > 1 else None
                kw = {k.arg: k.value for k in node.keywords}
                if mode is None and "mode" not in kw:
                    continue  # 默认 'r'，是读
                got = (mode.value if isinstance(mode, ast.Constant) else "") + \
                    (kw["mode"].value if isinstance(kw.get("mode"), ast.Constant) else "")
                self.assertNotIn("w", got, f"L{node.lineno} 以写模式打开了文件")


class TestFourBlocks(unittest.TestCase):
    def test_all_four_modules_always_listed(self):
        got = [s["module"] for s in result()["steps"]]
        self.assertEqual(got, list(MODULES), "四块要么齐全按序在，要么编排线断了")

    def test_empty_materials_says_not_applicable_instead_of_erroring(self):
        r = result()
        for s in r["steps"]:
            self.assertFalse(s["applicable"], f"{s['module']} 无材料却报可跑")
            self.assertTrue(s["reason"].strip(), f"{s['module']} 没说不适用的原因")
            self.assertIn("缺", s["landing_note"],
                          f"{s['module']} 的落地说明没写缺什么材料")
            self.assertTrue(s["landing"].strip(), f"{s['module']} 缺落点说明")

    def test_each_step_names_a_real_command(self):
        r = result(contracts=[{"n": 1}])
        for s in r["steps"]:
            cmd = s.get("command")
            if not cmd:
                continue
            self.assertIn(f"scripts/{s['module']}.py", cmd,
                          f"{s['module']} 的命令不是它自己的命令")

    def test_applicable_block_must_carry_a_command(self):
        """可跑却不给命令＝编排线只说了「该做」没说「怎么做」，等于没编排。"""
        r = result(ledger_rows=[{"科目": "工资"}], contracts=[{"n": 1}],
                   prior_diagnosis=[{"gap": "缺验收单"}])
        for s in r["steps"]:
            if s["applicable"]:
                self.assertTrue(s.get("command", "").strip(),
                                f"{s['module']} 标了可跑却没给命令")


class TestRoutingByMaterials(unittest.TestCase):
    def test_ledger_rows_only_turns_on_ledger_block(self):
        r = result(ledger_rows=[{"科目": "工资"}])
        on = [s["module"] for s in r["steps"] if s["applicable"]]
        self.assertEqual(on, ["tax_ledger"], f"只有账行时应仅巡检可跑，实得 {on}")

    def test_contracts_turn_on_intake(self):
        r = result(contracts=[{"n": 1}])
        self.assertTrue([s for s in r["steps"]
                         if s["module"] == "tax_intake"][0]["applicable"])

    def test_domains_without_answers_goes_to_pending(self):
        r = result(inspection_domains=["vat"])
        self.assertTrue(any(p["module"] == "tax_inspect" for p in r["pending"]),
                        "检查域给了但回答没给，要落进待补，不许直接开问")

    def test_no_diagnosis_blocks_control(self):
        r = result(prior_diagnosis=[])
        ctl = [s for s in r["steps"] if s["module"] == "tax_control"][0]
        self.assertFalse(ctl["applicable"])
        blob = json.dumps(ctl, ensure_ascii=False)
        self.assertIn("NeedsDiagnosis", blob,
                      "整改块要说清是被哪条既有判据挡住，不能只说没材料")
        self.assertTrue(any(p["module"] == "tax_control" for p in r["pending"]),
                        "无诊断时整改要进待补并指回取缺口的路")

    def test_diagnosis_turns_control_on(self):
        r = result(prior_diagnosis=[{"gap": "缺验收单"}])
        self.assertTrue([s for s in r["steps"]
                         if s["module"] == "tax_control"][0]["applicable"])


class TestNoVerdicts(unittest.TestCase):
    def test_shape_is_exactly_the_five_agreed_keys(self):
        """顶层键集合恰是那五枚。

        单看禁词与数字都拦不住「顺手加一个 `level`／`score` 键」：`"level": "中风险"`
        里没有数字、也没踩那三个禁词，但它就是给整份体检下了一个总结论（⑦ 第 28 条）。
        键集合钉死，多加的判定字段当场报红。
        """
        cases = ({}, {"ledger_rows": [{"a": 1}]}, {k: [{"a": 1}] for k in MATERIALS})
        for kwargs in cases:
            got = set(result(**kwargs))
            extra, missing = got - TOP_KEYS, TOP_KEYS - got
            self.assertFalse(extra, "输出多出键 %s——编排层不许自己加判定字段" % "、".join(sorted(extra)))
            self.assertFalse(missing, "输出少了键 %s" % "、".join(sorted(missing)))

    def test_output_carries_no_conclusion_words(self):
        for kwargs in ({}, {"ledger_rows": [{"a": 1}]},
                       {"contracts": [{"a": 1}], "prior_diagnosis": [{"g": 1}]}):
            blob = json.dumps(result(**kwargs), ensure_ascii=False)
            for w in FORBIDDEN:
                self.assertNotIn(w, blob, f"输出里出现了『{w}』——编排层替读者下了结论")
            for w in LEVELS:
                self.assertNotIn(w, blob, f"输出里出现了等级词『{w}』——违 ⑦ 第 28 条")

    def test_default_human_output_also_clean(self):
        """不带 --json 的人读形态是默认出口，禁词面要一起验（不能只保 JSON 那条路）。"""
        text = run(manifest={"_说明": "x", "materials": {}}).stdout
        self.assertTrue(text.strip(), "默认形态什么都没输出")
        for w in FORBIDDEN + LEVELS:
            self.assertNotIn(w, text, f"人读输出里出现了『{w}』")


class TestNumbersAreNotScores(unittest.TestCase):
    def test_only_years_and_citations_carry_digits(self):
        r = result(ledger_rows=[{"a": 1}], contracts=[{"b": 2}],
                   inspection_domains=["vat"], prior_diagnosis=[{"g": 1}])
        bad = all_digit_runs(r)
        self.assertEqual(bad, [], f"输出了不该有的数字（分数／条数／等级都算）：{bad}")


class TestFlagsAndErrors(unittest.TestCase):
    def test_schema_flag_lists_the_keys(self):
        p = run("--schema")
        s = json.loads(p.stdout)
        self.assertIn("materials", s)
        for k in ("contracts", "ledger_rows", "ledger_params", "invoice_files",
                  "inspection_domains", "inspection_answers", "prior_diagnosis"):
            self.assertIn(k, json.dumps(s, ensure_ascii=False), f"schema 没自述 {k}")

    def test_unknown_material_key_is_an_error(self):
        p = run("--json", manifest={"materials": {"合同": ["x"]}}, expect_rc=None)
        self.assertNotEqual(p.returncode, 0, "认不出的材料项要报错，不许当没看见")
        self.assertIn("合同", p.stdout + p.stderr,
                      "报错要说出是哪一项认不出来，否则用户无从改起")

    def test_missing_materials_block_is_an_error(self):
        p = run("--json", manifest={"target": {"year": 2025}}, expect_rc=None)
        self.assertNotEqual(p.returncode, 0, "整块 materials 缺失不能当成空清单")

    def test_broken_json_is_reported_not_swallowed(self):
        p = run("--json", manifest="{不是 JSON", expect_rc=None)
        self.assertNotEqual(p.returncode, 0)

    def test_no_manifest_no_schema_prints_usage(self):
        p = run(expect_rc=None)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("用法", p.stdout + p.stderr)


class TestGateRunsThisFile(unittest.TestCase):
    def test_registered_in_run_all(self):
        gate = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_risk_checkup.py", gate,
                      "这枚尺没进 run_all 的清单，等于不参与门禁")


if __name__ == "__main__":
    unittest.main(verbosity=2)
