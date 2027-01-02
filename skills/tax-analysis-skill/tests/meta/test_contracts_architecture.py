#!/usr/bin/env python3
"""跨层架构契约的变异自检：防止数据类标识分裂与时效规则重复定义。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import contract_checks as K  # noqa: E402


def test_fetch_result_single_source_contract(tmp_path):
    """定义迁走或 Web 复制结果类都会违反单一归口。"""
    assert K.run_all(ROOT)["fetch_result_single_source"] == []
    scripts = tmp_path / "scripts"
    web = tmp_path / "web"
    (scripts / "fetch").mkdir(parents=True)
    web.mkdir()
    owner = scripts / "fetch" / "web_bridge.py"
    owner.write_text("class FetchResult: pass\n", encoding="utf-8")
    assert K.check_fetch_result_single_source(tmp_path) == []
    (web / "result.py").write_text("class FetchResult: pass\n", encoding="utf-8")
    assert len(K.check_fetch_result_single_source(tmp_path)) == 1
    owner.unlink()
    assert len(K.check_fetch_result_single_source(tmp_path)) == 2


def test_no_flat_base_imports_contract_rejects_flat_imports():
    """平铺导入底座模块即红，包括 _common 兼容转发层；包导入放行。"""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "web").mkdir()
        (root / "web" / "a.py").write_text(
            "from _common import Config\nimport pacing as PC\n"
            "from scripts.core._common import Config as C2\n"
            "from scripts.fetch import web_bridge  # 包导入合法\n", encoding="utf-8")
        bad = K.check_no_flat_base_imports(root)
        assert len(bad) == 2, bad
        (root / "web" / "a.py").write_text(
            "from scripts.core._common import Config\nimport scripts.fetch.pacing as PC\n", encoding="utf-8")
        assert K.check_no_flat_base_imports(root) == []
        # _common.py 也不得将四个单点实现以平铺路径加载。
        (root / "scripts" / "core").mkdir(parents=True)
        (root / "scripts" / "core" / "_common.py").write_text(
            "from cli import *\nfrom config import *\nfrom envelope import *\n"
            "from normalize import *\n", encoding="utf-8")
        assert len(K.check_no_flat_base_imports(root)) == 4


def test_no_scripts_dir_path_injection_contract_rejects_scripts_dir():
    """向 sys.path 注入 scripts/ 目录即红；注入项目根、search_source、源内目录放行。"""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "web").mkdir()
        (root / "web" / "a.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            "ROOT = Path(__file__).resolve().parents[1]\n"
            "sys.path.insert(0, str(ROOT / 'scripts'))\n", encoding="utf-8")
        bad = K.check_no_scripts_dir_path_injection(root)
        assert len(bad) == 1, bad
        (root / "web" / "a.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            "ROOT = Path(__file__).resolve().parents[1]\n"
            "sys.path.insert(0, str(ROOT))\n"
            "sys.path.insert(0, str(ROOT / 'search_source'))\n", encoding="utf-8")
        assert K.check_no_scripts_dir_path_injection(root) == []
        # scripts/ 目录内的自注入（str(Path(__file__).resolve().parent)）亦须拦截
        (root / "scripts").mkdir()
        (root / "scripts" / "b.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            "sys.path.insert(0, str(Path(__file__).resolve().parent))\n", encoding="utf-8")
        assert len(K.check_no_scripts_dir_path_injection(root)) == 1


def test_status_rules_single_source_contract_rejects_duplicates():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "web").mkdir()
        (root / "web" / "a.py").write_text("_STATUS_RULES = ()\n", encoding="utf-8")
        bad = K.check_status_rules_single_source(root)
        assert len(bad) == 1, bad
        (root / "web" / "a.py").write_text(
            "from _common import canonical_status\n", encoding="utf-8")
        assert K.check_status_rules_single_source(root) == []
        (root / "web" / "ui").mkdir(parents=True)
        (root / "web" / "ui" / "cards.py").write_text("x = 1\n", encoding="utf-8")
        assert K.check_status_rules_single_source(root) != []


def _common_mod():
    sys.path.insert(0, str(ROOT))
    from scripts.core import _common
    return _common


def test_canonical_status_alignment_python_web_js():
    """底座、Web 徽章与页内 JS 对同一站点标注须给出同一效力类别。"""
    import re
    from web.ui.cards import status_meta
    C = _common_mod()
    js_rules = re.findall(r"if \(/(.+?)/\.test\(r\)\) return '(\w+)';", C.COMMON_JS)
    enum_rule = re.search(r"if \(/(.+?)/\.test\(r\)\) return r;", C.COMMON_JS)
    assert js_rules and enum_rule, "COMMON_JS.canonStatus 规则表抽取失败"

    def js_canon(raw):
        r = str(raw or "").strip()
        if not r:
            return "unknown"
        if re.search(enum_rule.group(1), r):
            return r
        for pat, status in js_rules:
            if re.search(pat, r):
                return status
        return "unknown"

    samples = ("条款废止", "条款失效", "全文废止", "已修改", "条款修订", "部分废止",
               "尚未生效", "现行有效", "已废止(标题标记)", "某种未知标注", "",
               "valid", "revised", "repealed", "not_yet_effective")
    for s in samples:
        want = C.canonical_status(s)
        assert status_meta(s)["key"] == want, f"Web 徽章与底座不一致：{s}"
        assert js_canon(s) == want, f"页内 JS 与底座不一致：{s}"


def test_date_normalization_alignment_python_js():
    """底座 clean_date 与页内 JS cleanDateStr 对四类日期格式逐值一致。"""
    import re
    C = _common_mod()
    m = re.search(r"const m = s\.match\(/(.+?)/\);", C.COMMON_JS)
    c = re.search(r"const c = s\.match\(/(.+?)/\);", C.COMMON_JS)
    assert m and c, "COMMON_JS.cleanDateStr 规则抽取失败"

    def js_clean(v):
        s = str(v or "").strip()
        hit = re.search(m.group(1), s)
        if hit:
            return f"{hit.group(1)}-{int(hit.group(2)):02d}-{int(hit.group(3)):02d}"
        hit = re.search(c.group(1), s)
        if hit:
            return f"{hit.group(1)}-{hit.group(2)}-{hit.group(3)}"
        return s[:10]

    for s in ("2026-12-14", "2026/12/14", "2026年12月14日", "20261214", "2026-1-4", ""):
        assert C.clean_date(s) == js_clean(s), f"日期归一不一致：{s}"


def test_doc_num_regex_alignment_python_js():
    """页内 JS 文号正则由底座 DOC_NUM_RE 单一注入，并覆盖财政部联合公告写法。"""
    import re
    C = _common_mod()
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "chinatax_js_templates", ROOT / "search_source" / "chinatax" / "js_templates.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    m = re.search(r"const DOC_NUM_RE = /(.+?)/;", mod._COMMON)
    assert m and m.group(1) == C.DOC_NUM_RE.pattern, "页内 JS 文号正则与底座不一致"
    for s in ("财政部 税务总局公告2026年第28号", "财政部海关总署税务总局公告2024年第1号",
              "财政部 海关总署 税务总局公告2024年第1号", "财税〔2019〕13号"):
        assert C.DOC_NUM_RE.search(s), f"文号识别漏项：{s}"


def test_common_base_forwarding_preserves_symbol_identity():
    """_common.py 拆分为四关注点模块后，全部公开符号须转发自同一权威模块。

    可执行对象（函数/类/异常）须保持同一引用——这是「双份模块各持一份状态/锁」的
    判定核心；纯值常量（str/int/dict）用值相等判定（等值副本无状态风险）。
    为消除 conftest 夹具重导入造成的代际错位，先清空相关模块再一次性重导入，
    确保 _common 与四个权威模块处于同一导入代际后比较。"""
    import importlib
    import types
    sys.path.insert(0, str(ROOT))
    for stale in ("scripts.core._common", "scripts.core.envelope", "scripts.core.normalize",
                  "scripts.core.config", "scripts.core.cli"):
        sys.modules.pop(stale, None)
    _common = importlib.import_module("scripts.core._common")
    for mod_name in ("scripts.core.envelope", "scripts.core.normalize", "scripts.core.config", "scripts.core.cli"):
        mod = importlib.import_module(mod_name)
        for name in mod.__all__:
            a, b = getattr(_common, name), getattr(mod, name)
            if isinstance(a, (types.FunctionType, type)) or isinstance(b, (types.FunctionType, type)):
                assert a is b, (mod_name, name, "可执行对象须同一引用")
            else:
                assert a == b, (mod_name, name, "值常量须相等")


def test_source_registry_derives_all_groups_and_labels():
    """分组、展示标签、权威层级与能力集合均从 SOURCES 单一派生。"""
    sys.path.insert(0, str(ROOT))
    from scripts.core.config import SOURCES
    from web.config import catalog as C
    from web.core import filters as F
    from scripts.aggregate import aggregator as A
    from scripts.fetch import fast_http as FH

    assert C.SOURCE_LABELS == {k: v.label for k, v in SOURCES.items()}
    assert C.SOURCE_TIERS == {k: v.tier for k, v in SOURCES.items()}
    assert set(A.LAW_SOURCES) | set(A.PRACTICE_SOURCES) == set(SOURCES)
    assert not (set(A.LAW_SOURCES) & set(A.PRACTICE_SOURCES))
    assert set(A.CDP_BACKGROUND_SOURCES) == {k for k, v in SOURCES.items() if v.cdp_background}
    assert set(F._OFFICIAL_SOURCES) == {k for k, v in SOURCES.items() if v.official_interpretation}
    assert set(FH._HTTP_READ_SOURCES) == {k for k, v in SOURCES.items() if v.http_read}
    assert set(FH.FAST_HTTP_SOURCES) == {k for k, v in SOURCES.items() if v.fast_http}
    assert set(FH._HTTP_SEARCH_FNS) == set(FH.FAST_HTTP_SOURCES)
    assert all(callable(getattr(FH, fn_name)) for fn_name in FH._HTTP_SEARCH_FNS.values())
    from scripts.core import tax_types as TT
    from scripts.aggregate import classify as CL
    assert CL.TAX_TYPES is TT.TAX_TYPES and CL.resolve_tax_type is TT.resolve_tax_type
    # fetch 层只依赖 core 层，避免 fetch ↔ aggregate 包级双向依赖
    assert "scripts.aggregate" not in (ROOT / "scripts" / "fetch" / "fast_http.py").read_text(encoding="utf-8")


def test_web_sort_catalog_derived_from_ranking_and_has_no_date():
    """Web 排序目录单一来源于 scripts.core.ranking：ctaxnews relevance+date（官方透传），
    shui5/wechat 仅 relevance，chinatax/flk 按站点支持；全层不含互动指标档。"""
    sys.path.insert(0, str(ROOT))
    from scripts.core import ranking
    from web.config import catalog as C

    assert [v for v, _ in C.COMMON_FILTERS["sort"]["options"]] == ["relevance"]
    # ctaxnews 单源：relevance（本地分层）+ date（官方 sort=date 透传，派生自 SORT_CHOICES）
    spec = next(s for s in C.FILTER_SPECS["ctaxnews"] if s["name"] == "sort")
    assert spec["flag"] == "--sort"
    assert [v for v, _ in spec["options"]] == list(ranking.SORT_CHOICES) + ["date"], "ctaxnews"
    # shui5 单源：官方无排序参数，仅 relevance
    spec = next(s for s in C.FILTER_SPECS["shui5"] if s["name"] == "sort")
    assert spec["flag"] == "--sort"
    assert [v for v, _ in spec["options"]] == list(ranking.SORT_CHOICES)
    # wechat 单源：本地按 timestamp 降序的 date 档，不污染全局 SORT_CHOICES
    spec = next(s for s in C.FILTER_SPECS["wechat"] if s["name"] == "sort")
    assert [v for v, _ in spec["options"]] == list(ranking.SORT_CHOICES) + ["date"]
    # chinatax/flk：按站点支持，均不含互动档与日期
    for src, expected in (("chinatax", ["relevance", "category"]), ("flk", ["relevance"])):
        spec = next(s for s in C.FILTER_SPECS[src] if s["name"] == "sort")
        assert spec["flag"] == "--sort"
        values = [v for v, _ in spec["options"]]
        assert values == expected, src
        assert not ({"reads", "shares", "favorites", "likes", "loves", "date", "date_asc"} & set(values))
    app_src = (ROOT / "web" / "app.py").read_text(encoding="utf-8")
    flt_src = (ROOT / "web" / "core" / "filters.py").read_text(encoding="utf-8")
    assert "_date_key" not in flt_src
    assert "out.sort(" not in flt_src
    assert '== "date"' not in app_src


def test_gate_rules_and_common_have_single_definition():
    """门禁常量、报告与结果判定各有单点定义。"""
    import ast
    for rel in ("gate.py", "quality/runner.py", "quality/browser.py"):
        tree = ast.parse((ROOT / "scripts" / rel).read_text(encoding="utf-8"))
        defs = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        for name in ("_report", "_extract_json", "_browser_result_ok", "_pytest_ok",
                     "_clean_body", "_original_link", "_original_body_text"):
            assert name not in defs, f"{rel} 重复定义 {name}"
    common = ast.parse((ROOT / "scripts" / "quality" / "settings.py").read_text(encoding="utf-8"))
    assert "_report" in {n.name for n in common.body if isinstance(n, ast.FunctionDef)}
    rules = ast.parse((ROOT / "scripts" / "quality" / "rules.py").read_text(encoding="utf-8"))
    rule_defs = {n.name for n in rules.body if isinstance(n, ast.FunctionDef)}
    assert {"_extract_json", "_browser_result_ok", "_pytest_ok"} <= rule_defs


def test_envelope_exit_codes_contract_rejects_ignored_return_code():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "search_source" / "demo").mkdir(parents=True)
        (root / "search_source" / "demo" / "fetch.py").write_text(
            "from _common import finalize\n"
            "def main():\n"
            "    finalize({}, 'demo', 'search')\n", encoding="utf-8")
        assert len(K.check_envelope_exit_codes(root)) == 1
        (root / "search_source" / "demo" / "fetch.py").write_text(
            "from _common import finalize\n"
            "def main():\n"
            "    code = finalize({}, 'demo', 'search')\n"
            "    raise SystemExit(code)\n", encoding="utf-8")
        assert K.check_envelope_exit_codes(root) == []


def test_contract_registration_guard_detects_missing_check(tmp_path):
    assert K.check_run_all_covers_all_contracts(ROOT) == []
    src = (ROOT / "scripts" / "contract_checks.py").read_text(encoding="utf-8")
    assert "check_dynamic_call_guard" in src and "check_fetch_result_single_source" in src
    # 方案 B 两条新契约必须登记进 run_all，漏挂即红
    assert "check_no_flat_base_imports" in src and "check_no_scripts_dir_path_injection" in src

    contracts = tmp_path / "scripts" / "contracts"
    contracts.mkdir(parents=True)
    (contracts / "example_contracts.py").write_text(
        "raise AssertionError('注册核对不得执行被检查模块')\ndef check_example(root): pass\n",
        encoding="utf-8",
    )
    registry = tmp_path / "scripts" / "contract_checks.py"
    registry.write_text("def run_all(root): return {'check_example': []}\n", encoding="utf-8")
    assert len(K.check_run_all_covers_all_contracts(tmp_path)) == 1
    registry.write_text("def run_all(root): return {'example': check_example(root)}\n", encoding="utf-8")
    assert K.check_run_all_covers_all_contracts(tmp_path) == []
