# maodocs 子技能：来源、实测取证与硬约束

本目录收录的是**本项目自行编写**的子技能（与上游字节一致的 chenyiwei-bbs 不同，
docs.maoyanqing.com 只是一个内容站，官方没有提供技能件——这句 2026-11-30 复测过：
9 枚技能件候选路径（`/SKILL.md`、`/skill.md`、`/skills/SKILL.md`、`/llms.txt`、
`/llms-full.txt`、`/agents.md`、`/AGENTS.md`、`/.well-known/skill.md`、`/ai-plugin.json`）
全 404 回同一份 4,096 字节 VuePress 404 页，sitemap 1,242 枚 loc 里带
skill/llms/agents/readme/manifest 字样的 0 枚，所以取法由本项目按站内实测写）。

用来把母技能的「专业口径缺口」那一层（`references/out_of_library_layers.md`，在 L1–L4 之外）
从"只有会计准则"扩到**会计 / 审计 / 内控 /
评估 / 证券监管**五域的规范原文。五个税收数据源都不收这一层。

## 收录来源

| 项 | 值 |
|---|---|
| 站点 | `https://docs.maoyanqing.com`（VuePress 静态站，Tencent EdgeOne 托管） |
| robots.txt | `User-agent:* / Disallow:`（全放行），并声明 `Sitemap: /sitemap.xml`（2026-11-26 复点：200、73 字节、纯 LF，逐行 `User-agent:*`／`Disallow:`／空行／`Sitemap:`） |
| sitemap.xml | 1,242 页（2026-11-26 复点 loc 数；旧记 1,249 是 2026-09-29 那天的数），逐页带 `lastmod`、`changefreq=daily`（1242 枚全 daily）；整站 Last-Modified 现为 2026-11-24（旧记 2026-09-28）⇒ 站点在维护这一条成立，日期要跟着换 |
| 五大域页数 | 2026-11-26 复点：accounting 607 / auditing 342 / control 112 / appraisal 90 / securities 90（合计 1241，与 loc 1242 差 1 枚是非五域路径）；旧记 612/342/112/92/90 是 2026-09-29 的数 |
| 本目录文件 | `SKILL.md`（技能说明）、`maodocs.py`（纯标准库取文脚本） |
| `maodocs.py` SHA-256 | `8db4277dbeb70d46be9e18db96c8bd9a9694794c323e855daf477a2acd955e81`（2026-11-30 现算；上一枚 `b8e54c49…` 是 2026-11-26 那份，本轮只改了 `search` 的 total 语义注释与去重说明，取数行为没动）|
| 依赖 | 仅 Python 标准库 + HTTPS 出站；**不调用任何模型，不消费任何模型额度** |
| 抓取时间 | 2026-09-29；2026-11-26 站点面复量一轮（`.tmp-inspect/probe35a-run.txt`、`probe35d-run.txt`、`probe35e-run.txt`）|

## 与税屋取法的区别（为什么这里没有过 WAF 那一段）

税屋（`search_source/shui5/tax_shui5.py`）前置阿里云 WAF，正文要点真浏览器实跑 JS 才放行。
MaoDocs **无前置防护**（指没有 WAF 挑战页：直连 curl/urllib 即返 200 带全文，两个
准则页 `/auditing/csa/1101.html`、`/accounting/ent/cas/` 的 WAF 挑战位恒为 `False`）。
但**连读过量会掐 TLS**，这是 2026-11-30 才量到的一档：4 秒×14 发里 1 枚被
`ssl.SSLEOFError(8, 'UNEXPECTED_EOF_WHILE_READING')` 掐掉（HTTP 层无状态码可拿），
紧接 6 发全成、再发 1 枚又被掐，隔 26 秒恢复；且被掐按 **host** 计不按路径计——
同一刻 robots.txt 与首页仍 200。批量取文要按 26 秒间隔单发，别按 4 秒连打。所以本脚本没有 `BrowserSession`、没有 `acw_sc__v2`、没有 Jina
兜底——那三段对本站是多余的。脚本仍保留一处 WAF 检测，是为将来站方若上防护时能在
正文缺失时说清"是被拦不是空页"，而不是静默返回空。

## 实测校正（以本机当日返回值为准）

| 现象 | 实测证据 | 对主线的影响 |
|---|---|---|
| **文号不证明版次** | `cas/02.html` 标题带"（财会〔2014〕14号）"、正文是 2014 修订后措辞；同分类 `cas/01.html` 仍带"（财会〔2006〕3号）" | 引用只写规范名＋条款号；与 chenyiwei-bbs 的 `docNo` 陷阱同源，见该目录 NOTE.md |
| **"时效性：现行有效"是站方录入** | 详情页发文信息块带"时效性：现行有效"文字，非接口状态位、无修订链 | 不接进 `tax_evidence.judge_validity`；别据此写"经判定现行有效" |
| **索引页混挂全局导航** | 分类索引页 HTML 同时含站点全局导航与本类子条目（2026-11-26 复点 `/accounting/ent/cas/`：`<a>….html` 93 枚，本类前缀内 88、前缀外 5；
2026-11-30 再量同页：仍是 93/88/5，但 **88 是去重前原始计数——每枚条目恰好挂两遍**
（目录一处、正文列表一处），去重后 44 枚、空标题 0 枚 ⇒ `search` 的 total=44 不是丢条目，
是全量；`search("cas",kw)` 匹配不到时先怀疑 size，再怀疑站内没有） | 脚本 `search` 只认 `/{分类前缀}/` 下的链接；反事实实测（同一天）：不滤前缀时含「法」的会带回 4 条导航——会计法/注册会计师法/证券法/资产评估法，含「制度」带回 1 条（企业会计制度），含「准则」44 条全在本类内；生产 `search("cas","法")` total=0 ⇒ 过滤真的在挡东西 |
| **一个准则可能是一整篇、不按主题分页** | `cass`（小企业会计准则）本类只有 2 页：正文 + 附录（会计科目/账务处理/报表）；搜"存货"返回 0 是**确实没有单独存货篇**，不是失败 | 空结果先按分类粒度判断，别当取数失败；要按主题找应先确认该系列是否分篇 |
| **`garr` 是跨专题大类** | `securities/garr/` 下按 accounting/auditing/appraisal/issuing/listing/overseas… 分子目录，原生 38 篇；搜"减持"返回 0 因该站此分类无此标题篇 | 命中不稳时先 `search garr ""` 列全类再定位；不要退回 搜狗 broad-web |
| **Git Bash 路径改写** | `fetch "/accounting/ent/cas/02.html"` 里以 `/` 开头的参数被 MSYS 改写成 `D:/Git/accounting/...` → 404 | 相对路径要配 `MSYS_NO_PATHCONV=1`，或直接传完整 URL（脚本对 `http` 开头不做拼接） |

## 与 chenyiwei-bbs 的分工

两个子技能并排，同属「专业口径缺口」那一层，取的东西不同：

- **maodocs**：某一规范**逐条原文全文**（准则/指引第 XX 号第 X 条怎么写的）。静态站，
  确定性强（按分类索引页标题匹配），无实务解读。
- **chenyiwei-bbs**：陈版主**实务答疑**、准则被引用的问答、监管处罚案例；准则原文
  只是它的附带能力（`/api/public/ref/{slug}`），且 `slug` 需从检索里取、不能拼。

同一篇企业会计准则，两边都能给条文。**取"原文逐条"优先走 maodocs**（静态、可复现、
不依赖第三方 API 额度）；取"实务上怎么判 / 谁被罚过 / 这条准则衍生哪些问答"走
chenyiwei-bbs。两者都不进六源、不进母技能的依据定级，触发条件与在答案里的位置都写在母技能
`SKILL.md` 层级下挖那一层的末尾与 `references/out_of_library_layers.md`。

**本技能不自行决定何时调它。**

### 关于 `maodocs.py` 那枚哈希为什么一直对不上

- 声明的 `0de9f8a6…` 是 `9ab4604`（2026-09-29 接入 MaoDocs）那份 8177 字节的 blob，当时写进 NOTE 就对。
- `4ecd192`（2026-10-04 技能文档去历史化）把 `maodocs.py:166` 那句 WAF 错误文案从
  「该站此前无前置防护」改成「这一向不设前置防护，取到这一页说明是被拦而非空页」，
  文件变 8222 字节 ⇒ 哈希换值，但 NOTE 那一行没人跟着换，从此长期对不上。
- 行为没变（改的是给用户看的一句措辞），所以这一处不是取数缺陷，是**声明过期**。
  现在这行按盘上现算值写，后续脚本再改动时同样要换这一枚——`tests/` 里已有一条用例
  把「NOTE 声明的 `*.py` SHA-256 必须等于盘上现算」钉住，对不上会直接报红。
