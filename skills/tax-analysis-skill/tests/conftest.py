#!/usr/bin/env python3
"""pytest 会话级隔离：临时根固定到项目 tests/.pytest_tmp。

原因：Windows 上所有项目共用 %TEMP%\\pytest-of-<user>，pytest 收尾会清理该根下
历次运行残留；若同机其他项目遗留成百上千个临时文件，批量删除会被安全策略拦截，
导致 pytest 退出码非零、门禁误判失败。固定到项目内后只清理本项目的少量目录。
"""
from __future__ import annotations

from pathlib import Path

import pytest

PROJECT_TMP = Path(__file__).resolve().parent / ".pytest_tmp"

# 允许测试间共享 fakes.py 等公共测试设施；底座一律经 scripts. 包导入，
# 故只注入项目根（scripts/ 目录本身不再入 sys.path，杜绝双份模块对象）。
import sys
for _p in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[1]):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    if not config.option.basetemp:
        import uuid
        config.option.basetemp = str(PROJECT_TMP / ("session_" + uuid.uuid4().hex[:8]))
    Path(config.option.basetemp).mkdir(parents=True, exist_ok=True)


@pytest.fixture(autouse=True)
def _restore_interpreter_state():
    """每测试前后快照/还原 sys.modules 与 sys.path，消除测试间顺序依赖。"""
    import sys
    mods = dict(sys.modules)
    path = list(sys.path)
    yield
    for key in list(sys.modules):
        if key not in mods:
            del sys.modules[key]
        elif sys.modules[key] is not mods[key]:
            sys.modules[key] = mods[key]
    sys.path[:] = path
