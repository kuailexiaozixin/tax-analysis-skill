# references/ 目录索引（README.md）

这份目录把主技能 `SKILL.md` 里的主线判据下沉成的**参考文档**，按角色分五组。
改任一文件的小节标题或枚举取值，必须同步 `tests/test_doc_contract.py` 与
`tests/test_doc_pointers.py` 两处尺（它们核对锚点、前向指针与⑥形态清单），
改完跑一遍全量门禁。

## 判据与词表（判型、定级、分类，都带实测依据）

- [`classification.md`](classification.md) — 判型的可验算指标与实测依据（题型判据落在哪）
- [`evidence_grading.md`](evidence_grading.md) — 依据定级：层级、时效、角色与提醒
- [`tax_categories.md`](tax_categories.md) — 税种与专题映射（历史称谓→现行衔接）
- [`out_of_library_layers.md`](out_of_library_layers.md) — 不在 L1–L4 位阶之内的四层

## 输出形态契约

- [`output_templates.md`](output_templates.md) — 九式输出模板总表（⑥ 成稿按这九格落）

## 检索与源（策略、诊断、缺陷、命令行）

- [`search_strategies.md`](search_strategies.md) — 按题型给的检索策略
- [`commands.md`](commands.md) — 各源命令、参数与失败表现（参数唯一手册）
- [`search_channels_diagnosis_2026-11-27.md`](search_channels_diagnosis_2026-11-27.md) — 搜狗/元宝/微信检索通道诊断（带日期的历史台账）
- [`source_defects.md`](source_defects.md) — 源缺陷：已由代码保证的，与仍是边界的

## 适配器与界面契约

- [`mcp_contract.md`](mcp_contract.md) — MCP 端契约（工具/资源/prompt 目录）
- [`web_interface.md`](web_interface.md) — 网页可视化界面契约
- [`compatibility.md`](compatibility.md) — 服务载体判据（CLI/API/MCP 共用的载体一致性）

## 评测

- [`evaluation.md`](evaluation.md) — 质量评测：方法与判据

> 子技能各带一份自己的 `references/`（如 `subskills/tax-risk/references/`），
> 与本目录同口径但自成一套，互不指认；本索引只覆盖母技能这一份。
