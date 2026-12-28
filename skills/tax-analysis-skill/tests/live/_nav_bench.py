#!/usr/bin/env python3
"""导航等待策略 A/B 实测脚手架（非 pytest 用例；活壳 + 实弹站点）。

用法：python tests/live/_nav_bench.py [keyword]
前提：scripts/shell.py 已开壳（默认 9333），网络可用。

两种口径：
  prod（默认）：直接调生产路径 S._fetch(fn_js, cfg, nav_wait=...)，wait_ms=1000、
    含 WAF/限流冷却重试循环——验证生产行为（行数/状态/总耗时）。
  iso：navigate(wait_ms=0) 隔离导航本身耗时——仅测导航延迟，注意此口径下
    commit 立即发检索会与首页资源加载洪峰撞车，站点限流会拦（已知现象，非缺陷）。
调用间隔 GAP_S 秒，避开站点 3 秒检索间隔限制。
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "search_source"))

import importlib.util                     # noqa: E402
from scripts.fetch import _engine as eng # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "shui5_fetch_bench", ROOT / "search_source" / "shui5" / "fetch.py")
S = importlib.util.module_from_spec(_spec)
sys.modules["shui5_fetch_bench"] = S
_spec.loader.exec_module(S)

KW = sys.argv[1] if len(sys.argv) > 1 else "增值税"
MODE = sys.argv[2] if len(sys.argv) > 2 else "prod"
R = 2      # 每策略正式轮次
GAP_S = 4  # 调用间隔（秒），避开站点检索频控


def _cfg():
    return {"fields": S.SEARCH_FIELDS, "endpoint": S.SEARCH_ENDPOINT,
            "artRe": S.ARTICLE_RE, "site": S.SITE, "sel": S.BODY_SELECTORS,
            "status": S.STATUS_MARK, "tipMax": 300, "maxCont": S.MAX_CONT,
            "wafMarks": list(S.WAF_MARKS), "rateMark": S.RATE_LIMIT_MARK,
            "maxLen": 12000, "kw": KW, "n": 10, "page": 0, "pages": 1}


def bench_prod(nav_wait):
    """生产路径：完整 _fetch（导航+等待+页内取数+冷却重试）。"""
    t0 = time.perf_counter()
    data = S._fetch(S._INP_SEARCH, _cfg(), nav_wait=nav_wait)
    total_ms = round((time.perf_counter() - t0) * 1000)
    return {"nav_ms": None, "total_ms": total_ms,
            "rows": len(data.get("rows") or []), "status": data.get("status")}


def bench_iso(nav_wait):
    """隔离口径：navigate(wait_ms=0) 只测导航延迟（已知 commit 会撞资源洪峰被限流）。"""
    t0 = time.perf_counter()
    eng.navigate(S.SITE, 0, wait_until=nav_wait)
    return {"nav_ms": round((time.perf_counter() - t0) * 1000), "total_ms": None,
            "rows": None, "status": None}


def main():
    bench = bench_prod if MODE == "prod" else bench_iso
    print(f"关键词: {KW}  口径: {MODE}  每策略 {R} 轮  间隔 {GAP_S}s")
    for w in ("commit", "domcontentloaded"):
        try:
            bench(w)  # warmup
            time.sleep(GAP_S)
        except eng.ShellNotReady:
            print(f"[{w}] 壳未就绪，跳过 warmup")
    results = {"commit": [], "domcontentloaded": []}
    for i in range(R):
        for w in ("commit", "domcontentloaded"):
            try:
                r = bench(w)
                results[w].append(r)
                if MODE == "prod":
                    print(f"R{i+1} [{w}] 总耗时 {r['total_ms']}ms  行数 {r['rows']}  "
                          f"status={r['status']}")
                else:
                    print(f"R{i+1} [{w}] 导航 {r['nav_ms']}ms")
            except eng.ShellNotReady as e:
                print(f"R{i+1} [{w}] 壳未就绪: {e}")
                return
            time.sleep(GAP_S)
    for w, rs in results.items():
        if rs and MODE == "prod":
            avg = sum(x["total_ms"] for x in rs) / len(rs)
            ok = sum(1 for x in rs if x["status"] == "ok" and x["rows"] > 0)
            print(f"== {w} 平均总耗时 {avg:.0f}ms  ok {ok}/{len(rs)}")
        elif rs:
            avg = sum(x["nav_ms"] for x in rs) / len(rs)
            print(f"== {w} 平均导航 {avg:.0f}ms")


if __name__ == "__main__":
    main()
