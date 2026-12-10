# szse-lawrules 子技能：来源、实测取证与硬约束

本目录收录的是**本项目自行编写**的查询式子技能（对标 `maodocs/`、`chenyiwei-bbs/`、
`税屋`）。上游只有一个人工维护的抓取脚本（`D:\CPAHelperForExcel\…\szse-lawrules\
scripts\szse_lawrules_scraper.py`，playwright+openpyxl 全站爬成 Excel），本项目**不改
那份原技能**，只把"深交所法律规则"这一信息源按查询式重做成仓库原生子技能。

用来给母技能的「专业口径缺口」那一层（在 L1–L4 之外）补上**证券交易场所自律规则**这一格——六个税收源、
MaoDocs、chenyiwei-bbs 都不收交易所自己的业务规则。

## 收录来源

| 项 | 值 |
|---|---|
| 站点 | `http://www.szse.cn/www/lawrules/`（深交所官网，公开匿名可访，无 token） |
| 左侧导航通道 | 49 个 `index.html` 叶子页（2026-11-26 再枚举仍是 49）；其中被 `szse.CATEGORIES` 表覆盖 **18 枚**、表外 31 枚 ⇒ `build` 默认只吃表里那 18 枚 |
| 本目录文件 | `SKILL.md`（技能说明）、`szse.py`（build/query/fetch/categories） |
| `szse.py` SHA-256 | `abdbe7675f103efd5219ccfc67d4ed32008e3359b9cedada2754e466f8c22ebb`（2026-12-10 清理离线表述两行文案后现算；上一版 `b3563e62d754…` 是 2026-11-30 列表接口那一改，再往前占位锚那一改单独是 `e8880f876c12…`、2026-09-29 那版是 `a9b6fd15…`） |
| 索引产物 | `szse_index.json`（`build` 生成，随技能分发不含，已在 `.gitignore` 内） |
| 依赖 | 全部标准库直连（2026-11-30 起业务规则通道走 `/api/search/content`）；`scripts/core/tax_browser.py` 只作接口失效时的兜底（**不新增依赖**） |
| 模型额度 | **不调用任何模型，不消费任何额度** |
| 抓取时间 | 盘上 `szse_index.json` built_at 2026-11-30 07:57:33（18 键全量 890 条）；站点面 2026-09-29 / 2026-11-26 / 2026-11-30 各复量一轮，见文末两节 |

## 站点渲染的两种形态（决定了 build 的默认范围）

| 形态 | 通道 | 取法 | 当日实测 |
|---|---|---|---|
| **内联 SSR** | 法律 / 行政法规 / 司法解释 / 证监会规章 / 适用指引 / 规范性文件 / 废止公告 | 纯 urllib：每条是 `<li>` 里 `var curHref`/`var curTitle` + `<span class="time">`；翻页 `index.html→index_N.html` | 7 通道 **602** 条（2026-11-26 逐通道复核盘上索引：45+84+79+71+38+269+16），`build` 默认覆盖 |
| **运行时模板 + 站内列表接口** | 11 类“本所业务规则”（`szse.CATEGORIES` 里 render=api 的那 11 枚：通用/股票/发行上市/审核/持续监管/债券/基金/衍生品/REITs/会员/交易通则） | 页面 HTML 只挂 EJS 模板（`_.each(data,…)`），直连抓页面解出的是占位锚（`_parse_rendered` 拦掉）；**但模板那一屏的数据是页面自己 POST `http://www.szse.cn/api/search/content` 取的**，栏目码写死在通道页的 `currentMenuId:'…'` 里 ⇒ 标准库两发枚举全量（`_menu_id`+`_enumerate_api`）。`--browser` 保留 `tax_browser.BrowserSession` 那条渲染路作兜底 | 2026-11-30 逐通道枚举合计 **166** 条（2026-11-26 浏览器路只有 155）；形状与判据见文末「列表接口」那节 |
| **落地页快照** | `lawrules/index.html` | 内联混排约 122 条最新业务规则，stdlib 直取 | `build --snapshot` 2026-09-29 实测 122 条；2026-11-26 直连一发 `szse._parse_static_page` 仍 122 条 |

默认 `build --snapshot` 产出 **890 条 = 602 SSR 通道 + 166 业务规则（接口） + 122 落地页快照**（2026-11-30 实测，全程标准库、不开浏览器）。旧版这里写「724 条 = 602 + 122」并说业务规则要 `--browser` 才有——**该判 2026-11-30 作废**（见文末那节）。再早还写「724（582 + 122）」，582 与 724 自己对不上，少的 20 条在 `csrc_file` 那一格（269 条，旧记 249）。

## 实测校正（以本机当日返回值为准）

| 现象 | 实测证据 | 对主线的影响 |
|---|---|---|
| **URL 的 t 编号不表版次** | `…/t20250327_612564.html` 标题"（2023年修订）"、列表日期 2023-12-15，t20250327 只是 CMS 生成序号 | 引用写"规则名＋（修订年份）"，别拿 URL 编号或文号当版本依据（与 chenyiwei `docNo`、MaoDocs 文号陷阱同源） |
| **列表日期≠施行日** | 详情页正文写"自发布之日起施行"并另列废止旧文号，与列表 `class="time"` 日期口径不同 | 本技能只给目录与定位；生效时点按正文自述，不接进 `tax_evidence.judge_validity` |
| **正文附件常是 PDF/DOC** | 规范性文件/司法解释多为 `P….pdf`/`.doc`，`fetch` 对非 `.html` 只回链接 | 要逐条原文得下载附件另行解析；`fetch` 回显会明确标 `type:pdf` |
| **业务规则页 502 抖动** | `rule/stock/trade/index.html` 直连偶发 HTTP 502，重试即通 | `_get_retry` 带退避重试；一次 502 不算通道失败 |
| **浏览器通道依赖本机浏览器** | 2026-09-29 当日仅探到 `edge` 可启动、playwright 不在 ⇒ `build --browser` 跳过该通道并记原因；**2026-11-26 本机 `importlib.util.find_spec('playwright')` 已能命中**，那句「playwright 未安装」在本机不再成立；**2026-11-30 起默认路已不走浏览器**（业务规则通道改 `/api/search/content` 直连枚举），这条限制只剩兜底路 | 分发到他机时业务规则通道不再取决于本机装没装浏览器；只有显式 `--browser` 才要求本机有 Edge/Chrome 与 playwright |
| **Git Bash 路径改写** | `fetch "/lawrules/…"` 里以 `/` 开头参数被 MSYS 改写成 `D:/Git/…` | 传完整 URL；脚本对 `http` 开头不拼接 |

## 与其他专业口径子技能的分工

三者并排在「专业口径缺口」那一层，取的东西不同：

- **szse-lawrules**：证券**交易所自律规则**与规章/规范性文件的**目录＋原文定位**（先建索引、本地查）。
- **maodocs**：会计/审计/内控/评估/证券监管**规范逐条原文全文**（静态站直连）。
- **chenyiwei-bbs**：陈版主**实务答疑**、处罚案例、准则衍生问答。

同一份证监会文件，MaoDocs `garr` 与深交所 `csrc_*` 都可能收到；**要目录与官网链接走
szse，要逐条原文走 MaoDocs**。三者都不进六源、不进母技能的依据定级，触发条件与在答案里的位置
都写在母技能 `SKILL.md` 层级下挖那一层的末尾与 `references/out_of_library_layers.md`。

**本技能不自行决定何时调它。**

## 2026-11-26 复测记录（一次性探针，判据全走 `szse.py` 自己的函数）

- 盘上 `szse_index.json`（built_at 2026-09-29 23:43:46）八键逐枚 45/84/79/71/38/269/16/122；
  七枚业务通道求和 **602**、加快照 **724**。上面表格与那句算式按这组数改口。
- 当日一发 `rules/law/index.html`：行内 20 条、首条与索引首条同一 URL
  （`2026-01-01 中华人民共和国网络安全法（2025年修正）`）⇒ 索引没漂。
- 当日一发 `rule/stock/trade/index.html`（直连 30674 字节）：这是本轮唯一落到代码的改动。
  改前 `_parse_rendered` 解出 2 条 `<%=replaceTitle(item.doctitle)%>`；改后 0 条。
  病因不是注释残留（注释那一枚 `_strip_comments` 挡得住），是 **EJS 模板分支里的占位锚**：
  浏览器起了但页面 JS 没跑完时 `_enumerate_browser` 拿到模板本身、items 非空 ⇒
  既不报错也不收尾，占位串会随翻页写进 `szse_index.json` 并随索引对外分发。
  整页存档 `.tmp-inspect/szse-stock-direct.html`，常驻用例照它做桩。
- 左侧导航 `index.html` 叶子仍 49 枚、`CATEGORIES` 覆盖 18 枚（表外 31）⇒ 见「收录来源」那行。

## 2026-11-26 浏览器通道那一层（首次逐通道量）

判据全走生产 `szse._parse_rendered` / `szse._enumerate_browser`，一次性脚本见
`.tmp-inspect\probe36a.py`–`probe36j.py`（各自 `-run.txt`）。

| 量到的事 | 读数 |
| --- | --- |
| 分页真相 | 通道页把页数渲染成 `当前第<span class="num-cur">1</span>页&nbsp;&nbsp;共<span class="num-all">1</span>页`：既没有连续的「共 1 页」文本（SSR 那枚 `共\s*(\d+)\s*页` 匹配不到），分页控件两枚 `<ul class="paginator-ul …">` 都 `style="display: none;"`；「下一页」三种点法都点不动（locator count=4 但不可见） |
| 第二屏地址 | `index_1.html` 静态直发 **404**；浏览器里打开是 **128738 字节、0 枚锚** 的错误页。所以照 SSR 写法猜 `index_N.html` 是白猜一发——后果良性（解出 0 条就 break，不写脏数据），但每通道多等一次请求 |
| 改后行为 | `_enumerate_browser` 先读 `class="num-all">` 里那个数（读不到再退回旧锚），站点自报 1 页就一屏收工；`szse.py` 里新增 `_PAGES_R` |
| 11 枚通道第一屏 | general 19（本目录段 13）、stock 13（5）、issue 10（10）、review 19（17）、supervise 20（14）、bond 20（17）、fund 5（4）、option 13（**1**）、reits 8（8）、member 18（17）、trade 10（9）——合计 **155 条** |
| 通道纯度 | **通道页混装别栏条目**：通道名只说明这一屏从哪个页面枚举来，不说明条目归属（stock 13 条里 8 条在 `rule/trade/current/`、`disclosure/notice/general/` 下；option 13 条里只有 1 条在 `rule/derivative/` 下）。按通道筛结果别当分类用 |
| 同页连读 | 同一 URL 连发两发，字节数与条数完全一致（无 A/B 抖动） |
| warm 与否 | `build()` 全程不调 `warm()`；实测不调 warm 直接 `read_html()` 照样过 WAF 并解出 13 条（167791 字节、11.9 秒）⇒ 少调一次 warm 不是缺陷 |
| 占位锚拦截 | 在渲染页上同样生效：剥注释后 15 枚标签，生产严格锚命中 13、未命中 2 枚都是 `<a class="ellipsis art-list-link" href="<%=item.docpuburl%>`（属性只有 class,href，title 还没渲染出来）；改成「整标签再逐属性」的宽松解法同样是 13 条 ⇒ 生产锚没漏真条目 |
| 盘上索引 | `szse_index.json` 只有 8 枚 static 键（求和 602）+ snapshot 122 ⇒ **当年那次 build 没带 `--browser`**，11 枚浏览器通道一枚都不在索引里；文档里「724 条」那句说的只是 static+snapshot |
| 没有的另一条路 | 想绕开渲染直接要分页 JSON：`api/report/ShowReport?CATALOGID=stock_trade&TMPL=list&PAGENO=2` 两候选都 **HTTP 500**；渲染页里 `curPage`/`pageSize`/`totalPage`/`catalogid` 各 0 处 ⇒ 没有可另走的列表接口 |

## 2026-11-30 列表接口那一层（推翻「浏览器通道」那节末尾的「没有的另一条路」）

探针 `.tmp-inspect\probe55szse1.py`–`probe55szse9.py`。入口不是猜的：用
`browser-automation` 的 `pw.mjs reverse --url=<stock 通道页> --settle=7000 --channel=msedge`
在这枚页面上抓到 38 枚脚本／52 枚请求，其中 **`POST http://www.szse.cn/api/search/content?random=…`**
就是那条 EJS 模板二次拉数据的真接口（历轮只试过 `api/report/ShowReport`，两候选 500
就判了「没有可另走的列表接口」——**那是把一处探测失败当成了接口面没有**）。

| 量到的事 | 读数 |
| --- | --- |
| 请求形状 | 表单体（jQuery 默认序列化）`keyword=&time=0&range=title&channelCode%5B%5D=<栏目码>&currentPage=1&pageSize=20&scope=0`；**JSON 体直接 400**（`{"code":"400","msg":"null","path":"/owssearch/content"}`，网关真址是 `/owssearch/content`） |
| 栏目码来源 | 通道页 HTML 里写死的 `currentMenuId:'szserulesStockTrade_news'`；`menuId`/`channelCode`/`search_path`/`CATALOG` 在那 30674 字节里各 **0 处**，所以必须一发 GET 页面把栏目码读出来（`_MENU_ID`） |
| `channelCode` 三种写法 | `channelCode[]=`（brackets）、`channelCode=`（plain）、外加 `index=lawrules` **三形同果**（都回 200／totalSize=13／同分布）；`scope=0` 加与不加**逐条 id 序列与浏览器实发完全一致** |
| 直连 == 渲染 | 13 条 id 序列 `620190,612564,603195,603194,598766,598777,598779,598778,598760,585796,585336,576495,502111` 与 Playwright 拦到的响应体**逐条对齐**（`browser_network_request` 的 request-body/response-body 两把） |
| keyword 吃法 | `keyword=程序化` 配 range=title / range=all / 带 scope 都是 **total=2**（`603195/603194`），**去掉栏目**才回 total=30；第四形原先回 0 是栏目+词的组合没吃到，不是接口坏 |
| 分页 | `currentPage=2&pageSize=5` 回的是第 6–10 条（`598777,598779,598778,598760,585796`）⇒ 分页真生效；`pageSize=100` 时 11 枚通道**没有一枚需要第二发**（最大 bond=30） |
| 11 枚通道逐通道 | general 20、stock 13、issue 10、review 19、supervise 20、bond 30、fund 5、option 13、reits 8、member 18、trade 10 ⇒ **合计 166 条**，页面 11 发 + 接口 11 发，全程 urllib、不起浏览器 |
| 与浏览器那轮的关系 | 2026-11-26 浏览器逐通道数出的 155 条**少 11 条**：接口按 `pageSize` 给全量，渲染页只渲染当时那一屏（bond 20→30、general 19→20、supervise 20→20…）。两轮的 stock/option 都是 13，且**混装别栏这件事两路同形**（option 13 条里 `general_news` 占 12 枚、真在衍生品栏的只有 1 枚） |
| 归属字段 | 接口条目带 `chnlcode` 与 `navigation`（如「本所业务规则-股票类-交易」）⇒ **通道纯度问题从此可判**，不再只能标"从哪个页面枚举来" |
| 日期形状 | `docpubtime` 是 **epoch 毫秒**，按 UTC+8 折算成 `YYYY-MM-DD`（`_CST_OFFSET`）；不取本机时区，否则换台机器同一份数据会折出前一天 |
| 生产落点 | `szse.py` 新增 `SEARCH_API`/`_MENU_ID`/`_CST_OFFSET`/`_post_json`/`_cst_date`/`_menu_id`/`_enumerate_api`；`build()` 里业务规则通道默认 render 标 `api`、`--browser` 才走渲染，接口异常时同一次 build 只降级一次并接上浏览器那条路 |
| 重跑索引 | `build --snapshot` 实测 **total 890**：static 602 + api 166 + snapshot 122（旧盘上只有 8 枚 static+snapshot 键，即 724） |

**上一节那句「没有可另走的列表接口」作废**——接口有、直连可走、且比渲染路更全。
保留仍成立的判断：`api/report/ShowReport?CATALOGID=…` 两候选确实 500（那是另一条死路），
以及通道页混装别栏（这一条现在能用 `navigation` 判了）。
