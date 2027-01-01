#!/usr/bin/env python3
"""国家税务总局「我要查」八项服务编排层（chinatax 子域）。

分层：wantcheck_spec.py 站点事实与注册表 / wantcheck_parse.py 纯解析 / 本模块 HTTP 取数与分发。
按官方实际形态分四类承接，不伪造数据、不臆造接口：
  - HTTP/JSON：涉税专业服务机构查询、出口退税率查询；
  - 官方文件实时解析：企业所得税申报事项目录（PDF）、减免税政策代码目录（xlsx，复用 preference.py）；
  - 总局公布栏省级入口清单：纳税信用 A 级名单、重大税收违法案件查询；
  - 客观边界入口：政策法规库（转 flk）、发票查验（验证码人工识读，转 qinvoice.py）。
"""
from __future__ import annotations

import base64
import re
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import wantcheck_parse as P  # noqa: E402
import wantcheck_spec as S  # noqa: E402
from scripts.core._common import FetchError  # noqa: E402


def _http_get(url: str, *, binary: bool = False, referer: str = "", timeout: int = S.TIMEOUT):
    """统一 HTTP 取数；网络故障返回 FetchError，不静默为空。"""
    headers = dict(S.HEADERS)
    if referer:
        headers["Referer"] = referer
    try:
        r = requests.get(url, headers=headers, timeout=timeout)
        r.raise_for_status()
        if binary:
            return r.content
        r.encoding = r.apparent_encoding or "utf-8"
        return r.text
    except (requests.RequestException, ValueError) as exc:
        raise FetchError("network_error", f"GET {url} 失败：{exc}") from exc


def _http_post_json(url: str, data: dict, referer: str) -> dict:
    headers = dict(S.HEADERS, Referer=referer, **{"X-Requested-With": "XMLHttpRequest"})
    try:
        r = requests.post(url, data=data, headers=headers, timeout=S.TIMEOUT)
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError) as exc:
        raise FetchError("network_error", f"POST {url} 失败：{exc}") from exc


def _b64(text: str) -> str:
    return base64.b64encode((text or "").encode("utf-8")).decode("ascii")


def _ok(data: dict, rows: list[dict], provenance: dict, warnings: list | None = None,
        status: str | None = None) -> dict:
    data.update({
        "mode": "wantcheck", "status": status or ("ok" if rows else "empty_confirmed"),
        "confirmed_empty": not rows, "rows": rows, "total": len(rows), "returned": len(rows),
        "provenance": dict(provenance, channel="t1"), "warnings": warnings or [], "errors": [],
    })
    return data


def fetch_index() -> dict:
    """实测总局「我要查」栏目页，核对八项入口与当前注册直链是否一致。"""
    rows = P.parse_index(_http_get(S.INDEX))
    mismatches = [r["name"] for r in rows if not r["matched"]]
    warnings = [{"code": "index_mismatch",
                 "message": "总局栏目页未匹配到：" + "、".join(mismatches) + "；服务注册表仍可用"}] if mismatches else []
    return _ok({"action": "index", "provenance_url": S.INDEX}, rows,
               {"endpoint": S.INDEX}, warnings)


def fetch_province_portal(key: str, region: str = "") -> dict:
    """纳税信用 A 级名单 / 重大税收违法案件查询：实时解析总局公布栏省级入口。"""
    svc = S.SERVICE_BY_KEY[key]
    rows = P.parse_province_portals(_http_get(svc["url"]), svc["url"], kind=key)
    if region:
        rows = [r for r in rows if region in r["region"]]
    return _ok({"action": key, "service": key, "region": region, "boundary": svc["desc"]},
               rows, {"endpoint": svc["url"]})


def _region_code(code: str) -> str:
    """8 位省级行政区划码转 12366 公告栏的 9 位 SSJG（前缀 1）；已 9 位原样保留。"""
    code = (code or "").strip()
    return "1" + code if len(code) == 8 and code.isdigit() else code


def fetch_tax_agent(tab: str = "tsc5", keyword: str = "", org_type: str = "",
                    region: str = "", region_code: str = "", page: int = 1) -> dict:
    """实时查询涉税专业服务机构公告栏（TSC5/纳入监管/失信主体/未登记税务师事务所）。"""
    if tab not in S.TAX_AGENT_TABS:
        raise FetchError("unsupported", f"未知公告栏页签: {tab}，须为 {tuple(S.TAX_AGENT_TABS)} 之一")
    if org_type and org_type not in S.TAX_AGENT_ORG_TYPES:
        raise FetchError("unsupported", f"未知机构类别: {org_type}")
    ssjg = _region_code(region_code)
    if region and not ssjg:
        codes = dict(re.findall(r"province\['(\d{8})'\]\s*=\s*\"([^\"]+)\"", _http_get(S.TAX_AGENT_MAIN)))
        code = next((c for c, name in codes.items() if region in name), "")
        if not code:
            raise FetchError("unsupported", f"未知地区: {region}")
        ssjg = _region_code(code)
    cfg = S.TAX_AGENT_TABS[tab]
    payload = {"fl": cfg["fl"], "jglb": "" if tab == "unregistered" else org_type,
               "info": _b64(keyword), "ssjg": ssjg, "tscdj": cfg["tscdj"],
               "change": "1", "currentPage": str(max(1, page))}
    resp = _http_post_json(S.TAX_AGENT_API, payload, S.TAX_AGENT_MAIN)
    meta = resp.get("data") if isinstance(resp, dict) and isinstance(resp.get("data"), dict) else {}
    return _ok({"action": "tax_agent", "service": "tax_agent", "tab": tab,
                "tab_name": cfg["name"], "keyword": keyword, "org_type": org_type,
                "region": region, "region_code": ssjg, "page": max(1, page),
                "page_size": 15, "site_total": meta.get("maxCount", 0),
                "max_page": meta.get("maxPage", 1)},
               P.parse_tax_agent_rows(resp), {"endpoint": S.TAX_AGENT_API, "page": S.TAX_AGENT_MAIN})


def fetch_export_refund(code: str = "", name: str = "", page: int = 0, pages: int = 1) -> dict:
    """实时查询出口退税率（HTTP JSON，0 基分页，可跨页合并）。"""
    if not code and not name:
        raise FetchError("unsupported", "请提供商品代码（--code）或商品名称（--name）")
    rows, total = [], 0
    start = max(0, page)
    for p in range(start, start + max(1, pages)):
        payload = _http_post_json(S.EXPORT_API,
                                  {"page": str(p), "code": code.strip(), "name": name.strip(), "cPage": ""},
                                  S.EXPORT_PAGE)
        rows.extend(P.parse_refund_rows(payload))
        total = int(payload.get("totalElements") or 0)
        if p + 1 >= int(payload.get("totalPages") or 1):
            break
    return _ok({"action": "export_refund", "service": "export_refund",
                "code": code, "name": name, "page": start, "site_total": total,
                "note": "本模块仅提供出口商品的征税税率和出口退税率查询；出口须遵守国家法律法规及出口贸易管理规定"},
               rows, {"endpoint": S.EXPORT_API, "page": S.EXPORT_PAGE})


def fetch_cit_filing(keyword: str = "", table_no: str = "", section: str = "") -> dict:
    """实时下载并解析官方《企业所得税申报事项目录》PDF。"""
    rows = P.parse_cit_pdf(_http_get(S.CIT_PDF, binary=True))
    if table_no:
        rows = [r for r in rows if r["表号"] == table_no]
    if section:
        rows = [r for r in rows if section in r["章节"]]
    if keyword:
        words = keyword.split()
        rows = [r for r in rows if all(w in r["事项名称"] or w in r["备注"] for w in words)]
    return _ok({"action": "cit_filing", "service": "cit_filing", "keyword": keyword,
                "table_no": table_no, "section": section,
                "note": "事项是否适用及填报口径以目录 PDF 原表与现行申报表为准"},
               rows, {"endpoint": S.CIT_PDF})


def fetch_exemption_codes(keyword: str = "", code: str = "", type_: str = "",
                          status: str = "") -> dict:
    """减免税政策代码目录：复用 preference.py 实时解析，直链兜底。"""
    from preference import parse_xlsx
    from scripts.fetch import _engine as eng
    try:
        from preference import fetch_preference
        data = fetch_preference(keyword=keyword, code=code, type_=type_, status=status)
        if data.get("status") in ("ok", "empty_confirmed") and data.get("rows") is not None:
            return dict(data, action="exemption_codes", service="exemption_codes", mode="wantcheck")
    except (FetchError, eng.ShellNotReady):
        pass
    rows = parse_xlsx(_http_get(S.EXEMPTION_XLSX, binary=True))
    if code:
        rows = [r for r in rows if r["代码"] == code]
    if type_:
        rows = [r for r in rows if type_ in r["收入种类"]]
    if status:
        rows = [r for r in rows if r["status"] == status]
    if keyword:
        words = keyword.split()
        rows = [r for r in rows if all(w in " ".join(str(v) for v in r.values()) for w in words)]
    return _ok({"action": "exemption_codes", "service": "exemption_codes",
                "keyword": keyword, "code": code, "type": type_, "status": status,
                "boundary": "失效条目不得作现行优惠依据；代码引用前须与减免税备案口径核对"},
               rows, {"endpoint": S.EXEMPTION_XLSX})


def _boundary(key: str, status: str = "ok") -> dict:
    svc = S.SERVICE_BY_KEY[key]
    row = dict(svc, uid=f"chinatax:wantcheck:{key}", source=S.SOURCE,
               authority_tier=S.TIER, title=svc["name"])
    if key == "policy":
        row["note"] = "实时文件检索由 search_source/flk/fetch.py 承接，非本模块直接抓取"
    else:
        row["note"] = ("需发票号码/开票日期/不含税金额与图形验证码；验证码须人工输入，由 qinvoice.py verify 承接")
    extra = ({"boundary": "验证码需人工读取；每份发票每天最多查验 5 次，当日票当日可查，可查最近 5 年"}
             if key == "invoice" else {})
    return _ok(dict({"action": key, "service": key}, **extra), [row],
               {"endpoint": svc["url"]}, status=status)


# 纯边界入口（无需 HTTP）与需实时取数服务的单一分发表
_BOUNDARY = {"policy": "ok", "invoice": "needs_human"}
_FETCHERS = {
    "credit_a": lambda **kw: fetch_province_portal("credit_a", kw.get("region", "")),
    "major_violation": lambda **kw: fetch_province_portal("major_violation", kw.get("region", "")),
    "tax_agent": lambda **kw: fetch_tax_agent(tab=kw.get("tab", "tsc5"), keyword=kw.get("keyword", ""),
                                              org_type=kw.get("org_type", ""), region=kw.get("region", ""),
                                              region_code=kw.get("region_code", ""), page=int(kw.get("page", 1))),
    "export_refund": lambda **kw: fetch_export_refund(code=kw.get("code", ""), name=kw.get("name", ""),
                                                      page=int(kw.get("page", 0)), pages=int(kw.get("pages", 1))),
    "cit_filing": lambda **kw: fetch_cit_filing(keyword=kw.get("keyword", ""), table_no=kw.get("table_no", ""),
                                                section=kw.get("section", "")),
    "exemption_codes": lambda **kw: fetch_exemption_codes(keyword=kw.get("keyword", ""), code=kw.get("code", ""),
                                                          type_=kw.get("type", ""), status=kw.get("status", "")),
}


def fetch_service(key: str, **kwargs) -> dict:
    """按「我要查」服务键统一分发。"""
    if key not in S.SERVICE_BY_KEY:
        raise FetchError("unsupported", f"未知「我要查」服务: {key}，须为 {S.SERVICE_KEYS} 之一")
    if key in _BOUNDARY:
        return _boundary(key, _BOUNDARY[key])
    return _FETCHERS[key](**kwargs)
