#!/usr/bin/env python3
"""内嵌命令行端用例（3.63.0：三仓的 CLI 收进 `scripts/taxcli/`）。

来历：`tax-analysis-cli` 那枚独立仓的 `app.py`（849 行、22 枚命令）被逐字搬进来，
只改了引导头部与 `engine.<模块>` 取法。这文件钉的就是「搬过来之后还成立吗」：

  - 裸 `python scripts/taxcli/app.py …` 能跑（不装包、不进 IDE、cwd 随便在哪）；
  - 命令清单与参考集逐枚一致（少一枚就是搬运时丢了装饰器，静默少一个入口；
    枚数以 `TOP_LEVEL`+`GROUPS` 为准，不在此写死数字）；
  - 退出码约定不变：参数错 2、取不到 3、成功 0——脚本与管道靠它判分支；
  - 引擎根落在**本仓库**，不是某个 runtime/ 快照（configure 指错了地方，模板
    与数据会静默读另一棵树）；
  - 用的是 `scripts/service/tax_service.py` 那份唯一副本，不是又抄了一份；
  - 三仓时代的 `engine.` 依赖面已清干净。

诚实性那几条（0 条不等于不存在、取数失败不等于没有）在 `test_paper_source.py`
与 `tax_service` 的用例里，这里不重测，只测载体。
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import typer
from typer.testing import CliRunner

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
CLI = SCRIPTS / "taxcli" / "app.py"
for _p in (str(SCRIPTS), str(CLI.parent), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
for _n in ("core", "engines", "service"):
    _p = Path(__file__).resolve().parent.parent / "scripts" / _n
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tax_srcpath  # noqa: E402

tax_srcpath.install()

import tax_service  # noqa: E402
from taxcli import app as CLI_APP  # noqa: E402

runner = CliRunner()

# 参考仓（tax-analysis-cli/src/tax_engine_cli/app.py）的命令全集，含分组子命令。
TOP_LEVEL = ["health", "tax-types", "classify", "coverage", "search", "search-gov",
             "cases", "paper"]
GROUPS = {
    "law": ["info", "text", "interpretations", "related"],
    "analyze": ["plan", "gather", "answer"],
    "calc": ["list", "run"],
    "check": ["ledger", "inspect", "intake-blank", "intake", "reconcile", "control", "checkup"],
    "templates": ["list", "show"],
}
ALL_COUNT = len(TOP_LEVEL) + sum(len(v) for v in GROUPS.values())


def invoke(*args):
    return runner.invoke(CLI_APP.app, list(args))


def body(result):
    return json.loads(result.output)


def _child(argv, cwd=None):
    """裸跑一枚子进程：验的就是「没有任何测试脚手架时它能不能自己找到引擎」。"""
    env = dict(os.environ)
    env["PYTHONHOME"] = ""
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONPATH", None)
    return subprocess.run([sys.executable, str(CLI)] + list(argv),
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, cwd=str(cwd or ROOT.parent))


# ── 载体 ────────────────────────────────────────────────────────────────────

def test_runs_as_a_plain_script():
    """不带包、不带 path 环境变量，从仓库外面也能跑。"""
    r = _child(["health"], cwd=ROOT.parent)
    assert r.returncode == 0, r.stderr[-600:]
    assert "税种/专题：33" in r.stdout, r.stdout
    assert "算式骨架：6" in r.stdout, r.stdout


def test_engine_root_is_this_repo():
    """configure 指错的后果是静默读另一棵树，所以钉 stdout 里的这一行。"""
    r = _child(["health"])
    line = [x for x in r.stdout.splitlines() if x.startswith("引擎：")]
    assert line, r.stdout
    got = line[0].split("：", 1)[1].strip()
    assert Path(got).resolve() == ROOT, "%s != %s" % (got, ROOT)
    assert "runtime" not in got.replace("\\", "/"), "还指着三仓的快照目录"


def test_no_package_relative_import_left():
    """AST 级核：不许 import 那枚 `engine` 引导件，也不留包内相对 import。

    按字面找 "runtime" 会被自己的注释咬到（第一版就是这么红的），所以看代码
    结构而不是看文本。
    """
    import ast

    tree = ast.parse(CLI.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.module != "engine" and not node.level, \
                "包内相对 import / engine 引导件在母技能里会 ImportError：%s" % \
                ast.unparse(node)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "engine", alias.name


def test_service_layer_is_the_single_copy():
    """CLI 用的必须是 scripts/service/tax_service.py 那一枚，不是内嵌副本。

    三仓各带一份、靠 SHA-256 校验的老办法随仓库一起退役；现在只有一个仓库，
    再抄一份就是下次改接口时漏改的那一份。
    """
    assert Path(CLI_APP.tax_service.__file__).resolve() == \
        Path(tax_service.__file__).resolve()
    assert Path(CLI_APP.tax_service.__file__).resolve().parent == SCRIPTS / "service"  # 3.66.0 起契约层住在 scripts/service/


# ── 命令面 ──────────────────────────────────────────────────────────────────

def test_command_inventory_is_the_reference_set():
    """命令名与分组必须与搬来的那枚一致（少一枚＝静默少入口）。"""
    cli = typer.main.get_command(CLI_APP.app)
    got = sorted(cli.commands)
    assert got == sorted(TOP_LEVEL + list(GROUPS)), got
    for group, names in GROUPS.items():
        sub = cli.commands[group]
        assert sorted(sub.commands) == sorted(names), (group, sorted(sub.commands))


def test_command_count_matches_reference():
    cli = typer.main.get_command(CLI_APP.app)
    n = len(cli.commands)
    for group in GROUPS:
        n += len(cli.commands[group].commands)
    assert n == ALL_COUNT + len(GROUPS), n


def test_every_command_documents_itself():
    """help 为空＝用户敲 --help 只看到一行名字，这枚命令等于没交付。"""
    cli = typer.main.get_command(CLI_APP.app)
    missing = []
    for name, cmd in cli.commands.items():
        if not (cmd.help or "").strip():
            missing.append(name)
        for sub, scmd in getattr(cmd, "commands", {}).items():
            if not (scmd.help or "").strip():
                missing.append("%s %s" % (name, sub))
    assert not missing, missing


# ── 参数与退出码 ────────────────────────────────────────────────────────────

def test_classify_offline_exits_zero():
    r = invoke("classify", "研发费用加计扣除比例是多少")
    assert r.exit_code == 0, r.output
    assert "政策查询" in r.output and "lookup" in r.output


def test_missing_param_exits_two():
    r = invoke("calc", "run", "从价计征", "--params", '{"计税依据": 100}')
    assert r.exit_code == 2, (r.exit_code, r.output)
    assert "缺少参数" in r.output


def test_checkup_command_runs_the_orchestrator_offline():
    """整体体检编排器进了 check 组：读清单排出四块顺序与缺口，不判风险、不联网。"""
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "m.json"
        p.write_text(json.dumps({"target": {"year": 2025, "entity": "某公司"},
                                 "materials": {"contracts": [{"id": "C1"}]}}),
                     encoding="utf-8")
        r = invoke("check", "checkup", "--manifest", str(p))
        assert r.exit_code == 0, (r.exit_code, r.output)
        assert "整体体检执行计划" in r.output, r.output
        # 只给了合同：受理块可跑，内控块缺诊断要进 pending 交回去
        assert "未执行" in r.output, r.output
        # 编排器不折总分：整份输出不许出现收口话术
        assert "无风险" not in r.output and "通过" not in r.output, r.output


def test_checkup_schema_prints_the_manifest_shape():
    r = invoke("check", "checkup", "--schema")
    assert r.exit_code == 0, r.output
    doc = json.loads(r.output)
    assert "materials" in doc and "target" in doc, doc


def test_bad_json_is_reported_before_the_engine():
    """坏 JSON 是参数错：退 2、措辞「参数错误」，不能写成「内部错误」退 1。"""
    r = invoke("calc", "run", "从价计征", "--params", "{bad")
    assert r.exit_code == 2, (r.exit_code, r.output)
    assert "不是合法 JSON" in r.output
    assert "参数错误" in r.output, r.output


def test_bad_param_json_envelope_is_invalid_parameter():
    """--json 下参数错也走同一信封，code 必须是 invalid_parameter，不是 internal_error。"""
    r = invoke("calc", "run", "从价计征", "--params", "{bad", "--json")
    assert r.exit_code == 2, (r.exit_code, r.output)
    assert body(r)["error"]["code"] == "invalid_parameter", body(r)


def test_unknown_command_type_exits_two_with_json():
    r = invoke("coverage", "不存在的题型", "--json")
    assert r.exit_code == 2, (r.exit_code, r.output)
    assert body(r)["error"]["code"] == "unknown_question_type"


def test_unknown_template_exits_three():
    r = invoke("templates", "show", "no-such-template")
    assert r.exit_code == 3, (r.exit_code, r.output)
    assert "unknown_template" in r.output


def test_multi_source_page_two_rejected_before_the_fetch():
    """多源 page>1 要在取数之前拦下。

    桩打在**取数层**（tax_service 里的 aggregate_search）而不是 search 本身：
    打 search 就等于把要验的判据一起替掉了，第一版就是这么假绿的。
    """
    boom = AssertionError("不该走到取数")
    with mock.patch.object(CLI_APP.tax_service.tax_aggregator, "aggregate_search",
                           side_effect=boom):
        r = invoke("search", "增值税", "--source", "npc", "--source",
                   "chinatax", "--page", "2", "--json")
    assert r.exit_code == 2, (r.exit_code, r.output)
    assert body(r)["error"]["code"] == "page_not_supported"


def test_json_flag_yields_machine_readable_output():
    r = invoke("calc", "list", "--json")
    assert r.exit_code == 0, r.output
    rows = body(r)
    assert isinstance(rows, list)
    assert {"从价计征", "超额累进"} <= {x["name"] for x in rows}


def test_json_error_goes_to_stdout_for_pipes():
    """`--json` 时错误也走 stdout 的同一个信封——脚本只读一路。"""
    r = invoke("coverage", "不存在的题型", "--json")
    assert r.output.strip().startswith("{"), repr(r.output[:60])
    assert body(r)["error"]["message"]


def test_at_file_reads_json_from_disk():
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "params.json"
        p.write_text('{"计税依据": 200, "税率": 0.05}', encoding="utf-8")
        r = invoke("calc", "run", "从价计征", "--params", "@%s" % p)
        assert r.exit_code == 0, r.output
        assert "10.0" in r.output, r.output


def test_missing_at_file_is_a_usage_error():
    r = invoke("calc", "run", "从价计征", "--params", "@Z:/nope.json")
    assert r.exit_code == 2, (r.exit_code, r.output)
    assert "读不到" in r.output
    assert "参数错误" in r.output, r.output


# ── 渲染面的诚实措辞（搬运时最容易丢的是这几行字）─────────────────────────

def test_search_says_zero_is_not_absence():
    """失败源要单独列出来，不能折成「该源 0 条」。"""
    fake = {
        "query": "增值税", "page": 1, "page_size": 10, "total": 1,
        "has_next": False,
        "items": [{"id": "abc", "title": "中华人民共和国增值税法"}],
        "meta": {"source_summary": {"npc": 1, "shui5": 0},
                 "errors": {"shui5": "合成：被反爬拦下"}, "gaps": ["缺口一"],
                 "degraded_note": "降级说明一"},
    }
    with mock.patch.object(CLI_APP.tax_service, "search", return_value=fake):
        r = invoke("search", "增值税")
    assert r.exit_code == 0, r.output
    assert "取数失败（失败不等于该源没有内容）" in r.output, r.output
    assert "合成：被反爬拦下" in r.output
    assert "降级说明一" in r.output
    assert "缺口一" in r.output


def test_search_prints_npc_total_note_when_present():
    """3.66.60：NPC 加宽档两枚 total 口径说明（npc_total_note）要进 CLI 回显。"""
    fake = {
        "query": "增值税法", "page": 1, "page_size": 10, "total": 3108,
        "has_next": False,
        "items": [{"id": "abc", "title": "中华人民共和国增值税法"}],
        "meta": {"source_summary": {"npc": 1}, "errors": {}, "gaps": [],
                 "npc_total_note": "接口这一枚 total 随 pageSize 换值：主发 10 报 219、加宽档报 3108"},
    }
    with mock.patch.object(CLI_APP.tax_service, "search", return_value=fake):
        r = invoke("search", "增值税法", "--source", "npc")
    assert r.exit_code == 0, r.output
    assert "NPC 总数口径" in r.output, r.output
    assert "主发 10 报 219" in r.output, r.output


def test_search_omits_npc_total_note_when_absent():
    """无 npc_total_note 的检索（非 NPC 精确档）不印那枚行。"""
    fake = {
        "query": "增值税", "page": 1, "page_size": 10, "total": 5,
        "has_next": False,
        "items": [{"id": "x", "title": "增值税暂行条例"}],
        "meta": {"source_summary": {"npc": 5}, "errors": {}, "gaps": []},
    }
    with mock.patch.object(CLI_APP.tax_service, "search", return_value=fake):
        r = invoke("search", "增值税")
    assert r.exit_code == 0, r.output
    assert "NPC 总数口径" not in r.output, r.output


def test_search_prints_dedup_dropped_when_merged():
    """3.66.118：聚合去重吃掉的条数（dedup_dropped）要进 CLI 回显。

    界面那一路早就印了（ui.py meta_rows「标题近重复合并了 N 条」），CLI 这
    一路原先只印各源取回数——读者拿「来源：npc 3｜chinatax 4」之和与 total
    对不上，去重吃掉的差值不说，只能读成程序在编数。
    """
    fake = {
        "query": "增值税", "page": 1, "page_size": 10, "total": 6,
        "has_next": False,
        "items": [{"id": "x", "title": "增值税暂行条例", "_source": "npc"}],
        "meta": {"source_summary": {"npc": 3, "chinatax": 4}, "errors": {},
                 "gaps": [], "dedup_dropped": 3, "dedup_before": 9},
    }
    with mock.patch.object(CLI_APP.tax_service, "search", return_value=fake):
        r = invoke("search", "增值税")
    assert r.exit_code == 0, r.output
    assert "标题近重复合并了 3 条" in r.output, r.output
    assert "阈值 0.7" in r.output, r.output


def test_search_omits_dedup_dropped_when_nothing_merged():
    """一枚都没合并时（dedup_dropped=0）不印那行——不印「合并了 0 条」的噪音。"""
    fake = {
        "query": "增值税", "page": 1, "page_size": 10, "total": 2,
        "has_next": False,
        "items": [{"id": "x", "title": "增值税暂行条例"}],
        "meta": {"source_summary": {"npc": 2}, "errors": {}, "gaps": [],
                 "dedup_dropped": 0, "dedup_before": 2},
    }
    with mock.patch.object(CLI_APP.tax_service, "search", return_value=fake):
        r = invoke("search", "增值税")
    assert r.exit_code == 0, r.output
    assert "标题近重复合并" not in r.output, r.output


def test_mutation_dedup_dropped_not_carried_from_aggregate_is_caught():
    """变异自检：聚合层收了、service 层没收 ⇒ 这枚尺必须红。

    3.66.118 真正的漏点不在 CLI 渲染，而在 tax_service.search 的 meta 里没
    收 `dedup_dropped`（Web UI 直连 aggregate_search 所以看得见）。把 service
    层那两行搬读摘掉，本枚尺断的「CLI 回显含合并句」就取数不到。
    """
    svc = (ROOT / "scripts" / "service" / "tax_service.py").read_text(encoding="utf-8")
    assert 'raw.get("dedup_dropped")' in svc, "service 层必须把聚合层的去重条数收进 meta"
    cli = CLI.read_text(encoding="utf-8")
    assert 'meta.get("dedup_dropped")' in cli, "CLI 必须读这枚键"
    assert "标题近重复合并了" in cli, "措辞与界面同一句"


def test_engine_renderers_are_reused_not_duplicated():
    """cases/paper/ledger/inspect/intake/control 用引擎自带的 render。

    适配器里再写一份渲染＝两份措辞会漂移，而「没命中不等于不存在」这类话
    漂移掉就是合规问题。
    """
    for mod in ("tax_cases", "tax_paper", "tax_ledger", "tax_inspect",
                "tax_control"):
        m = getattr(CLI_APP, mod)
        assert hasattr(m, "render"), mod
    assert hasattr(CLI_APP.tax_intake, "render_intake")
    text = CLI.read_text(encoding="utf-8")
    for mod in ("tax_cases", "tax_paper", "tax_ledger", "tax_inspect"):
        assert "%s.render" % mod in text, mod


def test_no_hardcoded_absolute_paths_in_cli():
    text = CLI.read_text(encoding="utf-8")
    assert "C:\\" not in text and "D:\\" not in text, "写死本机路径＝分发即失效"


# ── 门禁 ────────────────────────────────────────────────────────────────────

def test_listed_in_the_offline_gate():
    text = (ROOT / "tests" / "run_all.py").read_text(encoding="utf-8")
    assert "test_cli_embedded.py" in text, "改了没人跑的尺比没尺更糟"


TESTS = [
    test_runs_as_a_plain_script,
    test_engine_root_is_this_repo,
    test_no_package_relative_import_left,
    test_service_layer_is_the_single_copy,
    test_command_inventory_is_the_reference_set,
    test_command_count_matches_reference,
    test_every_command_documents_itself,
    test_classify_offline_exits_zero,
    test_checkup_command_runs_the_orchestrator_offline,
    test_checkup_schema_prints_the_manifest_shape,
    test_missing_param_exits_two,
    test_bad_json_is_reported_before_the_engine,
    test_bad_param_json_envelope_is_invalid_parameter,
    test_unknown_command_type_exits_two_with_json,
    test_unknown_template_exits_three,
    test_multi_source_page_two_rejected_before_the_fetch,
    test_json_flag_yields_machine_readable_output,
    test_json_error_goes_to_stdout_for_pipes,
    test_at_file_reads_json_from_disk,
    test_missing_at_file_is_a_usage_error,
    test_search_says_zero_is_not_absence,
    test_search_prints_npc_total_note_when_present,
    test_search_omits_npc_total_note_when_absent,
    test_search_prints_dedup_dropped_when_merged,
    test_search_omits_dedup_dropped_when_nothing_merged,
    test_mutation_dedup_dropped_not_carried_from_aggregate_is_caught,
    test_engine_renderers_are_reused_not_duplicated,
    test_no_hardcoded_absolute_paths_in_cli,
    test_listed_in_the_offline_gate,
]


def main():
    failed = 0
    for fn in TESTS:
        try:
            fn()
            print("  [PASS] %s" % fn.__name__)
        except AssertionError as e:
            failed += 1
            print("  [FAIL] %s: %s" % (fn.__name__, str(e)[:400]))
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("  [ERR ] %s: %s: %s" % (fn.__name__, type(e).__name__,
                                          str(e)[:400]))
    print("=" * 50)
    print("结果：%d/%d 通过" % (len(TESTS) - failed, len(TESTS)))
    return 1 if failed else 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
