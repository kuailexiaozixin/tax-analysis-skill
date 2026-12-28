#!/usr/bin/env python3
"""9333 CDP 壳契约：必须是 pywebview 独立应用，严禁启动 Edge 浏览器。"""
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


def test_webview_args_enable_page_level_cdp():
    """本机 WebView2 159 条件注入 --no-sandbox；CDP origin 收敛到固定本地 origin。"""
    env = shell.webview_env(9333)
    args = env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]
    assert "--remote-debugging-port=9333" in args
    assert "--no-sandbox" in args
    assert "--remote-allow-origins=http://127.0.0.1" in args
    assert "--remote-allow-origins=*" not in args


def test_no_sandbox_is_conditional_not_unconditional(monkeypatch):
    """--no-sandbox 属安全降级：仅命中已知缺陷主版本或显式开关时注入。"""
    monkeypatch.setattr(shell, "_webview2_runtime_major", lambda: 159)
    monkeypatch.delenv("TAX_WEBVIEW_NO_SANDBOX", raising=False)
    assert "--no-sandbox" in shell.webview_env(9333)["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]

    monkeypatch.setattr(shell, "_webview2_runtime_major", lambda: 160)
    assert "--no-sandbox" not in shell.webview_env(9333)["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]

    monkeypatch.setenv("TAX_WEBVIEW_NO_SANDBOX", "0")
    assert "--no-sandbox" not in shell.webview_env(9333)["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]
    monkeypatch.setenv("TAX_WEBVIEW_NO_SANDBOX", "1")
    assert "--no-sandbox" in shell.webview_env(9333)["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]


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
