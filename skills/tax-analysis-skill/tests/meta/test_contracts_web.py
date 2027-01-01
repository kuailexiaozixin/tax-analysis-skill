#!/usr/bin/env python3
"""静态契约与变异自检：确保测试机制真能检测出历史上漏掉的那几类漏洞。"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import contract_checks as K  # noqa: E402



def test_real_files_pass_all_static_contracts():
    bad = {k: v for k, v in K.run_all(ROOT).items() if v}
    assert not bad, "静态契约发现真实缺陷：\n" + "\n".join(
        f"  - {k}: {'; '.join(v)}" for k, v in bad.items())



def test_mutation_edge_browser_is_caught():
    src = (ROOT / "scripts" / "shell.py").read_text(encoding="utf-8")
    assert K.check_shell_red_lines(src) == []
    assert K.check_shell_red_lines(src + '\nEDGE = "msedge.exe"\n')



def test_mutation_adding_no_sandbox_is_caught():
    """沙箱降级必须由运行态判据驱动：删掉判据或闸门任一处都应被契约拦下。"""
    src = (ROOT / "scripts" / "shell.py").read_text(encoding="utf-8")
    assert K.check_shell_red_lines(src) == []
    assert K.check_shell_red_lines(
        src.replace("_renderer_blocked", "_unused_probe").replace("--no-sandbox", "--no-sandbox"))
    assert K.check_shell_red_lines(src.replace("TAX_WEBVIEW_NO_SANDBOX", "UNUSED_ENV"))



def test_mutation_private_mode_close_crash_is_caught():
    src = (ROOT / "scripts" / "shell.py").read_text(encoding="utf-8")
    assert K.check_shell_red_lines(src) == []
    assert K.check_shell_red_lines(src.replace("private_mode=False", "private_mode=True"))



def test_mutation_cli_threshold_is_caught():
    assert K.check_no_cli_threshold("数据源未连接，请先运行 python scripts/shell.py", "test") != []



def test_mutation_form_level_hx_include_is_caught():
    assert K.check_htmx_include_clean('**{"hx-include": "#tool-form"}', "views.py") != []
    assert K.check_htmx_include_clean('hx-include="#search-form"', "formatter.py") != []
    assert K.check_htmx_include_clean('**{"hx-include": "#tool-form input"}', "views.py") == []



def test_mutation_root_sesskey_is_caught():
    assert K.check_key_fname("key_fname='.sesskey'") != []
    assert K.check_key_fname(
        'key_fname=str(Path(__file__).resolve().parent / ".sesskey")') == []



def test_mutation_acceptance_business_mock_is_caught():
    js = "await page.route('**/search', route => route.fulfill({ body: F.results }));"
    assert K.check_acceptance_no_business_mock(js, "04.js") != []



def test_mutation_degenerate_detail_assertion_is_caught():
    assert K.check_acceptance_strict_detail("ok(bodyLen > 20 || readErr > 0, 'x')", "02.js") != []
    assert K.check_acceptance_strict_detail("ok(bodyLen > 20 && readErr === 0, 'x')", "02.js") == []



def test_mutation_hardcoded_port_is_caught():
    assert K.check_acceptance_port_dynamic("http://127.0.0.1:8766/", "03.js") != []
    assert K.check_acceptance_port_dynamic("await page.goto('BASE/')", "01.js") != []



def test_mutation_health_fake_connection_is_caught():
    svc = (ROOT / "web" / "core" / "service.py").read_text(encoding="utf-8")
    bridge = (ROOT / "scripts" / "fetch" / "web_bridge.py").read_text(encoding="utf-8")
    assert K.check_health_handshake(svc, bridge) == []
    assert K.check_health_handshake(svc.replace("cdp_handshake_ok(", "_empty_fn("), bridge) != []



def test_mutation_post_race_is_caught():
    assert K.check_acceptance_post_race(
        "const beforePosts = posts.length; await btn.click();", "04.js") != []
    assert K.check_acceptance_post_race(
        "const beforePosts = posts.length; await waitIdle('x'); await btn.click(); "
        "await page.waitForFunction(([n]) => posts.length > n, [beforePosts]);", "04.js") == []



def test_mutation_worker_page_leak_is_caught():
    engine = (ROOT / "scripts" / "fetch" / "_engine.py").read_text(encoding="utf-8")
    assert K.check_engine_worker_cleanup(engine) == []
    assert K.check_engine_worker_cleanup(engine.replace("window.__tax_worker", "pass"))



def test_mutation_search_form_drop_is_caught():
    views = (ROOT / "web" / "ui" / "views.py").read_text(encoding="utf-8")
    assert K.check_search_form_sync(views) == []
    assert K.check_search_form_sync(views.replace("this:replace", "this:drop"))



def test_mutation_waitfn_node_closure_is_caught():
    assert K.check_acceptance_waitfn_closure(
        "await page.waitForFunction(() => posts.some(p => p.includes('/guide/apply')));",
        "04.js") != []
    assert K.check_acceptance_waitfn_closure(
        "await waitFn(() => (document.querySelector('#results')||{}).textContent?.includes(quicks[i]), null, 'x');",
        "04.js") != []
    assert K.check_acceptance_waitfn_closure(
        "await waitFn(() => document.querySelector('#tool-result'), null, 'tool');",
        "04.js") == []



def test_mutation_acceptance_order_coupling_is_caught():
    assert K.check_acceptance_self_contained(
        "const cardCount = await page.locator('#results .result-card').count();", "02.js") != []
    assert K.check_acceptance_self_contained(
        "await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });", "02.js") == []



def test_mutation_oneclick_bootstrap_regression_is_caught():
    main = (ROOT / "web" / "main.py").read_text(encoding="utf-8")
    assert K.check_oneclick_bootstrap(main) == []
    assert K.check_oneclick_bootstrap(
        main.replace("shell_mod.main(api=Api(), text_select=True, url=url, port=port,", "pass")) != []



def test_acceptance_scripts_report_console_and_network_errors():
    gate = K.gate_source(ROOT)
    assert K.check_gate_browser_result_gate(gate) == []
    assert K.check_gate_browser_result_gate(
        gate.replace("_browser_result_ok(raw)", "True")) != []
    acc = ROOT / "tests" / "browser"
    scripts = sorted(acc.glob("0*.js"))
    assert len(scripts) >= 4, f"验收脚本缺失：{acc}"
    for js in scripts:
        src = js.read_text(encoding="utf-8")
        assert K.check_acceptance_reports_errors(src, js.name) == []
        assert K.check_acceptance_reports_errors(
            src.replace("consoleErrors, localBad", "x, y"), js.name) != []




def test_no_artificial_result_limit():
    """任务0：聚合与 Web 层不设条数上限，有多少显示多少。"""
    from scripts.aggregate import aggregator as A
    import inspect
    assert "n" not in inspect.signature(A.fetch_all).parameters
    svc = (ROOT / "web" / "core" / "service.py").read_text(encoding="utf-8")
    assert '"n":' not in svc and 'req["n"]' not in svc
    assert "aggregator.fetch_all(" in svc




def test_launcher_bat_keeps_console_for_diagnostics():
    """启动.bat 直接运行 python.exe：pythonw /B 会让启动失败静默闪退且无异常输出。"""
    raw = (ROOT / "web" / "启动.bat").read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n"), "批处理须保持 CRLF"
    txt = raw.decode("ascii")
    assert "pythonw" not in txt
    assert 'start "" /B' not in txt
    assert '"%~dp0.venv\\Scripts\\python.exe" "%~dp0launcher.py"' in txt
