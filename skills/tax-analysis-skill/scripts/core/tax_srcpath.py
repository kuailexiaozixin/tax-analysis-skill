# -*- coding: utf-8 -*-
"""把母技能与各个搜索源子技能目录挂进 sys.path，让扁平 import 照常工作。

3.62.62 轮起，七枚源专属取数脚本从 `scripts/` 搬进了自己的子技能目录
（`search_source/<源>/tax_<模块名>.py`），文件名与模块名一个字没改。搬走之后
`import tax_search` 这类扁平写法就找不到东西了——入口脚本要先知道这些目录
在哪里，才能继续用原来的名字调用它们。这个模块就是那唯一的一层。

3.66.0 轮起，母技能自己的 23 枚脚本也按依赖拓扑分进了三个层目录
（`scripts/core/` 叶子、`scripts/engines/` 取数与组合、`scripts/service/`
装载与契约），同样只搬位置不改文件名，扁平 import 照旧由这里兜。

为什么不让每个入口自己拼路径：入口有八枚（tax_server / tax_aggregator /
tax_answer / tax_cases / tax_detail / tax_gov_list / tax_intake / tax_related），
拼八遍就会漂出八套口径；而且三仓的 `runtime/` 是把脚本按 `scripts/<name>.py`
平铺存一份快照、由 MANIFEST 钉字节数的——那一侧根本没有 `search_source/`
与 `scripts/core/` 这类子目录。所以这里加的每一枚路径都带 `is_dir()` 守卫：
目录不在就跳过，在扁平快照里这层引导等于没做过任何事，不会把外部目录拽进来。

用法（入口脚本，放在其他扁平 import 之前）：

    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
    import tax_srcpath
    tax_srcpath.install()

源脚本自己带的那枚引导头不调用这里（它需要先把本目录和 `scripts/` 挂上才
import 得到本模块），逻辑同形，见任一 `search_source/<源>/tax_<模块名>.py`。
"""
import sys
from pathlib import Path

# 本模块住在 scripts/core/ 下，parents[0]=core、[1]=scripts、[2]=仓库根
ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / "scripts"
SOURCE_DIR = ROOT / "search_source"
SUBSKILLS_DIR = ROOT / "subskills"
LAYER_NAMES = ("core", "engines", "service")


def source_dirs():
    """所有搜索源子技能目录（稳定排序，只含真放了 .py 的那些）。

    只含 .py 的判定是为了不把纯文档源（netpaper / sogou 之外的若干目录可能
    只有两份 md）塞进 path——多一枚无效路径不会报错，但会让 sys.path 的
    读数变脏，排查导入问题时多几处要看的地方。
    """
    if not SOURCE_DIR.is_dir():
        return []
    out = []
    for sub in sorted(SOURCE_DIR.iterdir()):
        if sub.is_dir() and any(sub.glob("*.py")):
            out.append(sub)
    return out


def subskill_script_dirs():
    """业务子技能里装了 .py 的 scripts/ 目录（3.65.0 起：subskills/tax-risk/scripts）。

    口径与 source_dirs() 同形：只收真放了 .py 的 `subskills/<名>/scripts/`，
    纯文档子技能（R&D-Expenses、tax-preference 这类没有 scripts/ 子目录的）
    天然不匹配，不误伤。目录不在就跳过（扁平快照里 no-op）。
    """
    if not SUBSKILLS_DIR.is_dir():
        return []
    out = []
    for sub in sorted(SUBSKILLS_DIR.iterdir()):
        scripts = sub / "scripts"
        if scripts.is_dir() and any(scripts.glob("*.py")):
            out.append(scripts)
    return out


def layer_dirs():
    """母技能自己的三个层目录（3.66.0 起：scripts/core, engines, service）。

    与 source_dirs() 同形：只收真放了 .py 的层目录，目录不在就跳过——三仓
    runtime 那份扁平快照里没有这些子目录，这层引导在那儿等于没做过。
    """
    out = []
    for name in LAYER_NAMES:
        d = SCRIPTS_DIR / name
        if d.is_dir() and any(d.glob("*.py")):
            out.append(d)
    return out


def desired_path():
    """本次该挂上的目录清单（已按导入优先级排好）。

    三个层目录（core/engines/service）放最前：全部 23 枚引擎都住在那儿，入口
    脚本自己也要靠它们 import 到 `tax_service`／`tax_http`。搜索源目录与子技能
    脚本目录随后；子技能里的引擎还 import 母侧共享层，所以层目录必须在最前。
    scripts/ 本身也挂上：`taxcli`／`taxmcp`／`taxweb` 三个子目录与
    `ARCHITECTURE.md` 还在那一层。
    """
    return layer_dirs() + [SCRIPTS_DIR] + source_dirs() + subskill_script_dirs()


def install(extra=()):
    """把该挂的目录插到 sys.path 前端，已在不插，返回实际挂上的清单。

    倒序 insert(0) 是为了让 desired_path() 的顺序就是 sys.path 里的顺序。
    `extra` 给探针脚本补兄弟源用（探针往往在源目录之外临时跑）。
    """
    added = []
    for path in reversed(list(desired_path()) + [Path(p) for p in extra]):
        s = str(path)
        if path.is_dir() and s not in sys.path:
            sys.path.insert(0, s)
            added.append(s)
    return added
