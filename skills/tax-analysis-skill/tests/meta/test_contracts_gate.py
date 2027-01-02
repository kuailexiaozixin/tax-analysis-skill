#!/usr/bin/env python3
"""静态契约与变异自检：确保测试机制真能检测出历史上漏掉的那几类漏洞。"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import contract_checks as K  # noqa: E402



def test_gate_script_covers_all_layers():
    src = K.gate_source(ROOT)
    for fn in ("layer_static", "layer_pytest", "layer_close", "ensure_runtime",
               "layer_live", "layer_browser", "cleanup_runtime"):
        assert f"def {fn}(" in src, f"门禁缺少 {fn}"
    assert "playwright-cli" in src and "shutil.which" in src
    assert "WM_CLOSE" in src and "Microsoft .NET Framework" in src
    assert "关窗门禁" in src and '"--title"' in src
    assert "json/list" in src and "取数后台标签页无泄漏" in src
    for tag in ("L0 ", "L1 ", "L2.", "L3 ", "L4 ", "L5 "):
        assert tag in src, f"门禁缺少层标签 {tag}"



def test_mutation_gate_must_reject_playwright_error_output():
    sys.path.insert(0, str(ROOT))
    from scripts.quality.rules import _extract_json
    assert _extract_json("### Result\n{\"checkCount\": 49}\n") == '{"checkCount": 49}'
    assert _extract_json("### Error\nError: FAIL 真实六源聚合返回结果卡 :: 0\n") == ""



def test_pytest_temp_dir_is_isolated_from_shared_system_temp():
    """pytest 临时根必须固定在项目内，避免清理其他项目残留触发批量删除保护而误判失败。"""
    gate = K.gate_source(ROOT)
    conftest = (ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert K.check_pytest_isolation(gate, conftest) == []
    assert K.check_pytest_isolation(gate.replace("--basetemp", "--no-header"), conftest) != []
    assert K.check_pytest_isolation(gate, "") != []
    assert K.check_pytest_isolation(gate, "def pytest_configure(config): pass") != []



def test_gate_pytest_result_guard_rejects_skips_and_failures(monkeypatch):
    """T5：以相对关系断言结果守卫语义，不硬编码具体用例数。"""
    sys.path.insert(0, str(ROOT))
    from scripts.quality import rules as R
    monkeypatch.setattr(R, "MIN_PASSED", 10)
    assert R._pytest_ok(0, "10 passed in 1.0s") is True
    assert R._pytest_ok(0, "10 passed in 1.0s", 11) is False
    assert R._pytest_ok(0, "10 skipped in 0.1s") is False
    assert R._pytest_ok(0, "3 passed in 0.1s") is False
    assert R._pytest_ok(1, "10 passed in 1.0s") is False
    assert R._pytest_ok(0, "1 failed, 9 passed in 1s") is False



def test_gate_cleanup_is_guaranteed_by_finally():
    """运行态自举/浏览器层抛异常时也必须关窗回收，不能泄漏窗口与进程。"""
    gate = K.gate_source(ROOT)
    assert K.check_gate_cleanup(gate) == []
    assert K.check_gate_cleanup(gate.replace("finally:", "if True:")) != []
    assert K.check_gate_cleanup(gate.replace("results += [cleanup_runtime()]", "pass")) != []



def test_browser_evidence_guard_rejects_console_and_network_errors():
    """即使脚本内断言被改坏，门禁也要从留证载荷独立拦住控制台/网络错误。"""
    sys.path.insert(0, str(ROOT))
    from scripts.quality.rules import _browser_result_ok

    good = json.dumps({"checkCount": 65, "checks": ["x"] * 25, "bodyLen": 30, "readErr": 0,
                       "clipboard_match": True, "consoleErrors": [], "localBad": []})
    # 空结论放行缺口：只有错误字段而无实质断言/证据不得放行
    assert _browser_result_ok(json.dumps({"consoleErrors": [], "localBad": []})) is False
    assert _browser_result_ok(good) is True
    for field, bad_val in (("consoleErrors", ["TypeError: x"]),
                           ("localBad", ["404 http://127.0.0.1/x"])):
        d = json.loads(good)
        d[field] = bad_val
        assert _browser_result_ok(json.dumps(d)) is False, f"{field} 非空应判失败"
        d = json.loads(good)
        d.pop(field)
        assert _browser_result_ok(json.dumps(d)) is False, f"缺少 {field} 字段应判失败"
    d = json.loads(good)
    d["checkCount"] = 5
    assert _browser_result_ok(json.dumps(d)) is False
    assert _browser_result_ok("### Error\nError: FAIL x") is False
    assert _browser_result_ok("not json") is False
    assert _browser_result_ok("") is False



def test_launch_bat_bytes_contract():
    """启动.bat 必须 GBK + CRLF + 引用自身目录调用 launcher.py，双击即可用。"""
    bat = (ROOT / "web" / "启动.bat").read_bytes()
    assert K.check_launch_bat(bat) == []
    assert K.check_launch_bat(bat.replace(b"\r\n", b"\n")) != []
    assert K.check_launch_bat(bat.replace(b"launcher.py", b"main.py")) != []
    assert K.check_launch_bat(bat.replace(b"%~dp0", b"%%CD%%")) != []
    assert K.check_launch_bat(b"") != []



def test_browser_acceptance_assets_live_in_tests_browser():
    """旧 validation/ 已并入 tests/：门禁读写、静态契约与文档必须指向 tests/browser，
    否则真实点击留证会写到错误位置或整层被跳过。"""
    sys.path.insert(0, str(ROOT))
    from scripts.quality import browser
    from scripts.quality import runner
    assert browser.ACC == ROOT / "tests" / "browser"
    assert runner.ACC == ROOT / "tests" / "browser"
    gate = K.gate_source(ROOT)
    assert "validation" not in gate, "门禁脚本仍引用已删除的 validation/"
    web_meta = (ROOT / "tests" / "meta" / "test_contracts_web.py").read_text(encoding="utf-8")
    assert 'ROOT / "tests" / "browser"' in web_meta
    assert 'ROOT / "validation"' not in web_meta
    acc = ROOT / "tests" / "browser"
    scripts = sorted(p.name for p in acc.glob("0*.js"))
    assert len(scripts) >= 4, f"验收脚本缺失：{scripts}"
    assert sorted(p.name for p in acc.glob("result_0*.json")) == [
        "result_01.json", "result_02.json", "result_03.json", "result_04.json"]
    for js in scripts:
        src = (acc / js).read_text(encoding="utf-8")
        assert K.check_acceptance_reports_errors(src, js) == []
    readme = (ROOT / "web" / "README.md").read_text(encoding="utf-8")
    assert "validation/acceptance" not in readme
    assert "tests/browser" in readme


def test_each_gate_module_that_reports_has_report_helper():
    """浏览器门禁仍调用 _report；缺失会让真实开窗/浏览器层直接 NameError 崩掉整轮门禁。"""
    sys.path.insert(0, str(ROOT))
    from scripts.quality import browser
    from scripts.quality import runner
    for mod in (browser, runner):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        if "_report(" in src:
            assert callable(getattr(mod, "_report", None)), f"{mod.__name__} 调用了未定义的 _report"



def test_gate_runtime_bootstrap_popen_uses_string_args_and_env(monkeypatch, tmp_path):
    """Windows Popen 不能接收 int：端口常量直接进入 argv/env 会让真实门禁在自举阶段 TypeError。"""
    import urllib.error
    sys.path.insert(0, str(ROOT))
    from scripts.quality import runner as G

    calls = {"n": 0, "args": None, "env": None}

    class Resp:
        def __init__(self, payload):
            self.payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return self.payload

    def fake_urlopen(url, timeout=0):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise urllib.error.URLError("down")
        return Resp(b'<div class="app" data-page="home"></div>')

    class FakePopen:
        def __init__(self, args, cwd=None, stdout=None, stderr=None, env=None, creationflags=0):
            calls["args"], calls["env"] = args, env
            self.pid = 12345
        def poll(self):
            return 0

    monkeypatch.setattr(G.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(G.subprocess, "Popen", FakePopen)
    profile = tmp_path / "runtime-profile"
    monkeypatch.setattr(G, "ACC", tmp_path)
    monkeypatch.setattr(G, "CDP_PORT", 9441)
    monkeypatch.setattr(G, "VERIFY_PORT", 8766)
    monkeypatch.setattr(G, "BASE", "http://127.0.0.1:8766")
    monkeypatch.setattr(G, "_RUNTIME_PROC", None)
    monkeypatch.setattr(G, "_RUNTIME_PROFILE", profile)
    assert G.ensure_runtime(timeout=2) is True
    assert all(isinstance(a, str) for a in calls["args"]), calls["args"]
    assert all(isinstance(v, str) for v in calls["env"].values()), calls["env"]
    assert isinstance(calls["env"]["TAX_CDP_PORT"], str)
    assert calls["env"]["TAX_CDP_ENDPOINT"] == "http://127.0.0.1:9441"
    # 自举运行态与用户已开应用并行：必须使用独立 WebView2 数据目录
    assert calls["env"]["TAX_WEBVIEW_DATA_DIR"] == str(profile)
    assert profile.is_dir()


def test_live_original_contract_uses_original_page_helpers():
    """L2.3 必须跟随当前 UI 的 /original 原文入口并验证 .orig-body 正文，不再匹配旧 /detail 内联入口。"""
    sys.path.insert(0, str(ROOT))
    from scripts.quality import rules as G
    agg = ('<section id="results"><article data-original="/original?source=flk&amp;url=https%3A%2F%2Fx">'
           '<a href="/original?source=flk&amp;url=https%3A%2F%2Fx" data-open-original="1">原文</a></article></section>')
    assert G._original_link(agg) == "/original?source=flk&url=https%3A%2F%2Fx"
    assert G._original_link('<section id="results"></section>') == ""
    body_html = ('<section id="original-page"><div class="orig-body">'
                 '<p class="orig-p">第一条 在中华人民共和国境内销售货物。</p>'
                 '<p class="orig-p">第二条 增值税税率。</p></div></section>')
    text = G._original_body_text(body_html)
    assert "第一条" in text and "第二条" in text and len(text) > 20
    failed = ('<section id="original-page"><div class="orig-wrap">'
              '<p class="orig-p">未能读取原文正文，请稍后重试。</p></div></section>')
    assert G._original_body_text(failed) == ""
    src = (ROOT / "scripts" / "quality" / "runner.py").read_text(encoding="utf-8")
    assert "_original_link(" in src and "_original_body_text(" in src
    assert '/detail?' not in src


def test_gate_live_cdp_probe_uses_isolated_verify_port():
    """L2.6 必须探测隔离 CDP 端口，不能因父进程环境而回落到正在运行的用户 9333。"""
    src = (ROOT / "scripts" / "quality" / "runner.py").read_text(encoding="utf-8")
    assert "Config.cdp_endpoint()" not in src
    assert 'ep = f"http://127.0.0.1:{CDP_PORT}"' in src

def test_gate_close_layer_uses_isolated_webview_profile():
    """关窗门禁必须用独立 WebView2 数据目录，不能与正在运行的应用抢同一 profile。"""
    src = (ROOT / "scripts" / "quality" / "browser.py").read_text(encoding="utf-8")
    assert "TAX_WEBVIEW_DATA_DIR" in src


def test_tests_dir_contains_only_pytest_files():
    """T1：tests/ 是全方位全场景测试总集：顶层只放 pytest 可收集的测试与公共件；
    真机脚本归 tests/live/，浏览器验收归 tests/browser/。"""
    tests_dir = ROOT / "tests"
    allowed = {"conftest.py", "fakes.py", "__init__.py"}
    for p in tests_dir.iterdir():
        if p.is_file() and p.suffix == ".py":
            assert p.name in allowed or p.name.startswith("test_"), f"tests/ 顶层混入非测试脚本：{p.name}"
    live = ROOT / "tests" / "live"
    for name in ("smoke_integration.py", "_nav_bench.py", "_nav_cold.py"):
        assert (live / name).exists(), f"真机脚本缺失：{name}"
    browser = ROOT / "tests" / "browser"
    for name in ("04_all_controls_real_clicks.js", "result_04.json"):
        assert (browser / name).exists(), f"浏览器验收缺项：{name}"
    assert not (ROOT / "validation").exists(), "旧 validation/ 目录应已并入 tests/"
