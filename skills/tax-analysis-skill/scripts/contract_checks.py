#!/usr/bin/env python3
"""静态契约汇总转发层：按关注点拆分至 scripts/contracts/，对外签名不变。"""

from __future__ import annotations

from pathlib import Path

from scripts.contracts.shell_contracts import *  # noqa: F401,F403
from scripts.contracts.web_contracts import *  # noqa: F401,F403
from scripts.contracts.acceptance_contracts import *  # noqa: F401,F403
from scripts.contracts.architecture_contracts import *  # noqa: F401,F403
from scripts.contracts.test_contracts import *  # noqa: F401,F403


def gate_source(root: Path) -> str:
    """读取门禁入口及实现包，供跨文件的门禁契约检查。"""
    scripts = root / "scripts"
    paths = [scripts / "gate.py", *sorted((scripts / "quality").glob("[!_]*.py"))]
    return "\n".join(p.read_text(encoding="utf-8") for p in paths if p.is_file())


def run_all(root: Path) -> dict[str, list[str]]:
    """对真实文件执行全部静态契约；返回 {检查名: 问题列表}。"""
    web = root / "web"
    acc = root / "tests" / "browser"
    read = lambda p: p.read_text(encoding="utf-8") if p.exists() else ""

    gate_src = gate_source(root)
    results: dict[str, list[str]] = {
        "shell_red_lines": check_shell_red_lines(read(root / "scripts" / "shell.py")),
        "root_clean": check_root_clean(root),
        "key_fname": check_key_fname(read(web / "app.py")),
        "health_handshake": check_health_handshake(read(web / "core" / "service.py"),
                                                   read(root / "scripts" / "fetch" / "web_bridge.py")),
        "oneclick_bootstrap": check_oneclick_bootstrap(read(web / "main.py")),
        "search_form_sync": check_search_form_sync(read(web / "ui" / "views.py")),
        "engine_worker_cleanup": check_engine_worker_cleanup(
            read(root / "scripts" / "fetch" / "_engine.py")),
        "mutation_self_test": check_test_suite_has_mutations(root),
        "run_all_covers_all_contracts": check_run_all_covers_all_contracts(root),
        "pytest_isolation": check_pytest_isolation(
            gate_src, read(root / "tests" / "conftest.py")),
        "gate_cleanup": check_gate_cleanup(read(root / "scripts" / "gate.py")),
        "gate_browser_result_gate": check_gate_browser_result_gate(gate_src),
        "web_ports_from_config": check_web_ports_from_config(web),
        "dependencies_consistent": check_dependencies_consistent(web),
        "dev_dependencies_closed": check_dev_dependencies_closed(web),
        "fetch_result_single_source": check_fetch_result_single_source(root),
        "no_flat_base_imports": check_no_flat_base_imports(root),
        "no_scripts_dir_path_injection": check_no_scripts_dir_path_injection(root),
        "status_rules_single_source": check_status_rules_single_source(root),
        "sources_single_authority": check_sources_single_authority(root),
        "common_base_split": check_common_base_split(root),
        "envelope_exit_codes": check_envelope_exit_codes(root),
        "dynamic_call_guard": check_dynamic_call_guard(root),
        "launch_bat": check_launch_bat(
            (web / "启动.bat").read_bytes() if (web / "启动.bat").exists() else b""),
    }
    for name in ("core/service.py", "ui/formatter.py", "ui/views.py", "README.md", "launcher.json"):
        results[f"no_cli_threshold:{name}"] = check_no_cli_threshold(read(web / name), name)
    for name in ("ui/formatter.py", "ui/views.py", "core/service.py"):
        results[f"htmx_include:{name}"] = check_htmx_include_clean(read(web / name), name)
    for js in sorted(acc.glob("*.js")):
        if js.name.startswith("_"):
            continue
        results[f"acceptance_mock:{js.name}"] = check_acceptance_no_business_mock(
            read(js), js.name)
        results[f"acceptance_detail:{js.name}"] = check_acceptance_strict_detail(
            read(js), js.name)
        results[f"acceptance_port:{js.name}"] = check_acceptance_port_dynamic(
            read(js), js.name)
        results[f"acceptance_post_race:{js.name}"] = check_acceptance_post_race(
            read(js), js.name)
        results[f"acceptance_waitfn_closure:{js.name}"] = check_acceptance_waitfn_closure(
            read(js), js.name)
        results[f"acceptance_self_contained:{js.name}"] = check_acceptance_self_contained(
            read(js), js.name)
        results[f"acceptance_reports_errors:{js.name}"] = check_acceptance_reports_errors(
            read(js), js.name)
    return results
