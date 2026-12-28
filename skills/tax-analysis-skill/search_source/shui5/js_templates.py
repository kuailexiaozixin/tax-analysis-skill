#!/usr/bin/env python3
"""页内 JS 提取器模板（仅含浏览器端脚本，不含 Python 驱动）。"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.core._common import COMMON_JS as _COMMON_JS

_COMMON = r"""
""" + _COMMON_JS + r"""
const pickCont = doc => doc.querySelector('#js_content') || doc.querySelector('.arcContent') || doc.querySelector('.left2') || doc.body;
const readBody = async (doc, url, cfg) => {
  const c = pickCont(doc);
  let body = (c ? (c.textContent || '') : '').trim();
  const rawTitle = doc.title || '';
  const title = rawTitle.replace(/_税\s*屋.*$/, '').trim();
  const statusMark = statusMarker(rawTitle);
  let repealNote = '';
  const ti = body.indexOf('税屋提示');
  if (ti >= 0) repealNote = body.slice(ti, ti + cfg.tipMax).replace(/\s+/g, ' ').trim().slice(0, 300);
  const meta = {};
  const resEl = doc.querySelector('.articleResource');
  const resText = resEl ? (resEl.textContent || '').replace(/\s+/g, ' ').trim() : '';
  if (resText) {
    const pickG = re => { const m = resText.match(re); return m ? m[1].trim() : ''; };
    meta.resource = resText.slice(0, 200);
    meta.source = pickG(/来源[：:]\s*([^\s]+)/);
    meta.author = pickG(/作者[：:]\s*([^\s]+)/);
    meta.views = pickG(/人气[：:]\s*(\d+)/);
    meta.date = pickG(/时间[：:]\s*(\d{4}-\d{1,2}-\d{1,2})/);
  }
  const desEl = doc.querySelector('.articleDes');
  if (desEl) meta.desc = (desEl.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 200);
  const date = cleanDateStr(meta.date || '');
  const am = String(url).match(/\/(\d+)\.html/);
  const aid = am ? am[1] : '';
  const own = new Set();
  [...doc.querySelectorAll('a[href]')].forEach(a => {
    const hm = (a.getAttribute('href') || '').match(new RegExp('/article/\\w+/' + aid + '\\$(\\d+)\\.html$'));
    if (hm) own.add(parseInt(hm[1], 10));
  });
  const pages = [...own].filter(n => n >= 2 && n <= cfg.maxCont).sort((a, b) => a - b);
  const failedPages = [];
  if (pages.length) {
    const more = await Promise.all(pages.map(async n => {
      try {
        const u = String(url).replace(/\/(\d+)\.html/, '/$1$' + n + '.html');
        const resp = await fetch(u, {credentials: 'same-origin'});
        if (!resp.ok) { failedPages.push(n); return ''; }
        const d2 = new DOMParser().parseFromString(await resp.text(), 'text/html');
        const p2 = pickCont(d2);
        return p2 ? (p2.textContent || '').trim() : '';
      } catch (e) { failedPages.push(n); return ''; }
    }));
    body = body + '\n' + more.filter(Boolean).join('\n');
  }
  const fullLength = body.length;
  return {title: title, title_raw: rawTitle, url: url, body: body.slice(0, cfg.maxLen),
    statusMark: statusMark, repealNote: repealNote, date: date, meta: meta,
    continuityPages: pages, failedPages: failedPages, truncated: fullLength > cfg.maxLen, full_length: fullLength};
};
"""

_INP_SEARCH = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    const notes = [];
    const postSearch = async kw => {
      const fd = new URLSearchParams(cfg.fields); fd.set('keyboard', kw);
      const resp = await fetch(cfg.endpoint, {method: 'POST', body: fd, headers: {'Content-Type': 'application/x-www-form-urlencoded'}});
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      return await resp.text();
    };
    const parseList = html => {
      const doc = new DOMParser().parseFromString(html, 'text/html');
      const items = [];
      doc.querySelectorAll('.left2c .xwt2').forEach(it => {
        const a = it.querySelector('.xwt2_a a[href]') || it.querySelector('a[href]');
        if (!a) return;
        const href = (a.getAttribute('href') || '').trim();
        if (!new RegExp(cfg.artRe).test(href)) return;
        const title = (a.textContent || '').replace(/\s+/g, ' ').trim();
        const snip = ((it.querySelector('.xwt2_c') || {}).textContent || '').replace(/\s+/g, ' ').trim();
        const dateEl = it.querySelector('.xwt2_d p.p3');
        const catEl = it.querySelector('.xwt2_d p.p4 a');
        const mark = statusMarker(title);
        items.push({title: title, url: href.startsWith('http') ? href : new URL(href, cfg.site).href,
          snippet: snip.slice(0, 220), date: cleanDateStr(dateEl ? dateEl.textContent : ''),
          category: catEl ? (catEl.textContent || '').trim() : '', status_raw: mark, status: canonStatus(mark)});
      });
      const bodyText = (doc.body ? doc.body.textContent : '').replace(/\s+/g, ' ');
      const tm = bodyText.match(/(\d[\d,]*)\s*条关于.*?的搜索结果/);
      const sm = html.match(/searchid=(\d+)/);
      let maxPage = null;
      const links = [...doc.querySelectorAll('a[href]')].filter(x => /e\/search\/result\/index\.php/.test(x.getAttribute('href') || ''));
      for (const l of links) {
        const txt = (l.textContent || '').trim();
        if (txt === '末页' || txt === '尾页') {
          const mm = (l.getAttribute('href') || '').match(/[?&]page=(\d+)/);
          if (mm) maxPage = Number(mm[1]);
        }
      }
      if (maxPage == null && links.length) {
        let mx = 0;
        for (const l of links) { const mm = (l.getAttribute('href') || '').match(/[?&]page=(\d+)/); if (mm) mx = Math.max(mx, Number(mm[1])); }
        maxPage = mx;
      }
      return {items: items, total: tm ? Number(tm[1].replace(/,/g, '')) : null, searchid: sm ? sm[1] : '',
        maxPage: maxPage, noResult: /没有搜索到相关|没有找到/.test(html)};
    };
    const classify = h => {
      h = String(h || '');
      const waf = (cfg.wafMarks || []).length ? cfg.wafMarks.every(m => h.includes(m)) : false;
      return {waf: waf, rate: !!cfg.rateMark && h.includes(cfg.rateMark)};
    };
    let parsed;
    try {
      const html = await postSearch(cfg.kw);
      const c = classify(html);
      if (c.waf || c.rate)
        return {mode: 'search', keyword: cfg.kw, _cool: c.waf ? 'waf' : 'rate',
          status: 'blocked_antibot', confirmed_empty: false, total: 0, site_total: 0,
          candidates: 0, exactHits: 0, returned: 0, capped: false, rows: [],
          warnings: [{code: c.waf ? 'waf_challenge' : 'rate_limited',
            message: c.waf ? '命中阿里云 WAF JS 挑战页，冷却后重试' : '命中站点搜索间隔限流提示页，冷却后重试'}],
          errors: [], ms: Math.round(performance.now() - t0)};
      parsed = parseList(html);
    }
    catch (e) {
      return {mode: 'search', keyword: cfg.kw, status: 'network_error', rows: [],
        errors: [{code: 'fetch_failed', message: String(e), retryable: true}]};
    }
    const base = {mode: 'search', keyword: cfg.kw, searchid: parsed.searchid, max_page: parsed.maxPage, page: cfg.page,
      provenance: {endpoint: '/e/search/index.php + /e/search/result/index.php', channel: 't2', searchid: parsed.searchid, page: cfg.page}};
    if (parsed.noResult && !parsed.items.length && !parsed.searchid) {
      return Object.assign(base, {status: 'empty_confirmed', confirmed_empty: true, total: 0, site_total: 0, site_total_reported: 0,
        candidates: 0, exactHits: 0, returned: 0, capped: false, rows: [], warnings: [], errors: [], pages: [],
        ms: Math.round(performance.now() - t0)});
    }
    const fetchPage = async pg => {
      if (!parsed.searchid) {
        if (pg === cfg.page) return parsed;
        throw new Error('结果页缺少 searchid，无法翻页');
      }
      const resp = await fetch('/e/search/result/index.php?page=' + pg + '&searchid=' + parsed.searchid, {credentials: 'same-origin'});
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      return parseList(await resp.text());
    };
    const all = [], seen = new Set(), pagesInfo = [];
    let total = parsed.total, maxPage = parsed.maxPage;
    const lastPage = Math.min(cfg.page + cfg.pages - 1, maxPage == null ? cfg.page + cfg.pages - 1 : maxPage);
    for (let pg = cfg.page; pg <= lastPage; pg++) {
      let pageParsed;
      try { pageParsed = await fetchPage(pg); }
      catch (e) { notes.push('第 ' + pg + ' 页抓取失败: ' + e); break; }
      if (pageParsed.total != null) total = pageParsed.total;
      if (pageParsed.maxPage != null) maxPage = pageParsed.maxPage;
      pagesInfo.push({page: pg, count: pageParsed.items.length});
      for (const it of pageParsed.items) { if (seen.has(it.url)) continue; seen.add(it.url); all.push(it); }
      if (!pageParsed.items.length) break;
    }
    if (!all.length) {
      const empty = parsed.noResult || total === 0;
      return Object.assign(base, {status: empty ? 'empty_confirmed' : 'parse_error', confirmed_empty: empty,
        total: total == null ? 0 : total, site_total: total, site_total_reported: total,
        candidates: 0, exactHits: 0, returned: 0, capped: false, rows: [], max_page: maxPage, pages: pagesInfo,
        warnings: notes.map(n => ({code: 'page_failed', message: n})),
        errors: empty ? [] : [{code: 'no_items', message: '结果页存在但未匹配 .left2c .xwt2 条目（容器改版？）'}],
        ms: Math.round(performance.now() - t0)});
    }
    const rows = all.map(it => {
      const am = String(it.url).match(/\/(\d+)\.html/);
      const aid = am ? am[1] : '';
      return {uid: 'shui5:' + (aid || it.url), source: 'shui5', source_type: 'practice', authority_tier: 'T4',
        title: it.title, date: it.date, status_raw: it.status_raw, status: it.status, snippet: it.snippet,
        category: it.category, column: it.category, url: it.url, ids: {aid: aid}, statusMark: it.status_raw,
        raw: {page: cfg.page}};
    });
    // 页内 JS 只交回全量候选；排序与 -n 截断统一在 Python 侧 apply_rank_and_limit 执行
    const taken = rows;
    const warnings = [{code: 'metadata_only', message: 'search 仅返回结果区元数据，不抓正文；正文用 read 模式'}];
    if (notes.length) warnings.push(...notes.map(n => ({code: 'page_failed', message: n})));
    return Object.assign(base, {status: 'ok', total: total, site_total: total, site_total_reported: total,
      candidates: rows.length, exactHits: rows.filter(r => r.title.includes(cfg.kw)).length,
      returned: taken.length, capped: total != null ? total > taken.length : false,
      rows: taken, warnings: warnings, errors: [], max_page: maxPage, pages: pagesInfo,
      ms: Math.round(performance.now() - t0)});
}
"""

_INP_DOC = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    const postTitle = async q => {
      const fd = new URLSearchParams(cfg.fields); fd.set('show', 'title'); fd.set('keyboard', q);
      const resp = await fetch(cfg.endpoint, {method: 'POST', body: fd, headers: {'Content-Type': 'application/x-www-form-urlencoded'}});
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      return await resp.text();
    };
    const parseItems = html => {
      const doc = new DOMParser().parseFromString(html, 'text/html');
      const out = [];
      doc.querySelectorAll('.left2c .xwt2').forEach(it => {
        const a = it.querySelector('.xwt2_a a[href]') || it.querySelector('a[href]');
        if (!a) return;
        const href = (a.getAttribute('href') || '').trim();
        if (!new RegExp(cfg.artRe).test(href)) return;
        const title = (a.textContent || '').replace(/\s+/g, ' ').trim();
        const dateEl = it.querySelector('.xwt2_d p.p3');
        out.push({title: title, url: href.startsWith('http') ? href : new URL(href, cfg.site).href,
          date: cleanDateStr(dateEl ? dateEl.textContent : ''), status_raw: statusMarker(title)});
      });
      return out;
    };
    const raw = cfg.kw.trim();
    const ascii = raw.replace(/[〔〕［］【】]/g, c => ({'〔':'[','〕':']','［':'[','］':']','【':'[','】':']'}[c]));
    const full = ascii.replace(/\[/g, '〔').replace(/\]/g, '〕');
    const core = (ascii.match(/\[\d{4}\]第?\d+号|\d{4}年第\d+号/) || [])[0] || '';
    const queries = [ascii];
    if (full !== ascii) queries.push(full);
    if (core && !queries.includes(core)) queries.push(core);
    const tried = []; let rows = [], used = '';
    try {
      for (const q of queries) {
        const items = parseItems(await postTitle(q));
        const hit = items.filter(a => a.title.includes(q));
        tried.push({query: q, total: items.length, titleHits: hit.length});
        // 档位优先；同档命中按日期降序决定 bodyN 正文抓取预算（不增加上游请求）
        if (hit.length) { used = q; rows = hit.slice().sort((a, b) => String(b.date || '').localeCompare(String(a.date || ''))); break; }
      }
    } catch (e) {
      return {mode: 'doc', doc_number: raw, status: 'network_error', rows: [],
        errors: [{code: 'fetch_failed', message: String(e), retryable: true}]};
    }
    const bodyN = Math.min(cfg.bodyN, rows.length);
    const out = [];
    for (const a of rows.slice(0, bodyN)) {
      const aid = ((String(a.url).match(/\/(\d+)\.html/) || [])[1] || '');
      try {
        const resp = await fetch(a.url, {credentials: 'same-origin'});
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        const d = new DOMParser().parseFromString(await resp.text(), 'text/html');
        const r = await readBody(d, a.url, cfg);
        out.push(Object.assign({}, r, {uid: 'shui5:' + aid, source: 'shui5', source_type: 'practice', authority_tier: 'T4',
          status: canonStatus(r.statusMark), canonical_status: canonStatus(r.statusMark), content_text: r.body,
          content_level: r.body.length >= 200 ? 'full_text' : (r.body.length ? 'abstract_only' : 'empty'),
          ids: {aid: aid}}));
      } catch (e) { out.push({title: a.title, url: a.url, error: String(e), body: '', content_text: ''}); }
    }
    const warnings = rows.length || tried.some(t => t.total) ? [] : [{code: 'no_title_hit', message: '三档文号变换均未命中标题'}];
    return {mode: 'doc', doc_number: raw, status: rows.length ? 'ok' : 'empty_confirmed', confirmed_empty: rows.length === 0,
      queries_tried: tried, used_query: used, site_total: null, site_total_reported: null, candidates: rows.length,
      returned: out.length, capped: rows.length > out.length, rows: out, warnings: warnings, errors: [],
      ms: Math.round(performance.now() - t0),
      provenance: {endpoint: cfg.endpoint, channel: 't2', queries: queries}};
}
"""

_INP_LIST = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    const items = [], seen = new Set(), errors = [];
    let fetched = 0;
    for (let p = 1; p <= cfg.pages; p++) {
      const u = p === 1 ? cfg.url : cfg.url.replace(/(\d+)?\.html$/, '') + '_' + p + '.html';
      let html;
      try {
        const resp = await fetch(u, {credentials: 'same-origin'});
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        html = await resp.text(); fetched++;
      } catch (e) { errors.push({code: 'fetch_failed', message: String(e), page: p, url: u}); break; }
      const doc = new DOMParser().parseFromString(html, 'text/html');
      let added = 0;
      doc.querySelectorAll('a[href]').forEach(a => {
        if (!new RegExp(cfg.artRe).test(a.getAttribute('href') || '')) return;
        if (a.closest('.top, .foot, .foot_L, .header, .head, .nav')) return;
        const href = a.href;
        if (seen.has(href)) return;
        const t = (a.textContent || '').replace(/\s+/g, ' ').trim();
        if (!t) return;
        seen.add(href); added++;
        const mark = statusMarker(t);
        const am = String(href).match(/\/(\d+)\.html/);
        const aid = am ? am[1] : '';
        items.push({uid: 'shui5:' + (aid || href), source: 'shui5', source_type: 'practice', authority_tier: 'T4',
          title: t, url: href, status_raw: mark, status: canonStatus(mark), statusMark: mark, ids: {aid: aid}, raw: {page: p}});
      });
      if (!added) break;
    }
    let status = 'ok';
    if (!fetched && errors.length) status = 'network_error';
    else if (!items.length && fetched) status = 'empty_confirmed';
    return {mode: 'list', url: cfg.url, status: status, confirmed_empty: !items.length && fetched > 0,
      site_total: null, site_total_reported: null, returned: items.length, count: items.length, capped: false,
      rows: items, warnings: (!items.length && fetched) ? [{code: 'no_links_matched', message: '已取回页面但未匹配到文章链接'}] : [],
      errors: errors, ms: Math.round(performance.now() - t0),
      provenance: {endpoint: cfg.url, channel: 't2', pages: cfg.pages}};
}
"""

_INP_READ = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    let html;
    try {
      const resp = await fetch(cfg.url, {credentials: 'same-origin'});
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      html = await resp.text();
    } catch (e) {
      return {mode: 'read', url: cfg.url, status: 'network_error', returned: 0, body: '',
        errors: [{code: 'fetch_failed', message: String(e), retryable: true}], warnings: []};
    }
    const d = new DOMParser().parseFromString(html, 'text/html');
    const r = await readBody(d, cfg.url, cfg);
    const len = r.full_length;
    const warnings = r.failedPages.length ? [{code: 'continuation_failed', message: '续页抓取失败: ' + r.failedPages.join(',')}] : [];
    return {mode: 'read', url: cfg.url, status: len ? 'ok' : 'parse_error', returned: len ? 1 : 0,
      title: r.title, title_raw: r.title_raw, body: r.body, content_text: r.body,
      content_level: len >= 200 ? 'full_text' : (len ? 'abstract_only' : 'empty'),
      date: r.date, meta: r.meta, status_raw: r.statusMark, statusMark: r.statusMark,
      canonical_status: canonStatus(r.statusMark), repealNote: r.repealNote,
      continuityPages: r.continuityPages, failedPages: r.failedPages, truncated: r.truncated, body_length: len,
      ms: Math.round(performance.now() - t0), warnings: warnings,
      errors: len ? [] : [{code: 'empty_body', message: '未能提取正文（容器选择器失效？）'}],
      provenance: {endpoint: cfg.url, channel: 't2'}};
}
"""


