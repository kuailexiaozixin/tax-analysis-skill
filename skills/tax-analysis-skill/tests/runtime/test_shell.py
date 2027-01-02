#!/usr/bin/env python3
"""9333 CDP 壳契约：必须是 pywebview 独立应用，严禁启动 Edge 浏览器。"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import shell  # noqa: E402


def test_shell_never_launches_edge_browser():
    """只允许 pywebview 独立应用；不得存在系统 Edge 浏览器启动路径。"""
    src = Path(shell.__file__).read_text(encoding="utf-8")
    assert "msedge.exe" not in src
    assert not hasattr(shell, "_edge_exe")
    assert not hasattr(shell, "build_edge_cmd")


def test_webview_args_keep_cdp_origin_narrow_and_port_single_sourced():
    """端口由 pywebview setting 注入；环境参数只收敛 origin，默认不关闭沙箱。"""
    args = shell.webview_env()["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]
    assert args == "--remote-allow-origins=http://127.0.0.1"
    assert "--remote-debugging-port" not in args
    assert "--remote-allow-origins=*" not in args
    assert "--no-sandbox" not in args


def test_sandbox_fallback_triggered_only_by_runtime_probe(monkeypatch):
    """沙箱降级只由运行态判据决定：CDP 页面可求值时视为 renderer 正常。"""
    monkeypatch.setattr(shell, "_eval_ok", lambda port, timeout=3.0: False)
    assert shell._renderer_alive(9333) is False
    monkeypatch.setattr(shell, "_eval_ok", lambda port, timeout=3.0: True)
    assert shell._renderer_alive(9333) is True


def test_webview2_159_targets_without_pid_are_not_blocked(monkeypatch, tmp_path):
    """WebView2 159 CDP /json/list 的 page 目标不含 pid，不能据此误判沙箱阻断。"""
    monkeypatch.setenv("TAX_WEBVIEW_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TAX_WEBVIEW_NO_SANDBOX", raising=False)
    shell.remember_sandbox_blocked(True)
    monkeypatch.setattr(shell, "_webview2_targets",
                        lambda port, timeout=2.0: [{"type": "page", "url": "http://127.0.0.1:8765/"}])
    monkeypatch.setattr(shell, "_eval_ok", lambda port, timeout=3.0: True)
    monkeypatch.setattr(shell.os, "_exit", lambda code: (_ for _ in ()).throw(SystemExit(code)))
    shell._watch_renderer(None, 9333, deadline=0, settle=0)
    assert shell.sandbox_blocked_cached() is False


def test_webview_env_no_sandbox_is_explicit_param_only():
    """--no-sandbox 仅由显式参数注入；默认构造不含任何沙箱降级。"""
    assert shell.webview_env()["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] == (
        "--remote-allow-origins=http://127.0.0.1")
    assert shell.webview_env(no_sandbox=True)["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] == (
        "--remote-allow-origins=http://127.0.0.1 --no-sandbox")


def test_sandbox_blocked_memory_round_trip(monkeypatch, tmp_path):
    """判定结果落盘记忆：落记→读到 True；解除后删除→读到 False。"""
    monkeypatch.setenv("TAX_WEBVIEW_DATA_DIR", str(tmp_path))
    shell.remember_sandbox_blocked(False)
    assert shell.sandbox_blocked_cached() is False
    shell.remember_sandbox_blocked(True)
    assert shell.sandbox_blocked_cached() is True
    shell.remember_sandbox_blocked(False)
    assert shell.sandbox_blocked_cached() is False


def test_watch_renderer_records_verdict_and_exits_when_blocked(monkeypatch, tmp_path):
    """有界轮询取代盲等：目标出现后按 renderer 归属判定；阻断→记账+77；正常→清记忆。"""
    monkeypatch.setenv("TAX_WEBVIEW_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TAX_WEBVIEW_NO_SANDBOX", raising=False)
    monkeypatch.setattr(shell, "_webview2_targets",
                        lambda port, timeout=2.0: [{"type": "page", "pid": 0, "url": ""}])
    monkeypatch.setattr(shell, "_eval_ok", lambda port, timeout=3.0: False)
    monkeypatch.setattr(shell.os, "_exit", lambda code: (_ for _ in ()).throw(SystemExit(code)))

    with pytest.raises(SystemExit) as e:
        shell._watch_renderer(None, 9333, deadline=0, settle=0)
    assert e.value.code == 77
    assert shell.sandbox_blocked_cached() is True

    # 已降级进程不得再退出重跑（防死循环）
    monkeypatch.setenv("TAX_WEBVIEW_NO_SANDBOX", "1")
    shell._watch_renderer(None, 9333, deadline=0, settle=0)
    assert shell.sandbox_blocked_cached() is True

    # 判定正常：清除记忆且不退出
    monkeypatch.delenv("TAX_WEBVIEW_NO_SANDBOX", raising=False)
    monkeypatch.setattr(shell, "_eval_ok", lambda port, timeout=3.0: True)
    monkeypatch.setattr(shell, "_webview2_targets",
                        lambda port, timeout=2.0: [{"type": "page", "url": "http://x/"}])
    shell._watch_renderer(None, 9333, deadline=0, settle=0)
    assert shell.sandbox_blocked_cached() is False


def test_watch_renderer_inconclusive_leaves_memory_untouched(monkeypatch, tmp_path):
    """截止时间内始终无 CDP 目标：无证据不下结论，不改动既有记忆。"""
    monkeypatch.setenv("TAX_WEBVIEW_DATA_DIR", str(tmp_path))
    shell.remember_sandbox_blocked(True)
    monkeypatch.setattr(shell, "_webview2_targets", lambda port, timeout=2.0: [])
    monkeypatch.setattr(shell.time, "sleep", lambda s: None)
    shell._watch_renderer(None, 9333, deadline=0.05, settle=0)
    assert shell.sandbox_blocked_cached() is True, "无证据不得清除既有阻断记忆"

    shell.remember_sandbox_blocked(False)
    shell._watch_renderer(None, 9333, deadline=0.05, settle=0)
    assert shell.sandbox_blocked_cached() is False, "无证据也不得凭空落记阻断"


def test_main_accepts_explicit_params_without_argv_hack(monkeypatch):
    """程序内调用显式传参，不依赖临时改写全局 sys.argv。"""
    calls = []
    monkeypatch.setattr(shell, "_reusable_shell", lambda port: (False, "端口空闲"))
    monkeypatch.setattr(shell, "_port_in_use", lambda port: False)
    monkeypatch.setattr(sys, "argv", ["pytest"])
    import webview
    monkeypatch.setattr(webview, "create_window",
                       lambda title, url, hidden=False, js_api=None, text_select=False:
                       calls.append((title, url, hidden)))
    monkeypatch.setattr(webview, "start", lambda **kw: None)
    assert shell.main(url="http://127.0.0.1:8765", port=9334, title="自定标题", visible=True) == 0
    assert calls == [("自定标题", "http://127.0.0.1:8765", False)]
    assert webview.settings["REMOTE_DEBUGGING_PORT"] == 9334


def test_main_window_registered_first_before_precreate(monkeypatch):
    """白窗护栏：pywebview 以 windows[0] 为主窗口，原文预建窗只能排在主窗口之后。"""
    order = []
    monkeypatch.setattr(shell, "_reusable_shell", lambda port: (False, "端口空闲"))
    monkeypatch.setattr(shell, "_port_in_use", lambda port: False)
    monkeypatch.setattr(sys, "argv", ["pytest"])

    import webview
    monkeypatch.setattr(webview, "create_window",
                       lambda *a, **k: order.append(("create_window", a[1])) or object())
    monkeypatch.setattr(webview, "start", lambda **kw: None)

    api = type("Api", (), {"precreate_window": lambda self: order.append(("precreate", None))})()
    assert shell.main(api=api, url="http://127.0.0.1:8765", port=9334, visible=True) == 0
    assert [x[0] for x in order].index("create_window") < [x[0] for x in order].index("precreate")


def test_storage_path_defaults_to_localappdata(monkeypatch, tmp_path):
    monkeypatch.delenv("TAX_WEBVIEW_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert shell._storage_path() == str(tmp_path / "tax-analysis-skill" / "webview2")


def test_storage_path_supports_gate_isolation_override(monkeypatch, tmp_path):
    """门禁关窗层与用户已开应用并行时须用独立 WebView2 数据目录，避免 profile 占用导致初始化失败。"""
    override = tmp_path / "close-profile"
    monkeypatch.setenv("TAX_WEBVIEW_DATA_DIR", str(override))
    assert shell._storage_path() == str(override)
    assert override.is_dir()


def test_main_starts_pywebview_when_port_free(monkeypatch):
    calls = []
    monkeypatch.setattr(shell, "_reusable_shell", lambda port: (False, "端口空闲"))
    monkeypatch.setattr(shell, "_port_in_use", lambda port: False)
    monkeypatch.setattr(sys, "argv", ["shell.py", "https://example.test/", "--port", "9333"])

    import webview

    monkeypatch.setattr(webview, "create_window", lambda title, url, hidden=False, js_api=None, text_select=False: calls.append(("window", title, url, hidden)))
    monkeypatch.setattr(webview, "start", lambda **kw: calls.append(("start", kw)))

    assert shell.main() == 0
    assert calls[0] == ("window", "WebView", "https://example.test/", True)
    assert calls[1][0] == "start"
    assert calls[1][1]["gui"] == "edgechromium"
    assert calls[1][1]["storage_path"]
    assert webview.settings["REMOTE_DEBUGGING_PORT"] == 9333
    assert webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] is False


def test_direct_cli_reuses_shell_without_project_on_python_path(tmp_path):
    code = """import runpy, subprocess, sys
from types import SimpleNamespace
subprocess.run = lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout='', stderr='')
script, sys.argv = sys.argv[1], sys.argv[1:]
runpy.run_path(script, run_name='__main__')
"""
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c", code,
         str(ROOT / "scripts" / "shell.py"), "about:blank"],
        cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "直接复用" in result.stdout


def test_main_reuses_healthy_shell_without_spawning_second_window(monkeypatch):
    """9333 已有握手可用的壳时直接复用，不起第二个窗口、不抢端口。"""
    calls = []
    monkeypatch.setattr(shell, "_reusable_shell", lambda port: (True, ""))
    import webview

    monkeypatch.setattr(webview, "start", lambda **kw: calls.append(("start", kw)))
    monkeypatch.setattr(sys, "argv", ["shell.py", "https://example.test/", "--port", "9333"])

    assert shell.main() == 0
    assert calls == []


def test_main_warns_instead_of_spawning_when_port_held_by_dead_shell(monkeypatch, capsys):
    """端口被失效的白屏旧壳占用时明确报错退出，不静默叠加双壳。"""
    calls = []
    monkeypatch.setattr(shell, "_reusable_shell", lambda port: (False, "握手超时"))
    monkeypatch.setattr(shell, "_port_in_use", lambda port: True)
    import webview

    monkeypatch.setattr(webview, "start", lambda **kw: calls.append(("start", kw)))
    monkeypatch.setattr(sys, "argv", ["shell.py", "https://example.test/", "--port", "9333"])

    assert shell.main() == 2
    assert calls == []
    out = capsys.readouterr().out
    assert "9333" in out and "旧" in out


def test_main_visible_still_opens_window_when_shell_reusable(monkeypatch):
    """桌面应用主进程（--visible）在 9333 已有健康壳时仍须开可见主窗口。

    修复「启动.bat 闪退」：此前复用快路径直接 return 0 跳过 create_window，
    主窗口不开、服务随进程退出。取数附着已有壳，主窗口纯展示，无需另建取数壳。
    """
    calls = []
    monkeypatch.setattr(shell, "_reusable_shell", lambda port: (True, ""))
    import webview
    monkeypatch.setattr(webview, "create_window",
                       lambda title, url, hidden=False, js_api=None, text_select=False:
                       calls.append(("window", title, url, hidden)))
    monkeypatch.setattr(webview, "start", lambda **kw: calls.append(("start", kw)))
    monkeypatch.setattr(sys, "argv", ["shell.py", "http://127.0.0.1:8765", "--port", "9333",
                                       "--title", "税法依据实时检索", "--visible"])
    assert shell.main() == 0
    assert calls[0][0] == "window" and calls[0][3] is False, f"可见主窗口未创建: {calls}"
    assert calls[-1][0] == "start"
