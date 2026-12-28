#!/usr/bin/env python3
"""中国税务报 / 中国税网取数：search/doc/list/read 四模式（统一信封 + 进程内 CDP）。

技术底座：pywebview 壳 + 进程内 Playwright connect_over_cdp 直连。
取数 = 驱动侧（Python 导航/重试）+ 页内 fetch（页内 JS 经 _engine.evaluate 在壳页执行）。
  search  /xy/Search.do?keyword= 解析 foundNum/article[]；单次上限 20 条，capped=true + result_capped 告警；
          --sort date 时追加 &sort=date（官方唯一有效排序参数，实测 2026-12-27），
          官方已按发布时间降序返回，本地只去重与截断、保留官方顺序；
          --sort relevance（默认）为本地相关性分层；
          按频道与 URL 映射 source_type；按 articleid/url 去重；保留全部候选（不按标题剪枝丢弃）；
  doc     文号/标题定位（复用 search，标题/文号/摘要命中）；
  list    栏目清单（栏目页翻页取文章链接）；
  read    单篇正文（段落密度定位正文容器，取 innerText）；
统一信封/退出码/UTF-8 由 scripts/core/_common.py 提供。
前置：shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""

from __future__ import annotations

import json
import sys
import argparse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))  # 共用基座 _engine
from scripts.fetch import _engine as eng # noqa: E402
from scripts.core.normalize import COMMON_JS as _COMMON_JS, TITLE_STATUS_JS # noqa: E402
from scripts.core.ranking import SORT_CHOICES, apply_rank_and_limit # noqa: E402
from scripts.core._common import FetchError, fail, finalize, setup_stdio # noqa: E402

SOURCE = "ctaxnews"
TIER = "T2"
# 站点接口配置（站点改版时仅需修改此处）
SITE = "https://www.ctaxnews.com.cn"
SEARCH_API = SITE + "/xy/Search.do"
ARTICLE_RE = r"/\d{4}-\d{2}/\d{2}/content_\d+\.html"
UPSTREAM_MAX = 20  # Search.do 单次最多返回条数（翻页参数实测无效）

# 官方排序（2026-12-27 实测）：Search.do 唯一有效 sort 参数为 date（发布时间降序）；
# relevance/orderbypubtime/publishTime 等值官方均 500（Solr 无对应 sort 字段），
# 官方高级搜索页的排序下拉在 HTML 中亦为注释状态。
# relevance 档 = 本地相关性分层（不透传官方，SORT_CHOICES）；date 档 = 官方透传排序。
CLI_SORT_CHOICES = tuple(SORT_CHOICES) + ("date",)

# 页内公共 JS（注入 evaluate 上下文）
_COMMON = r"""
""" + _COMMON_JS + TITLE_STATUS_JS + r"""
    const mapType = (node, url, src) => {
      const s = String(node || '') + ' ' + String(src || '');
      if (/法规/.test(String(node || '')) || /\/law\//.test(String(url || ''))) return 'regulation';
      if (/政策|公告|文件/.test(String(node || '')) && !/专家|研究|探讨|实务|观点/.test(String(node || ''))) return 'regulation';
      if (/解读|答疑|问答/.test(s)) return 'interpretation';
      if (/专家|研究|探讨|实务|观点|推荐/.test(String(node || ''))) return 'practice';
      return 'news';
    };
    const mkRow = (x, cap) => {
      const title = String(x.title || '').replace(/\s+/g, ' ').trim();
      const snippet = String(x.enpcontent || x.Abstract || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
      const aid = String(x.articleid == null ? '' : x.articleid).trim();
      const url = String(x.url || x.urlpad || '').trim();
      const statusRaw = titleStatusMarker(stripSearchTags(title));
      return {
        uid: 'ctaxnews:' + (aid || url), source: 'ctaxnews', source_type: mapType(x.nodesearchname, url, x.sourcename), authority_tier: 'T2',
        title: title, doc_no: String(x.subtitle || '').trim(), date: cleanDateStr(x.date || x.author || ''),
        issuer: String(x.introtitle || '').trim(),
        status_raw: statusRaw, status: canonStatus(statusRaw),
        column: String(x.nodesearchname || '').trim(), source_name: String(x.sourcename || '').trim(),
        snippet: snippet.slice(0, cap || 8000), url: url,
        ids: {articleid: aid, channel: x.channel == null ? '' : String(x.channel), siteid: x.siteid == null ? '' : String(x.siteid)},
        raw: x, summary: snippet.slice(0, 200)
      };
    };
"""

_INP_SEARCH = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    let j;
    try {
      const sortQ = cfg.sort === 'date' ? '&sort=date' : '';
      const resp = await fetch(cfg.api + '?keyword=' + encodeURIComponent(cfg.kw) + sortQ, {credentials: 'same-origin'});
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      j = await resp.json();
    } catch (e) {
      return {mode: 'search', keyword: cfg.kw, status: 'network_error', rows: [],
        errors: [{code: 'fetch_failed', message: String(e), retryable: true}]};
    }
    const arts = Array.isArray(j.article) ? j.article : [];
    const rows = [], seen = new Set();
    arts.forEach(x => {
      const row = mkRow(x, cfg.cap);
      if (!row.url) return;
      const key = String(x.articleid == null ? '' : x.articleid).trim() || row.url;
      if (seen.has(key)) return;
      seen.add(key); rows.push(row);
    });
    const foundNum = Number(j.foundNum || 0);
    // 页内 JS 只交回全量候选；排序与 -n 截断统一在 Python 侧 apply_rank_and_limit 执行
    const taken = rows;
    const warnings = [], errors = [];
    const serverCapped = foundNum > arts.length;
    if (serverCapped) warnings.push({code: 'result_capped', max: 20, found_num: foundNum,
      message: '上游 Search.do 单次最多返回 20 条（foundNum=' + foundNum + '），翻页参数无效，无法继续翻页；本次已返回 ' + arts.length + ' 条'});
    const capped = serverCapped;
    let status = 'ok';
    if (!rows.length) {
      status = foundNum === 0 ? 'empty_confirmed' : 'upstream_bug';
      if (status === 'upstream_bug') errors.push({code: 'found_but_no_rows', message: 'foundNum=' + foundNum + ' 但 article[] 无有效行'});
    } else if (capped) status = 'partial';
    return {mode: 'search', keyword: cfg.kw, status: status, confirmed_empty: rows.length === 0 && foundNum === 0,
      total: foundNum, site_total: foundNum, site_total_reported: foundNum, found_num: foundNum, start: Number(j.start || 0),
      candidates: rows.length, exactHits: rows.filter(r => r.title.includes(cfg.kw)).length,
      returned: taken.length, capped: capped, rows: taken, warnings: warnings, errors: errors,
      ms: Math.round(performance.now() - t0),
      provenance: {endpoint: cfg.api, channel: 't2', limit: cfg.n, upstream_max: 20}};
}
"""

_INP_DOC = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    let j;
    try {
      const sortQ = cfg.sort === 'date' ? '&sort=date' : '';
      const resp = await fetch(cfg.api + '?keyword=' + encodeURIComponent(cfg.doc) + sortQ, {credentials: 'same-origin'});
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      j = await resp.json();
    } catch (e) {
      return {mode: 'doc', doc_number: cfg.doc, status: 'network_error', rows: [],
        errors: [{code: 'fetch_failed', message: String(e), retryable: true}]};
    }
    const arts = Array.isArray(j.article) ? j.article : [];
    const all = [], seen = new Set();
    arts.forEach(x => {
      const row = mkRow(x, cfg.cap);
      if (!row.url) return;
      const key = String(x.articleid == null ? '' : x.articleid).trim() || row.url;
      if (seen.has(key)) return;
      seen.add(key); all.push(row);
    });
    const hit = all.filter(r => r.title.includes(cfg.doc) || (r.doc_no && r.doc_no.includes(cfg.doc)) || (r.snippet || '').includes(cfg.doc));
    const pool = hit.length ? hit : all; const rows = pool;
    const foundNum = Number(j.foundNum || 0);
    const warnings = hit.length ? [] : (all.length ? [{code: 'doc_exact_miss', message: '未按标题/文号/摘要命中，返回检索候选供核对'}] : []);
    return {mode: 'doc', doc_number: cfg.doc, status: rows.length ? 'ok' : 'empty_confirmed', confirmed_empty: rows.length === 0,
      total: foundNum, site_total: foundNum, site_total_reported: foundNum, matched: hit.length,
      candidates: all.length, returned: rows.length, capped: foundNum > rows.length, rows: rows,
      warnings: warnings, ms: Math.round(performance.now() - t0),
      provenance: {endpoint: cfg.api, channel: 't2'}};
}
"""

_INP_LIST = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    const arts = [], seen = new Set();
    let fetched = 0; const errors = [];
    for (let p = 1; p <= cfg.pages; p++) {
      const u = p === 1 ? cfg.url : cfg.url.replace(/(\.html)?$/, '_' + p + '.html');
      let html;
      try {
        const resp = await fetch(u, {credentials: 'same-origin'});
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        html = await resp.text();
        fetched++;
      } catch (e) { errors.push({code: 'fetch_failed', message: String(e), page: p, url: u}); continue; }
      const doc = new DOMParser().parseFromString(html, 'text/html');
      doc.querySelectorAll('a[href]').forEach(a => {
        if (!new RegExp(cfg.artRe).test(a.getAttribute('href') || '')) return;
        const href = a.href;
        if (seen.has(href)) return;
        const t = (a.textContent || '').replace(/\s+/g, ' ').trim();
        if (!t) return;
        seen.add(href);
        const statusRaw = titleStatusMarker(stripSearchTags(t));
        const dm = href.match(/\/(\d{4})-(\d{2})\/(\d{2})\/content_(\d+)\.html/);
        arts.push({uid: 'ctaxnews:' + (dm ? dm[4] : href), source: 'ctaxnews', source_type: 'news', authority_tier: 'T2',
          title: t, date: dm ? (dm[1] + '-' + dm[2] + '-' + dm[3]) : '', status_raw: statusRaw, status: canonStatus(statusRaw),
          url: href, column: '', snippet: '', ids: {articleid: dm ? dm[4] : ''}, raw: {url: href}});
      });
    }
    let status = 'ok';
    if (!fetched) status = 'network_error';
    else if (!arts.length) status = 'empty_confirmed';
    return {mode: 'list', url: cfg.url, status: status, confirmed_empty: !arts.length && fetched > 0,
      site_total: null, site_total_reported: null, returned: arts.length, capped: false, rows: arts,
      count: arts.length, pages: cfg.pages, warnings: (!arts.length && fetched) ? [{code: 'no_links_matched', message: '已取回页面但未匹配到文章链接（栏目改版？）'}] : [],
      errors: errors, ms: Math.round(performance.now() - t0),
      provenance: {endpoint: cfg.url, channel: 't2', pages: cfg.pages}};
}
"""

_INP_READ = r"""
maxLen => {
    const cands = [...document.querySelectorAll('article, .content, .detail, .wrap, div')].map(el => ({
      el: el, len: ((el.innerText || '') + '').trim().length, p: el.querySelectorAll('p').length
    })).filter(x => x.len > 200 && x.len < 60000 && x.p >= 2).sort((a, b) => b.len - a.len);
    const best = cands[0];
    const body = best ? (best.el.innerText || '').trim() : (document.body.innerText || '').trim();
    const h1 = document.querySelector('h1');
    return {doc_title: (h1 ? h1.innerText.trim() : (document.title || '').trim()).slice(0, 140),
      body: body.slice(0, maxLen), full_length: body.length,
      container: best ? (String(best.el.className || '') + '#' + String(best.el.id || '')).slice(0, 60) : ''};
}
"""


def _fetch(fn_js: str, cfg: dict, entry: str = SITE,
           wait_ms: int = 1000, nav_wait: str = "commit") -> dict:
    try:
        eng.navigate(entry, wait_ms, wait_until=nav_wait)
        return eng.evaluate(fn_js, cfg)
    except eng.ShellNotReady as exc:
        raise FetchError("shell_unavailable", str(exc)) from exc


def _read_driver(url: str, max_len: int) -> dict:
    import time
    t0 = time.time()
    err = ''
    ok = False
    for _ in range(2):
        st = eng.navigate(url, wait_ms=0)
        if st == 200:
            ok = True
            break
        err = ('HTTP ' + str(st)) if st else 'no response'
        eng.wait(1000)
    if not ok:
        return {"mode": "read", "url": url, "status": "network_error", "returned": 0,
                "errors": [{"code": "http_error", "message": err or 'goto failed', "retryable": True}],
                "warnings": [], "ms": int((time.time() - t0) * 1000)}
    eng.wait(400)
    d = eng.evaluate(_INP_READ, max_len)
    length = d["full_length"]
    return {
        "mode": "read", "url": url, "status": "ok" if length else "parse_error", "returned": 1 if length else 0,
        "title": d["doc_title"], "body": d["body"], "content_text": d["body"],
        "content_level": "full_text" if length >= 200 else ("abstract_only" if length else "empty"),
        "truncated": len(d["body"]) < length, "container": d["container"], "body_length": length,
        "ms": int((time.time() - t0) * 1000), "warnings": [],
        "errors": [] if length else [{"code": "empty_body", "message": "正文容器为空"}],
        "provenance": {"endpoint": url, "channel": "t2"},
    }



def main() -> None:
    setup_stdio()
    from scripts.core._common import init_cli
    init_cli()
    ap = argparse.ArgumentParser(description="中国税务报取数（统一信封 + 进程内 CDP）")
    ap.add_argument("--session", default="tax", help="（兼容）CDP 会话名；取数经 TAX_CDP_ENDPOINT 直连壳")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)

    s = sub.add_parser("search", help="关键词检索（Search.do，单次上限 20 条）")
    s.add_argument("keyword")
    s.add_argument("-n", "--limit", dest="n", type=int, default=0)
    s.add_argument("--sort", choices=CLI_SORT_CHOICES, default="relevance",
                   help="relevance=本地相关性分层（默认）；date=官方按发布时间降序（透传官方 sort=date）")
    s.add_argument("--max-len", type=int, default=8000, help="单条摘要最大长度")

    d = sub.add_parser("doc", help="文号/标题定位（复用 search）")
    d.add_argument("doc_number")
    d.add_argument("-n", "--limit", dest="n", type=int, default=UPSTREAM_MAX)
    d.add_argument("--sort", choices=CLI_SORT_CHOICES, default="relevance",
                   help="relevance=本地相关性分层（默认）；date=官方按发布时间降序（透传官方 sort=date）")
    d.add_argument("--max-len", type=int, default=8000)

    l = sub.add_parser("list", help="栏目清单（栏目页翻页取文章链接）")
    l.add_argument("url")
    l.add_argument("--pages", type=int, default=1)

    r = sub.add_parser("read", help="单篇正文")
    r.add_argument("url")
    r.add_argument("--max-len", type=int, default=12000)

    init_cli(ap, sub)
    ns = ap.parse_args()
    out = getattr(ns, "out", None)

    try:
        if ns.mode == "search":
            cfg = {"kw": ns.keyword, "n": ns.n, "sort": ns.sort, "api": SEARCH_API,
                   "cap": max(200, ns.max_len)}
            data = _fetch(_INP_SEARCH, cfg)
            apply_rank_and_limit(data, ns.keyword, ns.sort, ns.n,
                                 ordered=(ns.sort == "date"))
        elif ns.mode == "doc":
            cfg = {"doc": ns.doc_number.strip(), "n": ns.n, "sort": ns.sort,
                   "api": SEARCH_API, "cap": max(200, ns.max_len)}
            data = _fetch(_INP_DOC, cfg)
            apply_rank_and_limit(data, ns.doc_number.strip(), ns.sort, ns.n,
                                 ordered=(ns.sort == "date"))
        elif ns.mode == "list":
            cfg = {"url": ns.url, "pages": max(1, ns.pages), "artRe": ARTICLE_RE}
            data = _fetch(_INP_LIST, cfg)
        else:
            data = _read_driver(ns.url, max(1000, ns.max_len))
    except FetchError as exc:
        fail(SOURCE, ns.mode, out, exc.status, exc.message, exc.detail, TIER)

    code = finalize(
        data, SOURCE, ns.mode, out=out, authority_tier=TIER,
        summary_keys=("found_num", "container", "count", "pages", "sort", "truncation_loss"),
    )
    raise SystemExit(code)


if __name__ == "__main__":
    main()
