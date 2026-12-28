async (page) => {
  const BASE = new URL(page.url()).origin;
  page.setDefaultTimeout(180000);
  const checks = [];
  const consoleErrors = [];
  const localBad = [];
  const posts = [];
  let healthGets = 0;
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('response', r => {
    if (r.url().startsWith(BASE) && r.status() >= 400) localBad.push(r.status() + ' ' + r.url());
  });
  page.on('request', r => {
    if (r.url().includes('/health-panel')) healthGets++;
    if (r.method() === 'POST' && r.url().startsWith(BASE)) {
      posts.push(decodeURIComponent(r.url().replace(BASE, '')) + ' | ' + (r.postData() || ''));
    }
  });
  const ok = (cond, label, detail) => {
    if (!cond) throw new Error('FAIL ' + label + ' :: ' + (detail === undefined ? '' : detail));
    checks.push(label + (detail === undefined ? '' : ' :: ' + detail));
  };
  const waitFn = async (fn, arg, label, timeout = 240000) => {
    try { await page.waitForFunction(fn, arg, { timeout }); }
    catch (e) { throw new Error('TIMEOUT ' + label + ' :: ' + (e.message || '').slice(0, 120)); }
  };
  const waitIdle = async (label) => {
    await waitFn(() => !document.querySelector('#search-form')?.classList.contains('htmx-request'),
                 null, '等待检索空闲 ' + label, 300000);
  };
  // 渐进式链收口：加载槽删除后才进行下一次点击，避免多条后台链在 CDP 通道上互相争用
  const waitSettled = async (label) => {
    await waitFn(() => !document.getElementById('practice-slot') && !document.querySelector('.htmx-request'),
                 null, '等待增量链收口 ' + label, 300000);
  };
  // 零 page.route：所有 POST/GET 均直达真实后端与真实上游
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#keyword');
  // 1. 导航锚点真实点击
  for (const [sel, id] of [['a[href="#results"]', 'results'], ['a[href="#guide-panel"]', 'guide-panel'],
                           ['a[href="#tools"]', 'tools'], ['a[href="#health-panel"]', 'health-panel']]) {
    await page.click(sel);
    ok(page.url().endsWith('#' + id), '导航锚点点击 ' + id, page.url());
  }
  // 2. 键盘 Tab
  await page.click('#keyword');
  await page.keyboard.press('Tab');
  ok(await page.evaluate(() => document.activeElement.id === 'search-btn'), 'Tab 到搜索按钮');
  await page.keyboard.press('Tab');
  ok(await page.evaluate(() => document.activeElement.classList.contains('quick-tax')), 'Tab 到快捷税种');
  // 3. 展开/收起高级筛选（真实 hx-get /filters）
  await page.click('#filters-toggle');
  ok(await page.locator('#filters-wrap').isVisible()
     && (await page.locator('#filters-toggle').getAttribute('aria-expanded')) === 'true', '点击展开高级筛选');
  await page.click('#filters-toggle');
  ok(!(await page.locator('#filters-wrap').isVisible()), '再次点击收起高级筛选');
  // 4. 8 个快捷税种逐个真实点击，直达真实后端
  const quicks = ['增值税','企业所得税','个人所得税','消费税','关税','印花税','房产税','土地增值税'];
  const quickBtns = page.locator('#search-form .quick-tax');
  ok((await quickBtns.count()) === 8, '快捷税种按钮数', String(await quickBtns.count()));
  for (let i = 0; i < 8; i++) {
    await waitSettled('快捷税种 ' + quicks[i] + ' 前');
    const beforePosts = posts.length;
    await quickBtns.nth(i).click();
    const postDeadline = Date.now() + 150000;
    while (Date.now() < postDeadline
           && !posts.slice(beforePosts).some(p => p.includes('/search') && p.includes(quicks[i]))) {
      await page.waitForTimeout(100);
    }
    const submitted = posts.slice(beforePosts).join(' | ');
    ok(submitted.includes('/search') && submitted.includes(quicks[i]), '快捷税种真实提交 ' + quicks[i], submitted.slice(0, 120));
    ok((await page.inputValue('#keyword')) === quicks[i], '快捷税种写入关键词 ' + quicks[i]);
    await waitSettled('快捷税种 ' + quicks[i] + ' 完成');
    await waitFn((kw) => {
      const s = document.querySelector('#results .results-scope');
      return !!(s && s.textContent.includes('六源聚合') && s.textContent.includes(kw));
    }, quicks[i],
      '快捷税种结果刷新 ' + quicks[i]);
    const cnt = await page.locator('#results .result-card').count();
    ok(cnt >= 1, '快捷税种返回结果卡 ' + quicks[i], String(cnt));
    ok((await page.locator('#results .notice-error').count()) === 0, '快捷税种无错误提示 ' + quicks[i]);
    if (i === 0) {
      ok((await page.locator('#results mark').count()) > 0, '快捷税种关键词高亮 ' + quicks[i]);
      // 源标签 client-side 过滤 + 分页（在多结果时验证）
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
      const infoF = await page.evaluate(() => ((document.querySelector('#results-pager .pager-info') || {}).textContent || '').trim());
      const srcCount = mNum ? parseInt(mNum[1], 10) : 0;
      if (srcCount > 10) {
        ok(infoF.includes('共 ' + srcCount + ' 条'), '分页计数随源标签过滤同步', infoF);
      } else {
        ok(true, '该源结果一页内展示，跳过分页计数断言', infoF);
      }
      await page.locator('#results .source-chip[data-filter-source="all"]').first().click();
      await waitFn(() => {
        const vis = Array.from(document.querySelectorAll('#results .result-card')).filter(c => !c.hidden);
        return vis.length > 0 && vis.length <= 10;
      }, null, '切回全部源');
      const nextBtn = page.locator('#results-pager button', { hasText: '下一页' });
      if ((await nextBtn.count()) === 1 && !(await nextBtn.isDisabled())) {
        await nextBtn.click();
        await waitFn(() => ((document.querySelector('#results-pager .pager-info') || {}).textContent || '').includes('第 2 /'),
                     null, '点击下一页到第 2 页');
        const vis2 = await page.evaluate(() => Array.from(document.querySelectorAll('#results .result-card')).filter(c => !c.hidden).length);
        ok(vis2 > 0 && vis2 <= 10, '第 2 页显示卡片', String(vis2));
        await page.locator('#results-pager button', { hasText: '上一页' }).click();
        await waitFn(() => ((document.querySelector('#results-pager .pager-info') || {}).textContent || '').includes('第 1 /'),
                     null, '返回第 1 页');
      } else {
        ok(true, '结果不足两页，跳过分页点击');
      }
    }
  }
  // 5. 手动输入 + 搜索按钮
  await page.click('#keyword');
  await page.keyboard.press('Control+a');
  await page.keyboard.type('留抵退税', { delay: 20 });
  ok((await page.inputValue('#keyword')) === '留抵退税', '手动输入自定义关键词');
  await waitSettled('自定义关键词检索前');
  const beforeSearch = posts.length;
  await page.click('#search-btn');
  await waitFn(() => {
    const s = document.querySelector('#results .results-scope');
    return !!(s && s.textContent.includes('留抵退税'));
  }, null, '自定义关键词结果刷新');
  await waitSettled('自定义关键词检索完成');
  const customPosts = posts.slice(beforeSearch).join(' | ');
  ok(customPosts.includes('/search') && customPosts.includes('留抵退税'), '搜索按钮提交自定义关键词', customPosts.slice(0, 120));
  ok((await page.locator('#results .notice-error').count()) === 0, '自定义关键词检索无错误提示');
  // 6. 单源精查真实切换与提交
  await page.click('#filters-toggle');
  await page.waitForSelector('#filter-source');
  await page.selectOption('#filter-source', 'single:flk');
  await page.waitForSelector('#filter-status');
  await page.selectOption('#filter-status', '现行有效');
  ok((await page.inputValue('#filter-source')) === 'single:flk', '切换到国家法律法规数据库单源');
  await page.fill('#keyword', '增值税');
  ok((await page.inputValue('#keyword')) === '增值税', '单源检索使用关键词');
  await waitSettled('单源检索前');
  const beforeSingle = posts.length;
  await page.click('#search-btn');
  await waitFn(() => {
    const s = document.querySelector('#results .results-scope');
    return !!(s && s.textContent.includes('单源精查') && s.textContent.includes('国家法律法规数据库'));
  }, null, '单源结果范围刷新');
  await waitIdle('单源检索完成');
  const singlePost = posts.slice(beforeSingle).filter(p => p.includes('/search')).slice(-1)[0] || '';
  ok(singlePost.includes('single:flk') && singlePost.includes('现行有效'), '单源筛选字段真实提交', singlePost.slice(0, 180));
  ok((await page.locator('#results #practice-slot').count()) === 0, '单源检索不启动渐进式补全链');
  ok((await page.locator('#results .result-card').count()) >= 1, '单源检索返回结果卡');
  // 7. 引导式提问三步真实点击
  await page.locator('#guide-panel input[name=nature][value=policy_doc]').check();
  ok(true, '选择问题性质 policy_doc');
  await page.locator('#guide-form button:has-text("下一步")').click();
  await waitFn(() => (document.querySelector('#guide-panel .guide-step') || {}).textContent?.includes('第 2 / 3 步'),
               null, '引导第2步');
  await page.fill('#guide-form input[name=keyword]', '增值税优惠');
  await page.locator('#guide-form button:has-text("下一步")').click();
  await waitFn(() => (document.querySelector('#guide-panel .guide-step') || {}).textContent?.includes('第 3 / 3 步'),
               null, '引导第3步');
  const summaryLine = (await page.locator('#guide-panel .guide-summary-line').innerText()).trim();
  ok(summaryLine.includes('政策'), '第3步显示问题性质摘要', summaryLine);
  await page.locator('#guide-form button:has-text("上一步")').click();
  await waitFn(() => (document.querySelector('#guide-panel .guide-step') || {}).textContent?.includes('第 2 / 3 步'),
               null, '引导返回第2步');
  ok((await page.inputValue('#guide-form input[name=keyword]')) === '增值税优惠', '上一步保留关键词');
  await page.locator('#guide-form button:has-text("下一步")').click();
  await waitFn(() => (document.querySelector('#guide-panel .guide-step') || {}).textContent?.includes('第 3 / 3 步'),
               null, '引导再次到第3步');
  const beforeGuide = posts.length;
  await page.locator('#guide-form button:has-text("生成搜索")').click();
  const guideDeadline = Date.now() + 150000;
  while (Date.now() < guideDeadline
         && !posts.slice(beforeGuide).some(p => p.includes('/guide/apply'))) {
    await page.waitForTimeout(100);
  }
  const guidePost = posts.slice(beforeGuide).find(p => p.includes('/guide/apply')) || '';
  ok(guidePost.length > 0, '引导生成搜索真实提交');
  ok(guidePost.includes('policy') && guidePost.includes('增值税优惠'), '引导提交携带性质与关键词', guidePost.slice(0, 160));
  await waitFn(() => {
    const s = document.querySelector('#results .results-scope');
    return !!(s && s.textContent.includes('增值税优惠'));
  }, null, '引导生成搜索结果刷新');
  await waitSettled('引导生成搜索完成');
  // 8. 四个业务工具按钮真实点击（真实上游，不允许「数据源未连接」）
  const toolLabels = { q12366: '12366 纳税咨询', qinvoice: '发票查验', qrefund: '出口退税率查询', qetax: '电子税务局公众查询' };
  for (const key of ['q12366', 'qinvoice', 'qrefund', 'qetax']) {
    const btn = page.locator('[data-tool="' + key + '"]');
    if (key === 'q12366') await page.fill('#tool-question', '小规模纳税人增值税减免如何适用？');
    if (key === 'qrefund') await page.fill('#tool-code', '8471300000');
    const beforeTool = posts.length;
    await btn.click();
    await waitFn((label) => {
      const t = document.querySelector('#tool-result .tool-title');
      return !!(t && t.textContent.includes(label));
    }, toolLabels[key],
      '业务工具结果归属 ' + key, 300000);
    ok(posts.slice(beforeTool).some(p => p.includes('/tool/' + key)), '真实点击业务工具 ' + key);
    const txt = await page.locator('#tool-result').innerText();
    ok(txt.includes(toolLabels[key]), '业务工具 ' + key + ' 结果归属正确', txt.slice(0, 60).replace(/\s+/g, ' '));
    // 工具可能因上游站点临时故障返回结构化失败，但不得是取数通道未连接；
    // 成功时必须带官方页面入口或真实查询结果，失败时必须带具体状态说明。
    const structured = txt.includes('打开工具页面') || txt.includes('已填字段') || txt.includes('页面：')
      || txt.includes('取数失败') || txt.includes('查询结果');
    ok(!txt.includes('数据源未连接') && structured, '业务工具 ' + key + ' 返回结构化回执（非通道未连接）',
       txt.slice(0, 110).replace(/\s+/g, ' '));
  }
  // 9. 健康刷新真实点击
  const before = healthGets;
  await page.locator('#health-refresh').first().click();
  await page.waitForTimeout(500);
  ok(healthGets > before, '真实点击刷新诊断发出 GET', before + '->' + healthGets);
  // 10. 鼠标滚轮 + 390px 移动视口
  // 前序业务工具/健康面板的异步 HTMX 注入可能把页面上方顶高，须先复位到顶再测滚轮，
  // 否则上滚时 scrollY 可能因内容重新回流而反增（非滚动行为本身）
  await waitSettled('滚轮前增量链收口');
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(200);
  await page.mouse.move(600, 500);
  await page.mouse.wheel(0, 900);
  await page.waitForTimeout(200);
  const y1 = await page.evaluate(() => window.scrollY);
  await page.mouse.wheel(0, -1600);
  await page.waitForTimeout(200);
  const y2 = await page.evaluate(() => window.scrollY);
  ok(y1 > 0 && y2 < y1, '鼠标滚轮上下滚动', y1 + '->' + y2);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(150);
  const overflow = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
  ok(overflow.sw <= overflow.iw + 1, '390px 移动视口无横向溢出', JSON.stringify(overflow));
  await page.screenshot({ path: 'D:/tax-analysis-skill/tests/browser/04_mobile_controls.png', fullPage: false });
  await page.setViewportSize({ width: 1280, height: 900 });
  // 11. 请求体脏字段硬拦截 + 控制台/网络零错
  const dirty = posts.filter(p => /=undefined\b|\[object HTML|\b[a-z-]+-form=/i.test(p));
  ok(dirty.length === 0, '所有真实 POST 无 htmx 脏字段', JSON.stringify(dirty.slice(0, 3)));
  ok(consoleErrors.length === 0, '控制台无错误', JSON.stringify(consoleErrors));
  ok(localBad.length === 0, '本地网络无 4xx/5xx', JSON.stringify(localBad));
  return JSON.stringify({ script: '04_all_controls_real_clicks', checkCount: checks.length, checks, consoleErrors, localBad });
}
