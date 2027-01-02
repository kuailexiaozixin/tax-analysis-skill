#!/usr/bin/env python3
"""TDD 全覆盖补测批次六：CLI 入口与分发、信封/规则/契约分支、门禁错误分支、排序剩余分支。

全部离线、零网络；进程入口（if __name__ == "__main__"）通过真实文件名编译执行其守卫分支，
既验证入口已被挂接又不真的启动子进程/门禁。
"""
import ast
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.contracts import architecture_contracts as ac  # noqa: E402
from scripts.contracts import shell_contracts as sc  # noqa: E402
from scripts.contracts import test_contracts as tc  # noqa: E402
from scripts.contracts import web_contracts as wc  # noqa: E402
from scripts.core import envelope as env  # noqa: E402
from scripts.fetch import web_bridge as wb  # noqa: E402
from scripts.quality import browser as qb  # noqa: E402
from scripts.quality import rules as qrules  # noqa: E402
from scripts.quality import runner as qr  # noqa: E402
from scripts import shell as sh  # noqa: E402
from search_source.chinatax import fetch as cth  # noqa: E402
from search_source.flk import fetch as flk  # noqa: E402
from search_source.mof import fetch as mof  # noqa: E402
from search_source.shui5 import fetch as shui5  # noqa: E402


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------

def _write(root: Path, rel: str, text: str = "x = 1\n") -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def _call_cli(mod, argv):
    """以给定 argv 调用模块 main()，返回退出码（捕获 SystemExit）。"""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as exc:
            mod.main()
    return exc.value.code


def _guard(rel: str, **extra):
    """执行文件末尾 if __name__ == "__main__" 守卫分支（真实文件名编译，覆盖率可归属）。"""
    path = ROOT / rel
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    node = next(n for n in tree.body
                if isinstance(n, ast.If) and "__name__" in ast.unparse(n.test))
    code = compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec")
    ns = {"__name__": "__main__", "main": lambda: None}
    ns.update(extra)
    try:
        exec(code, ns)
    except SystemExit as exc:
        return exc.code
    return None


def _exec_nodes(rel: str, lineno_range, ns: dict):
    """只执行指定文件某段顶层节点（用真实文件名编译，避免执行整模块副作用）。"""
    path = ROOT / rel
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    nodes = [n for n in tree.body if lineno_range[0] <= n.lineno <= lineno_range[1]]
    code = compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec")
    exec(code, ns)
    return ns


# ============================================================================
# scripts/core/envelope.py
# ============================================================================

def test_envelope_setup_stdio_and_finalize_status_branches(monkeypatch, capsys):
    class BadStream:
        def reconfigure(self, **kw):
            raise ValueError("no reconfigure")

    monkeypatch.setattr(env.sys, "stdout", BadStream())
    monkeypatch.setattr(env.sys, "stderr", BadStream())
    env.setup_stdio()  # 异常分支 pass

    monkeypatch.undo()  # 还原 stdout/stderr 以继续用 capsys

    # status=ok 且 search 空结果、未确认空 → upstream_bug + 告警
    code = env.finalize({"rows": [], "status": "ok"}, "testsrc", "search")
    assert code == 3
    printed = json.loads(capsys.readouterr().out)
    assert printed["status"] == "upstream_bug" and printed["warnings"] == 1

    # confirmed_empty=True → empty_confirmed（退出码 0）
    code2 = env.finalize({"rows": [], "status": "ok", "confirmed_empty": True}, "testsrc", "search")
    assert code2 == 0
    assert json.loads(capsys.readouterr().out)["status"] == "empty_confirmed"

    # empty_confirmed 但有行 → 纠正为 ok
    code3 = env.finalize({"rows": [{"a": 1}], "status": "empty_confirmed"}, "testsrc", "list")
    assert code3 == 0
    assert json.loads(capsys.readouterr().out)["status"] == "ok"


def test_envelope_runtime_errors_import_fallback():
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "playwright" or name.startswith("playwright."):
            raise ImportError("blocked playwright")
        return real_import(name, *a, **k)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(env, "_RUNTIME_ERRORS", None)
        mp.setattr(builtins, "__import__", fake_import)
        errs = env.runtime_errors()
    assert env.FetchError in errs and RuntimeError in errs


# ============================================================================
# scripts/quality/rules.py
# ============================================================================

def test_rules_extract_json_and_browser_result_branches():
    # 无 Result 标记 / Error 标记
    assert qrules._extract_json("nothing here") == ""
    assert qrules._extract_json("### Error\nboom") == ""
    # 双层编码：有效 JSON 字符串
    out = '### Result\n"{\\"ok\\": true}"\n### End'
    assert qrules._extract_json(out) == '{"ok": true}'
    # 双层编码但非法 JSON → ""
    assert qrules._extract_json('### Result\n"a"b"\n### End') == ""
    # 非双层直出
    assert qrules._extract_json('### Result\n{"a":1}\n### End') == '{"a":1}'

    good_checks = list(range(20))
    base = {"bodyLen": 100, "checks": good_checks, "consoleErrors": [], "localBad": []}
    assert qrules._browser_result_ok(json.dumps([1, 2])) is False  # 非 dict
    assert qrules._browser_result_ok(json.dumps({**base, "bodyLen": 5})) is False
    assert qrules._browser_result_ok(json.dumps({**base, "clipboard_match": False})) is False
    assert qrules._browser_result_ok(json.dumps({**base, "checkCount": "abc"})) is False
    assert qrules._browser_result_ok("not-json") is False
    assert qrules._browser_result_ok(json.dumps(base)) is True

    # 原文正文错误态返回空串
    assert qrules._original_body_text('<div class="orig-body">未能读取原文正文</div>') == ""
    assert qrules._original_body_text('<div class="orig-body"><p>第一条 正文</p></div>') == "第一条正文"


# ============================================================================
# scripts/contracts/test_contracts.py
# ============================================================================

def test_test_contracts_violations(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_dummy.py").write_text("def test_x():\n    pass\n", encoding="utf-8")
    bad = tc.check_test_suite_has_mutations(tmp_path)
    assert any("变异自检仅 0 条" in b for b in bad)
    assert any("缺少关键测试文件 test_web_bootstrap.py" in b for b in bad)

    assert tc.check_run_all_covers_all_contracts(tmp_path) == ["缺少 scripts/contract_checks.py，无法核对契约注册"]
    _write(tmp_path, "scripts/contract_checks.py", "def other():\n    return {}\n")
    assert tc.check_run_all_covers_all_contracts(tmp_path) == ["scripts/contract_checks.py 缺少 run_all"]


# ============================================================================
# scripts/contracts/web_contracts.py
# ============================================================================

def test_web_contracts_violation_branches(tmp_path):
    assert wc.check_key_fname("x = 1") == ["web/app.py 未通过 key_fname 固定会话密钥落点"]
    assert wc.check_key_fname("key_fname = 'web/.sesskey'") == []

    web = tmp_path / "web"
    web.mkdir()
    assert "pyproject.toml" in wc.check_dependencies_consistent(web)[0]
    assert "requirements-dev.txt 缺失" in wc.check_dev_dependencies_closed(web)[0]

    (web / "requirements.txt").write_text("flask\n", encoding="utf-8")
    (web / "requirements-dev.txt").write_text("-r requirements.txt\n", encoding="utf-8")
    bad = wc.check_dev_dependencies_closed(web)
    assert any("未声明 pytest" in b for b in bad)

    (web / "requirements-dev.txt").write_text("pytest>=8\n", encoding="utf-8")
    bad = wc.check_dev_dependencies_closed(web)
    assert any("未复用 -r requirements.txt" in b for b in bad)

    (web / "requirements-dev.txt").write_text("-r requirements.txt\npytest>=8\n", encoding="utf-8")
    (web / "requirements.txt").write_text("flask\npytest>=8\n", encoding="utf-8")
    bad = wc.check_dev_dependencies_closed(web)
    assert any("pytest 不应进入" in b for b in bad)

    # 端口硬编码：仅 main.py 存在，其余文件缺失走 continue
    (web / "main.py").write_text("PORT = 9333\n", encoding="utf-8")
    bad = wc.check_web_ports_from_config(web)
    assert len(bad) == 1 and "main.py" in bad[0] and "硬编码端口" in bad[0]

    # 启动.bat 非 GBK
    bad = wc.check_launch_bat(b"\xff\xfe")
    assert any("非 GBK" in b for b in bad)

    # 依赖清单一致时返回空
    (web / "pyproject.toml").write_text('[project]\ndependencies = ["flask"]\n', encoding="utf-8")
    (web / "requirements.txt").write_text("flask\n", encoding="utf-8")
    assert wc.check_dependencies_consistent(web) == []


# ============================================================================
# scripts/contracts/shell_contracts.py
# ============================================================================

def test_shell_contracts_violation_branches():
    bad = sc.check_shell_red_lines("import shutil\nshutil.rmtree(p)\n--no-sandbox\nprivate_mode = False\n")
    assert any("不得自行批量删除" in b for b in bad)

    bad = sc.check_engine_worker_cleanup("page.close()\nw.close()\n")
    assert any("close_worker" in b for b in bad)
    assert any("atexit" in b for b in bad)
    assert any("关闭了共享 worker 页" in b for b in bad)

    bad = sc.check_pytest_isolation("cmd = ['pytest', '--basetemp=x']\n", "basetemp = '.pytest_tmp'\n")
    assert any("未禁用 pytest 缓存" in b for b in bad)

    bad = sc.check_gate_browser_result_gate("def other():\n    pass\n")
    assert any("_browser_result_ok 纯函数" in b for b in bad)


# ============================================================================
# scripts/contracts/architecture_contracts.py
# ============================================================================

def test_architecture_contracts_syntax_and_flat_imports(tmp_path):
    _write(tmp_path, "scripts/bad.py", "def broken(:\n")
    _write(tmp_path, "scripts/ok.py", "x = 1\n")
    trees = ac._trees(tmp_path, ("scripts",))
    assert [p.name for p, _ in trees] == ["ok.py"]

    _write(tmp_path, "scripts/imp.py",
           "import envelope as e\n"
           "import scripts.envelope\n"
           "from scripts.envelope import y\n"
           "from scripts import envelope\n")
    bad = ac.check_no_flat_base_imports(tmp_path)
    msgs = "\n".join(bad)
    assert "漏写子包导入 scripts.envelope" in msgs
    assert any(":2 " in b for b in bad) and any(":3 " in b for b in bad) and any(":4 " in b for b in bad)
    assert any("平铺导入底座模块 envelope" in b for b in bad)


def test_architecture_contracts_path_injection_variants(tmp_path):
    _write(tmp_path, "scripts/p1.py", "import sys\nsys.path.insert(0, 'scripts')\n")
    _write(tmp_path, "scripts/p2.py", "import sys\nsys.path.insert(0, 123)\n")
    _write(tmp_path, "scripts/p3.py",
           "import sys\nROOT = 1\nsys.path.insert(0, ROOT / ('x' / 'scripts'))\n")
    bad = ac.check_no_scripts_dir_path_injection(tmp_path)
    assert any("p1.py" in b for b in bad)
    assert not any("p2.py" in b for b in bad)
    assert any("p3.py" in b for b in bad)


def test_architecture_contracts_sources_and_common_split(tmp_path):
    root = tmp_path / "sources"
    bad = ac.check_sources_single_authority(root)
    assert any("缺失" in b for b in bad)
    _write(root, "web/config/catalog.py", "SOURCE_LABELS = {'a': 'b'}\n")
    _write(root, "scripts/aggregate/aggregator.py", 'X = "local_tax"\n')
    bad = ac.check_sources_single_authority(root)
    assert any("仍为字面清单" in b for b in bad)
    assert any("仍硬编码备用源名" in b for b in bad)

    root2 = tmp_path / "core"
    _write(root2, "scripts/core/envelope.py", "x = 1\n")  # 缺 __all__
    _write(root2, "scripts/core/_common.py", "def legacy():\n    pass\n")
    bad = ac.check_common_base_split(root2)
    assert any("scripts/core/normalize.py 缺失" in b for b in bad)
    assert any("scripts/core/envelope.py 缺少 __all__" in b for b in bad)
    assert any("_common.py:1 仍含实现 legacy" in b for b in bad)


def test_architecture_contracts_dynamic_call_guard(tmp_path):
    root = tmp_path / "dyn1"
    root.mkdir()
    assert ac.check_dynamic_call_guard(root) == ["scripts/fetch/web_bridge.py 或 scripts/fetch/_engine.py 缺失"]

    root2 = tmp_path / "dyn2"
    _write(root2, "scripts/fetch/web_bridge.py", "x = 1\n")
    _write(root2, "scripts/fetch/_engine.py", "def check_handshake():\n    pass\n")
    bad = ac.check_dynamic_call_guard(root2)
    assert any("缺少子进程 -c 动态调用入口" in b for b in bad)

    root3 = tmp_path / "dyn3"
    _write(root3, "scripts/fetch/web_bridge.py", 'code = \'python -c "x" check_handshake\'\n')
    _write(root3, "scripts/fetch/_engine.py", "y = 1\n")
    bad = ac.check_dynamic_call_guard(root3)
    assert any("缺少 check_handshake 活跃入口" in b for b in bad)


# ============================================================================
# search_source/flk/fetch.py：CLI 全模式 + 裸 bbbs
# ============================================================================

def test_flk_extract_bbbs_hex_and_cli(monkeypatch, capsys, tmp_path):
    raw = "ff80" + "a1b2c3d4e5f60718"
    assert flk._extract_bbbs(raw) == raw

    seen = {}

    def fake_search(kw, exact, page, size, **kw2):
        seen["search"] = (kw, exact, page, size, kw2)
        return {"status": "ok", "rows": [{"title": "t", "url": "u"}], "mode": "search",
                "warnings": [], "errors": []}

    monkeypatch.setattr(flk, "_search_driver", fake_search)
    out = tmp_path / "s.json"
    code = _call_cli(flk, ["fetch.py", "--out", str(out), "search", "增值税",
                           "--pages", "2", "--status", "现行有效", "--sort", "relevance"])
    assert code == 0
    assert seen["search"][0] == "增值税" and seen["search"][4]["pages"] == 2
    assert seen["search"][4]["status"] == "现行有效"
    assert json.loads(out.read_text(encoding="utf-8"))["source"] == "flk"
    capsys.readouterr()

    # download
    monkeypatch.setattr(flk, "_download_driver", lambda target, fmt, output: {
        "status": "ok", "rows": [], "mode": "download", "warnings": [], "errors": []})
    code = _call_cli(flk, ["fetch.py", "download", raw, "--format", "pdf"])
    assert code == 0
    capsys.readouterr()

    # read + preview
    body = "第一条 增值税应税行为\n第二条 税率"
    monkeypatch.setattr(flk, "_read_driver", lambda url, max_len, bbbs="": {
        "status": "ok", "rows": [], "mode": "read", "body": body, "warnings": [], "errors": []})
    out2 = tmp_path / "r.json"
    code = _call_cli(flk, ["fetch.py", "--out", str(out2), "read", "https://x/detail", "--preview"])
    assert code == 0
    data = json.loads(out2.read_text(encoding="utf-8"))
    assert data["preview"]["article_count"] == 2 and data["preview"]["numbering_pattern"] == "chinese"
    capsys.readouterr()

    # open
    monkeypatch.setattr(flk, "eng", NS(open_page=lambda session, url: {"title": "页面", "links": []}))
    out3 = tmp_path / "o.json"
    code = _call_cli(flk, ["fetch.py", "--out", str(out3), "open", "https://x/page"])
    assert code == 0
    assert json.loads(out3.read_text(encoding="utf-8"))["mode"] == "open"
    capsys.readouterr()


# ============================================================================
# search_source/mof/fetch.py：goto 等待与超时、栏目页检索、CLI 全模式与异常
# ============================================================================

class _FakeEng:
    def __init__(self, nav=None, ev=None, shell_exc=None):
        self.log = []
        self._nav = list(nav or [200])
        self._ev = ev
        self.ShellNotReady = shell_exc or RuntimeError

    def navigate(self, url, wait_ms=0, wait_until="commit"):
        self.log.append(("nav", url, wait_ms))
        return self._nav.pop(0) if len(self._nav) > 1 else self._nav[0]

    def wait(self, ms):
        self.log.append(("wait", ms))

    def evaluate(self, js, arg=None):
        self.log.append(("eval", js[:24], arg))
        return self._ev(js, arg) if self._ev else {}


def test_mof_goto_failed_wait_and_dedupe_break(monkeypatch):
    eng = _FakeEng(nav=[0, 0, 0])
    monkeypatch.setattr(mof, "eng", eng)
    ok, err = mof._goto_page("https://x", wait_ms=100)
    assert ok is False and err == "none"
    assert ("wait", 100) in eng.log

    from scripts.fetch import fast_http as fh
    monkeypatch.setattr(fh, "_mof", lambda kw, filters=None: (
        [{"title": "增值税一", "url": "https://szs.mof.gov.cn/t20240101_1.htm",
          "department": "税政司"}], "mof"))
    d = mof._search_driver("search", "增值税", 1, {"税政司": "231440"}, "税政司", 1, 3)
    assert d["status"] == "ok" and d["returned"] == 1


def test_mof_cli_all_modes_and_errors(monkeypatch, capsys, tmp_path):
    from scripts.core._common import FetchError

    calls = {}

    def fake_search(mode, kw, n, chans, label, page, pages):
        calls["search"] = (mode, kw, n, chans, label, page, pages)
        return {"status": "ok", "rows": [{"title": "t", "url": "u"}], "mode": mode,
                "warnings": [], "errors": []}

    monkeypatch.setattr(mof, "_search_driver", fake_search)
    out = tmp_path / "s.json"
    code = _call_cli(mof, ["fetch.py", "--out", str(out), "search", "增值税", "--channel", "szs"])
    assert code == 0
    assert calls["search"] == ("search", "增值税", 0, {"税政司": "231440"}, "税政司", 1, 3)
    assert json.loads(out.read_text(encoding="utf-8"))["source"] == "mof"
    capsys.readouterr()

    code = _call_cli(mof, ["fetch.py", "doc", "增值税法"])
    assert code == 0
    assert calls["search"][0] == "doc" and calls["search"][2] == 40 and calls["search"][3] == mof.CHANNELS
    capsys.readouterr()

    monkeypatch.setattr(mof, "_list_driver", lambda url: {
        "status": "ok", "rows": [{"title": "a"}], "mode": "list", "warnings": [], "errors": []})
    code = _call_cli(mof, ["fetch.py", "list", "https://szs.mof.gov.cn/col"])
    assert code == 0
    capsys.readouterr()

    seen_read = {}

    def fake_read(url, max_len):
        seen_read["args"] = (url, max_len)
        return {"status": "ok", "rows": [], "mode": "read", "title": "t", "warnings": [], "errors": []}

    monkeypatch.setattr(mof, "_read_driver", fake_read)
    code = _call_cli(mof, ["fetch.py", "read", "https://szs.mof.gov.cn/a.htm", "--max-len", "500"])
    assert code == 0 and seen_read["args"] == ("https://szs.mof.gov.cn/a.htm", 1000)
    capsys.readouterr()

    # 未知司局 → argparse error（退出码 2）
    code = _call_cli(mof, ["fetch.py", "search", "增值税", "--channel", "bogus"])
    assert code == 2
    assert "未知司局" in capsys.readouterr().err

    # FetchError → fail
    monkeypatch.setattr(mof, "_list_driver", lambda url: (_ for _ in ()).throw(
        FetchError("network_error", "上游失败", None)))
    code = _call_cli(mof, ["fetch.py", "list", "https://x"])
    assert code == 8
    capsys.readouterr()

    # ShellNotReady → shell_unavailable
    class ShellErr(RuntimeError):
        pass

    monkeypatch.setattr(mof, "eng", NS(ShellNotReady=ShellErr))
    monkeypatch.setattr(mof, "_read_driver", lambda url, max_len: (_ for _ in ()).throw(ShellErr("no shell")))
    code = _call_cli(mof, ["fetch.py", "read", "https://x"])
    assert code == 10
    capsys.readouterr()


# ============================================================================
# search_source/shui5/fetch.py：节奏闸异常、WAF 冷却、CLI 全模式
# ============================================================================

def test_shui5_pace_gate_exception_and_waf_paths(monkeypatch, tmp_path):
    from scripts.core._common import FetchError

    blocker = tmp_path / "blocker"
    blocker.write_text("i am a file", encoding="utf-8")
    monkeypatch.setattr(shui5, "PACE_FILE", blocker / "pace.json")
    shui5._pace_gate()  # mkdir 失败 → 静默 pass

    waits = []

    class WafEng:
        ShellNotReady = RuntimeError

        def __init__(self, seq):
            self.seq = list(seq)

        def navigate(self, url, wait_ms=0, wait_until="commit"):
            return 200

        def wait(self, ms):
            waits.append(ms)

        def evaluate(self, fn, cfg=None):
            return self.seq.pop(0)

    monkeypatch.setattr(shui5, "_pace_gate", lambda: None)
    monkeypatch.setattr(shui5, "eng", WafEng([{"_cool": "waf"}, {"_cool": "waf"}]))
    d = shui5._fetch("js", {})
    assert d["status"] == "blocked_antibot" and "阿里云 WAF" in d["diagnosis"]
    assert d["warnings"][0]["code"] == "waf_cooled"
    assert "_cool" not in d
    assert waits == [shui5.WAF_COOLDOWN_MS]

    # 限流页文案分支
    waits.clear()
    monkeypatch.setattr(shui5, "eng", WafEng([{"_cool": "rate"}, {"_cool": "rate"}]))
    d2 = shui5._fetch("js", {})
    assert "站点搜索间隔限流页" in d2["diagnosis"]

    # 首次命中冷却，重试后正常
    monkeypatch.setattr(shui5, "eng", WafEng([{"_cool": "waf"}, {"rows": [1]}]))
    d3 = shui5._fetch("js", {})
    assert d3 == {"rows": [1]}

    # 壳未就绪
    class NoShell:
        ShellNotReady = RuntimeError

        def navigate(self, *a, **kw):
            raise NoShell.ShellNotReady("no shell")

    monkeypatch.setattr(shui5, "eng", NoShell())
    with pytest.raises(FetchError) as exc:
        shui5._fetch("js", {})
    assert exc.value.status == "shell_unavailable"


def test_shui5_cli_all_modes(monkeypatch, capsys, tmp_path):
    from scripts.core._common import FetchError

    seen = {}

    def fake_fetch(fn_js, cfg, wait_ms=1000, nav_wait="commit"):
        seen["fn"] = fn_js
        seen["nav_wait"] = nav_wait
        seen["cfg"] = cfg
        return {"status": "ok", "rows": [{"title": "增值税政策", "url": "u", "date": "2024-01-01"}],
                "warnings": [], "errors": []}

    monkeypatch.setattr(shui5, "_fetch", fake_fetch)
    out = tmp_path / "s.json"
    code = _call_cli(shui5, ["fetch.py", "--out", str(out), "search", "增值税", "--sort", "relevance"])
    assert code == 0
    assert seen["fn"] is shui5._INP_SEARCH and seen["cfg"]["sort"] == "relevance"
    assert json.loads(out.read_text(encoding="utf-8"))["source"] == "shui5"
    capsys.readouterr()

    code = _call_cli(shui5, ["fetch.py", "doc", "国家税务总局公告2024年第1号"])
    assert code == 0 and seen["fn"] is shui5._INP_DOC and seen["cfg"]["bodyN"] == 5
    capsys.readouterr()

    code = _call_cli(shui5, ["fetch.py", "list", "https://www.shui5.cn/col", "--pages", "2"])
    assert code == 0 and seen["fn"] is shui5._INP_LIST and seen["cfg"]["pages"] == 2
    capsys.readouterr()

    code = _call_cli(shui5, ["fetch.py", "read", "https://www.shui5.cn/article/x/1.html"])
    assert code == 0 and seen["fn"] is shui5._INP_READ and seen["nav_wait"] == "domcontentloaded"
    capsys.readouterr()

    monkeypatch.setattr(shui5, "_fetch", lambda *a, **kw: (_ for _ in ()).throw(
        FetchError("network_error", "down", None)))
    code = _call_cli(shui5, ["fetch.py", "search", "增值税"])
    assert code == 8
    capsys.readouterr()


# ============================================================================
# search_source/chinatax/fetch.py：_fetch/_read_driver/CLI 全模式
# ============================================================================

def test_chinatax_fetch_read_driver_paths(monkeypatch):
    from scripts.core._common import FetchError

    class ShellErr(RuntimeError):
        pass

    monkeypatch.setattr(cth, "eng", NS(
        ShellNotReady=ShellErr,
        navigate=lambda *a, **k: (_ for _ in ()).throw(ShellErr("no shell")),
        evaluate=lambda *a, **k: None))
    with pytest.raises(FetchError) as exc:
        cth._fetch("js", {})
    assert exc.value.status == "shell_unavailable"

    class ReadEng:
        def __init__(self, statuses, result):
            self.statuses = list(statuses)
            self.result = result
            self.calls = []

        def navigate(self, url, wait_ms=0):
            self.calls.append(("nav", wait_ms))
            return self.statuses.pop(0)

        def wait(self, ms):
            self.calls.append(("wait", ms))

        def evaluate(self, js, arg=None):
            self.calls.append(("eval", arg))
            return self.result

    ok_eng = ReadEng([200], {"full_length": 300, "doc_title": "标题", "body": "正" * 300,
                             "tableCount": 2, "tables": ["t"]})
    monkeypatch.setattr(cth, "eng", ok_eng)
    d = cth._read_driver("https://x/a.html", 8000)
    assert d["status"] == "ok" and d["content_level"] == "full_text"
    assert d["returned"] == 1 and d["body_length"] == 300 and d["tables"] == ["t"]
    assert ("wait", 400) in ok_eng.calls

    retry_eng = ReadEng([502, 200], {"full_length": 50, "doc_title": "t", "body": "短正文" * 10,
                                     "tableCount": 0, "tables": []})
    monkeypatch.setattr(cth, "eng", retry_eng)
    d2 = cth._read_driver("https://x/a.html", 8000)
    assert d2["status"] == "ok" and d2["content_level"] == "abstract_only"
    assert ("wait", 1000) in retry_eng.calls

    fail_eng = ReadEng([0, 0], {})
    monkeypatch.setattr(cth, "eng", fail_eng)
    d3 = cth._read_driver("https://x/a.html", 8000)
    assert d3["status"] == "network_error" and d3["errors"][0]["message"] == "no response"

    zero_eng = ReadEng([200], {"full_length": 0, "doc_title": "", "body": "",
                               "tableCount": 0, "tables": []})
    monkeypatch.setattr(cth, "eng", zero_eng)
    d4 = cth._read_driver("https://x/a.html", 8000)
    assert d4["status"] == "parse_error" and d4["content_level"] == "empty"


def test_chinatax_cli_all_modes(monkeypatch, capsys, tmp_path):
    from scripts.core._common import FetchError

    state = {"fail": False}

    def fake_fetch(fn_js, cfg, entry=None, wait_ms=None, nav_wait=None):
        if fn_js is cth._INP_SEARCH:
            if state["fail"]:
                return {"status": "network_error", "rows": [], "warnings": [],
                        "errors": [{"code": "http_error", "retryable": True, "message": "502"}]}
            return {"status": "ok", "rows": [{"title": "t", "url": "u"}], "warnings": [], "errors": []}
        if fn_js is cth._INP_FALLBACK:
            if state.get("fb_boom"):
                return {"status": "network_error", "rows": []}
            return {"status": "ok", "rows": [{"uid": "u1", "title": "兜底", "url": "https://x/1"}],
                    "total": 1, "returned": 1, "warnings": [], "errors": []}
        return {"status": "ok", "rows": [{"title": "t", "url": "u"}], "warnings": [], "errors": []}

    monkeypatch.setattr(cth, "_fetch", fake_fetch)
    out = tmp_path / "s.json"
    code = _call_cli(cth, ["fetch.py", "--out", str(out), "search", "增值税", "--pages", "2",
                           "--sort", "relevance", "--label", "法律"])
    assert code == 0
    assert json.loads(out.read_text(encoding="utf-8"))["source"] == "chinatax"
    capsys.readouterr()

    # 主检索可重试失败 → 栏目清单兜底合并
    state["fail"] = True
    out_fb = tmp_path / "fb.json"
    code = _call_cli(cth, ["fetch.py", "--out", str(out_fb), "search", "增值税"])
    assert code == 0
    fb_data = json.loads(out_fb.read_text(encoding="utf-8"))
    assert fb_data["status"] == "ok" and fb_data["provenance"]["fallback"] is True
    assert any(w["code"] == "fallback_used" for w in fb_data["warnings"])
    capsys.readouterr()

    # 兜底结果也不可用 → 保留主结果（network_error 退出码 8）
    state["fb_boom"] = True
    code = _call_cli(cth, ["fetch.py", "search", "增值税"])
    assert code == 8
    capsys.readouterr()
    state["fail"] = False
    state["fb_boom"] = False

    for argv in (
        ["fetch.py", "doc", "国税发〔2020〕1号"],
        ["fetch.py", "list", "abc123", "--size", "500"],
        ["fetch.py", "assoc", "12345678"],
    ):
        code = _call_cli(cth, argv)
        assert code == 0, argv
        capsys.readouterr()

    monkeypatch.setattr(cth, "_read_driver", lambda url, max_len: {
        "status": "ok", "rows": [], "mode": "read", "title": "t", "warnings": [], "errors": []})
    code = _call_cli(cth, ["fetch.py", "read", "https://x/a.html"])
    assert code == 0
    capsys.readouterr()

    # preference / treaty / risk / incentive 分发（用假模块截断真实网络）
    monkeypatch.setitem(sys.modules, "preference", NS(
        fetch_preference=lambda **kw: {"status": "ok", "rows": [], "warnings": [], "errors": []}))
    code = _call_cli(cth, ["fetch.py", "preference", "增值税", "--code", "010101", "--status", "有效"])
    assert code == 0
    capsys.readouterr()

    monkeypatch.setattr(cth, "fetch_treaty", lambda **kw: {
        "status": "ok", "rows": [], "warnings": [], "errors": []})
    code = _call_cli(cth, ["fetch.py", "treaty", "index"])
    assert code == 0
    capsys.readouterr()

    monkeypatch.setitem(sys.modules, "risk", NS(
        fetch_risk=lambda **kw: {"status": "ok", "rows": [], "warnings": [], "errors": []}))
    code = _call_cli(cth, ["fetch.py", "risk", "portals", "--layer", "case_watch"])
    assert code == 0
    capsys.readouterr()

    monkeypatch.setitem(sys.modules, "incentive", NS(
        fetch_incentive=lambda **kw: {"status": "ok", "rows": [], "warnings": [], "errors": []}))
    code = _call_cli(cth, ["fetch.py", "incentive", "qa"])
    assert code == 0
    capsys.readouterr()

    # FetchError 出口
    monkeypatch.setattr(cth, "_fetch", lambda *a, **kw: (_ for _ in ()).throw(
        FetchError("shell_unavailable", "no shell", None)))
    code = _call_cli(cth, ["fetch.py", "list", "abc123"])
    assert code == 10
    capsys.readouterr()


# ============================================================================
# scripts/shell.py：复用探测环境还原、precreate_window、入口守卫
# ============================================================================

def test_shell_reusable_env_restore_and_precreate(monkeypatch, tmp_path):
    seen = {}

    def fake_ok(timeout=3.0):
        seen["ep"] = os.environ.get("TAX_CDP_ENDPOINT")
        return True, ""

    monkeypatch.setattr(wb, "cdp_handshake_ok", fake_ok)
    monkeypatch.delenv("TAX_CDP_ENDPOINT", raising=False)
    assert sh._reusable_shell(9555) == (True, "")
    assert seen["ep"] == "http://127.0.0.1:9555"
    assert "TAX_CDP_ENDPOINT" not in os.environ

    monkeypatch.setenv("TAX_CDP_ENDPOINT", "http://old")
    assert sh._reusable_shell(9556) == (True, "")
    assert os.environ["TAX_CDP_ENDPOINT"] == "http://old"

    fake_webview = NS(settings={}, create_window=lambda *a, **k: "win", start=lambda **k: None)
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    monkeypatch.setattr(sh, "_reusable_shell", lambda port: (True, ""))
    created = []
    api = NS(precreate_window=lambda: created.append(1))
    monkeypatch.setattr(sys, "argv", ["shell.py", "https://x", "--visible"])
    assert sh.main(api=api) == 0
    assert created == [1] and fake_webview.settings["REMOTE_DEBUGGING_PORT"] == 9333

    # 入口守卫：真实执行尾部节点，root 不在 sys.path 时补入并退出 main 返回码
    saved = list(sys.path)
    try:
        sys.path[:] = [p for p in sys.path if Path(p).resolve() != ROOT.resolve()]
        code = _guard("scripts/shell.py", sys=sys, Path=Path,
                      __file__=str(ROOT / "scripts" / "shell.py"), main=lambda: 5)
        assert code == 5
        assert str(ROOT) in sys.path
    finally:
        sys.path[:] = saved


# ============================================================================
# scripts/fetch/web_bridge.py：结果对象、解析容错、未知源、子域分发、自检
# ============================================================================

def test_web_bridge_properties_parse_and_dispatch(monkeypatch):
    r_ok = wb.FetchResult("s", "search", 0)
    assert r_ok.status == "ok" and r_ok.ok is True and r_ok.rows == []
    r_err = wb.FetchResult("s", "search", 3)
    assert r_err.status == "error" and r_err.ok is False

    assert wb._parse_json_line("") == {}
    assert wb._parse_json_line("preamble\n{not json}\n{\"ok\": 1}\n") == {"ok": 1}
    unparsed = wb._parse_json_line("nothing\nhere")
    assert unparsed == {"_unparsed_stdout": "nothing\nhere"}

    calls = []

    def fake_run(argv, cwd, timeout=None):
        calls.append(argv)
        return 0, "{}", ""

    monkeypatch.setattr(wb, "_run", fake_run)
    sub = wb.fetch("qrefund", "search", "留抵退税")
    assert sub.source == "chinatax" and sub.exit_code == 0
    assert calls[-1][0].endswith("qrefund.py") and calls[-1][1:] == ["search", "留抵退税"]

    with pytest.raises(ValueError, match="未知源"):
        wb.fetch("nope", "search", "x")

    srcs = wb.list_sources()
    assert "chinatax" in srcs and "flk" in srcs and "qetax" in srcs

    # 自检 __main__ 分支：<3 参数打印用法并以 2 退出
    def _exit(code):
        raise SystemExit(code)

    code = _guard("scripts/fetch/web_bridge.py",
                  sys=NS(argv=["web_bridge.py"], exit=_exit),
                  list_sources=wb.list_sources, print=lambda *a, **k: None)
    assert code == 2

    # 自检正常路径：调用 fetch 并打印摘要
    printed = []
    res = NS(exit_code=0, status="ok", rows=[1, 2], diagnosis=None)
    py_argv = ["web_bridge.py", "chinatax", "search", "增值税"]
    code2 = _guard("scripts/fetch/web_bridge.py",
                   sys=NS(argv=py_argv, exit=_exit),
                   fetch=lambda src, md, *rest: res, print=printed.append)
    assert code2 is None and printed and "rows=2" in printed[-1]


def test_web_bridge_path_bootstrap_runs_insert():
    ns = {"Path": Path, "__file__": str(ROOT / "scripts" / "fetch" / "web_bridge.py"),
          "sys": NS(path=[])}
    _exec_nodes("scripts/fetch/web_bridge.py", (31, 33), ns)
    assert ns["sys"].path == [str(ROOT)]


# ============================================================================
# scripts/quality/runner.py：真实链路错误分支 + 自举 + 关窗回收
# ============================================================================

class _Resp:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.payload


def test_runner_live_error_branches(monkeypatch, capsys):
    home = ('<div class="app" data-page="home">税法依据实时检索'
            '<a data-tool-link="12366" target="_blank">x</a></div>')
    agg_html = '<div class="result-card"></div>检索结果<a data-original="/original?id=1">原文</a>'

    # 92：首页握手异常
    monkeypatch.setattr(qr, "_get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    assert qr.layer_live() is False
    capsys.readouterr()

    # 102：聚合检索异常
    monkeypatch.setattr(qr, "_get", lambda path, timeout=0: home)
    monkeypatch.setattr(qr, "_post", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("agg")))
    assert qr.layer_live() is False
    capsys.readouterr()

    # 104：聚合结果无原文入口
    monkeypatch.setattr(qr, "_post", lambda *a, **k: '<div class="result-card">检索结果</div>')
    assert qr.layer_live() is False
    capsys.readouterr()

    # 112：详情含「未能读取原文正文」+ 112 后的单源异常路径
    detail_dirty = ('<div class="orig-body">正文内容正文内容正文内容正文内容</div>'
                    '<div>未能读取原文正文</div>')
    seq = {"post": 0}

    def get_dirty(path, timeout=0):
        return home if path == "/" else detail_dirty

    def post_seq(path, data, timeout=0):
        seq["post"] += 1
        if seq["post"] == 1:
            return agg_html
        raise RuntimeError("later fail")

    monkeypatch.setattr(qr, "_get", get_dirty)
    monkeypatch.setattr(qr, "_post", post_seq)
    assert qr.layer_live() is False
    assert any("[FAIL] L2.3 真实详情正文" in line for line in capsys.readouterr().out.splitlines())

    # 118：详情读取异常
    seq2 = {"post": 0}

    def get_detail_boom(path, timeout=0):
        if path == "/":
            return home
        raise OSError("detail down")

    def post_seq2(path, data, timeout=0):
        seq2["post"] += 1
        return agg_html if seq2["post"] == 1 else '<div class="tool-result">ok</div>'

    monkeypatch.setattr(qr, "_get", get_detail_boom)
    monkeypatch.setattr(qr, "_post", post_seq2)
    assert qr.layer_live() is False
    capsys.readouterr()


def test_runner_ensure_runtime_branches(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(qr, "ROOT", tmp_path)  # venv python 缺失 → sys.executable
    calls = {"n": 0}

    def fake_urlopen(url, timeout=0):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("down")
        return _Resp(b'<div data-page="home"></div>')

    monkeypatch.setattr(qr.urllib.request, "urlopen", fake_urlopen)
    assert qr.ensure_runtime(timeout=1) is True
    assert calls["n"] == 2
    capsys.readouterr()

    # 完整自举路径：首查失败、二次查失败 → 拉起进程 → 轮询超时
    calls["n"] = 0

    def always_boom(url, timeout=0):
        calls["n"] += 1
        raise OSError("down")

    started = []

    class Popen:
        pid = 5555

        def __init__(self, cmd, **kw):
            started.append((cmd, kw))

        def poll(self):
            return None

    monkeypatch.setattr(qr.urllib.request, "urlopen", always_boom)
    monkeypatch.setattr(qr, "subprocess", NS(
        Popen=Popen, STDOUT=subprocess.STDOUT, TimeoutExpired=subprocess.TimeoutExpired,
        DETACHED_PROCESS=8, CREATE_NEW_PROCESS_GROUP=512))
    monkeypatch.setattr(qr, "ACC", tmp_path)
    monkeypatch.setattr(qr, "_RUNTIME_PROFILE", tmp_path / "profile")
    assert qr.ensure_runtime(timeout=0.15) is False
    assert started and started[0][0][1].endswith("main.py")
    out = capsys.readouterr().out
    assert "握手超时" in out
    qr._RUNTIME_PROC = None


def test_runner_cleanup_runtime_window_and_kill(monkeypatch, tmp_path):
    class HangProc:
        pid = 4321

        def __init__(self):
            self.killed = False
            self.wait_calls = 0

        def poll(self):
            return None

        def wait(self, timeout=None):
            self.wait_calls += 1
            raise subprocess.TimeoutExpired("x", timeout)

        def terminate(self):
            pass

        def kill(self):
            self.killed = True

    p = HangProc()
    qr._RUNTIME_PROC = p
    monkeypatch.setattr(qr, "_RUNTIME_PROFILE", tmp_path / "prof")
    posted = []

    class U32:
        def IsWindowVisible(self, h):
            return True

        def GetWindowThreadProcessId(self, h, ref):
            ref.value = 4321

        def EnumWindows(self, cb, lparam):
            cb(77, 0)

        def PostMessageW(self, h, msg, a, b):
            posted.append((h, msg))

    fake_ct = NS(
        windll=NS(user32=U32()),
        wintypes=NS(DWORD=lambda: NS(value=0), BOOL=int, HWND=int, LPARAM=int),
        WINFUNCTYPE=lambda *a: (lambda fn: fn),
        byref=lambda x: x,
    )
    monkeypatch.setitem(sys.modules, "ctypes", fake_ct)
    assert qr.cleanup_runtime() is False  # 超时强杀后 poll 仍 None → 提示非达标
    assert posted == [(77, 0x0010)]
    assert p.wait_calls == 2 and p.killed is True


# ============================================================================
# scripts/quality/browser.py::layer_close 两条真实路径（假 ctypes/子进程）
# ============================================================================

def test_browser_layer_close_dialog_and_kill(monkeypatch, tmp_path):
    import shutil as _shutil

    monkeypatch.setattr(qb, "ROOT", tmp_path)
    monkeypatch.setattr(qb, "ACC", tmp_path)
    monkeypatch.setattr(qb.Config, "bootstrap_web_port", classmethod(lambda cls: 9555))
    monkeypatch.setattr(qb.Config, "bootstrap_cdp_port", classmethod(lambda cls: 9556))
    monkeypatch.setattr(qb.shutil, "rmtree", lambda *a, **k: None)

    state = {"phase": "before", "posted": []}
    title = "税法依据实时检索-关窗门禁"

    class U32:
        def IsWindowVisible(self, h):
            return True

        def GetWindowTextLengthW(self, h):
            return len(title) if h == 55 else len("Microsoft .NET Framework 异常")

        def GetWindowTextW(self, h, buf, n):
            if h == 55:
                buf.value = title
            elif state["phase"] == "after":
                buf.value = "Microsoft .NET Framework 未处理的异常"
            else:
                buf.value = "无关窗口"

        def EnumWindows(self, cb, lparam):
            cb(55, 0)
            if state["phase"] == "after":
                cb(66, 0)

        def PostMessageW(self, h, msg, a, b):
            state["posted"].append((h, msg))
            state["phase"] = "after"

    fake_ct = NS(
        windll=NS(user32=U32()),
        wintypes=NS(BOOL=int, HWND=int, LPARAM=int, DWORD=lambda: NS(value=0)),
        WINFUNCTYPE=lambda *a: (lambda fn: fn),
        create_unicode_buffer=lambda n: NS(value=""),
    )
    monkeypatch.setitem(sys.modules, "ctypes", fake_ct)

    class Proc:
        pid = 777

        def __init__(self):
            self.wait_calls = 0
            self.killed = False
            self.terminated = False

        def poll(self):
            return None

        def wait(self, timeout=None):
            self.wait_calls += 1
            if self.wait_calls == 1:
                raise subprocess.TimeoutExpired("x", timeout)
            raise RuntimeError("still hanging")

        def terminate(self):
            self.terminated = True

        def kill(self):
            self.killed = True

    proc = Proc()
    monkeypatch.setattr(qb.subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(qb.time, "sleep", lambda s: None)

    assert qb.layer_close() is False
    assert state["posted"] == [(55, 0x0010)]
    assert proc.terminated and proc.killed and proc.wait_calls == 2


# ============================================================================
# scripts/core/ranking.py 剩余分支
# ============================================================================

def test_ranking_remaining_branches():
    from scripts.core import ranking as rk

    row = {"title": "增值税", "label": ["免征", "抵扣"]}
    assert rk._field_text(row) == "免征 抵扣"
    assert rk.title_gap(row, []) == 999

    rows = [{"title": ""}, {"title": ""}, {"title": "增值税"}]
    deduped = rk.dedup_title_date(rows)
    assert len(deduped) == 3  # 无标题行不参与去重

    ranked = rk.rank_rows([{"title": "其他"}, {"title": "增值税"}], "增值税")
    assert ranked[0]["title"] == "增值税"




# ============================================================================
# search_source/local_tax/fetch.py：真实 HTTP 辅助与入口守卫
# ============================================================================

def test_local_tax_get_and_guard(monkeypatch):
    from search_source.local_tax import fetch as ltax

    used = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return "页面内容".encode("utf-8")

    def fake_urlopen(req, timeout=15):
        used["url"] = req.full_url
        used["timeout"] = timeout
        used["ua"] = req.get_header("User-agent")
        return Resp()

    monkeypatch.setattr(ltax.urllib.request, "urlopen", fake_urlopen)
    assert ltax._get("https://x/y", timeout=7) == "页面内容"
    assert used == {"url": "https://x/y", "timeout": 7, "ua": "Mozilla/5.0"}
    assert _guard("search_source/local_tax/fetch.py") is None


# ============================================================================
# 进程入口守卫：其余各文件 if __name__ == "__main__" 已正确挂接 main()
# ============================================================================

def test_entrypoint_guards_wired():
    assert _guard("scripts/gate.py", main=lambda: 3) == 3
    assert _guard("scripts/install_dependencies.py") is None
    assert _guard("scripts/aggregate/classify.py") is None
    for rel in (
        "search_source/chinatax/qetax.py",
        "search_source/chinatax/qinvoice.py",
        "search_source/chinatax/q12366.py",
        "search_source/chinatax/qrefund.py",
        "search_source/ctaxnews/fetch.py",
        "search_source/flk/fetch.py",
        "search_source/mof/fetch.py",
        "search_source/shui5/fetch.py",
        "search_source/chinatax/fetch.py",
    ):
        assert _guard(rel) is None, rel


def test_common_root_bootstrap_inserts_path():
    ns = {"Path": Path, "__file__": str(ROOT / "scripts" / "core" / "_common.py"),
          "sys": NS(path=[])}
    _exec_nodes("scripts/core/_common.py", (30, 32), ns)
    assert ns["sys"].path == [str(ROOT)]
