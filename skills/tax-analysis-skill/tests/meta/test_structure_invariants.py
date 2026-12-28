#!/usr/bin/env python3
"""结构不变量元测试：守卫 tests/ 五层布局与 web/ 三层包不被未来回归打回扁平结构。

关注点：
- tests/：unit/source/runtime/web/meta 五层 + 顶层共享设施（conftest/fakes/browser/live）；
- 任一 test_*.py 回到 tests/ 顶层即视为结构漂移（发现层已保证顶层无 test_*，本测试
  把「不变量」从发现配置固化成可自检契约，变异即红）。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))

LAYER_DIRS = ("unit", "source", "runtime", "web", "meta")
TOP_SHARED = {"conftest.py", "fakes.py", "browser", "live"}


def test_tests_tree_is_five_layered():
    t = ROOT / "tests"
    for name in LAYER_DIRS:
        d = t / name
        assert d.is_dir(), f"缺少测试层目录 {name}/"
        assert any(d.glob("test_*.py")), f"{name}/ 无测试文件（空层视为漂移）"
    for p in t.glob("test_*.py"):
        assert False, f"test_*.py 不得留在 tests/ 顶层：{p.name}"


def test_every_test_file_lives_in_a_layer():
    t = ROOT / "tests"
    stray = [p for p in t.glob("test_*.py")]
    assert not stray, f"tests/ 顶层散落测试：{sorted(p.name for p in stray)}"


def test_web_three_layer_packages_exist():
    w = ROOT / "web"
    for sub in ("config", "core", "ui", "ui/blocks"):
        d = w / sub
        assert d.is_dir(), f"web/{sub}/ 缺失（三层结构漂移）"
        assert (d / "__init__.py").is_file(), f"web/{sub}/ 缺 __init__.py"
    for top in ("app.py", "main.py", "launcher.py", "bootstrap.py"):
        assert (w / top).is_file(), f"web/{top} 入口文件缺失"


def test_no_legacy_web_subpackage_paths_referenced():
    """web/ 内部与 tests/ 不得再引用已删除的 *_parts 旧子包。"""
    pats = ("formatter_parts", "service_parts", "views_parts")
    offenders = []
    for p in list((ROOT / "web").rglob("*.py")) + list((ROOT / "tests").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        # 仅 web/__init__.py 允许出现历史别名注册（故意保留供旧 import 解析）
        if p == ROOT / "web" / "__init__.py":
            continue
        for pat in pats:
            if re.search(rf"from\s+web\.{pat}|web\.{pat}\.", text):
                offenders.append(f"{p.relative_to(ROOT)}: {pat}")
    assert not offenders, "旧 *_parts 路径仍被引用：" + "; ".join(offenders)


def test_pytest_ini_lives_inside_tests_not_skill_root():
    """运行层配置归 tests/，技能根目录不放 conftest.py / pytest.ini（路径锚定改由 tests/pytest.ini 承担）。"""
    assert (ROOT / "tests" / "pytest.ini").is_file(), "tests/pytest.ini 缺失（运行层配置漂移）"
    assert not (ROOT / "pytest.ini").exists(), "pytest.ini 不得放回技能根目录"
    assert not (ROOT / "conftest.py").exists(), "conftest.py 不得放回技能根目录"
