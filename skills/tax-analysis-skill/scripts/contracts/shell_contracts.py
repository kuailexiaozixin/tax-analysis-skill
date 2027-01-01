"""shell_contracts 关注点的静态契约。"""

from __future__ import annotations

import re


def check_shell_red_lines(src: str) -> list[str]:
    bad = []
    for mark in ("msedge.exe", "_edge_exe", "build_edge_cmd"):
        if mark in src:
            bad.append(f"shell.py 不得启动 Edge 浏览器（发现 {mark}）")
    code_lines = [ln for ln in src.splitlines() if not ln.strip().startswith("#")]
    code = "\n".join(code_lines)
    # 沙箱降级只允许由运行态判据驱动：必须同时存在探测函数与一次性重启闸门，
    # 否则就是无条件关闭沙箱（安全面被无谓放大）。
    if "--no-sandbox" in code and not ("_renderer_blocked" in code and "TAX_WEBVIEW_NO_SANDBOX" in code):
        bad.append("shell.py 的 --no-sandbox 必须由运行态判据驱动（缺 _renderer_blocked / 重试闸门）")
    if not re.search(r"private_mode\s*=\s*False", src):
        bad.append("shell.py 缺少 private_mode=False（关闭窗口时 pywebview 会批量 rmtree 用户数据目录，"
                   "触发安全删除拦截并在 FormClosed 回调抛出 .NET PythonException）")
    if "rmtree" in "\n".join(code_lines):
        bad.append("shell.py 不得自行批量删除用户数据目录")
    return bad




def check_health_handshake(service_src: str, bridge_src: str) -> list[str]:
    """健康检查必须与取数同口径实测握手，不得只看 /json/version 200 就报已连接。"""
    bad = []
    if "cdp_handshake_ok" not in service_src:
        bad.append("web/service.py 未调用 cdp_handshake_ok，会重演健康检查假连接")
    if not re.search(r"def cdp_handshake_ok\(", bridge_src):
        bad.append("scripts/fetch/web_bridge.py 缺少 cdp_handshake_ok 实测握手函数")
    if "_connect" not in bridge_src:
        bad.append("scripts/fetch/web_bridge.py 未实测 _engine._connect 握手")
    return bad




def check_engine_worker_cleanup(src: str) -> list[str]:
    """worker 页跨子进程共享复用，不反复新建/关闭，避免弹窗瞬闪。"""
    bad = []
    if "def close_worker(" not in src:
        bad.append("scripts/fetch/_engine.py 缺少 close_worker()")
    if "atexit.register(close_worker)" not in src:
        bad.append("scripts/fetch/_engine.py 未注册 atexit 清理")
    if "window.__tax_worker" not in src:
        bad.append("scripts/fetch/_engine.py 未标记共享 worker 页，子进程无法复用")
    if "w.close()" in src:
        bad.append("scripts/fetch/_engine.py 子进程退出时关闭了共享 worker 页，会导致反复弹窗瞬闪")
    return bad




def check_pytest_isolation(gate_src: str, conftest_src: str) -> list[str]:
    """pytest 临时根必须隔离在项目内：共享系统 TEMP 会被其他项目残留拖累，
    收尾批量清理触发安全删除拦截，pytest 退出码非零导致门禁误判失败。"""
    bad = []
    if "--basetemp" not in gate_src:
        bad.append("scripts/gate.py 运行 pytest 未指定 --basetemp，会共用系统 TEMP 并在收尾清理他项目残留")
    if "no:cacheprovider" not in gate_src:
        bad.append("scripts/gate.py 未禁用 pytest 缓存，会在根目录生成 .pytest_cache")
    if not conftest_src:
        bad.append("缺少 tests/conftest.py：直接运行 pytest 时 basetemp 未隔离到项目内")
    elif "basetemp" not in conftest_src or ".pytest_tmp" not in conftest_src:
        bad.append("tests/conftest.py 未把 basetemp 固定到项目内 tests/.pytest_tmp")
    return bad




def check_gate_cleanup(src: str) -> list[str]:
    """门禁的运行态阶段无论成功或抛异常都必须走 finally 关窗回收。"""
    lines = src.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "finally:":
            # 只检查 finally 块（缩进大于 finally 行的后续行），避免正则回溯。
            base = len(line) - len(line.lstrip())
            for nxt in lines[i + 1:]:
                if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= base:
                    break
                if "cleanup_runtime()" in nxt:
                    return []
    return ["scripts/gate.py 未在 finally 中调用 cleanup_runtime()，任一层异常会泄漏窗口与进程"]




def check_gate_browser_result_gate(src: str) -> list[str]:
    """浏览器留证校验要抽成纯函数，避免只能靠真实浏览器验证且漏掉控制台/网络错误。"""
    bad = []
    if "def _browser_result_ok(" not in src:
        bad.append("门禁源码缺少 _browser_result_ok 纯函数，留证校验无法被单测覆盖")
    if not re.search(r"_browser_result_ok\(", src.replace("def _browser_result_ok(", "", 1)):
        bad.append("layer_browser 未调用 _browser_result_ok 校验浏览器留证")
    return bad


