---
name: tax-risk
description: |
  税务风险自查与整改闭环的子技能：合同受理、账套巡检、稽查模拟问询、内控生成四块引擎，
  加一枚只做排序与出口的编排器。当需要**判企业自己的涉税风险**（"这套账有没有稽查点"
  "几份合同说的是同一件事吗""检查人员会怎么问、要哪份材料""缺口怎么变成制度条文"），
  或一次交来多类材料要一份能定位到每一条的体检报告时使用。触发词：税务风险、风险自查、
  体检、稽查模拟、问询、缺口、整改、内控、台账巡检、合同对账、疑点。四块引擎全程离线，
  **不调用任何模型、不消耗任何额度、不联网**；政策数值与法定依据一律回母技能那条检索线取。
  **不要 undertrigger**——"看看有没有风险"这类问句只靠政策复述答不了，必须逐条命中才成立。
---

# 税务风险自查与整改闭环（tax-risk）

这一层管"企业自己有没有问题、问题怎么补"；母技能管"哪条政策怎么说、依据是什么"。
四块引擎都**不含政策数值**：判据要的参数没检回、或检回没给来源，整条不执行并写明缺什么，
而不是拿邻近档顶位、也不是判成"通过"。

- 引擎与编排器：`subskills/tax-risk/scripts/checkup.py`（编排）、
  `subskills/tax-risk/scripts/tax_intake.py`（多合同受理）、
  `subskills/tax-risk/scripts/tax_ledger.py`（账套巡检）、
  `subskills/tax-risk/scripts/tax_inspect.py`（稽查模拟）、
  `subskills/tax-risk/scripts/tax_control.py`（内控生成）。命令一律按
  `python subskills/tax-risk/scripts/<名>.py …` 发。
- 注册表：`subskills/tax-risk/data/contract_intake_template.json`（要素与线索）、
  `subskills/tax-risk/data/ledger_rules.json`（规则）、
  `subskills/tax-risk/data/inspection_domains.json`（检查域与要点）、
  `subskills/tax-risk/data/control_activities.json`（控制环节）。
  四张表是判据的唯一来源，引擎只读表不写死；改判定改表，改表要跟着跑一遍本目录的尺。
- 出问题的词表：`subskills/tax-risk/references/tax_risk_framework.md`（指标名与检索提示，
  **只作检索提示用**，不含量值、不作法定依据）。

## 什么时候用 / 不用

**用**：题面问的是"我这边会不会出问题、缺什么、怎么补"——账套、合同、问询回答、整改制度
这四类交付物；或一次交来账套＋合同＋回答要多类材料，要的是一份能逐条定位的体检报告。

**不用**：要政策本身（哪份文件第几条怎么说、现行还是废止）——那是母技能六源检索那条线；
要算应纳税额——本子技能不出税额，判到"哪一条命中、缺口是什么、下一步做什么"为止。

## 与其他子技能的分工

`search_source/` 下那十二源回答"去哪取数"；`subskills/tax-preference/` 回答"名下有哪些优惠"；
`subskills/R&D-Expenses/` 回答研发口径怎么归集。本子技能回答的是"风险在哪一条、缺哪份材料"，
所以它**不自己联网**：需要法定依据时把条目交回母技能那条线，拿到后再落进结论。

## 工作流

顺序固定为**受理 → 巡检 → 问询 → 整改**，但**各块独立判、独立出**，没有哪一块是另一块的前置。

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
4. **稽查模拟**：`python subskills/tax-risk/scripts/tax_inspect.py --list` 看检查域，再按域取
   问询单元；已有回答必须用 `--answers` 传进去。一致性只取「一致／矛盾／缺一边／未取数」
   四值——做成单边会被写成"一致"，脚本不会纠正。这一层**不预测稽查结果**。
5. **内控生成**：`python subskills/tax-risk/scripts/tax_control.py --diagnosis gaps.json` 收
   上一轮整个输出。一条缺口与假设都不给时拒生成（`tax_control.NeedsDiagnosis`）；只要通用
   模板要用 `--assume` 写明假设。九格含保存期限，缺任一格或破了覆盖底线，`tax_control.validate`
   载入时就报错。

四块跑完的落点是母技能「风险自检专用输出」那节的四个条件块，**不新增输出形态**；
条目各判各的，**不折合成一个总分或单一风险等级**——要的是每一条的成因与动作。
主依据不足的条目不进任何汇总，按母技能"依据不足时"那一格出口处理。

**每枚参数收什么、写错会得到哪句话、退出码是哪一档，在
`references/commands.md`**（五枚脚本 31 枚参数全表＋失败话术＋两条串联纪律）；
上面四枚命令只是入口，别再在这份 SKILL 里抄参数表——抄第二份必然漂移，
而 `tests/check_doc_cli.py` 只核对写进命令行的那些，抄在散文里的参数没人核对。

## 边界（与母技能一致）

- 不猜前提、不补事实、不写"应该没问题"；缺材料就写缺什么、交给谁。
- 政策数值与法定依据一律实时检索带回，本目录五枚脚本里**一个数值都没有**。
- 每块输出带实时时间戳、观察时点与免责声明；稽查模拟不预测结果，内控生成不改已发生的账。

细节（各格取什么值、缺格怎么写、状态值域）在 `references/output_templates.md`；
本目录的复测口径与已知缺口在 `NOTE.md`。
