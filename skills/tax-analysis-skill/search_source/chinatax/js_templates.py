#!/usr/bin/env python3
"""页内 JS 提取器模板（仅含浏览器端脚本，不含 Python 驱动）。"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.core._common import COMMON_JS as _COMMON_JS, DOC_NUM_RE as _DOC_NUM_RE

_COMMON = r"""
""" + _COMMON_JS + r"""
    const parseArr = v => {
      if (Array.isArray(v)) return v.map(s => String(s).trim()).filter(Boolean);
      if (typeof v === 'string' && v.trim()) {
        try { const a = JSON.parse(v); if (Array.isArray(a)) return a.map(s => String(s).trim()).filter(Boolean); } catch (e) {}
        return v.split(/[,，]/).map(s => s.trim()).filter(Boolean);
      }
      return [];
    };
    const docNumOf = x => {
      const gov = x.govDoc || {};
      const candidates = [gov.docNum, gov.docNo, x.xxgk_docNo, x.docNum];
      return candidates.map(value => String(value || '').trim()).find(Boolean) || '';
    };
    // 文号识别：由底座 _common.DOC_NUM_RE 单一注入，结构化字段为空时从标题与摘要兜底提取。
    const DOC_NUM_RE = /""" + _DOC_NUM_RE.pattern + r"""/;
    const docNumFromText = (title, snippet) => {
      const text = stripSearchTags(String(title || '') + ' ' + String(snippet || ''));
      const m = DOC_NUM_RE.exec(text);
      return m ? m[0].replace(/\s+/g, '') : '';
    };
    const attachmentsOf = x => (x.appendix || []).filter(a => a && a.appendixName && a.appendixUrl)
      .map(a => ({name: String(a.appendixName).trim(), url: absUrl(a.appendixUrl), type: String(a.appendixType || '').toLowerCase()}));
    const mkRow = (x, label, page) => {
      const url = absUrl(x.url || x.address || x.snapshotUrl);
      const id = String(x.id || url || '');
      const shortId = id.split('_')[0];
      const aging = String(x.xxgk_aging || '').trim();
      const docNum = docNumOf(x);
      const snippetText = String(x.shortContent || x.content || x.abstracts || '');
      const docNumText = docNumFromText(x.title, snippetText);
      const labels = parseArr(x.xxgk_labels);
      const taxTypes = parseArr(x.xxgk_son_taxPolicy);
      const policyTags = parseArr(x.xxgk_taxPolicy);
      return {
        uid: 'chinatax:' + shortId, source: 'chinatax', source_type: 'regulation', authority_tier: 'T1',
        title: String(x.title || '').replace(/\s+/g, ' ').trim(),
        doc_no: docNum, doc_no_norm: docNum,
        doc_num: docNum || docNumText,
        date: cleanDateStr(x.cwrq || x.pubDate || ''),
        department: String(x.siteName || '').trim(),
        status_raw: aging, status: canonStatus(aging),
        tax_types: taxTypes, policy_tags: policyTags, labels: labels,
        effect_level: String(x.xxgk_effectLevel || '').trim(),
        snippet: snippetText.replace(/\s+/g, ' ').trim().slice(0, 300),
        url: url, attachments: attachmentsOf(x),
        ids: {article_id: id, short_id: shortId, channel_id: x.channelId || ''},
        raw: {id: x.id, xxgk_aging: aging, xxgk_son_taxPolicy: x.xxgk_son_taxPolicy, xxgk_taxPolicy: x.xxgk_taxPolicy, label: x.label || label, page: page},
        docNum: docNum, aging: aging, effect: String(x.xxgk_effectLevel || '').trim(),
        taxType: x.xxgk_son_taxPolicy || '', label: x.label || label
      };
    };
"""

# 页内 JS（fetch/DOM 提取）：async cfg => {...}
_INP_SEARCH = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    const labels = cfg.label ? [cfg.label] : cfg.labels;
    const rows = [], seen = new Set(), totals = {}, pagesFetched = [];
    for (const label of labels) {
      for (let p = cfg.page; p < cfg.page + cfg.pages; p++) {
        const pms = new URLSearchParams({siteCode: cfg.siteCode, searchWord: cfg.kw, pageNum: String(p), pageSize: '10', label, column: '', orderBy: cfg.orderBy});
        if (cfg.aging) pms.set('xxgkAging', cfg.aging);
        if (cfg.effect) pms.set('xxgkEffectLevel', cfg.effect);
        if (cfg.taxType) pms.set('xxgkSonTaxPolicy', cfg.taxType);
        if (cfg.dateFrom) pms.set('cwrqStart', cfg.dateFrom + ' 00:00:00');
        if (cfg.dateTo) pms.set('cwrqEnd', cfg.dateTo + ' 23:59:59');
        if (cfg.inTitle) pms.set('show', 'title');
        let j;
        try {
          const resp = await fetch(cfg.searchApi + '?' + pms.toString());
          if (!resp.ok) throw new Error('HTTP ' + resp.status);
          j = await resp.json();
        } catch (e) {
          return {mode: 'search', keyword: cfg.kw, status: 'network_error', rows: [],
            errors: [{code: 'fetch_failed', message: String(e), retryable: true, hint: '接口请求失败：' + label + ' page ' + p}]};
        }
        const rowsHere = (j && j.searchResultAll && j.searchResultAll.searchTotal) || [];
        const tot = Number((j && j.searchResultAll && j.searchResultAll.total) || 0);
        totals[label] = tot;
        pagesFetched.push({label: label, page: p, total: tot, returned: rowsHere.length});
        rowsHere.forEach(x => {
          const row = mkRow(x, label, p);
          if (!row.url || seen.has(row.uid) || seen.has(row.url)) return;
          seen.add(row.uid); seen.add(row.url); rows.push(row);
        });
        if (rowsHere.length === 0) break;
      }
    }
    const siteTotal = Object.keys(totals).reduce((a, k) => a + totals[k], 0);
    const exact = rows.filter(r => r.title.includes(cfg.kw));
    const score = r => r.title.includes(cfg.kw) ? 2 : (((r.tax_types || []).some(t => t.includes(cfg.kw) || cfg.kw.includes(t)) || (r.snippet || '').includes(cfg.kw)) ? 1 : 0);
    rows.sort((a, b) => score(b) - score(a));
    const taken = cfg.n > 0 ? rows.slice(0, cfg.n) : rows;
    const warnings = [{code: 'page_size_fixed_10', message: '上游 pageSize 固定为 10，已按标签与页逐页抓取合并去重'}];
    if (!rows.length && siteTotal > 0) warnings.push({code: 'page_out_of_range', message: '当前 --page 超出结果范围（site_total=' + siteTotal + '）'});
    const out = {
      mode: 'search', keyword: cfg.kw,
      status: rows.length ? 'ok' : 'empty_confirmed',
      confirmed_empty: rows.length === 0,
      total: siteTotal, site_total: siteTotal, site_total_reported: siteTotal, label_totals: totals,
      candidates: rows.length, exactHits: exact.length, returned: taken.length,
      capped: siteTotal > taken.length, rows: taken,
      page: cfg.page, pages: cfg.pages, pages_fetched: pagesFetched,
      ms: Math.round(performance.now() - t0), warnings: warnings,
      provenance: {endpoint: cfg.searchApi, channel: 't2', labels: labels, page_start: cfg.page, page_size: 10}
    };
    return out;
}
"""

_INP_DOC = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    const m = cfg.doc.match(/^(.*?)(\d{4})\s*年?\s*第?\s*(\d+)\s*号?$/);
    if (!m) {
      return {mode: 'doc', doc_number: cfg.doc, status: 'parse_error', rows: [],
        errors: [{code: 'bad_doc_number', message: '文号需含年份与序号，如 国家税务总局公告2026年第18号'}]};
    }
    const docType = m[1].trim(), docYear = m[2], docNo = m[3];
    const pms = new URLSearchParams({siteCode: cfg.siteCode, searchWord: '', pageNum: '0', pageSize: '10', label: '', column: '', docType: docType, docYear: docYear, docNo: docNo});
    let j;
    try {
      const resp = await fetch(cfg.searchApi + '?' + pms.toString());
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      j = await resp.json();
    } catch (e) {
      return {mode: 'doc', doc_number: cfg.doc, status: 'network_error', rows: [],
        errors: [{code: 'fetch_failed', message: String(e), retryable: true}]};
    }
    const all = ((j && j.searchResultAll && j.searchResultAll.searchTotal) || []).map(x => mkRow(x, x.label || '', 0));
    const hit = all.filter(x => (x.doc_no && x.doc_no.includes(cfg.doc)) || x.title.includes(cfg.doc) || (x.doc_no && cfg.doc.includes(x.doc_no)));
    const rows = hit.length ? hit : all;
    const total = Number((j && j.searchResultAll && j.searchResultAll.total) || 0);
    return {mode: 'doc', doc_number: cfg.doc, status: rows.length ? 'ok' : 'empty_confirmed', confirmed_empty: rows.length === 0,
      total: total, site_total: total, site_total_reported: total, matched: hit.length,
      candidates: all.length, returned: rows.length, capped: total > rows.length, rows: rows,
      ms: Math.round(performance.now() - t0),
      warnings: (hit.length || !all.length) ? [] : [{code: 'doc_no_exact_miss', message: '未按文号字段命中，返回接口候选供核对'}],
      provenance: {endpoint: cfg.searchApi, channel: 't2', docType: docType, docYear: docYear, docNo: docNo}};
}
"""

_INP_LIST = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    const fd = new URLSearchParams({channelId: cfg.channelId, page: String(cfg.page), size: String(cfg.size)});
    let j;
    try {
      const resp = await fetch(cfg.listApi, {method: 'POST', body: fd, headers: {'Content-Type': 'application/x-www-form-urlencoded'}});
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      j = await resp.json();
    } catch (e) {
      return {mode: 'list', channelId: cfg.channelId, status: 'network_error', rows: [],
        errors: [{code: 'fetch_failed', message: String(e), retryable: true}]};
    }
    const data = (j && j.results && j.results.data) || {};
    const rows = (data.results || []).map(x => {
      const meta = {};
      (x.domainMetaList || []).forEach(g => (g.resultList || []).forEach(kv => { if (kv && kv.key) meta[kv.key] = kv.value == null ? '' : String(kv.value); }));
      const aging = String(meta.aging || '').trim();
      const url = absUrl(x.url || x.redirectUrl || '');
      const cm = String(url).match(/c(\d+)\/content\.html/);
      const shortId = cm ? cm[1] : url;
      const docNum = String(meta.writtentext || meta.docNo || '').trim();
      return {
        uid: 'chinatax:' + shortId, source: 'chinatax', source_type: 'regulation', authority_tier: 'T1',
        title: String(x.title || x.subTitleHtml || x.titleHtml || '').replace(/\s+/g, ' ').trim(),
        doc_no: docNum, doc_no_norm: docNum,
        date: cleanDateStr(meta.writtendate || x.publishedTimeStr || ''),
        status_raw: aging, status: canonStatus(aging),
        tax_types: parseArr(meta.taxpolicy), policy_tags: parseArr(meta.labels),
        effect_level: String(meta.effectlevel || '').trim(), department: String(meta.writtendepartments || '').trim(),
        url: url, snippet: String(x.subTitleHtml || '').slice(0, 300),
        ids: {article_id: '', short_id: shortId, channel_id: cfg.channelId},
        raw: {channelName: x.channelName || '', meta: meta},
        docNum: docNum, aging: aging, effect: String(meta.effectlevel || '').trim(),
        taxType: String(meta.taxpolicy || ''), channelName: x.channelName || ''
      };
    });
    const total = Number(data.total || 0);
    const out = {mode: 'list', channelId: cfg.channelId, status: rows.length ? 'ok' : 'upstream_bug',
      total: total, site_total: total, site_total_reported: total, returned: rows.length,
      capped: total > rows.length, rows: rows, page: cfg.page, size: cfg.size,
      ms: Math.round(performance.now() - t0), warnings: [], errors: [],
      provenance: {endpoint: cfg.listApi, channel: 't2', channelId: cfg.channelId}};
    if (!rows.length) {
      out.errors = [{code: 'empty_channel', message: '该 channelId 未返回条目；请确认使用 32 位哈希频道 ID（如 470b437b304f434396500a1e2edc7f28）'}];
    }
    return out;
}
"""

# 兜底：主检索失败时按已知频道枚举栏目清单，按关键词标题匹配剪枝，标注来源。
_INP_FALLBACK = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    const rows = [], seen = new Set(), totals = {};
    const channels = cfg.channels;
    for (const [name, cid] of Object.entries(channels)) {
      const fd = new URLSearchParams({channelId: cid, page: '1', size: String(cfg.size)});
      let j;
      try {
        const resp = await fetch(cfg.listApi, {method: 'POST', body: fd,
          headers: {'Content-Type': 'application/x-www-form-urlencoded'}});
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        j = await resp.json();
      } catch (e) { continue; }
      const data = (j && j.results && j.results.data) || {};
      totals[name] = Number(data.total || 0);
      (data.results || []).forEach(x => {
        const meta = {};
        (x.domainMetaList || []).forEach(g => (g.resultList || []).forEach(kv => {
          if (kv && kv.key) meta[kv.key] = kv.value == null ? '' : String(kv.value);
        }));
        const title = String(x.title || x.subTitleHtml || x.titleHtml || '').replace(/\s+/g, ' ').trim();
        if (!title.includes(cfg.kw)) return;
        const url = absUrl(x.url || x.redirectUrl || '');
        const cm = String(url).match(/c(\d+)\/content\.html/);
        const shortId = cm ? cm[1] : url;
        if (!url || seen.has(shortId) || seen.has(url)) return;
        seen.add(shortId); seen.add(url);
        const aging = String(meta.aging || '').trim();
        rows.push({
          uid: 'chinatax:' + shortId, source: 'chinatax', source_type: 'regulation', authority_tier: 'T1',
          title: title,
          doc_no: String(meta.writtentext || meta.docNo || '').trim(),
          doc_no_norm: String(meta.writtentext || meta.docNo || '').trim(),
          doc_num: String(meta.writtentext || meta.docNo || '').trim(),
          date: cleanDateStr(meta.writtendate || x.publishedTimeStr || ''),
          status_raw: aging, status: canonStatus(aging),
          tax_types: parseArr(meta.taxpolicy), policy_tags: parseArr(meta.labels),
          effect_level: String(meta.effectlevel || '').trim(),
          snippet: String(x.subTitleHtml || '').replace(/\s+/g, ' ').trim().slice(0, 300),
          url: url, attachments: [],
          ids: {article_id: '', short_id: shortId, channel_id: cid},
          raw: {channelName: name, meta: meta},
          docNum: String(meta.writtentext || meta.docNo || '').trim(),
          aging: aging, effect: String(meta.effectlevel || '').trim(),
          taxType: String(meta.taxpolicy || ''), channelName: name
        });
      });
    }
    return {mode: 'fallback', keyword: cfg.kw, status: rows.length ? 'ok' : 'empty_confirmed',
      total: Object.values(totals).reduce((a, b) => a + b, 0),
      rows: cfg.n > 0 ? rows.slice(0, cfg.n) : rows, candidates: rows.length, returned: cfg.n > 0 ? Math.min(cfg.n, rows.length) : rows.length,
      channel_totals: totals, ms: Math.round(performance.now() - t0),
      warnings: [], errors: [],
      provenance: {endpoint: cfg.listApi, channel: 't2-fallback', channels: Object.keys(cfg.channels)}};
}
"""

_INP_ASSOC = r"""
async cfg => {
""" + _COMMON + r"""
    const t0 = performance.now();
    const shortId = String(cfg.articleId || '').trim().split('_')[0];
    if (!/^\d+$/.test(shortId)) {
      return {mode: 'assoc', article_id: String(cfg.articleId || ''), status: 'parse_error', returned: 0, rows: [],
        errors: [{code: 'bad_article_id', message: 'article_id 需为数字 ID 或 数字_哈希_站点 复合 ID'}]};
    }
    let j;
    try {
      const fd = new URLSearchParams({id: shortId});
      const resp = await fetch(cfg.assocApi, {method: 'POST', body: fd, headers: {'Content-Type': 'application/x-www-form-urlencoded'}});
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      j = await resp.json();
    } catch (e) {
      return {mode: 'assoc', article_id: String(cfg.articleId || ''), short_id: shortId, status: 'network_error', returned: 0, rows: [],
        errors: [{code: 'fetch_failed', message: String(e), retryable: true}]};
    }
    const data = (j && j.results && j.results.data) || {};
    const rs = Array.isArray(data.results) ? data.results : [];
    const article = rs[0] && typeof rs[0] === 'object' ? rs[0] : null;
    const groups = rs[1] && typeof rs[1] === 'object' ? rs[1] : {};
    const names = ['policyDocument', 'policyInterpretation', 'policyGuidance', 'policyQA'];
    const norm = (item, group) => {
      const id = String(item.id || '').split('_')[0];
      const aging = String(item.aging || '').trim();
      return {group: group, id: id, uid: 'chinatax:' + id, title: String(item.title || item.docTitle || '').trim(),
        url: absUrl(item.url || ''), status_raw: aging, status: canonStatus(aging),
        effect_level: String(item.effectlevel || '').trim(), writtentext: String(item.writtentext || '').trim()};
    };
    const out = {mode: 'assoc', article_id: String(cfg.articleId || ''), short_id: shortId,
      ms: Math.round(performance.now() - t0), api_total: data.total == null ? null : data.total,
      counts: {}, warnings: [], errors: [], provenance: {endpoint: cfg.assocApi, channel: 't2', short_id: shortId}};
    names.forEach(n => { out[n] = (Array.isArray(groups[n]) ? groups[n] : []).map(x => norm(x, n)); });
    const links = [];
    names.forEach(n => { out.counts[n] = out[n].length; out[n].forEach(x => links.push(x)); });
    out.links = links;
    if (article) {
      const meta = {};
      (article.domainMetaList || []).forEach(g => (g.resultList || []).forEach(kv => { if (kv && kv.key && kv.value) meta[kv.key] = String(kv.value); }));
      const content = String(article.content || '');
      out.article = {id: String(article.id || shortId), title: String(article.title || '').trim(), url: absUrl(article.url || ''),
        date: cleanDateStr(article.publishedTimeStr || ''), published_time: article.publishedTimeStr || '',
        content: content, content_length: content.length, meta: meta};
    }
    out.returned = links.length;
    out.rows = links;
    out.site_total = links.length;
    out.site_total_reported = links.length;
    out.capped = false;
    if (links.length) out.status = 'ok';
    else if (article) out.status = 'ok';
    else { out.status = 'empty_confirmed'; out.confirmed_empty = true;
      out.warnings.push({code: 'no_association', message: '关联接口未返回本文或关联条目（id 是否有效？）'}); }
    return out;
}
"""

# read 的页内正文提取（maxLen => {...}）
_INP_READ = r"""
maxLen => {
    const zs = document.querySelector('.zscont');
    const conts = [...document.querySelectorAll('.arc_cont')];
    const real = conts.find(c => !zs || !zs.contains(c));
    const node = real || conts[0] || document.querySelector('.TRS_Editor') || document.body;
    const body = (node.innerText || node.textContent || '').trim();
    const tables = [...document.querySelectorAll('.arc_cont table')];
    const th = [...document.querySelectorAll('h1,h2,h3')].map(e => (e.innerText || '').trim()).find(t => t && t.length >= 4 && !/登录|纠错/.test(t));
    return {doc_title: (th || document.title || '').slice(0, 120), body: body.slice(0, maxLen), full_length: body.length,
      tableCount: tables.length, tables: tables.map(t => (t.innerText || t.textContent || '').trim().slice(0, maxLen))};
}
"""


