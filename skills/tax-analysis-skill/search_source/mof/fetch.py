#!/usr/bin/env python3
"""财政部取数：search/doc/list/read 四模式（统一信封 + 进程内 CDP）。

技术底座：pywebview 壳 + 进程内 Playwright connect_over_cdp 直连。
取数 = 驱动侧（Python 导航/翻页/上游 5xx 重试）+ 页内提取（页内 JS 经 _engine.evaluate 在壳页执行）。
  search  财政部统一搜索（channelid 区分税政司 231440 / 关税司 230825），perpage=20、page 1 基翻页，
          取够 -n 即停；仅保留 *.mof.gov.cn 文章链接，过滤导航噪声与重复 URL；总数仅作近似值；
  doc     标题/文号定位（复用 search，按标题命中过滤）；
  list    栏目清单（栏目页取文章链接）；
  read    单篇正文：meta(ArticleTitle/PubDate/ContentSource/Keywords)、正文首行文号、附件 PDF（仅 mof.gov.cn）；
统一信封/退出码/UTF-8 由 scripts/core/_common.py 提供。
前置：shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""

from __future__ import annotations

import re
import sys
import time
import urllib.parse
import argparse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))  # 共用基座 _engine
from scripts.fetch import _engine as eng # noqa: E402
from scripts.core._common import FetchError, fail, finalize, setup_stdio # noqa: E402

SOURCE = "mof"
TIER = "T1"
# 站点接口配置（站点改版时集中调整本配置区）
SITE = "https://szs.mof.gov.cn"
SEARCH_API = "https://search.mof.gov.cn/was5/web/search"
# 司局频道：税政司（税制改革与税收政策）、关税司（关税与进出口税则）
CHANNELS = {"税政司": "231440", "关税司": "230825"}
CHANNEL_ALIASES = {"szs": "税政司", "gss": "关税司", "all": "all", "全部": "all"}
ARTICLE_RE = r"/t\d{8}_\d+\.htm"
PERPAGE = 20
# 上游 5xx（502/503）重试定案：首次失败后仅重试 1 次，仍失败如实报 upstream_bug（不静默、不伪造）。
# 定案收敛为 1 次以减轻对故障端压力；服务端间歇故障保留端点与诊断，修复即自动恢复。
UPSTREAM_RETRY = 1

# 行规范化（页内执行，不依赖 DOM）
_NORM = r"""
    const normRow = (r) => {
      const m = String(r.url || '').match(/\/t(\d{4})(\d{2})(\d{2})_(\d+)\.htm/);
      const date = m ? (m[1] + '-' + m[2] + '-' + m[3]) : '';
      const id = m ? (m[1] + m[2] + m[3] + '_' + m[4]) : r.url;
      const dept = /gss\.mof\.gov\.cn/i.test(r.url) ? '关税司' : (/szs\.mof\.gov\.cn/i.test(r.url) ? '税政司' : r.channel);
      const srcType = /zhengcejiedu/.test(r.url) ? 'interpretation' : (/zhengcefabu/.test(r.url) ? 'policy_document' : 'news');
      return {uid: 'mof:' + id, source: 'mof', source_type: srcType, authority_tier: 'T1',
        title: r.title, doc_no: '', date: date, status_raw: '', status: 'unknown',
        snippet: r.snippet || '', url: r.url, channel: r.channel, department: dept,
        ids: {article_id: id, channel: r.cid}, raw: {channel: r.channel, page: r.page}};
    };
"""

# 结果页 DOM 解析（页内执行）
_EXTRACT = r"""
    const extractItems = (cfg2) => {
      const re = new RegExp(cfg2.artRe);
      const blockRe = /\/(guanyuwomen|jigoushezhi|about|english|jgsz)\//i;
      const map = new Map();
      document.querySelectorAll('a[href]').forEach(a => {
        const rawHref = a.getAttribute('href') || '';
        if (!re.test(rawHref)) return;
        let u; try { u = new URL(rawHref, location.href); } catch (e) { return; }
        if (!/(^|\.)mof\.gov\.cn$/i.test(u.hostname)) return;
        if (/^search\./i.test(u.hostname)) return;
        if (blockRe.test(u.pathname)) return;
        const url = u.protocol + '//' + u.host + u.pathname;
        const text = (a.innerText || a.textContent || '').replace(/\s+/g, ' ').trim();
        const looksUrl = /^https?:\/\//i.test(text) || /mofgovcn/i.test(text);
        let snippet = '';
        const item = a.closest('dl, li, tr');
        if (item) { const dd = item.querySelector('dd'); snippet = ((dd || item).innerText || '').replace(/\s+/g, ' ').trim().slice(0, 180); }
        const prev = map.get(url);
        if (text.length >= 4 && !looksUrl) {
          if (!prev || (prev.title || '').length < 4) map.set(url, {title: text.slice(0, 200), url: url, snippet: snippet});
        } else if (!prev) {
          map.set(url, {title: '', url: url, snippet: snippet});
        }
      });
      const items = [...map.values()].filter(r => (r.title || '').length >= 4);
      const bodyText = (document.body.innerText || '').replace(/\s+/g, ' ');
      const m = bodyText.match(/(?:为您找到的结果约|结果约)\s*([\d,]+)\s*个/);
      const noResult = /没有找到|未找到相关|找不到/.test(bodyText) || (!m && items.length === 0);
      const hasNext = [...document.querySelectorAll('a[href]')].some(a => {
        const h = a.getAttribute('href') || '';
        return new RegExp('[?&]page=' + (cfg2.p + 1) + '(&|$)').test(h);
      });
      return {rows: items, totalText: m ? m[0] : '', total: m ? parseInt(m[1].replace(/,/g, ''), 10) : null, noResult: noResult, hasNext: hasNext};
    };
"""

_INP_PAGE_EXTRACT = r"""
cfg => {
""" + _EXTRACT + r"""
    return extractItems(cfg);
}
"""

_INP_NORM = r"""
items => {
""" + _NORM + r"""
    return items.map(normRow);
}
"""

_INP_LIST = r"""
cfg => {
""" + _EXTRACT + r"""
    const got = extractItems({artRe: cfg.artRe, p: 0});
    const outRows = got.rows.map(r => ({title: r.title, url: r.url, snippet: r.snippet, channel: '', cid: ''}));
    return {got: got, rawRows: outRows};
}
"""

_INP_READ = r"""
maxLen => {
    const metaOf = n => { const el = document.querySelector('meta[name="' + n + '"]'); return el ? (el.getAttribute('content') || '').trim() : ''; };
    const metas = {ArticleTitle: metaOf('ArticleTitle'), PubDate: metaOf('PubDate'), ContentSource: metaOf('ContentSource'), Keywords: metaOf('Keywords'), Description: metaOf('Description')};
    const zoom = document.querySelector('.my_doccontent .TRS_Editor') || document.querySelector('.my_doccontent') || document.querySelector('.TRS_Editor') || document.querySelector('#Zoom') || document.querySelector('.TRS_UEDITOR') || document.querySelector('.content');
    let body = zoom ? (zoom.innerText || '') : '';
    if (!body.trim()) {
      const cands = [...document.querySelectorAll('div,article,td')].map(el => ({el: el, len: (el.innerText || '').trim().length, p: el.querySelectorAll('p').length}))
        .filter(x => x.len > 150 && x.len < 60000 && x.p >= 1).sort((a, b) => b.p - a.p || b.len - a.len);
      body = cands[0] ? (cands[0].el.innerText || '') : (document.body.innerText || '');
    }
    body = body.replace(/\r/g, '').replace(/\n{3,}/g, '\n\n').trim();
    const flat = body.replace(/\s+/g, ' ').trim();
    let docNo = '';
    const dm = flat.slice(0, 500).match(/([\u4e00-\u9fa5A-Za-z0-9《》（）()、\s]{2,80}?(?:公告|令|通知|批复|函|决定)\s*(?:(?:[〔\[（(]\s*\d{4}\s*[〕\]）)])|(?:\d{4}\s*年))\s*第?\s*\d+\s*号)|([\u4e00-\u9fa5]{2,20}[〔\[]\s*\d{4}\s*[〕\]]\s*第?\s*\d+\s*号)/);
    if (dm) docNo = dm[0].replace(/\s+/g, ' ').trim().slice(0, 120);
    const atts = [], seenA = new Set();
    [...document.querySelectorAll('a[href]')].forEach(a => {
      const href = a.href || '';
      if (!/\.(pdf|docx?|xlsx?|zip|wps|et)(\?|$)/i.test(href)) return;
      let u; try { u = new URL(href, location.href); } catch (e) { return; }
      if (!/(^|\.)mof\.gov\.cn$/i.test(u.hostname)) return;
      const key = u.href.split('#')[0];
      if (seenA.has(key)) return; seenA.add(key);
      const name = (a.innerText || a.textContent || '').replace(/\s+/g, ' ').trim() || decodeURIComponent(key.split('/').pop().split('?')[0]);
      const ext = (key.match(/\.([a-z0-9]+)(\?|$)/i) || [])[1] || '';
      atts.push({name: name.slice(0, 120), url: key, type: String(ext).toLowerCase()});
    });
    const h1 = document.querySelector('h1');
    const title = (metas.ArticleTitle || (h1 ? h1.innerText.trim() : '') || document.title || '').trim();
    return {title: title.slice(0, 160), metas: metas, body: body.slice(0, maxLen), full_length: body.length, doc_no: docNo, attachments: atts};
}
"""


def _goto_page(url: str, wait_ms: int = 300, retries: int | None = None) -> tuple[bool, str]:
    """驱动侧 goto + 上游 5xx（502/503）等待重试。retries 缺省用 UPSTREAM_RETRY（定案 1 次）。

    返回 (ok, lastErr)。5xx 重试耗尽后如实返回，不静默；非 5xx 的 4xx 不重试直接返回。
    """
    if retries is None:
        retries = UPSTREAM_RETRY
    last = ''
    for attempt in range(retries + 1):  # 首次 + 重试次数
        st = eng.navigate(url, wait_ms=0)
        if st == 200:
            return True, ''
        last = f'HTTP {st}' if st else 'none'
        if 0 < st < 500:  # 4xx 非故障，不重试
            break
        if attempt < retries:
            eng.wait(1200 * (attempt + 1))
    if wait_ms:
        eng.wait(wait_ms)
    return False, last


def _search_driver(mode: str, kw: str, n: int, chans: dict, channelLabel: str,
                   page_start: int, pages_max: int) -> dict:
    t0 = time.time()
    raw_rows: list[dict] = []
    seen: set[str] = set()
    warnings: list[dict] = []
    errors: list[dict] = []
    pages_fetched: list[dict] = []
    channel_totals: dict[str, int] = {}
    total_text = ''

    for name, cid in chans.items():
        p = page_start
        while p < page_start + pages_max:
            if p > page_start and mode == "search" and len(raw_rows) >= n:
                break
            u = (f"{SEARCH_API}?channelid={cid}&searchword={urllib.parse.quote(kw)}"
                 f"&perpage={PERPAGE}&page={p}")
            ok, last_err = _goto_page(u, wait_ms=300, retries=UPSTREAM_RETRY)
            if not ok:
                errors.append({"code": "http_error", "message": last_err or "goto failed",
                               "channel": name, "page": p, "url": u, "retryable": True})
                break
            try:
                got = eng.evaluate(_INP_PAGE_EXTRACT, {"artRe": ARTICLE_RE, "p": p})
            except (RuntimeError, TimeoutError, OSError):
                # 导航刚结束 execution context 被销毁的竞态：短暂等待后重试一次
                eng.wait(800)
                try:
                    got = eng.evaluate(_INP_PAGE_EXTRACT, {"artRe": ARTICLE_RE, "p": p})
                except (RuntimeError, TimeoutError, OSError) as exc:
                    errors.append({"code": "page_failed", "message": str(exc)[:160],
                                   "channel": name, "page": p, "retryable": True})
                    break
            pages_fetched.append({"channel": name, "page": p, "count": len(got["rows"]),
                                  "totalText": got["totalText"], "hasNext": got["hasNext"]})
            if got.get("totalText"):
                total_text = got["totalText"]
            if got.get("total") is not None:
                channel_totals[name] = got["total"]
            added = 0
            for r in got["rows"]:
                if r["url"] in seen:
                    continue
                seen.add(r["url"])
                raw_rows.append({**r, "channel": name, "cid": cid, "page": p})
                added += 1
            if not added or not got.get("hasNext"):
                break
            p += 1

    site_total_approx = sum(channel_totals.values()) if channel_totals else None
    out_rows = eng.evaluate(_INP_NORM, raw_rows)
    matched = None
    row_out = out_rows
    if mode == "doc":
        hit = [r for r in out_rows if kw in r.get("title", "")]
        matched = len(hit)
        row_out = hit if hit else out_rows
        if not hit and out_rows:
            warnings.append({"code": "doc_exact_miss", "message": "未按标题命中，返回检索候选供核对"})

    taken = row_out if n <= 0 else row_out[:n]
    if total_text:
        warnings.append({"code": "total_approx", "message": "上游总数为近似值（多次请求可能不一致），原文：" + total_text})
    status = "ok"
    confirmed_empty = False
    hint = ""
    if not taken:
        if errors:
            status = "network_error"
        else:
            status = "empty_confirmed"
            confirmed_empty = True
            hint = "上游明确返回 0 条（无结果文案）；可改用 --channel all 或 --channel szs 查询"
    capped = (site_total_approx is not None and site_total_approx > len(taken)) or len(row_out) > len(taken)
    out = {
        "mode": mode, "keyword": kw, "status": status, "confirmed_empty": confirmed_empty, "hint": hint,
        "total": site_total_approx, "site_total": None, "site_total_reported": site_total_approx,
        "site_total_approx": site_total_approx, "site_total_text": total_text,
        "channel_totals": channel_totals, "channel": channelLabel,
        "candidates": len(out_rows), "matched": matched, "returned": len(taken), "capped": capped,
        "rows": taken, "page": page_start, "pages": pages_fetched,
        "warnings": warnings, "errors": errors, "ms": int((time.time() - t0) * 1000),
        "provenance": {"endpoint": SEARCH_API, "channel": "t3", "channels": chans,
                        "perpage": PERPAGE, "total_text": total_text},
    }
    if mode == "doc":
        out["doc_number"] = kw
    return out


def _list_driver(url: str) -> dict:
    t0 = time.time()
    ok, last_err = _goto_page(url, wait_ms=300, retries=UPSTREAM_RETRY)
    if not ok:
        return {"mode": "list", "url": url, "status": "network_error", "rows": [],
                "errors": [{"code": "http_error", "message": last_err or 'goto failed', "retryable": True}]}
    got = eng.evaluate(_INP_LIST, {"artRe": ARTICLE_RE})
    raw = got["rawRows"]
    out_rows = eng.evaluate(_INP_NORM, [{**r, "channel": "", "cid": ""} for r in raw])
    status = "ok" if out_rows else "empty_confirmed"
    return {
        "mode": "list", "url": url, "status": status, "confirmed_empty": not out_rows,
        "site_total": None, "site_total_reported": None, "returned": len(out_rows), "capped": False,
        "rows": out_rows, "count": len(out_rows),
        "warnings": [] if out_rows else [{"code": "no_links_matched", "message": "页面未匹配到文章链接（栏目改版？）"}],
        "errors": [], "ms": int((time.time() - t0) * 1000),
        "provenance": {"endpoint": url, "channel": "t3"},
    }


def _read_driver(url: str, max_len: int) -> dict:
    t0 = time.time()
    ok, err = _goto_page(url, wait_ms=400, retries=UPSTREAM_RETRY)
    if not ok:
        return {"mode": "read", "url": url, "status": "network_error", "returned": 0,
                "errors": [{"code": "http_error", "message": err or 'goto failed', "retryable": True}],
                "warnings": []}
    eng.wait(400)
    d = eng.evaluate(_INP_READ, max_len)
    length = d["full_length"]
    keywords = [s.strip() for s in re.split(r"[;；,，、]", d["metas"].get("Keywords") or "") if s.strip()]
    dm = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", d["metas"].get("PubDate") or "")
    date = f"{dm.group(1)}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}" if dm else ""
    status = "ok"
    warns = []
    if not length:
        if d["attachments"]:
            status = "partial"
            warns.append({"code": "body_empty_attachments_only", "message": "正文容器为空，仅有附件；正文可能在 PDF 中"})
        else:
            status = "parse_error"
    return {
        "mode": "read", "url": url, "status": status, "returned": 1 if (length or d["attachments"]) else 0,
        "title": d["title"], "date": date, "publisher_dept": d["metas"].get("ContentSource", ""),
        "keywords": keywords, "doc_no": d["doc_no"], "body": d["body"], "content_text": d["body"],
        "content_level": "full_text" if length >= 200 else ("abstract_only" if length else ("skeleton_only" if d["attachments"] else "empty")),
        "attachments": d["attachments"], "metas": d["metas"], "meta_raw": d["metas"],
        "truncated": len(d["body"]) < length, "body_length": length, "ms": int((time.time() - t0) * 1000),
        "warnings": warns,
        "errors": [] if status != "parse_error" else [{"code": "empty_body", "message": "未能提取正文（容器选择器失效？）"}],
        "provenance": {"endpoint": url, "channel": "t3"},
    }



def resolve_channels(value: str | None) -> tuple[dict[str, str], str]:
    """--channel 同时接受 税政司/关税司 与 szs/gss/all 别名。"""
    if not value:
        return dict(CHANNELS), "全部(税政司,关税司)"
    key = value.strip()
    alias = CHANNEL_ALIASES.get(key.lower(), key)
    if alias in ("all", "全部"):
        return dict(CHANNELS), "全部(税政司,关税司)"
    if alias in CHANNELS:
        return {alias: CHANNELS[alias]}, alias
    raise ValueError(f"未知司局: {value!r}（可用：szs=税政司, gss=关税司, all）")


def main() -> None:
    setup_stdio()
    from scripts.core._common import init_cli
    init_cli()
    ap = argparse.ArgumentParser(description="财政部取数（统一信封 + 进程内 CDP）")
    ap.add_argument("--session", default="tax", help="（兼容）CDP 会话名；取数经 TAX_CDP_ENDPOINT 直连壳")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)

    s = sub.add_parser("search", help="关键词检索（财政部统一搜索，按司局 channelid）")
    s.add_argument("keyword")
    s.add_argument("-n", "--limit", dest="n", type=int, default=0)
    s.add_argument("--channel", help="司局：szs/税政司、gss/关税司、all（默认全部）")
    s.add_argument("--page", type=int, default=1, help="起始页（1 基，默认 1）")
    s.add_argument("--pages", type=int, default=3, help="每司局最多抓取页数（默认 3）")

    d = sub.add_parser("doc", help="标题/文号定位（复用 search）")
    d.add_argument("doc_number")
    d.add_argument("--channel", help="司局：szs/税政司、gss/关税司、all（默认全部）")

    l = sub.add_parser("list", help="栏目清单（栏目页取文章链接）")
    l.add_argument("url")

    r = sub.add_parser("read", help="单篇正文（meta+文号+附件）")
    r.add_argument("url")
    r.add_argument("--max-len", type=int, default=12000)

    init_cli(ap, sub)
    ns = ap.parse_args()
    out_path = getattr(ns, "out", None)

    try:
        if ns.mode in ("search", "doc"):
            try:
                chans, label = resolve_channels(ns.channel)
            except ValueError as exc:
                ap.error(str(exc))
            if ns.mode == "search":
                data = _search_driver("search", ns.keyword, ns.n, chans, label,
                                      max(1, ns.page), max(1, ns.pages))
            else:
                data = _search_driver("doc", ns.doc_number.strip(), 40, chans, label, 1, 1)
        elif ns.mode == "list":
            data = _list_driver(ns.url)
        else:
            data = _read_driver(ns.url, max(1000, ns.max_len))
    except FetchError as exc:
        fail(SOURCE, ns.mode, out_path, exc.status, exc.message, exc.detail, TIER)
    except eng.ShellNotReady as exc:
        fail(SOURCE, ns.mode, out_path, "shell_unavailable", str(exc), None, TIER)

    code = finalize(
        data, SOURCE, ns.mode, out=out_path, authority_tier=TIER,
        summary_keys=("channel", "site_total_text", "pages", "count", "date", "publisher_dept", "doc_no", "attachments"),
    )
    raise SystemExit(code)


if __name__ == "__main__":
    main()
