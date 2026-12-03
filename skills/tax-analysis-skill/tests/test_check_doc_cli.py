#!/usr/bin/env python3
"""check_doc_cli.py 的规则自检。

为什么需要：那条"孤立参数片段"规则在文档**改对之后永远是绿的**——没有构造样例，
就无法证明它还在工作，将来它悄悄失效也没人知道。

规则要抓的是这一类写法："总局条目取正文用 `--source fgk --body`"——`--source` 属
tax_formatter.py、`--body` 属 tax_fgk.py，这条组合在任何脚本上都跑不通。
这里把"报得出"和"不误报"两边都钉住，避免改动规则时把能力改丢。

与 test_http_layer.py 里 `test_scanner_can_see_aliased_imports` 是同一种自检。

用法：
    python tests/test_check_doc_cli.py

退出码：全过 0，有失败 1。
"""

import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

import check_doc_cli as cdc          # noqa: E402  （要先垫好 sys.path）

# 假的"脚本 → 参数集合"映射：与真实仓库解耦，规则改了也不会因仓库变化而误红
FAKE_SCRIPTS = {
    "fgk.py": {"--body", "--pages", "--size"},
    "fmt.py": {"--source", "--mode", "--intent"},
}


class TestOrphanFlagGroups(unittest.TestCase):
    """片段级检查：孤立片段里的参数组合必须能落在某一个脚本上。"""

    def check(self, text):
        return cdc._check_orphan_flag_groups("DOC.md", text, FAKE_SCRIPTS)

    def test_cross_script_combo_is_reported(self):
        """两个参数分属不同脚本，凑不成一条命令——必须报。"""
        problems = self.check("总局条目用 `--source fgk --body` 取正文")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("--source", problems[0])
        self.assertIn("--body", problems[0])
        # 报错要说清归属，否则改的人还得自己去找
        self.assertIn("fgk.py", problems[0])
        self.assertIn("fmt.py", problems[0])

    def test_same_script_combo_passes(self):
        """同一脚本的两个参数——合法，不许报。"""
        self.assertEqual(self.check("用 `--body --pages 3` 取正文"), [])

    def test_single_flag_is_not_flagged(self):
        """单个参数没有归属歧义，笼统提一句是正常写法。"""
        self.assertEqual(self.check("`--verbose` 会打详细日志"), [])
        self.assertEqual(self.check("加 `--cache` 可开启缓存"), [])

    def test_segment_with_script_name_is_skipped(self):
        """带脚本名的片段归命令级规则管，这里不重复报。"""
        self.assertEqual(
            self.check("`python scripts/fgk.py --source fgk --body`"), [])

    def test_unknown_flags_are_reported(self):
        """两个都不属于任何脚本——同样跑不通，要报。"""
        problems = self.check("这一段写了 `--foo --bar`")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("没有任何脚本", problems[0])

    def test_line_number_is_correct(self):
        """报的行号要能对上，否则按提示去改会改错行。"""
        text = "第一行\n第二行\n有问题的 `--source x --pages 2`\n第四行\n"
        problems = self.check(text)
        self.assertEqual(len(problems), 1)
        self.assertIn("DOC.md:3", problems[0])

    def test_clean_document_reports_nothing(self):
        """整份文档没有坏片段时，必须一条都不报（这是它在真仓库里的常态）。"""
        text = "\n".join([
            "`--body --pages 3` 取正文",
            "`--source npc --mode single` 指定来源与模式",
            "`--verbose` 打日志",
            "`python scripts/fgk.py --size 20` 是命令级的事",
        ])
        self.assertEqual(self.check(text), [])


class TestDocCoverage(unittest.TestCase):
    """DOCS 清单本身也要钉：3.62.24 起子技能散在两根，漏一根就是那一根的
    命令行脱离这道尺——而漏的那根若恰好没有坏参数，脚本自己永远是绿的。
    注入证伪（把 DOCS 收成只扫一根）在上一轮就是没被抓住的假绿，这条补上。"""

    def test_both_roots_are_represented(self):
        # 只比 SKILL.md 那一层：3.65.1 起 references/<名>.md 也收，那一层的
        # 份数由 test_nested_command_docs_are_covered 单独钉，混在一起比就
        # 分不清是哪一层漏了。
        got_sub = sum(1 for d in cdc.DOCS
                      if d.startswith("search_source/") and d.endswith("/SKILL.md"))
        got_biz = sum(1 for d in cdc.DOCS
                      if d.startswith("subskills/") and d.endswith("/SKILL.md"))
        want_sub = sum(1 for _ in cdc.SOURCE_DIR.glob("*/SKILL.md"))
        want_biz = sum(1 for _ in cdc.SUBSKILLS_DIR.glob("*/SKILL.md"))
        self.assertGreater(want_sub, 0, "search_source/ 下一份 SKILL.md 都没有？")
        self.assertGreater(want_biz, 0, "subskills/ 下一份 SKILL.md 都没有？")
        self.assertEqual(got_sub, want_sub,
                         "DOCS 收进的 search_source 份数与目录实际份数不符")
        self.assertEqual(got_biz, want_biz,
                         "DOCS 收进的 subskills 份数与目录实际份数不符")

    def test_every_listed_doc_exists(self):
        """清单里的路径必须都落得下脚——哪天目录再搬家，这条先红，
        而不是让脚本静默少扫一片文档。"""
        missing = [d for d in cdc.DOCS if not (cdc.PROJECT_ROOT / d).is_file()]
        self.assertEqual(missing, [], "DOCS 里这些路径不存在：%s" % missing)

    def test_nested_command_docs_are_covered(self):
        """子技能根的 references/<名>.md 也要进 DOCS。

        3.65.1 给风险层写了下层命令手册 `subskills/tax-risk/references/commands.md`
        （五枚脚本 31 枚参数全表）。DOCS 原本只收 `subskills/*/SKILL.md` 一层，
        这份手册整份在尺外——它写的参数若有一个笔误，照样打印 PASS。
        这与上一刀「三段深脚本路径脱尺」是同一族盲区：**表列了但没收**。
        """
        for base in sorted(cdc.SUBSKILLS_DIR.glob("*/")):
            if not base.is_dir():
                continue
            for doc in sorted((base / "references").glob("*.md")):
                rel = doc.relative_to(cdc.PROJECT_ROOT).as_posix()
                self.assertIn(rel, cdc.DOCS,
                              "%s 写着命令与参数，却不在 DOCS 里——它的参数没人核对" % rel)


class TestCommandLevel(unittest.TestCase):
    """命令级检查的自检。

    上一版这里只自片段级，命令级一条构造样例都没有——3.65.0 把风险层的命令行
    改成仓库根限定的三段深路径（`subskills/<域>/scripts/x.py`）之后，`_CMD_RE`
    认不到那个前缀，五枚命令的参数从此**一条都没核对**，而脚本照旧打印 PASS。
    片段级有注入证伪、命令级没有，盲区就长在没有样例的那一半上。
    这三条把「报得出／不误报／同名第二次也报」都钉住。
    """

    KNOWN = {"scripts/engines/tax_detail.py": {"--id", "--text", "--json"},
             "subskills/tax-risk/scripts/tax_ledger.py": {"--pending", "--ledger", "--json"}}

    def check(self, text):
        return cdc._check_commands("DOC.md", text, set(self.KNOWN), self.KNOWN)

    def test_the_deep_subskill_prefix_is_recognised(self):
        """仓库根限定的子技能脚本路径要进得了命令级规则（写错参数必须报）。"""
        problems, skipped = self.check(
            "先 `python subskills/tax-risk/scripts/tax_ledger.py --pending --frobnicate` 取清单")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("--frobnicate", problems[0])
        self.assertEqual(skipped, [])

    def test_a_second_occurrence_of_the_same_script_is_still_checked(self):
        """同一脚本在后面那条命令里写错参数，也要报。

        上一版有一句 `if name in checked: continue`：某脚本第一次核对过就把
        后面所有出现都跳过。真仓库里 `scripts/engines/tax_detail.py` 的命令出现 15 次，
        实际只查了第一次那一处——第二处写错参数永远绿。去重该按「文档＋命令」去，
        不该按脚本名把整批出现吞掉。
        """
        text = ("A 处 `python scripts/engines/tax_detail.py --id X` 正常\n"
                "B 处 `python scripts/engines/tax_detail.py --wrong-flag` 写错\n")
        problems, _skipped = self.check(text)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("--wrong-flag", problems[0])

    def test_valid_flags_report_nothing(self):
        """不误报：参数都在表里时一条都不报。"""
        text = ("`python scripts/engines/tax_detail.py --id X --json` 取全文\n"
                "`python subskills/tax-risk/scripts/tax_ledger.py --ledger a.json --json` 跑巡检\n")
        self.assertEqual(self.check(text), ([], []))

    def test_unknown_path_is_reported_once_per_document(self):
        """路径不存在时报「引用了不存在的」；同一份文档里同一条重复写不刷屏。"""
        text = ("`python scripts/tax_gone.py --x`\n"
                "`python scripts/tax_gone.py --y`\n")
        problems, _skipped = self.check(text)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("引用了不存在的 scripts/tax_gone.py", problems[0])

    def test_script_without_a_static_flag_table_is_skipped_not_falsed(self):
        """取不到参数表的脚本（自己解析 argv）报 SKIP，不能判成「参数不存在」。"""
        problems, skipped = cdc._check_commands(
            "DOC.md", "`python scripts/core/tax_browser.py --wait 3` 等页面",
            {"scripts/core/tax_browser.py"}, {})
        self.assertEqual(problems, [])
        self.assertEqual(skipped, ["scripts/core/tax_browser.py"])

    def test_the_real_repo_lets_the_risk_layer_back_in(self):
        """真仓库现状断言：风险层那五枚脚本此刻必须在命令级的可见范围里。

        这条不用假映射——它查的就是「尺看得见这个仓的布局」。上一刀把文件搬进
        `subskills/tax-risk/scripts/` 之后，`all_scripts()` 与 `_CMD_RE` 都不认那
        三段深路径，风险层命令行整片脱尺；这条在改动前就该红。
        """
        listed = set(cdc.all_scripts())
        deep = sorted(p for p in listed if p.startswith("subskills/"))
        self.assertTrue(deep, "all_scripts() 不收 subskills 下的脚本，风险层的参数无人核对")
        text = "\n".join((cdc.PROJECT_ROOT / d).read_text(encoding="utf-8")
                         for d in cdc.DOCS if (cdc.PROJECT_ROOT / d).is_file())
        seen = {m.group(1) for m in cdc._CMD_RE.finditer(text)}
        self.assertTrue([s for s in deep if s in seen],
                        "文档里写了 subskills 的命令，但 _CMD_RE 一条都没认出来")


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    unittest.main(verbosity=2)
