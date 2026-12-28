#!/usr/bin/env python3
"""取数/结果层辅助归一：税种别名表与最长别名匹配。

问题性质判定已改为按 references/阶段一-判定问题性质与明确检索词.md 作语义分析，
本脚本不承担判定入口；仅提供税种别名归一的单一修改源，供 web/config/catalog.py
（税种筛选项）、web/core/filters.py（税种筛选）与 web/core/service.py（结果税种归一）
消费，--resolve 子命令供复核。时效词汇归一统一见 _common.py::canonical_status。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# 税种 → 别名表 / 母法 / 优先级（原 tax_types.py 并入，单一修改源、可 grep）。
# 别名包含匹配，命中多个取最长者。
TAX_TYPES = {
    "增值税": {"aliases": ["增值税专用发票", "增值税普通发票", "增值税", "VAT", "进项税", "销项税", "留抵退税"], "parent_law": "中华人民共和国增值税法", "priority": 1},
    "消费税": {"aliases": ["消费税", "卷烟", "成品油", "汽车消费税"], "parent_law": "中华人民共和国消费税法", "priority": 2},
    "关税": {"aliases": ["关税", "进出口税", "反倾销税", "保税", "海关"], "parent_law": "中华人民共和国关税法", "priority": 3},
    "企业所得税": {"aliases": ["企业所得税", "应税所得", "税前扣除", "加计扣除", "高新技术企业", "小微企业", "西部大开发"], "parent_law": "中华人民共和国企业所得税法", "priority": 1},
    "个人所得税": {"aliases": ["个人所得税", "专项附加扣除", "综合所得", "年度汇算", "劳务报酬", "经营所得"], "parent_law": "中华人民共和国个人所得税法", "priority": 1},
    "房产税": {"aliases": ["房产税", "房地产税", "房屋租赁税"], "parent_law": "中华人民共和国房产税暂行条例", "priority": 4},
    "土地增值税": {"aliases": ["土地增值税", "土增税", "清算"], "parent_law": "中华人民共和国土地增值税暂行条例", "priority": 4},
    "契税": {"aliases": ["契税", "不动产登记"], "parent_law": "中华人民共和国契税法", "priority": 4},
    "城镇土地使用税": {"aliases": ["城镇土地使用税", "土地使用税"], "parent_law": "中华人民共和国城镇土地使用税暂行条例", "priority": 4},
    "车船税": {"aliases": ["车船税"], "parent_law": "中华人民共和国车船税法", "priority": 5},
    "车辆购置税": {"aliases": ["车辆购置税"], "parent_law": "中华人民共和国车辆购置税法", "priority": 5},
    "印花税": {"aliases": ["印花税", "合同印花税", "账簿印花税"], "parent_law": "中华人民共和国印花税法", "priority": 4},
    "城市维护建设税": {"aliases": ["城市维护建设税", "城建税", "教育费附加", "地方教育附加"], "parent_law": "中华人民共和国城市维护建设税法", "priority": 4},
    "资源税": {"aliases": ["资源税", "水资源税", "矿产资源税"], "parent_law": "中华人民共和国资源税法", "priority": 4},
    "环境保护税": {"aliases": ["环境保护税", "环保税", "排污税"], "parent_law": "中华人民共和国环境保护税法", "priority": 4},
    "税收征管": {"aliases": ["税收征收管理", "税务登记", "纳税申报", "发票管理", "税务稽查", "金税四期", "发票"], "parent_law": "中华人民共和国税收征收管理法", "priority": 1},
    "税收优惠": {"aliases": ["税收优惠", "减免税", "即征即退", "先征后退", "退税", "免税"], "parent_law": None, "priority": 1},
}


def resolve_tax_type(query: str) -> dict | None:
    """最长别名包含匹配：命中多个取最长别名对应的税种。"""
    q = (query or "").strip()
    best, best_len = None, 0
    for tax_type, info in TAX_TYPES.items():
        for alias in info["aliases"]:
            if alias in q and len(alias) > best_len:
                best = {"type": tax_type, "matched_alias": alias,
                        "aliases": info["aliases"], "parent_law": info["parent_law"],
                        "priority": info["priority"]}
                best_len = len(alias)
    return best


def main() -> None:
    ap = argparse.ArgumentParser(description="税种别名归一辅助（--resolve 输出 JSON）")
    ap.add_argument("--resolve", required=True, metavar="QUERY",
                    help="仅做税种别名归一：输出 resolve_tax_type(QUERY) 的 JSON，未命中为 null")
    ns = ap.parse_args()
    print(json.dumps(resolve_tax_type(ns.resolve), ensure_ascii=False))


if __name__ == "__main__":
    main()
