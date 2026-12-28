#!/usr/bin/env python3
"""国家税务总局「税收条约」专栏取数工具（chinatax 源适配层内）。

定位：不新增适配源，复用 chinatax 现有 CDP 底座（scripts/fetch/_engine.py）与
统一信封（scripts/core/_common.py），把总局「税收条约」专栏这一此前落在检索
盲区的官方一手页面变成结构化、可核验的数据。

覆盖专栏四层闭环：
  1. 文本层  「税收条约」专栏首页的三张表 + 一览表（多边条约 / 避免双重征税协定 /
             港澳安排 / 台湾协议 / 情报交换 / 国际运输空运与海运），含签署、生效、
             执行三列日期；每个国家行直链到国家专属「整套文件包」页（协定中英文
             正文、议定书、换函、谅解备忘录、MLI 整合文本 PDF）。
  2. 时效层  政策法规库生效执行公告（复用 chinatax 主检索与正文读取），自动抽取
             签署日 / 国内法律程序完成日 / 生效日 / 执行适用年度日期链。
  3. 修订层  国家专属页中的「公约（MLI）与协定整合文本」按名称识别并显式标注
             authenticity=reference_only（仅供参考、不具法律效力），与作准文本区分。
  4. 口径层  35 号公告协定待遇办法、2025 年第 4 号税收居民身份证明、56/31 号
             相互协商程序、国别投资税收指南、税路通税讯等配套入口直链。

日期与效力纪律：
  - 签署 ≠ 生效 ≠ 执行：三列日期分别落 date_signed / date_effective /
    date_applicable，raw 字段保留分列双方或分税种的原始表述；status 由
    treaty_stage 保守映射，仅签署不判为有效。
  - 作准文本 ≠ 整合文本：整合文本一律标 reference_only，不得直接作结论依据。
"""
from __future__ import annotations

import re
import sys
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.fetch import _engine as eng  # noqa: E402
from scripts.core.normalize import clean_date, strip_search_tags  # noqa: E402
from scripts.core._common import FetchError  # noqa: E402

SOURCE = "chinatax"
TIER = "T1"

# 站点入口配置（站点改版时集中调整本配置区）
WWW = "https://www.chinatax.gov.cn"
TREATY_COLUMN = WWW + "/n810341/n810770/common_list_ssty.html"
TREATY_EN = WWW + "/eng/c101276/c101732/c5161345/content.html"
SHUILU_COLUMN = WWW + "/chinatax/n810219/n810744/n1671176/index.html"
GUIDE_COLUMN = WWW + "/chinatax/c102035/gbtzsszn.html"
NEWS_COLUMN = WWW + "/chinatax/c102515/qgsx.html"
FOREIGN_MINISTRY = "https://www.mfa.gov.cn"

PORTALS = [
    {"key": "treaty_column", "name": "税收条约专栏（主入口）", "url": TREATY_COLUMN,
     "use": "三张表+一览表、国家整套文件包、MLI 整合文本"},
    {"key": "shuilu", "name": "税路通·税收服务“一带一路”专栏首页", "url": SHUILU_COLUMN,
     "use": "国别投资税收指南、跨境纳税人税收指引、全球税讯、常见问题解答、海外案例"},
    {"key": "treaty_en", "name": "英文版 Tax Treaties", "url": TREATY_EN,
     "use": "英文版协定一览表与更新日期，用于中英文版本交叉核对"},
    {"key": "country_guides", "name": "国别（地区）投资税收指南", "url": GUIDE_COLUMN,
     "use": "东道国税制 + 两国协定 + 相互协商程序"},
    {"key": "global_news", "name": "税路通·全球税讯", "url": NEWS_COLUMN,
     "use": "国际税收动态更新"},
    {"key": "mfa_treaties", "name": "外交部「资料→条约文件→条约情况」", "url": FOREIGN_MINISTRY,
     "use": "年度双边条约一览表与部分早期协定/议定书全文，作准文本说明"},
]

# 国家专属页 PDF 文件包分类规则（按锚文本判定，顺序敏感：整合文本优先于协定正文）
_PDF_KINDS = (
    ("synthesised", re.compile(r"整合文本|synthesi[sz]ed|mli\s+and", re.I)),
    ("protocol", re.compile(r"议定书|protocol", re.I)),
    ("mou", re.compile(r"谅解备忘录|memorandum\s+of\s+understanding", re.I)),
    ("exchange", re.compile(r"换函|exchange\s+of\s+notes", re.I)),
    ("agreement", re.compile(r"协定|agreement|安排|arrangement|协议", re.I)),
)
_RE_DATE = re.compile(r"(?:19|20)\d{2}\s*[.\-/年]\s*\d{1,2}(?:\s*[.\-/月]\s*\d{1,2})?")
_RE_ISO = re.compile(r"(?:19|20)\d{2}-\d{2}-\d{2}")
_RE_UPDATED = re.compile(r"Updated\s*[:：]\s*(\d{4}-\d{2}-\d{2})", re.I)
_RE_GEN_TIME = re.compile(r"页面生成时间\s*(\d{4}-\d{2}-\d{2})")
_RE_DOC_CN = re.compile(r"国家税务总局公告\s*(\d{4})\s*年第\s*(\d+)\s*号")


class _TableParser(HTMLParser):
    """纯标准库 HTML 表格/链接解析器：保留嵌套层级、单元格内锚链接与表前标题。"""

    def __init__(self, base_url: str = WWW):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.tables: list[dict] = []
        self.links: list[dict] = []
        self.meta: dict[str, str] = {}
        self.updated = ""
        self._stack: list[dict] = []
        self._cur_row: list[dict] | None = None
        self._cur_cell: dict | None = None
        self._cur_a: dict | None = None
        self._skip = 0
        self._last_heading = ""
        self._heading_buf = ""
        self._in_strong = False

    def _abs(self, href: str) -> str:
        return urllib.parse.urljoin(self.base_url, href.strip())

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        tag = tag.lower()
        if tag in ("script", "style"):
            self._skip += 1
            return
        if tag == "strong":
            self._in_strong = True
            self._heading_buf = ""
        if tag == "meta":
            name = d.get("name") or d.get("property") or ""
            if name:
                self.meta[name] = d.get("content", "")
            return
        if tag == "table":
            self._stack.append({"rows": [], "has_child": False,
                                "heading": self._last_heading[:120]})
            return
        if tag == "tr" and self._stack:
            self._cur_row = []
            return
        if tag in ("td", "th") and self._stack and self._cur_row is not None:
            self._cur_cell = {"text": "", "links": []}
            self._cur_row.append(self._cur_cell)
            return
        if tag == "a" and d.get("href"):
            rec = {"text": "", "href": self._abs(d["href"])}
            self.links.append(rec)
            if self._cur_cell is not None:
                self._cur_cell["links"].append(rec)
            self._cur_a = rec

    def handle_data(self, data):
        if self._skip:
            return
        s = data.strip()
        if not s:
            return
        if self._in_strong:
            self._heading_buf += s
        if self._cur_a is not None:
            self._cur_a["text"] += s
        if self._cur_cell is not None:
            self._cur_cell["text"] += s

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
            return
        if tag == "strong":
            self._in_strong = False
            buf = self._heading_buf.strip()
            if any(k in buf for k in ("税收条约", "避免双重征税", "税收情报交换",
                                      "国际运输收入", "互免国际运输", "注：")):
                self._last_heading = buf[:120]
        if tag == "a":
            self._cur_a = None
        elif tag in ("td", "th"):
            self._cur_cell = None
        elif tag == "tr":
            if self._stack and self._cur_row is not None:
                self._stack[-1]["rows"].append(self._cur_row)
            self._cur_row = None
        elif tag == "table" and self._stack:
            finished = self._stack.pop()
            if self._stack:
                self._stack[-1]["has_child"] = True
            self.tables.append(finished)


def _parse_html(text: str, base_url: str = WWW) -> dict:
    p = _TableParser(base_url)
    p.feed(text)
    p.close()
    for k, v in p.meta.items():
        if "页面生成时间" in v:
            m = _RE_GEN_TIME.search(v)
            if m:
                p.updated = m.group(1)
            break
    if not p.updated:
        m = _RE_UPDATED.search(text)
        if m:
            p.updated = m.group(1)
    return {"tables": p.tables, "links": p.links, "meta": p.meta,
            "updated": p.updated, "html_len": len(text)}


def _classify_table(heading: str, header: str) -> str:
    h = heading + " " + header
    if heading.startswith("注") or header.startswith("注："):
        return "note"
    if "多边税收条约" in heading or "名称 Designation" in header:
        return "multilateral"
    if "港澳" in heading or "香港特别行政区" in header or "安排一览表" in heading:
        return "hksar_mcsar"
    if "台湾" in heading:
        return "taiwan"
    if "情报交换" in heading:
        return "exchange"
    if "国际运输收入" in heading or ("项目" in header and "依据" in header):
        if "空运" in heading:
            return "transport_air"
        if "海运" in heading:
            return "transport_sea"
        return "transport"
    if "国家或地区" in header or "Jurisdiction" in header:
        return "dta"
    return "other"


def _stage(status_raw: str, effective: str, applicable: str, signed_raw: str = "") -> tuple[str, str]:
    """三列日期 → (treaty_stage, canonical_status)；仅签署不判为有效。"""
    if "尚未生效" in status_raw or "未生效" in status_raw:
        return "not_yet_effective", "not_yet_effective"
    if applicable:
        return "in_force", "valid"
    if effective:
        return "effective_pending_applicable", "valid"
    if _RE_DATE.search(status_raw + " " + signed_raw):
        return "signed_only", "unknown"
    return "unknown", "unknown"


def _clean_country(s: str) -> str:
    s = re.sub(r"^[①-⑳\d]+\s*", "", s).strip()
    s = re.sub(r"(?<=[\u4e00-\u9fa5])(?=[A-Za-z])", " ", s)
    s = re.sub(r"(?<=[A-Za-z])(?=[\u4e00-\u9fa5])", " ", s)
    return " ".join(s.split())


def _parse_date_row(cells: list[dict], table_type: str, idx: int,
                    heading: str, base_url: str) -> dict | None:
    texts = [" ".join(c["text"].split()) for c in cells]
    if len(texts) < 4:
        return None
    # 剔除首列纯序号，使各国表与多边表统一为 [名称, 签署, 生效, 执行]
    if re.fullmatch(r"[\d①-⑳]+", texts[0] or ""):
        texts = texts[1:]
        cells = cells[1:]
    if len(texts) < 4:
        return None
    raw_name, raw_signed, raw_effective, raw_applicable = texts[:4]
    if not raw_name or "名称" in raw_name or "国家或地区" in raw_name or "序号" in raw_name:
        return None
    if not any(_RE_DATE.search(x) or "尚未生效" in x for x in (raw_signed, raw_effective, raw_applicable)):
        return None
    signed = clean_date(raw_signed)
    effective = clean_date(raw_effective)
    applicable = clean_date(raw_applicable)
    stage, status = _stage(raw_effective + " " + raw_applicable, effective, applicable, raw_signed)
    links = cells[0]["links"]
    package_url = links[0]["href"] if links else ""
    all_links = [a["href"] for c in cells for a in c["links"]]
    return {
        "uid": f"chinatax:treaty:{table_type}:{idx}",
        "source": SOURCE, "source_type": "treaty", "authority_tier": TIER,
        "table": table_type, "section": heading,
        "country": _clean_country(raw_name),
        "country_zh": _clean_country(raw_name).split()[0] if raw_name else "",
        "country_en": (_clean_country(raw_name).split()[-1].upper()
                       if len(_clean_country(raw_name).split()) > 1 else ""),
        "date_signed": signed, "date_effective": effective, "date_applicable": applicable,
        "date_applicable_partial": len(_RE_DATE.findall(raw_applicable)) > 1 or "：" in raw_applicable,
        "date_signed_raw": raw_signed, "date_effective_raw": raw_effective,
        "date_applicable_raw": raw_applicable,
        "treaty_stage": stage, "status": status, "status_raw": raw_effective + " / " + raw_applicable,
        "authenticity": "official_listing",
        "authenticity_note": "一览表三列日期为官方口径；正式结论须回到作准协定文本与生效执行公告核对",
        "package_url": package_url, "links": all_links[:10],
        "title": f"{_clean_country(raw_name)}（签署 {signed or raw_signed} / 生效 {effective or raw_effective} / 执行 {applicable or raw_applicable}）",
        "url": package_url or base_url,
    }


def _html(url: str) -> str:
    """经 chinatax 同源壳页 fetch 取回 UTF-8 HTML（页内 fetch 正确按 meta 解码）。"""
    origin = urllib.parse.urlparse(url)
    entry = f"{origin.scheme}://{origin.netloc}/"
    try:
        eng.navigate(entry, 600)
    except eng.ShellNotReady as exc:
        raise FetchError("shell_unavailable", str(exc)) from exc
    js = ("async u => { const r = await fetch(u, {credentials:'same-origin'});"
          " return {status: r.status, text: await r.text()}; }")
    d = eng.evaluate(js, url) or {}
    if d.get("status") != 200:
        raise FetchError("network_error", f"HTTP {d.get('status')} {url}")
    text = d.get("text") or ""
    if not text or "<html" not in text.lower():
        raise FetchError("parse_error", f"页面无 HTML 正文 {url}")
    return text


def _cache_html(urls: list[str]) -> dict[str, str]:
    """一次导航、多次页内 fetch，避免重复开页。"""
    if not urls:
        return {}
    origin = urllib.parse.urlparse(urls[0])
    entry = f"{origin.scheme}://{origin.netloc}/"
    try:
        eng.navigate(entry, 600)
    except eng.ShellNotReady as exc:
        raise FetchError("shell_unavailable", str(exc)) from exc
    js = ("async u => { const r = await fetch(u, {credentials:'same-origin'});"
          " return {status: r.status, text: await r.text()}; }")
    out: dict[str, str] = {}
    for u in dict.fromkeys(urls):
        d = eng.evaluate(js, u) or {}
        if d.get("status") == 200 and d.get("text"):
            out[u] = d["text"]
    return out


def _column_rows(parsed: dict, table_filter: str = "", country: str = "") -> tuple[list[dict], list[dict]]:
    leaf = [t for t in parsed["tables"] if not t["has_child"]]
    rows: list[dict] = []
    notes: list[dict] = []
    for t in leaf:
        if not t["rows"]:
            continue
        header = " ".join(" ".join(c["text"] for c in r) for r in t["rows"][:2]).strip()
        ttype = _classify_table(t["heading"], header)
        if ttype == "note":
            notes.append({"section": "note", "text": " ".join(" ".join(c["text"] for c in r) for r in t["rows"])[:600]})
            continue
        if ttype == "other" or ttype.startswith("transport"):
            continue
        for i, cells in enumerate(t["rows"]):
            row = _parse_date_row(cells, ttype, i, t["heading"], parsed.get("base_url", WWW))
            if row:
                rows.append(row)
    if table_filter:
        rows = [r for r in rows if r["table"] == table_filter]
    if country:
        kw = country.strip().lower()
        rows = [r for r in rows if kw in (r["country"] + " " + r["country_zh"] + " " + r["country_en"]).lower()]
    return rows, notes


def _pdf_kind(text: str) -> tuple[str, str]:
    for kind, rx in _PDF_KINDS:
        if rx.search(text):
            if kind == "synthesised":
                return kind, "reference_only"
            return kind, "authentic_instrument"
    return "other", "unknown"


def _package_files(url: str) -> list[dict]:
    """解析国家专属页 PDF 文件包，区分作准文本与整合文本。"""
    try:
        parsed = _parse_html(_html(url), url)
    except FetchError:
        return []
    out, seen = [], set()
    for a in parsed["links"]:
        href = a["href"]
        if ".pdf" not in href.lower() or href in seen:
            continue
        seen.add(href)
        name = " ".join(a["text"].split())[:160]
        kind, auth = _pdf_kind(name)
        out.append({"title": name, "url": href, "kind": kind, "authenticity": auth,
                    "caveat": ("整合文本仅供参考、不具法律效力；正式结论回到协定文本与公约文本"
                               if auth == "reference_only" else "")})
    return out


def fetch_index(table: str = "", country: str = "") -> dict:
    """专栏首页三张表 + 一览表结构化清单。"""
    parsed = _parse_html(_html(TREATY_COLUMN), TREATY_COLUMN)
    parsed["base_url"] = TREATY_COLUMN
    rows, notes = _column_rows(parsed, table_filter=table, country=country)
    pdfs = [a["href"] for a in parsed["links"] if ".pdf" in a["href"].lower()]
    return {
        "mode": "treaty", "action": "index", "status": "ok" if rows else "empty_confirmed",
        "confirmed_empty": not rows, "rows": rows, "total": len(rows),
        "candidates": len(rows), "returned": len(rows),
        "table_counts": {k: sum(1 for r in rows if r["table"] == k)
                         for k in dict.fromkeys(r["table"] for r in rows)},
        "notes": notes, "pdf_link_count": len(set(pdfs)),
        "page_updated": parsed["updated"],
        "provenance": {"endpoint": TREATY_COLUMN, "channel": "t2", "section": "税收条约专栏"},
        "warnings": [], "errors": [],
    }


def fetch_country(country: str) -> dict:
    """按国家/地区取三列日期 + 国家专属页整套文件包（区分作准/整合文本）。"""
    parsed = _parse_html(_html(TREATY_COLUMN), TREATY_COLUMN)
    parsed["base_url"] = TREATY_COLUMN
    rows, _ = _column_rows(parsed, country=country)
    for r in rows:
        r["files"] = _package_files(r["package_url"]) if r["package_url"] else []
        r["has_synthesised"] = any(f["kind"] == "synthesised" for f in r["files"])
        r["authenticity"] = "authentic_instrument_listing"
        r["integrated_text_caveat"] = ("该国项下存在 MLI 整合文本，仅供参考、不具法律效力"
                                       if r["has_synthesised"] else "")
    return {
        "mode": "treaty", "action": "country", "country": country,
        "status": "ok" if rows else "empty_confirmed", "confirmed_empty": not rows,
        "rows": rows, "total": len(rows), "candidates": len(rows), "returned": len(rows),
        "provenance": {"endpoint": TREATY_COLUMN, "channel": "t2", "section": "国家专属文件包"},
        "warnings": [], "errors": [],
    }


def _date_chain(body: str) -> dict:
    """从生效执行公告正文抽签署/国内程序完成/生效/执行适用日期链。"""
    s = re.sub(r"\s+", "", body)
    chain: dict[str, str] = {}
    m = re.search(r"(?:于)?(?:19|20)\d{2}年\d{1,2}月\d{1,2}日在[^。；]{0,30}签署", s)
    if m:
        chain["signed"] = clean_date(m.group())
    m = re.search(r"(?:完成|履行)[^。；]{0,25}国内(?:法律)?程序[^。；]{0,10}?(?:19|20)\d{2}年\d{1,2}月\d{1,2}日", s)
    if m:
        chain["domestic_procedures"] = clean_date(m.group())
    m = re.search(r"(?:于|自)(?:19|20)\d{2}年\d{1,2}月\d{1,2}日起?生效", s)
    if m:
        chain["effective"] = clean_date(m.group())
    m = re.search(r"自(?:19|20)\d{2}年\d{1,2}月\d{1,2}日起(?:开始)?执行", s)
    if not m:
        m = re.search(r"适用于(?:19|20)\d{2}年\d{1,2}月\d{1,2}日", s)
    if m:
        chain["applicable"] = clean_date(m.group())
    return chain


def _fetch_mod():
    """取 chinatax/fetch.py 的单一模块对象（CLI 运行时即 __main__，不重复加载）。"""
    main = sys.modules.get("__main__")
    if main and getattr(main, "SOURCE", "") == SOURCE and hasattr(main, "_INP_SEARCH"):
        return main
    import fetch
    return fetch


def fetch_announcements(keyword: str, limit: int = 5) -> dict:
    """复用 chinatax 主检索 + 正文读取，抽取生效执行公告日期链。"""
    fm = _fetch_mod()
    _INP_SEARCH, _INP_DOC = fm._INP_SEARCH, fm._INP_DOC
    FILE_LABELS, SEARCH_API, SITE_CODE, SORT_ORDERBY = (
        fm.FILE_LABELS, fm.SEARCH_API, fm.SITE_CODE, fm.SORT_ORDERBY)
    kw = keyword.strip()
    cfg = {"kw": kw, "n": min(20, max(1, limit * 3)), "labels": FILE_LABELS, "label": "",
           "siteCode": SITE_CODE, "searchApi": SEARCH_API, "aging": "", "effect": "",
           "taxType": "", "dateFrom": "", "dateTo": "", "inTitle": False,
           "orderBy": SORT_ORDERBY["date"], "page": 0, "pages": 1}
    try:
        eng.navigate(WWW, 600)
        base = eng.evaluate(_INP_SEARCH, cfg) or {}
    except eng.ShellNotReady as exc:
        raise FetchError("shell_unavailable", str(exc)) from exc
    cands = base.get("rows") or []
    if not cands and _RE_DOC_CN.search(kw):
        dcfg = {"doc": kw, "siteCode": SITE_CODE, "searchApi": SEARCH_API}
        d = eng.evaluate(_INP_DOC, dcfg) or {}
        cands = d.get("rows") or []
    _NOISE = ("一般反避税", "承包工程", "储蓄存款", "海上石油", "管理办法（试行）")
    _TOPIC = ("生效执行", "协定", "安排", "议定书")
    exact_doc = bool(_RE_DOC_CN.search(kw))
    picked = []
    for r in cands:
        if not r.get("url"):
            continue
        title = " ".join(strip_search_tags(r.get("title", "")).split())
        if not exact_doc and (any(n in title for n in _NOISE) or not any(t in title for t in _TOPIC)):
            continue
        r["title"] = title
        picked.append(r)
        if len(picked) >= max(1, limit):
            break
    rows = []
    for r in picked:
        _read_driver = fm._read_driver
        body = ""
        try:
            detail = _read_driver(r["url"], 16000)
            body = detail.get("body") or ""
        except FetchError:
            pass
        chain = _date_chain(body)
        doc_no = r.get("doc_no") or ""
        m = _RE_DOC_CN.search(r.get("title", "") + " " + doc_no)
        rows.append({
            "uid": r.get("uid", ""), "source": SOURCE, "source_type": "treaty_announcement",
            "authority_tier": TIER, "title": r["title"], "doc_no": doc_no,
            "doc_number": f"{m.group(1)}年第{m.group(2)}号" if m else "",
            "date": r.get("date", ""), "status": r.get("status", "unknown"),
            "status_raw": r.get("status_raw", ""), "url": r.get("url", ""),
            "date_chain": chain, "body_length": len(body),
            "content_level": "full_text" if len(body) >= 200 else "empty",
        })
    return {
        "mode": "treaty", "action": "announcements", "keyword": kw,
        "status": "ok" if rows else "empty_confirmed", "confirmed_empty": not rows,
        "rows": rows, "total": len(rows), "candidates": len(cands), "returned": len(rows),
        "site_total": base.get("site_total"),
        "provenance": {"endpoint": SEARCH_API, "channel": "t2", "section": "政策法规库生效执行公告"},
        "warnings": [], "errors": [],
    }


def fetch_verify(country: str, limit: int = 3) -> dict:
    """专栏三列日期 vs 生效执行公告日期链交叉核验。"""
    col = fetch_country(country)
    zh = col["rows"][0].get("country_zh", "") if col["rows"] else ""
    ann = fetch_announcements((zh or country) + " 生效执行", limit=limit)
    comparisons = []
    for cr in col["rows"]:
        for ar in ann["rows"]:
            chain = ar.get("date_chain") or {}
            checks = {}
            for key, col_key in (("signed", "date_signed"), ("effective", "date_effective")):
                if chain.get(key) and cr.get(col_key):
                    checks[key] = "match" if chain[key] == cr[col_key] else "mismatch"
            consistent = bool(checks) and all(v == "match" for v in checks.values())
            other_version = False
            if "mismatch" in checks.values():
                for other in col["rows"]:
                    if other["uid"] == cr["uid"]:
                        continue
                    same = [chain.get(k) == other.get("date_" + k)
                            for k in ("signed", "effective") if chain.get(k)]
                    if same and all(same):
                        other_version = True
                        break
            conclusion = ("consistent" if consistent else
                          ("other_version" if other_version else
                           ("mismatch" if "mismatch" in checks.values() else "insufficient_evidence")))
            comparisons.append({
                "country": cr["country"], "column_row": cr["uid"], "package_url": cr["package_url"],
                "date_signed": cr["date_signed"], "date_effective": cr["date_effective"],
                "date_applicable": cr["date_applicable"],
                "announcement": ar["title"], "doc_no": ar["doc_no"], "announcement_url": ar["url"],
                "announcement_chain": chain, "checks": checks, "conclusion": conclusion,
            })
    warnings = []
    if not ann["rows"]:
        warnings.append({"code": "no_announcement", "message": "政策法规库未读到该国生效执行公告，仅专栏一览表可证"})
    if len(col["rows"]) > 1:
        warnings.append({"code": "multi_version_country",
                         "message": "该国在专栏存在多行（新旧版本）；other_version 表示公告对应另一版本，非数据冲突"})
    return {
        "mode": "treaty", "action": "verify", "country": country,
        "status": "ok" if comparisons else "empty_confirmed", "confirmed_empty": not comparisons,
        "rows": comparisons, "total": len(comparisons), "returned": len(comparisons),
        "column_rows": col["rows"], "announcement_rows": ann["rows"],
        "warnings": warnings, "errors": [],
        "provenance": {"endpoint": TREATY_COLUMN, "channel": "t2", "section": "三列日期×公告交叉核验"},
    }


def fetch_links() -> dict:
    """官方入口与配套产品直链，并实测可达性与英文版更新日期。"""
    html_map = _cache_html([p["url"] for p in PORTALS if p["url"].startswith(WWW)])
    rows = []
    for p in PORTALS:
        text = html_map.get(p["url"], "")
        updated = ""
        if text:
            m = _RE_UPDATED.search(text)
            if m:
                updated = m.group(1)
            else:
                parsed = _parse_html(text, p["url"])
                updated = parsed["updated"]
        rows.append(dict(p, source=SOURCE, authority_tier=TIER,
                         reachable=bool(text), updated=updated,
                         uid=f"chinatax:portal:{p['key']}",
                         title=p["name"], url=p["url"]))
    return {
        "mode": "treaty", "action": "links",
        "status": "ok" if rows else "empty_confirmed", "confirmed_empty": not rows,
        "rows": rows, "total": len(rows), "returned": len(rows),
        "provenance": {"endpoint": TREATY_COLUMN, "channel": "t2", "section": "官方入口与配套产品"},
        "warnings": [], "errors": [],
    }


def fetch_treaty(action: str, **kwargs) -> dict:
    dispatch = {
        "index": lambda: fetch_index(kwargs.get("table", ""), kwargs.get("country", "")),
        "country": lambda: fetch_country(kwargs.get("country", "")),
        "announcements": lambda: fetch_announcements(kwargs.get("keyword", ""), kwargs.get("limit", 5)),
        "verify": lambda: fetch_verify(kwargs.get("country", ""), kwargs.get("limit", 3)),
        "links": fetch_links,
    }
    if action not in dispatch:
        raise FetchError("unsupported", f"未知条约工具动作: {action}")
    if action in ("country", "verify") and not kwargs.get("country"):
        raise FetchError("unsupported", f"{action} 需要 --country 参数")
    if action == "announcements" and not kwargs.get("keyword"):
        raise FetchError("unsupported", "announcements 需要关键词或文号参数")
    return dispatch[action]()
