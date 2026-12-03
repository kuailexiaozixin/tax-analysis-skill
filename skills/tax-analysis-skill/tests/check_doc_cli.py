#!/usr/bin/env python3
"""文档 ↔ 代码契约检查：文档里写的 CLI 参数，代码里必须真的存在。

为什么需要它：SKILL.md 是 Agent 的操作手册，里面每一条
`python scripts/xxx.py --flag` 都是要被照着执行的。文档抄错一个参数名，
Agent 就会照着跑出一条报错命令——而这种错误不会触发任何测试，
因为测试只测代码，不测文档。

检查方向是**单向**的：只查「文档用了、代码没有」，不查「代码有、文档没写」
（文档不必穷举参数，代码留内部开关是正常的）。

两类检查：

1. **命令级**：同一行里有 `scripts/xxx.py` 时，取该行其余参数，比对那个脚本的参数表。
2. **片段级**：文档里还有大量**孤立**的行内参数片段（反引号括起来、不带脚本名），
   例如"总局条目用 `--source fgk --body`"。这类片段没有脚本上下文，若只按
   "参数名在全项目是否存在"去查，`--source`（属 tax_formatter.py）与
   `--body`（属 tax_fgk.py）都"存在"，错法就被放过去。所以改判一件事：
   这组参数能不能在**某一个**脚本上同时成立。成立才认为可执行。

配套约定：脚本一律用 argparse 声明参数。若某脚本自己解析 sys.argv，
本工具静态取不到参数表，会报 SKIP 而不是误判成「参数不存在」——
早期用只认 add_argument 的写法检查时，tax_browser.py 就被误报过一次。

用法：
    python tests/check_doc_cli.py

退出码：无问题 0，有问题 1（可直接挂门禁）。
"""

import ast
import re
import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
REFERENCES_DIR = PROJECT_ROOT / "references"
SUBSKILLS_DIR = PROJECT_ROOT / "subskills"
SOURCE_DIR = PROJECT_ROOT / "search_source"
# 3.62.24 起站点子技能搬进 search_source/，subskills/ 只剩业务专题。
# 命令契约覆盖两根，漏一根就是"那一根的命令行脱离这道尺"。
DOC_ROOTS = (SOURCE_DIR, SUBSKILLS_DIR)
# 主线 SKILL.md + README.md，加上从 SKILL.md 搬出命令全文的 references/。
# 命令搬进参考文件后，"文档用了、代码没有"这道契约必须跟着走，否则搬一次就脱管一次。
# 站点子技能的 SKILL.md 也写命令行，同一道契约覆盖它们；NOTE.md 是读数台账、不写命令，不收。
DOCS = (("SKILL.md", "README.md")
        + tuple("references/%s" % p.name for p in sorted(REFERENCES_DIR.glob("*.md")))
        + tuple("%s/%s/%s" % (base.name, p.parent.name, p.name)
                for base in DOC_ROOTS
                for p in sorted(base.glob("*/SKILL.md")))
        # 3.65.1：子技能根的 references/<名>.md 也要收。3.65.0 给风险层写了下层
        # 命令手册（五枚脚本 31 枚参数全表），上一版 DOCS 只收 `*/SKILL.md` 一层，
        # 那份手册连同 `R&D-Expenses/references/hitech-scoring.md` 一起在尺外——
        # 与「三段深脚本路径脱尺」同族：**表列了但没收，漏的那片永远绿**。
        # NOTE.md 不收（读数台账、不写命令），与上一层同一个理由。
        + tuple("%s/%s/%s" % (base.name, "/".join(p.relative_to(base).parts[:-1]), p.name)
                for base in DOC_ROOTS
                for p in sorted(base.glob("*/references/*.md"))))

# 文档里形如  scripts/xxx.py "关键词" --flag 的命令；取到脚本路径与其后的同行文本。
# 3.62.62 起源专属脚本住在 search_source/<源>/xxx.py，两种写法都得认。
# 3.65.1：风险层五枚脚本住在 subskills/<域>/scripts/xxx.py（三段深），前缀表里
# 少了这一种，那五枚命令的参数就**一条都不会被核对**，而脚本照旧打印 PASS——
# 这是本文件被 `tests/test_check_doc_cli.py::TestCommandLevel` 钉住的那次致盲。
# 关键：**按文档写出的那条路径去解析，不做"按文件名兜底找"的别名**。旧路径
# 写在新位置就该报红——这道尺的价值正在于"文档里那条命令能被原样执行"，
# 一旦允许按名字乱猜，它就退化成只查参数名、不查路径的死尺。
def script_prefixes():
    """命令级规则认得的脚本路径前缀（正则片段列表）。

    写成函数而不是硬写三条字面量：这张前缀表就是这道尺的**可见范围**。子技能布局
    再变（多一层目录、或换根名），要跟着 `all_scripts()` 实际收到的路径走，而不是
    靠人记得回来改正则——上一刀致盲的根因正是「搬了文件，没搬尺」。
    """
    return [r"scripts/(?:core|engines|service)/[A-Za-z0-9_]+\.py",
            "scripts/[A-Za-z0-9_]+\\.py",
            r"search_source/[A-Za-z0-9_-]+/[A-Za-z0-9_]+\.py",
            r"subskills/[A-Za-z0-9_.-]+/scripts/[A-Za-z0-9_]+\.py"]


def _cmd_pattern():
    return r"(?<![\w/.])(" + "|".join(script_prefixes()) + r")"


_CMD_RE = re.compile(_cmd_pattern() + r"([^\n`]*)")
# 长选项与短选项；用负向后顾避免把 --a--b 这种粘连切碎
_FLAG_RE = re.compile(r"(?<![\w-])(--[A-Za-z][\w-]*|-[A-Za-z])(?![\w-])")

# argparse 自动提供、代码里不会显式声明的选项
_IMPLICIT = {"-h", "--help"}

# 反引号括起来的行内片段，例如 `--source fgk --body`
_INLINE_RE = re.compile(r"`([^`\n]+)`")


def _option_flags(node):
    """收集 node 这棵子树里所有 add_argument 声明的选项旗标。

    Args:
        node: 模块树或某个函数节点（ast.parse 的结果或 FunctionDef）

    Returns:
        set[str]，形如 {"--size", "--json", "-v"}。认两种写法：
        `add_argument("--foo", ...)` 与 `add_argument(*["--a", "--b"], ...)`。
    """
    flags = set()
    for sub in ast.walk(node):
        if not (isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Attribute)
                and sub.func.attr == "add_argument"):
            continue
        for a in sub.args:
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                if a.value.startswith("-"):
                    flags.add(a.value)
            elif isinstance(a, (ast.List, ast.Tuple)):
                for e in a.elts:
                    if (isinstance(e, ast.Constant) and isinstance(e.value, str)
                            and e.value.startswith("-")):
                        flags.add(e.value)
    return flags


def _module_source(module):
    """按模块名找它的源码文件，交回 Path；找不到交回 None。

    只在本仓的三根里找（scripts/、search_source/*、subskills/*/scripts），
    与 all_scripts() 同一套口径；标准库与第三方一律不解析——那类 helper
    取不到源码时本文件选择"不扩参数表"，宁可漏也不编。
    """
    leaf = module.rsplit(".", 1)[-1]
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", leaf):
        return None
    roots = [SCRIPTS_DIR]
    if SOURCE_DIR.is_dir():
        roots += sorted(p for p in SOURCE_DIR.glob("*/") if p.is_dir())
    if SUBSKILLS_DIR.is_dir():
        roots += sorted(p for p in SUBSKILLS_DIR.glob("*/scripts") if p.is_dir())
    for base in roots:
        candidate = base / (leaf + ".py")
        if candidate.is_file():
            return candidate
    return None


def _flags_of(script: Path):
    """取脚本声明的选项。

    Returns:
        (flags, None)        正常，flags 是选项集合
        (None, 原因)         无法静态分析
    """
    try:
        src = script.read_text(encoding="utf-8")
    except OSError as e:
        return None, f"读不到文件：{e}"

    if "import argparse" not in src and "from argparse" not in src:
        return None, "未使用 argparse（自己解析 argv，静态取不到参数表）"

    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return None, f"语法错误：{e}"

    flags = _option_flags(tree)

    # 3.65.1 起再认一步"跨模块 helper 注入"的参数。本模块自己定义的 add_*args
    # helper 不需要这一步——ast.walk 已经把它体内的 add_argument 一起走过了。
    # 漏的是**从别的模块 import 进来的**那种：`tax_fgk.py` 第 984 行调
    # `add_filter_args(p)`，而那十一枚共用参数住在 `tax_web_search.py` 里。
    # 于是文档照着写 `--tax-type`（真能跑），尺却说"代码里没有这个参数"——
    # 这是误报，误报会把人推向"改文档迁就尺"的错方向。
    called = {node.func.id for node in ast.walk(tree)
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.ImportFrom) and node.module):
            continue
        wanted = {a.name for a in node.names
                  if re.match(r"add_\w*args\b", a.name)} & called
        if not wanted:
            continue
        mod_path = _module_source(node.module)
        if mod_path is None:
            continue
        try:
            mod_tree = ast.parse(mod_path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for fn in ast.walk(mod_tree):
            if (isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and fn.name in wanted):
                flags |= _option_flags(fn)
    return flags, None


def all_scripts():
    """仓库里全部可执行脚本，交回 {仓库相对路径: Path}。

    键用相对路径而不是文件名：七枚源脚本搬走之后，同名文件在两根里不会撞，
    但"scripts/tax_shui5.py"与"search_source/shui5/tax_shui5.py"必须能区分——
    文档写哪条就得查哪条。

    3.65.1 起还要收 `subskills/<域>/scripts/*.py`：风险层五枚引擎搬进去之后，
    这里不收，它们的参数表就无从比对（上一刀只改了文档里的路径，没改这里，
    于是那五枚命令的参数**一条都没核对**而脚本照旧 PASS）。
    """
    out = {}
    # 3.66.0：母技能 23 枚脚本搬进 scripts/{core,engines,service}/，这里不收，
    # 它们的参数表就无从比对（文件搬了、尺没搬＝那批命令的参数一条都没核对而
    # 脚本照旧 PASS）。
    for _layer in ("core", "engines", "service"):
        _d = SCRIPTS_DIR / _layer
        if _d.is_dir():
            for script in sorted(_d.glob("*.py")):
                out[script.relative_to(PROJECT_ROOT).as_posix()] = script
    for script in sorted(SCRIPTS_DIR.glob("*.py")):
        out[script.relative_to(PROJECT_ROOT).as_posix()] = script
    if SOURCE_DIR.is_dir():
        for sub in sorted(SOURCE_DIR.glob("*/")):
            for script in sorted(sub.glob("*.py")):
                out[script.relative_to(PROJECT_ROOT).as_posix()] = script
    if SUBSKILLS_DIR.is_dir():
        for sub in sorted(SUBSKILLS_DIR.glob("*/")):
            for script in sorted((sub / "scripts").glob("*.py")):
                out[script.relative_to(PROJECT_ROOT).as_posix()] = script
    return out


_UNANALYZED = {}
"""取不到静态参数表的脚本 → 取不到的理由。

命令级检查遇到这些脚本时打 [SKIP] 并附理由，而不是当成"文件不存在"或干脆什么都不
说：上一版的沉默就是致盲的一部分——抽查/全部那两枚计数看不出有脚本被跳过。
"""


def _flag_sets_by_script():
    """全部脚本 → 各自声明的选项集合；取不到参数表的记进 _UNANALYZED。"""
    out = {}
    _UNANALYZED.clear()
    for rel, script in sorted(all_scripts().items()):
        flags, why = _flags_of(script)
        if flags is None:
            _UNANALYZED[rel] = why
            continue
        out[rel] = flags
    return out


def _check_orphan_flag_groups(doc, text, by_script):
    """抓「参数名写对了、但挂在错的脚本上」的行内片段。

    只在片段含**两个及以上**参数时才判：单个参数没有归属歧义，
    笼统提一句"--verbose 会打详细日志"是正常写法，不该报。
    """
    problems = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for seg in _INLINE_RE.findall(line):
            if "scripts/" in seg or "search_source/" in seg or ".py" in seg:
                continue          # 带脚本名的片段归 main 里那条命令级规则管
            flags = {f for f in _FLAG_RE.findall(seg) if f not in _IMPLICIT}
            if len(flags) < 2:
                continue
            if any(flags <= fs for fs in by_script.values()):
                continue
            owners = sorted(n for n, fs in by_script.items() if flags & fs)
            hint = "、".join(owners) if owners else "没有任何脚本"
            problems.append(
                f"{doc}:{lineno}：`{seg}` 这组参数在任何一个脚本上都跑不通"
                f"（{'、'.join(sorted(flags))} 分别属于 {hint}，凑不成同一条命令）；"
                f"请写明脚本名，改成能整条执行的命令")
    return problems


def _check_commands(doc, text, existing, by_script):
    """命令级检查：文档里那条命令写出的参数，那个脚本必须真的声明了。

    Args:
        doc: 文档相对路径（只用于报错前缀）
        text: 文档正文
        existing: 仓库里真实存在的脚本相对路径集合（`all_scripts()` 的键）
        by_script: 能静态取到参数表的脚本 → 选项集合

    Returns:
        (problems, skips) 两个列表；skips 装脚本名，理由由调用方补。

    去重口径（3.65.1 改）：**按「文档＋脚本」去重，不按脚本名全局去重**。
    上一版是 `if name in checked: continue` 的全局去重——`scripts/engines/tax_detail.py`
    的命令在文档里出现 15 次，实际只核对第一次那一处，后面 14 处写错参数全绿。
    同名脚本在同一条文档里第二次写错也要报，这是那条缺陷的样例。
    """
    problems, skips = [], []
    missing_path, skipped = set(), set()
    for m in _CMD_RE.finditer(text):
        name, tail = m.group(1), m.group(2)
        if name not in existing:
            if name not in missing_path:
                missing_path.add(name)
                problems.append(f"{doc}：引用了不存在的 {name}")
            continue
        wanted = {f for f in _FLAG_RE.findall(tail) if f not in _IMPLICIT}
        if not wanted:
            continue
        flags = by_script.get(name)
        if flags is None:
            if name not in skipped:
                skipped.add(name)
                skips.append(name)
            continue
        absent = sorted(f for f in wanted if f not in flags)
        if absent:
            problems.append(f"{doc}：{name} 用了 {'、'.join(absent)}，"
                            f"但代码里没有这个参数")
    return problems, skips


def main():
    problems, skip_names = [], []
    checked_names, mentioned = set(), set()
    existing = set(all_scripts())
    by_script = _flag_sets_by_script()

    for doc in DOCS:
        path = PROJECT_ROOT / doc
        if not path.exists():
            problems.append(f"{doc}：文档不存在")
            continue
        text = path.read_text(encoding="utf-8")
        found, skipped = _check_commands(doc, text, existing, by_script)
        problems.extend(found)
        for name in skipped:
            if name not in skip_names:
                skip_names.append(name)
        for m in _CMD_RE.finditer(text):
            if m.group(1) in by_script and _FLAG_RE.search(m.group(2)):
                checked_names.add(m.group(1))
        problems.extend(_check_orphan_flag_groups(doc, text, by_script))

    unanalyzed = _UNANALYZED
    print(f"文档-代码契约检查（{'、'.join(DOCS)} → scripts/、search_source/*、subskills/*/scripts）")
    print(f"  抽查脚本 {len(checked_names)} 个，全部脚本 {len(existing)} 个")
    for name in skip_names:
        print(f"  [SKIP] {name}：{unanalyzed.get(name, '静态取不到参数表')}")
    if problems:
        for p in problems:
            print(f"  [FAIL] {p}")
        print(f"\n  {len(problems)} 处不一致——文档里的命令会被照着执行，必须改")
        return 1
    print("  [PASS] 文档用到的参数在代码里都存在")
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
