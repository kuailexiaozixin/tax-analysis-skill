#!/usr/bin/env python3
"""真机冒烟（需先开壳）：各源以「增值税」检索，断言信封与逐行字段契约。

用法：
  python scripts/shell.py "https://www.shui5.cn/" --port 9333 &   # 先开壳
  python tests/live/smoke_integration.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.core._common import SOURCES as _SOURCE_REGISTRY # noqa: E402

PY = sys.executable
SOURCES = [k for k, v in _SOURCE_REGISTRY.items() if v.default_aggregate]
DATE_FROM = "2024-01-01"


def _run_fetch(script, *args):
    """执行一次取数并从 --out 落盘读回完整 JSON（stdout 仅含摘要）。"""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        tmp = f.name
    try:
        r = subprocess.run([PY, str(script), "--out", tmp, *args],
                           capture_output=True, text=True, timeout=120)
        data = json.loads(Path(tmp).read_text(encoding="utf-8")) if Path(tmp).exists() else None
        return r.returncode, data
    finally:
        Path(tmp).unlink(missing_ok=True)


def _check_rows(rows, source):
    """逐行字段契约：标题非空、链接字段存在、日期字段存在（命名按源约定）。"""
    if not isinstance(rows, list) or not rows:
        return f"{source}: rows 非列表或为空"
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            return f"{source} 第{i}行非对象"
        if not str(row.get("title") or "").strip():
            return f"{source} 第{i}行缺 title"
        if not any(row.get(k) for k in ("url", "detailUrl", "bbbs")):
            return f"{source} 第{i}行缺链接字段"
        if not any(row.get(k) for k in ("date", "publishDate")):
            return f"{source} 第{i}行缺日期字段"
    return ""


def main():
    ok = 0
    for s in SOURCES:
        p = ROOT / "search_source" / s / "fetch.py"
        try:
            rc, d = _run_fetch(p, "search", "增值税")
            status = (d or {}).get("status", "ok" if rc == 0 else "error")
            good = rc in (0, 2) and status in ("ok", "empty_confirmed", "partial")
            rows = (d or {}).get("rows", [])
            count = len(rows) if isinstance(rows, list) else rows
            err = _check_rows(rows, s) if good else ""
            if err:
                good = False
            print(f"{s}: {'OK' if good else 'FAIL'} status={status} rows={count}"
                  + (f" ({err})" if err else ""))
            ok += good
        except Exception as e:
            print(f"{s}: FAIL 异常 {type(e).__name__}: {str(e)[:80]}")

    # flk 日期区间真机校验
    try:
        rc, d = _run_fetch(ROOT / "search_source" / "flk" / "fetch.py",
                           "search", "增值税", "--from", DATE_FROM)
        rows = (d or {}).get("rows", [])
        bad = [r.get("publishDate") for r in rows
               if isinstance(r, dict) and r.get("publishDate")
               and str(r["publishDate"]) < DATE_FROM]
        good = bool(rc == 0 and isinstance(rows, list) and rows and not bad)
        print(f"flk --from {DATE_FROM}: {'OK' if good else 'FAIL'} rows={len(rows)} out_of_range={len(bad)}")
        ok += good
    except Exception as e:
        print(f"flk --from: FAIL 异常 {type(e).__name__}: {str(e)[:80]}")

    total = len(SOURCES) + 1
    print(f"健康项: {ok}/{total}")
    sys.exit(0 if ok == total else 1)


if __name__ == "__main__":
    main()
