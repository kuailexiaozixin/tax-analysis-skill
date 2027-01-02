# tests/ 测试体系

## 分层结构（按测试对象 + 测试方法）

```
tests/
├── conftest.py            # 夹具层：sys.path 注入 + 解释器态还原（顺序无关）
├── pytest.ini             # 运行层：testpaths 锚定（与套件同目录，不占技能根）
├── fakes.py               # 共享假对象设施：TestClient 构造、假引擎/假页、取数桩
├── unit/                  # 密闭契约测试：纯函数与数据契约，毫秒级，无进程/网络/活壳
├── source/                # 官方源层契约测试：取数参数、导航兜底、CLI、统一信封
├── runtime/               # 运行期组件契约测试：CDP 壳红线、引擎导航/节流、窗口隐藏
├── web/                   # Web 表示/业务/入口测试：渲染片段、路由、服务层、启动链
├── meta/                  # 元测试：静态契约、变异自检、隔离金丝雀、结构不变量
├── browser/               # 门禁资产：Playwright 验收脚本与产物（不收集，门禁点名）
└── live/                  # 活壳取证工具：需开启 9333 壳的真机验证（不收集，门禁点名）
```

- 运行与发现配置全部在 tests/ 内：`tests/pytest.ini`（运行层：testpaths）+ `tests/conftest.py`（夹具层：sys.path 注入与解释器态还原）；技能根目录不放 conftest.py / pytest.ini（结构不变量 meta/test_structure_invariants.py 守此契约）。

## 按测试视角运行（目录选择）

| 目录（视角） | 测试对象 | 方法特征 | 依赖 |
|---|---|---|---|
| `tests/unit/` | 聚合去重、分类归一、筛选、字段别名 | 纯函数断言 | 无 |
| `tests/source/` | 各官方源 fetch 参数/兜底/CLI/信封 | 密闭加载 + 假响应 | 无 |
| `tests/runtime/` | CDP 壳、引擎导航等待、节流闸、窗口隐藏 | 假引擎/假页 + 变异自检 | 无 |
| `tests/web/` | 渲染片段、路由、服务层、启动链 | TestClient 进程内 + monkeypatch | 无（离线） |
| `tests/meta/` | 测试体系自身（静态契约、隔离、结构不变量） | 源码断言 + 金丝雀 | 无 |

目录归属即视角归属：直接按目录运行，零维护成本、零动态标记（不引入 `pytest.mark` 注册/误报告警问题）：

```powershell
python -m pytest tests/unit/ -q                  # 仅密闭单元层（最快反馈，<1s）
python -m pytest tests/web/ tests/meta/ -q       # 按关注点组合多个视角
python -m pytest tests/unit/ tests/source/ tests/runtime/ -q   # 全离线密闭三层
python -m pytest tests/ -q                       # 全量离线回归（五层，确定性）
```

## 按测试阶段运行

| 阶段 | 命令 | 说明 |
|---|---|---|
| 快速门禁（编码期） | `python -m pytest tests/unit tests/source tests/runtime -q` | 全离线密闭三层，秒级 |
| 全量离线回归 | `python -m pytest tests/ -q` | 五层全量，确定性（门禁 L1 同入口） |
| 真机验收（开壳后） | `python tests\live\smoke_integration.py` | 逐行字段与日期区间真机验证 |
| 「我要查」真机验收（纯 HTTP） | `python tests\live\smoke_wantcheck.py` | 八项服务统一信封与逐行字段真机验证 |
| 实证基准 | `python tests\live\_sort_ab.py` 等 | 排序/去重 A/B 与点击实证 |

## 测试方法对照

- **契约测试**：以「真实文件内容 + 行为不变量」断言（web/meta 层为主）；
- **变异自检**：`meta/test_contracts_*.py` 逐类注入历史真实缺陷形态，证明检测机制真能拦截；
- **金丝雀隔离测试**：`meta/test_test_isolation.py` 验证 autouse 夹具还原 sys.modules/sys.path；
- **结构不变量测试**：`meta/test_structure_invariants.py` 守卫五层布局与 web 三层包不回退扁平；
- **假对象密闭测试**：`fakes.py` 的 FakeEngine/FakePage/TestClient 桩，全离线确定性。

## 按取数关注点的测试索引（自 SKILL.md 迁入，面向开发者工作流）

> 本节原载于 SKILL.md。按职能划分：面向使用者的分析工作流留在 SKILL.md，
> 面向开发者的测试组织与验证命令归 tests/ 文件夹。

取数阶段的配置与验证由测试集承载：输出契约与状态映射配置见 [test\_common.py](source/test_common.py)、[test\_envelope\_params.py](source/test_envelope_params.py)、[test\_envelope\_convergence.py](source/test_envelope_convergence.py)；聚合与去重配置见 [test\_aggregation.py](unit/test_aggregation.py)、[test\_chinatax\_fallback.py](source/test_chinatax_fallback.py)；检索参数、排序与官方文件下载配置见 [test\_flk.py](source/test_flk.py)、[test\_flk\_params.py](source/test_flk_params.py)、[test\_flk\_download.py](source/test_flk_download.py)、[test\_chinatax\_sort.py](source/test_chinatax_sort.py)、[test\_winhide.py](runtime/test_winhide.py)、[test\_ui\_contracts.py](web/test_ui_contracts.py)、[test\_chinatax\_preference.py](source/test_chinatax_preference.py)、[test\_chinatax\_wantcheck.py](source/test_chinatax_wantcheck.py)、[test\_original\_window.py](web/test_original_window.py)、[test\_classify.py](unit/test_classify.py)、[test\_common\_filters.py](unit/test_common_filters.py)、[test\_extended\_filters.py](unit/test_extended_filters.py)、[test\_field\_aliases.py](unit/test_field_aliases.py)、[test\_chinatax\_searchword.py](source/test_chinatax_searchword.py)、[test\_local\_tax.py](source/test_local_tax.py)；术语归一与命令行入口配置见 [test\_tax\_types.py](unit/test_tax_types.py)、[test\_cli.py](source/test_cli.py)；导航策略与自愈配置见 [test\_nav\_commit.py](runtime/test_nav_commit.py)、[test\_multi\_source\_nav.py](runtime/test_multi_source_nav.py)、[test\_shui5\_nav.py](runtime/test_shui5_nav.py)、[test\_shui5\_pace\_gate.py](runtime/test_shui5_pace_gate.py)，导航性能基准见 [\_nav\_bench.py](live/_nav_bench.py)、[\_nav\_cold.py](live/_nav_cold.py)。Web 与契约验证见 [conftest.py](conftest.py)、[test\_contracts\_web.py](meta/test_contracts_web.py)、[test\_contracts\_gate.py](meta/test_contracts_gate.py)、[fakes.py](fakes.py)、[test_shell.py](runtime/test_shell.py)、[test\_web\_routes.py](web/test_web_routes.py)、[test\_web\_filters.py](web/test_web_filters.py)、[test\_web\_guide.py](web/test_web_guide.py)、[test\_test\_isolation.py](meta/test_test_isolation.py)、[test\_web\_layout.py](web/test_web_layout.py)、[test_web_bootstrap.py](web/test_web_bootstrap.py)、[test_web_business_fixes.py](web/test_web_business_fixes.py)、[test_web_formatter.py](web/test_web_formatter.py)、[test_web_service.py](web/test_web_service.py)、[test\_window\_reopen.py](web/test_window_reopen.py)、[test\_smoke\_full\_flow.py](web/test_smoke_full_flow.py)、[test\_runner\_probe.py](unit/test_runner_probe.py)。应用内真实点击与排序实证见 [app\_in\_clicks.py](live/app_in_clicks.py)、[\_sort\_ab.py](live/_sort_ab.py)、[\_trust\_ab.py](live/_trust_ab.py)、[\_vat\_six\_diag.py](live/_vat_six_diag.py)、[\_vat\_sixprobe.py](live/_vat_sixprobe.py)。全量离线验证执行 `python -m pytest tests/`，需开壳的逐行字段契约与日期区间真机验证执行 [smoke\_integration.py](live/smoke_integration.py)；无需开壳的「我要查」八项服务真机验证执行 [smoke\_wantcheck.py](live/smoke_wantcheck.py)。
