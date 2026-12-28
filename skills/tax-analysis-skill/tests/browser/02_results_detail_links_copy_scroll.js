async (page) => {
  const BASE = new URL(page.url()).origin;
  page.setDefaultTimeout(300000);
  const checks = [];
  const consoleErrors = [];
  const localBad = [];
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('response', r => {
    if (r.url().startsWith(BASE) && r.status() >= 400) localBad.push(r.status() + ' ' + r.url());
  });
  const ok = (cond, label, detail) => {
    if (!cond) throw new Error('FAIL ' + label + ' :: ' + (detail === undefined ? '' : detail));
    checks.push(label + (detail === undefined ? '' : ' :: ' + detail));
  };
  const waitFn = async (fn, arg, label, timeout = 300000) => {
    try { await page.waitForFunction(fn, arg, { timeout }); }
    catch (e) { throw new Error('TIMEOUT ' + label + ' :: ' + (e.message || '').slice(0, 120)); }
  };
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#keyword');
  await page.fill('#keyword', '增值税');
  await page.click('#search-btn');
  // 真实上游偶发全源超时/空返回，按页面「重试搜索」入口最多重试 2 次（与用户操作一致）
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      await page.waitForSelector('#results .result-card', { timeout: 180000 });
      break;
    } catch (e) {
      if (attempt === 2) throw e;
      await page.click('#search-retry');
    }
  }
  // 渐进式链全部收口：加载槽被显式删除且无在途请求，之后卡片数/摘要/分页才稳定可比
  await waitFn(() => !document.getElementById('practice-slot') && !document.querySelector('.htmx-request'),
               null, '等待增量链收口');
  const stats = await page.evaluate(() => {
    const cards = Array.from(document.querySelectorAll('#results .result-card'));
    const visible = cards.filter(c => !c.hidden);
    const pager = document.getElementById('results-pager');
    const info = pager ? ((pager.querySelector('.pager-info') || {}).textContent || '') : '';
    const dist = {};
    cards.forEach(c => { const s = c.getAttribute('data-source') || ''; dist[s] = (dist[s] || 0) + 1; });
    return {
      total: cards.length, visible: visible.length,
      countText: ((document.querySelector('#results .results-count') || {}).textContent || '').trim(),
      info: info.trim(), dist: JSON.stringify(dist),
    };
  });
  ok(stats.total >= 10, '聚合返回卡片数', String(stats.total));
  ok(/^共 \d+ 条$/.test(stats.countText), '结果条数文案', stats.countText);
  ok(parseInt(stats.countText.replace(/\D/g, ''), 10) === stats.total, 'DOM 卡片数与摘要条数一致', stats.countText + ' / cards=' + stats.total);
  ok(stats.visible === Math.min(10, stats.total), '首屏显示 10 张卡片', String(stats.visible));
  ok(stats.info.includes('第 1 / ') && stats.info.includes('共 ' + stats.total + ' 条'), '分页信息与摘要一致', stats.info);
  const first = page.locator('#results .result-card').first();
  ok(!!(await first.getAttribute('data-idx')) && !!(await first.getAttribute('data-order'))
     && !!(await first.getAttribute('data-source')) && !!(await first.getAttribute('data-original')),
     '卡片含刻度/排序/来源/原文属性');
  ok((await first.locator('.card-head .source-tag .source-name').count()) === 1, '卡片来源标签');
  const badgeCls = await first.locator('.card-head span.badge[class*="status"]').first().evaluate(el => el.className);
  ok(/^badge status-(valid|revised|repealed|not_yet_effective|unknown)$/.test(badgeCls), '时效徽章类名', badgeCls);
  ok((await first.locator('h3.result-heading a.result-title').count()) === 1, '标题节点为 h3 > a.result-title');
  const titleHref = await first.locator('a.result-title').getAttribute('href');
  ok(titleHref && titleHref.startsWith('/original?'), '标题指向 /original 原文入口', (titleHref || '').slice(0, 70));
  ok((await first.locator('a.result-title').getAttribute('data-open-original')) === '1', '标题带 data-open-original');
  ok((await first.locator('a.result-title').getAttribute('rel')) === null
     && (await first.locator('a.result-title').getAttribute('target')) === null, '无旧外链 rel/target 属性');
  ok((await page.locator('#results [data-copy-url]').count()) === 0, '无旧复制链接按钮');
  ok((await page.locator('#results .btn-detail').count()) === 0, '无旧内联详情按钮');
  ok((await page.locator('#results #detail-panel').count()) === 0, '无旧内联详情面板');
  ok((await page.locator('#results mark').count()) > 0, '关键词 <mark> 高亮', String(await page.locator('#results mark').count()));
  await page.screenshot({ path: 'D:/tax-analysis-skill/tests/browser/02_results_cards.png', fullPage: false });
  // 源标签 client-side 过滤
  const srcChip = page.locator('#results .source-chip[data-filter-source]:not([data-filter-source="all"])').first();
  const srcName = await srcChip.getAttribute('data-filter-source');
  const chipText = (await srcChip.innerText()).trim();
  const mNum = chipText.match(/：(\d+) 条/);
  ok(!!mNum, '源标签含条数', chipText);
  await srcChip.click();
  await waitFn((name) => {
    const vis = Array.from(document.querySelectorAll('#results .result-card')).filter(c => !c.hidden);
    return vis.length > 0 && vis.every(c => c.getAttribute('data-source') === name);
  }, srcName, '源标签过滤只显示该源');
  ok((await srcChip.evaluate(el => el.classList.contains('is-active'))) === true, '选中源标签高亮');
  const infoF = await page.evaluate(() => ((document.querySelector('#results-pager .pager-info') || {}).textContent || '').trim());
  const pagerBtns = await page.evaluate(() => document.querySelectorAll('#results-pager button').length);
  const srcCount = mNum ? parseInt(mNum[1], 10) : 0;
  if (srcCount > 10) {
    ok(infoF.includes('共 ' + srcCount + ' 条'), '分页计数随源标签过滤同步', infoF);
  } else {
    ok(infoF === '' && pagerBtns === 0, '该源结果一页内无分页控件', infoF + ' btns=' + pagerBtns);
  }
  const visF = await page.evaluate(() => Array.from(document.querySelectorAll('#results .result-card')).filter(c => !c.hidden).length);
  ok(visF === Math.min(10, srcCount), '该源可见卡片数与标签条数一致', 'vis=' + visF + ' count=' + srcCount);
  await page.locator('#results .source-chip[data-filter-source="all"]').first().click();
  await waitFn(() => {
    const vis = Array.from(document.querySelectorAll('#results .result-card')).filter(c => !c.hidden);
    return vis.length === Math.min(10, document.querySelectorAll('#results .result-card').length);
  }, null, '切回全部源');
  // 分页真实点击
  const nextBtn = page.locator('#results-pager button', { hasText: '下一页' });
  if ((await nextBtn.count()) === 1 && !(await nextBtn.isDisabled())) {
    await nextBtn.click();
    await waitFn(() => ((document.querySelector('#results-pager .pager-info') || {}).textContent || '').includes('第 2 /'),
                 null, '点击下一页到第 2 页');
    const vis2 = await page.evaluate(() => Array.from(document.querySelectorAll('#results .result-card')).filter(c => !c.hidden).length);
    ok(vis2 > 0 && vis2 <= 10, '第 2 页显示卡片', String(vis2));
    const order2 = await page.evaluate(() => {
      const vis = Array.from(document.querySelectorAll('#results .result-card')).filter(c => !c.hidden);
      return vis.length ? parseInt(vis[0].getAttribute('data-order') || '0', 10) : -1;
    });
    ok(order2 >= 10, '第 2 页首卡排序位次 >= 10', String(order2));
    await page.locator('#results-pager button', { hasText: '上一页' }).click();
    await waitFn(() => ((document.querySelector('#results-pager .pager-info') || {}).textContent || '').includes('第 1 /'),
                 null, '返回第 1 页');
  } else {
    ok(true, '结果不足两页，跳过分页点击');
  }
  // 鼠标滚轮真实滚动
  await page.mouse.move(600, 500);
  await page.mouse.wheel(0, 900);
  await page.waitForTimeout(300);
  const y1 = await page.evaluate(() => window.scrollY);
  ok(y1 > 0, '鼠标滚轮向下滚动', String(y1));
  await page.mouse.wheel(0, -2200);
  await page.waitForTimeout(300);
  // 390px 移动视口无横向溢出
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(300);
  const overflow = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
  ok(overflow.sw <= overflow.iw + 1, '390px 移动视口无横向溢出', JSON.stringify(overflow));
  await page.screenshot({ path: 'D:/tax-analysis-skill/tests/browser/02_mobile_results.png', fullPage: false });
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.waitForTimeout(200);
  await page.evaluate(() => window.scrollTo(0, 0));
  // 点击卡片标题：纯浏览器环境同页跳转 /original
  const titleLink = page.locator('#results .result-card a.result-title').first();
  await titleLink.scrollIntoViewIfNeeded();
  await titleLink.click();
  await waitFn(() => location.pathname === '/original', null, '点击标题跳转 /original', 120000);
  await page.waitForSelector('#original-page', { timeout: 60000 });
  const orig = await page.evaluate(() => {
    const root = document.getElementById('original-page');
    const body = root ? root.querySelector('.orig-body') : null;
    const title = root ? ((root.querySelector('.orig-title') || {}).textContent || '').trim() : '';
    const meta = root ? ((root.querySelector('.orig-meta') || {}).textContent || '').trim() : '';
    const paras = root ? root.querySelectorAll('.orig-p').length : 0;
    return {
      bodyLen: body ? body.innerText.trim().length : 0,
      readErr: (root && root.innerText.includes('未能读取原文正文')) ? 1 : 0,
      title: title, meta: meta, paras: paras,
    };
  });
  const bodyLen = orig.bodyLen;
  const readErr = orig.readErr;
  ok(bodyLen > 20 && readErr === 0, '点击标题读取原文正文成功', 'bodyLen=' + bodyLen + ' readErr=' + readErr);
  ok(orig.title.length > 0 && orig.paras > 0, '原文页含标题与正文段落', orig.title.slice(0, 70));
  await page.screenshot({ path: 'D:/tax-analysis-skill/tests/browser/02_original_page.png', fullPage: false });
  // 「原文」操作入口同样进入 /original
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#keyword');
  await page.fill('#keyword', '增值税');
  await page.click('#search-btn');
  await page.waitForSelector('#results .result-card', { timeout: 180000 });
  const act = page.locator('#results .result-card .card-actions a.btn-link[data-open-original]').first();
  ok((await page.locator('#results .result-card .card-actions a.btn-link[data-open-original]').count()) >= 1, '卡片含「原文」操作入口');
  await act.scrollIntoViewIfNeeded();
  await act.click();
  await waitFn(() => location.pathname === '/original', null, '点击原文按钮跳转 /original', 120000);
  await page.waitForSelector('#original-page .orig-body', { timeout: 60000 });
  const bodyLen2 = await page.evaluate(() => document.querySelector('#original-page .orig-body').innerText.trim().length);
  ok(bodyLen2 > 20, '「原文」按钮同样读到真实正文', String(bodyLen2));
  ok(consoleErrors.length === 0, '控制台无错误', JSON.stringify(consoleErrors));
  ok(localBad.length === 0, '本地网络无 4xx/5xx', JSON.stringify(localBad));
  return JSON.stringify({ script: '02_results_original_scroll', bodyLen, readErr, bodyLen2, countText: stats.countText, total: stats.total, pagerInfo: stats.info, dist: stats.dist, checks, consoleErrors, localBad });
}
