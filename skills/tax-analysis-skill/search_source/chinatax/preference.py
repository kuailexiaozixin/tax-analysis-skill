#!/usr/bin/env python3
"""《减免税政策代码目录》实时取数：定位总局栏目页 xlsx 直链并解析双栏条目。

与本地索引方案不同，本模块实时取数、不落盘索引：浏览器页内定位 xlsx 直链，
取回字节流后用标准库 zipfile + ElementTree 解析；条目时效由所在栏（有效/失效）决定。
"""
from __future__ import annotations

import base64
import io
import re
import sys
import urllib.parse
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.fetch import _engine as eng # noqa: E402

COLUMN = "https://www.chinatax.gov.cn/chinatax/n810346/index.html"
ANCHOR = "减免税政策代码目录"
DIRECT_XLSX = (COLUMN.rsplit("/", 1)[0]
               + "/c102373/c5252158/5252158/files/9f9d973672da48c7b9d062ed3415906c.xlsx")
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_RE_DOC = re.compile(
    r"([\u4e00-\u9fa5]{2,12}〔\d{4}〕\d+号|[\u4e00-\u9fa5]{2,12}\[\d{4}\]\d+号|"
    r"[\u4e00-\u9fa5\s]{2,30}公告\s*\d{4}\s*年\s*第\s*\d+\s*号|"
    r"[\u4e00-\u9fa5]{2,12}令\s*第?[\u4e00-\u9fa5\d]+\s*号)")
_RE_ANCHOR_XLSX = re.compile(r"""<a[^>]+href=["']([^"']+)["'][^>]*>(.*?)</a>""", re.S | re.I)
_RE_ANY_XLSX = re.compile(r"""href=["']([^"']+\.(?:xlsx|xls))["']""", re.I)


def _cell_text(cell, shared):
    """读取单元格文本：sharedStrings 或内联字符串 / 数值。"""
    t = cell.get("t")
    if t == "inlineStr":
        return "".join(x.text or "" for x in cell.findall(".//m:t", _NS)).strip()
    v = cell.find("m:v", _NS)
    if v is None or v.text is None:
        return ""
    return (shared[int(v.text)] if t == "s" else v.text).strip()


def _sheet_rows(z, path, shared, max_col=60):
    """解析单 sheet 的行列表，并按列向下填充合并单元格（只保留表头可能的列范围）。"""
    root = ET.fromstring(z.read(path))
    rows = []
    for row in root.findall(".//m:sheetData/m:row", _NS):
        cells = {}
        for c in row.findall("m:c", _NS):
            ref = c.get("r") or ""
            m = re.match(r"([A-Z]+)", ref)
            if not m:
                continue
            col = 0
            for ch in m.group(1):
                col = col * 26 + ord(ch) - 64
            if col - 1 < max_col:
                cells[col - 1] = _cell_text(c, shared)
        rows.append(cells)
    # 合并单元格向下补齐（目录按大类/小类合并首行）
    filled = {}
    out = []
    for cells in rows:
        if not any(str(v or "").strip() for v in cells.values()):
            continue  # 空行不沿用上一行合并值，避免重复条目
        cur = dict(filled)
        cur.update(cells)
        filled = cur
        out.append([cur.get(i, "") for i in range(max_col)])
    return out


def _sheet_names(z) -> list[str]:
    """从 workbook.xml 读取 sheet 标题（有效/失效栏名称）。"""
    if "xl/workbook.xml" not in z.namelist():
        return []
    root = ET.fromstring(z.read("xl/workbook.xml"))
    return [s.get("name", "") for s in root.findall(".//m:sheet", _NS)]


def parse_xlsx(data: bytes) -> list[dict]:
    """解析《减免税政策代码目录》xlsx：有效/失效双栏，时效由所在栏决定。"""
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        sroot = ET.fromstring(z.read("xl/sharedStrings.xml"))
        shared = ["".join(t.text or "" for t in si.findall(".//m:t", _NS))
                  for si in sroot.findall("m:si", _NS)]
    sheets = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
    names = _sheet_names(z)
    out = []
    for si, sh in enumerate(sheets):
        status = "失效" if "失效" in (names[si] if si < len(names) else "") else "有效"
        grid = _sheet_rows(z, sh, shared)
        hi = next((i for i, r in enumerate(grid) if sum(1 for c in r if c) >= 5), None)
        if hi is None:
            continue
        header = [str(c).strip() for c in grid[hi]]
        def col(*names):
            for n in names:
                if n in header:
                    return header.index(n)
            return None
        idx = {"收入种类": col("收入种类"), "大类": col("减免政策大类", "减免性质大类"),
               "小类": col("减免政策小类", "减免性质小类"), "代码": col("减免性质代码"),
               "政策名称": col("政策名称"), "有效期起": col("有效期起"), "有效期止": col("有效期止"),
               "优惠条款": col("优惠条款"), "减免项目名称": col("减免项目名称")}
        for row in grid[hi + 1:]:
            vals = [str(c or "").strip() for c in row]
            get = lambda k: vals[idx[k]] if idx[k] is not None and idx[k] < len(vals) else ""
            name = get("政策名称")
            m = _RE_DOC.search(name)
            out.append({"source": "chinatax", "source_type": "preference", "authority_tier": "T1",
                        "status": status, "代码": get("代码"), "收入种类": get("收入种类"),
                        "大类": get("大类"), "小类": get("小类"), "政策名称": name,
                        "文件标题": re.split(r"[\s(（]", name, maxsplit=1)[0] if name else "",
                        "文号": m.group(1) if m else "", "减免项目名称": get("减免项目名称"),
                        "优惠条款": get("优惠条款"), "有效期起": get("有效期起"),
                        "有效期止": get("有效期止"),
                        "title": (get("减免项目名称") or name)[:120],
                        "doc_no": m.group(1) if m else ""})
    return out


def _locate_xlsx() -> str:
    """优先纯 HTTP 从栏目页定位目录 xlsx 直链；失败时回退 CDP 与登记直链。"""
    import requests
    try:
        r = requests.get(COLUMN, headers={"User-Agent": _UA}, timeout=15)
        r.raise_for_status()
        html = r.text
    except requests.RequestException:
        html = ""
    if html:
        for m in _RE_ANCHOR_XLSX.finditer(html):
            href, inner = m.group(1), re.sub(r"<[^>]+>", "", m.group(2))
            if ANCHOR in inner.replace(" ", "").replace("\n", "") and href.lower().endswith((".xlsx", ".xls")):
                return urllib.parse.urljoin(COLUMN, href)
        for m in _RE_ANY_XLSX.finditer(html):
            href = m.group(1)
            if "c102373" in href or "减免税" in urllib.parse.unquote(href):
                return urllib.parse.urljoin(COLUMN, href)
        return DIRECT_XLSX
    try:
        eng.navigate(COLUMN, wait_ms=800)
        html = eng.evaluate("async () => (await fetch(location.href,{credentials:'same-origin'})).text()") or ""
        for m in _RE_ANCHOR_XLSX.finditer(html):
            href, inner = m.group(1), re.sub(r"<[^>]+>", "", m.group(2))
            if ANCHOR in inner.replace(" ", "").replace("\n", "") and href.lower().endswith((".xlsx", ".xls")):
                return urllib.parse.urljoin(COLUMN, href)
        for m in _RE_ANY_XLSX.finditer(html):
            href = m.group(1)
            if "c102373" in href or "减免税" in urllib.parse.unquote(href):
                return urllib.parse.urljoin(COLUMN, href)
    except Exception:
        pass
    return DIRECT_XLSX


def _download_xlsx(url: str) -> bytes:
    """HTTP 优先取回 xlsx 字节，失败时回退同源页内 fetch。"""
    import requests
    try:
        r = requests.get(url, headers={"User-Agent": _UA}, timeout=20)
        r.raise_for_status()
        if r.content[:2] == b"PK":
            return r.content
    except requests.RequestException:
        pass
    b64 = eng.evaluate(
        "async u => { const r=await fetch(u,{credentials:'same-origin'}); if(!r.ok) return '';"
        " const b=new Uint8Array(await r.arrayBuffer()); let s='';"
        " for(let i=0;i<b.length;i++) s+=String.fromCharCode(b[i]); return btoa(s); }", url)
    return base64.b64decode(b64) if b64 else b""


def fetch_preference(keyword: str = "", code: str = "", type_: str = "",
                     status: str = "") -> dict:
    """实时取数并按条件筛选，返回统一结果字典。"""
    url = _locate_xlsx()
    if not url:
        return {"status": "upstream_bug", "diagnosis": "未能在总局栏目页定位减免税政策代码目录 xlsx", "rows": []}
    raw = _download_xlsx(url)
    if not raw:
        return {"status": "network_error", "diagnosis": "目录 xlsx 下载失败", "rows": []}
    rows = parse_xlsx(raw)
    if code:
        rows = [r for r in rows if r["代码"] == code]
    if type_:
        rows = [r for r in rows if type_ in r["收入种类"]]
    if status:
        rows = [r for r in rows if r["status"] == status]
    if keyword:
        words = keyword.split()
        rows = [r for r in rows if all(w in " ".join(str(v) for v in r.values()) for w in words)]
    return {"status": "ok" if rows else "empty_confirmed", "confirmed_empty": not rows,
            "rows": rows, "total": len(rows), "provenance": {"endpoint": url}}
