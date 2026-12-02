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
- 受检基线 511 枚（3.63.1 那轮立尺时 443，此后每批新增指针跟着涨；预检脚本报的 518
  含被这三类跳过的写法）。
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
    docs = [ROOT / "README.md", ROOT / "SKILL.md"]
    docs += sorted((ROOT / "references").glob("*.md"))
    docs += sorted(ROOT.glob("search_source/*/*.md"))
    docs += sorted(ROOT.glob("subskills/*/*.md"))
    return [d for d in docs if d.exists()]


def candidates(ref: str, doc: pathlib.Path):
    """该指针允许的落点：仓根、本文档目录、以及 module.attr 回查出的 .py。"""
    out = [ROOT / ref, doc.parent / ref]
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


class TestGateRunsThisFile(unittest.TestCase):
    def test_registered_in_run_all(self):
        ra = (TESTS / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_doc_pointers.py", ra, "新尺没登记进 run_all，CI 不会跑到它")


if __name__ == "__main__":
    unittest.main(verbosity=1)
