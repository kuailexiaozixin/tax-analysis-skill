# MCP 端契约

> 本文件是内嵌 MCP 服务 `scripts/taxmcp/server.py` 的目录与判据。它不另立一套规则：
> 二十枚工具全部转调 `scripts/service/tax_service.py` 的服务层，与命令行、Web、API 三端
> 同一份取值、同一份错误码。改服务层就是改这里，改这里不必动服务层。

## 目录

- [怎么起](#怎么起)
- [二十枚工具](#二十枚工具)
- [本地工具与联网工具的分界](#本地工具与联网工具的分界)
- [资源与 prompt](#资源与-prompt)
- [错误语义](#错误语义)
- [客户端接入](#客户端接入)
- [自检命令](#自检命令)
- [与另外三端的关系](#与另外三端的关系)

## 怎么起

```bash
python scripts/taxmcp/server.py
```

默认走 stdio：进程的标准输入输出就是协议通道，日志一律打在 stderr。三个环境变量
决定形态——`TAX_MCP_TRANSPORT`（只认 `stdio`／`http`／`streamable-http`，别的取值
当场退出）、`TAX_MCP_HOST`（默认 `127.0.0.1`）、`TAX_MCP_PORT`（默认 `8765`；
HTTP 形态的 endpoint 是 `http://127.0.0.1:8765/mcp`，路径以 `/mcp` 结尾）。

这一端**不吃命令行参数**：给它传 `--help` 不会打印用法，它会照常起服务然后因为
stdin 被关闭而退出。开关全在环境变量里，这是 stdio 服务的通行做法，不是漏了。

## 二十枚工具

「联网」那一列是真值：打的是外部站点，需要能访问外部网络。其余十一枚只读仓库内的
注册表与模板，不发请求。

| 工具 | 主线 | 联网 | 必填参数 |
|-----|-----|-----|---------|
| `engine_health` | 引擎自检 | 否 | 无 |
| `classify_tax_question` | ① 判型 | 否 | `question` |
| `check_evidence_coverage` | ② 覆盖率 | 否 | `qtype` |
| `plan_tax_analysis` | ③ 检索计划 | 否 | `question` |
| `search_tax_policies` | ④ NPC 法规库 | 是 | `query` |
| `search_gov_policies` | ④ 总局/法规库 | 是 | `query` |
| `read_law` | ⑧ 读原文 | 是 | `bbbs_id` |
| `find_official_interpretations` | ⑧ 官方解读 | 是 | `title` |
| `find_related_web_pages` | ⑧ 相关网页 | 是 | `bbbs_id` |
| `gather_tax_evidence` | ⑤ 取证 | 是 | `question` |
| `analyze_tax_question` | ⑤ 分层底稿 | 是 | `question` |
| `expand_calculation` | 算式展开 | 否 | `skeleton`、`params` |
| `find_tax_cases` | 类案台账 | 是 | `topic` |
| `read_tax_paper` | 数字报送 | 是 | `date` 或 `keyword` |
| `audit_ledger` | 账套巡检 | 否 | `ledger` |
| `simulate_inspection` | 稽查模拟 | 否 | 无（`answers` 可空） |
| `blank_intake_form` | 多合同受理表 | 否 | 无 |
| `intake_contracts` | 合同抽取核对 | 否 | `document` |
| `reconcile_contracts` | 合同链对账 | 否 | `document` |
| `generate_controls` | 内控生成 | 否 | `diagnosis` |

二十枚全部标了 `read_only_hint=True`：这一端只读不写，不会改任何外部系统。
`open_world_hint` 只在联网那九枚上为真。工具按任务切，不按引擎脚本切——一枚调用
就把「检索 + 读原文 + 定级」这条链上该做的判据一起走完，参数缺了直接报码而不是
静默降级。

## 本地工具与联网工具的分界

分界的判据是**发请求之前**就拦住，不是请求失败之后补一句说明。多源聚合那一类的
页码限制、`body` 只在某一路有效这类取值约束，都在服务层抛 `ServiceError`，工具层
原样转达。所以：

- 其余十一枚工具只依赖本地代码与打桩数据，照常工作，`engine_health` 与 `expand_calculation` 可用来确认
  「引擎活着、只是没网」。
- 联网九枚失败会在错误文本里带上原因，不是空列表。拿到空列表要分清是「该源确实
  没有命中」还是「取数失败」，前者可信、后者不可信。
- 别拿这一端做压力测试：NPC 那一路有跨进程串行闸，`search_tax_policies` 排队是
  设计行为。

## 资源与 prompt

资源四枚，都是只读的静态文本，用来替代把大段内容塞进工具参数：

| URI | 内容 |
|-----|-----|
| `tax://tax-types` | 税种与专题词表（现 33 条），含别名与所属上位法 |
| `tax://calc-skeletons` | 算式骨架（现 6 条）与参数表 |
| `tax://output-templates` | 输出模板索引（现 11 个 key） |
| `tax://templates/{key}` | 单个模板正文；key 不存在报 `unknown_template` |

prompt 十一枚，与 `references/output_templates.md` 的小节一一对应：
`analysis_six_sections`、`calculation_writeup`、`entitlement_matrix`、
`risk_self_check`、`inspection_interview`、`intake_review`、`option_comparison`、
`fill_in_the_blank`、`rule_statement`、`insufficient_evidence`、`ledger_review`。
每一枚都带「不得补写未检索到的规定」这句约束——成稿模板不是装饰，它规定了哪些
格子必须留痕。

## 错误语义

工具与资源里的异常统一从服务层的 `ServiceError` 转来，文本形如：

```
[unknown_skeleton] 没有这个骨架：不存在；details={"allowed":["从价计征",…]}
```

三段含义固定：方括号里是机器读的 code，其后是人读的一句话，`details=` 是可选的
JSON（列出可选取值、缺的参数这类结构化补充）。客户端要判断下一步就读 code，不要
去匹配中文。已见 code 举例：`unknown_question_type`、`unknown_skeleton`、
`unknown_template`、`invalid_parameter`、`page_not_supported`、`not_found`、
`internal_error`。

## 客户端接入

任何 stdio 型 MCP 客户端都能直接挂：命令填本机 Python 解释器，参数填上面那条
`python scripts/taxmcp/server.py`，工作目录建议设成本仓库根（服务层会自己找
`references/output_templates.md`，但客户端日志里相对路径更好读）。HTTP 形态则把
endpoint 填 `http://127.0.0.1:8765/mcp`，先自己把服务起起来——这一端不会替你
拉起后台进程。

## 自检命令

装 fastmcp 的机器上可以直接用它的命令行客户端点验：

```bash
fastmcp list scripts/taxmcp/server.py --resources --prompts
fastmcp call scripts/taxmcp/server.py engine_health
fastmcp call scripts/taxmcp/server.py classify_tax_question question="研发费用加计扣除比例是多少"
```

不装也有等价路径：`tests/test_mcp_embedded.py` 走内存通道（`FastMCPTransport`），
不起端口、不打网络，26 枚判据把「目录齐全 / 错误码形 / 联网边界在发请求前 /
参数逐枚转达」钉住。它是本地门禁的一员，改工具签名会先在那儿报红。

## 与另外三端的关系

四端共用 `scripts/service/tax_service.py` 这一份服务层，端与端之间只差呈现与调用方式：

- 命令行：`scripts/taxcli/app.py`，26 枚子命令，退出码 0/2/3/1。
- Web：`scripts/taxweb/app.py` 出页面，桌面壳 `scripts/taxweb/shell.py`。
- API：同一台服务的 26 条 `/api/*` 路由。
- MCP：本文件这一端，21 工具 / 3 资源 / 1 模板资源 / 11 prompt。

所以同一个错误码在四端含义一致，同一道取值闸门也只有一处实现。要给某枚判据补
测试，先想清楚它是服务层的判据还是这一端的转达——服务层的判据在服务层用例里加，
这一端只管确认 code 原样到了调用方。
