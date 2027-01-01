"""web_contracts 关注点的静态契约。"""

from __future__ import annotations

import re
from pathlib import Path


WEB_FILES_IN_ROOT = (
    ".env.example", ".gitignore", ".launcher-test.pid", ".sesskey",
    ".verify-shell.pid", ".verify-web.pid", "launcher.json", "launcher.py",
    "pyproject.toml", "requirements.txt", "启动.bat",
    "启动诊断.log", ".venv",
)
# 根 README 是仓库级说明（技能入口、安装、目录对照），不是 Web 应用文件；
# 但若它只是 Web 应用的说明副本，就仍属残留——用首个标题区分两者。
_REPO_README_MIN_MARKERS = ("skills/", "安装", "目录")
CLI_THRESHOLD_MARKS = ("python scripts/shell.py", "在终端运行", "按 Ctrl+C")



def check_no_cli_threshold(src: str, label: str) -> list[str]:
    return [f"{label} 面向普通用户却含命令行门槛「{m}」"
            for m in CLI_THRESHOLD_MARKS if m in src]




def check_htmx_include_clean(src: str, label: str) -> list[str]:
    """hx-include 必须选中表单内控件，不得序列化 <form> 自身（htmx 4 会产生 xxx=undefined 脏字段）。"""
    bad = []
    pat = re.compile(r"""["']hx-include["']\s*:\s*["']#([a-z-]+)["']|hx-include=["']#([a-z-]+)["']""")
    for m in pat.finditer(src):
        ident = m.group(1) or m.group(2)
        bad.append(f"{label} 的 hx-include=\"#{ident}\" 会序列化 form 自身，产生 {ident}=undefined 脏字段")
    return bad




def check_key_fname(app_src: str) -> list[str]:
    if "key_fname" not in app_src:
        return ["web/app.py 未通过 key_fname 固定会话密钥落点"]
    m = re.search(r"^\s*key_fname\s*=\s*(.+)$", app_src, re.M)
    val = m.group(1).strip().rstrip(",") if m else ""
    if ".sesskey" not in val or ("__file__" not in val and "web/" not in val):
        return [f"web/app.py 的 key_fname={val!r} 未固定在 web/ 目录内"]
    return []




def check_root_clean(root: Path) -> list[str]:
    bad = [f"Web 应用文件 {name} 残留在技能根目录" for name in WEB_FILES_IN_ROOT
           if (root / name).exists()]
    readme = root / "README.md"
    if readme.exists():
        try:
            text = readme.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if not all(m in text for m in _REPO_README_MIN_MARKERS):
            bad.append("根 README.md 不是仓库级说明（缺技能入口/安装/目录对照），疑似 Web 应用说明副本")
    return bad




def check_oneclick_bootstrap(main_src: str) -> list[str]:
    """普通用户双击 启动.bat 后应自动起服务与 pywebview 窗口，无需手动命令。"""
    bad = []
    for mark in ("ensure_shell_port", "_open_desktop_window",
                 "shell_mod.main(api=Api(), text_select=True, url=url, port=port,",
                 "server.should_exit = True"):
        if mark not in main_src:
            bad.append(f"web/main.py 缺少一键启动/关窗退出要素 {mark!r}")
    return bad




def check_search_form_sync(src: str) -> list[str]:
    """htmx 4 默认 hx-sync=this:drop，慢检索期间用户切换关键词会被静默丢弃。"""
    if "hx-sync" not in src or "this:replace" not in src:
        return ["web/views.py 的搜索表单未设 hx-sync=this:replace；"
                "在途检索期间点击新税种/搜索按钮会被 htmx 静默丢弃"]
    return []




def check_dependencies_consistent(web_dir: Path) -> list[str]:
    """W5：pyproject.toml 与 requirements.txt 依赖清单保持一致（防漂移）。"""
    import tomllib
    py = web_dir / "pyproject.toml"
    req = web_dir / "requirements.txt"
    if not (py.exists() and req.exists()):
        return ["web/ 缺少 pyproject.toml 或 requirements.txt"]
    deps = set(tomllib.loads(py.read_text(encoding="utf-8")).get("project", {}).get("dependencies", []))
    lines = {l.strip() for l in req.read_text(encoding="utf-8").splitlines()
             if l.strip() and not l.startswith("#")}
    return [] if deps == lines else [f"依赖清单漂移：pyproject={sorted(deps)} requirements={sorted(lines)}"]


def check_dev_dependencies_closed(web_dir: Path) -> list[str]:
    """离线测试依赖须有独立开发清单，不混入普通用户运行依赖。"""
    req = web_dir / "requirements.txt"
    dev = web_dir / "requirements-dev.txt"
    bad: list[str] = []
    if not dev.exists():
        return ["web/requirements-dev.txt 缺失，离线门禁所需 pytest 未声明"]
    dev_lines = [l.strip() for l in dev.read_text(encoding="utf-8").splitlines()
                 if l.strip() and not l.lstrip().startswith("#")]
    if not any(l.startswith("pytest") for l in dev_lines):
        bad.append("web/requirements-dev.txt 未声明 pytest")
    if "-r requirements.txt" not in dev_lines:
        bad.append("web/requirements-dev.txt 未复用 -r requirements.txt")
    if req.exists() and any(l.strip().startswith("pytest") for l in req.read_text(encoding="utf-8").splitlines()):
        bad.append("pytest 不应进入普通用户运行依赖 requirements.txt")
    return bad


def check_web_ports_from_config(web_dir: Path) -> list[str]:
    """W1：Web 应用代码端口统一从 Config 读取，不散落字面端口。"""
    bad = []
    for name in ("main.py", "bootstrap.py", "core/service.py", "ui/formatter.py"):
        p = web_dir / name
        if not p.exists():
            continue
        src = p.read_text(encoding="utf-8")
        if re.search(r'(?<!\d)(9333|8765)(?!\d)', src):
            bad.append(f"web/{name} 含硬编码端口字面量，应统一读 Config")
    return bad


def check_launch_bat(data: bytes) -> list[str]:
    """启动.bat 是普通用户唯一入口：必须 GBK、CRLF、定位自身目录并调用 launcher.py。"""
    bad = []
    if not data:
        return ["web/启动.bat 缺失或为空"]
    try:
        text = data.decode("gbk")
    except UnicodeDecodeError:
        bad.append("web/启动.bat 非 GBK 编码，cmd 下中文会乱码")
        text = data.decode("utf-8", "replace")
    bare_lf = data.count(b"\n") - data.count(b"\r\n")
    if bare_lf:
        bad.append(f"web/启动.bat 含 {bare_lf} 处裸 LF，Windows 批处理必须 CRLF")
    if "launcher.py" not in text:
        bad.append("web/启动.bat 未调用 launcher.py")
    if "%~dp0" not in text:
        bad.append("web/启动.bat 未使用 %~dp0 定位脚本所在目录")
    return bad


