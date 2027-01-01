#!/usr/bin/env python3
"""零门槛启动契约：双击 启动.bat 即自动拉起 Web 服务与 pywebview 应用窗口，无需命令行开壳。"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def test_bootstrap_module_exists():
    from web import bootstrap
    assert callable(bootstrap.ensure_shell_port)


def test_ensure_shell_port_reuses_healthy_shell(monkeypatch):
    """已有握手可用的壳时直接复用，不新开端口。"""
    from web import bootstrap

    monkeypatch.delenv("TAX_CDP_ENDPOINT", raising=False)
    monkeypatch.setattr(bootstrap.shell, "_reusable_shell", lambda port, timeout=3.0: (True, ""))
    assert bootstrap.ensure_shell_port(9333) == (9333, True)
    assert "TAX_CDP_ENDPOINT" not in os.environ


def test_ensure_shell_port_uses_preferred_when_free(monkeypatch):
    """端口空闲时沿用默认 9333，与取数引擎契约一致。"""
    from web import bootstrap

    monkeypatch.delenv("TAX_CDP_ENDPOINT", raising=False)
    monkeypatch.setattr(bootstrap.shell, "_reusable_shell", lambda port, timeout=3.0: (False, "空闲"))
    monkeypatch.setattr(bootstrap.shell, "_port_in_use", lambda port: False)
    assert bootstrap.ensure_shell_port(9333) == (9333, False)
    assert os.environ.get("TAX_CDP_ENDPOINT") in (None, "http://127.0.0.1:9333")


def test_ensure_shell_port_auto_relocates_dead_shell(monkeypatch):
    """默认端口被失效旧壳占用时自动改用空闲端口并同步端点，用户零操作。"""
    from web import bootstrap

    monkeypatch.delenv("TAX_CDP_ENDPOINT", raising=False)
    monkeypatch.setattr(bootstrap.shell, "_reusable_shell", lambda port, timeout=3.0: (False, "握手超时"))
    used = {9333, 9334}

    def port_in_use(port):
        return port in used

    monkeypatch.setattr(bootstrap.shell, "_port_in_use", port_in_use)
    assert bootstrap.ensure_shell_port(9333, span=6) == (9335, False)
    assert os.environ["TAX_CDP_ENDPOINT"] == "http://127.0.0.1:9335"


def test_main_server_mode_has_no_desktop_window(monkeypatch):
    """server 模式（CI/仅服务）不弹 pywebview 窗口。"""
    from web import main as M

    calls = []

    class FakeServer:
        def __init__(self, config):
            self.config = config
            self.should_exit = False

        def run(self):
            calls.append(("run",))

    monkeypatch.setattr(M.uvicorn, "Server", FakeServer)
    monkeypatch.setattr(M, "_open_desktop_window", lambda *a, **kw: calls.append(("window",)))
    monkeypatch.setattr(sys, "argv", ["main.py", "--server"])
    monkeypatch.delenv("SERVER_ONLY", raising=False)
    M.main() if hasattr(M, "main") else M._cli()
    assert ("run",) in calls
    assert ("window",) not in calls


def test_no_cli_shell_instructions_in_user_facing_text():
    """面向普通用户的文案不得要求手动开终端跑脚本，也不得让用户手输网址。"""
    files = [
        ROOT / "web" / "core" / "service.py",
        ROOT / "web" / "ui" / "formatter.py",
        ROOT / "web" / "README.md",
        ROOT / "web" / "launcher.json",
    ]
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert "python scripts/shell.py" not in text, f"{f.name} 仍要求用户命令行开壳"
        assert "在终端运行" not in text, f"{f.name} 仍要求用户开终端"
    assert "启动.bat" in (ROOT / "web" / "README.md").read_text(encoding="utf-8")


def test_main_opens_app_window_and_stops_service_on_close(monkeypatch):
    """普通模式：服务就绪后主线程开 pywebview 应用窗口，关窗即停服务。"""
    from web import main as M

    calls = []
    state = {}

    class FakeServer:
        def __init__(self, config):
            self.config = config
            self.should_exit = False
            self.started = False

        def run(self):
            calls.append(("server_start",))
            self.started = True

    monkeypatch.setattr(M.uvicorn, "Server", FakeServer)

    def open_window(url, port, server, title="税法依据实时检索"):
        calls.append(("window", url, port, title))
        state["server"] = server
        server.should_exit = True

    monkeypatch.setattr(M, "_open_desktop_window", open_window)
    monkeypatch.setattr(sys, "argv", ["main.py"])
    monkeypatch.delenv("SERVER_ONLY", raising=False)
    M.main() if hasattr(M, "main") else M._cli()
    assert calls[0] == ("server_start",)
    assert calls[1][0] == "window"
    assert "127.0.0.1:8765" in calls[1][1]
    assert state["server"].should_exit is True


def test_main_does_not_open_window_when_its_server_fails_to_bind(monkeypatch):
    """另一个实例占着端口时，不把对方的监听误判成本实例已就绪。"""
    from web import main as M

    class FailedServer:
        def __init__(self, config):
            self.config = config
            self.should_exit = False
            self.started = False

        def run(self):
            return

    monkeypatch.setattr(M.uvicorn, "Server", FailedServer)
    monkeypatch.setattr(
        M, "_open_desktop_window",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("不应创建白屏窗口")),
    )
    monkeypatch.setattr(sys, "argv", ["main.py"])
    monkeypatch.delenv("SERVER_ONLY", raising=False)
    try:
        M.main()
    except SystemExit as exc:
        assert exc.code == 1
    else:
        raise AssertionError("服务启动失败时应退出")
