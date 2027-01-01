#!/usr/bin/env python3
"""Web 应用数据访问桥接层（FastHTML 接入预留）。

后续 Web 应用（FastHTML）的数据访问唯一面：表示层/业务层只调本模块，不直接
subprocess、不直接碰各源 CLI。本模块以子进程方式调用各源 `fetch.py` 子命令，
读回其标准输出的 JSON（统一信封或各源摘要键）与退出码，映射为 Web 视图可消费的
结果对象。取数脚本本身零改动——本模块只依赖各源已具备的三要素：
  1. 子命令 CLI 可被 `python fetch.py <mode> <args>` 调用；
  2. 标准输出为单行 JSON（信封或摘要）；
  3. 退出码即取数状态码（见 scripts/core/_common.py）。

前置：浏览器壳已由 `scripts/shell.py` 开起并保持运行（CDP 端口默认 9333，可
`TAX_CDP_ENDPOINT` 覆盖）。`shell_unavailable`（退出码 10）映射为 Web 侧
「数据源未连接」提示。

本模块不改变取数脚本的通道规则、客观边界、频率纪律；Web 表单输入须透传为
对应 CLI 参数（见 SKILL.md 客观边界）。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 直接运行自检（python scripts/fetch/web_bridge.py）时由项目根解析 scripts. 包导入。
_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scripts.core._common import SOURCES as _SPEC_REGISTRY
from scripts.fetch import query_terms as QT

# 源目录名 -> fetch.py 所在目录（单一注册表派生，不另维护清单）
_SOURCES: dict[str, Path] = {
    name: spec.script_dir for name, spec in _SPEC_REGISTRY.items()
}
# chinatax 工具子域脚本（一子域一脚本，固定名）
_CHINATAX_Q: dict[str, str] = {
    "qrefund": "qrefund.py", "q12366": "q12366.py",
    "qinvoice": "qinvoice.py", "qetax": "qetax.py",
}


# chinatax「我要查」工具子域（工具名 -> wantcheck 服务键，单一映射表）
_CHINATAX_WANTCHECK = {
    "wc_tax_agent": "tax_agent", "wc_credit_a": "credit_a",
    "wc_major_violation": "major_violation", "wc_cit_filing": "cit_filing",
    "wc_exemption_codes": "exemption_codes",
}


@dataclass
class FetchResult:
    """Web 层消费的取数结果：退出码 + 解析后的 JSON（信封或摘要）+ 原始输出。"""
    source: str
    mode: str
    exit_code: int
    data: dict[str, Any] = field(default_factory=dict)
    raw_stdout: str = ""
    raw_stderr: str = ""

    @property
    def status(self) -> str:
        """统一信封的 status；非信封源（摘要键）无 status 时按退出码语义回退。"""
        s = self.data.get("status")
        if s:
            return s
        return "ok" if self.exit_code == 0 else "error"

    @property
    def ok(self) -> bool:
        return self.exit_code in (0,) and self.data.get("ok", self.status == "ok")

    @property
    def rows(self) -> list[dict[str, Any]]:
        value = self.data.get("rows")
        return value if isinstance(value, list) else []

    @property
    def diagnosis(self) -> str | None:
        return self.data.get("diagnosis")


def _run(argv: list[str], cwd: Path, timeout: int | None = None) -> tuple[int, str, str]:
    """子进程执行取数脚本；捕获 stdout/stderr 与退出码，超时映射为退出码 9。

    Windows 下用 CREATE_NO_WINDOW 抑制控制台窗口弹出，取数全程后台静默执行。
    """
    kw: dict[str, Any] = {}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            [sys.executable, *argv],
            cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, **kw,
        )
    except subprocess.TimeoutExpired:
        return 9, "", f"timeout after {timeout}s"
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _parse_json_line(stdout: str) -> dict[str, Any]:
    """从标准输出解析 JSON：优先整段，回退逐行取首条可解析对象。"""
    text = stdout.strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    return json.loads(line)
                except json.JSONDecodeError:
                    continue
    return {"_unparsed_stdout": text[:2000]}


def fetch(source: str, mode: str, *args: str, out: str | None = None,
          timeout: int = 120) -> FetchResult:
    """调用指定源 `fetch.py <mode> [args...]`，返回 FetchResult。

    `args` 为透传给 CLI 的位置/选项参数（已含 `--` 前缀的选项直接作为独立元素传）。
    `source` 为源目录名；chinatax 工具子域用 `qrefund`/`q12366`/`qinvoice`/`qetax` 或 `wc_*`。
    """
    wc_action = _CHINATAX_WANTCHECK.get(source)
    real_source = "chinatax" if wc_action or source in _CHINATAX_Q else source
    if wc_action:
        script = str(_SOURCES["chinatax"] / "fetch.py")
        tail = ["wantcheck", wc_action, *args]
    elif source in _CHINATAX_Q:
        script = str(_SOURCES["chinatax"] / _CHINATAX_Q[source])
        tail = [mode, *args]
    elif source in _SOURCES:
        script = str(_SOURCES[source] / "fetch.py")
        tail = [mode, *args]
    else:
        raise ValueError(f"未知源：{source}（可用：{sorted(set(_SOURCES) | set(_CHINATAX_Q) | set(_CHINATAX_WANTCHECK))}）")
    # --out 是各源顶层参数，必须位于子命令之前；子命令参数保持独立列表元素。
    argv = [script]
    if out:
        argv += ["--out", out]
    argv += tail
    cwd = Path(script).parent
    rc, outp, errp = _run(argv, cwd=cwd, timeout=timeout)
    data = {**_parse_json_line(outp), **(read_out_json(out) if out else {})}
    if mode == "search" and rc == 0 and not data.get("rows"):
        # 多词检索词整串确认空时逐词补查，仅保留共现行；网络/反爬错误不补查
        pos = next((i for i, a in enumerate(args) if not a.startswith("-")), None)
        if pos is not None:
            terms = QT.query_terms(args[pos])
            if len(terms) > 1 and data.get("status", "ok") in ("ok", "empty_confirmed", "empty_confirm"):
                parts = []
                for i, t in enumerate(terms):
                    if i:
                        time.sleep(QT.FALLBACK_PAUSE)  # 拆词补查请求翻倍，留间隔尊重上游频控
                    sub_out = make_temp_out()
                    sub = [script, "--out", sub_out, mode, t, *args[1:]]
                    try:
                        _rc, _out, _err = _run(sub, cwd=cwd, timeout=timeout)
                        if _rc == 0:
                            rows = read_out_json(sub_out).get("rows")
                            if isinstance(rows, list):
                                parts.append(rows)
                    finally:
                        try:
                            Path(sub_out).unlink(missing_ok=True)
                        except OSError:
                            pass
                merged = QT.fallback_rows(QT.dedup_rows([r for p in parts for r in p]), terms)
                if merged:
                    data = {**data, "rows": merged, "returned": len(merged), "status": "ok"}
                    if out:
                        try:
                            Path(out).write_text(json.dumps(data, ensure_ascii=False),
                                                 encoding="utf-8")
                        except OSError:
                            pass
    return FetchResult(real_source, mode, rc, data, outp, errp)


def cdp_handshake_ok(timeout: float = 3.0) -> tuple[bool, str]:
    """与取数同口径探测 CDP 握手：在子进程内调用 _engine._connect，不污染 Web 进程。

    HTTP `/json/version` 200 只说明壳进程活着；WebView2 可能出现 WS 已连接但
    浏览器级握手超时的情况，健康检查必须以 `_engine` 实际建连为准。
    """
    code = ("import scripts.fetch._engine as _engine; ok, msg = _engine.check_handshake("
            f"timeout={float(timeout)}); assert ok, msg")
    rc, outp, errp = _run(["-c", code], Path(__file__).resolve().parents[2],
                          timeout=int(timeout) + 5)
    if rc == 0:
        return True, ""
    tail = (errp or outp).strip().splitlines()
    return False, (f"rc={rc} " + (tail[-1] if tail else "无输出"))[:200]


def list_sources() -> list[str]:
    """Web 侧可枚举的取数源（主源 + chinatax 工具子域）。"""
    return sorted(set(_SOURCES) | set(_CHINATAX_Q) | set(_CHINATAX_WANTCHECK))


if __name__ == "__main__":
    # 自检：仅当壳已就绪时可用。用法：python web_bridge.py <源> <模式> [args...]
    # 示例：python web_bridge.py chinatax search 增值税 -n 5
    if len(sys.argv) < 3:
        print(f"usage: python web_bridge.py <source> <mode> [args...]\n"
              f"sources: {', '.join(list_sources())}")
        sys.exit(2)
    src, md, *rest = sys.argv[1:]
    res = fetch(src, md, *rest)
    print(f"exit={res.exit_code} status={res.status} rows={len(res.rows)} "
          f"diagnosis={res.diagnosis}")


def make_temp_out() -> str:
    """创建结果落盘临时文件路径，供调用方传入 fetch(out=...)。"""
    import tempfile
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    path = f.name
    f.close()
    return path


def read_out_json(path: str) -> dict:
    """读取落盘 JSON 信封；失败返回空字典，不吞编程错误。"""
    try:
        text = Path(path).read_text(encoding="utf-8").strip()
        if text:
            data = json.loads(text)
            if isinstance(data, dict):
                return data
    except (OSError, ValueError, TypeError):
        pass
    return {}
