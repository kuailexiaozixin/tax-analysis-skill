# tax-risk 子技能备忘（NOTE.md）

这份记的是**这一层为什么这么切**与**已知没钉住的**。用法在 `SKILL.md`，各格取值在母技能的
`references/output_templates.md`。

## 一、目录为什么共置在这儿

四引擎与编排器原先散在 `scripts/`（`tax_intake.py`／`tax_ledger.py`／`tax_inspect.py`／
`tax_control.py`／`checkup.py`），四张注册表散在 `data/`，那份指标词表散在 `references/`。
2026-12-02 起按"归属切分"收进来：**只有这四块用的脚本与表进本子技能，跨块共用的留母技能**。

留在母技能的（不搬）：`scripts/core/tax_calc.py`、`scripts/engines/tax_cases.py`、`scripts/engines/tax_coverage.py`、
`references/output_templates.md`、`scripts/core/tax_srcpath.py`。理由各不相同——前三枚被别的入口直接
import，`output_templates.md` 是九种输出形态的总表（体检只占其中四格），`tax_srcpath.py` 是挂载层
本身。搬它们等于把一份东西在两边各维护一遍。

路径挂载口径三处必须同步，不同步时红点会出现在与病因无关的地方：
`scripts/core/tax_srcpath.py` 的 `subskill_script_dirs()`、`tests/conftest.py`、
`tests/run_all.py` 的 `_gate_env()` 与 `_compile_all()`。三处都只挂**真放了 `.py` 的**
`subskills/<名>/scripts/`。

## 二、编排器为什么是"只排序"

`scripts/checkup.py` 225 行只做三件事：读清单、按 `materials` 里有什么排出四块能跑的顺序、
把缺的材料写成"交给谁"。它顶层交回 `target`／`steps`／`pending`／`checkpoint_required`／
`disclaimer_required` 五枚键，**不含任何判定**——`plan()` 里连一个阈值都没有。

这条边界是被尺钉着的，不是约定：`tests/test_risk_checkup.py` 会遍历输出的全部字符串**与数值叶子**，
命中"无风险／通过／正常"或等级词就红；`tests/test_doc_contract.py` 的 `TestCheckupWiring` 会把
四块的 `module`／序号／环节名／落点／命令行逐枚与 SKILL 那条模块线、四引擎的 `add_argument`
对账——命令行里每枚 `--flag` 都要在那枚引擎源码里找得到。

**编排线自己的名字也在被核对之列。** 3.63.2 那轮把内控那一环写成"内控整改"，而那条模块线叫"内控生成"，
两份文档各写各的，谁也没红——因为当时没有把它们并排的尺。现在名字取 SKILL 那条线的粗体标题，
逐字相等。

## 三、已知没钉住的

1. **四块的先后是不是唯一正确顺序**。`plan()` 里的 `order` 写死 1–4，尺只断"序是 1–4 且环节名
   与线名对得上"；把它改成另一个同样说得通的序（比如先巡检后受理），**不会**报红——因为那
   需要一个业务判断而不是形状判断。
2. **"缺的材料交给谁"这句话的送达**。`pending` 那一列每条带指回的话术（哪一块、缺什么、给谁），
   尺断的是话术里点名了那一块，不断读者照这句话做完后能不能真接上——那是母技能那条线的事。
3. **主依据不足时的出口**。编排器只把不足条目留在 `pending`，不折算；至于那条线最终怎么按
   母技能"依据不足时"那一格收尾，本目录的尺够不着。
4. **注册表的覆盖率**。四张表的内容对不对不在这里查（各有自己的尺：`tests/test_intake.py`、
   `tests/test_ledger.py`、`tests/test_inspect.py`、`tests/test_control.py`），这里只查表在不在、
   路径指不指得到。

## 四、复测入口

```
python subskills/tax-risk/scripts/checkup.py --schema
python tests/test_risk_checkup.py
python tests/test_intake.py
python tests/test_ledger.py
python tests/test_inspect.py
python tests/test_control.py
python tests/run_all.py            # 全树门禁
```

`checkup.py --manifest nosuch.json` 应当 rc=2、stderr 两行（用法行＋一句点名读不到哪个文件）；
这是"报错要说出哪个键"那条判据的活样本，别改成静默。

## 五、收录来源

这份目录里的件不是外部下载的，是从本仓库别处搬来的（git 里是重命名，历史连续）。下表锁的是
**当前盘上这一份**，用来让读者判断"文档描述的还是不是手上这份"：任何一枚引擎改动都必然让对应的
哈希变，届时要么文档跟着改，要么这次改动没经过尺。

| 本目录文件 | `scripts/checkup.py`、`scripts/tax_intake.py`、`scripts/tax_ledger.py`、`scripts/tax_inspect.py`、`scripts/tax_control.py`、`data/contract_intake_template.json`、`data/ledger_rules.json`、`data/inspection_domains.json`、`data/control_activities.json`、`references/tax_risk_framework.md` |
| --- | --- |
| `scripts/checkup.py` SHA-256 | `cb983caa7d776d2f8baa3e35e0756913aa20f18f003b21782c65324979c5e261`（2026-12-02 现算；共置那一刀只动 import 引导层与命令串的目录前缀，判定逻辑一字未改）|
| `scripts/tax_intake.py` SHA-256 | `0d57d9f3216dfcdc295511b771885faebe7563c5fb9cab85fe8e67c1667f585b`（2026-12-02 现算；本目录的 import 引导层多挂一行母 `scripts/`，为的是能复用 `tax_calc`／`tax_cases`）|
| `scripts/tax_ledger.py` SHA-256 | `b19462682a1acc067f2552900e130bfd9af97f8a0eb992546e910645fa443424`（2026-12-02 现算；引导层同上一枚）|
| `scripts/tax_inspect.py` SHA-256 | `7dd1c83ed87f0e1a632db5d5ef1343caa8101c7414221b5cc16f3b64f5b604ec`（2026-12-02 现算；这枚不引母技能任何模块，引导层没动）|
| `scripts/tax_control.py` SHA-256 | `f2feac148aa5a8d0899c21e9ecb5b1885b5353078386ce644540fee19a82c0a6`（2026-12-02 现算；同上）|
| `data/contract_intake_template.json` SHA-256 | `e1e83bab9248f54e5e200992c759547e74c132072aaebda11c1ca92f1f545326`（2026-12-02 现算；只改内部指向本目录的旧路径字面）|
| `data/ledger_rules.json` SHA-256 | `b5f3021e2127524652893fa0be024be2569481b2270eb7f4ce9054d7953b754d`（2026-12-02 现算；同上）|
| `data/inspection_domains.json` SHA-256 | `8c7b0f595f5be748e70f0931974b98e3279347e6933be88bdd2016f0b5fd8f04`（2026-12-02 现算；同上）|
| `data/control_activities.json` SHA-256 | `dbb27e6b1a36c1dfd5dbf19a12147c19062a95859cf904e4f3e8190ed2943908`（2026-12-02 现算；同上）|
| `references/tax_risk_framework.md` SHA-256 | `75e0b3ee0ceca4eedb770fd8a986279d0df23965b84e58d886fc08609726a837`（2026-12-02 现算；内部两条路径字面改指本子技能）|

母技能 `scripts/service/tax_server.py` 与 `scripts/service/tax_service.py` 的 import 名一字未改（都是
`import tax_intake` 这种平名），靠上面的挂载层解析——这是 3.62.62 那次迁移用的同一手法，
为的是四端入口（服务端／命令行／MCP／桌面壳）与那一百多处打桩面不必跟着改路径。
