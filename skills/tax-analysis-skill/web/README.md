# 税法依据实时检索

本地运行的税法依据检索 Web 应用（Python + FastHTML + HTMX 服务端渲染）。输入税法问题、法规名称或文号，实时调用六个公开数据源取证，按来源与权威层展示结果、时效标注、税种归一与政策依据；同时提供引导式提问与国家税务总局官网工具直达。

> 免责声明：本工具仅实时检索公开渠道的税法依据并作结构化呈现，不构成法律、税务或投资意见；具体适用请以官方原文及主管税务机关口径为准。

## 快速使用

前置条件：Python 3.11+（安装时加入 PATH）与可用的网络。除此之外无需任何手工步骤。

1. **双击 `web/启动.bat`**：首次启动自动创建 `web/.venv` 并安装缺失依赖，随后自动拉起 Web 服务和 pywebview 独立应用窗口，**直接输入关键词点「搜索」即可**，不用另开终端、不用手输网址、不用管取数壳。
2. 关闭弹出的应用窗口即整体退出；取数壳在后台自动随用随起，由 `web/main.py` 与 `web/bootstrap.py` 负责。
3. 仅服务模式（开发/CI）：`web/启动.bat server`，不弹桌面窗口；只体检依赖：`python web/launcher.py --check`。
4. 开发直跑：`python web/main.py`（自动弹窗），加 `--server` 仅起服务；可选 `--host 127.0.0.1 --port 8765`。

首次启动后，启动器日志同步写入 `web/启动诊断.log`。启动入口 `web/main.py` 会打印包含 `服务启动：` 的启动行，供启动器识别；会话密钥固定写入 `web/.sesskey`，不污染技能根目录。

## 功能

- **实时检索**：六源聚合（国家税务总局、中国税务报、财政部、国家法律法规数据库、税屋、微信公众号）或单源精查；模型只呈现上游实时返回的结果。
- **快捷税种**：增值税、企业所得税、个人所得税、消费税、印花税、土地增值税、房产税、关税一键填入并检索。
- **高级筛选**：聚合与单源共用公共筛选（范围／匹配／时效／税种／文种／文号类型／日期区间）；排序按模式与源暴露官方真实支持的选项——聚合模式与无源端排序的源仅「相关度」；单源 `chinatax` 支持相关度／分类、`flk` 支持相关度（`--sort`），`ctaxnews` 支持相关度／发布日期↓（`date` 透传官方 `sort=date`）、`shui5`／`wechat` 仅相关度（`--sort`，官方搜索接口无排序参数，口径来自 `scripts/core/ranking.py`）；不显示无后端能力的假控件。
- **排序 profile（后端开关，非界面控件）**：聚合排序默认 `guard_band`（五档相关性分层 → 同档内法规优先 → 贴合度/时效/层级/权威 → 日期降序，且同档内已废止件沉底，相关度档仍第一维）；设 `TAX_RANK_PROFILE=legacy` 可逐位回退旧行为，`guard_band` 之外的 `rrf_*`/`borda`/`combmnz`/`weighted`/`hybrid*` 为融合对照项，见 `references/阶段二-查找依据.md`「排序 profile 与评估闭环」。不因新增 profile 增加排序下拉框，遵守「不设假控件」。
- **结果卡片与详情**：关键词高亮、来源标签、权威层、时效徽章、文号/日期/机关、摘要；点击「展开依据」通过 HTMX 读取原文详情并切换「结论 / 政策依据 / 限制与风险 / 原文正文」四个标签，可关闭。
- **引导式提问**：置于检索结果之前，3 步（问题性质 → 检索词 → 生成搜索），根据问题性质选择聚合或单源检索。
- **工具**：紧接快捷税种，以工具名称为标签点击直达国家税务总局对应官网页面（12366 纳税咨询、发票查验、出口退税率查询、电子税务局公众查询等），不设站内假表单。
- **降级反馈**：壳未就绪（退出码 10）、超时（退出码 9）、明确 0 条与校验错误分别给出友好提示；可重试错误提供带原表单的重试按钮。

## 目录结构

```text
tax-analysis-skill/
├── web/                      # Web 应用：入口/装配 + 三层结构（config/core/ui）+ 运行产物
│   ├── 启动.bat              # GBK + CRLF，只 cd/派发，不超过 8 行
│   ├── launcher.py           # 共享启动决策引擎（配置驱动，venv_home 可参数化）
│   ├── launcher.json         # 启动配置：entry=main.py, use_venv=true
│   ├── main.py               # uvicorn 入口：端口经 Config 读取，reload=False
│   ├── bootstrap.py          # 9333 CDP 壳端口自举（失效旧壳静默避让）
│   ├── app.py                # FastHTML 显式路由装配与 HTMX/整页响应切换
│   ├── __init__.py           # 三层门面：统一导出 config/core/ui
│   ├── config/catalog.py     # 来源/官网工具/筛选/引导的唯一字面配置表
│   ├── core/                 # 业务层：校验/编排/筛选，不碰表示层
│   │   ├── service.py        # 表单校验、状态映射、检索编排、详情读取
│   │   ├── filters.py        # 统一结果层筛选（纯派生、全源一致）
│   │   ├── detail.py         # URL 校验与原文正文提取
│   │   └── guidance.py       # 引导式提问计划展开
│   ├── ui/                   # 表现层：只组装片段，不直接取数
│   │   ├── views.py          # 整页骨架、工具区与占位片段
│   │   ├── panels.py         # 结果/详情/筛选/引导面板转发层
│   │   ├── cards.py          # 结果卡片与来源/时效片段
│   │   ├── original.py       # 原文窗口页与官方解读标签（pywebview 承载）
│   │   ├── style.py          # 自研 CSS/JS（内联）
│   │   └── blocks/           # results/detail/filters HTMX 块
│   ├── requirements.txt      # 运行时依赖（launcher 预检依据）
│   ├── requirements-dev.txt  # 离线门禁测试依赖（pytest，不入普通用户安装路径）
│   ├── pyproject.toml        # 项目元数据与依赖
│   ├── .env.example          # 可覆盖的环境变量示例（非自动加载）
│   ├── .sesskey              # 运行时生成的 FastHTML 会话密钥（勿提交）
│   ├── 启动诊断.log          # 运行时生成的启动器 tee 日志（勿提交）
│   └── README.md
├── scripts/                  # 业务/数据层：不改各源 fetch.py，不引入 tax_engine
│   ├── aggregate/            # 六源并发聚合、去重排序、税种归一、跨源核对
│   ├── fetch/                # web_bridge 单源桥接、CDP 引擎、fast_http 纯 HTTP 快通道、节流
│   ├── core/                 # 统一信封/状态/退出码、配置、排序口径、税种归一
│   ├── contracts/            # 静态契约（架构/Web/Shell/测试/验收）
│   ├── quality/              # L0–L5 门禁实现（静态契约、单测、运行态、真实浏览器）
│   ├── gate.py               # 门禁入口
│   ├── shell.py              # 启动 9333 pywebview 壳
│   └── official_interpretations.py  # 官方解读定向检索（总局 + 财政部栏目页）
├── search_source/            # 六个数据源与业务查询的真实 CLI 脚本（保持原契约）
├── tests/                    # 离线 pytest 分层结构（unit/source/runtime/web/meta），见 tests/README.md
└── SKILL.md
```

不创建本地档案、缓存或数据库；运行时仅使用系统临时目录中的一次性 JSON 输出文件，用后即删。

## 架构与依赖方向

- **表示层** `web/ui/views.py`、`web/ui/panels.py`、`web/ui/blocks/`、`web/app.py`：只调 `web/core/service.py`，不直接 subprocess、不直接调用各源 `fetch.py`。
- **业务层** `web/core/service.py`：负责白名单校验、错误消息、状态/退出码映射，调用 `scripts/fetch/web_bridge.py`、`scripts/fetch/fast_http.py` 与 `scripts/aggregate/aggregator.py`。
- **数据层** `search_source/*/fetch.py`、`scripts/fetch/_engine.py`、`scripts/shell.py`：沿用旧 CLI 子命令/参数/输出契约。
- 页面采用 `fast_app(pico=False)`，样式与少量交互脚本全部内联自研；组件由 fastcore FT 构造并默认转义外部文本。

### 路由

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/` | 整页（搜索、快捷税种、官网工具标签、筛选、引导、检索结果） |
| POST | `/search` | 校验并检索；HTMX 返回 `#results` 片段，普通请求返回整页 |
| GET | `/search/practice` | 流式首站：等待财政部纯 HTTP 完成并衔接后续源 |
| GET | `/search/source` | 逐源流式追加卡片并衔接下一源 |
| POST | `/retry-source` | 单源真实重取，成功后增量追加 |
| GET | `/filters` | 按 mode/source 返回筛选条片段 |
| GET | `/original` | 原文窗口页（正文 + 官方解读标签） |
| GET | `/original/interpretations` | 官方解读异步标签片段（总局 + 财政部） |
| GET | `/detail` | 读取单条依据详情并返回四标签面板片段 |
| GET | `/guide` | 引导式提问步骤 1–3 片段 |
| POST | `/guide/apply` | 按引导方案生成并执行检索，返回结果片段 |

## 验证（L0–L5 门禁）

```powershell
# 首次运行离线门禁前，在 web/ 目录安装测试依赖（不影响普通用户一键启动）
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
# 在 web/ 目录执行；离线仅 L0 静态契约 + L1 单测与变异自检
.venv/Scripts/python.exe ../scripts/gate.py --offline
# L0–L5：静态契约 → 单测/变异自检 → 真实开窗关窗 → 真实链路取数 → 真实浏览器点击 → 关窗回收
.venv/Scripts/python.exe ../scripts/gate.py
```

`scripts/gate.py` 会自动自举 Web 服务与 pywebview 壳，并把真实上游验收留证写入 `tests/browser/result_01..04.json`、`result_close.log`、`result_runtime.log`。离线单测使用 fake/mock 模拟上游信封；真实层零业务 mock，直达上游。服务不可达时页面会给出「数据源未连接」提示和重试入口，不会关闭已有窗口。

## 已知限制

- 实时搜索与详情读取依赖 9333 CDP 壳和上游网络；壳离线时返回友好降级提示与重试入口；官网工具标签直接打开外部页面。
- 聚合模式不接受源专属筛选（上游 `fetch_all` 只支持 keyword + n）；需要源筛选时请切到单源精查。
- 仅绑定 `127.0.0.1`，无登录、多用户、公网暴露、持久化存储、前端构建或 EXE 打包。
- `web/.env.example` 仅作说明，不自动加载；请在启动进程前设置环境变量。
