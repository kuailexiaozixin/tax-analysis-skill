#!/usr/bin/env python3
"""国家法律法规数据库取数：基于 SPA 路由 + 页面内同源 API，真实导航 + 确定性取数。

技术底座：pywebview 壳 + 进程内 Playwright connect_over_cdp 直连。
取数 = 驱动侧（Python 导航 SPA 路由）+ 页内 fetch（页内 JS 经 _engine.evaluate 在壳页执行）。

  search  导航到 SPA 路由 /search?title=<词> → 页面内 POST /law-search/search/list
          （带站点 SPA 完整请求体）→ 解析结果行（标题/时效/日期/类型/机关/详情入口）；
          --pages 多页时按 bbbs 去重，pageSize 固定；total 随 pageSize 换值，不据此推算页数
  read    法规详情：页内取 flfgDetails（元数据 + 官方文件 + content 节点树 + 四类关联件）；
          content 节点树正文为空即“骨架陷阱”，自动取官方 docx 正文（跨域签名 URL 经 Python 直下）；
          取不到官方文件正文时标 skeleton_only 并附官方文件链接，不冒充全文
  open    导航到任意 URL → 返回渲染后页面结构

站点为 Vue SPA：检索结果由站点自动取数渲染，结果卡片为 div.result-item；
结果 API 需 SPA 完整请求体（searchContent/searchType/searchRange 等字段，缺失即"系统异常"），
固化于下方页内 JS。取数在页面内 fetch（同源、带 cookie），不在浏览器外发 HTTP 请求。
前置：shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""

import argparse
import re
import sys
import urllib.parse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))  # 共用基座 _engine
from scripts.fetch import _engine as eng # noqa: E402
from search_source.flk.rows import SITE, STATUS_CODE_MAP, STATUS_MAP, parse_flk_row # noqa: E402

# 站点配置（站点改版时集中调整本配置区）
SEARCH_ROUTE = SITE + "/search?title="   # SPA 路由：导航即触发站点自动取数
LIST_API = "/law-search/search/list"     # 结果 API（页面内同源 POST）
DETAIL_API = "/law-search/search/flfgDetails"   # 详情 API（元数据 + 官方文件 + content 节点树 + 四类关联件）
DOWNLOAD_API = "/law-search/download/pc"        # 官方文件签名地址接口（format=docx|pdf&bbbs=）
# 检索请求体构造：默认全状态、标题范围；status 指定时按码值筛选，search_range=2 为全文。
def build_search_body(kw, exact, page, size, status='', search_range=1,
                      fulltext=False, date_from='', date_to='', sort='date'):
    sxx = [STATUS_CODE_MAP[status]] if status in STATUS_CODE_MAP else []
    rng = 2 if fulltext else search_range
    gbrq = [date_from or "1900-01-01", date_to or "2099-12-31"] if (date_from or date_to) else []
    order = {"order": "-1", "sort": "gbrq"} if sort == "date" else {"order": "", "sort": ""}
    return {"searchRange": rng, "sxx": sxx, "gbrq": gbrq,
            "searchType": 1 if exact else 2, "gbrqYear": [], "flfgCodeId": [],
            "zdjgCodeId": [], "orderByParam": order,
            "pageNum": page, "pageSize": size, "searchContent": kw}


def derive_preview(body: str) -> dict:
    """条文预览：从正文派生条文数、编号制式（chinese/arabic/unknown）、前若干条。"""
    import re as _re
    cn = _re.findall(r"第[一二三四五六七八九十百千零]+条[^\n]*", str(body or ""))
    ar = _re.findall(r"第\d+条[^\n]*", str(body or ""))
    arts = cn if len(cn) >= len(ar) else ar
    pattern = "chinese" if len(cn) > len(ar) else ("arabic" if ar else ("chinese" if cn else "unknown"))
    return {"article_count": len(arts),
            "numbering_pattern": pattern,
            "first_articles": [a.strip()[:80] for a in arts[:5]]}


def need_fulltext_fallback(result):
    """标题检索无结果（total=0 或 total>0 但 rows 空）时才需转全文。"""
    return not result.get("rows") and not result.get("apiError")


# content 节点树正文长度低于此值即判为骨架（章节号/目录占位，无实质条文文字）
SKELETON_TEXT_THRESHOLD = 200

# 页内 JS（POST list API + 解析行）：多页固定 pageSize、按 bbbs 去重、total 换值告警
_INP_SEARCH = r"""
async cfg => {
    const t0 = performance.now();
    const pageReq = async pg => {
      const body = cfg.body;
      body.pageNum = pg;
      const j = await (await fetch(cfg.api, {method:'POST', credentials:'same-origin',
        headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)})).json();
      return j;
    };
    let first;
    try { first = await pageReq(cfg.page); }
    catch(e) {
      return {mode:'search', keyword:cfg.kw, apiError:String(e).slice(0,200),
        ms:Math.round(performance.now()-t0), total:0, rows:[]};
    }
    if (first.code === 500 || !Array.isArray(first.rows))
      return {mode:'search', keyword:cfg.kw, apiError:first.msg||'list API 异常',
        ms:Math.round(performance.now()-t0), total:0, rows:[]};

    // 多页拉取：pageSize 全程固定为 cfg.size（不随翻页换值），按 bbbs 去重
    const seen = new Set();
    const all = [];
    const totals = [];
    const pushPage = (j, pg) => {
      totals.push(j.total || 0);
      (j.rows || []).forEach(x => {
        const bbbs = x.bbbs || '';
        if (bbbs && seen.has(bbbs)) return;
        if (bbbs) seen.add(bbbs);
        all.push({bbbs, title: x.title, sxx: x.sxx, sxxName: x.sxxName,
          gbrq: x.gbrq, sxrq: x.sxrq, flxz: x.flxz, zdjgName: x.zdjgName, score: x.score});
      });
    };
    pushPage(first, cfg.page);
    for (let pg = cfg.page + 1; pg < cfg.page + cfg.pages; pg++) {
      let j;
      try { j = await pageReq(pg); } catch(e) { break; }
      if (j.code === 500 || !Array.isArray(j.rows) || !j.rows.length) break;
      pushPage(j, pg);
      if (j.rows.length < cfg.size) break;
    }

    const out = {mode:'search', keyword:cfg.kw,
      total: first.total || 0, total_reported: first.total || 0, size: cfg.size, page: cfg.page,
      ms:Math.round(performance.now()-t0), rows: all};
    // total 换值告警：同一词不同 pageSize 档 total 不同（词依性，非随机），不据此推算页数
    if (totals.length > 1 && new Set(totals).size > 1)
      out.warnings = out.warnings || [], out.warnings.push({code:'total_unstable',
        message:'total 随 pageSize/翻页换值（'+totals.join(',')+'），不作为命中总数，可达页数不据此推算'});
    if (out.total > 0 && out.rows.length === 0)
      out.diagnosis = 'silent_zero：API total=' + out.total + ' 但 rows 解析为空（行结构可能已变）';
    return out;
}
"""


def _search_once(kw, exact, page, size, pages, status, search_range,
                 fulltext=False, date_from='', date_to='', sort='date'):
    body = build_search_body(kw, exact, page, size, status, search_range,
                             fulltext, date_from, date_to, sort)
    result = eng.evaluate(_INP_SEARCH, {"kw": kw, "page": page, "size": size,
                                        "pages": pages, "body": body, "api": LIST_API})
    result["rows"] = [parse_flk_row(row) for row in result.get("rows", [])]
    return result


def _search_driver(kw, exact, page, size, pages=1, status='', fulltext_fallback=False,
                   fulltext=False, date_from='', date_to='', sort='date',
                   nav_wait: str = "commit"):
    eng.navigate(SEARCH_ROUTE + urllib.parse.quote(kw), wait_ms=1500,
                  wait_until=nav_wait)
    data = _search_once(kw, exact, page, size, pages, status, 1, fulltext, date_from, date_to, sort)
    if fulltext_fallback and need_fulltext_fallback(data):
        fb = _search_once(kw, exact, page, size, pages, status, 2, fulltext, date_from, date_to, sort)
        if fb.get("rows"):
            fb["search_range"] = 2
            fb.setdefault("warnings", []).append(
                {"code": "fulltext_fallback", "message": "标题无结果，已转全文检索"})
            return fb
        data["fulltext_fallback_exhausted"] = True
    return data


# 页内 JS（详情 flfgDetails + 官方文件签名地址 + content 节点树 + 四类关联件）
_INP_DETAIL = r"""
async cfg => {
    const t0 = performance.now();
    const bbbs = cfg.bbbs;
    let d;
    try {
      d = await (await fetch(cfg.detailApi + '?bbbs=' + encodeURIComponent(bbbs), {credentials:'same-origin'})).json();
    } catch(e) {
      return {mode:'read', bbbs, apiError:String(e).slice(0,200), ms:Math.round(performance.now()-t0)};
    }
    if (d.code === 500 || !d.data)
      return {mode:'read', bbbs, apiError:d.msg||'flfgDetails 异常', ms:Math.round(performance.now()-t0)};
    const data = d.data;
    const flatten = (n, out) => {
      if (out === undefined) out = [];
      if (!n) return out;
      if (Array.isArray(n)) { n.forEach(x => flatten(x, out)); return out; }
      if (typeof n === 'object') {
        const t = n.title || n.name || '';
        const c = n.content || '';
        if (t || c) out.push({level:n.level||0, t, c});
        (n.children || n.childList || []).forEach(x => flatten(x, out));
      }
      return out;
    };
    const ct = flatten(data.content);
    const clean = t => String(t||'').replace(/<[^>]+>/g,'');
    const related = ['xgwj','lsyg','xgzl','flfg'].map(k => ({k,
      rows: (data[k]||[]).slice(0,20).map(it => ({title: clean(it.title), bbbs: it.bbbs||'', sxx: it.sxx}))}));
    let dlUrl = '';
    try {
      const dl = await (await fetch(cfg.downloadApi + '?format=docx&bbbs=' + encodeURIComponent(bbbs), {credentials:'same-origin'})).json();
      dlUrl = ((dl.data||{}).url) || ((dl.data||{}).urlIn) || '';
    } catch(e) { dlUrl = ''; }
    return {mode:'read', bbbs, ms:Math.round(performance.now()-t0),
      meta: {title: clean(data.title), sxx: data.sxx, gbrq: data.gbrq||'', sxrq: data.sxrq||'',
        zdjgName: data.zdjgName||'', flxz: data.flxz||''},
      contentTreeNodes: ct.length, contentTextLen: ct.reduce((n,x)=>n+String(x.c||'').length,0),
      content: ct, ossFile: data.ossFile||{}, docxUrl: dlUrl, related};
}
"""

import urllib.request
import zipfile
from io import BytesIO
from xml.etree import ElementTree as ET

_NS_W = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def _parse_docx(data: bytes) -> list:
    """解 docx 段落文本（纯标准库：ZIP + XML，不装依赖）。"""
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            tree = ET.parse(z.open("word/document.xml"))
        out = []
        for p in tree.findall(".//w:p", _NS_W):
            t = "".join(x.text or "" for x in p.findall(".//w:t", _NS_W)).strip()
            if t:
                out.append(t)
        return out
    except (zipfile.BadZipFile, ET.ParseError, OSError, ValueError, KeyError):
        return []


def _download_docx(signed_url: str, timeout: int = 60) -> bytes:
    """取官方 docx 签名地址的字节流（公开签名 URL，无需会话；失败返回空）。"""
    if not signed_url:
        return b""
    req = urllib.request.Request(signed_url, headers={"User-Agent": "Mozilla/5.0",
                                                      "Referer": "https://flk.npc.gov.cn/"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except (OSError, ValueError, TimeoutError):
        return b""


def _download_filename(title: str, bbbs: str, fmt: str) -> str:
    """官方文件落盘名：净化标题、截断长度、附 bbbs 前 8 位与扩展名。"""
    safe = re.sub(r"[^\w\u4e00-\u9fff]", "_", str(title or ""))[:50]
    return f"{safe}_{bbbs[:8]}.{fmt}"


def _signed_url(bbbs: str, fmt: str) -> str:
    """在壳页同源上下文取官方文件签名地址（docx/pdf）。"""
    js = "async cfg => { try { const r = await fetch(cfg.api + '?format=' + cfg.fmt + '&bbbs=' + encodeURIComponent(cfg.bbbs), {credentials:'same-origin'}); const j = await r.json(); return ((j.data||{}).url) || ((j.data||{}).urlIn) || ''; } catch(e) { return ''; } }"
    return eng.evaluate(js, {"api": DOWNLOAD_API, "fmt": fmt, "bbbs": bbbs}) or ""


def _download_driver(target: str, fmt: str = "docx", output: str = "") -> dict:
    """下载官方文件到指定路径；仅在用户显式调用时落盘，不作缓存。"""
    bbbs = _extract_bbbs(target)
    eng.navigate(SITE + "/", wait_ms=800)
    got = eng.evaluate(_INP_DETAIL, {"bbbs": bbbs, "detailApi": DETAIL_API,
                                     "downloadApi": DOWNLOAD_API, "statusMap": STATUS_MAP})
    title = (got.get("meta") or {}).get("title", "")
    url = _signed_url(bbbs, fmt)
    raw = _download_docx(url)
    if not raw:
        return {"mode": "download", "bbbs": bbbs, "status": "upstream_bug",
                "diagnosis": "未取得官方文件签名地址或字节流", "returned": 0}
    path = output or _download_filename(title, bbbs, fmt)
    Path(path).write_bytes(raw)
    return {"mode": "download", "bbbs": bbbs, "status": "ok", "title": title,
            "format": fmt, "path": path, "bytes": len(raw), "returned": 1}


def _extract_bbbs(target: str) -> str:
    """从详情 URL（.../detail.html?id=<bbbs>）或裸 bbbs 提取法规标识键。"""
    m = urllib.parse.urlparse(target)
    q = urllib.parse.parse_qs(m.query)
    if q.get("id"):
        return q["id"][0]
    if target.startswith("ff80") and len(target) >= 20:  # 裸 bbbs（hex）
        return target.strip()
    return target.strip()


def _read_driver(target: str, max_len: int, bbbs: str = "") -> dict:
    """法规详情 + 官方文件正文：flfgDetails 元数据 + content 节点树；骨架陷阱时取官方 docx 正文。

    判据（实测 2026-12-23）：flfgDetails 的 content 节点树多为章条骨架（节点标题在、正文文字
    全空，contentTextLen≈0）；实质条文正文在官方 docx/pdf。contentTextLen 低于阈值即判骨架，
    转取官方 docx；取不到时标 skeleton_only 并附官方文件链接，不冒充全文。
    """
    bbbs = bbbs or _extract_bbbs(target)
    eng.navigate(SITE + "/", wait_ms=1200)
    got = eng.evaluate(_INP_DETAIL, {"bbbs": bbbs, "detailApi": DETAIL_API,
                                     "downloadApi": DOWNLOAD_API, "statusMap": STATUS_MAP})
    if got.get("apiError"):
        return {"mode": "read", "bbbs": bbbs, "status": "parse_error", "diagnosis": got["apiError"],
                "meta": {}, "body": "", "content_level": "empty", "returned": 0}
    meta = got.get("meta", {})
    oss = got.get("ossFile", {}) or {}
    tree = got.get("content", [])
    tree_text = "\n".join(x.get("c", "") for x in tree if x.get("c"))
    text_len = got.get("contentTextLen", 0)
    body = ""
    content_source = "content_tree"
    if text_len >= SKELETON_TEXT_THRESHOLD:
        body = tree_text
    else:
        # 骨架陷阱：转取官方 docx
        docx = _download_docx(got.get("docxUrl", ""))
        paras = _parse_docx(docx)
        if paras:
            body = "\n".join(paras)
            content_source = "official_docx"
        elif text_len > 0:
            body = tree_text
    content_level = "full_text" if len(body) >= SKELETON_TEXT_THRESHOLD else (
        "skeleton_only" if text_len > 0 else "empty")
    official = {"docx": oss.get("ossWordPath", ""), "pdf": oss.get("ossPdfPath", "")}
    data = {"mode": "read", "bbbs": bbbs, "status": "ok" if body else "upstream_bug",
            "meta": meta, "body": body[:max_len], "body_length": len(body),
            "truncated": len(body) > max_len, "content_level": content_level,
            "content_source": content_source, "official_files": official,
            "content_tree_nodes": got.get("contentTreeNodes", 0),
            "related": got.get("related", []), "returned": 1 if (body or meta.get("title")) else 0}
    if content_level == "skeleton_only":
        data["diagnosis"] = ("content 节点树仅章条骨架（正文文字为空），正文在官方文件："
                             + ("本次未取到官方 docx" if not official.get("docx") else "官方 docx 取后无文本")
                             + "；不冒充全文，可经 official_files 链接人工取原文")
    return data



def main():
    from scripts.core.cli import init_cli
    init_cli()
    ap = argparse.ArgumentParser(description="国家法律法规数据库取数（进程内 CDP）")
    ap.add_argument("--session", default="tax", help="（兼容）CDP 会话名；取数经 TAX_CDP_ENDPOINT 直连壳")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("search"); s.add_argument("keyword")
    s.add_argument("--exact", action="store_true", help="精确检索（默认模糊）")
    s.add_argument("--page", type=int, default=1)
    s.add_argument("--size", "-n", "--limit", type=int, default=0)
    s.add_argument("--pages", type=int, default=1, help="多页拉取页数（固定 size，按 bbbs 去重）")
    s.add_argument("--status", choices=list(STATUS_CODE_MAP), default="", help="时效筛选（默认全部）")
    s.add_argument("--fulltext-fallback", action="store_true", help="标题无结果时转全文检索（默认关）")
    s.add_argument("--fulltext", action="store_true", help="直接全文检索（默认标题检索）")
    s.add_argument("--from", dest="date_from", default="", help="公布日期起 yyyy-mm-dd")
    s.add_argument("--to", dest="date_to", default="", help="公布日期止 yyyy-mm-dd")
    s.add_argument("--sort", choices=["date", "relevance"], default="date", help="排序：date(默认,公布日期降序)/relevance")
    r = sub.add_parser("read"); r.add_argument("url", help="详情 URL 或裸 bbbs")
    r.add_argument("--bbbs", help="法规标识键（给了则直读详情，跳过 URL 解析）")
    r.add_argument("--max-len", type=int, default=12000)
    r.add_argument("--preview", action="store_true", help="条文预览（派生，默认关）")
    o = sub.add_parser("open"); o.add_argument("url")
    d = sub.add_parser("download"); d.add_argument("target", help="详情 URL 或裸 bbbs")
    d.add_argument("--format", choices=["docx", "pdf"], default="docx")
    d.add_argument("--output", "-o", default="", help="落盘路径（默认按标题生成）")
    init_cli(ap, sub)
    ns = ap.parse_args()
    if ns.mode == "search":
        data = _search_driver(ns.keyword, ns.exact, ns.page, ns.size,
                              pages=max(1, ns.pages), status=ns.status,
                              fulltext_fallback=ns.fulltext_fallback,
                              fulltext=ns.fulltext, date_from=ns.date_from, date_to=ns.date_to,
                              sort=ns.sort)
    elif ns.mode == "download":
        data = _download_driver(ns.target, ns.format, ns.output)
    elif ns.mode == "read":
        data = _read_driver(ns.url, ns.max_len, bbbs=getattr(ns, "bbbs", ""))
        if ns.preview and data.get("body"):
            data["preview"] = derive_preview(data["body"])
    else:
        data = eng.open_page(ns.session, ns.url)
        data["mode"] = "open"
    # 落盘、摘要与退出码统一走 _common.finalize（schema_version/fetched_at/status/provenance）。
    from scripts.core._common import finalize as _finalize
    code = _finalize(
        data, "flk", ns.mode, out=ns.out, authority_tier="T1",
        summary_keys=("total_reported", "size", "apiError", "diagnosis", "bbbs", "meta",
                      "content_source", "truncated", "official_files", "format", "path", "bytes"),
    )
    raise SystemExit(code)


if __name__ == "__main__":
    main()
