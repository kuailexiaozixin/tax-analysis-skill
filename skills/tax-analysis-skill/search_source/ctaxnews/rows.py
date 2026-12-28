"""中国税务报搜索响应的 Python 行转换。"""

from __future__ import annotations

import re

from scripts.core.normalize import canonical_status, clean_date, strip_search_tags, title_status_marker

def parse_ctaxnews_row(x: dict) -> dict:
    """与 ctaxnews/fetch.py::mkRow 字段对齐。"""
    title = re.sub(r"\s+", " ", strip_search_tags(x.get("title")).strip())
    snippet_text = x.get("enpcontent") or x.get("Abstract")
    snippet = re.sub(r"\s+", " ", strip_search_tags(snippet_text).strip())[:300]
    aid = str(x.get("articleid") or "").strip()
    url = str(x.get("url") or x.get("urlpad") or "").strip()
    node = str(x.get("nodesearchname") or "")
    status_raw = title_status_marker(title)
    return {
        "uid": "ctaxnews:" + (aid or url),
        "source": "ctaxnews", "source_type": "regulation" if "/law/" in url else "practice",
        "authority_tier": "T2", "title": title,
        "doc_no": str(x.get("subtitle") or "").strip(),
        "date": clean_date(x.get("date") or x.get("author")),
        "issuer": str(x.get("introtitle") or "").strip(),
        "status_raw": status_raw, "status": canonical_status(status_raw),
        "column": node, "source_name": str(x.get("sourcename") or "").strip(),
        "snippet": snippet, "summary": snippet[:200], "url": url,
    }
