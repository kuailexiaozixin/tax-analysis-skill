---
name: tax-risk
description: |
  税务风险自查与整改闭环的子技能：合同受理、账套巡检、发票清单巡检、稽查模拟问询、内控生成五块引擎，
  加一枚只做排序与出口的编排器。当需要**判企业自己的涉税风险**（"这套账有没有稽查点"
  "几份合同说的是同一件事吗""检查人员会怎么问、要哪份材料""缺口怎么变成制度条文"），
  或一次交来多类材料要一份能定位到每一条的体检报告时使用。触发词：税务风险、风险自查、
  体检、稽查模拟、问询、缺口、整改、内控、台账巡检、发票清单、合同对账、疑点。五块引擎按注册表与材料逐条判定，
  **不调用任何模型、不消耗任何额度**；政策数值与法定依据一律回母技能那条检索线取。
  **不要 undertrigger**——"看看有没有风险"这类问句只靠政策复述答不了，必须逐条命中才成立。
---

# 税务风险自查与整改闭环（tax-risk）

这一层管"企业自己有没有问题、问题怎么补"；母技能管"哪条政策怎么说、依据是什么"。
五块引擎都**不含政策数值**：判据要的参数没检回、或检回没给来源，整条不执行并写明缺什么，
而不是拿邻近档顶位、也不是判成"通过"。

- 引擎与编排器：`subskills/tax-risk/scripts/checkup.py`（编排）、
  `subskills/tax-risk/scripts/tax_intake.py`（多合同受理）、
  `subskills/tax-risk/scripts/tax_ledger.py`（账套巡检）、
  `subskills/tax-risk/scripts/tax_invoice.py`（发票清单巡检）、
  `subskills/tax-risk/scripts/tax_inspect.py`（稽查模拟）、
  `subskills/tax-risk/scripts/tax_control.py`（内控生成）。命令一律按
  `python subskills/tax-risk/scripts/<名>.py …` 发。
- 注册表：`subskills/tax-risk/data/contract_intake_template.json`（要素与线索）、
  `subskills/tax-risk/data/ledger_rules.json`（规则）、
  `subskills/tax-risk/data/invoice_rules.json`（发票统计口径）、
  `subskills/tax-risk/data/inspection_domains.json`（检查域与要点）、
  `subskills/tax-risk/data/control_activities.json`（控制环节）。
  五张表是判据的唯一来源，引擎只读表不写死；改判定改表，改表要跟着跑一遍本目录的尺。
- 出问题的词表：`subskills/tax-risk/references/tax_risk_framework.md`（指标名与检索提示，
  **只作检索提示用**，不含量值、不作法定依据）。

## 什么时候用 / 不用

**用**：题面问的是"我这边会不会出问题、缺什么、怎么补"——账套、合同、问询回答、整改制度
这四类交付物；或一次交来账套＋合同＋回答要多类材料，要的是一份能逐条定位的体检报告。

**不用**：要政策本身（哪份文件第几条怎么说、现行还是废止）——那是母技能六源检索那条线；
要算应纳税额——本子技能不出税额，判到"哪一条命中、缺口是什么、下一步做什么"为止。

## 什么时候下结论（研判纪律，主干）

**判完数据、指标比过之后，写结论之前先过一遍研判纪律**——这条线管"怎么定性、怎么交代、
措辞边界在哪"，与 `references/tax_risk_framework.md` 那条检索线（管"往哪查"）分工，不互相替代。
主干九条（细节、行业适配表、关联方六线索、敏感进项核对清单全在
`references/fiscal_reasoning_discipline.md`，那份是撰写结论时的必读约束，别在这抄第二份）：

1. 进项大于销项，先排查十种合理解释，**禁止直接判中高风险**；
2. 先判纳税人类型，**小规模禁止套抵扣口径**（禁分析可抵扣进项 / 留抵 / 抵扣链条）；
3. 进销错配要结合行业解释，**不机械判"不匹配=风险"**；
4. 疑似关联方一律转**"关联交易合规"口径**，不写"核实业务真实性"；
5. 风险分**数据异常 / 资料缺失 / 税务风险 / 处理优先级**四类，不混；
6. 只输出**风险 / 疑点 / 边界 / 复核建议**，不定性违法；
7. 数据不足明说**"无法判断"**并列出要补的字段；
8. 每个风险点带**合理解释 + 下一步动作**（查到什么、谁查、什么表、何时完成）；
9. 报告末尾给**"数据完整度与分析可信度"**声明。

这九条只约束**结论怎么写**，不引入任何政策数值；数值与法定依据仍一律回母技能检索线取。

## 与其他子技能的分工

`search_source/` 下那十二源回答"去哪取数"；`subskills/tax-preference/` 回答"名下有哪些优惠"；
`subskills/R&D-Expenses/` 回答研发口径怎么归集。本子技能回答的是"风险在哪一条、缺哪份材料"，
所以它**不自己联网**：需要法定依据时把条目交回母技能那条线，拿到后再落进结论。

## 工作流

顺序固定为**受理 → 账套巡检 → 发票巡检 → 问询 → 整改**，但**各块独立判、独立出**，没有哪一块是另一块的前置。

1. **先跑编排器定序与出口**。一次交来多类材料时，先用 `python subskills/tax-risk/scripts/checkup.py
   --schema` 看清单形状，再 `--manifest m.json` 交回一份计划：哪几块现在能跑、缺的材料各交给谁
   （`pending` 那一列）。计划本身不含任何判定，只排"能跑的按上面那个序跑"。
2. **多合同受理**：`python subskills/tax-risk/scripts/tax_intake.py --blank` 出九维度 × 要素 ×
   五件套那张表；抽取的每条都要带「文件／位置／摘录」三格出处。合同链只到候选，
   `--confirm <边代号>` 才转已确认；没有"整份失效"这种判定。一条合同都不给时引擎抛
   `tax_intake.NeedsContracts`，不要绕过去自己编。
3. **账套巡检**：先 `python subskills/tax-risk/scripts/tax_ledger.py --pending` 取参数工作清单
   交母技能那条检索线；参数没检回或没来源的整条记"待核"。判不动的三种成因各有各的动作，
   分别对应 `tax_ledger.Unresolved`／`tax_ledger.NotInTable`／`tax_ledger.NeedsLedger`，
   都不写成"通过"。
4. **发票清单巡检**：先 `python subskills/tax-risk/scripts/tax_invoice.py --pending` 取口径工作
   清单（哪列是金额、红冲算不算、集中度取几家都带检索词与 law_hint），再用
   `--invoice book.xlsx --params p.json` 把原始发票 Excel 聚成按月的进项/销项/票种/状态/客商
   统计。它**只读用户给的文件、不联网不依赖平台**，只出统计事实与口径引用，不判风险、不出税额；
   口径没回填或列找不到就整块留在缺口里，不写成"没有发生"。这份统计行可喂给账套巡检的
   VAT05–VAT09 进销项规则继续判。
5. **稽查模拟**：`python subskills/tax-risk/scripts/tax_inspect.py --list` 看检查域，再按域取
   问询单元；已有回答必须用 `--answers` 传进去。一致性只取「一致／矛盾／缺一边／未取数」
   四值——做成单边会被写成"一致"，脚本不会纠正。这一层**不预测稽查结果**。
6. **内控生成**：`python subskills/tax-risk/scripts/tax_control.py --diagnosis gaps.json` 收
   上一轮整个输出。一条缺口与假设都不给时拒生成（`tax_control.NeedsDiagnosis`）；只要通用
   模板要用 `--assume` 写明假设。九格含保存期限，缺任一格或破了覆盖底线，`tax_control.validate`
   载入时就报错。

五块跑完的落点是母技能「风险自检专用输出」那节的五个条件块，**不新增输出形态**；
条目各判各的，**不折合成一个总分或单一风险等级**——要的是每一条的成因与动作。
主依据不足的条目不进任何汇总，按母技能"依据不足时"那一格出口处理。

**每枚参数收什么、写错会得到哪句话、退出码是哪一档，在
`references/commands.md`**（六枚脚本 38 枚参数全表＋失败话术＋两条串联纪律）；
上面五枚命令只是入口，别再在这份 SKILL 里抄参数表——抄第二份必然漂移，
而 `tests/check_doc_cli.py` 只核对写进命令行的那些，抄在散文里的参数没人核对。

## 边界（与母技能一致）

- 不猜前提、不补事实、不写"应该没问题"；缺材料就写缺什么、交给谁。
- 政策数值与法定依据一律实时检索带回，本目录六枚脚本里**一个数值都没有**。
- 每块输出带实时时间戳、观察时点与免责声明；稽查模拟不预测结果，内控生成不改已发生的账。

细节（各格取什么值、缺格怎么写、状态值域）在 `references/output_templates.md`；
本目录的复测口径与已知缺口在 `NOTE.md`。
