"""3.63.1 常驻尺：全仓文档反引号里的路径指针必须指向真实文件。

来历：上一批把 README 决策表第 9 条的判据写成「见 `references/compatibility.md`」，
那枚文件从没建过，提交信息里也照抄了这句。`test_doc_contract.py` 的前向指针只扫
SKILL.md 那两种句式，README 与 `references/` 内部的指针全是空白——写指针比改代码
更容易只改一侧，所以这把尺覆盖面要宽。

判据（与 .tmp-inspect/pre631ptr.py 同一套，别在这里另发明一遍）：
- 扫描面 = README.md + SKILL.md + references/*.md + search_source/*/*.md + subskills/*/*.md。
- 两类句式：`references/x.md`（全站通用）与 `(scripts|search_source|subskills|data|frontend)/…`。
- `references/x.md` 先查仓根 references/，再查本文档所在目录的 references/（子技能
  `subskills/R&D-Expenses/references/` 有自己的 8 枚 md）；两处都没有才算断链。
- 无扩展名的 `scripts/x` 与 `scripts/x.func` 形按路径名回查 `.py`。
- 不算断链的三类：通配（含 `*`）、目录写法（以 `/` 结尾）、生成物前缀
  （`tests/results/`、`data/sync/`、`data/eval/` 是跑出来的缓存）。
- 受检基线 521 枚（3.63.1 那轮立尺时 443；3.65.1 把两棵子技能树改成递归扫，深处那 7 枚纳进来 511→520，再加 risk/references/commands.md 那份下层手册 520→523；3.65.3 旧页退役，历史叙述里 frontend/index.html 与两个逐字节装配层的路径摘掉反引号，523→513；3.66.2／3.66.3 两节界面说明（点检七处与对齐参考页）把 513 抬到 520；
  预检脚本报的数目含被这三类跳过的写法）。
  新增指针要跟着涨，掉了要问为什么——这把尺只在「指针指向的文件不存在」时红，不校验内容。
"""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"

PAT_REF = re.compile(r"`references/([A-Za-z0-9_.\-]+\.md)`")
PAT_OTHER = re.compile(r"`((?:scripts|search_source|subskills|data|frontend)/[A-Za-z0-9_.\-/]+)`")
GENERATED_PREFIXES = ("tests/results/", "data/sync/", "data/eval/")


def scanned_docs():
    """扫描面：母技能三份 + 两棵子技能树**递归到任意深度**。

    3.65.1 把 `subskills/*/*.md` 与 `search_source/*/*.md` 改成 `**`，起因是
    3.65.0 把 `tax_risk_framework.md` 从 references/ 搬进
    `subskills/tax-risk/references/` 之后，它里面的指针一条都不在面上——
    与 3.63.3 那枚 `tabList` 同一族毛病：取样面按目录深度折样，「0 断链」
    说的只是被扫到的那些文档。实测对账见 .tmp-inspect/nest659b.py：
    整仓 235 份 md 共 561 枚路径指针，旧的浅口径只查得到 513 枚。
    仓根那份未跟踪的交接稿（tax-risk-subskill-plan.md，23 枚旧路径）不在
    这两棵树里，也不该在——它记的是搬之前的样子。
    """
    docs = [ROOT / "README.md", ROOT / "SKILL.md"]
    docs += sorted((ROOT / "references").glob("*.md"))
    docs += sorted(ROOT.glob("search_source/**/*.md"))
    docs += sorted(ROOT.glob("subskills/**/*.md"))
    return [d for d in docs if d.is_file()]


def candidates(ref: str, doc: pathlib.Path):
    """该指针允许的落点：仓根、本文档目录、各级祖先目录、module.attr 回查的 .py。

    祖先那一层是 3.65.1 补的：`subskills/R&D-Expenses/templates/01-regulations/`
    里的模板写「制度方法论见 `references/rd-mgmt-methodology.md`」，那枚文件住在
    **子技能根**的 references/ 下，不在模板自己那一层，也不在仓根。旧的 candidates
    只试仓根与本文档目录，于是这类指针一纳入就全成假断链——先修解析口径再扩面。
    与 `test_subskill_selfcontained.path_resolves` 同一套「先本地、再仓根」的判据。
    """
    out = [ROOT / ref, doc.parent / ref]
    for parent in doc.parents:
        if parent == ROOT or parent == parent.parent:
            break
        out.append(parent / ref)
    tail = ref.rsplit("/", 1)[-1]
    if "." not in tail and "/" in ref:
        out.append(ROOT / (ref + ".py"))
    stem = re.match(r"([A-Za-z0-9_\-/.]+)\.[A-Za-z][A-Za-z0-9_]*$", ref)
    if stem and "/" in ref:
        out.append(ROOT / (stem.group(1) + ".py"))
    return out


def walk(text: str, doc: pathlib.Path):
    """产出 (行号, 指针) 两列；含应跳过的目录/通配/生成物写法。"""
    for pat, prefix in ((PAT_REF, "references/"), (PAT_OTHER, "")):
        for m in pat.finditer(text):
            ref = prefix + m.group(1)
            if "*" in ref or ref.endswith("/") or ref.startswith(GENERATED_PREFIXES):
                continue
            yield text[: m.start()].count("\n") + 1, ref


class TestEveryPointerResolves(unittest.TestCase):
    def test_no_dead_pointer_anywhere_in_docs(self):
        checked, missing = 0, []
        for doc in scanned_docs():
            text = doc.read_text(encoding="utf-8")
            rel = doc.relative_to(ROOT).as_posix()
            for line, ref in walk(text, doc):
                checked += 1
                if not any(p.exists() for p in candidates(ref, doc)):
                    missing.append(f"{rel}:{line} -> {ref}")
        self.assertGreaterEqual(checked, 430, f"指针总量骤降？实测 {checked}（基线 443）")
        self.assertEqual(missing, [], f"{len(missing)} 枚指针指向不存在的文件：\n" + "\n".join(missing))
        print(f"[doc-pointers] checked {checked} / missing {len(missing)}")

    def test_broken_pointer_turns_this_red(self):
        """变异自钉：往 README 塞一枚假指针，这把尺必须报错——否则尺是空的。"""
        readme = ROOT / "README.md"
        original = readme.read_bytes()
        try:
            text = original.decode("utf-8")
            probe = "`references/no_such_file_63.md`"
            readme.write_bytes((text + "\n\n<!-- 变异探针 -->\n" + probe + "\n").encode("utf-8"))
            broke = False
            for doc in scanned_docs():
                t = doc.read_text(encoding="utf-8")
                for _line, ref in walk(t, doc):
                    if not any(p.exists() for p in candidates(ref, doc)):
                        broke = True
            self.assertTrue(broke, "塞了假指针却没被发现，这把尺没有效")
        finally:
            readme.write_bytes(original)
            self.assertEqual(readme.read_bytes(), original, "变异探针没还原干净")


class TestSamplingFaceCoversNesting(unittest.TestCase):
    def test_nested_doc_pointers_are_on_the_face(self):
        """取样面必须递归到子技能深处——这条钉住 3.65.1 那次扩面不是空喊。

        写法与另两枚变异自钉不同：不往仓里落临时文件，而是拿**真实存在**的
        嵌套文档验三点——它在面上、它那条真指针按祖先口径解得到、同一位置
        拼错一个字母就解不到。只验「面变大了」不验「深处真能报红」，
        等于把盲区换个方向再留一次。
        """
        deep = ROOT / "subskills" / "R&D-Expenses" / "templates" / \
            "01-regulations" / "internal-control-system.md"
        self.assertTrue(deep.is_file(), "对照用的嵌套文档不在了，这条要跟着改")
        self.assertIn(deep, scanned_docs(), "子技能深处的文档没进扫描面")
        self.assertNotIn(deep, list(ROOT.glob("subskills/*/*.md")),
                         "浅口径就能覆盖，这条取样盲区已经不存在——改这里没意义")
        ref = "references/rd-mgmt-methodology.md"
        self.assertTrue(any(c.exists() for c in candidates(ref, deep)),
                        f"{deep.name} 写着「见 `{ref}`」，祖先口径解不到——"
                        f"文件在子技能根，别把它读成断链")
        self.assertFalse(any(c.exists() for c in candidates(
            "references/rd-mgmt-methodologx.md", deep)),
            "深处文档里拼错的指针没被查出来")


class TestGateRunsThisFile(unittest.TestCase):
    def test_registered_in_run_all(self):
        ra = (TESTS / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_doc_pointers.py", ra, "新尺没登记进 run_all，CI 不会跑到它")


if __name__ == "__main__":
    unittest.main(verbosity=1)
