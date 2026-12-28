async (page) => {
  const BASE = new URL(page.url()).origin;
  page.setDefaultTimeout(120000);
  const checks = [];
  const consoleErrors = [];
  const localBad = [];
  const searchPosts = [];
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('response', r => {
    if (r.url().startsWith(BASE) && r.status() >= 400) localBad.push(r.status() + ' ' + r.url());
  });
  page.on('request', req => {
    if (req.method() === 'POST' && req.url().endsWith('/search')) searchPosts.push(req.postData() || '');
  });
  const parseBody = (raw0) => {
    // playwright-cli 的 req.postData() 对 multipart 会返回 JSON 引号包裹 + 转义的字符串，
    // 先还原为真实请求体再解析，两种形态都必须兼容
    let raw = raw0 || '';
    if (raw.startsWith('"') && raw.endsWith('"')) {
      try { raw = JSON.parse(raw); } catch (e) { /* 保持原样继续尝试 */ }
    }
    const out = {};
    if (!raw) return out;
    if (!raw.includes('Content-Disposition')) return Object.fromEntries(new URLSearchParams(raw));
    const re = /name="([^"]+)"\r?\n\r?\n([\s\S]*?)(?=\r?\n------WebKitFormBoundary|$)/g;
    let m;
    while ((m = re.exec(raw))) out[m[1]] = m[2].replace(/\r?\n$/, '');
    return out;
  };
  const ok = (cond, label, detail) => {
    if (!cond) throw new Error('FAIL ' + label + ' :: ' + (detail === undefined ? '' : detail));
    checks.push(label + (detail === undefined ? '' : ' :: ' + detail));
  };
  const waitFn = async (fn, arg, label, timeout = 180000) => {
    try { await page.waitForFunction(fn, arg, { timeout }); }
    catch (e) { throw new Error('TIMEOUT ' + label + ' :: ' + (e.message || '').slice(0, 120)); }
  };
  const waitIdle = async (label) => {
    await waitFn(() => !document.querySelector('#search-form')?.classList.contains('htmx-request'),
                 null, '等待检索空闲 ' + label, 240000);
  };
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#keyword');
  await page.click('#filters-toggle');
  ok(await page.locator('#filters-wrap').isVisible(), '展开高级筛选');
  const sourceOpts = await page.locator('#filter-source option').evaluateAll(os => os.map(o => o.value));
  ok(sourceOpts[0] === 'aggregate', '默认为六源聚合');
  ok(['single:flk', 'single:chinatax', 'single:mof', 'single:shui5', 'single:wechat'].every(v => sourceOpts.includes(v)),
     '数据源下拉含单源精查选项', JSON.stringify(sourceOpts));
  await page.selectOption('#filter-source', 'single:flk');
  await page.waitForSelector('#filter-status');
  await waitFn(() => document.querySelector('#filter-source') && document.querySelector('#filter-source').value === 'single:flk',
               null, '切源后单源保持选中');
  const statusOpts = await page.locator('#filter-status option').allInnerTexts();
  ok(statusOpts.map(s => s.trim()).join(',') === '不限,现行有效,有效,已修改,已废止,尚未生效',
     '国家法律法规数据库时效下拉选项', statusOpts.join(','));
  ok((await page.locator('#filter-aging').count()) === 0, '切源后其他源专属筛选消失');
  ok((await page.locator('#filter-sort').count()) === 1, '排序下拉存在');
  ok((await page.locator('#filter-date_from').getAttribute('type')) === 'date', '起始日期 date 控件');
  ok((await page.locator('#filter-date_to').getAttribute('type')) === 'date', '截止日期 date 控件');
  await page.selectOption('#filter-status', '现行有效');
  await page.selectOption('#filter-sort', 'relevance');
  await page.fill('#filter-date_from', '2024-01-01');
  await page.fill('#filter-date_to', '2024-12-31');
  ok((await page.inputValue('#filter-status')) === '现行有效' && (await page.inputValue('#filter-sort')) === 'relevance', '时效与排序可选');
  ok((await page.inputValue('#filter-date_from')) === '2024-01-01' && (await page.inputValue('#filter-date_to')) === '2024-12-31', '起止日期可填');
  await page.fill('#keyword', '增值税');
  ok((await page.inputValue('#keyword')) === '增值税', '输入关键词');
  await waitIdle('首次单源检索前');
  await page.click('#search-btn');
  await waitFn(() => {
    const s = document.querySelector('#results .results-scope');
    return s && s.textContent.includes('单源精查') && s.textContent.includes('国家法律法规数据库') && s.textContent.includes('增值税');
  }, null, '单源结果范围刷新');
  await waitIdle('首次单源检索完成');
  const firstRawPost = searchPosts[searchPosts.length - 1] || '';
  const firstParams = parseBody(firstRawPost);
  ok(firstParams.keyword === '增值税' && firstParams.source === 'single:flk', 'POST /search 携带关键词与单源',
     JSON.stringify(firstParams) + ' raw=' + firstRawPost.slice(0, 200));
  ok(firstParams.status === '现行有效' && firstParams.sort === 'relevance', 'POST /search 携带时效与排序', JSON.stringify({ status: firstParams.status, sort: firstParams.sort }));
  ok(firstParams.date_from === '2024-01-01' && firstParams.date_to === '2024-12-31', 'POST /search 携带起止日期', JSON.stringify({ from: firstParams.date_from, to: firstParams.date_to }));
  const scope1 = (await page.locator('#results .results-scope').innerText()).trim();
  const heading1 = (await page.locator('#results .results-title').innerText()).trim();
  const count1 = await page.locator('#results .result-card').count();
  ok(heading1 === '检索结果' && count1 >= 1, '单源筛选检索返回结果', heading1 + ' / ' + String(count1));
  const chips1 = await page.locator('#results .source-chip').allInnerTexts();
  const srcChips1 = chips1.map(s => s.trim()).filter(s => s !== '全部');
  ok(srcChips1.length === 1 && srcChips1[0].includes('国家法律法规数据库：'), '来源命中仅当前源', chips1.join('|'));
  ok((await page.locator('#results .source-chip-failed').count()) === 0, '单源无失败来源标签');
  ok((await page.locator('#results mark').count()) > 0, '结果标题/摘要关键词高亮');
  ok((await page.locator('#results #practice-slot').count()) === 0, '单源检索不启动渐进式补全链');
  ok((await page.inputValue('#filter-source')) === 'single:flk' && (await page.inputValue('#filter-status')) === '现行有效', '检索后筛选条件保持');
  await page.screenshot({ path: 'D:/tax-analysis-skill/tests/browser/03_single_source_results.png', fullPage: false });
  // Enter 提交第二个关键词，筛选参数保留
  await page.locator('#keyword').click();
  await page.keyboard.press('Control+a');
  await page.keyboard.type('发票', { delay: 30 });
  ok((await page.inputValue('#keyword')) === '发票', '修改关键词');
  await waitIdle('Enter 检索前');
  await page.locator('#keyword').press('Enter');
  await waitFn(() => {
    const s = document.querySelector('#results .results-scope');
    return s && s.textContent.includes('发票') && s.textContent.includes('单源精查');
  }, null, 'Enter 提交结果刷新');
  await waitIdle('Enter 检索完成');
  const secondParams = parseBody(searchPosts[searchPosts.length - 1] || '');
  ok(secondParams.keyword === '发票' && secondParams.source === 'single:flk'
     && secondParams.status === '现行有效' && secondParams.date_from === '2024-01-01',
     'Enter 提交保留筛选参数', JSON.stringify(secondParams));
  const scope2 = (await page.locator('#results .results-scope').innerText()).trim();
  ok(scope2.includes('发票') && scope2.includes('单源精查'), 'Enter 提交后结果范围更新', scope2);
  // 回到增值税确保有卡可点，再真实点击标题进入 /original
  await page.locator('#keyword').click();
  await page.keyboard.press('Control+a');
  await page.keyboard.type('增值税', { delay: 30 });
  await waitIdle('原文验证检索前');
  await page.click('#search-btn');
  await waitFn(() => {
    const s = document.querySelector('#results .results-scope');
    return s && s.textContent.includes('增值税');
  }, null, '再次检索结果刷新');
  await waitIdle('原文验证检索完成');
  const titleText = (await page.locator('#results .result-card a.result-title').first().innerText()).trim();
  ok(titleText.includes('增值税'), '首卡标题含关键词', titleText.slice(0, 80));
  await page.locator('#results .result-card a.result-title').first().click();
  await waitFn(() => location.pathname === '/original', null, '点击标题跳转 /original', 120000);
  await page.waitForSelector('#original-page', { timeout: 60000 });
  const orig = await page.evaluate(() => {
    const root = document.getElementById('original-page');
    const body = root ? root.querySelector('.orig-body') : null;
    return {
      bodyLen: body ? body.innerText.trim().length : 0,
      readErr: (root && root.innerText.includes('未能读取原文正文')) ? 1 : 0,
      title: root ? ((root.querySelector('.orig-title') || {}).textContent || '').trim() : '',
      bodyText: body ? body.innerText.trim() : '',
    };
  });
  const bodyLen = orig.bodyLen;
  const readErr = orig.readErr;
  ok(bodyLen > 50 && readErr === 0, '单源原文真实正文读取成功', 'bodyLen=' + bodyLen + ' readErr=' + readErr);
  ok(orig.bodyText.includes('增值税'), '原文正文含税种内容', orig.bodyText.slice(0, 60).replace(/\s+/g, ' '));
  await page.screenshot({ path: 'D:/tax-analysis-skill/tests/browser/03_flk_original_body.png', fullPage: false });
  ok(consoleErrors.length === 0, '控制台无错误', JSON.stringify(consoleErrors));
  ok(localBad.length === 0, '本地网络无 4xx/5xx', JSON.stringify(localBad));
  return JSON.stringify({ script: '03_filters_single_source_search', bodyLen, readErr, count1, heading1, scope1, scope2, firstParams: JSON.stringify(firstParams), secondParams: JSON.stringify(secondParams), checks, consoleErrors, localBad });
}
