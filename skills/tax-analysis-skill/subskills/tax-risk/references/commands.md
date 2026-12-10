# 风险层命令、参数与失败表现

这一份是「风险自查与整改」这一域的下层手册：母技能 `SKILL.md` 的 ⑥ 只给四条模块线
与整体体检的入口，`subskills/tax-risk/SKILL.md` 的 `## 工作流` 给五步先后，**每一枚参数
到底收什么、写错会得到哪句话，都在这里**。搬去别处或改参数名时，改这一份。

六枚脚本都在 `subskills/tax-risk/scripts/`，一律按
`python subskills/tax-risk/scripts/<名>.py …` 发；四枚引擎也能被母技能的
`tax_server.py`／`tax_service.py` 直接 import，那时参数由调用方给，不经过命令行。

## 编排器

- `python subskills/tax-risk/scripts/checkup.py` — 整体体检编排器（只排序与报缺）

| 参数 | 收什么 | 什么时候用 |
| --- | --- | --- |
| `--schema` | 无值 | 打印材料清单的结构；不知道 manifest 怎么写时先跑这一枚 |
| `--manifest PATH` | JSON 文件路径 | 体检材料清单。缺哪类就不给哪个键——不影响其余块 |
| `--json` | 无值 | 出机器可读的计划；默认是人读的四块清单 |

清单六个键（多给键不算错，少给键就等于那一块没材料）：
`contracts`／`ledger_rows`／`ledger_params`／`inspection_domains`／`inspection_answers`／
`prior_diagnosis`。

退出码：`0` 正常出计划；`2` 清单读不到或不是 JSON 对象（用法行先打一行，再打
`[ERROR] 读不到清单文件：…`）。它**不读注册表、不含政策数值**，也不替任何一块
下结论——判风险的仍是那四枚引擎。

## 多合同受理

- `python subskills/tax-risk/scripts/tax_intake.py --blank` — 先出空白填表

| 参数 | 收什么 | 什么时候用 |
| --- | --- | --- |
| `--list` | 无值 | 列九维度、要素、五件套、抽取线索、落点与历史税种称谓 |
| `--blank` | 无值 | 出一份空白填表（JSON），照它往里填 |
| `--intake JSON` | 一份填好的受理表的路径 | 只看受理与九维度覆盖 |
| `--reconcile JSON` | 同上 | 受理之外再按判断单元比「条款写的」与「做过的」 |
| `--confirm E1` | 边代号，可重复 | 确认合同链上的这一条关系；不确认一律记待用户确认 |
| `--dimension C4` | 维度代号，可重复 | 只比这几维；代号从模板 `--list` 里取 |
| `--json` | 无值 | 输出 JSON |

失败面：一条合同都不给时抛 `tax_intake.NeedsContracts`（命令行侧是人读那两句长话术，
不是堆栈）。`--dimension` 给了模板里没有的代号报
「维度代号 C9 不在模板里：取 [...]，见 --list」。填表的槽名写错不报错但会静默变成
「未提供」，所以每条记录都要带 `文件／位置／摘录` 三格出处——缺了报
「原文出处要写成 {文件/位置/摘录} 三格」。
退出码：`0` 出结果；`1` 判出缺口（受理不全、条款与履行对不上）；`2` 用法或输入文件问题。

## 账套巡检

- `python subskills/tax-risk/scripts/tax_ledger.py --pending` — 先取「还缺哪些参数」

| 参数 | 收什么 | 什么时候用 |
| --- | --- | --- |
| `--list` | 无值 | 列规则、层、判据与待检回参数 |
| `--pending` | 无值 | 列还没检回的参数与检索词，交给检索那几步当取数清单 |
| `--ledger JSON` | `{"行": [...]}` 的账套文件 | 真正跑一遍账套；不给就抛 `NeedsLedger` |
| `--params JSON` | `{"参数名": {"值": …, "来源": "…"}}` | 回填参数；没回填的按 `Unresolved` 记缺口 |
| `--rule VAT03` | 规则代号，可重复 | 只跑这几条规则 |
| `--tolerance 0.01` | 浮点，`[0, 1)` | 「不等于」判据的相对容差；默认 `0`，差一点就算不一致 |
| `--json` | 无值 | 输出 JSON |

失败面（三枚专用异常，都带「缺哪一格」的话术）：`NeedsLedger`＝没给账套，这一层不拿
题面推断账上的数；`Unresolved`＝参数未回填或账套缺那一格；`NotInTable`＝查表的键在
账套里找不到对应行（会把「读到什么、表里有哪几档」一起打出来）。
容差越界报「容差要在 [0,1) 之间（相对差），读到 1.5」。
退出码：`0` 出结果；`2` 用法或输入问题（两处 `return 2`）。

## 发票清单巡检

- `python subskills/tax-risk/scripts/tax_invoice.py --pending` — 先取「还缺哪些口径」

| 参数 | 收什么 | 什么时候用 |
| --- | --- | --- |
| `--list` | 无值 | 列口径、参数与检索词 |
| `--pending` | 无值 | 列还没检回的口径与检索词，交给检索那几步当取数清单 |
| `--invoice XLSX` | 原始发票 Excel 文件 | 真正跑一遍统计；不给就打用法说明并返回 2 |
| `--sheet 表名` | 工作表名 | 多表时指定，默认第一张 |
| `--params JSON` | `{"参数名": {"值": …, "来源": "…"}}` | 回填口径参数；没回填的整块不统计并列缺口 |
| `--month YYYY-MM` | 月份 | 只统计该月，分析期外不计入 |
| `--json` | 无值 | 输出 JSON；默认人读形态 |

失败面：`NeedsInvoice` 式的用法行＝没给发票文件就不统计，这一层不拿题面推断票面数；
口径参数没回填或缺列都落成缺口（政策口径不清／缺材料），不写成「没有发生」。
它只读用户给的 xlsx（openpyxl），**不联网、不依赖平台**；只出统计事实与口径引用，
不判风险、不出税额。退出码：`0` 出结果；`2` 用法或输入问题。

## 稽查模拟

- `python subskills/tax-risk/scripts/tax_inspect.py --list` — 先看有哪些检查域

| 参数 | 收什么 | 什么时候用 |
| --- | --- | --- |
| `--list` | 无值 | 列域、要点、适用场景与风险指标 |
| `--domain D1` | 域代号，可重复 | 按域取；代号与 `--list` 一致 |
| `--point D1-1` | 要点代号，可重复 | 按要点取，粒度比域细 |
| `--scenario 场景` | 文本 | 在已选范围里再筛（取值见 `--list`） |
| `--signal 风险指标` | 文本 | 同上，按指标字样筛 |
| `--answers JSON` | `{要点代号: {材料/回答/数值/口径年度/口径依据}}` | 企业的回答；一致性核对就靠它 |
| `--tolerance 0.01` | 浮点，`[0, 1)` | 一致性核对的相对容差；默认 `0`，差异即报 |
| `--json` | 无值 | 输出 JSON |

失败面：域代号不在注册表报「没有这些域：D9，可选 [...]」；要点代号对不上报同形的
「没有这些要点」；场景／指标取值写错会把现有取值列出来。`--answers` 形状不对报
「`--answers` 要写成 {要点代号: {材料/回答/数值/口径年度/口径依据}}」。
整改动作里写了越红线的话（预测稽查结果）会被引擎直接拒——这是 ⑦ 的判据落在代码里。
退出码：`0` 出结果；`2` 用法或输入问题。

## 内控生成

- `python subskills/tax-risk/scripts/tax_control.py --list` — 先看九环节与活动代号

| 参数 | 收什么 | 什么时候用 |
| --- | --- | --- |
| `--list` | 无值 | 列环节、活动、诊断入口与九要素格名 |
| `--diagnosis JSON` | 稽查模拟 `--json` 的整个输出，或 `{"缺口": [...]}`／裸清单 | 按诊断缺口出制度与流程；整份灌进去最省事 |
| `--link H1` | 环节代号或环节名，可重复 | 只取这几个环节 |
| `--activity H1-1` | 活动代号，可重复 | 只取这几条活动 |
| `--assume 假设` | 文本，可重复 | 只要通用模板时显式给出的假设；不填又没诊断就拒生成 |
| `--json` | 无值 | 输出 JSON |

失败面：既没诊断也没假设时抛 `tax_control.NeedsDiagnosis`——**无诊断就没有处方**，这是
硬闸不是提示。诊断 JSON 认不出形态时报「诊断 JSON 认不出形态：给 `tax_inspect.py --json`
的整个输出、…」。缺口必须点到「对象」（哪一份材料、哪两处数），说不清就报。
退出码：`0` 出结果；`2` 用法或输入问题。

## 串联时的两条纪律

- **问询的输出原样喂给内控**：`--diagnosis` 收的就是稽查模拟那一份完整输出，引擎自己从
  「证据缺口」里提缺口，不用手工摘。摘的过程出错比整份灌进去更容易出错。
- **两枚引擎都是**（只读注册表），所以串跑一次不多花钱；但 `--tolerance` 与
  `--answers` 这类输入写错会安静地少判几条，跑完要看「未用的回答」那一栏是不是空的。

## 复测入口

```bat
python subskills/tax-risk/scripts/checkup.py --schema
python subskills/tax-risk/scripts/checkup.py --manifest nosuch.json     REM 应 rc=2 并打用法行
python subskills/tax-risk/scripts/tax_intake.py --list
python subskills/tax-risk/scripts/tax_ledger.py --pending
python subskills/tax-risk/scripts/tax_invoice.py --list
python subskills/tax-risk/scripts/tax_inspect.py --list
python subskills/tax-risk/scripts/tax_control.py --list
```

六条 `--list` 各应当场出表。参数名或话术改了，这一份与
`subskills/tax-risk/SKILL.md` 的 `## 工作流` 要一起改——`tests/check_doc_cli.py`
会拿文档里写出的每一枚参数去源码里核对，写错名字或写了源码没有的名字都会报红。

## 全参数核对行（38 枚都在这里）

上面的表格是给人查的，**这几行是给尺核对的**：参数表是反引号里的孤立片段，
命令级规则只认「脚本名与参数在同一行」的写法，单个参数的表格行它按设计不看。
所以把 38 枚参数全部落到下面六条命令行里——改参数名时，表里和这里要一起改，
漏改任何一处都会被 `tests/check_doc_cli.py` 报红。

```bat
python subskills/tax-risk/scripts/checkup.py --manifest m.json --json
python subskills/tax-risk/scripts/checkup.py --schema
python subskills/tax-risk/scripts/tax_intake.py --list
python subskills/tax-risk/scripts/tax_intake.py --blank
python subskills/tax-risk/scripts/tax_intake.py --reconcile intake.json --dimension C4 --json
python subskills/tax-risk/scripts/tax_intake.py --intake intake.json --confirm E1
python subskills/tax-risk/scripts/tax_ledger.py --list
python subskills/tax-risk/scripts/tax_ledger.py --pending
python subskills/tax-risk/scripts/tax_ledger.py --ledger book.json --params p.json --rule VAT03 --tolerance 0.01 --json
python subskills/tax-risk/scripts/tax_invoice.py --list
python subskills/tax-risk/scripts/tax_invoice.py --pending
python subskills/tax-risk/scripts/tax_invoice.py --invoice book.xlsx --sheet s1 --params p.json --month 2024-06 --json
python subskills/tax-risk/scripts/tax_inspect.py --list
python subskills/tax-risk/scripts/tax_inspect.py --domain D1 --point D1-1 --answers a.json --tolerance 0.01 --json
python subskills/tax-risk/scripts/tax_inspect.py --scenario 稽查 --signal 风险
python subskills/tax-risk/scripts/tax_control.py --list
python subskills/tax-risk/scripts/tax_control.py --diagnosis diag.json --link H1 --activity H1-1 --json
python subskills/tax-risk/scripts/tax_control.py --assume 通用模板
```

数一遍：`checkup` 3 枚、`tax_intake` 7 枚、`tax_ledger` 7 枚、`tax_invoice` 7 枚、
`tax_inspect` 8 枚、`tax_control` 6 枚，合计 38，与上面六张表一一对应。