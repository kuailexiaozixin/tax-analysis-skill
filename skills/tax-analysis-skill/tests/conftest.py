"""pytest 单进程跑全树时的缓存落点兜底。

三层防线各挡一条别挡不住的路（2026-11-24 实测）：
  1. `tests/run_all.py` 的 `_gate_env()`：门禁是 subprocess 逐文件直跑，
     conftest.py **不参与**那条路；
  2. `test_source_defects.py` / `test_tax_search.py` 文件头那句 setdefault：
     管的是「单独 `python tests/xxx.py` 直跑」；
  3. 本文件：管的是 `python -m pytest tests`（一个进程收全部测试）。

为什么第 2 层单独不够：单进程里模块按收集顺序导入，
`test_detail_cache.py` 排在 `test_source_defects.py` 之前，它一 import 就把
`tax_detail` 导入进来，`tax_detail._detail_cache` 当场按**用户真实目录**定型；
等后面的文件再设环境变量已经晚了。当天实测正是这样漏出 2 枚
`SHARED-OK-<12hex>` / `SHARED-NOCACHE-<12hex>` 条目。conftest 在所有测试模块
之前加载，所以它设的值对所有模块级缓存都算"导入时"。

不清理这个目录：测试子进程可能还在往里写，而它本身就在系统临时目录下。
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("TAX_CACHE_DIR", tempfile.mkdtemp(prefix="tax-pytest-cache-"))

# 3.62.62：源脚本搬进 search_source/<源>/ 之后，`python -m pytest tests` 这一条路
# 上，测试文件里的 `import tax_search` 不一定有 path（run_all 那条路有 PYTHONPATH、
# 单文件直跑那条有各自引导层，只有这条是"pytest 直接收集测试目录"）。这里挂一次，
# 与 run_all 同一口径：只挂真放了 .py 的源目录。
_ROOT = Path(__file__).resolve().parent.parent
# 3.66.0：母技能 23 枚脚本按依赖拓扑分进 scripts/{core,engines,service}/，
# pytest 直接收集这条路也要挂这三个层目录（口径同 tax_srcpath.layer_dirs()）。
_HERE = [_ROOT / "scripts" / n for n in ("core", "engines", "service")
         if (_ROOT / "scripts" / n).is_dir()]
_HERE += [_ROOT / "scripts"]
_SRC = _ROOT / "search_source"
if _SRC.is_dir():
    _HERE += [p for p in sorted(_SRC.glob("*/")) if p.is_dir() and any(p.glob("*.py"))]
# 3.65.0：体检域共置进 subskills/tax-risk/ 后，`python -m pytest tests` 这条路
# 上 import 四引擎也要路径——口径与 scripts/core/tax_srcpath.py 的 subskill_script_dirs()
# 同一式：只挂真放了 .py 的 subskills/<名>/scripts/。
_SUB = _ROOT / "subskills"
if _SUB.is_dir():
    _HERE += [p / "scripts" for p in sorted(_SUB.glob("*/"))
              if (p / "scripts").is_dir() and any((p / "scripts").glob("*.py"))]
for _p in _HERE:
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
