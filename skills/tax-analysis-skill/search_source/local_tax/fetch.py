#!/usr/bin/env python3
"""广东省税务局政策法规库实时检索（纯 HTTP，search5 同族接口，不建索引与缓存）。

六源之外的备用源：聚焦广东本地征管口径（土地增值税清算管理办法、增值税申报试点、
进项税核定扣除标准等），比全国性政策更贴近广东日常申报。单源精查可选，默认聚合不含。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.core._common import FetchError, canonical_status, clean_date, fail, finalize, setup_stdio # noqa: E402

SOURCE = "local_tax"
TIER = "T1"
PROVINCE = "guangdong"
HOST = "https://guangdong.chinatax.gov.cn"
_TAG = re.compile(r"<[^>]+>")
_CODE = re.compile(r"bm\d{8}")


def _get(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def parse_row(raw: dict) -> dict:
    """search5 行 → 统一结果行（去高亮标签、补 province 与权威层、日期与时效归口底座）。"""
    def g(*keys):
        for k in keys:
            if raw.get(k):
                return str(raw[k])
        return ""
    title = _TAG.sub("", g("title")).strip()
    raw_url = _TAG.sub("", g("url")).strip()
    url = urllib.parse.urljoin(HOST, raw_url) if raw_url else ""
    status_raw = g("xxgk_aging", "aging")
    return {
        "source": SOURCE, "authority_tier": TIER, "province": PROVINCE,
        "title": title, "url": url, "doc_no": g("docNo", "doc_no", "wenhao"),
        "date": clean_date(g("cwrq", "pubDate", "publishDate"), require_full=True),
        "status_raw": status_raw, "status": canonical_status(status_raw),
        "snippet": _TAG.sub("", g("summary", "content")).strip()[:300],
        "labels": [x for x in _TAG.sub("", g("xxgk_labels")).split(",") if x],
    }


def search(keyword: str, timeout: int = 15) -> dict:
    """广东 search5 同族：首页提取 siteCode → search5/search/s 取该省政策法规库。

    仅广东实证可纯 HTTP 解析（各省检索系统异构，其余省不在此源覆盖）；
    首页 siteCode 缺失或接口异常如实 unsupported / network_error，不伪造结果。"""
    try:
        code = _CODE.search(_get(HOST, timeout))
        if not code:
            raise FetchError("unsupported", "广东省税务局首页未提供统一检索接口（search5 同族）")
        p = urllib.parse.urlencode({
            "siteCode": code.group(0), "searchWord": keyword,
            "pageNum": "0", "pageSize": "50", "label": "", "column": "", "orderBy": "1",
        })
        j = json.loads(_get(f"{HOST}/search5/search/s?{p}", timeout))
    except FetchError:
        raise
    except (OSError, ValueError, TimeoutError) as e:
        raise FetchError("network_error", f"广东省税务局取数失败：{e}")
    sa = (j.get("searchResultAll") or {})
    rows = [parse_row(x) for x in (sa.get("searchTotal") or [])]
    rows = [r for r in rows if r["title"] and r["url"]]
    return {"mode": "search", "source": SOURCE, "keyword": keyword, "province": PROVINCE,
            "status": "ok" if rows else "empty_confirmed", "confirmed_empty": not rows,
            "rows": rows, "total": int(sa.get("total") or len(rows)), "returned": len(rows),
            "warnings": [], "errors": []}


def main() -> None:
    setup_stdio()
    ap = argparse.ArgumentParser(description="广东省税务局政策法规库实时检索")
    ap.add_argument("--session", default="tax")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("search")
    s.add_argument("keyword")
    ns = ap.parse_args()
    out = ns.out
    try:
        data = search(ns.keyword)
    except FetchError as exc:
        raise SystemExit(fail(SOURCE, ns.mode, out, exc.status, exc.message, exc.detail, TIER))
    raise SystemExit(finalize(data, SOURCE, ns.mode, out=out, authority_tier=TIER,
                              summary_keys=("province", "total")))


if __name__ == "__main__":
    main()
