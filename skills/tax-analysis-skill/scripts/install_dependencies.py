#!/usr/bin/env python3
"""安装取数底座依赖（进程内 CDP 路线，开箱即用）。

技术底座：pywebview 壳（WebView2 + CDP 端口）+ 进程内 Playwright `connect_over_cdp` 直连，
取数经 `scripts/fetch/_engine.py`。

依赖清单默认取 `web/requirements.txt`（可由调用方注入任意 PEP 508 清单路径），
本脚本逐条动态探测、缺失时安装，不写死本机路径。

playwright 的 CDP 直连不需要浏览器二进制（壳自带 WebView2 渲染器），
安装时设 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 避免下载无用浏览器包。
"""

import os
import subprocess
import sys
from pathlib import Path


def ensure(module, pip_name, note=""):
    """检测 Python 模块，缺失时用当前解释器安装。"""
    try:
        __import__(module)
        print(f"  [ok] {pip_name} 已安装")
        return True
    except ImportError:
        pass
    print(f"  [install] {pip_name} 未安装，正在安装…{note}")
    env = dict(os.environ)
    if pip_name == "playwright":
        env["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] = "1"  # CDP 直连不需要浏览器二进制
    r = subprocess.run(
        f'"{sys.executable}" -m pip install {pip_name}',
        shell=True, capture_output=True, text=True, env=env,
    )
    if r.returncode != 0:
        print(f"  [fail] pip 安装 {pip_name} 失败：{r.stderr.strip()[:300]}")
        return False
    print(f"  [ok] {pip_name} 安装完成")
    return True


def _declared_deps(manifest: Path | None = None) -> list[str]:
    """读取运行依赖清单；默认取 web/requirements.txt，可由调用方注入清单路径消除目录倒置。"""
    path = manifest or (Path(__file__).resolve().parent.parent / "web" / "requirements.txt")
    return [l.strip() for l in path.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.lstrip().startswith(("#", ";", "-"))]


def main():
    deps = _declared_deps()
    print("按 web/requirements.txt 安装运行依赖…")
    ok = True
    for dep in deps:
        name = dep.split(";")[0].strip()
        mod = name.replace("-", "_").split(">=")[0].split("==")[0].strip()
        ok &= ensure(mod, name)
    if not ok:
        raise SystemExit("依赖安装失败，请检查上方报错")
    print("\n依赖就绪。开壳取数链路：")
    print("  1) python scripts/shell.py \"<目标URL>\" --port <CDP端口>   # 开壳（保持运行）")
    print("  2) 各源 fetch.py 自动经 TAX_CDP_ENDPOINT 连接取数")


if __name__ == "__main__":
    main()
