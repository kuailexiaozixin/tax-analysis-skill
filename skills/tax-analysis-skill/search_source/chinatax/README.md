# 国家税务总局站群（chinatax）

## 提供哪类依据

国家税务总局官方站群，是税收征管与政策执行的权威来源，可作为分析依据。含两个文档域、三个专题工具（国际条约／税务风险／税收优惠）、四个业务查询子域与「我要查」八项统一服务入口：

- 文档域 `www.chinatax.gov.cn`、`fgk.chinatax.gov.cn`：税务部门规章、税务规范性文件、财税文件、法律、行政法规、国务院文件等，按文件类别分栏收录。
- 国际条约专栏工具（`treaty.py`）：总局「税收条约」专栏三张表＋一览表（含签署／生效／执行三列日期）、国家专属页整套 PDF 文件包（协定正文、议定书、换函、谅解备忘录、MLI 整合文本）、政策法规库生效执行公告日期链抽取、专栏日期与公告交叉核验、官方入口与配套产品直链。不新增适配源，复用本源 CDP 底座与统一信封。
- 税务风险专题工具（`risk.py`）：按「看别人的风险 → 看跨境风险 → 看怎么防 → 查自己」分层，覆盖合规经营诚信纳税专题、税案通报、合规纳税小课堂、税路通跨境风险知识产品（国别指南第六章／海外税收案例库／全球税讯／跨境问答／国际运输指引）、政策指引与正面典型、电子税务局风险疑点入口与对外合作方查询；第三方专题显式标 T3 非官方依据。
- 税收优惠专题工具（`incentive.py`）：按「专题专栏 + 政策指引库 + 单项主题专题页 + 减免税代码目录 + 问答/电子书 + 2026 新法衔接」组织；代码目录直接复用 `preference.py` 实时取数，不重复实现；辅导材料与 2026 衔接线索均标注「不作为执法依据、须回官方原文核验」。
- 业务子域：12366 纳税咨询、发票查验、出口退税率查询、电子税务局公众查询。
- 「我要查」统一适配层（`wantcheck.py` + `wantcheck_spec.py` + `wantcheck_parse.py`）：规格表、纯解析与 HTTP 编排三层解耦；对应总局纳税服务页 `n810346/index.html` 的八项官方功能——政策法规库、发票查验、纳税信用 A 级纳税人名单、重大税收违法案件查询、涉税专业服务机构查询、出口退税率查询、企业所得税申报事项目录、减免税政策代码目录；按官方实际形态分实时 HTTP/JSON 接口、官方 PDF/xlsx 实时解析、省级入口清单与客观边界入口四类承接，不伪造数据、不臆造接口。

## 适用什么问题

| 问题 | 检索方法 |
|---|---|
| 找某类税收文件 | 按文件类别检索，可按税种、时效、效力等级、成文日期缩小范围 |
| 手上只有文号 | 按文号精确定位（如「国家税务总局公告2026年第24号」） |
| 读某份文件正文 | 打开文件详情页读取，含正文与表格 |
| 找文件的解读、指引、问答 | 查该文件的关联材料 |
| 枚举某栏目全部文件 | 按栏目清单翻页 |
| 出口退税率 | 按商品代码或名称查询征税税率与增值税退税率（HTTP JSON 实时取数，可跨页） |
| 某项优惠适用的减免性质代码 | 按减免税政策代码目录实时检索（可按代码、税种、关键词、时效筛选） |
| 企业所得税申报附报与优惠事项 | `wantcheck cit_filing` 实时解析官方 PDF 目录，按章节/表号/关键词筛选预缴与汇缴填报事项 |
| 涉税专业服务机构 / 失信主体 / 涉税服务人员 | `wantcheck tax_agent` 按四类公告页签实时查询机构名称、法定代表人、地址与信用等级 |
| 查 A 级纳税人或重大税收违法案件 | `wantcheck credit_a` / `wantcheck major_violation` 取总局公布栏的省级独立查询系统直链 |
| 查中国税收协定「详细内容」 | `treaty index` 取专栏三张表＋一览表（签署／生效／执行三列日期）；`treaty country <国家>` 取国家专属页整套 PDF 文件包 |
| 判断协定何时能用、是否为新版 | `treaty verify <国家>` 交叉核验专栏三列日期与政策法规库生效执行公告日期链；同名多行表示新旧版本 |
| 协定待遇／居民身份证明／相互协商程序／国别指南入口 | `treaty links` 取官方入口与配套产品直链及更新日期 |
| 看最新违法手法与红线 | `risk cases` 取税案通报与曝光案例；`risk compliance` 取合规专题与小课堂 |
| 出海前摸东道国风险 | `risk crossborder` 取海外税收案例库／全球税讯／跨境问答与国别指南第六章入口 |
| 查本企业风险疑点与对方资质 | `risk selfcheck` 给电子税务局风险疑点自查口径与合作方失信/欠税/A级查询入口 |
| 系统性梳理某类优惠 | `incentive guides` 取政策指引库清单；`incentive topics` 取绿色发展等专题页条目 |
| 申报时填减免代码、核口径 | `incentive codes`（复用实时代码目录）；`incentive qa` 取 12366/政策问答入口 |
| 追 2026 增值税法优惠衔接 | `incentive newlaw` 取公告 2026 年第 10 号入口与核对线索（须回 fgk 原文核验） |
| 政策口径咨询 | 提交 12366 咨询（结果非确定，引用前须人工核对） |

检索结果逐条附发文文号，便于按文号引用与定位；文号缺失时从文件标题与摘要中识别补充。

## 使用限制

- 12366 智能咨询为自动答复，内容不具确定性，仅作参考，正式引用须核实。
- 发票查验受业务频控约束（每份发票每天最多查验 5 次、当日票当日可查、可查最近 5 年），且图形验证码须人工识读后经 `--captcha` 传入；`qinvoice.py verify` 未传验证码时返回 `needs_human` 与验证码图片，不代识别、不绕过。
- 电子税务局公众查询需登录，未登录时仅能取到页面结构，无法查询业务数据。
- 纳税信用 A 级名单与重大税收违法案件查询在总局公布栏仅提供各省级税务局独立查询入口，总局不提供统一名单查询接口；本适配层如实解析省级入口清单，不代登录、不臆造名单。
- 涉税专业服务机构查询的公告栏四类页签与出口退税率查询均为官方公开 HTTP 接口；企业所得税申报事项目录与减免税政策代码目录为官方 PDF/xlsx 实时解析，内存处理、不落盘缓存。
- 文件正文须真实打开详情页获取；栏目标识为 32 位编码，短栏目编码查询无结果。
- 主检索通道不可用时，会改用栏目清单兜底：仅枚举已知栏目、按关键词标题匹配，覆盖有限，不等于全站检索；结果以兜底来源标注，引用时须知其范围受限。
- 减免税政策代码目录为实时取数：按减免性质代码、收入种类（税种）、关键词、条目时效筛选；多词关键词取 AND。代码引用前须与减免税备案口径核对，失效条目（`--status 失效`）不得作现行优惠依据。
- 税收条约工具严格遵守「签署 ≠ 生效 ≠ 执行」与「作准文本 ≠ 整合文本」：三列日期分别落 `date_signed`／`date_effective`／`date_applicable`，分列双方或分税种的完整原文保留在 `date_applicable_raw`；MLI 整合文本一律标 `authenticity=reference_only`（仅供参考、不具法律效力），正式结论须回到协定作准文本与生效执行公告核对。公告日期链由正文正则抽取，正文读不到时 `date_chain` 为空并须人工复核，不得按记忆补位。
- 税务风险与税收优惠专题工具：指引、专题、即问即答汇编、智能咨询与 2026 衔接线索均为辅导参考，**不作为税收执法依据**，最终以正式文件、法规原文与生效公告为准；查到优惠后须再核执行期限、享受条件、分别核算义务与放弃减免 36 个月锁定，失效代码不得作现行依据。第三方风险专题（税屋/中国税网/商业库）一律标 `T3`，不得作正式依据。电子税务局「我的待办→风险疑点→风险提醒信息」须由纳税人本人登录自查反馈，Agent 不代登录、不代改申报、不代上传佐证材料。

## 检索命令

```bash
python fetch.py --session tax search "增值税" [-n 10] [--page 0] [--pages 1] [--label 税务规范性文件] [--aging 全文有效] [--effect 税务部门规章] [--tax-type 增值税] [--date-from 2024-01-01] [--date-to 2024-12-31] [--in-title] [--sort date|date_asc|category|relevance] [--out result.json]
python fetch.py --session tax doc "国家税务总局公告2026年第24号"
python fetch.py --session tax list "<32位栏目标识>" [--page 1] [--size 100]
python fetch.py --session tax read "<文件详情页URL>" [--max-len 12000]
python fetch.py --session tax assoc "<文件ID>"
python fetch.py --session tax preference ["多词空格取AND"] [--code 减免性质代码] [--type 收入种类如增值税] [--status 有效|失效]
python fetch.py --session tax treaty index [--table multilateral|dta|hksar_mcsar|taiwan|exchange] [--country 国家]
python fetch.py --session tax treaty country "<国家/地区>" [--out result.json]
python fetch.py --session tax treaty announcements "<关键词或文号>" [--limit 5]
python fetch.py --session tax treaty verify "<国家/地区>" [--limit 3]
python fetch.py --session tax treaty links
python fetch.py --session tax risk portals [--layer case_watch|crossborder|prevention|self_check|third_party]
python fetch.py --session tax risk cases|compliance|crossborder|prevention [--limit 20]
python fetch.py --session tax risk selfcheck
python fetch.py --session tax incentive portals [--layer entry|topic|filing|qa|newlaw]
python fetch.py --session tax incentive guides|topics|newlaw [--keyword 词] [--limit 20]
python fetch.py --session tax incentive codes ["多词空格取AND"] [--code 代码] [--type 税种] [--status 有效|失效]
python fetch.py --session tax incentive qa

python qrefund.py query [--code 商品代码] [--name 商品名称] [--page 0] [--pages 1]
python q12366.py query --question "增值税"
python qinvoice.py open
python qinvoice.py verify --number 发票号码 --date YYYYMMDD --amount 不含税金额 [--code 发票代码] [--captcha 人工识读验证码]
python qetax.py open

python fetch.py wantcheck list|index
python fetch.py wantcheck policy|invoice
python fetch.py wantcheck credit_a|major_violation [--region 省份]
python fetch.py wantcheck tax_agent [--tab tsc5|supervised|dishonest|unregistered] [--keyword 词] [--org-type 01..06|99] [--region 省份|--region-code 地区代码] [--page 1]
python fetch.py wantcheck export_refund --code 商品代码|--name 商品名称 [--page 0] [--pages 1]
python fetch.py wantcheck cit_filing [--keyword 词] [--table-no 表号] [--section 章节]
python fetch.py wantcheck exemption_codes ["多词空格取AND"] [--code 代码] [--type 税种] [--status 有效|失效]
```

`wantcheck` 与 `qrefund.py query`、`fetch.py preference` 走纯 HTTP 取数，无需先开壳；仅 `open`、12366 咨询、发票查验表单交互等需要 CDP 壳。
