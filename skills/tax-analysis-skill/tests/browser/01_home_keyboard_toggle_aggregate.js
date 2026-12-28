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
  await page.goto(BASE + "/", { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#keyword');
  ok((await page.title()) === '税法依据实时检索', '页面标题', await page.title());
  ok((await page.locator('h1.brand-title').innerText()).trim() === '税法依据实时检索', 'H1 主标题');
  ok((await page.locator('.footer-disclaimer').innerText()).includes('免责声明'), '页脚免责声明');
  const quickLabels = await page.locator('#search-form .quick-tax').allInnerTexts();
  ok(quickLabels.length === 8 && quickLabels.join(',') === '增值税,企业所得税,个人所得税,消费税,关税,印花税,房产税,土地增值税', '8 个快捷税种按钮', quickLabels.join(','));
  ok(!(await page.locator('#filters-wrap').isVisible()), '高级筛选默认收起');
  ok((await page.locator('#filters-toggle').getAttribute('aria-expanded')) === 'false', '筛选按钮 aria-expanded=false');
  await page.click('#keyword');
  await page.keyboard.press('Tab');
  ok(await page.evaluate(() => document.activeElement && document.activeElement.id === 'search-btn'), 'Tab 从关键词到搜索按钮');
  await page.keyboard.press('Tab');
  ok(await page.evaluate(() => document.activeElement && document.activeElement.classList.contains('quick-tax') && document.activeElement.textContent === '增值税'), 'Tab 到首个快捷税种', await page.evaluate(() => document.activeElement && document.activeElement.textContent));
  for (let i = 0; i < 8; i++) await page.keyboard.press('Tab');
  ok(await page.evaluate(() => document.activeElement && document.activeElement.id === 'filters-toggle'), 'Tab 到高级筛选按钮');
  await page.click('#filters-toggle');
  ok(await page.locator('#filters-wrap').isVisible(), '点击后高级筛选展开可见');
  ok((await page.locator('#filters-toggle').getAttribute('aria-expanded')) === 'true', '展开 aria-expanded=true');
  ok((await page.locator('#filters-toggle').innerText()).includes('收起高级筛选'), '按钮文案变为收起高级筛选', (await page.locator('#filters-toggle').innerText()).replace(/\s+/g, ' '));
  ok(await page.locator('#filters').isVisible(), '筛选表单可见');
  await page.screenshot({ path: 'D:/tax-analysis-skill/tests/browser/01_home_filters_expanded.png', fullPage: false });
  await page.click('#filters-toggle');
  ok(!(await page.locator('#filters-wrap').isVisible()), '再次点击后高级筛选收起');
  ok((await page.locator('#filters-toggle').innerText()).includes('展开高级筛选'), '按钮文案恢复展开高级筛选');
  await page.click('#keyword');
  await page.keyboard.press('Control+a');
  await page.keyboard.type('增值税', { delay: 40 });
  ok((await page.inputValue('#keyword')) === '增值税', '真实键盘输入自定义关键词', await page.inputValue('#keyword'));
  const t0 = Date.now();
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
  const elapsed = Date.now() - t0;
  await page.waitForFunction(() => {
    const el = document.querySelector('#results .results-scope');
    return el && el.textContent.includes('六源聚合') && el.textContent.includes('增值税');
  });
  const scope = (await page.locator('#results .results-scope').innerText()).trim();
  const heading = (await page.locator('#results .results-title').innerText()).trim();
  const count = await page.locator('#results .result-card').count();
  const countText = (await page.locator('#results .results-count').innerText()).trim();
  const chips = await page.locator('#results .source-chip').allInnerTexts();
  ok(heading === '检索结果', '聚合检索结果标题', heading);
  ok(scope.includes('六源聚合'), '结果范围显示六源聚合', scope);
  ok(count >= 5, '聚合返回卡片数', String(count));
  ok(/^共 \d+ 条$/.test(countText), '结果条数文案', countText);
  ok(chips.length >= 3, '聚合来源命中标签', chips.join('|'));
  ok((await page.locator('mark').count()) > 0, '关键词 <mark> 高亮', String(await page.locator('mark').count()));
  ok((await page.inputValue('#keyword')) === '增值税', '快捷/搜索后关键词保留');
  await page.screenshot({ path: 'D:/tax-analysis-skill/tests/browser/01_aggregate_results.png', fullPage: false });
  ok(consoleErrors.length === 0, '控制台无错误', JSON.stringify(consoleErrors));
  ok(localBad.length === 0, '本地网络无 4xx/5xx', JSON.stringify(localBad));
  return JSON.stringify({ script: '01_home_keyboard_toggle_aggregate', elapsed_ms: elapsed, heading, scope, count, countText, chips, checks, consoleErrors, localBad });
}
