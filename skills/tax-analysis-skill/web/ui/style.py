#!/usr/bin/env python3
"""页面静态样式与脚本。"""

CSS = r"""
*, *::before, *::after {
  user-select: text; -webkit-user-select: text;
}
:root {
  --bg: #f2f6fb;
  --surface: #ffffff;
  --surface-2: #f8fafc;
  --ink: #16223a;
  --muted: #5b6880;
  --line: #dbe3ef;
  --brand: #125b87;
  --brand-dark: #0c4368;
  --accent: #0b7a75;
  --danger: #b42318;
  --ok: #0f7b4f;
  --warn: #a15c00;
  --radius: 14px;
  --shadow: 0 10px 30px rgba(22, 34, 58, .08);
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  color: var(--ink);
  background: linear-gradient(180deg, #eaf3fb 0, #f5f8fc 360px, #f5f8fc 100%);
  font-family: 'Segoe UI', 'Microsoft YaHei', 'PingFang SC', system-ui, -apple-system, sans-serif;
  line-height: 1.62;
  font-size: 15px;
}
a { color: var(--brand); text-decoration: none; }
a:hover { text-decoration: underline; }
button, input, select { font: inherit; }
:focus-visible { outline: 3px solid #58a6d6; outline-offset: 2px; }
.sr-only {
  position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
  overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
}
.app { max-width: 1120px; margin: 0 auto; padding: 26px 18px 48px; }
.hero {
  background: linear-gradient(135deg, #0e4f77 0%, #0e6a78 58%, #11756f 100%);
  color: #f8fcff; border-radius: 22px; padding: 30px 30px 24px;
  box-shadow: 0 18px 44px rgba(12, 67, 104, .25);
}
.hero-slim { padding: 18px 24px; margin-bottom: 18px; }
.brand-title { margin: 0; font-size: 1.85rem; letter-spacing: .02em; }
.brand-sub { margin: 6px 0 0; color: #d7edf5; font-size: .95rem; }
.search-form {
  margin-top: 20px; background: rgba(255, 255, 255, .10);
  border: 1px solid rgba(255, 255, 255, .24); border-radius: var(--radius);
  padding: 16px;
}
.search-row { display: flex; gap: 10px; }
.search-status { min-height: 20px; margin-top: 8px; font-size: .84rem; color: #d7edf5; }
.htmx-indicator { display: none; }
.htmx-request .htmx-indicator { display: inline; }
.htmx-request.search-form { opacity: .94; }
.search-input {
  flex: 1; min-width: 0; padding: 13px 15px; border-radius: 10px;
  border: 1px solid #c7d6e6; background: #fff; color: var(--ink);
  font-size: 1.02rem;
}
.btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  padding: 9px 15px; border-radius: 10px; border: 1px solid var(--line);
  background: var(--surface); color: var(--ink); cursor: pointer;
  transition: background .15s ease, border-color .15s ease, transform .1s ease;
  text-decoration: none; white-space: nowrap;
}
.btn:hover { background: var(--surface-2); border-color: #b9c7db; text-decoration: none; }
.btn:active { transform: translateY(1px); }
.btn-primary { background: var(--accent); border-color: var(--accent); color: #f8fcff; font-weight: 600; }
.btn-primary:hover { background: #096a66; border-color: #096a66; }
.btn-search { padding-left: 26px; padding-right: 26px; font-size: 1rem; }
.btn-ghost { background: transparent; }
.btn-link { color: var(--brand); background: transparent; border-color: transparent; padding-left: 6px; padding-right: 6px; }
.btn-close { margin-left: auto; }
.quick-taxes { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; align-items: center; }
.quick-label { color: #d7edf5; font-size: .86rem; }
.quick-tax {
  border: 1px solid rgba(255, 255, 255, .42); background: rgba(255, 255, 255, .12);
  color: #f8fcff; border-radius: 999px; padding: 5px 13px; cursor: pointer;
}
.quick-tax:hover { background: rgba(255, 255, 255, .24); }
.hero .filters { margin-top: 14px; padding-top: 14px; border-top: 1px dashed rgba(255, 255, 255, .32); }
.hero .field-label { color: #e4f2f8; }
.hero .input { background: #fff; color: var(--ink); }
.filters-toggle-row { display: flex; justify-content: flex-start; margin-top: 12px; }
.filters-toggle {
  display: inline-flex; align-items: center; gap: 6px; cursor: pointer;
  border: 1px solid rgba(255, 255, 255, .42); background: rgba(255, 255, 255, .12);
  color: #e4f2f8; border-radius: 9px; padding: 6px 12px; font-size: .86rem;
}
.filters-toggle:hover { background: rgba(255, 255, 255, .24); }
.filters-toggle[aria-expanded="true"] { background: rgba(255, 255, 255, .26); }
.filters-wrap { margin-top: 10px; }
.filters-wrap[hidden] { display: none; }
.filters { display: flex; flex-wrap: wrap; gap: 12px 16px; align-items: flex-end; }
.field { display: flex; flex-direction: column; gap: 4px; min-width: 132px; }
.field-label { font-size: .84rem; color: var(--muted); font-weight: 600; }
.input {
  padding: 8px 10px; border-radius: 9px; border: 1px solid #c7d3e2;
  background: #fff; color: var(--ink); min-height: 38px;
}
.top-nav { display: flex; flex-wrap: wrap; gap: 16px; margin-top: 18px; font-size: .9rem; }
.top-nav a { color: #e4f2f8; border-bottom: 1px solid transparent; padding-bottom: 2px; }
.top-nav a:hover { border-bottom-color: #f8fcff; text-decoration: none; }
.main { display: flex; flex-direction: column; gap: 20px; margin-top: 22px; }
.card {
  background: var(--surface); border: 1px solid var(--line);
  border-radius: var(--radius); padding: 20px 22px; box-shadow: var(--shadow);
}
.section-head { display: flex; align-items: baseline; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
.section-title, .results-title, .guide-title, .health-title, .tool-title { margin: 0; font-size: 1.18rem; }
.section-desc { margin: 4px 0 0; color: var(--muted); font-size: .9rem; }
.results-head, .guide-head, .health-head, .tool-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.results-scope { margin: 0; color: var(--muted); font-size: .88rem; }
.results-count { margin: 10px 0 0; font-weight: 600; }
.source-tag { display: inline-flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: .82rem; color: var(--muted); }
.source-name { color: var(--ink); font-weight: 600; }
.badge {
  display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px;
  font-size: .76rem; font-weight: 600; border: 1px solid var(--line);
  background: var(--surface-2); color: var(--muted);
}
.badge-live { color: var(--ok); background: #eaf7f0; border-color: #bfe5d1; }
.badge-official { color: #1b5e20; background: #e9f5ea; border-color: #b9dfbd; }
.badge-tier { color: var(--brand-dark); background: #edf6fc; border-color: #c5e0f0; }
.badge-level { color: #3b4657; background: #f1f4f8; border-color: #d7dfe8; }
.status-valid { color: var(--ok); background: #eaf7f0; border-color: #bfe5d1; }
.status-repealed { color: var(--danger); background: #fdeeec; border-color: #f4c7c2; }
.status-revised, .status-not_yet_effective { color: var(--warn); background: #fff6e6; border-color: #f0d7a8; }
.status-unknown { color: var(--muted); background: var(--surface-2); }
.tax-norm {
  margin-top: 12px; padding: 9px 12px; border-radius: 10px;
  background: #eef7f8; border: 1px solid #c9e5e7; font-size: .9rem;
}
.tax-label { font-weight: 600; }
.source-summary, .failed-sources, .health-sources {
  display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 10px; font-size: .85rem;
}
.summary-label { color: var(--muted); }
.source-chip {
  display: inline-flex; padding: 2px 8px; border-radius: 999px; cursor: pointer;
  background: var(--surface-2); border: 1px solid var(--line); font-size: .8rem;
  color: inherit; font-family: inherit;
}
.source-chip.is-active { background: var(--accent); color: #fff; border-color: var(--accent); }
.source-chip-failed { color: var(--danger); background: #fdf1f0; border-color: #f3cbc7; }
.results-list { display: flex; flex-direction: column; gap: 14px; margin-top: 14px; }
.results-pager {
  display: flex; flex-wrap: wrap; gap: 6px; align-items: center; justify-content: center;
  margin-top: 16px;
}
.results-pager button {
  padding: 4px 10px; border-radius: 6px; border: 1px solid var(--line);
  background: var(--surface-2); color: inherit; cursor: pointer; font-family: inherit;
}
.results-pager button.is-active { background: var(--accent); color: #fff; border-color: var(--accent); }
.results-pager button:disabled { opacity: .45; cursor: default; }
.results-pager .pager-info { color: var(--muted); margin-left: 8px; font-size: .82rem; }
.result-card {
  border: 1px solid var(--line); border-radius: 12px; padding: 15px 16px;
  background: #fcfdff; cursor: pointer;
}
.card-head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.verified-note { font-size: .76rem; color: var(--muted); background: #f3f7fb; border: 1px solid #d9e6f0; border-radius: 6px; padding: 2px 6px; }
.result-heading { margin: 9px 0 0; font-size: 1.05rem; }
.result-title { color: var(--brand-dark); }
.result-title-nolink { color: var(--ink); }
.result-meta { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-top: 6px; color: var(--muted); font-size: .84rem; }
.result-snippet { margin: 9px 0 0; color: #334155; }
mark { background: #ffe89a; color: inherit; padding: 0 2px; border-radius: 3px; }
.card-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 12px; }
.card-note { color: var(--muted); font-size: .78rem; margin-right: auto; }
.detail-slot { margin-top: 0; }
.detail-panel { margin-top: 12px; border-color: #b9d4e5; background: #f8fbfe; box-shadow: none; padding: 16px; }
.detail-head { display: flex; align-items: flex-start; gap: 10px; }
.detail-title { margin: 0; font-size: 1.05rem; }
.detail-tags { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 8px; }
.detail-tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 14px; border-bottom: 1px solid var(--line); padding-bottom: 8px; }
.detail-tab {
  border: 1px solid var(--line); background: #fff; border-radius: 8px;
  padding: 6px 12px; cursor: pointer; color: var(--muted);
}
.detail-tab.is-active { background: var(--brand); border-color: var(--brand); color: #f8fcff; font-weight: 600; }
.detail-tab-panel { display: none; padding-top: 12px; }
.detail-tab-panel.is-active { display: block; }
.detail-section-title { margin: 0 0 8px; font-size: .98rem; }
.detail-status { margin: 0 0 4px; font-weight: 600; }
.detail-origin, .detail-conclusion-note, .detail-basis-line, .detail-basis-snippet { margin: 4px 0; }
.detail-body { margin-top: 8px; padding: 12px 14px; background: #fff; border: 1px solid var(--line); border-radius: 10px; }
.detail-body-paragraph { margin: 0 0 8px; white-space: pre-wrap; word-break: break-word; }
.notice { margin: 10px 0 0; padding: 10px 12px; border-radius: 10px; background: #f0f7fb; border: 1px solid #cfe3ee; }
.notice-error { background: #fdf1f0; border-color: #f3cbc7; color: #7a1a12; }
.diagnosis { margin: 8px 0 0; color: var(--muted); font-size: .86rem; }
.retry-row { margin-top: 12px; }
.relax-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 12px; }
.disclaimer { margin: 14px 0 0; color: var(--muted); font-size: .8rem; border-top: 1px dashed var(--line); padding-top: 10px; }
.guide-form { margin-top: 12px; }
.radio-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 8px; margin-bottom: 12px; }
.radio-card {
  display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 9px 11px;
  border: 1px solid var(--line); border-radius: 10px; background: #fbfdff; cursor: pointer;
}
.radio-card:has(input:checked) { border-color: var(--brand); background: #eef6fc; }
.radio-label { font-weight: 600; font-size: .9rem; }
.radio-hint { color: var(--muted); font-size: .78rem; flex-basis: 100%; padding-left: 22px; }
.guide-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.guide-hint { color: var(--muted); font-size: .88rem; }
.guide-summary { margin-top: 10px; }
.guide-summary-line, .guide-target { margin: 4px 0; }
.guide-target { font-weight: 600; color: var(--brand-dark); }
.tool-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 12px; margin-top: 14px; }
.tool-card { border: 1px solid var(--line); border-radius: 12px; padding: 14px; background: #fbfdff; display: flex; flex-direction: column; gap: 8px; }
.tool-name { margin: 0; font-size: .98rem; }
.tool-desc { margin: 0; color: var(--muted); font-size: .84rem; min-height: 2.6em; }
.tool-result { margin-top: 14px; }
.tool-result:empty { display: none; }
.tool-filled, .tool-note, .tool-diagnosis, .tool-page-title, .tool-inputs-count { margin: 6px 0; }
.tool-result-text { margin-top: 8px; padding: 10px 12px; background: #f8fafc; border: 1px solid var(--line); border-radius: 10px; }
.tool-result-line { margin: 0 0 4px; white-space: pre-wrap; }
.tool-table { margin-top: 8px; border: 1px solid var(--line); border-radius: 10px; overflow: hidden; }
.tool-row { padding: 6px 10px; border-bottom: 1px solid var(--line); font-size: .86rem; }
.tool-row:last-child { border-bottom: 0; }
.raw-receipt { margin-top: 12px; font-size: .82rem; }
.raw-receipt summary { cursor: pointer; color: var(--muted); }
.raw-receipt pre { overflow-x: auto; background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 10px; font-size: .78rem; }
.health-status { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 8px; }
.health-endpoint { color: var(--muted); font-size: .86rem; }
.health-message, .health-cdp, .health-diagnosis, .health-time { margin: 6px 0; }
.health-time { color: var(--muted); font-size: .82rem; }
.footer { margin-top: 24px; color: var(--muted); font-size: .82rem; }
.footer-disclaimer { margin: 0; }
@media (max-width: 640px) {
  .app { padding: 14px 12px 32px; }
  .hero { padding: 20px 16px 18px; border-radius: 16px; }
  .brand-title { font-size: 1.45rem; }
  .search-row { flex-direction: column; }
  .btn-search { width: 100%; }
  .card { padding: 15px; }
  .field { flex: 1 1 140px; }
}
@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
  .btn { transition: none; }
}

/* 应用内详情模态：覆盖层 + 返回按钮 */
.modal-overlay {
  position: fixed; inset: 0; z-index: 100; display: flex; align-items: flex-start;
  justify-content: center; padding: 4vh 16px; background: rgba(8, 22, 34, .55);
  overflow-y: auto;
}
.modal-overlay[hidden] { display: none; }
.modal {
  width: min(960px, 100%); max-height: 92vh; overflow-y: auto;
  background: #fff; border-radius: 14px; box-shadow: 0 18px 48px rgba(0,0,0,.22);
}
.modal-head { display: flex; justify-content: flex-start; padding: 12px 16px; border-bottom: 1px solid var(--line); }
.modal-body { padding: 16px 20px; }
"""

JS = r"""
(function () {
  /* 源标签筛选与分页：默认聚合展示全部、每页固定条数，点击源标签只看该源。 */
  var state = { source: 'all', page: 1, size: 10 };
  var rendering = false;
  function renderResults() {
    var list = document.querySelector('.results-list');
    var pager = document.getElementById('results-pager');
    if (!list || !pager) return;
    rendering = true;
    try {
      state.size = parseInt(list.getAttribute('data-page-size'), 10) || 10;
      var cards = Array.prototype.slice.call(list.querySelectorAll('.result-card'));
      /* 按后端稳定排序位次仅移动现有节点，增量到达不重建 DOM、不打断阅读与滚动 */
      cards.sort(function (a, b) {
        return (parseInt(a.getAttribute('data-order'), 10) || 0) -
               (parseInt(b.getAttribute('data-order'), 10) || 0);
      });
      cards.forEach(function (c) { list.appendChild(c); });
      var visible = cards.filter(function (c) {
        return state.source === 'all' || c.getAttribute('data-source') === state.source;
      });
      var pages = Math.max(1, Math.ceil(visible.length / state.size));
      if (state.page > pages) state.page = pages;
      cards.forEach(function (c) { c.hidden = true; });
      visible.slice((state.page - 1) * state.size, state.page * state.size)
        .forEach(function (c) { c.hidden = false; });
      pager.innerHTML = '';
      if (visible.length <= state.size) return;
      var mk = function (label, page, disabled, active) {
        var b = document.createElement('button');
        b.type = 'button'; b.textContent = label;
        if (active) b.className = 'is-active';
        if (disabled) b.disabled = true;
        b.addEventListener('click', function () { state.page = page; renderResults(); });
        pager.appendChild(b);
      };
      mk('上一页', state.page - 1, state.page <= 1, false);
      for (var p = 1; p <= pages; p++) mk(String(p), p, false, p === state.page);
      mk('下一页', state.page + 1, state.page >= pages, false);
      var info = document.createElement('span');
      info.className = 'pager-info';
      info.textContent = '第 ' + state.page + ' / ' + pages + ' 页 · 共 ' + visible.length + ' 条';
      pager.appendChild(info);
    } finally {
      rendering = false;
      /* 丢弃 renderResults 自身移动/重建节点产生的变更记录，避免观察器自激循环 */
      if (window.__taxResultsObserver) window.__taxResultsObserver.takeRecords();
    }
  }
  function onSwap(evt) {
    var tgt = evt && evt.target;
    var ctx = evt && evt.detail && evt.detail.ctx;
    var swap = ctx && ctx.swap || '';
    var full = (tgt && tgt.id === 'results' && (!swap || swap.indexOf('outerHTML') >= 0)) ||
      (ctx && typeof ctx.target === 'string' && ctx.target.trim() === '#results' &&
       (!swap || swap.indexOf('outerHTML') >= 0));
    if (full) { state.source = 'all'; state.page = 1; }
    renderResults();
  }
  document.addEventListener('htmx:after:swap', onSwap);
  document.addEventListener('htmx:afterSwap', onSwap);
  /* htmx 4 的 OOB 回包事件源是已被替换掉的占位节点，事件不会冒泡到 document；
     观察 .main 子树：#results 内部 OOB 追加卡片/替换摘要与槽位到达后都重排分页与源筛选，
     仅整块换出 #results（节点身份变化）时重置筛选与页码。 */
  function watchResults() {
    if (window.__taxResultsObserver || !window.MutationObserver) return;
    var root = document.querySelector('.main') || document.body;
    if (!root) return;
    window.__taxResultsNode = document.getElementById('results');
    window.__taxResultsObserver = new MutationObserver(function (muts) {
      if (rendering) return;
      var current = document.getElementById('results');
      if (current !== window.__taxResultsNode) {
        window.__taxResultsNode = current;
        state.source = 'all'; state.page = 1;
        renderResults();
        return;
      }
      if (!current) return;
      var relevant = muts.some(function (m) {
        return !!m && m.target && (m.target === current || current.contains(m.target));
      });
      if (relevant) renderResults();
    });
    window.__taxResultsObserver.observe(root, { childList: true, subtree: true });
  }
  document.addEventListener('DOMContentLoaded', function () { watchResults(); renderResults(); });
  /* 按需详情页补充：点击卡片时异步读取同文法规库详情页，仅局部更新时效与施行日期。 */
  function applyMetaEnrich(card, info) {
    if (!card || !info) return;
    var head = card.querySelector('.card-head');
    if (head && info.verified_by && !head.querySelector('.verified-note')) {
      var note = document.createElement('span');
      note.className = 'verified-note'; note.textContent = info.verified_by;
      head.appendChild(note);
    }
    var badge = head && head.querySelector('.badge');
    var labels = {valid: '现行有效', revised: '已修改', repealed: '已废止',
      not_yet_effective: '尚未生效', unknown: '时效未标注'};
    if (badge && info.status_raw && labels[info.status]) badge.textContent = labels[info.status];
    if (info.effective_date) {
      var meta = card.querySelector('.result-meta');
      if (!meta) {
        meta = document.createElement('div');
        meta.className = 'result-meta';
        var snippet = card.querySelector('.result-snippet');
        card.insertBefore(meta, snippet || null);
      }
      if (meta.textContent.indexOf('施行：') < 0) {
        var item = document.createElement('span');
        item.className = 'meta-item'; item.textContent = '施行：' + info.effective_date;
        meta.appendChild(item);
      }
    }
    card.setAttribute('data-enrich-url', '');
  }
  /* 整卡点击：在应用内打开独立原文窗口（pywebview 原生最大化/最小化/关闭按钮）。 */
  document.addEventListener('click', function (ev) {
    var link = ev.target && ev.target.closest && ev.target.closest('[data-open-original]');
    var card = ev.target && ev.target.closest && ev.target.closest('[data-original]');
    var node = link || card;
    if (!node) return;
    var href = (card || node).getAttribute('data-original');
    if (!href) return;
    ev.preventDefault();
    var enrichUrl = card && card.getAttribute('data-enrich-url');
    if (enrichUrl) {
      fetch('/meta/enrich?url=' + encodeURIComponent(enrichUrl))
        .then(function (r) { return r.json(); })
        .then(function (info) { applyMetaEnrich(card, info); })
        .catch(function () {});
    }
    if (window.pywebview && window.pywebview.api && window.pywebview.api.open_original) {
      window.pywebview.api.open_original(href, window.pywebview.token||'');
      return;
    }
    // 纯浏览器环境（门禁验收/回退）无原生窗口 API：新标签打开原文页，失败则当前页跳转
    if (window.open) {
      var opened = window.open(href, '_blank', 'noopener');
      if (opened) return;
    }
    window.location.href = href;
  });
  document.addEventListener('click', function (ev) {
    var chip = ev.target && ev.target.closest ? ev.target.closest('[data-filter-source]') : null;
    if (chip) {
      state.source = chip.getAttribute('data-filter-source') || 'all';
      state.page = 1;
      document.querySelectorAll('[data-filter-source]').forEach(function (b) {
        b.classList.toggle('is-active', b === chip);
      });
      renderResults();
      return;
    }
    var target = ev.target;
    if (!target || !target.closest) return;
    var filtersToggle = target.closest('#filters-toggle');
    if (filtersToggle) {
      var filtersWrap = document.getElementById('filters-wrap');
      if (!filtersWrap) return;
      var nextOpen = filtersToggle.getAttribute('aria-expanded') !== 'true';
      filtersToggle.setAttribute('aria-expanded', nextOpen ? 'true' : 'false');
      filtersWrap.hidden = !nextOpen;
      var filtersLabel = filtersToggle.querySelector('[data-filters-label]');
      if (filtersLabel) filtersLabel.textContent = nextOpen ? '收起高级筛选' : '展开高级筛选';
      var filtersIcon = filtersToggle.querySelector('[data-filters-icon]');
      if (filtersIcon) filtersIcon.textContent = nextOpen ? '▴' : '▾';
      return;
    }
    var quick = target.closest('[data-quick-tax]');
    if (quick) {
      var value = quick.getAttribute('data-quick-tax') || '';
      var input = document.getElementById('keyword');
      var form = document.getElementById('search-form');
      if (input) { input.value = value; input.focus(); }
      if (form) {
        if (form.requestSubmit) form.requestSubmit(); else form.submit();
      }
      return;
    }
  });
})();
"""
