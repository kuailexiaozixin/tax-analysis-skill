#!/usr/bin/env python3
"""scripts/ 结构守门：顶层 import 不许成环、不许倒挂、不许同层横插；地基保持纯。

`scripts/` 是平铺的 22 枚模块，谁依赖谁全靠 import 语句本身——没有目录边界可看。
这份尺把那条隐式边界钉成显式的、可静态判定的不变量（都不靠猜、不因措辞漂移而误报）：

1. **顶层 import 不成环**。函数内的惰性 import（`try:`／形参外的 `import x`）是刻意的
   跨引用（如 tax_sync↔tax_gov_list），Python 能容忍；但**顶层**两枚模块互 import，
   先载入的那枚会拿到半初始化的另一枚，症状出现在别处。本尺只数模块 body 里的 import。
2. **顶层 import 不倒挂、不同层横插**。层序由真实依赖拓扑推出（见 LAYER_TABLE）：每条
   顶层边都从高层指向低层，没有一条落在同层。倒挂/同层边不会报错，只会让"改一层要连带
   验另一层"变成常态——这条尺把它挡在门外。
3. **地基层（tax_srcpath／tax_http／tax_cache／tax_browser／tax_llm）不 import 任何同目录
   引擎模块**。它们是所有层踩的地基，反过来 import 上层就本末倒置。

分层表（LAYER_TABLE）与 `scripts/ARCHITECTURE.md` 的人读地图同源；本尺另钉「盘上每个模块
都在表里登记过」与「ARCHITECTURE.md 提到每一枚模块名」，两处漂了就红。

跑法：`python tests/test_arch_layers.py`
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"

# 层序由顶层依赖拓扑推出（2026-12-03 实算）：layer = 0 为叶子（无同目录顶层依赖），
# 每枚模块的层 = max(其依赖的层)+1。同层内无横边、全序无倒挂——test_arch_layers 钉死。
LAYER_TABLE = {
    # 0 叶子：不 import 任何同目录引擎模块（地基与纯判据/词表都在这一层）
    "tax_srcpath": 0, "tax_http": 0, "tax_cache": 0, "tax_browser": 0, "tax_llm": 0,
    "tax_terms": 0, "tax_calc": 0, "tax_analyze": 0, "tax_evidence": 0,
    "tax_cited": 0, "tax_formatter": 0,
    # 1 组合层：踩在 0 层之上
    "tax_coverage": 1, "tax_detail": 1, "tax_related": 1, "tax_gov_list": 1,
    "tax_sync": 1, "tax_cases": 1, "tax_paper": 1, "tax_aggregator": 1,
    "tax_answer": 1,
    # 2 文档/服务装载
    "tax_doc": 2, "tax_server": 2,
    # 3 契约层：最外层，踩全部下层
    "tax_service": 3,
}


def _toplevel_engine_imports(path: Path) -> set:
    """只数模块 body 里的 import（顶层）指向同目录引擎模块的名字。"""
    known = set(LAYER_TABLE)
    out: set = set()
    for st in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(st, ast.Import):
            out |= {a.name for a in st.names if a.name in known}
        elif isinstance(st, ast.ImportFrom) and st.module in known:
            out.add(st.module)
    return out


def _module_path(name: str) -> Path:
    """3.66.0：模块住在 scripts/{core,engines,service}/ 之一里，按层表找。"""
    for layer in ("core", "engines", "service"):
        p = SCRIPTS / layer / f"{name}.py"
        if p.is_file():
            return p
    raise AssertionError(f"盘上找不到模块：{name}")


def _edges() -> dict:
    return {m: _toplevel_engine_imports(_module_path(m)) for m in LAYER_TABLE}


# ── 覆盖 ────────────────────────────────────────────────────────────────────

def test_layer_table_covers_every_module():
    """表漏一枚＝那一枚没人守；多一枚＝盘上没这文件。"""
    on_disk = {p.stem for p in SCRIPTS.rglob("*.py")
               if p.parent != SCRIPTS and p.parent.name in ("core", "engines", "service")}
    missing = sorted(on_disk - set(LAYER_TABLE))
    stale = sorted(set(LAYER_TABLE) - on_disk)
    assert not missing, "未登记：" + "、".join(missing)
    assert not stale, "登记了但盘上无：" + "、".join(stale)


# ── 不变量 1：无顶层环 ──────────────────────────────────────────────────────

def _cycles(edges: dict) -> list:
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {m: WHITE for m in edges}
    found = []

    def dfs(u, path):
        color[u] = GRAY
        for v in sorted(edges.get(u, ())):
            if color[v] == GRAY:
                found.append(" -> ".join(path + [v]))
            elif color[v] == WHITE:
                dfs(v, path + [u])
        color[u] = BLACK

    for m in sorted(edges):
        if color[m] == WHITE:
            dfs(m, [m])
    return sorted(set(found))


def test_no_top_level_import_cycle():
    assert not _cycles(_edges()), "顶层 import 成环：" + "；".join(_cycles(_edges()))


def test_cycle_detector_catches_a_known_cycle():
    """尺先证明自己抓得住环，否则上面那条『无环』只是没在看。"""
    assert _cycles({"a": {"b"}, "b": {"a"}}), "探针没抓到已知的 a<->b 顶层环"


# ── 不变量 2：不倒挂、不同层横插 ────────────────────────────────────────────

def test_no_top_level_inversion_or_same_layer_edge():
    """每条顶层边都从高层指向低层；同层横边与倒挂都挡掉。"""
    bad = []
    for mod, deps in _edges().items():
        for dep in deps:
            if LAYER_TABLE[dep] >= LAYER_TABLE[mod]:
                kind = "同层横插" if LAYER_TABLE[dep] == LAYER_TABLE[mod] else "倒挂"
                bad.append(f"{mod}(L{LAYER_TABLE[mod]}) -> {dep}(L{LAYER_TABLE[dep]}) {kind}")
    assert not bad, "；".join(sorted(bad))


def test_inversion_probe_catches_a_known_bad_edge():
    """拿人造的『叶子->组合』证明这条判据不是空转。"""
    assert LAYER_TABLE["tax_http"] == 0 and LAYER_TABLE["tax_answer"] == 1, "层序前提变了"
    fake = {"tax_http": {"tax_answer"}}  # 叶子 import 组合层＝倒挂
    bad = [f"{m}->{d}" for m, deps in fake.items() for d in deps
           if LAYER_TABLE[d] >= LAYER_TABLE[m]]
    assert bad, "倒挂探针没抓到人造的 叶子->组合"


# ── 不变量 3：地基纯 ────────────────────────────────────────────────────────

def test_foundation_imports_no_other_engine_module():
    foundation = [m for m, layer in LAYER_TABLE.items() if layer == 0]
    dirty = {m: sorted(_edges()[m]) for m in foundation if _edges()[m]}
    assert not dirty, "叶子层 import 了其他引擎模块：" + str(dirty)


def test_foundation_is_the_expected_set():
    """地基名单钉死——多收一枚进去，那条纯尺就少守一枚。"""
    foundation = {m for m, layer in LAYER_TABLE.items() if layer == 0}
    assert foundation == {"tax_srcpath", "tax_http", "tax_cache", "tax_browser",
                          "tax_llm", "tax_terms", "tax_calc", "tax_analyze",
                          "tax_evidence", "tax_cited", "tax_formatter"}, foundation


# ── 文档同步：ARCHITECTURE.md 不许与代码漂 ──────────────────────────────────

def test_architecture_doc_exists():
    assert (SCRIPTS / "ARCHITECTURE.md").is_file(), "缺 scripts/ARCHITECTURE.md"


def test_architecture_doc_lists_every_module():
    """地图里每个模块名都得出现——地图漏一枚，那一枚在文档里就没人指路。"""
    doc = (SCRIPTS / "ARCHITECTURE.md").read_text(encoding="utf-8")
    missing = [m for m in LAYER_TABLE if m not in doc]
    assert not missing, "ARCHITECTURE.md 未提及：" + "、".join(sorted(missing))


TESTS = [
    test_layer_table_covers_every_module,
    test_no_top_level_import_cycle,
    test_cycle_detector_catches_a_known_cycle,
    test_no_top_level_inversion_or_same_layer_edge,
    test_inversion_probe_catches_a_known_bad_edge,
    test_foundation_imports_no_other_engine_module,
    test_foundation_is_the_expected_set,
    test_architecture_doc_exists,
    test_architecture_doc_lists_every_module,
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