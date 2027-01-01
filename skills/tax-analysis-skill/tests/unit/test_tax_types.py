#!/usr/bin/env python3
"""税种别名归一：最长别名匹配、母法与优先级、机械契约。

税种别名表与归一函数已并入 scripts/aggregate/classify.py（唯一入口），本测试据实指向合并后模块。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("classify_tt", ROOT / "scripts" / "aggregate" / "classify.py")
T = importlib.util.module_from_spec(spec)
sys.modules["classify_tt"] = T
spec.loader.exec_module(T)


def test_alias_resolution():
    assert T.resolve_tax_type("留抵退税")["type"] == "增值税"
    assert T.resolve_tax_type("金税四期")["type"] == "税收征管"
    assert T.resolve_tax_type("加计扣除")["type"] == "企业所得税"
    assert T.resolve_tax_type("专项附加扣除")["type"] == "个人所得税"


def test_longest_match_wins():
    # "增值税专用发票" 比 "增值税" 长，但都归一到增值税；matched_alias 应为最长
    r = T.resolve_tax_type("增值税专用发票抵扣")
    assert r["type"] == "增值税"
    assert r["matched_alias"] == "增值税专用发票"


def test_no_match_returns_none():
    assert T.resolve_tax_type("完全无关的问法") is None
    assert T.resolve_tax_type("") is None


def test_vehicle_purchase_is_independent():
    # 车辆购置税应为独立税种，不并入车船税
    assert T.resolve_tax_type("车辆购置税")["type"] == "车辆购置税"


def test_every_type_has_metadata():
    for name, info in T.TAX_TYPES.items():
        assert info["aliases"], f"{name} 缺别名"
        assert "priority" in info and isinstance(info["priority"], int)
        assert "parent_law" in info


def test_statutory_taxes_fully_covered():
    """我国现行 18 个法定税种全部在册：耕地占用税/船舶吨税/烟叶税补全。"""
    for name in ("耕地占用税", "船舶吨税", "烟叶税"):
        r = T.resolve_tax_type(name)
        assert r and r["type"] == name, name + " 未注册为税种"
        assert r["parent_law"], name + " 缺母法"
