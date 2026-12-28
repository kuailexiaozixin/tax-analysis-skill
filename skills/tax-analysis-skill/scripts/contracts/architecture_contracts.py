"""跨层架构不变量的静态契约：导入标识、时效展示归口与退出码一致性。

判定均基于 AST 而非源码文本正则，避免契约与元测试中的违规示例字符串被误报。
"""

from __future__ import annotations

import ast
from pathlib import Path

# 平铺导入命中这些模块名会导致与 scripts.<子包>.<模块> 重复加载。
# 底座模块位于 core/fetch/aggregate 三个子包；动态取自子包内 *.py 文件名，
# 自动覆盖未来新增的底座模块。
_FLAT_BASE_SUBS = ("core", "fetch", "aggregate")
_FLAT_BASE_MODS = frozenset(
    n.stem
    for sub in _FLAT_BASE_SUBS
    for n in (Path(__file__).resolve().parent.parent / sub).iterdir()
    if n.suffix == ".py")


def _py_files(root: Path, dirs: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    for d in dirs:
        p = root / d
        if not p.exists():
            continue
        out.extend(q for q in p.rglob("*.py")
                   if not any(part.startswith(".") or part == "__pycache__"
                              for part in q.relative_to(p).parts))
    return sorted(out)


def _trees(root: Path, dirs: tuple[str, ...]) -> list[tuple[Path, ast.AST]]:
    out = []
    for p in _py_files(root, dirs):
        try:
            out.append((p, ast.parse(p.read_text(encoding="utf-8"), filename=str(p))))
        except SyntaxError:
            continue
    return out


def check_fetch_result_single_source(root: Path) -> list[str]:
    """子进程结果类型只由 scripts.fetch.web_bridge 定义。"""
    owner = root / "scripts" / "fetch" / "web_bridge.py"
    definitions = [
        (p, n.lineno)
        for p, tree in _trees(root, ("scripts", "web", "search_source"))
        for n in tree.body
        if isinstance(n, ast.ClassDef) and n.name == "FetchResult"
    ]
    problems = [f"{p.relative_to(root)}:{line} 重复定义 FetchResult"
                for p, line in definitions if p != owner]
    if sum(p == owner for p, _ in definitions) != 1:
        problems.append("scripts/fetch/web_bridge.py 必须且只能定义一次 FetchResult")
    return problems


def check_no_flat_base_imports(root: Path) -> list[str]:
    """禁止平铺导入或漏写子包导入底座模块，杜绝双份模块对象与路径漂移。

    全仓（scripts/、web/、tests/、search_source/ 与 eval/live 运行探针）统一以
    ``scripts.<子包>.<模块>`` 包路径导入底座符号，兼容转发层也遵循该规则。
    违规形式：
      - ``import <模块>`` / ``from <模块> import X`` —— 顶层平铺；
      - ``from scripts import <模块>`` —— 漏写子包；
      - ``import scripts.<模块>`` / ``from scripts.<模块> import X`` —— 漏写子包。
    """
    bad: list[str] = []
    for p, tree in _trees(root, ("scripts", "web", "tests", "search_source")):
        rel = str(p.relative_to(root))
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    seg = a.name.split(".")
                    if seg[0] in _FLAT_BASE_MODS:
                        bad.append(f"{rel}:{n.lineno} 平铺导入底座模块 {seg[0]}，"
                                   f"须以 scripts.<子包>.{seg[0]} 包路径导入（双份模块收敛契约）")
                    elif (len(seg) == 2 and seg[0] == "scripts"
                          and seg[1] in _FLAT_BASE_MODS):
                        bad.append(f"{rel}:{n.lineno} 漏写子包导入 scripts.{seg[1]}，"
                                   f"须写全 scripts.<子包>.{seg[1]}（目录分层契约）")
            elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
                seg = n.module.split(".")
                if seg[0] in _FLAT_BASE_MODS:
                    bad.append(f"{rel}:{n.lineno} 平铺导入底座模块 {seg[0]}，"
                               f"须以 scripts.<子包>.{seg[0]} 包路径导入（双份模块收敛契约）")
                elif (len(seg) == 2 and seg[0] == "scripts"
                      and seg[1] in _FLAT_BASE_MODS):
                    bad.append(f"{rel}:{n.lineno} 漏写子包导入 scripts.{seg[1]}，"
                               f"须写全 scripts.<子包>.{seg[1]}（目录分层契约）")
                elif n.module == "scripts":
                    for a in n.names:
                        if a.name in _FLAT_BASE_MODS:
                            bad.append(f"{rel}:{n.lineno} 漏写子包导入 scripts.{a.name}，"
                                       f"须写全 scripts.<子包>.{a.name}（目录分层契约）")
    return bad


def check_no_scripts_dir_path_injection(root: Path) -> list[str]:
    """禁止向 sys.path 注入 scripts/ 目录本体（只允许注入项目根与 search_source/）。

    注入 scripts/ 目录是双份模块加载的直接成因：同进程会同时产生
    ``scripts.fetch.pacing`` 与 ``pacing`` 两个模块对象，各持一份锁与状态。
    判定基于 AST：识别 ``sys.path.insert/append(X)`` 与 ``sys.path = [...]``，
    将注入值解析为「落点目录叶子名」——
      - ``A / "scripts"`` 与字符串 ``".../scripts"`` → 叶子名即 "scripts"；
      - ``Path(__file__)...parent/parents[N]`` → 按文件相对路径逐级上移取落点目录名；
    仅当落点目录名为 ``scripts`` 时判违规；项目根、``search_source/``、源内目录放行；
    含变量引用（ROOT 等）但无法本地解析的按文本末段判定，仍无法判定则视为安全。
    """
    bad: list[str] = []
    for p, tree in _trees(root, ("scripts", "web", "tests", "search_source")):
        rel = p.relative_to(root)
        vals: dict[str, str] = {}
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign) and len(n.targets) == 1 \
                    and isinstance(n.targets[0], ast.Name):
                try:
                    vals[n.targets[0].id] = ast.unparse(n.value)
                except (ValueError, TypeError):
                    pass
        for n in ast.walk(tree):
            if not _is_sys_path_mutation(n):
                continue
            value = n.args[-1] if isinstance(n, ast.Call) else n.targets[0].value
            leaf = _injection_leaf(value, rel, vals)
            if leaf == "scripts":
                bad.append(f"{rel}:{n.lineno} 向 sys.path 注入 scripts/ 目录，"
                           "scripts/ 是双份模块成因，须改为注入项目根")
    return bad


def _is_sys_path_mutation(n: ast.AST) -> bool:
    """识别 sys.path.insert/append 调用与 sys.path 列表赋值两类变异点。"""
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
        return (n.func.attr in ("insert", "append")
                and isinstance(n.func.value, ast.Attribute)
                and n.func.value.attr == "path"
                and isinstance(n.func.value.value, ast.Name)
                and n.func.value.value.id == "sys"
                and len(n.args) > 0)
    if isinstance(n, ast.Assign) and len(n.targets) == 1:
        t = n.targets[0]
        return (isinstance(t, ast.Attribute) and t.attr == "path"
                and isinstance(t.value, ast.Name) and t.value.id == "sys"
                and isinstance(n.value, ast.Name))
    return False


def _injection_leaf(value: ast.AST, rel, vals: dict[str, str]) -> str | None:
    """解析 sys.path 注入值的落点目录叶子名；仅当为 'scripts' 时判违规。"""
    while isinstance(value, ast.Call) and isinstance(value.func, ast.Name) \
            and value.func.id == "str" and value.args:
        value = value.args[0]
    if isinstance(value, ast.Constant):
        if isinstance(value.value, str):
            return str(value.value).replace("\\", "/").rstrip("/").split("/")[-1]
        return None
    if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Div):
        if isinstance(value.right, ast.Constant):
            return str(value.right.value).replace("\\", "/").split("/")[-1]
        return _injection_leaf(value.right, rel, vals)
    txt = None
    if isinstance(value, ast.Name) and value.id in vals:
        txt = vals[value.id]
    else:
        try:
            txt = ast.unparse(value)
        except (ValueError, TypeError):
            return None
    return _leaf_from_text(txt, rel)


def _leaf_from_text(txt: str, rel) -> str | None:
    """从路径表达式文本解析落点目录叶子名（含 A / "lit" 尾、Path(__file__) 上移链）。"""
    import re
    m = re.search(r"""[/\s]+["']([^"']+)["']\s*$""", txt)
    if m:
        return m.group(1).replace("\\", "/").split("/")[-1]
    if "__file__" in txt:
        # Path(__file__) 上移链：rel.parts 含文件名，每级 .parent/.parents[N] 上移一格。
        # 上移至空 = 已到项目根或更上层，落点非 scripts，安全。
        target = list(rel.parts)
        for pm in re.finditer(r"\.parents\[(\d+)\]", txt):
            for _ in range(int(pm.group(1)) + 1):
                target = target[:-1]
        stripped = re.sub(r"\.parents\[\d+\]", "", txt)
        for _ in range(stripped.count(".parent")):
            target = target[:-1]
        return target[-1] if target else None
    return None


def check_status_rules_single_source(root: Path) -> list[str]:
    """Web 展示层不得自定义 _STATUS_RULES，时效判定须归口底座 canonical_status。"""
    bad: list[str] = []
    for p, tree in _trees(root, ("web",)):
        rel = p.relative_to(root)
        for n in tree.body:
            targets = n.targets if isinstance(n, ast.Assign) else (
                [n.target] if isinstance(n, ast.AnnAssign) else [])
            for t in targets:
                if isinstance(t, ast.Name) and t.id == "_STATUS_RULES":
                    bad.append(f"{rel}:{n.lineno} 自定义 _STATUS_RULES，"
                               "时效展示规则须由底座 canonical_status 单一归口")
    cards = root / "web" / "ui" / "cards.py"
    if cards.exists():
        src = cards.read_text(encoding="utf-8")
        if "canonical_status(" not in src:
            bad.append("web/ui/cards.py::status_meta 未调用底座 canonical_status")
    return bad


def check_sources_single_authority(root: Path) -> list[str]:
    """源分组与展示字典须由 _common.SOURCES 派生，不得再维护字面清单。"""
    targets = {
        "web/config/catalog.py": ("SOURCE_LABELS", "SOURCE_TIERS"),
        "web/core/filters.py": ("_OFFICIAL_SOURCES",),
        "scripts/aggregate/aggregator.py": ("LAW_SOURCES", "PRACTICE_SOURCES", "CDP_BACKGROUND_SOURCES"),
        "scripts/fetch/fast_http.py": ("_HTTP_READ_SOURCES",),
    }
    bad: list[str] = []
    for rel, names in targets.items():
        p = root / rel
        if not p.exists():
            bad.append(f"{rel} 缺失")
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for n in tree.body:
            if isinstance(n, ast.Assign):
                ts = [t.id for t in n.targets if isinstance(t, ast.Name)]
                if any(t in names for t in ts) and isinstance(n.value, (ast.Dict, ast.Tuple, ast.List)):
                    bad.append(f"{rel}:{n.lineno} 的 {','.join(ts)} 仍为字面清单，"
                               "须由 _common.SOURCES 派生")
    agg = root / "scripts" / "aggregate" / "aggregator.py"
    if agg.exists() and '"local_tax"' in agg.read_text(encoding="utf-8"):
        bad.append("scripts/aggregate/aggregator.py 仍硬编码备用源名，应由 SourceSpec.default_aggregate 派生")
    return bad


def check_common_base_split(root: Path) -> list[str]:
    """_common.py 仅作兼容转发层；单点实现按关注点分列于四个模块。"""
    bad: list[str] = []
    for mod in ("envelope", "normalize", "config", "cli"):
        p = root / "scripts" / "core" / (mod + ".py")
        if not p.exists():
            bad.append(f"scripts/core/{mod}.py 缺失")
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        has_all = any(isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == "__all__" for t in n.targets)
                      for n in tree.body)
        if not has_all:
            bad.append(f"scripts/core/{mod}.py 缺少 __all__ 显式导出表")
    p = root / "scripts" / "core" / "_common.py"
    if p.exists():
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                bad.append(f"_common.py:{n.lineno} 仍含实现 {n.name}，应迁至关注点模块")
    return bad


def _is_envelope_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    fn = node.func
    name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
    return name in ("finalize", "_finalize", "emit", "_emit")


def check_envelope_exit_codes(root: Path) -> list[str]:
    """各源 CLI 出口必须消费 finalize/emit 返回的退出码，杜绝 upstream_bug 仍以 0 退出。"""
    bad: list[str] = []
    scripts = sorted((root / "search_source").glob("*/fetch.py")) + sorted(
        (root / "search_source" / "chinatax").glob("q*.py"))
    for p in scripts:
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        code_vars: set[str] = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign) and _is_envelope_call(n.value):
                code_vars.update(t.id for t in n.targets if isinstance(t, ast.Name))
        exits = [n for n in ast.walk(tree) if isinstance(n, ast.Raise)
                 and isinstance(n.exc, ast.Call)
                 and isinstance(n.exc.func, ast.Name) and n.exc.func.id == "SystemExit"]
        consumed = any(
            _is_envelope_call(e.exc.args[0]) or
            any(isinstance(a, ast.Name) and a.id in code_vars for a in e.exc.args)
            for e in exits if e.exc.args
        )
        if not consumed:
            bad.append(f"{p.relative_to(root)} 未消费 finalize/emit 返回码，异常退出码会失真")
    return bad


def check_dynamic_call_guard(root: Path) -> list[str]:
    """死代码检测须识别子进程 -c 字符串动态调用，防止误删 _engine.check_handshake 等活跃入口。"""
    bridge = root / "scripts" / "fetch" / "web_bridge.py"
    engine = root / "scripts" / "fetch" / "_engine.py"
    bad: list[str] = []
    if not bridge.exists() or not engine.exists():
        return ["scripts/fetch/web_bridge.py 或 scripts/fetch/_engine.py 缺失"]
    b, e = bridge.read_text(encoding="utf-8"), engine.read_text(encoding="utf-8")
    if '"-c"' not in b or "check_handshake" not in b:
        bad.append("web_bridge.py 缺少子进程 -c 动态调用入口，死代码检测无法排除动态可达函数")
    if "def check_handshake(" not in e:
        bad.append("_engine.py 缺少 check_handshake 活跃入口")
    return bad
