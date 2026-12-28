"""国家法律法规数据库的搜索行与时效代码，供 HTTP 和源 CLI 共用。"""

from __future__ import annotations

from scripts.core.normalize import canonical_status, clean_date, strip_search_tags, title_status_marker

SITE = "https://flk.npc.gov.cn"
_STATUS_CODES = {
    "1": ("repealed", "已废止"),
    "2": ("revised", "已修改"),
    "3": ("valid", "现行有效"),
    "4": ("not_yet_effective", "尚未生效"),
}
STATUS_MAP = {code: status for code, (status, _) in _STATUS_CODES.items()}
STATUS_CODE_MAP = {label: code for code, (_, label) in _STATUS_CODES.items()}
STATUS_CODE_MAP["有效"] = STATUS_CODE_MAP["现行有效"]
FLK_STATUS_CODE = {status: code for code, status in STATUS_MAP.items()}


def parse_flk_row(x: dict) -> dict:
    """以站点状态码为先，保留上游原文；空状态时才读取显式标题标记。"""
    bbbs = str(x.get("bbbs") or "")
    title = strip_search_tags(x.get("title")).strip()
    code_value = x.get("sxx")
    code = "" if code_value is None else str(code_value).strip()
    raw = str(x.get("sxxName") or "").strip()
    if not code and not raw:
        raw = title_status_marker(title)
    if code in _STATUS_CODES:
        status, label = _STATUS_CODES[code]
        raw = raw or label
    else:
        status = canonical_status(raw)
    published = str(x.get("gbrq") or "")
    effective = str(x.get("sxrq") or "")
    detail = f"{SITE}/detail.html?id={bbbs}"
    return {
        "title": title, "bbbs": bbbs, "detailUrl": detail, "url": detail,
        "status": status, "status_raw": raw,
        "publishDate": clean_date(published), "effectiveDate": clean_date(effective),
        "publishDate_raw": published, "effectiveDate_raw": effective,
        "lawType": str(x.get("flxz") or ""), "authority": str(x.get("zdjgName") or ""),
        "score": x.get("score"), "source": "flk", "authority_tier": "T1",
    }