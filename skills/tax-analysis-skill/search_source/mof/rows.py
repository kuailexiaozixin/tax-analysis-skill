"""财政部搜索响应的 Python 行转换。"""

from __future__ import annotations

import re


def parse_mof_row(url: str, title: str, snippet: str = "") -> dict:
    """与 mof/fetch.py::normRow 字段对齐。"""
    m = re.search(r"/t(\d{4})(\d{2})(\d{2})_(\d+)\.htm", url)
    date = f"{m[1]}-{m[2]}-{m[3]}" if m else ""
    ident = (m[1] + m[2] + m[3] + "_" + m[4]) if m else url
    dept = "关税司" if "gss.mof.gov.cn" in url else ("税政司" if "szs.mof.gov.cn" in url else "")
    src_type = "interpretation" if "zhengcejiedu" in url else ("policy_document" if "zhengcefabu" in url else "news")
    return {
        "uid": "mof:" + ident, "source": "mof", "source_type": src_type,
        "authority_tier": "T1", "title": title, "doc_no": "", "date": date,
        "status_raw": "", "status": "unknown", "snippet": snippet[:180],
        "url": url, "department": dept,
    }
