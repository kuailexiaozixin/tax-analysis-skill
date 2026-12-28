"""test_contracts 关注点的静态契约：测试集自身检测能力与契约注册完整性。"""

from __future__ import annotations

import ast
import re
from pathlib import Path


def check_test_suite_has_mutations(root: Path) -> list[str]:
    """测试集自身必须含变异自检，证明能抓到注入缺陷而非空有其表。

    按文件名递归查找，对 tests/ 的层次化布局（unit/source/runtime/web/meta）鲁棒，
    不依赖测试文件的物理平铺位置；门禁点名的 live/ 资产不在收集树内，不受影响。"""
    tests_dir = root / "tests"
    count = sum(len(re.findall(r"def test_mutation_", p.read_text(encoding="utf-8")))
                for p in sorted(tests_dir.rglob("test_*.py")))
    bad = []
    if count < 6:
        bad.append(f"tests/ 变异自检仅 {count} 条，不足以证明检测能力")
    present = {p.name for p in tests_dir.rglob("test_*.py")}
    for name in ("test_web_bootstrap.py", "test_shell.py", "test_contracts_web.py", "test_contracts_gate.py"):
        if name not in present:
            bad.append(f"缺少关键测试文件 {name}")
    return bad


def check_run_all_covers_all_contracts(root: Path) -> list[str]:
    """核对 run_all 中的实际调用，导入、注释及字符串都不算登记。"""
    checks_dir = root / "scripts" / "contracts"
    declared = set()
    for p in sorted(checks_dir.glob("*_contracts.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        declared.update(n.name for n in tree.body
                        if isinstance(n, ast.FunctionDef) and n.name.startswith("check_"))

    registry = root / "scripts" / "contract_checks.py"
    if not registry.is_file():
        return ["缺少 scripts/contract_checks.py，无法核对契约注册"]
    tree = ast.parse(registry.read_text(encoding="utf-8"), filename=str(registry))
    run_all = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_all"), None)
    if run_all is None:
        return ["scripts/contract_checks.py 缺少 run_all"]
    called = {n.func.id for n in ast.walk(run_all)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    return [f"run_all 未登记契约 {name}（漏挂会导致该检查形同虚设）"
            for name in sorted(declared - called)]
