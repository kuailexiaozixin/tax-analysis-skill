#!/usr/bin/env python3
"""「我要查」八项服务真机冒烟（纯 HTTP，无需开壳）。

用法：python tests/live/smoke_wantcheck.py
逐项断言统一信封、状态与关键业务字段，不落盘缓存。
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
FETCH = ROOT / "search_source" / "chinatax" / "fetch.py"

CASES = [
    (["wantcheck", "index"], 0, lambda d: len(d.get("rows", [])) == 8
     and all(r.get("matched") for r in d["rows"])),
    (["wantcheck", "policy"], 0, lambda d: d["rows"][0]["url"] == "https://fgk.chinatax.gov.cn"),
    (["wantcheck", "invoice"], 4, lambda d: d["status"] == "needs_human"
     and "验证码" in d["boundary"]),
    (["wantcheck", "credit_a", "--region", "广东"], 0, lambda d: len(d["rows"]) == 1
     and d["rows"][0]["url"].startswith("https://")),
    (["wantcheck", "major_violation", "--region", "广东"], 0, lambda d: len(d["rows"]) == 1
     and d["rows"][0]["url"].startswith("http")),
    (["wantcheck", "tax_agent", "--keyword", "税务师事务所"], 0, lambda d: len(d["rows"]) == 15
     and all(r.get("机构名称") and r.get("url") for r in d["rows"])),
    (["wantcheck", "export_refund", "--name", "野马"], 0, lambda d: len(d["rows"]) >= 4
     and all(r.get("商品编码") and r.get("增值税退税率") != "" for r in d["rows"])),
    (["wantcheck", "cit_filing", "--keyword", "小型微利"], 0, lambda d: len(d["rows"]) == 1
     and d["rows"][0]["预缴"] is True and d["rows"][0]["汇缴"] is True),
    (["wantcheck", "exemption_codes", "小微企业", "--status", "有效"], 0,
     lambda d: len(d["rows"]) > 0 and all(r.get("代码") and r["status"] == "有效" for r in d["rows"])),
    (["wantcheck", "cit_filing", "--table-no", "7"], 0,
     lambda d: len(d["rows"]) == 39 and all(r["事项名称"] and len(r["事项名称"]) >= 4 for r in d["rows"])),
]


def main() -> int:
    ok = 0
    for args, expect_rc, check in CASES:
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
                tmp = f.name
            try:
                r = subprocess.run([PY, str(FETCH), "--out", tmp, *args],
                                   capture_output=True, text=True, timeout=120)
                data = json.loads(Path(tmp).read_text(encoding="utf-8"))
            finally:
                Path(tmp).unlink(missing_ok=True)
            good = r.returncode == expect_rc and check(data)
            print(f"wantcheck {' '.join(args)}: {'OK' if good else 'FAIL'} "
                  f"rc={r.returncode} rows={len(data.get('rows', []))}")
            ok += good
        except Exception as e:
            print(f"wantcheck {' '.join(args)}: FAIL {type(e).__name__}: {str(e)[:100]}")
    print(f"健康项: {ok}/{len(CASES)}")
    return 0 if ok == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
