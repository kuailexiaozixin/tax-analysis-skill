# scripts/ 的层与模块（ARCHITECTURE.md）

`scripts/` 里 22 枚模块**平铺在一个目录**，靠 `tax_srcpath.py` 把各目录挂进 `sys.path`、
用**扁平 import**（`import tax_http`）解析——这是全仓的既定设计，四个入口（服务端／命令行／
MCP／桌面壳）与一百多处打桩面都踩在这套口径上，**不改成目录式 import**。

本文件把"谁踩在谁上面"这条隐式边界写出来，给读者一张地图；结构不变量本身
由 `tests/test_arch_layers.py` 守（顶层 import 无环、地基层不 import 其他引擎模块、
分层表覆盖盘上全部模块），这张表漏登一枚模块或地基倒挂，门禁就红。

## 四个层（层序由真实顶层依赖拓扑推出，非按角色猜）

层号 = 该模块顶层依赖的最长链长度：叶子为 0，每枚模块的层 = max(其同目录依赖的层)+1。
`tests/test_arch_layers.py` 钉死三条：顶层 import 无环、每条顶层边都从高层指向低层
（无倒挂、无同层横插）、叶子层不 import 任何引擎模块。层表与该尺同源，改一处必改另一处。

```
3  契约层        tax_service
2  文档/服务装载  tax_doc  tax_server
1  组合层        tax_coverage tax_detail tax_related tax_gov_list tax_sync
                 tax_cases tax_paper tax_aggregator tax_answer
0  叶子（地基＋纯判据/词表）  tax_srcpath tax_http tax_cache tax_browser tax_llm
                 tax_terms tax_calc tax_analyze tax_evidence tax_cited tax_formatter
```

方向只有一个：**上层 import 下层**（下标大的 import 下标小的），同层之间无横边。
叶子层（0）一个引擎模块都不 import——地基层（srcpath/http/cache/browser/llm）一旦被上层
反向依赖，「改地基要连带验整条主线」就成真了；`test_foundation_imports_no_other_engine_module` 钉死。

## 各层职责与依赖规则

- **0 叶子（地基＋纯判据/词表）**：`tax_srcpath`（引导，把 `scripts/`、`search_source/*`、
  `subskills/*/scripts` 挂进 `sys.path`）；`tax_http`（全仓唯一对外 HTTP 出口，带退避＋串行闸）；
  `tax_cache`（落盘缓存）；`tax_browser`（无头取数）；`tax_llm`（付费模型闸门，只在 `tax_server`
  那条路被调）；`tax_terms`（词表）、`tax_calc`（算式骨架）、`tax_analyze`（判型＋缺口＋探针）、
  `tax_evidence`（依据定级）、`tax_cited`（文号核对）、`tax_formatter`（检索路渲染旁路，主线不走它）。
  **这一层不 import 任何引擎模块**——地基层一旦被上层反向依赖，「改地基要连带验整条主线」就成真了；
  `test_foundation_imports_no_other_engine_module` 钉死。
- **1 组合层**：`tax_coverage`（覆盖率判分，踩 tax_analyze/tax_calc/tax_evidence）、`tax_detail`
  （正文/详情）、`tax_related`（关联网页）、`tax_gov_list`（清单同步）、`tax_sync`（版本 diff）、
  `tax_cases`（类案）、`tax_paper`（数字报）、`tax_aggregator`（六源聚合）、`tax_answer`（⑥ 主线：
  计划→取数→分层定级→成稿骨架）。都只踩 0 层。
- **2 文档/服务装载**：`tax_doc`（全文下载/官方解读，踩 tax_detail）、`tax_server`（Flask 路由，
  踩 1 层各源）。踩 0/1 层。
- **3 契约层**：`tax_service`（参数边界校验＋`ServiceError` 收口＋形状收口，CLI/MCP/Flask 共用
  这一份）。最外层，踩全部下层。

## 已知且允许的"跨引用"（惰性 import，非顶层环）

`tax_sync` ↔ `tax_gov_list` 互相用到对方，但都在**函数内/`try:` 块里** import
（`tax_sync.py:403`、`tax_gov_list.py:313,323,436`），不是模块顶层。这种**惰性**跨引用
Python 能容忍（两枚都载完后再触发），**不是** `test_arch_layers` 判的"顶层环"。
若哪天有人把它挪到顶层，`test_no_top_level_import_cycle` 会立刻报红。

## 依赖全景（顶层 import，实测 2026-12-03）

```
tax_http      被 26 处 import（全仓 HTTP 出口，最底层的地基）
tax_srcpath   被 31 处 import（引导层，谁先谁挂路径）
tax_answer    -> tax_analyze, tax_cited, tax_evidence, tax_http, tax_srcpath, tax_terms
tax_server    -> tax_aggregator, tax_analyze, tax_answer, tax_calc, tax_cases,
                 tax_coverage, tax_detail, tax_http, tax_llm, tax_paper, tax_related, tax_srcpath
tax_service   -> tax_aggregator, tax_analyze, tax_answer, tax_calc, tax_cases,
                 tax_coverage, tax_detail, tax_doc, tax_http, tax_paper, tax_related
tax_coverage  -> tax_analyze, tax_calc, tax_evidence
tax_gov_list  -> tax_cited, tax_http, tax_srcpath, tax_terms（顶层；tax_sync 为惰性 import，见上）
```

## 物理布局（3.66.0 已落地）

上面四个层**已是物理目录**：`scripts/core/`（11 枚）、`scripts/engines/`（9 枚）、
`scripts/service/`（3 枚），`taxcli`／`taxmcp`／`taxweb` 三个适配器仍留在 `scripts/`
顶层。迁移只搬位置不改文件名，扁平 import 全部照旧由 `tax_srcpath` 兜住
（`layer_dirs()` 挂三个层目录，带 `is_dir()` 守卫，三仓 runtime 扁平快照里 no-op）。
四个风险点在迁移时逐一处理：两枚 `__file__→data/` 路径（coverage／gov_list）、
`tax_server` 的 `references/` 模板路径、各模块的自插引导、35 个文件的路径指针
与三处门禁 glob。迁移中两次脚本事故（删 `if` 的 body、正则吃引号）都靠 HEAD 原件
整批回退后重做，收口判据是 `run_all` 50/50。
