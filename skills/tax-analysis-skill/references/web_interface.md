# 网页可视化界面

> 本文件是 `SKILL.md` ⑫ 的下沉版。网页（`/` 与 `/ui` 同一份，由
> `scripts/taxweb/ui.py` 用 FastHTML 组件现拼；3.65.3 起旧页
> frontend/index.html 与逐字节装配层整体退役，前端尺改看结构、字段与行为）
> 是同一套后端的**可视化界面层**，与命令行脚本共用六源。**网页只是呈现方式不同，
> 不构成绕过工作流的理由**——顶层约束一律照常执行。

## 目录

- [何时启用网页路径](#何时启用网页路径)
- [第一步 启动服务](#第一步启动服务)
- [第二步 取数与呈现（后端直连接口）](#第二步取数与呈现后端直连接口)
- [第三步 网页能力总览](#第三步网页能力总览呈现给用户的内容)
- [第四步 合规约束不变](#第四步合规约束不变)

---

## 何时启用网页路径

- 用户明确要求"打开网页 / 给我看界面 / 用智能引导"
- 用户想要可视化结果（法规原文关键词高亮、4 Tab 解读弹窗）而非纯文字
- 用户希望用 4 步向导而不是自己写搜索词
- 用户要在界面上逐步看判型、覆盖率、取证与成稿底稿（分析工作台）

## 第一步：启动服务

```bash
# 方式 A（推荐，一键）：探依赖（缺了才装、装不上当场报错退出）+ 启动服务 + 打开原生窗口
scripts\taxweb\start_local.bat

# 方式 B（手动，只起服务不开原生窗）
python scripts/taxweb/app.py

# 方式 C（桌面壳）：起服务并套进 pywebview 原生窗口
python scripts/taxweb/shell.py
```

三种方式跑的是同一台服务（另有第四端 MCP，起法与工具目录见 `references/mcp_contract.md`「怎么起」）。3.63.0 起后端是 FastAPI；3.64.0 起旧栈兼容层整体退役，`scripts/service/tax_server.py` 的 45 条路由用原生 `@app.get/@app.post` 登记（26 条数据口含首页＋19 条页面／静态／面板与弹窗片段口），由 `scripts/taxweb/webapi.py` 载体层托底（判据见 `references/compatibility.md`）。方式 A 与 C 用的是同一个壳：bat 只做依赖预检与派发，起服务与开窗都在 `shell.py` 里。壳只在
回环上服务：`--host` 给 `0.0.0.0` 这类对外地址时它退回 `127.0.0.1` 并说明原因——
把本机服务默认摆进局域网不是这层该有的行为；`--no-window`（或 `SERVER_ONLY=1`）
只起服务并打印地址，供脚本与没有 WebView2 运行时的机器用。

监听地址与端口由 `TAX_BIND`（默认 `127.0.0.1`）与 `TAX_PORT`（默认 `5080`）决定，
bat 里那两发探活与随后打开的窗口都跟随同一组值；把 `TAX_BIND` 设成
`0.0.0.0` 这类通配地址时，窗口那一发仍走 `127.0.0.1`——通配地址本身不是可访问地址。
起服务后用 `curl http://127.0.0.1:5080/api/health` 验证。

## 第二步：取数与呈现（后端直连接口）

AI 直接调用网页同款后端接口完成取数，再用自动化打开页面呈现结果，
全程不需要用户手动点击：

1. **取数（后端直连）**，接口与网页按钮背后调用的完全一致。字段名以本技能实测
   回显为准，直连时按下面的路径取：
   - `POST /api/search` — 搜索法规。请求体字段：`keyword` / `scope`（title|fulltext）/
     `exact`（布尔）/ `status`（3=现行有效）/ `aging`（时效文本值，只对税务总局与法规库
     两源用）/ `sort`（relevance|date）/
     `source`（npc|chinatax|fgk|aggregated，取值域是 `tax_server.SEARCH_SOURCES`，
     显式给这四个之外的值一律 400 并在 `error` 里列出取值域；不给这一维才是默认
     NPC——改前这样的值会落进 `api_search` 的 else 分支按 NPC 查完回 200，调用方
     以为结果出自自己点的那一源。这条是**接口层的缺省**，跟**界面层的默认档**是两回事：
     页面「数据源」那一栏默认选中的是多源聚合（3.62.62 按用户定，`index.html` 里
     `value="aggregated"` 带 `selected`，由 `tests/test_server_routes.py` 钉住），
     界面每次搜索都显式带上这一维，所以不依赖接口缺省）/ `province` / `date_from` / `date_to` / `size` / `page`（1 起算，只对 NPC 与税务总局两路下推，法规库与聚合无此维度）/ `body`
     结果不在顶层：单源在 `result.results`，`source=aggregated` 在 `result.items`；
     每条的法规号字段叫 `id`，它就是后面三个接口要用的 `<bbbs_id>`。
     归类换源写在 `result._routed`，源被拦写在 `result.errors`（聚合）里。
     `source=chinatax`／`fgk` 时，`scope`／`exact`／`date_from`／`date_to`／`aging`
     不再只对 NPC 生效：`api_search` 经 `_ui_filters` → `tax_web_search.build_filters`
     把它们翻成 search5 的收窄维度透传下去（范围→`wordPlace`、匹配→`participleRule`、
     日期→`cwrqStart`/`cwrqEnd`、时效→`xxgkAging`），排序另走 `SORT_TO_ORDER`
     （`sort=date`→`orderBy=1`），命中的维度会原样回显在 `result.filters`。这四维在
     「增值税」×文件类白名单基数上各收到多少条、界面把范围与时效两栏一起收窄又剩多少条，
     是站点层读数，记在 `search_source/chinatax/NOTE.md` 第二节（那一行标明取的是
     `/api/search` 那一路）。
     时效在这一路走 `aging`（五个文本值）而不是 `status`（NPC 的时效码），界面靠
     `syncFilterControls` 随数据源换那一栏的值域，默认「全部」——白名单里六成条目
     该栏为空，照 NPC 的默认「现行有效」收窄会把现行文件一起筛掉。非法日期与非法
     时效在这一层报 400，接口对域外值回的是 0 条而不是错误码。归类自动换源到法规库那一路也吃同一套映射：sta 专题
     被改查法规库时同样经 `_ui_filters` 下推（否则专题题在界面上收窄无效，只在
     命令行生效）；归到税种走 `parent_law` 那条留在 NPC 一路，`scope`／`status`／`sort`
     照各自参数下推，只有 `exact` 被归类固定成精确检索。
     `_routed` 有两种内容：归到税种时写"按〈税种〉的本体法检索：〈法名〉"或
     "〈专题〉属总局专题，已改查法规库：〈检索词〉"；归不出税种时写
     `UNROUTED_NOTE`——这时检索词就是用户原话，NPC 按字面匹配标题（实测整句
     提问回 687 条、首条《证券投资基金法》）。这句必须看到：不写出来，一摞无
     关法条会读成"按本题找出来的依据"。

     size/page 取值域由 `_int_param` 统一闸：size 1~100，page>=1，
     坏值一律 400。`result._count_note` 把「库内总数」与「本轮给出」拆成两个口径写成整句，
     前端照抄进标签。`result._page_note` 只有在 `page>1` 且实际取数层没有这一维时出现
     （判定基于 `effective` 而不是用户点的那一源）。前端「本轮条数」与「页码」控件的启用判据是
     `PAGE_SOURCES` 常量，切换到另两源时按钮置灰并把理由写进 label.title。
   - `GET /api/text/<bbbs_id>` — 法规全文。正文是 `sections` 数组，每项
     `{type, text}`，`type` 取 chapter|article|heading|body；条文数是 `article_count`，
     没有名为 `content` 的单字段。
   - `GET /api/detail/<bbbs_id>` — 法规元信息（发布机关、文号、时效），网页弹窗用，
     整包在 `detail` 下。
   - `GET /api/interpretations/<bbbs_id>?keyword=&province=` — 官方解读，列表字段是
     `sources`。默认经搜狗手机端问 `chinatax.gov.cn`、`mof.gov.cn`、`www.gov.cn`，每站 1 问：
     基线从 8 问减为 3 问，不再默认独立问 fgk（总局 site 可能命中该子域，但不保证召回）；函数显式 sources 仍可指定 fgk／省局。
     每问先取单页结果再过滤去重，最终最多展示 15 条，不代表站内总量。
     `province` 替换为省局＋总局＋中国政府网三站，**只有这个接口真的按省份过滤**。
   - `GET /api/ai-interpret/<bbbs_id>?keyword=` — AI 通俗解读，正文在 `interpretation`。
     **这一步花的是使用者模型账号的钱**，所以过 SKILL.md ⑦ 第 19 条的闸门：闸门没开返 503，
     `code=paid_llm_disabled`；开了但上游没钱返 503，`code=quota_exhausted`，服务端
     不重试。两者的 `error` 都是照着能敲的开启步骤
   - `GET /api/health` — 除 `status` 外还回 `paid_llm`：`enabled` 是闸门开没开，
     `explanation` 是没开时的原因与开启方法。前端在用户点按钮之前就要读它，
     因为环境变量在服务进程里，浏览器猜不到
   - `GET /api/web-related/<bbbs_id>?keyword=` — 相关网页，列表字段也是 `sources`
   - `GET /api/quick-tax-types` — 快捷税种清单，整份由 `tax_search.TAX_TYPE_KEYWORDS`
     渲出（现有 33 项），每项只有 `label` 与 `keyword` 两枚字段且同值：点下去发的就是
     专题名，接下来按哪部本体法检索由 `resolve_tax_type` 与 `api_search` 的换源规则决定，
     界面不替它预判。这一份不在路由里手写第二遍，也不加第三枚字段（`icon` 那类）——
     前端只读那两枚，多出来的清单迟早和词表对不上，表现为界面上点不到而命令行走得通。
     发票不在归类词表的键里（它是 `tax_search.detect_intent` 的五个意图之一），
     入口在引导面板第三步的"发票问题"。
     键序就是按钮顺序：首页直接铺出前 18 枚，其余 15 项收在"展开其余 15 项"那一枚里。
     这个 18 不是凑整——`TAX_TYPE_KEYWORDS` 的键序前 18 项正是我国现行十八个税种
     （增值税到环境保护税，含烟叶税），第 19 项起才是横切专题，`QUICK_TAX_SHOWN` 取的
     就是这个段长。切点落在段中间时会有税种默认点不到。段长与这一枚数由
     `tests/test_server_routes.py` 的 `test_default_row_covers_all_statutory_tax_types`
     钉住（该用例另存一份十八个税种的名字，按单行法律／暂行条例数出来的，不从词表反推）。
     词表挪键序前要想到归类打平时的胜负手：`resolve_tax_type` 比的是（别名长度、
     有无本体法、别名长度），三项全平才由键序决定，2026-10-20 把烟叶税挪进税种段时
     359 道标注题逐题归类结果不变。
   - `GET /api/calc` — 算式展开面板的骨架清单。`骨架` 数组每项给 `名称`／`公式`／
     `参数`／`结果`，`限制` 是 `tax_calc.DISCLAIMER`。`参数` 来自
     `tax_calc.inputs_spec`，每项是 `{名称, 形态, 列}`：`形态` 取 `数值` 或 `税率表`，
     后者的 `列` 直接抄 `tax_calc.RATE_TABLE_COLUMNS`（走 `分段累进` 的三枚是
     上限／税率／速算扣除数，走 `超率累进` 的是上限／税率／速算扣除系数）。列名只能由
     引擎给——前端猜错的那一列会被 `row.get` 当成没填，界面少报一档。参数名与先后一律
     走 `tax_calc.inputs`，所以排表单和报缺参数同源，加一步就多一个框，不会变成
     "算出缺少参数但没地方填"。
   - `POST /api/calc` — 把一条骨架按给定值展开成算式。请求体是 `{骨架: 名称,
     参数: {参数名: 值}}`，值也可以写成带出处的 `{参数名: {值: …, 来源: …}}`
     （`tax_calc._split` 认这两种）。**按参数求值：不调外部模型**，
     与 `/api/ai-interpret` 不同，这一路不动 ⑦ 第 19 条的付费闸门。成功回 `骨架`／
     `公式`／`步骤`／`结果`／`参数`／`无来源参数`／`限制`；`步骤` 每项有 `名称`／
     `算式`／`代入`／`结果`，用到累进函数那一步另挂 `分档`（`适用档`／`逐档`／
     `结果`／`速算式`），分档明细不进下一条算式，只挂着给人对着税率表核。
     四道 400 的分工：① 骨架名不在 `SKELETONS` 里 → `error` 加 `可选` 全名单，
     这道闸排在调用之前，否则 `tax_calc.inputs` 的 KeyError 落到通用分支就是 500；
     ② `参数` 不是对象 → 回一句说明两种写法；③ 参数名有多余 →
     `「骨架名」没有这些参数：…` 加 `需要的参数`，这一道也必须早于求值，因为 `run`
     把调用方的键并进求值命名空间（`values.update(given)`），多给一枚名为 `max` 的键
     就把算式允许调用的 `max` 换成一个 Decimal，随后报
     `'decimal.Decimal' object is not callable`，看着像引擎坏了，实际是请求里多带一个字段；
     ④ 缺参数 → `缺少参数：…` 一次列全（`Missing.names`，按 `inputs()` 的先后）
     加 `缺的参数`，不按步骤挤。取值写法坏掉的那些（非数值、布尔、空表、末档封顶、
     档界与速算扣除不自洽、表行写成列表、表行少给一列）各抛哪一类，见
     `api_calc_run` 的注释与 `tests/test_server_routes.py`，一律 400 并把引擎原话带回。
   - 分析主线四接口的请求体都以 `question` 起头，回包字段与命令行同源：
     `POST /api/classify`（判型，回 `type`／`must_answer`／`sources`／`unanswered`／
     `probes`／`accounting_gap`／`legislative_stage`）；`POST /api/coverage`
     （`qtype`＋`evidence`，后者只收数组或 `null`——`null` 是"还没检"、`[]` 是
     "检了没有"，题型不认识回 400 并附 `可选题型`）；`POST /api/analysis/plan`
     （分轮计划，回 `rounds`）；`POST /api/analysis/gather` 与
     `POST /api/analysis/answer`（联网，参数为 `at`／`read_body`／`check_citations`／
     `max_per_round`，坏值 400；后者多走一步 compose，回主依据／其余法定依据／
     实务口径／待核线索四层底稿）。gather 把部分源失败留在 `errors` 里不抛，整条
     链路失败才 502，`error` 以"分析检索失败："开头。
   - 模板：`GET /api/analysis/templates` 只回 11 项的 `key`／`title` 与 `missing`，
     正文按需取；`GET /api/analysis/templates/<key>` 回单篇 `text`，未知键 404 并附
     `可选`，模板文件缺那一节回 500。
   - 检查工具里类案那一路联网，其余按请求体直接计算：`POST /api/cases`（`topic`／`elements`／
     `mode`／`order`／`pages` 1–20／`limit` 1–100／`shui5`；`shui5=true` 才加税屋
     那一路，取数失败进 `fetch_failures`）；`POST /api/ledger`（缺 `ledger` 直接 400，
     这一层不拿题面推断账上的数）；`POST /api/inspection`（回六字段问询单元与未询问
     清单）；`GET /api/intake/blank` 与 `POST /api/intake`（空白表整份在 `document`
     下，改完原样回传）；`POST /api/reconcile`（`document`＋`confirmed`／`dims`）；
     `POST /api/controls`（`diagnosis` 可直收 `/api/inspection` 的整份输出；无诊断又
     无假设时 400，并回吐取诊断的两条命令）。
   - 数字报这一路单独联网，且**不在六源聚合里**：`POST /api/paper`（`date` 与 `keyword`
     二选一，两个都给或都不给直接 400——两个分支都跑会白发一次"一天八版面几十篇文章页"的
     扫描；`edition` 1–8、`editions` 可重复（逐项过 1–8 值域，越界在任何取数之前 400）、
     `days` 1–30、`size` 1–30、`date_from`／`date_to`）。`date` 那一路回 `articles`／
     `edition_name`／`network`／`_status`／`_from_cache`；`keyword` 那一路回 `results`／
     `total`（**恒为 `null`**：这一站没有可用的站内检索接口，靠逐日扫版面再本地比文，
     拿不到库里总数，写成条数会让上层把命中数当总数）／`_days_scanned`／`_no_issue_days`／
     `_failed_days`／`_editions`。`_status` 四档互不冒充：空（整版取全）、`no-issue`（当天
     没出报——周四／周六／周日整站 404，是出版日历不是失败）、`partial`（点名哪几篇没取到，
     这一档不落缓存）、`failed`（版面页本身没取到）。空命中只说明"扫过的日子与版面里没有"，
     界面文案固定写这一句，不写"报上没有"。
2. **开浏览器呈现**：AI 启动服务并用自动化打开 `http://localhost:5080`，
   把搜索结果 / 法规弹窗呈现给用户。
3. **代点智能引导面板（可选）**：若用户要走向导，AI 用自动化依次点选
   身份 → 税种 → 意图 → 补充条件 → "生成搜索"。面板内部就是按这些选择拼出
   关键词并调用 `POST /api/search`。

`/api/search` 已按 `tax_categories.md` 的 `authority` 自动换源：npc 专题按
`parent_law` 走精确检索，sta 专题改查法规库，响应里的 `_routed` 会写明这次改查了
什么；归不出税种时同一字段写的是"未能归类到税种或专题"。

**空清单有好几种成因，别把它们混成一种**（下面逐条列标记；页面 `renderResults` 的注释里是同一份分流的另一处描述，加一档要同时改这两处，别在任一边写死「共 N 种」）。翻过头还有一种本地就能定的情形：`page` 大于「总数 ÷ 每轮条数」算出的末页，界面报「第 X 页超出总页数」，它不该读成库里没有。搜索源（`chinatax`／`fgk`）取数真失败
（连接超时、HTTP 5xx、响应非 JSON）时带 `_fetch_failed`——这是服务侧故障，界面排在
最前，写成"取数失败…可稍后重试"，绝不能读成"库里没有"（`search_chinatax` 的
`_empty_result`、`tax_fgk._scan_list` 的 `first_error` 分支各置这个标记）。收窄到 0 条
时带 `_filter_note`——接口对"维度拼窄"与"该库没有"回的是同一个 0，分不清，这句
必须原样显示（`source=chinatax`/`fgk` 且 `result.filters` 非空即为收窄）。翻页取空是
`_empty_reason`（见 `tax_web_search.search_chinatax`）。`fgk` 翻完前 N 页没筛出
法规库条目时只带一句 `_error`（那是扫描结论，不是失败）。解读类接口（`/api/interpretations`、
`/api/web-related`）在搜索引擎被拦时会带 `engine_error`（并给出被拦的查询数
`queries_blocked`），此时 `sources` 为空只说明**没取到数据**。这几种标记都不带的空列表
才是本轮未命中，不能据单页窗口断言没有公开解读。被拦与取数失败不进缓存；
搜狗手机端缓存整页元数据 30 分钟，size 只截输出、不分键、不追加请求。
官方解读逐站有序查询，仅复用取数层缓存，到期后重查；无无期限组合缓存和 15 秒线程等待上限。
缓存未命中且冷却中立即报错，
反爬不重试、不跟随跳转，不以代理池或端点轮换绕过；税屋可走自有 native。保护配置不保证站点放行，
手机验证页已观察过、联网阈值未复测，本轮只有本地 HTML 回放，证据见 `references/source_defects.md`。

**搜索栏里没有"省份"，省份只在"官方解读"页生效**。人大法规库只有全国性法规，
没有省级维度。省份下拉现在长在法规弹窗的"官方解读"标签页顶部，切省就是**换检索
站点**：选中某省后这一页改去该省税务局的子站（`{子域名}.chinatax.gov.cn`）检索。
它**不影响**上一步的法规搜索结果。`/api/search` 仍接受 `province` 参数，但只原样
回填给调用方、不参与检索——地方口径要走 L3 用 `--scope title` 查省局文件。

## 第三步：网页能力总览（呈现给用户的内容）

- 搜索框 + 快捷税种按钮 + 高级筛选（检索范围 标题|正文 / 匹配方式 精确|模糊 /
  时效 / 排序 相关度|日期↓ / 数据源 NPC|税务总局|税务法规库|多源聚合 / 公布日期起止）。
  这些控件的**按源生效范围**要说清（`tax_server.api_search` 的四条分支各不相同）：
  - 数据源选税务总局或法规库：范围、匹配、日期、时效、排序五项全下推。前四项经
    `_ui_filters` → `tax_web_search.build_filters` 翻成 search5 的 `wordPlace`／
    `participleRule`／`cwrqStart`+`cwrqEnd`／`xxgkAging`，排序经 `SORT_TO_ORDER` 换成
    `orderBy`（日期↓→`orderBy=1`），实际用到的维度回显在 `result.filters`。日期这一路是真
    收窄（2026-10-02 实测法规库「增值税」起 2026-01-01 → 8 条全落在 2026-01-01～2026-08-27）。
    其余三维在同一基数上的命中数见上文控件那一段，不重复一遍数字。
  - 数据源选 NPC：范围与排序下推；时效发 `status`（数字时效码）；匹配／精确只在
    `resolve_tax_type` 归不出本体法时才听界面那一栏（归得出就被改成精确检索）；
    日期发 `gbrq`，语义是**公布日期**，缺哪一端由 `tax_search.DATE_CEIL`／`DATE_FLOOR`
    补界。只给上界不补下界是空转（`gbrq` 发出去是空数组）：2026-10-03 实测「增值税」
    带 `date_to=2020-12-31` 回 45 条、与不带日期逐条一样，补界后 38 条、区间内最大
    2020-08-04。接口对**精确检索＋区间**这一组会丢掉检索词（`search_tax
    ("中华人民共和国增值税法", search_type=1, date_from="2026-01-01")` 回 88 条、
    首条《民族团结进步促进法》、逐条核对没有一条含"增值税"，同词不带日期是 2 条），
    所以 `search_tax` 取回后再按「标题是否含检索词」复核一次：`total` 只报复核后的
    条数，接口原报的 88 条留在 `source_total`，成因写成整句 `_date_note`。非法日期
    在发请求前由 `tax_search.check_iso_date` 拦下并报 400，不再静默当成"没填"。
  - 数据源选多源聚合：日期区间六路都喂，但生效方式分两种。NPC、总局与中国税网这三路
    由接口自己收窄（`tax_aggregator.aggregate_search` 收下 `date_from`/`date_to`，分别
    下推成 `search_tax` 的 `gbrq`、`tax_web_search.build_filters` 的 `cwrq_from`/`cwrq_to`
    与 `tax_ctax.search_ctax` 的 `startDate`/`endDate`；三家的"日期"字段含义不同——
    公布日期 vs 成文日期 vs 发布日期，同一区间在各侧圈到的条目本就不必相同）；
    搜狗、税屋与微信公众号只在部分条目带日期（搜狗手机端取 `citeurl` 引用行），
    在**本轮取回的条目窗口内**按条目自带日期补筛（`tax_aggregator.DATE_LOCAL_SOURCES`），
    逐源计数回显在 `result._date_filter.local_window`，非零的源由界面渲成 📊 那一行。
    2026-10-03 历史实测「增值税」2024-01-01—2026-12-31：不带日期 16 条里有 4 条越界，
    带日期 9 条、0 条越界（公众号取回 5 条剔掉 4 条）；不是手机新测。**没带日期的条目保留而不删**，
    只另计 `no_date`——缺日期按越界处理会让整源消失，
    空清单就会被读成"该源在这个区间里没有内容"。范围／时效／排序仍按源各自生效，`exact` 由归类结果
    决定；归到 sta 专题时 NPC 整源被剔掉（`sources` 排除 `"npc"`）。聚合那两路同样
    在发请求前校验日期、非法报 400。
  - 「时效」那一栏在换到 search5 两源时整栏换值域：选项由 `syncFilterControls` 从
    `status` 码（现行有效／全部）换成 `AGING_S5` 五个文本值，且默认「全部」而不是
    「现行有效」——白名单里六成条目该栏为空，照 NPC 的默认收窄会把现行文件一起筛掉。
    归类自动换源到法规库那一路也吃同一套映射（见 `tax_server._ui_filters`）。
  空结果按成因分流显示：取数失败（`_fetch_failed`）单独报"取数失败…可稍后重试"排在最前，
  收窄到 0 条显示 `_filter_note` 那句成因，翻页取空显示 `_empty_reason`，
  法规库翻完未筛出显示那句 `_error`；带 `_reliability` 标记的条目在卡面上单独印一行提醒，
  句子直接取自条目自带的 `_reliability_note`（来源没写原因时退成一句明说"未写明存疑在
  哪一处"的话），界面不另存一份按档位配的文案，不再是"仅参考"角标——角标只给一个记号，
  读者不知道该核对什么
- **智能引导面板（4 步向导）**：① 选身份（企业 / 个人·个体户 / 代理记账·税务师 /
  其他）→ ② 选税种 → ③ 选意图（查政策·税率 / 优惠资格 / 风险自查 / 申报流程 /
  发票问题 / 计算标准）→ ④ 补充条件 → 点"生成搜索"自动拼词并搜索。向导里**没有**
  "只看某省"这类选项：省份在本接口不过滤结果，别在界面上造出这个承诺
- **算式展开面板**（页头那枚「算式展开」，`toggleCalc`）：与智能引导、分析工作台三块
  互斥，都靠右滑到同一位置，同开会让后开的盖住先开的却看不见标题，开一块就收掉另外
  两块。骨架清单
  取 `GET /api/calc`，选一条后按 `参数` 的 `形态` 排表单：`数值` 一枚输入框（`calcVal_i`），
  `税率表` 一张编辑表（`calcTbl_i`，列头就是 `列` 那三枚，另有「加一档」和逐行删除），
  每枚参数旁再一格出处（`calcSrc_i`）。这一栏里不出现任何税率、扣除标准或档界，名目
  全部由引擎给、数值由填表的人从检回的文件抄。空着的那一格不进请求体（`calcPayload`
  逐格 trim，整行全空的档当作没这一档，一档都没填就把 `税率表` 整个键省掉），报缺参数
  由引擎给；回 400 时按 `缺的参数` 找回对应控件加 `.calc-missing` 描红，只有文字报错
  看不出少填的是哪一格。求值成功铺三样：`结果` 每枚数一个 chip、`步骤` 的
  「算式／代入／结果」三列、用到累进函数那一步另铺 `分档`（`适用档`／`速算式` 加 `逐档`
  一张表），最末一行的句子是 `tax_calc.DISCLAIMER`（引擎只做算式展开，不含任何现行税率
  与扣除标准，要改口径改的是参数来源）。`无来源参数` 非空时单独一行提醒数值要对着一份
  检回来的文件核、页面不替你判断它出自哪份文件。这一路**按请求体直接计算**：
  `TestCalcRoutes.test_post_never_leaves_the_process` 在请求守卫里跑这一趟仍回 200
  （3.63.0 起不再钉 `socket.socket`：ASGI 测试客户端要起真事件循环，而事件循环自己
  就要建 socketpair。改用的 `assert_offline(allow_local=True)` 仍拦外线、仍把回环记账，
  见 `tests/test_offline_guard.py`），
  与 `/api/health` 报的 `paid_llm.enabled` 无关；它输出的性质是"按你给的这些数展开的
  算式"，不是"系统判定该缴多少"，接出去引用时仍要排在时效核对过的那几条依据后面
- **分析工作台**（页头那枚「分析工作台」，`toggleWorkbench`）：与智能引导、算式展开
  三块互斥，开一块就收掉另外两块——同开时后开的会盖住先开的而标题看不见。打开时若
  问题框还空着，取搜索栏当前词填进去。五个标签：
  - **分析主线**：五枚按钮对应 `① 判型`（`POST /api/classify`）、`② 覆盖率`
    （`POST /api/coverage`）、`⑤ 计划`、`⑤ 取证`、`⑥ 成稿底稿`。覆盖率必须先判型：
    它按题型取依据要件，没有题型就没有分母，页面直接拦下并说明。依据清单那一栏空着
    发 `null`、写 `[]` 发空数组，结果里两者分开渲（空着＝还没检，`[]`＝检了没有）；
    可从上次搜索结果一键铺成清单（标题／链接／文号／摘要），也可粘 JSON。取证与成稿
    复用同一份请求体：观测时点（空着不发）、每轮每源条数（1–200，空着用引擎默认）、
    「取税屋正文」「把实务材料援引的文号回官方库核对」两枚开关默认勾上；这两步会发
    真实检索。结果只显示引擎回的结构：判型铺结论应包含、要取哪类依据、题面没交代的
    前提、建议先问、会计口径缺口、立法阶段；覆盖率铺四态计数、逐项判据、待办与补问；
    计划铺每轮目标／源／命令；取证铺材料表（标题、层级·时效，前 12 条）与逐轮、引文
    核对计数，部分源失败单独报"不能读成库里只有这些"；成稿铺主依据、三类其余依据、
    限制与条数分布（法定／实务／待核）。
  - **类案**：主题必填，要素按逗号／顿号分隔（可空）；模式（穷尽／最近有没有查过）、
    排序（相关度／日期↓／栏目）、翻页轮数 1–20、最多条数 1–100；「加税屋那一路」
    默认关，勾上才走税屋检索（`auto` 先搜狗手机端 site:，未取到时回退自有 native）。候选表给标题、子类型·来源等级·核验状态、
    日期／机关；0 条时候选区明说"没有候选不等于没有这类案件"，取数失败另列在顶部，
    边界清单折叠。
  - **法规**：法规 ID（bbbs）必填，关键词可空、只给官方解读与相关网页。四枚按钮
    对应 `GET /api/detail/<id>`（元数据、关联文件计数与缓存命中标记）、
    `GET /api/text/<id>`（前 80 段与总段落、条文数）、
    `GET /api/interpretations/<id>?keyword=`、`GET /api/web-related/<id>?keyword=`。
    官方解读只列官方域来源；相关网页把税屋、公众号与搜狗全网合并去重，
    `engine_error` 非空时明写"取数没完成，不能读成没有相关内容"，列表里不给实务
    文章加官方标记，也不把摘要当成原文。
  - **检查工具**：下拉五组（账套巡检／稽查模拟问询／多合同受理／合同条款与履行对账／
    内控九要素生成），请求体是一格 JSON，按工具切到 `/api/ledger`／`/api/inspection`／
    `/api/intake`／`/api/reconcile`／`/api/controls`。「填入示例」给的是各自最小的可
    运行形态；受理与对账那一项先取 `GET /api/intake/blank`，把空白表里第一份合同
    改名后铺进请求体。「取空白受理表」单独取一张不改名的空白表：合同名称必须自己填，
    未填时提交会回 400，页面不替用户编一个名字。稽查跑完多一枚「把输出交给内控生成」：把整份稽查输出放进
    `diagnosis`，引擎从「证据缺口」提缺口，不用手工摘。结果只打摘要（风险条目数、
    合同与缺维度数、差异与无法确认数、问询单元数、控制活动数与形态）加原始 JSON，
    判据与明细以引擎输出为准，页面不在这里重算。
  - **输出模板**：切到这一标签才取 `GET /api/analysis/templates`；11 项按
    `TEMPLATE_KEYS` 顺序铺进下拉，选中即取单篇正文原样显示。清单里 `missing` 非空时
    正文区先报缺哪几节、不加载首篇——模板文件与注册表不同源时，先看见缺口而不是
    一篇看似正常的文本。
- 弹窗这一层，旧页与新页不是同一句话术，报出口时要认清楚在哪一页：
  - 旧页（`/`）：结果卡片分两种，别对用户说"都能点开看原文"——带 `id`（NPC bbbs_id）的
    条目点开是四标签弹窗；总局、税屋、公众号的条目没有这个 ID，卡面只给条目自带的
    原文链接，点开无弹窗。要这些条目的正文得回命令行——总局/法规库条目用
    `python search_source/fgk/tax_fgk.py "<关键词>" --body`，税屋与公众号用各自的取正文入口。
  - 新页（`/ui`，3.64.4 起并存）：**所有条目都开弹窗**，按源三档取正文——NPC 仍走
    `id` 那四个接口；`source_label` 是 chinatax/fgk 的走 `fetch_article_body(url)` 抓文章页；
    其余源取不到正文时给直链，并把「官方解读／相关网页」两页改按**标题**查
    （`search_interpretations(title)` 与 `_search_web_broad`，都不需要 ID）。url 进
    href 前一律过 `is_http_url` 协议闸。判据在 `tests/test_frontend_ui.py`。
  - 新页的三块面板（3.64.5 起，`/ui` 页脚三个入口，同一台后端）：智能引导四步
    （`GET /ui/guide`，点一下换一步、上一步的答案随链接回来，收尾 `GET /ui/guide/search`
    交回与检索同一条结果片段）、算式展开（`GET/POST /ui/calc`，骨架下拉与参数区每次
    整段重渲，税率表加档删档都在链接里）、分析工作台（`GET /ui/wb?pane=` 六页，
    运行一律 `POST /ui/wb/{step}`，步骤名对 `_WB_STEPS`／`_WB_TOOLS` 两张表，取数与
    话术复用 `/api/*` 那批 handler——面板不重写一套校验）。状态不在浏览器里：旧页那
    三个全局对象（`CALC`/`WB`/guideState）在新页不存在，每块面板装在槽位里，✕ 就是
    `GET /ui/panel/close?slot=` 把槽位换回空容器。取数与判据仍以上面 `/api/*` 各口为准。
  - 新页弹窗的四枚标签页（3.64.6 起才真接上取数）：标签各指一条路由——`/ui/modal`
    （原文）、`/ui/modal/interp`、`/ui/modal/ai`、`/ui/modal/web`，**每一支都交回整张卡**
    （`#uiModalCard`），不是只换正文容器：只换正文的话点一次标签就把标签条连同剩下
    三枚一起换掉，读者再也切不回「原文」。「官方解读」那一页带省份下拉（服务端
    `taxweb.ui.PROVINCES` 一份 37 枚，与后端 `{province}.chinatax.gov.cn` 那枚模板对得上；
    旧页的 `const PROVINCES` 搬到服务端时整段丢过一轮），选了哪省要在页面上写出来，
    不悄悄换站点；省份只长在这一页——`/api/search` 不读它，放进搜索栏就是装了个假控件。
    **AI 解读那一页分两支**：`GET /ui/modal/ai` 只报闸门状态与代价（`tax_llm.channel()` 的
    原话），`POST /ui/modal/ai` 才真调模型——这一步花的是使用者自己账号的额度，挂在 GET
    上等于一次误刷新一次计费；闸门关着时按钮根本不出现。`article` 档没有条目号，
    AI 那页渲成说明（点了只会报错的按钮不算功能）。
  - 新页筛选面的三维（3.64.7 补齐，全部照旧页 `doSearch` 的 payload 键对账得来）：
    **数据源**四档（`aggregated` 默认／`npc`／`chinatax`／`fgk`，`taxweb.ui.SOURCE_FIELDS`
    每档带 title 说明——默认走聚合是因为单源里 NPC 只有一路，冷启动限定它会漏掉总局与
    另外四路的命中）；**时效**两值域分开填（NPC 与聚合发 `status` 的四枚数字码，税务总局
    与法规库发 `aging` 的五枚中文文本，同一栏在两路上含义不同，所以是两栏各写生效范围，
    不是一栏发两种值）；**页码**只长在有 `pageNum` 的那两路上（`PAGEABLE=("npc","chinatax")`；
    聚合按 size×3 截断、法规库一次连扫若干页再截断，`PAGELESS_WHY` 两句话原样显出，
    不是把按钮禁用充数）。页码不做常驻控件而是走按钮的 `hx-vals`：做成常驻的话读者改完
    筛选条件会停在第 9 页，而新筛法下第 9 页多半已经空了。判「这一层能不能翻页」要读
    后端回交的 `effective_source`——总局专题与境外专题会自动换层，表单里那一枚不是实际生效值。
  - 后端写进 result 的说明行**逐枚各占一行**（`taxweb.ui.meta_rows`）：`_routed`（专题换路）、
    `accounting_note`／`legislative_note`／`overseas_note`（三枚各自一行——原先一条 `or` 链
    把四枚挤成一行，读者会以为只有一种成因）、`_page_note`、`_aging_note`、`_date_note`、
    `_count_note`、`degraded_note`、`_fetch_failed`、`_date_filter.local_window`（逐源四列计数，
    `got=0` 的源跳过）、`_from_cache`（缓存趟要标出来）。空态分五档且**页码超界最优先**：「第 N 页
    超出总页数」与「没有检索到」是两件事，后者会让人去改关键词而该改的是页码。
  - 时效那一维的回执是**后端算好的一整句**（`tax_server._aging_note` → `result._aging_note`），
    与 `_count_note`／`_page_note` 同一口径：界面不自己拼。筛选栏把 `status`（四枚数字码）与
    `aging`（五枚文本）两栏同时摆出来，而后端各吃一枚——NPC 那一路只认状态码，税务总局与
    法规库只认时效文本，聚合那一路只把状态码转给 NPC 那条 future（其余五路没有这一维）。
    生效范围原先只写在控件的 `title` 里，悬停才看得见、截图与打印里没有，于是「填了不吃的
    那一栏」与「筛干净了」在页面上长得一模一样。这一句要说两件事：**这一轮按哪一栏收的**
    （没动它也要说——默认状态码就是「现行有效」，本身是一种收窄）与另一栏是不是空转；两栏
    都没填则一句「这一轮没按时效收窄」，不报空转也不假装收窄。判据读 `effective` 不读
    `source`：归类成总局专题时这一轮实际走法规库，失效的是状态码那一栏，按表单值写就写反了。
  - 聚合那一路交回的列表键是 **`items`**（`tax_aggregator.aggregate_search`），单源才是
    `results`：只读 `results` 的症状是「切到多源聚合就整片空态」，`result_items()` 读两枚。
    总数同理分 `total`／`total_items`。
  - 垃圾标题只许一张词表：旧页 `_GARBAGE_TITLES` 21 枚与服务端
    `tax_related.BLOCKED_TITLE_WORDS` 原本 20 枚交集只有 8 枚，3.64.7 并成 33 枚共用表
    （`tax_doc._BLOCKED_TITLE_WORDS` 是它的镜像，`tests/test_doc_contract.py::TestJunkWordListsStayOneList`
    钉两边集合相等）。新页 `junk_kept()` 走 `tax_related.is_garbage_result(url, title)`，
    **剔掉几枚要写在页面上**——不写就成了「库里 30 条、界面 27 条」那种对不上的数。
  - 旧页三件「顺手」能力搬到服务端（3.64.8），共同点是**旧页吃的是浏览器内存，新页没有那份内存**：
    **快捷税种行**（`GET /ui` 服务端现取 `api_quick_tax_types` 渲方块，「展开其余 N 项」指
    `GET /ui/quick?all=1` 只换那一行）——方块点开发的是 `hx-vals='{"keyword": 词}'` 而**不是**
    `tax_type`，与旧页 `pickTax` 同口径（点一项是换个检索词再搜一次，界面不预判它归哪部本体法）；
    清单没取到要渲「税种清单未取到，请刷新重试」，不是留一行空的方块。
    **带进上一轮依据**（`POST /ui/wb/carry`）——旧页 `wbUseResults` 直接读 `lastResults`，
    服务端版只能按表单带回来的条件**现跑一轮**，页面上必须写明「这是现跑的这一轮」：筛选改过
    或中间又搜过一次，它就不等于读者眼前那一批。检索词留空那一档回的是旧页原话（「先在页首搜一轮，
    或直接把依据清单粘进文本框」），不是空框。
    **问询→内控链跑**（`POST /ui/wb/chain`）——旧页 `wbFeedControls` 把 `WB.lastInspection` 塞进
    请求体，服务端版是同一份请求体先跑 `tax_inspect.build`、再把它的**整个输出**原样放进
    `{"diagnosis": …}` 跑 `tax_control.build`（摘「证据缺口」是引擎自己的活，界面不代劳）；
    两枚引擎都只读注册表，所以链一次不多花钱。问询那一段报错时**不再跑内控**，原话交回。
- 类案与数字报这两路的保真（3.64.12）——两处都是「面板摆了输入、按钮也发了请求，
  跑通却什么也没渲」这一型：
  **类案**引擎 `tax_cases.collect` 交回的列表键是 **`candidates`**（行内是中文键：
  标题／链接／日期／机关／子类型／来源等级／核验状态／要素命中），渲侧原先读的是
  `cases`——读错键的症状不是报错，是**永远渲空态**，看起来像「没查到」。空态那句也
  改成引擎 `render()` 的口径：**没有候选不等于没有这类案件**，并紧接着列出
  `fetch_failures`（`word：error` 逐条）——取数失败与判空是两件事，混成一句会让人
  去改检索式而不是重试。下拉值域一律照**引擎校验那句**抄（`mode` 只认
  `exhaustive`/`recent`，排序四枚 `relevance`/`date_desc`/`category`/`date_asc`），
  不照旧页视觉抄：抄视觉那版给的是 `title`/`fulltext`/`date`，读者一选就 400。
  要素与翻页轮数旧页有、新页整段没搬（要素是拼三轮检索式的原料，轮数决定发几页），
  切分沿用旧页的 `[,，、;；]`。
  **数字报**两支互斥（`api_paper`：日期支交 `articles`、关键词支交 `results`，行键是
  **英文** title/url——与类案的中文键不同一套，两支不能共用一处读取），渲侧读
  `articles or results`；多版面输入 `editions` 搬回来了（数字报名义 8 版而栏目名逐日
  漂移，只扫第 6 版会漏掉别版上的税案稿），并把「周四、周六、周日不出报，会回
  『当天没出报』」写在面板上——那不是没稿子。
- 随行标签与字段级对账（3.64.13）——这一档先是照「屏幕上那行字」对账，旧页 143 枚
  label/按钮/提示字面里报出 87 枚「缺」，逐枚看下去大半是措辞重写与占位符差异，
  还有三枚弹窗片段因签名首参是 `server` 不是 `title` 直接报错、让那个数进一步失真。
  判据因此降到**字段级**：面板渲出的每一枚 `name=` 都要真被 `wb_payload` 发出去
  （只对填了值的框成立——空框不发是设计；`date` 与 `keyword`/区间互斥，按实际生效
  那一支豁免）。由此补回六件：报纸起日止日（`api_paper` 收 `date_from`/`date_to`，
  填了具体日期就不发区间）、观测时点 `at`（gather/answer 两支共用，**留空不许发**——
  `check_iso_date("")` 会把空串当坏值 400）、每轮每源条数的 1–200 范围字样、
  类案「检索类案」与工具「填入示例」两枚按钮字面、类案结果的**检索轮次（N 条）**一节
  （行形照 `tax_cases.render()` 的 round/word/why；候选为空时这一节尤其要紧——读者要能
  分清「检索式写窄了」与「这批库没有」）。尺面另配一枚「摘掉区间转发必红」的字段级
  变异自检，五档注入全红。
- **交互脚本走官方 CDN，版本钉死**（3.64.12 按用户令 m55829 改）。新页唯一一枚脚本是
  `taxweb.ui.HTMX_SRC`＝`https://cdn.jsdelivr.net/npm/htmx.org@2.0.7/dist/htmx.min.js`；
  原先供在仓里的那份 htmx 副本（51,076 字节，SHA256
  `60231ae6ba9db3825eb15a261122d5f55921c4d53b66bf637dc18b4ee27c79f9`，与 unpkg／jsdelivr
  上同版本一字不差，3.64.4 入库）与它的 `/static/htmx.min.js` 路由**一并删除**。
  **改的理由**：这一页本来就六个源全要联网，「断网也能用」从来不成立；vendor 换来的只有
  「同源」一层自足，代价是仓里躺一枚二进制资产、多一条路由，以及真要打单文件 EXE 时要
  `--add-data` 带它进包并按冻结基路径（`sys._MEIPASS`）读文件——CDN 只是个 URL，
  与 Python 进程从哪读文件无关，反而没有这层。**保留的是钉版本**：本仓「读者做得出的动作
  一律 200＋服务端原话进片段」整套状态码口径是按 2.0.7 的默认 `responseHandling` 实测定的
  （`ui_panels.py` 里那句「`hx-swap:value` 这一档没实现」是同一份实测），所以 URL 带
  `@2.0.7`、不写 `@latest`；代价也写明白——CDN 侧取不到脚本时页面只剩静态骨架（症状是
  「点了没反应、控制台一条 `htmx is not defined`」），升级要重跑前端行为尺。
  脚本取不到与浏览器禁脚本是两种情形，后者页面备了一枚 `Noscript` 写明「这一页的动作要靠
  浏览器的脚本」，不静默。FastHTML 官方默认头用的就是这枚 CDN URL（`fasthtml/core.py` 的
  `htmxsrc`，`fast_app(htmx=False)` 才关），本仓现在与官方默认同源；载体仍是裸 FastAPI，
  那套默认头没有生效过，脚本由 `_page_doc()` 自己写。
  尺面：`test_frontend_ui.py::test_only_script_is_the_pinned_htmx` 断枚数＝1 且 src 含
  `htmx.org@2.0.7`、不含 `/static/`、不含 `@latest`；`test_the_asset_route_is_gone` 断
  那条路由已 404 且仓内文件不存在；`test_api_carrier.py` 的 `EXPECTED` 随之 46→**43 枚**
  （3.66.11 撤 `/ui/wb/example` 与 `/ui/wb/blank-intake` 两枚孤儿 JSON 路由后 45→43，
  3.66.45 起注释残段与计数叙述对齐）。
- **取数中的一句话也是产品**（3.64.9）。旧页每一处取数都先往目标里写一段占位再等结果，新页换成 HTMX 时这一层整段没搬过来——现在三处都补回：检索面（筛选栏与结果区之间一枚 `#uiPending`）、三块面板（`#guidePending`/`#calcPending`/`#wbPending`）、弹窗四页（`#uiModalPending`）。**占位件一律挂在交换目标之外**：放进 `#wbOut` 里，第一次结果回来就被换掉，之后再也不会出现。挂法用声明式属性（容器上写 `hx-indicator="#…"`；不写则 htmx 把触发元素自身当指示器，样式就跑到按钮上去了）。隐藏/显示那两条规则由 htmx 自己注入，CSS 表里不再抄一份。尺面要连属性一并断：占位件自带 `htmx-indicator` 类名与容器写没写 `hx-indicator` 是两件事——只断类名，把容器上的属性摘掉照样绿（八段变异里抓出来的假绿）。
- 工作台模板那栏显的是**标题**不是键名，清单与缺节清单都取自同一个 handler；`missing` 非空时 pane 一打开就写「模板文件缺这些小节：…」——旧页在这一档连首份正文都不自动载入（原先的做法是点了「看正文」才报）。
- AI 解读正文按**行首**的 `## ` 切段（与旧页 `/^##\s+/gm` 同锚）；不带行首锚会把模型写在句中的 `## ` 当成新标题、把 `###` 也砍开。取数失败那一档照旧页原话：「这一步调用你在 TAX_LLM_CMD 指定的外部模型…不会在失败后重试」。
- 卡面 📅 那一栏的词按源给：`taxweb.ui.DATE_FIELD`，七枚键与
  `tax_aggregator.DEFAULT_SOURCES` 同集再加单源那一路的 `fgk`，值写这一路收的是哪枚
  字段（公布／成文／发布／站点发布）；`renderResults` 经 `dateFieldLabel(item)` 取词。
  钉它的是 `TestFrontendSourceVocabulary` 那一条：接口自己收窄那三路（`DATE_SERVER_SOURCES`）
  逐源对上后端 `DATE_SERVER_FIELDS` 的字段名，`fgk` 与 `chinatax` 两枚必须同词（`tax_fgk`
  从 search5 的行里原样抄 `publish_date`），`sogou` 对上「站点发布」——手机结果日期取
  `citeurl` 引用行、不是每行都有，不得用摘要日期顶位。表里没有的源退成中性的"日期"，
  不猜它是什么日期。改前那一枚是 `renderResults` 模板里写死的「公布」，六路共用（提交
  d65da7b 可查旧页，已退役），于是总局与法规库卡面把成文日期标成了公布日期；
  2026-10-20 真浏览器实测改后：`source=chinatax` 搜「增值税」四张卡全印「成文:」，
  `source=aggregated` 里 NPC 卡印「公布:2024」与总局卡的「成文:2021」并排。日期值本身
  一处没动，动的是那一枚字段名。弹窗头（`renderLawTextTab`）那一枚仍写「公布」——
  那个页面只对带 NPC bbbs_id 的条目打开，`publish_date` 本就是人大库的公布日期
- 来源角标（`source_label`）读条目上的 `_source`：聚合那一路由 `tax_aggregator` 逐条标，
  四路单源（含 sta／overseas 两处自动换源）由 `tax_server._stamp_source` 标，所以屏上
  每一条都带着"这一批实际是谁取回的"。`SOURCE_UI` 数的是聚合六路，比 `SEARCH_SOURCES`
  少一枚 `fgk`——那是总局换源后落到的一层，不在六路之内，这一枚退回条目自带的
  `source_label` 渲角标。改前 `renderResults` 里那一枚写成 `SOURCE_UI[item._source] ? … : ''`
  的行内三元（同一提交可查），`_source==='fgk'` 的卡片整枚角标不渲染，而同一条卡片的
  日期栏已经按 fgk 标成「成文」，等于一边承认这一路有身份、一边把身份藏起来
  （实测 `source=npc` 搜「转让定价」，改后两条换源到法规库的条目角标印「税务总局法规库」）
- 六源在界面上的名字只存一份：`taxweb.ui.SOURCES`（键序、`label`、
  `icon` 逐字对齐后端 `tax_aggregator.DEFAULT_SOURCES` 与 `SOURCE_LABELS`，`short`
  供「每源几条」那一行，`url` 供页脚链接）。七处渲源名的地方全从这张表取：每源计数、
  区间内补筛的逐源计数、卡面来源角标、页脚站点清单、空结果那句"切到多源聚合能查到
  哪几路"的提示、弹窗页脚的法规源名、页首副标题。副标题那一句由 `renderHeroSubtitle`
  拼：路数取 `Object.keys(SOURCES).length`，名字取 `AGG_SOURCE_HINT`（由 `SOURCES`
  的 `short` join 出）。改前那里是一行写死的静态文案「数据源自国家法规库 · 实时同步 ·
  现行有效」（提交 d65da7b 可查旧页，已退役）：既断言了结果只出自一路，
  又对整屏结果承诺"现行有效"，而时效是否收窄要看这一轮筛了什么。当前六源中的网页入口
  是搜狗（源键 `sogou`），旧 360 展示不是当前源枚举；本轮未做新的联网界面实测。
  这几处改前各抄了一份，抄本之间已经互相不一致：npc 与 ctax 两处文本与后端不同（界面写
  "NPC国家法规库""中国税网(报社登载)"），页脚手写的站点清单只列 3 个，空结果提示只报
  两路。`tests/test_server_routes.py` 的
  `TestFrontendSourceVocabulary` 逐键比对内容并查出词表之外的第二份，加一路源只改
  后端那一处就会在这里显形
- 筛选栏的静态文案不写源语义。「日期」「时效」两枚控件的悬浮说明由
  `test_date_and_status_tooltips_name_no_source` 查：既不许出现源名，也不许出现某一路
  自己的字段名。理由是这两句对整屏结果说话，而本轮究竟哪一路收哪一枚日期字段、取回与
  剔除多少条，只有后端逐轮才知道（`result._date_note` 与 `_filter_note`）；说明只声明
  有两种生效方式——接口自己收窄、在本轮取回的条目窗口内补筛——并把读者指到结果上方
  那一行。字段名因此必须真的出现在那句里，`tests/test_date_window.py` 的
  `test_note_names_each_server_field` 拿 `DATE_SERVER_FIELDS` 三枚逐一比对
  `_date_scope_note` 的输出
- 快捷税种那一栏铺 `GET /api/quick-tax-types` 回来的 33 项，前 18 项（现行十八个税种）
  直接给按钮、其余 15 项由"展开其余 15 项"这一枚铺开（`QUICK_TAX_SHOWN` 取词表税种段
  的段长，与清单总条数无关；段长变了这一枚要跟着变，用例 `test_default_row_covers_all_statutory_tax_types` 会报红）。
  点一项就是把专题名填进搜索框发一次检索，界面不预判它归到哪部本体法——换源规则在
  `api_search` 那一侧
- 4 Tab 法规弹窗：法规原文（关键词高亮）/ 官方解读 / AI 解读 / 相关网页；
  AI 解读这一页在切进去时会把闸门状态写在按钮下方——未开启时那里就是开启步骤，
  不是"生成失败"
- 税法要件落在会计确认与计量上时，结果区上方多一条提示（`/api/search` 的
  `accounting_note`）。这一栏只说该去取准则，界面上不答会计问题
- 题面点名的是草案/征求意见稿时，同位置多一条"收录范围"（`/api/search` 的
  `legislative_note`，判据见 `out_of_library_layers.md`）
- 填了日期起止时，结果区上方多一条 📅（`result._date_note`）：这一句按源说明区间
  是被接口收的还是在本源窗口内补筛的、两个"日期"字段含义不同、补筛到 0 条不能读成
  "该源没有内容"、没带日期的条目已保留但不算区间内。补筛的逐源计数另列一条 📊，
  由 `result._date_filter.local_window` 渲出「取回／区间内／区间外剔除／无日期保留」
  四个数，只列本轮真的取回过条目的源。两句都在 `_routed` 那条下面、卡面之前，
  文字全部来自后端，前端不自己判断哪一维生效
- 相关网页这一页取不到时，头部那行的"全网检索被拦，…"是后端给的一句成因
  （`tax_http.short_reason` 整形过的错误，或搜狗反爬／冷却／预算保护的错误说明），不是裸异常文本；本地预算耗尽不等于站点封禁

### 3.66.2：界面层七处「看着在、其实不可用」

FastHTML 重写把结构搬过来了，但有一批控件只在源码里存在、屏幕上不可达。逐条定死：

- **筛选栏不能复用右侧抽屉类**。`.guidance-panel` 是 `fixed; right:0;
  transform:translateX(100%)`，盖在首页 `<details>` 上会把整条控件推到屏外（实测
  `x=1280`）。首页那一条是**内联展开**：`.filters-panel[open] .filters-bar`
  才 `display:grid`，两列，日期那一组跨两列（`.filter-group-dates`）。
- **三块面板要带 `open` 才有出场机会**。`ui_panels` 的引导／算式／工作台包装都是
  `guidance-panel open`；只有 `guidance-panel` 时片段注入槽位也停在屏外。关闭仍是
  面板自己的 ✕ 把槽位换回空容器。
- **检索要有等待指示**。`hx-indicator` 挂在 `<main>` 上（查询框、搜索按钮、税种
  方块、示例词、页码都从它下面发起），`#uiPending` 只在请求期间显形；htmx 自带
  规则只改透明度，会白占一行，所以两枚选择器按 `.htmx-request` 显隐。
- **弹窗必须有遮罩外圈**。`modal_fragment` 交的是 `.modal-overlay > .modal`；
  只交 `.modal` 时会按普通块排进 `#uiModal`（页面最底部），点了「原文」看不见。
- **结果卡的「原文」按钮不能借用弹窗标签样式**。它有自己的 `card-open`（标题行
  `card-head` 用 flex，标题占满、按钮靠右），否则会挤在标题后像标题的一部分。
- **空检索词要说人话**。仍回 200（htmx 不交换 4xx），但交回的是
  「先输入一个检索词」那段（`ui.empty_keyword_fragment`），不是接口层的
  `keyword required`；`/api/search` 那一侧保持 400 英文原话。
- **样式表带内容指纹**。`/ui.css?v=<sha1 前 10 位>`：WebView2 会缓存同 URL 的
  CSS，改完样式重启服务、刷新页面仍是旧版——这类「改了没生效」最难查。内容不变
  URL 不变，内容一变 URL 就变（`ui.css_href()`）。

验收：`tests/test_frontend_ui.py` 93 条＋`test_frontend_assembly`＋
`test_server_routes`＋`test_desktop_shell` 共 254 passed；另有真机实拍（首页／
筛选展开／三块抽屉／检索等待／原文弹窗）。

### 3.66.3：markup 回到样式表已有的类（对齐参考仓库）

`page_css.py` 本来就是参考页 `huang-doudou567/tax-policy-search` 样式的结构化
等价表（`.hero` 100px、`.quick-tax` 六列、`.hero.compact`、`.result-card .title`
都在），差距在 markup 没接上。这一版接上，且不加一行脚本：

- **页首标记**：`.hero-mark` 是一个空 `Div`，三条正文线与折角由 `::before` /
  `::after` 画（`border`＋`box-shadow`＋`currentColor`）。不写 SVG 字面——这一层
  有「模块里零标记字面」的尺（`TestSourceIsPurePython`），图形只能交给样式表。
- **税种网格**：容器与空态都用 `.quick-tax`，按钮不再带 `choice`；六列、与检索框
  同为 520px 宽，「展开其余 N 项」是网格外整行居中的文本链（点它只铺开清单，不是
  又一个税种），窄屏由 `@media(max-width:800px)` 收成三列。
- **结果卡标题行**：`#序号`（`.result-index`）＋来源小签（`source_label`）＋标题，
  「原文」仍是右侧 `card-open`。序号让读者能把「第几条」说给对面的人听。
- **紧凑页首**：`body:has(#uiResults .result-card) .hero` 等六条选择器收紧页首
  （参考页靠 JS 加 `.hero.compact`，这一层没有脚本，`:has` 是等价写法）。
- **等待态**：`#uiPending` 里加 13px `.loading-spinner`，与「正在取数」同排。
- **页脚**：收成一句「N 路数据源 · 搜索结果仅供参考，以官方发布为准」——不手写
  站点清单（`test_footer_is_one_line_not_a_hand_listed_set` 钉这一点）。
- **不吃旧缓存**：首页与样式的响应头都带 `no-store`，样式地址再带一份内容指纹。
  WebView2 按 URL 做磁盘缓存，改完样式桌面上还是老样子是这一层最难查的故障；
  页面内容随进程里的模块走，没有「几分钟内不会变」的理由。判据是
  `TestNoStaleCache` 两枚（摘掉响应头即红）。

**没钉住的是「像不像参考页」**：自动化只钉「类在样式表里存在」与「markup 用到了
这些类」，观感差异仍要人看截图。取舍上宁可少一处装饰，也不引图片／图标字体／
第二枚脚本——页面资源必须全部同源（3.66.2 的六条理由不变）。

### 3.66.4：工作台字段与弹窗链接

- 分析工作台的「题型／条数／观测时点／已检回的依据／检索词」原来是 `Label` 与
  `Input` 同排、输入框 `width:100%`，在 620px 抽屉里挤成「标签一行、输入框一行、
  下一个标签又跳回上一行」，读者对不上哪枚标签管哪个框。3.66.4 起
  `.wb-panel .wb-row` 改块级堆叠（标签在上、控件在下、行间 8px），输入框
  `box-sizing:border-box`。
- `.modal-body a` 原来是浏览器默认蓝下划线，与整页黑白口径不一致；改为黑字细下划线、
  hover 变红。外链仍由服务端在片段里渲染，不额外加脚本。
- 一次自伤记在这里：CSS 数据表的 `("r", …)` 条目是**原样拼接**，给 `.wb-pane.on`
  补 padding 时写成两条 `("r", …)`，发射出 `display:blockpadding:16px…`，整条规则
  非法、浏览器直接丢弃，面板在屏幕上全白。类名闸只看「类在表里」，看不见 CSS 语法错。
  3.66.4 加 `test_no_two_declarations_are_glued_in_the_emitted_css`：按「一条声明里
  出现两个冒号」判黏连（`url(` 豁免）。
- 仍**没钉住**观感（留白、字号、密度）；自动化钉的是「不挤压、不黏连、类存在」。

### 3.66.5：让窗口自己报构建号，并把展开行改回替换

- 现象：点「展开其余 N 项」后税种方块变成一字一竖；页面上没有任何版本标记，旧窗口与新构建分不清。
- 根因：展开片段自带 `#uiQuick` 容器，按钮却用 `hx-swap="innerHTML"`，片段被套进原容器，六列网格只剩一格宽。
- 改法：两处 `hx-swap` 改 `outerHTML`；页脚加「构建 样式指纹」；桌壳 `open_window()` 的 URL 加 `?v=启动时间戳`（WebView2 会整页复用同 URL 文档）。缓存头仍是 3.66.3 起的 `no-store`，三者互补：头管单次请求、`?v=` 管整页复用、构建号管「这是哪一份」。
- 判据：`tests/test_frontend_ui.py::TestNoStaleCache` 三枚，加上 `tests/test_desktop_shell.py` 的 URL 形状。

### 3.66.6：桌壳只复用「同一构建」的服务

- 现象：改完界面、重开窗口还是旧页面。壳的 `run()` 探到 5080 上有人答 `/api/health` 就直接开窗指过去——那台可能是上一版进程，页脚构建号只是印出来，没人拿它做判断。
- 改法：`/api/health` 增报 `build`（`taxweb.page_css.fingerprint()`，与 `/ui.css?v=`、页脚同一枚）；壳用 `server_is_current()` 比对，缺 `build`（旧版本）或不相等都不复用，另起一台并打印原因。
- 判据：`tests/test_desktop_shell.py::TestReuseOnlyTheSameBuild` 四枚；`tests/test_server_routes.py` 的健康检查断言 `build == fingerprint()`。

### 3.66.7：面板按钮挂的是弹窗标签的类

- 现象：分析工作台里「检索类案」「运行」「取报纸」「展开算式」在真机上是浏览器默认灰块，
  与页首那枚红搜索钮完全不是一个语言。
- 根因：`scripts/taxweb/ui_panels.py::_btn()` 一直返回 `cls="tab-btn"`，而 `.tab-btn`
  只在 `.modal-tabs` 选择器下有样式；`page_css.py` 里的 `.wb-btn` / `.wb-btn.primary`
  写好以后没人用——样式表和 markup 各走各的。
- 改法：`_btn()` 默认 `wb-btn`，每组的主动作传 `primary=True`（黑底白字，一组一枚），
  禁用态补 `.wb-btn:disabled`（引导页「点上面的选项自动进入下一步」不再像可点）。
- 判据：`tests/test_frontend_ui.py::TestPanels::test_panel_actions_use_the_panel_button_class_not_the_modal_tab_class`
  渲出类案面板，断言主动作是 `class="wb-btn primary">检索类案`。

### 3.66.8–3.66.10：`/ui/results` 错误档一律折进 200 HTML 片段（htmx 交换目标不冻屏）

- 现象：`#uiResults` 是 htmx 交换目标，默认 responseHandling 不交换 4xx——`POST /ui/results`
  筛选值写错回 JSON 400、或取数失败的空态被尾巴读成「没有检索到」，画面冻住。
- 根因：`/ui/*` 片段路由的非 200 档原样 `return as_json({...}), 400`；`_fetch_failed` 键不在
  `_empty_state` 的早返回判据里，掉进「没有检索到…换更短的关键词」尾巴。
- 改法：非 200 档改 `HTMLResponse(ui.results_fragment({"keyword":k,"result":{"_error":err}}))`，
  与 `ui_guide_search`（3.66.5 已立「读者做得出的动作一律 200＋原话进片段」）同式；
  `_fetch_failed` 进 `_empty_state` 早返回判据。`/api/*` 一侧仍回 400 JSON 英文原话。
- 判据：`tests/test_frontend_pages.py::TestResultsErrorIsAnHtmlFragment`（`_error` 与
  `_fetch_failed` 两档都断 200+HTML、正文含原话、不含「没有检索到」/「换更短的关键词试试」）；
  `tests/test_source_defects.py::TestFrontendShowsDegradedNote::test_empty_state_keeps_the_causes_apart`。

### 3.66.43：`/ui/wb` 工具名写错档改 200 HTML 片段

- 现象：`POST /ui/wb/{step}` 的 `tool` 分支写错工具名回 JSON 400，`#wbToolBody` 冻屏。
- 改法：该支折 `_panel_html(panels.wb_result_fragment("tool", {"error":...}))` 200，
  与 3.66.41 slot 写错档同口径（「读者填得出的形状一律 200 渲片段」）。
- 判据：`tests/test_frontend_pages.py::TestWbPanelErrorsFoldToHtml`。

### 3.66.44：点原文链接在应用内开新窗（不跳系统浏览器）

- 现象：六枚原文链接 `target=_blank`；pywebview 默认 `OPEN_EXTERNAL_LINKS_IN_BROWSER=True`
  时 edgechromium 对 _blank 走 `webbrowser.open`，点一条原文把人送出应用。
- 改法：`shell.py` `open_window` 在 `create_window` 前设
  `webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"]=False`；壳加唯一 js_api 桥
  `_LinkBridge.open_in_app`（只认 http/https、新开一窗、返回布尔）；`ui.py` `_page_doc`
  尾加捕获阶段拦 `_blank` 的脚本（`window.pywebview.api.open_in_app` 在场才接管，
  无壳浏览器直开页面不受影响）。六枚 `target=_blank` 语义保留。
- 判据：`tests/test_desktop_shell.py::TestShellOpensInApp`（桥只认 http、`settings=False`
  排在 `create_window` 前、页面 HTML 带拦脚本、六枚 _blank 保留）＋
  `TestShellPointAtTheRightThing.test_shell_has_only_the_link_bridge`。

### 3.66.45：撤孤儿路由残留叙述对齐（45→43 枚）

- 现象：3.66.11 撤 `GET /ui/wb/example` 与 `GET /ui/wb/blank-intake` 两条活路由后，
  handler 注释残段、`test_api_carrier.py` 类 docstring 与断言（「45 枚路由」）、
  `test_frontend_ui.py` L14、`references/web_interface.md` L453、`README.md` L146 仍写旧计数。
- 改法：删 14 行注释残段；「45 枚」改「43 枚」（实测 `EXPECTED` 43 枚、18 条测试方法）；
  「46→45」改「46→43」并补「3.66.11 撤两枚孤儿 JSON 路由后 45→43」。
- 判据：`grep ui_wb_example|ui_wb_blank_intake` 零命中；`test_api_carrier` 11 passed。

### 3.66.46：竖排坐实为旧程序读数（纯取证）

- 现象：截图里税种方块竖成一列。3.66.46 坐实是 3.66.44 之前 `repeat(6,minmax(0,1fr))`
  写死六列（「城镇土地使用税 7 字必竖成一列」那次踩过）的旧版读数，未重启壳即见旧 HTML。
- 改法：无代码改动（`page_css.py` 早已 `repeat(auto-fit,minmax(100px,1fr))`＋`white-space:nowrap`）；
  纯取证登记，下一候选＝整站冒烟真机复望。

### 3.66.47：`/ui/wb` 两支非对象请求体折 200 HTML 片段

- 现象：`POST /ui/wb/step`（`chain`）与 `POST /ui/wb/tool` 非对象请求体（body 非 JSON
  或非 dict）原回 JSON 400，经 htmx 交换目标 `#wbStepBody`/`#wbToolBody` 不交换 4xx ⇒ 冻屏。
  兄弟 `POST /ui/results`（3.66.8）与 `GET /ui/guide/search`（3.66.5）早已折 200 HTML，
  唯 `/ui/wb` 两支漏了。
- 改法：非对象档改 `return _panel_error(msg)`（200 HTML 片段、同 id 包壳），`/api/wb` 一侧
  仍回 400 JSON 英文原话。
- 判据：`tests/test_frontend_pages.py::TestWbPanelErrorsFoldToHtml` 三枚（`step` 非对象、
  `tool` 非对象断 200+HTML；`/api/wb` 一侧断 400+JSON）。

### 3.66.48：税种方块 auto-fit 竖排复望确认（纯取证）

- 现象：同 3.66.46，本轮在新构建 `page_css.py` 上复望一遍坐实「现行 CSS 下不会复现」。
- 改法：无代码改动；现读 `emit_css()` 全表 `writing-mode=0`、`repeat(6=0`、
  `repeat(auto-fit,minmax(100px,1fr))=1`、`white-space:nowrap=6`；`.hero-inner` 限宽 560px。
- 判据：`.tmp-inspect/audit648.css` 全表 grep；`source_defects` 3.66.48 行登记「没钉住＝
  真机 WebView2 里新构建开窗实测」。

### 3.66.49：`/ui/*` 15 枚路由错误档全表审计（纯取证）

- 现象：3.66.47 登记里自陈「没钉住＝将来加新 `/ui/*` 路由会不会再回 JSON 4xx」。
- 改法：`.tmp-inspect/audit649b.py` 按现行 `tax_server.py` 全表扫 15 枚 `/ui*` 路由，
  逐枚抠 def 体判 HTMLResponse/_panel_error/_panel_html/_modal_error 与 as_json+4xx 两类出口。
  实测 14 枚 200-HTML＋`/ui.css` 无错误出口（正常），**无 JSON-4xx 残留**。
- 判据：`audit649b.py` 输出全表；`source_defects` 3.66.49 行登记「没钉住＝将来加新路由时
  要照同口径」。

## 第四步：合规约束不变

走网页路径**不豁免**任何顶层约束：仍须先分析再检索、仍须完成层级下挖与六源聚合、
仍须先判时效再引用、附实时时间戳与免责声明、禁止代替用户报出应纳税额、禁止预测
稽查结果、禁止引用已废止法规不标注。`/api/ai-interpret` 只是把同样的内容换成网页
呈现，不替代 SKILL.md ⑦ 禁止行为清单。
