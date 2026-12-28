# tax-analysis-skill — 税务问题分析技能

本仓库按 `gh skill` 规范组织，技能本体位于 [`skills/tax-analysis-skill/`](skills/tax-analysis-skill/)，目录名与 `SKILL.md` 的 `name: tax-analysis-skill` 完全一致。**本文件是仓库根唯一的 README，不在 `skills/` 内**；Agent 的操作手册见 [`skills/tax-analysis-skill/SKILL.md`](skills/tax-analysis-skill/SKILL.md)。

## 安装

```bash
gh skill install kuailexiaozixin/tax-analysis-skill
# 锁定版本
gh skill install kuailexiaozixin/tax-analysis-skill tax-analysis-skill --pin v3.66.122
```

安装后技能目录为 root 结构（见下表「本地安装目录」列），不要把它整体挪进 `skills/`，以免破坏宿主加载。

## 文件夹名称对照（仓库虚拟树 ↔ 本地安装目录）

仓库为 `gh skill` 发布采用 `skills/tax-analysis-skill/` 虚拟文件树；本地安装目录保持 root 结构。**除 `topics/` ↔ `subskills/` 外，所有文件夹名称一一对应，不要混用**：

| 仓库路径 | 本地安装目录 | 说明 |
|---|---|---|
| `skills/tax-analysis-skill/SKILL.md` | `SKILL.md` | 技能唯一入口（分析与回答规范） |
| `skills/tax-analysis-skill/references/` | `references/` | 阶段一～三方法论、检索策略、架构与契约等展开文档 |
| `skills/tax-analysis-skill/scripts/` | `scripts/` | 共享底座（`core/` `fetch/` `aggregate/` `contracts/` `quality/`）与门禁 `gate.py` |
| `skills/tax-analysis-skill/search_source/` | `search_source/` | 各数据源适配层（`chinatax` `flk` `ctaxnews` `mof` `shui5` `wechat` `local_tax`） |
| `skills/tax-analysis-skill/subskills/` | `topics/` | 专题知识目录（**名称映射：`topics/` → `subskills/`**） |
| `skills/tax-analysis-skill/tests/` | `tests/` | 单元/契约/Web/源码/评测/浏览器等测试与数据 |
| `skills/tax-analysis-skill/web/` | `web/` | 本地 Web 应用（入口、启动器、`config/` `core/` `ui/` 三层） |
| `skills/tax-analysis-skill/data/` | — | 历史评测占位（`data/eval/MANIFEST.json`、`data/eval/raw/.gitkeep`），无业务数据 |
| `README.md` | — | 仓库根唯一 README，不在 `skills/` 内 |

## 分析工作流

与 [`SKILL.md`](skills/tax-analysis-skill/SKILL.md) 一致，按时间顺序执行：

1. **① 判定问题性质** — 语义分析提问，产出问题性质与检索词；详见 [`references/阶段一-判定问题性质与明确检索词.md`](skills/tax-analysis-skill/references/阶段一-判定问题性质与明确检索词.md)。
2. **② 查找依据** — 实时联网、多源取证，边查边判效力与适用范围，按「相关度分层 → 同层法规优先」统一排序；详见 [`references/阶段二-查找依据.md`](skills/tax-analysis-skill/references/阶段二-查找依据.md)。
3. **③ 研究分析** — 要件化事实涵摄法源，留下可复核推理链；详见 [`references/阶段三-研究分析.md`](skills/tax-analysis-skill/references/阶段三-研究分析.md)。
4. **④ 形成结论** — 结论 + 依据（文号与条文）+ 限制条件（主体、期间、地域、时效）+ 来源与取证时间。

**取证纪律**：实时联网取证，不以记忆中的政策作答；官方文件为准，实务资料仅作线索；只留现行适用、与问题情境相符的依据，无法确证之处如实说明。

## 快速使用（以下路径均相对安装目录）

```bash
# 启动本地 Web 应用：首次启动自动创建 web/.venv、安装依赖并拉起服务与桌面窗口
web/启动.bat                 # Windows，双击或命令行执行
web/启动.bat server          # 仅起服务，不弹桌面窗口
python web/main.py           # 开发直跑（自动弹窗；--server 仅起服务）

# 离线门禁（L0 静态契约 + L1 离线单测）
python scripts/gate.py --offline

# 单源检索 CLI 帮助
python search_source/chinatax/fetch.py --help
```

Web 入口、筛选白名单、结果卡片与排序口径详见安装目录下的 `web/README.md`；单源排序只暴露官方真实支持的选项（`ctaxnews` 支持相关度与官方 `sort=date` 发布日期降序透传，`shui5`/`wechat` 仅相关度），不设假控件。

## 许可与免责

自研编排、脚本与解读内容为 MIT 许可；检索到的政策原文、案例与数据归各原发布方所有，按其原许可与官方原文使用。

本工具仅实时检索公开渠道的税法依据并作结构化呈现，不构成法律、税务或投资意见；具体适用请以官方原文及主管税务机关口径为准。
