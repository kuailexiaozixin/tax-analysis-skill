#!/usr/bin/env python3
"""内嵌 MCP 端用例（3.63.0：三仓的 `tax-engine-mcp` 收进 `scripts/taxmcp/`）。

来历：`tax-analysis-mcp/src/tax_engine_mcp/server.py`（679 行、20 枚工具／4 枚资源／
11 枚 prompt）被逐字搬进来，只改了引导头部。这文件钉的是「搬过来之后还成立吗」：

  - 裸 `python scripts/taxmcp/server.py` 能起（不装包），stdio 之外的分支由
    `TAX_MCP_TRANSPORT` 决定；
  - 目录没少：20 枚工具、3 枚资源＋1 枚资源模板、11 枚 prompt 与模板键一一对应
    （引擎新增模板而 prompt 漏挂，客户端就取不到成稿式样）；
  - 错误语义仍是 `tax_service.ServiceError` → `ToolError`／`ResourceError`，
    且 `[code] message；details=…` 的形没散（调用方按 code 判下一步）；
  - 联网工具的边界判据在**发请求之前**：这几档一旦漏判，客户端拿到的是半截结果
    而不是一句拒绝；
  - 版本号的真值只有 SKILL.md 的 version 行——三仓那套 pyproject/MANIFEST 已退役。

工具的真实取数行为（0 条不等于不存在、失败要报缺口）在 `tax_service` 与各源
用例里，这里不重测，只测载体、目录与边界。

跑法：`python tests/test_mcp_embedded.py`（逐枚打印）或 `pytest tests/test_mcp_embedded.py`。
"""

import ast
import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path
from unittest import mock

from fastmcp import Client
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
SERVER = SCRIPTS / "taxmcp" / "server.py"
for _p in (str(SCRIPTS), str(SERVER.parent), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
for _n in ("core", "engines", "service"):
    _p = Path(__file__).resolve().parent.parent / "scripts" / _n
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tax_srcpath  # noqa: E402

tax_srcpath.install()

import tax_service  # noqa: E402
from taxmcp import server as MCP  # noqa: E402

# 参考仓（tax-analysis-mcp/src/tax_engine_mcp/server.py）的目录，一枚都不能少。
TOOL_NAMES = {
    "engine_health", "classify_tax_question", "check_evidence_coverage",
    "plan_tax_analysis", "search_tax_policies", "search_gov_policies",
    "read_law", "find_official_interpretations", "find_related_web_pages",
    "gather_tax_evidence", "analyze_tax_question", "expand_calculation",
    "find_tax_cases", "read_tax_paper", "audit_ledger", "simulate_inspection",
    "blank_intake_form", "intake_contracts", "reconcile_contracts",
    "generate_controls", "run_risk_checkup",
}
PROMPT_TEMPLATE_KEYS = {
    "analysis_six_sections": "analysis",
    "option_comparison": "option_compare",
    "fill_in_the_blank": "fill_blank",
    "rule_statement": "rule_statement",
    "entitlement_matrix": "entitlement_matrix",
    "calculation_writeup": "calculation",
    "insufficient_evidence": "insufficient_evidence",
    "risk_self_check": "risk_self_check",
    "ledger_review": "ledger",
    "intake_review": "intake",
    "inspection_interview": "inspection",
}
STUB = {"items": [{"title": "T"}], "total": 1, "meta": {}}


def _run(coro):
    return asyncio.run(coro)


def _session(body):
    async def wrapper():
        async with Client(MCP.mcp) as client:
            return await body(client)

    return _run(wrapper())


def call_tool(name, arguments=None):
    async def body(client):
        return await client.call_tool(name, arguments or {})

    return _session(body)


def read_resource(uri):
    async def body(client):
        return await client.read_resource(uri)

    return _session(body)


def get_prompt(name, arguments=None):
    async def body(client):
        return await client.get_prompt(name, arguments or {})

    return _session(body)


def list_catalog():
    async def body(client):
        return (await client.list_tools(), await client.list_resources(),
                await client.list_resource_templates(), await client.list_prompts())

    return _session(body)


# ── 载体 ────────────────────────────────────────────────────────────────────

def test_package_is_a_regular_package_like_the_cli():
    """taxmcp 与 taxcli 一样是常规包（有 __init__.py），不靠 PEP 420 命名空间包。

    命名空间包在 sys.path 上出现第二个同名目录时会静默并入，普通包不会；
    两个适配器口径一致，排查导入问题时少一处要想的地方。
    """
    assert (SCRIPTS / "taxmcp" / "__init__.py").is_file(), \
        "taxmcp 缺 __init__.py，与 taxcli 不对称"


def test_server_module_is_a_plain_script():
    """文件里不许留包内相对 import——那要求装包，命令行直跑就炸。"""
    tree = ast.parse(SERVER.read_text(encoding="utf-8"))
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.level or node.module == "engine"):
            bad.append(getattr(node, "module", None))
        if isinstance(node, ast.Import):
            bad.extend(a.name for a in node.names if a.name.split(".")[0] == "engine")
    assert bad == [], bad


def test_version_comes_from_the_skill_manifest():
    """版本号真值只有 SKILL.md 的 version 行；三仓的 pyproject/MANIFEST 已退役。"""
    declared = ""
    for line in (ROOT / "SKILL.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("version:"):
            declared = line.split(":", 1)[1].strip().strip('"')
            break
    assert declared, "SKILL.md 没有 version 行"
    assert MCP.__version__ == declared, (MCP.__version__, declared)
    assert MCP.mcp.version == declared


def test_engine_root_is_this_repo():
    """configure 指错地方＝模板与数据静默读另一棵树，这里钉住。"""
    assert Path(tax_service.__file__).parent == SCRIPTS / "service"  # 3.66.0 起契约层住在 scripts/service/
    assert Path(tax_service.TEMPLATE_PATH).parent == ROOT / "references"
    assert Path(tax_service.TEMPLATE_PATH).is_file()
    assert Path(MCP.tax_service.__file__) == Path(tax_service.__file__)


def test_service_layer_is_the_single_copy():
    assert MCP.tax_service is tax_service
    assert Path(tax_service.tax_doc.__file__).parent == SCRIPTS / "service"


def test_runs_as_a_plain_script():
    """裸跑 `python scripts/taxmcp/server.py` 起得来（MCP 客户端就是这么拉它的）。

    这文件没有 argparse——`main()` 只认 TAX_MCP_TRANSPORT / TAX_MCP_HOST /
    TAX_MCP_PORT 三枚环境变量，多余参数一律忽略。stdin 一关 stdio 传输就退，
    所以子进程会自己结束。判据取「rc=0 ＋ 日志里有服务名与 Starting MCP server」，
    并钉住 stdout 为空——那是协议通道，日志写进去就把 stdio 客户端打坏了。
    """
    r = subprocess.run([sys.executable, str(SERVER)],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=120, cwd=str(ROOT))
    # 横幅与日志走 stderr（rich console 默认打标准错误），stdout 是空的——
    # 空着才对：stdio 传输把 stdout 留给 JSON-RPC 帧，日志混进去会污染协议。
    both = (r.stdout or "") + (r.stderr or "")
    assert r.returncode == 0, (r.returncode, r.stdout[-300:], r.stderr[-500:])
    assert "tax-analysis" in both, both[-400:]
    assert "Starting MCP server" in both, both[-400:]
    assert r.stdout == "", "stdout 必须空着，不能被日志污染：%r" % r.stdout[:200]


# ── 目录（少一枚就是静默少一个入口）─────────────────────────────────────────

def test_tool_catalog_is_complete_and_read_only():
    tools, _, _, _ = list_catalog()
    assert {t.name for t in tools} == TOOL_NAMES, {t.name for t in tools} ^ TOOL_NAMES
    for t in tools:
        assert t.annotations is not None, t.name
        assert t.annotations.read_only_hint is True, t.name
        assert t.description, t.name
        assert t.input_schema.get("properties") is not None or t.name in {
            "engine_health", "blank_intake_form"}, t.name


def test_tool_schema_marks_required_arguments():
    tools, _, _, _ = list_catalog()
    by = {t.name: t for t in tools}
    schema = by["search_tax_policies"].input_schema
    assert "query" in schema["properties"]
    assert schema["required"] == ["query"]
    assert "sources" in schema["properties"]


def test_static_resources_expose_engine_catalogs():
    _, resources, templates, _ = list_catalog()
    uris = {str(r.uri) for r in resources}
    assert {"tax://tax-types", "tax://calc-skeletons",
            "tax://output-templates"} <= uris, uris
    assert {t.uri_template for t in templates} == {"tax://templates/{key}"}

    types = json.loads(read_resource("tax://tax-types")[0].text)
    assert types["count"] == len(types["items"]) == 33
    assert "烟叶税" in [row["name"] for row in types["items"]]
    skeletons = json.loads(read_resource("tax://calc-skeletons")[0].text)
    assert any(row["name"] == "从价计征" for row in skeletons["items"])


def test_template_resource_reads_full_text_and_reports_unknown_key():
    assert read_resource("tax://templates/analysis")[0].text.startswith("## 分析六段式")
    assert read_resource("tax://templates/ledger")[0].text.startswith("### 账套巡检条件块")
    listing = json.loads(read_resource("tax://output-templates")[0].text)
    assert listing["count"] == len(tax_service.TEMPLATE_KEYS)
    assert {row["key"] for row in listing["items"]} == set(tax_service.TEMPLATE_KEYS)
    try:
        read_resource("tax://templates/not-a-template")
        raise AssertionError("未知模板键必须报错")
    except MCPError as e:
        assert "unknown_template" in str(e), str(e)[:120]
        assert "allowed" in str(e)


def test_every_output_template_has_a_prompt():
    _, _, _, prompts = list_catalog()
    assert {p.name for p in prompts} == set(PROMPT_TEMPLATE_KEYS)
    assert set(PROMPT_TEMPLATE_KEYS.values()) == set(tax_service.TEMPLATE_KEYS)
    for name, key in PROMPT_TEMPLATE_KEYS.items():
        text = get_prompt(name, {"question": "测试问题"}).messages[0].content.text
        assert tax_service.TEMPLATE_KEYS[key] in text, (name, key)
        assert "测试问题" in text


def test_prompt_tells_the_caller_not_to_invent_rules():
    text = get_prompt("analysis_six_sections",
                      {"question": "研发费用加计扣除比例是多少"}).messages[0].content.text
    assert "研发费用加计扣除比例是多少" in text
    assert "## 分析六段式" in text
    assert "不得补写未检索到的规定" in text


# ── 本地工具 ────────────────────────────────────────────────────────────────

def test_health_tool_reports_engine_root_and_counts():
    data = call_tool("engine_health").data
    assert data["status"] == "ok"
    assert data["tax_types"] == 33
    assert data["calc_skeletons"] >= 1
    assert Path(data["engine_root"]).resolve() == ROOT.resolve(), data["engine_root"]


def test_classify_tool_runs_offline():
    data = call_tool("classify_tax_question",
                     {"question": "研发费用加计扣除比例是多少", "max_probes": 2}).data
    assert data["type"]["type"] and data["type"]["label"]


def test_service_error_surface_keeps_the_code():
    """错误形是 `[code] message；details=…`：调用方按 code 判下一步，散不得。"""
    for name, args, code in (
            ("check_evidence_coverage", {"qtype": "不存在的题型"}, "unknown_question_type"),
            ("expand_calculation", {"skeleton": "不存在", "params": {}}, "unknown_skeleton"),
            ("find_tax_cases", {"topic": "虚开发票", "order": "date"}, "invalid_parameter"),
            ("read_tax_paper", {}, "invalid_parameter")):
        try:
            call_tool(name, args)
            raise AssertionError("%s 该报错" % name)
        except ToolError as e:
            assert str(e).startswith("[%s]" % code), (name, str(e)[:120])


def test_calculation_expands_offline():
    data = call_tool("expand_calculation",
                     {"skeleton": "从价计征", "params": {"计税依据": 1000000, "税率": 0.012}}).data
    assert data["结果"]["应纳税额"] == 12000.0, data["结果"]


def test_blank_intake_form_round_trips_through_intake():
    doc = call_tool("blank_intake_form").data["document"]
    assert [c["代号"] for c in doc["合同"]] == ["CT-1"]
    assert [u["代号"] for u in doc["判断单元"]] == ["U1"]
    doc["合同"][0]["名称"] = "采购合同"
    checked = call_tool("intake_contracts", {"document": doc}).data
    assert checked["缺维度数"] == 9, checked["缺维度数"]


def test_checkup_tool_runs_the_orchestrator_offline():
    """整体体检编排器成了工具：只排序与报缺，本地，不判风险、不折总分。"""
    data = call_tool("run_risk_checkup", {
        "manifest": {"target": {"year": 2025, "entity": "某公司"},
                     "materials": {"contracts": [{"id": "C1"}]}}}).data
    assert [s["module"] for s in data["steps"]] == \
        ["tax_intake", "tax_ledger", "tax_invoice", "tax_inspect", "tax_control"], data["steps"]
    assert data["checkpoint_required"] is True and data["disclaimer_required"] is True
    assert any(p["module"] == "tax_control" for p in data["pending"]), data["pending"]


# ── 联网工具的边界必须在发请求之前 ─────────────────────────────────────────

def _boom(attr):
    """把取数层替成「碰了就炸」，剩下的判据只可能是发请求之前的那一条。"""
    return mock.patch.object(getattr(tax_service, attr), "search",
                             side_effect=AssertionError("不该发请求"))


def test_search_rejects_multi_source_pagination_before_network():
    with mock.patch.object(tax_service.tax_aggregator, "aggregate_search",
                           side_effect=AssertionError("不该发请求")):
        try:
            call_tool("search_tax_policies",
                      {"query": "增值税", "sources": ["npc", "chinatax"], "page": 2})
            raise AssertionError("多源翻页该在取数前拒掉")
        except ToolError as e:
            assert "page_not_supported" in str(e), str(e)[:120]


def test_gov_search_rejects_fgk_page_and_chinatax_body_before_network():
    # 桩打在最外层取数函数上。别打在 tax_service.search_gov 本身——那两档拒得
    # 对不对正是它里面的判据（scripts/service/tax_service.py:320-329），替掉它等于把
    # 要验的东西一起替掉（上一批 CLI 尺同一个坑）。
    boom = mock.patch.object(tax_service.tax_web_search, "search_chinatax",
                             side_effect=AssertionError("不该发请求"))
    boomfgk = mock.patch.object(tax_service.tax_fgk, "search_fgk",
                                side_effect=AssertionError("不该发请求"))
    with boom, boomfgk:
        for args, needle in (({"query": "增值税", "source": "fgk", "page": 2},
                              "page_not_supported"),
                             ({"query": "增值税", "source": "chinatax", "body": True},
                              "body 只在 source=fgk")):
            try:
                call_tool("search_gov_policies", args)
                raise AssertionError("%s 该拒" % needle)
            except ToolError as e:
                assert needle in str(e), (needle, str(e)[:140])


def test_paper_rejects_two_branches_at_once_before_network():
    with mock.patch.object(tax_service.tax_paper, "search_paper",
                           side_effect=AssertionError("不该发请求")), \
         mock.patch.object(tax_service.tax_paper, "fetch_edition",
                           side_effect=AssertionError("不该发请求")):
        for args in ({}, {"date": "2026-11-24", "keyword": "虚开"}):
            try:
                call_tool("read_tax_paper", args)
                raise AssertionError("两个分支同时给/都不给都该拒")
            except ToolError as e:
                assert "二选一" in str(e), str(e)[:120]


def test_paper_edition_out_of_domain_is_rejected():
    with mock.patch.object(tax_service.tax_paper, "fetch_edition",
                           side_effect=AssertionError("不该发请求")):
        try:
            call_tool("read_tax_paper", {"date": "2026-11-24", "edition": 9})
            raise AssertionError("越界期号该拒")
        except ToolError as e:
            assert "edition" in str(e), str(e)[:120]


# ── 参数转达（客户端能给的过滤条件不能半路丢）─────────────────────────────

def test_gov_search_forwards_every_filter():
    captured = {}

    def fake(query, **kwargs):
        captured["query"] = query
        captured.update(kwargs)
        return {"query": query, "source": kwargs["source"], "page": kwargs["page"],
                "page_size": kwargs["size"], "total": 1, "has_next": False,
                "items": [{"title": "测试文件"}],
                "meta": {"filters": {"xxgkAging": kwargs["aging"]}}}

    with mock.patch.object(tax_service, "search_gov", fake):
        data = call_tool("search_gov_policies", {
            "query": "研发费用", "source": "fgk", "size": 5, "page": 1,
            "scope": "fulltext", "exact": True, "sort": "date",
            "date_from": "2026-01-01", "date_to": "2026-09-30", "aging": "全文有效",
            "body": True, "file_only": False, "tax_type": "企业所得税",
            "doc_type": "财政部税务总局公告", "doc_year": "2026", "doc_no": "12",
            "effect_level": "财税文件"}).data
    for key, want in (("query", "研发费用"), ("source", "fgk"), ("scope", "fulltext"),
                      ("exact", True), ("body", True), ("file_only", False),
                      ("tax_type", "企业所得税"), ("effect_level", "财税文件")):
        assert captured.get(key) == want, (key, captured.get(key))
    assert data["items"][0]["title"] == "测试文件"
    assert data["meta"]["filters"]["xxgkAging"] == "全文有效"


def test_read_law_combines_metadata_and_text():
    with mock.patch.object(tax_service, "law_info",
                           lambda law_id: {"id": law_id, "title": "测试法"}), \
         mock.patch.object(tax_service, "law_text",
                           lambda law_id: {"law_id": law_id, "available": True,
                                           "count": 1, "paragraphs": ["第一条"]}):
        data = call_tool("read_law", {"bbbs_id": "abc", "include_text": True}).data
    assert data["law"]["title"] == "测试法"
    assert data["text"]["paragraphs"] == ["第一条"]


def test_read_law_maps_not_found_to_tool_error():
    def missing(law_id):
        raise tax_service.ServiceError("not_found", f"没有这份法规：{law_id}", 404)

    with mock.patch.object(tax_service, "law_info", missing):
        try:
            call_tool("read_law", {"bbbs_id": "nope"})
            raise AssertionError("not_found 该转 ToolError")
        except ToolError as e:
            assert "not_found" in str(e), str(e)[:120]


def test_analyze_forwards_the_switches():
    def fake_answer(question, at="", read_body=True, check_citations=True,
                    max_per_round=None):
        return {"question": question, "at": at, "read_body": read_body,
                "check_citations": check_citations, "max_per_round": max_per_round,
                "primary": {"title": "测试依据"}, "supporting": []}

    with mock.patch.object(tax_service, "analyze_answer", fake_answer):
        data = call_tool("analyze_tax_question",
                         {"question": "测试问题", "at": "2026-10-20",
                          "read_body": False, "max_per_round": 20}).data
    assert data["read_body"] is False and data["max_per_round"] == 20
    assert data["primary"]["title"] == "测试依据"


def test_unknown_tool_is_a_tool_error():
    try:
        call_tool("engine_healthx", {})
        raise AssertionError("未知工具名该报错")
    except ToolError:
        pass


# ── 门禁 ────────────────────────────────────────────────────────────────────

def test_search_tax_policies_docstring_discloses_dedup_keys():
    """3.66.119：MCP 工具 docstring 要告诉调用方 meta 里那两枚去重键。

    taxmcp 调用方是 LLM 生成的工具，docstring 是它唯一的取数说明书。
    3.66.118 起 service 层 meta 收了 dedup_dropped/dedup_before，但
    search_tax_policies 的 docstring 没写这两枚键、也没说「各源之和与
    total 对不上先看差值」——调用方读不到就不会想到是去重，会把数错
    读成程序在编。
    """
    src = SERVER.read_text(encoding="utf-8")
    m = re.search(r"def search_tax_policies\(.*?\n    \"\"\"(.*?)\"\"\"", src, re.S)
    assert m, "找不到 search_tax_policies docstring"
    doc = m.group(1)
    assert "dedup_dropped" in doc, "docstring 没提 dedup_dropped"
    assert "dedup_before" in doc, "docstring 没提 dedup_before"
    assert "各源之和与 total 对不上" in doc, "docstring 没说差值判据"
    assert "Jaccard" in doc, "docstring 没说去重判据"


def test_listed_in_the_offline_gate():
    text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
    assert "test_mcp_embedded.py" in text


TESTS = [
    test_package_is_a_regular_package_like_the_cli,
    test_server_module_is_a_plain_script,
    test_version_comes_from_the_skill_manifest,
    test_engine_root_is_this_repo,
    test_service_layer_is_the_single_copy,
    test_runs_as_a_plain_script,
    test_tool_catalog_is_complete_and_read_only,
    test_tool_schema_marks_required_arguments,
    test_static_resources_expose_engine_catalogs,
    test_template_resource_reads_full_text_and_reports_unknown_key,
    test_every_output_template_has_a_prompt,
    test_prompt_tells_the_caller_not_to_invent_rules,
    test_health_tool_reports_engine_root_and_counts,
    test_classify_tool_runs_offline,
    test_service_error_surface_keeps_the_code,
    test_calculation_expands_offline,
    test_blank_intake_form_round_trips_through_intake,
    test_checkup_tool_runs_the_orchestrator_offline,
    test_search_rejects_multi_source_pagination_before_network,
    test_gov_search_rejects_fgk_page_and_chinatax_body_before_network,
    test_paper_rejects_two_branches_at_once_before_network,
    test_paper_edition_out_of_domain_is_rejected,
    test_gov_search_forwards_every_filter,
    test_read_law_combines_metadata_and_text,
    test_read_law_maps_not_found_to_tool_error,
    test_analyze_forwards_the_switches,
    test_unknown_tool_is_a_tool_error,
    test_search_tax_policies_docstring_discloses_dedup_keys,
    test_listed_in_the_offline_gate,
]


def main():
    bad = []
    for fn in TESTS:
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            bad.append(fn.__name__)
            print(f"  [FAIL] {fn.__name__}: {type(e).__name__}: {str(e)[:300]}")
        else:
            print(f"  [PASS] {fn.__name__}")
    print("=" * 50)
    print(f"结果：{len(TESTS) - len(bad)}/{len(TESTS)} 通过")
    return 1 if bad else 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    raise SystemExit(main())
