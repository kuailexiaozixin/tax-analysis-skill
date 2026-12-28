"""国家税务总局搜索响应的 Python 行转换。"""

from __future__ import annotations

import re

from scripts.core.normalize import DOC_NUM_RE, canonical_status, clean_date, strip_search_tags

def _arr(v) -> list[str]:
    if isinstance(v, list):
        return [str(x) for x in v if x]
    return [str(v).strip()] if v and str(v).strip() else []


def parse_chinatax_row(x: dict, label: str = "") -> dict:
    """与 chinatax/js_templates.py::mkRow 的行字段对齐（纯 Python 等价实现）。"""
    url = str(x.get("url") or x.get("address") or x.get("snapshotUrl") or "")
    ident = str(x.get("id") or url or "")
    aging = str(x.get("xxgk_aging") or "").strip()
    gov = x.get("govDoc") if isinstance(x.get("govDoc"), dict) else {}
    candidates = (gov.get("docNum"), gov.get("docNo"), x.get("xxgk_docNo"), x.get("docNum"))
    doc_no = next(filter(None, (str(value or "").strip() for value in candidates)), "")
    title = re.sub(r"\s+", " ", strip_search_tags(x.get("title")).strip())
    snippet_text = x.get("shortContent") or x.get("content") or x.get("abstracts")
    snippet = re.sub(r"\s+", " ", strip_search_tags(snippet_text).strip())
    doc_num = doc_no
    if not doc_num:
        match = DOC_NUM_RE.search(title + " " + snippet)
        doc_num = re.sub(r"\s+", "", match.group()) if match else ""
    return {
        "uid": "chinatax:" + ident.split("_")[0],
        "source": "chinatax", "source_type": "regulation", "authority_tier": "T1",
        "title": title, "doc_no": doc_no, "doc_no_norm": doc_no, "doc_num": doc_num,
        "date": clean_date(x.get("cwrq") or x.get("pubDate")),
        "status_raw": aging, "status": canonical_status(aging),
        "labels": _arr(x.get("xxgk_labels") or label),
        "column": str(x.get("column") or "").strip(),
        "tax_types": _arr(x.get("xxgk_son_taxPolicy")),
        "effect_level": str(x.get("xxgk_effectLevel") or "").strip(),
        "snippet": snippet[:300], "url": url,
        "department": str(x.get("siteName") or "").strip(),
    }
