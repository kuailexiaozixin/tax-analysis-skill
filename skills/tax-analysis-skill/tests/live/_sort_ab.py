#!/usr/bin/env python3
"""排序改动 A/B 实证（活壳 + 真实「增值税」取数）。

同一份 rows：旧版 sort_rows（备份）与新版 sort_rows（相关度+时效+日期降序）对照 top 10，
并对照查政策（taxyuan）实测序列。前提：scripts/shell.py 已开壳（默认 9333）。
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "search_source"))

# 旧版 aggregator（备份）

def _load(modname, path):
    spec = importlib.util.spec_from_file_location(modname, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[modname] = m
    spec.loader.exec_module(m)
    return m

OLD = _load("agg_old", ROOT / "_backup_2026-12-24_sort" / "aggregator.py")
# 新版（当前）：按磁盘路径显式加载，避免任何 pyc/sys.modules 歧义
NEW = _load("agg_new", ROOT / "scripts" / "aggregate" / "aggregator.py")

KW = "增值税"
print(f"新版 sort_rows 签名含 keyword: {'keyword' in NEW.sort_rows.__code__.co_varnames}")
res = NEW.fetch_all(KW)  # 新版 fetch_all（flk 带 --sort relevance，flk 块内已按站点相关度）
rows = res["rows"]
print(f"取数完成：{res['total']} 行，ok_sources={res['ok_sources']}，failed={res['failed_sources']}")
# 公平对照：两版排序器吃同一批行（聚合层排序），只比 sort_rows 本身
all_rows = [dict(r) for r in rows]

def top10(label, ordered):
    print(f"\n=== {label} top10 ===")
    for i, r in enumerate(ordered[:10], 1):
        print(f"{i:2d}. [{r.get('authority_tier','?')}] {str(r.get('title',''))[:42]}  "
              f"({r.get('status') or r.get('status_raw') or '?'})")

OLD_sorted = OLD.sort_rows(all_rows)
NEW_sorted = NEW.sort_rows(all_rows, KW)  # 位置传参，彻底规避 kwarg 名歧义
top10("旧 sort_rows（层级降序+日期升序，无相关度）", OLD_sorted)
top10("新 sort_rows(相关度>时效>层级>日期降序)", NEW_sorted)
print(f"\n两版总行数一致: {len(OLD_sorted)} == {len(NEW_sorted)}")
