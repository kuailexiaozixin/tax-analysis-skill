#!/usr/bin/env python3
"""子技能"自成一体、可单独对外分发"的离线结构用例。不联网、不开浏览器、不调模型。

这一层守的是八件事，全都不问内容对错，只问"这一份文档单独拿出去还站不站得住"：
   下面 1.–5. 是原有的五件；6. 是子技能自己声明的文件哈希（2026-11-26 那一轮加），
   7. 是镜像件的声明要有当日读数背书（同一轮加）；8. 是子技能互相 import 的边
   要登记在册且声明写在依赖方那两份文档里（2026-12-01 加，见下第 8 段）。

  1. **两份文档齐全**：每个子技能目录都有 `SKILL.md` 与 `NOTE.md`，且
     `SKILL.md` 里有 `## 工作流` 那一节。只留一份的目录，读者拿到的是命令清单
     而没有做事的顺序；工作流被改名，母技能那句"照子技能那一节走"就落空。
     `chenyiwei-bbs` 是上游件（本仓库不改写它，见它自己的 NOTE.md「收录来源」），
     结构由上游定，这一项对它豁免，其余四项照查。2026-11-26 那轮量到它与上游已分叉，
     所以这里说的是「不改写」，不是「与上游一致」。
  2. **不引用主技能的私有编号**：主技能 `SKILL.md` 那条分析主线有 13 步（①–⑬），
     所以子技能文档里 ⑤ 及以上的圈号只可能是"回 ⑦ 定级""进 ⑧"这种指针——一旦
     子技能被单独分发，收的人手上没有那 13 步，编号就指不到东西。文内自数的
     枚举允许，实测本轮两个根的语料里圈号最大到 ④（chinatax/NOTE.md 的三条与四条
     读法、R&D-Expenses 的三条能力线）；要自数到第五项就改用 `1.` 的阿拉伯
     数字列表。
  3. **路径指针存在**：文档里 `references/…`、`scripts/…`、`tests/…`、`frontend/…`、
那 239 处指针（3.62.43 那轮由 213→214，3.62.44、3.62.45 与 3.62.46 三轮复扫均仍 214，3.62.47 那轮由 214→216，3.62.48 那轮由 216→218，3.62.49 那轮由 218→216：wechat/NOTE.md 整篇重写把重复的两枚 tests/probe_rate_limit.py 指针并成一份流程；3.62.50 轮复扫仍 216；3.62.51 轮由 216→217：shui5/NOTE.md 缺陷登记第 9 条新增一枚 tests/test_tax_search.py::test_shui5_batch_read 路径；3.62.52 轮复扫仍 217；3.62.53 轮由 217→218；3.62.54 轮由 218→219；3.62.57 轮由 219→220：source_defects.md 那枚 3.62.57 行点 `tests/test_tax_fgk.py`（关联接口那层的尺所在），一枚真实路径指针；3.62.58 轮由 220→225：`search_source/shui5/NOTE.md` +4——挑战页那行与新增复量段点名 `search_source/chinatax/NOTE.md` 两处、`scripts/tax_shui5.py` 与 `references/source_defects.md` 各一处（后者由 1→2）；`search_source/chinatax/NOTE.md` +1——分档句回指 `search_source/shui5/NOTE.md`；3.62.59 轮由 225→226：`search_source/chenyiwei-bbs/NOTE.md` 那节介绍页的读数补了回指，点名 `search_source/chinatax/NOTE.md` 一枚（同一课——拼装页的字节数不能当复测指纹）；3.62.60 与 3.62.61 两轮复扫均仍 226——3.62.61 那一刀动的是两枚启动脚本、`.gitattributes`、`frontend/index.html` 与 `references/`，全在守卫语料的两级目录之外；3.62.62 轮由 226→239：七枚源脚本与两枚栏目表迁进 `search_source/<源>/` 后，文档里原先写作 `data/ctax_columns.json`／`data/shui5_columns.json` 的 13 枚字面改成带目录的仓库路径，第一次落进 PATH_RE 的前缀表（`data/` 从来不是它认的开头，所以那 13 枚以前不算、现在算——这是口径跟着仓库形状变，不是有人新写了 13 枚指针）
     见下面"计数"），先按子技能
     目录解、再按仓库根解。R&D-Expenses 有自己的 `references/`，母技能那一份
     在仓库根，两套都算落地；写成 `scripts/core/tax_browser.BrowserSession` 那种带符号名
     后缀的形态，去掉尾段再试；带 `*` 的按 glob 至少命中一个。
  4. **「第X步／第X节」指针落地**：113 处（3.62.44 轮实测 103，步 21／节 82；3.62.47 轮 103→105，步仍 21、节 82→84；3.62.48 轮复扫仍 105；3.62.49 轮 105→110、节 84→89，五枚新增全在 wechat 两份文档；3.62.50、3.62.51 与 3.62.52 三轮复扫仍 110；3.62.53 轮由 110→112，步仍 21、节 89→91，两枚新增都是两份 NOTE 里新小节的自指；3.62.54 轮由 112→113，步仍 21、节 91→92，一枚新增是 netpaper/NOTE.md 期次清单那段的第三节自指）逐个解到真实标记。这个仓库里
     两套编号各有唯一形态——步只在 `SKILL.md` 里以 `**第X步 …**` 定义，节只在
     `NOTE.md` 与 `references/*.md` 里以 `## 一、…` 或 `## 第X节` 定义。指针的目标
     先取紧邻前 40 字里最后一个 `.md` 文件名（`NOTE.md`／`SKILL.md` 裸名指向同目录
     那份，前面写着母技能／主技能则指向仓库根 `SKILL.md`），取不到就在本文与同目录
     另一份里找。标题行与 `**第X步` 定义本身不算指针。
   5. **代码符号可核对**：文档里 125 处（3.62.55 轮由 124→125） `` `tax_模块.符号` `` 反引号引用（宽松口径——含 `` `tax_fgk.py` `` 那种文件名形；下面那条用例按排除文件名形的严格口径数，同一批是 113 处），import 得到
     该模块且模块有该属性。子技能说"值域常量在 `tax_web_search.FILE_LABELS`"而那个
     名字已漂走，读者按图索骥会扑空，而这句话在文档里读起来完全正常。

计数口径（2026-11-30 的 3.62.62 轮复扫；上一轮 3.62.61 扫到路径 226／符号 125／编号 113，本轮路径 226→239、符号与编号两处未动。+13 的唯一来源是栏目表：`ctax_columns.json` 与 `shui5_columns.json` 随源脚本一起搬进 `search_source/<源>/`，文档里那 13 枚字面从 `data/…` 改成带目录的仓库路径，才第一次被 PATH_RE 认出来（`data/` 不在它的前缀表内）。语料文件数不变——`search_source/*/*.py` 进的是 doc_contract 那侧的指针语料，本文件的计数仍只收 `search_source/*/*.md` 与 `subskills/*/*.md` 共 29 份）：语料 = `search_source/*/*.md` + `subskills/*/*.md` 共 29 份
（15 个目录：13 个搜索源目录各 2 份、R&D-Expenses 只 1 份 SKILL.md、tax-preference 2 份）；
路径指针 239 处（3.62.43 轮 213→214，3.62.47 轮 214→216，3.62.48 轮 216→218，3.62.49 轮 218→216；3.62.50 轮复扫仍 216；3.62.51 轮第一段（WAF 复用）仍 216、第二段 216→217；3.62.51 同日第二枚（税屋回链页型）在 NOTE 缺陷登记第 9 条里新增了 `tests/test_tax_search.py::test_shui5_batch_read` 一枚路径指针（216→217）；3.62.52 轮复扫仍 217、3.62.53 轮 217→218、3.62.54 轮 218→219；3.62.57 轮 219→220；3.62.58 轮 220→225；3.62.60 与 3.62.61 两轮复扫均仍 226、3.62.62 轮 226→239（栏目表迁目录后 13 枚字面进 PATH_RE，见上））、符号引用 125 处（3.62.43 轮 114→117，3.62.46 轮 117→118，3.62.48 轮 118→119；3.62.49、3.62.50 与 3.62.51 三轮复扫仍 119；3.62.52 轮 119→123、3.62.53 轮 123→124；3.62.54 轮复扫仍 124、3.62.55 轮 124→125、3.62.60 与 3.62.61 两轮复扫均仍 125、3.62.62 轮复扫仍 125——这一刀只改路径字面，没新增 `` `tax_模块.符号` `` 形引用）、编号指针 113 处（3.62.55 轮复扫仍 113；3.62.43 轮 98→100，3.62.44 轮 100→103，3.62.47 轮 103→105，步一直 21、节 79→84；3.62.48 轮复扫仍 105；3.62.49 轮 105→110、节 84→89；3.62.50、3.62.51 与 3.62.52 三轮复扫仍 110；3.62.53 轮 110→112、节 89→91；3.62.54 轮 112→113、节 91→92；3.62.60 与 3.62.61 两轮复扫均仍 113、3.62.62 轮复扫仍 113——迁移没新建小节）。3.62.44 这一刀只动 `npc-flk` 两份文档：NOTE 第二节新增「第四枚数组 sxrq：接口收但不筛」小节，把散在别处的「第二节／第五节」指称补齐，净差 2 枚节指针；SKILL 第三步那一行拆开 sxrq 与 gbrqYear，净差 1 枚节指针——path 与 sym 两枚计数本轮未变。3.62.43 轮与另一刀（微信那一路改走元宝入口）的逐枚归因照旧：`sogou/NOTE.md` 新增 `tests/test_source_defects.py` 两枚与 `tests/fixtures/msogou_dataisland_20261126.html` 两枚路径，给 `chinatax/NOTE.md` 新增 `tax_web_search.suggest_fgk` 一枚符号（第四节「联想」那行整段重写，节指针随之 22→23）；元宝那一刀重写 `wechat/NOTE.md`（路径 −5、符号 −3）、`wechat/SKILL.md`（路径 +2、符号 +3、节 +1），并给 `sogou/SKILL.md` 新增 `tax_wechat.yuanbao_gate`、`tax_sogou._sogou_gate` 两枚符号。净数是几刀相加的结果，不是某一刀的功劳。3.62.45 那一刀只动 `chinatax/NOTE.md`：第二节那张单发表添了一行 `likeDoc=0` 的当日读数、第四节「固定项」那一格里「界面实际渲染出的是哪一份本机没对过」那句换成源码级判据（现读 `getSearch.js` 的 `dataParms` 十九枚键与地址栏取参那一式）——新行不含新指针、那段引的是文件名字面，所以三枚计数一处未增。3.62.46 那一刀同样只动 `chinatax/NOTE.md`：第二节末新增「端点按 UA 字面量给 403 还是 200」小节，其中那一枚 `` `tax_web_search.HEADERS` `` 是本轮唯一新增的符号引用（117→118 净差 1；path 与编号指针两处未动）。3.62.47 那一刀动的是行业维（`--industry` 接进 `build_filters`），文档侧改 `chinatax/NOTE.md` 与 `chinatax/SKILL.md` 两份：NOTE 第三节末新增「行业那一维接进来时按页面控件给值域」小节并把第五节复测入口从六步加到七步（新加的那两行命令行是本轮 +2 处路径指针的来源，都是 `scripts/tax_web_search.py`）、`SKILL.md` 那一行改写把「仍未接」改成「已接」并新增一枚指向 NOTE 第三节的节指针（+1 节）；`commands.md` 不在语料里。符号引用本轮未变——`INDUSTRY_VALUES` 写在代码注释与命令行回显里，文档没按 `` `tax_模块.符号` `` 那形引用它。3.62.48 那一刀动的是中国税网的匹配域（`MATCH_POSITIONS` 加第五枚 `doc_number`→站点的 `subtitle=`，`find_by_doc_number` 先走窄档）：`ctaxnews/NOTE.md` 的 `paperID` 那一行整行重写、机制里点名版面页那条链在另一主机由 `scripts/engines/tax_paper.py` 负责（+1 路径），新增的「文号定位的窄档」小节按 `` `tax_ctax.find_by_doc_number` `` 那形引用了一枚符号（+1 符号），`ctaxnews/SKILL.md` 命令块新增 `--match doc_number` 那一行带出 `scripts/tax_ctax.py`（+1 路径）；编号指针未变——新小节用的是具名标题（「文号回站内定位与一稿多发」末）而不是「第X节」，`commands.md` 与主 `README.md` 不在语料里。3.62.49 那一刀动的是元宝通道（主路由 GET SSR 换成 POST next-page 三档阶梯）：`wechat/NOTE.md` 整篇重写为七节，旧版里重复出现的两枚 `tests/probe_rate_limit.py` 并成一份流程（−2 路径），新版新增「第一／二／六节」三枚自指（+3 节）；`wechat/SKILL.md` 按薄版重写，六节流程逐条点名（+2 节）；符号引用未变——两枚 `tax_wechat.*` 与 `tax_sogou.*` 的原名都还在册。3.62.50 那一刀只动元宝时间筛的语义（垂直档不执行 `sp.timeFilter`，改由本地按发布日期筛）：`wechat/NOTE.md` 第一节末条与第五、六节就地改写，`wechat/SKILL.md` 步骤 1 补一句、「不负责什么」补一条——两枚路径、三枚节指针、119 枚符号一处未增（本轮复扫 path 216／sym 119／sec 110 与 3.62.49 轮相同）。3.62.51 那一刀动的是税屋 WAF 的复用（`_pass_waf` 拆成 `_harvest_waf` 与进程内 `_waf_cache`）：`shui5/NOTE.md`「WAF 与凭据」节末补一段复用契约、`shui5/SKILL.md` 第二步补一句、`README.md` 税屋那格补一句、本文件新增那一行缺陷登记——`shui5` 两份文档里没新增路径指针、没新增 `` `tax_模块.符号` `` 引用、没新增「第X节」式编号（NOTE 那一节是具名标题「WAF 与凭据」，新段沿用同一个），故这一刀三枚计数一处未增。同日第二刀动的是税屋回链的页型（搜狗索引给税屋的回链有时是栏目分页清单页，读正文那路改成认页型后按标题回查一跳）：`shui5/NOTE.md` 缺陷登记新增第 9 条并把旧末条改号、节标题一句，`references/source_defects.md` 另起一行台账——这一刀路径 216→217（新增的就是第 9 条里那枚 `tests/test_tax_search.py::test_shui5_batch_read`），符号 119、编号 110 两处未动（第 9 条写在具名节「缺陷登记」里，没有「第X节」式自指）。3.62.52 那一刀动的是取数节奏（税屋站内清单缓存 + 搜狗预算按检索轮扣 + gather 轮内并发）：`sogou/NOTE.md` 第三节新增两段，按 `` `tax_模块.符号` `` 那形点名 `tax_aggregator.aggregate_search`、`tax_answer.gather`、`tax_related.collect_related` 三枚真符号（sym 119→122 的那三枚）；`shui5/NOTE.md` 缓存那段另引了一枚 `tax_fgk.py` 文件名形（宽松口径第 123 枚，用例按严格口径数时不计它，同一批严格口径是 111 处）；路径指针与编号指针两处未动——新增两段都写在具名节里，没有「第X节」式自指。3.62.53 那一刀（按 skill-creator 规范薄化母 SKILL.md：索引尾段、③ 四外层、⑤ 五条硬规矩、⑥ 四条模块线、⑧ 定级四段、⑨⑩⑪⑫ 各压一截，细节整块摘进 `commands.md`、`evidence_grading.md`、`out_of_library_layers.md` 与两份站点 NOTE）语料内只动两份 NOTE，三枚计数各涨这两份的量：`ctaxnews/NOTE.md` 补「同一篇稿在两端各有一个副标题」那段点名 `search_source/netpaper/NOTE.md`（+1 路径）并自指「第四节」（+1 编号）；`netpaper/NOTE.md` 补「`_status` 是四档不是一档」那小节引了 `tax_paper.fetch_edition`（+1 符号）并自指「第五节」（+1 编号）。母 SKILL.md 被摘掉的指针（路径 −2、符号 −7）与薄化时补写的那四枚 references 都不进这三枚数——守卫语料只扫 `search_source/*/*.md` 与 `subskills/*/*.md` 两级目录（L91 那句「只扫两级」是本轮薄化的安全边界：往 references 搬内容不会动摇指针计数，反过来也说明薄化绝不能靠删 references 减体量）。3.62.54 那一轮只动 `netpaper/NOTE.md` 一份：第三节改口时新增一段写期次清单，点名 `scripts/engines/tax_paper.py` 四枚符号（+1 路径）并自指「第三节」（+1 编号）；第五节复测入口加了两行命令与一枚 curl 址。检索接口的死法读数（TLS 掐断→TCP 不通）只改了已有句子的措辞，不添新指针——上一轮判读「期次清单有」推翻了本文件 L116 「无版面清单 API」那句，这一轮把两处旧句同轮改口并登记于此。3.62.55 轮那 +1 出在 `search_source/szse-lawrules/NOTE.md`：11-30 那节改口时点名了 `tax_browser.BrowserSession`（浏览器路降为兜底后仍要写明入口），路径与编号两枚数不变——该节只加了一段散文，没新增文件路径也没新建小节。
这三枚数在本文件里各有一条用例下限盯着，检查规则一旦漏抓（正则被改窄、语料被改空）
就会报红，而不是安静地少查。

每条检查都自带 `test_mutation_*` 自检：往内存副本里注入对应的破坏（把第七步那句
改写成「按 ⑧ 定级层归档」、把 NOTE 里被「第三节」指到的那节序号换成 `## 柒、`、把
`**第四步` 改名、把脚本名拼错一位、符号名加个 `_v2`），确认判据真的会报红。
判据不报红就等于没有。
"""

import ast
import importlib
import json
import hashlib
import re
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
# 3.62.24 起这一层查两个根：search_source/ 是按搜索源分的（十一源各一份），
# subskills/ 只剩业务专题（R&D-Expenses、tax-preference）。分开放是因为两者回答的
# 问题不同——一个说"去哪取数"，一个说"这类业务怎么办"；混在 subskills 里时，
# 读者分不清 ctaxnews 与 tax-preference 是同一类东西。
SEARCH_SOURCE = ROOT / "search_source"
SUBSKILLS = ROOT / "subskills"
DOC_ROOTS = (SEARCH_SOURCE, SUBSKILLS)

# 上游镜像件：结构与措辞由站点定，第 1 项（工作流小节）对它豁免
MIRROR_DOCS = {"chenyiwei-bbs"}

# 内容已并入 SKILL.md（目录结构 + 部署约束）与各资产 README 的技能：不强制 NOTE.md
NO_NOTE_DOCS = {"R&D-Expenses"}

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯"
LOCAL_CIRCLED_MAX = 4            # 文内自数只到 ④；⑤ 起算主技能私有编号
NUM = "一二三四五六七八九十"

PATH_RE = re.compile(r"(?:references|scripts|tests|frontend|search_source|subskills|eval)"
                     r"/[A-Za-z0-9_./*-]+[A-Za-z0-9_./*-]")
SYM_RE = re.compile(r"`(tax_[a-z_]+)\.([A-Za-z_][A-Za-z0-9_]*)`")
SEC_RE = re.compile(r"第([" + NUM + r"]+)(步|节)")
MD_RE = re.compile(r"(?:references|tests|frontend|search_source|subskills|eval)/"
                   r"[A-Za-z0-9_./*-]+\.md|(?:NOTE|SKILL)\.md")
KNOWN_EXT = (".py", ".md", ".html", ".json", ".js", ".txt", ".csv", ".yaml", ".yml")

MIN_PATH_POINTERS = 100
MIN_SYMBOL_REFS = 40
MIN_SECTION_POINTERS = 40


def docs():
    """两个根下的全部文档：search_source/*/*.md + subskills/*/*.md。"""
    return sorted(p for base in DOC_ROOTS for p in base.glob("*/*.md"))


def subskill_dirs():
    return [p for base in DOC_ROOTS for p in sorted(base.iterdir()) if p.is_dir()]


def doc_dir(name):
    """按目录名找它现在住在哪个根下（迁移过的在 search_source，专题的在 subskills）。

    写死一个根的话，哪天再把某源挪回去，用例只会报"目录不存在"这种与病因无关的红。
    """
    for base in DOC_ROOTS:
        q = base / name
        if q.is_dir():
            return q
    raise AssertionError("两个根下都没有 %s/" % name)


def line_no(text, idx):
    return text[:idx].count("\n") + 1


# ── 1 两份文档齐全 ───────────────────────────────────────────

def bundle_gaps(dirs, skill_texts):
    """缺文件与缺「## 工作流」的目录名。skill_texts: {目录名: SKILL.md 文本或 None}。"""
    gaps = []
    for d in dirs:
        if not (d / "SKILL.md").exists():
            gaps.append(f"{d.name}: 缺 SKILL.md")
        if d.name not in NO_NOTE_DOCS and not (d / "NOTE.md").exists():
            gaps.append(f"{d.name}: 缺 NOTE.md")
        if d.name in MIRROR_DOCS:
            continue
        t = skill_texts.get(d.name)
        if t is not None and not re.search(r"(?m)^##\s+.*工作流\s*$", t):
            gaps.append(f"{d.name}: SKILL.md 没有 ## 工作流 这一节")
    return gaps


class TestBundleComplete(unittest.TestCase):
    def test_every_subskill_has_both_docs_and_a_workflow(self):
        dirs = subskill_dirs()
        self.assertTrue(dirs, "两个根下一个目录都没有，语料空了")
        texts = {}
        for d in dirs:
            f = d / "SKILL.md"
            texts[d.name] = f.read_text(encoding="utf-8") if f.exists() else None
        self.assertEqual(bundle_gaps(dirs, texts), [])

    def test_mutation_workflow_heading_renamed_is_caught(self):
        dirs = subskill_dirs()
        victim = next(d for d in dirs if d.name not in MIRROR_DOCS)
        t = (victim / "SKILL.md").read_text(encoding="utf-8").replace(
            "## 工作流", "## 做事顺序", 1)
        self.assertIn(victim.name, " ".join(
            bundle_gaps(dirs, {d.name: (t if d == victim else
                                        (d / "SKILL.md").read_text(encoding="utf-8"))
                               for d in dirs})))

    def test_mirror_exemption_is_named_and_small(self):
        """豁免名单只在真有必要时用，且被豁免的目录其余四项照查。"""
        self.assertIn("chenyiwei-bbs", MIRROR_DOCS)
        self.assertLessEqual(len(MIRROR_DOCS), 2)
        for name in MIRROR_DOCS:
            self.assertTrue((doc_dir(name) / "SKILL.md").exists())


# ── 2 不引用主技能私有编号 ───────────────────────────────────

def parent_number_hits(text):
    """返回 (行号, 圈号) 列表：⑤ 及以上，即主技能那条 13 步线的私有编号。"""
    out = []
    for m in re.finditer("[" + CIRCLED + "]", text):
        if CIRCLED.index(m.group(0)) >= LOCAL_CIRCLED_MAX:
            out.append((line_no(text, m.start()), m.group(0)))
    return out


class TestNoParentStepNumbers(unittest.TestCase):
    def test_subskill_docs_stay_off_the_parent_numbering(self):
        bad = [(str(p.relative_to(ROOT)), hit) for p in docs()
               for hit in parent_number_hits(p.read_text(encoding="utf-8"))]
        self.assertEqual(bad, [], f"子技能文档里出现主技能私有编号：{bad}")

    def test_the_corpus_actually_uses_local_circled_numbers(self):
        """①–④ 确实在用（文内自数），否则第 2 项是在防一件不存在的事。"""
        used = sum(1 for p in docs()
                   for m in re.finditer("[①②③④]", p.read_text(encoding="utf-8")))
        self.assertGreaterEqual(used, 10, f"语料里 ①–④ 只有 {used} 处，规则可能已空转")

    def test_mutation_parent_step_pointer_is_caught(self):
        p = doc_dir("chinatax") / "SKILL.md"
        text = p.read_text(encoding="utf-8")
        anchor = "定级层按 `status`／`effect_level` 归档"
        self.assertIn(anchor, text, "注入点不在这份文档里，先改注入锚")
        broken = text.replace(anchor, "按 ⑧ 定级层归档", 1)
        self.assertTrue(parent_number_hits(broken), "改写成「按 ⑧ 定级」这种指针没被查出来")
        self.assertEqual(parent_number_hits(text), [], "原文本身就该是零命中")


# ── 3 路径指针存在 ──────────────────────────────────────────

def token_paths(token):
    """一个路径指针的候选写法：原样、去掉尾部 `.符号名`、目录尾斜杠去掉。"""
    out, t = [], token.strip("/")
    for _ in range(4):
        out.append(t)
        seg = t.rsplit("/", 1)[-1]
        if "." in seg and not seg.endswith(KNOWN_EXT):
            t = t.rsplit(".", 1)[0]
            out.append(t)
            continue
        break
    return out


def path_resolves(token, sdir):
    for cand in token_paths(token):
        if "*" in cand:
            if any(list(Path(base).glob(cand)) for base in (sdir, ROOT)):
                return True
            continue
        for base in (sdir, ROOT):
            q = Path(base) / cand
            if q.exists() or q.with_suffix(".py").exists():
                return True
    return False


def path_gaps(pairs):
    """pairs: [(相对路径, 子技能目录, 文本)]。返回 [(文件, 行号, 指针)]。"""
    return [(rel, line_no(text, m.start()), m.group(0))
            for rel, sdir, text in pairs
            for m in PATH_RE.finditer(text)
            if not path_resolves(m.group(0), sdir)]


class TestPathPointers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pairs = [(str(p.relative_to(ROOT)), p.parent, p.read_text(encoding="utf-8"))
                     for p in docs()]

    def test_counted_pointer_volume_is_still_there(self):
        n = sum(len(PATH_RE.findall(t)) for _r, _s, t in self.pairs)
        self.assertGreaterEqual(n, MIN_PATH_POINTERS,
                                f"路径指针只有 {n} 处，低于登记口径 {MIN_PATH_POINTERS}："
                                f"要么文档被清空，要么提取正则改窄了")

    def test_every_repo_path_pointer_lands(self):
        self.assertEqual(path_gaps(self.pairs), [])

    def test_local_references_directory_counts_as_resolved(self):
        """R&D-Expenses 自带 references/，指针先按子技能目录解——这条钉住
        两解法的优先级，否则删掉本地那份会被读成断链。"""
        sdir = doc_dir("R&D-Expenses")
        self.assertTrue((sdir / "references").is_dir())
        self.assertTrue(path_resolves("references/rd-mgmt-methodology.md", sdir))

    def test_mutation_bogus_script_name_is_caught(self):
        broken = [("search_source/chinatax/SKILL.md", doc_dir("chinatax"),
                   "入口在 `scripts/tax_web_searchx.py`")]
        gaps = path_gaps(broken)
        self.assertEqual([g[2] for g in gaps], ["scripts/tax_web_searchx.py"],
                         "拼错的脚本名没被查出来")

    def test_mutation_dropped_local_reference_file_is_caught(self):
        sdir = doc_dir("R&D-Expenses")
        real = path_resolves("references/rd-mgmt-methodology.md", sdir)
        ghost = path_resolves("references/rd-mgmt-methodologx.md", sdir)
        self.assertTrue(real)
        self.assertFalse(ghost, "子技能本地 references/ 里不存在的文件被放过了")


# ── 4 「第X步／第X节」指针落地 ───────────────────────────────

def named_md_target(pre, own_path):
    """紧邻前 40 字里最后一个 .md 文件名 → 目标文件；解不到回 None。"""
    hits = list(MD_RE.finditer(pre))
    if not hits:
        return None
    tok = hits[-1].group(0)
    if tok in ("NOTE.md", "SKILL.md"):
        if tok == "SKILL.md" and ("母技能" in pre or "主技能" in pre):
            return ROOT / "SKILL.md"
        return own_path.parent / tok
    for base in (own_path.parent, ROOT):
        q = Path(base) / tok
        if q.exists():
            return q
    return "MISSING"


def marker_exists(text, num, kind):
    if kind == "步":
        return f"**第{num}步" in text
    return bool(re.search(r"(?m)^#{2,4}\s*" + num + "、", text)) or \
        bool(re.search(r"(?m)^#{2,4}\s*第" + num + "节", text))


def section_pointers(text, own_path):
    """[(行号, 原文, [候选目标文件])] —— 定义行（标题、`**第X步`）不算指针。"""
    out = []
    for m in SEC_RE.finditer(text):
        line_start = text.rfind("\n", 0, m.start()) + 1
        if text[line_start:m.start()].lstrip().startswith("#"):
            continue
        if text[max(0, m.start() - 2):m.start()] == "**":
            continue
        pre = text[max(0, m.start() - 40):m.start()]
        kind = m.group(2)
        tgt = named_md_target(pre, own_path)
        if tgt == "MISSING":
            cands = [Path("〈不存在〉")]
        elif tgt is not None:
            cands = [tgt]
        else:
            cands = [own_path, own_path.parent / "SKILL.md", own_path.parent / "NOTE.md"]
        out.append((line_no(text, m.start()), m.group(0), cands, kind, m.group(1)))
    return out


def section_gaps(pairs, overrides=None):
    """pairs: [(相对路径, 文件 Path, 文本)]；overrides: {Path: 文本} 供变异用。

    候选目标文件先查 overrides，再落盘读——不然在内存里改坏的 NOTE.md，指针那一路
    仍从盘上读到原版，变异注入等于没注入。
    """
    overrides = overrides or {}

    def read(q):
        return overrides.get(q, q.read_text(encoding="utf-8"))

    gaps = []
    for rel, p, text in pairs:
        for ln, raw, cands, kind, num in section_pointers(text, p):
            if not any(c.exists() and marker_exists(read(c), num, kind) for c in cands):
                gaps.append((rel, ln, raw, [str(c) for c in cands]))
    return gaps


class TestSectionPointers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pairs = [(str(p.relative_to(ROOT)), p, p.read_text(encoding="utf-8"))
                     for p in docs()]

    def test_counted_pointer_volume_is_still_there(self):
        n = sum(len(section_pointers(t, p)) for _r, p, t in self.pairs)
        self.assertGreaterEqual(n, MIN_SECTION_POINTERS,
                                f"编号指针只有 {n} 处，低于登记口径 {MIN_SECTION_POINTERS}："
                                f"要么提取正则改窄了，要么指针被删空")

    def test_every_numbered_pointer_lands(self):
        self.assertEqual(section_gaps(self.pairs), [])

    def test_two_numbering_conventions_are_both_in_use(self):
        """步与节各有一套定义形态；某一套消失说明规则在查一件不存在的事。"""
        kinds = {k for _r, p, t in self.pairs for _l, _raw, _c, k, _n in section_pointers(t, p)}
        self.assertEqual(kinds, {"步", "节"}, f"本轮只解出 {kinds} 一种编号")

    def test_mutation_renumbered_note_section_is_caught(self):
        """注入锚选被指针指到的那一节。`chinatax/SKILL.md` 里指 NOTE 的是「第三节」
        与「第四节」，「第二节」没人指——改它报不出红，只能证明用例在查一件不存在的事。"""
        p = doc_dir("chinatax") / "NOTE.md"
        skill = doc_dir("chinatax") / "SKILL.md"
        pairs = [("search_source/chinatax/SKILL.md", skill, skill.read_text(encoding="utf-8")),
                 ("search_source/chinatax/NOTE.md", p, p.read_text(encoding="utf-8"))]
        self.assertEqual(section_gaps(pairs), [], "对照：未破坏时这一路本来全落地")
        anchor = "## 三、search5 的值域"
        self.assertIn(anchor, p.read_text(encoding="utf-8"), "注入点不在 NOTE 里，先改注入锚")
        broken = p.read_text(encoding="utf-8").replace(anchor, "## 柒、search5 的值域", 1)
        hit = [g for g in section_gaps(pairs, overrides={p: broken})
               if g[0].endswith("SKILL.md") and g[2] == "第三节"]
        self.assertTrue(hit, "NOTE 那节的序号改了名，SKILL 里指它的「第三节」却没报红")

    def test_mutation_renamed_step_marker_is_caught(self):
        p = doc_dir("npc-flk") / "SKILL.md"
        text = p.read_text(encoding="utf-8")
        self.assertIn("**第四步 分类编号", text, "注入点不在这份文档里，先改注入锚")
        broken = text.replace("**第四步 分类编号", "**丁四步 分类编号", 1)
        pairs = [("search_source/npc-flk/SKILL.md", p, broken)]
        gaps = section_gaps(pairs, overrides={p: broken})
        self.assertTrue(any(g[2] == "第四步" for g in gaps),
                        f"步定义改名之后指它的「第四步」没被报红：{gaps}")
        self.assertEqual(section_gaps([("search_source/npc-flk/SKILL.md", p, text)]), [],
                         "对照：原文这一路本来全落地")


# ── 5 代码符号可核对 ────────────────────────────────────────

def symbol_gaps(pairs, modules):
    """pairs: [(相对路径, 文本)]；modules: {模块名: 模块对象或 None}。"""
    gaps = []
    for rel, text in pairs:
        for m in SYM_RE.finditer(text):
            mod, sym = m.group(1), m.group(2)
            if sym == "py":          # `tax_x.py` 这种是文件名写法，不是符号
                continue
            obj = modules.get(mod)
            if obj is None or not hasattr(obj, sym):
                gaps.append((rel, line_no(text, m.start()), m.group(0)))
    return gaps


for _n in ("core", "engines", "service"):
    _p = Path(__file__).resolve().parent.parent / "scripts" / _n
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

class TestSymbolRefs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "scripts"))
        # 3.66.0：源专属脚本（tax_ctax 等）住在 search_source/<源>/，符号引用要
        # 能 import 才算落地——口径同 tax_srcpath.source_dirs()：只挂真放了 .py 的。
        _src = ROOT / "search_source"
        if _src.is_dir():
            for _d in sorted(_src.glob("*/")):
                if _d.is_dir() and any(_d.glob("*.py")):
                    sys.path.insert(0, str(_d))
        cls.pairs = [(str(p.relative_to(ROOT)), p.read_text(encoding="utf-8"))
                     for p in docs()]
        names = {m.group(1) for _r, t in cls.pairs for m in SYM_RE.finditer(t)
                 if m.group(2) != "py"}
        cls.modules = {}
        for n in names:
            try:
                cls.modules[n] = importlib.import_module(n)
            except Exception:  # noqa: BLE001 模块取不到本身就是缺口，交给下面那条用例
                cls.modules[n] = None

    def test_counted_pointer_volume_is_still_there(self):
        n = sum(1 for _r, t in self.pairs for m in SYM_RE.finditer(t) if m.group(2) != "py")
        self.assertGreaterEqual(n, MIN_SYMBOL_REFS,
                                f"符号引用只有 {n} 处，低于登记口径 {MIN_SYMBOL_REFS}")

    def test_every_named_symbol_exists_on_the_module(self):
        self.assertEqual(symbol_gaps(self.pairs, self.modules), [])

    def test_missing_module_is_a_gap_not_a_skip(self):
        broken = [("search_source/npc-flk/SKILL.md", "见 `tax_npc_flk.search_npc`")]
        self.assertEqual([g[2] for g in symbol_gaps(broken, {"tax_npc_flk": None})],
                         ["`tax_npc_flk.search_npc`"], "取不到的模块被放过了")

    def test_mutation_renamed_symbol_is_caught(self):
        doc = doc_dir("chinatax") / "SKILL.md"
        pairs = [(doc.relative_to(ROOT).as_posix(), doc.read_text(encoding="utf-8"))]
        self.assertEqual(symbol_gaps(pairs, self.modules), [], "对照：原文本来全落地")
        text = pairs[0][1].replace("`tax_web_search.search_chinatax`",
                                   "`tax_web_search.search_chinatax_v2`", 1)
        self.assertNotEqual(pairs[0][1], text, "注入点没落进文本")
        hit = symbol_gaps([(pairs[0][0], text)], self.modules)
        self.assertEqual([g[2] for g in hit], ["`tax_web_search.search_chinatax_v2`"],
                         f"改名的符号没被报红：{hit}")

    def test_py_filename_form_is_not_read_as_a_symbol(self):
        """`tax_search.py` 里 group(2) 是 "py"，那是文件名不是属性名。"""
        self.assertTrue(SYM_RE.search("`tax_search.py`"))
        self.assertEqual(symbol_gaps([("x.md", "见 `tax_search.py`")],
                                     {"tax_search": self.modules.get("tax_search")}), [])


# ── 6 子技能自己声明的文件哈希可核对 ────────────────────────

# 子技能 NOTE 的「收录来源」表里会写一行文件哈希，读者拿它判断"盘上这份脚本还是不是
# 文档描述的那一份"。这一行一旦没人复算，就会长期停在旧值上：2026-11-26 实测
# `maodocs/NOTE.md` 声明的 `0de9f8a6…` 与盘上 `b8e54c49…` 对不上已经一个多月
# （中途 `4ecd192` 改过 maodocs.py 一句 WAF 文案，声明没跟着换），而文档读起来毫无异常。
# 这一层只问"声明与盘上是否同源"，不问脚本内容对不对。
HEX64_RE = re.compile(r"\b[0-9a-f]{64}\b")
BACKTICK_TOKEN_RE = re.compile(r"`([^`]+)`")


def declared_hashes(text):
    """从一份 NOTE 的表格里解出 [(声明值, 目标文件名, 行号)]。

    两种写法都认：

      | `maodocs.py` SHA-256 | `<64 位>`（…） |
      | SHA-256 | `<64 位>` |          ← 目标名取上面「文件」那一行

    正文里讲 SHA-256 的句子不算（只认以 `|` 开头的表格行），否则 maodocs 末尾那段
    「NOTE 声明的 `*.py` SHA-256 必须等于盘上现算」会被当成一条声明。
    """
    out = []
    named = None
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        head = cells[0]
        if "SHA-256" not in head and "SHA256" not in head:
            if head in ("文件", "本目录文件"):
                toks = BACKTICK_TOKEN_RE.findall(cells[1])
                named = toks[0] if toks else None
            continue
        toks = [t for t in BACKTICK_TOKEN_RE.findall(head) if "." in t]
        target = toks[0] if toks else named
        m = HEX64_RE.search(cells[1])
        if target and m:
            out.append((m.group(0), target, i))
    return out


def hash_gaps(pairs, overrides=None):
    """pairs: [(相对路径, NOTE 的 Path, 文本)]；overrides: {相对路径: 文本} 供变异用。"""
    overrides = overrides or {}
    gaps = []
    for rel, p, text in pairs:
        for value, name, ln in declared_hashes(text):
            f = p.parent / name
            if not f.exists():
                gaps.append(f"{rel}:{ln} 声明了 {name} 的哈希，但该文件不存在")
                continue
            if name in overrides:
                disk = hashlib.sha256(overrides[name].encode("utf-8")).hexdigest()
            else:
                disk = hashlib.sha256(f.read_bytes()).hexdigest()
            if disk != value:
                gaps.append(f"{rel}:{ln} 声明 {name} 是 {value[:12]}…，盘上是 {disk[:12]}…")
    return gaps


class TestDeclaredFileHashes(unittest.TestCase):
    """NOTE 声明的哈希要与盘上现算一致；不一致时要么改脚本要么改声明，不能两头都不动。"""

    @classmethod
    def setUpClass(cls):
        cls.pairs = [(str(p.relative_to(ROOT)), p, p.read_text(encoding="utf-8"))
                     for p in docs() if p.name == "NOTE.md"]

    def test_every_declared_hash_matches_the_file_on_disk(self):
        self.assertEqual(hash_gaps(self.pairs), [])

    def test_the_three_known_declarations_are_all_parsed(self):
        """语料里到底声明了几枚，用例自己得数得出来——一枚都解不到时这条会红，
        否则「全部对得上」只是因为什么都没查。"""
        got = {(p.parent.name, name) for _r, p, t in self.pairs
               for _v, name, _l in declared_hashes(t)}
        self.assertIn(("maodocs", "maodocs.py"), got)
        self.assertIn(("szse-lawrules", "szse.py"), got)
        self.assertIn(("chenyiwei-bbs", "SKILL.md"), got)

    def test_mutation_stale_declaration_is_caught(self):
        """把 maodocs 那行换回 2026-09-29 的旧值（真发生过的漂移），必须报红。"""
        target = next((r, p, t) for r, p, t in self.pairs if p.parent.name == "maodocs")
        stale = target[2].replace(
            hashlib.sha256((target[1].parent / "maodocs.py").read_bytes()).hexdigest(),
            "0de9f8a6ad6c494d6db6274cf573198399f295b3b948751b70cda4d4b6826a34", 1)
        self.assertNotEqual(stale, target[2], "声明行里已经是旧值了，注入点要先重选")
        gaps = hash_gaps([(target[0], target[1], stale)])
        self.assertTrue(any("maodocs.py" in g for g in gaps), f"旧哈希没被报红：{gaps}")

    def test_mutation_missing_target_file_is_a_gap_not_a_skip(self):
        broken = [("x/NOTE.md", doc_dir("maodocs"),
                   "| `nope.py` SHA-256 | `"
                   + "a" * 64 + "` |")]
        self.assertEqual(len(hash_gaps(broken)), 1)


class TestSzseRenderedAnchors(unittest.TestCase):
    """深交所业务规则页直连只回模板：模板分支里的占位锚不得当成规则条目。

    现场证据（2026-11-26，`.tmp-inspect/szse-stock-direct.html`，30674 字节）：
    `rule/stock/trade/index.html` 直连取回三枚 `art-list-link`——一枚在 HTML 注释里、
    两枚躺在 EJS 模板的 `<% if …%>` 与 `<%}else%>` 两个分支里。`_strip_comments` 只挡
    得住注释那一枚，另外两枚会被解成
    `title='<%=replaceTitle(item.doctitle)%>'` 的假条目。`general`/`bond` 同形。
    这不是"少收几条"，是**假条目静默进索引**：浏览器起了但 JS 没跑完时
    `_enumerate_browser` 拿到模板本身、items 非空 ⇒ 既不报错也不收尾。
    """

    # 照存档页抄下来的那三段（分支一 / 分支二 / 注释），顺序与原文一致
    TEMPLATE = (
        '<div class="title">\n'
        "<%if(!(item.doctype== 'html' || item.doctype== 'pdf') && "
        "item.doctype !== 'link'){%>\n"
        '  <a class="ellipsis art-list-link" href="<%=item.docpuburl%>" '
        'title="<%=replaceTitle(item.doctitle)%>" target="_self">\n'
        "<%}else{%>\n"
        '  <a class="ellipsis art-list-link" href="<%=item.docpuburl%>" '
        'title="<%=replaceTitle(item.doctitle)%>" target="_blank">\n'
        "<%}%>\n"
        '  <!-- <a class="ellipsis art-list-link" href="<%=item.docpuburl%>" '
        'title="<%=replaceTitle(item.doctitle)%>" target="_blank"> -->\n'
        "</div>\n"
    )

    RENDERED = (
        '<div class="list">\n'
        '  <a class="ellipsis art-list-link" '
        'href="/www/lawrules/rule/stock/trade/t20260101_12345.html" '
        'title="深圳证券交易所股票上市规则（2025 年修订）" target="_self">\n'
        '  <span class="time">2026-01-01</span>\n'
        "</div>\n"
    )

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(doc_dir("szse-lawrules")))
        import szse as mod
        cls.szse = mod

    def test_the_fixture_really_has_three_anchors(self):
        """桩得先证明自己是那个形状：三枚锚、剔注释后还剩两枚。"""
        self.assertEqual(self.TEMPLATE.count("art-list-link"), 3)
        self.assertEqual(self.szse._strip_comments(self.TEMPLATE).count("art-list-link"), 2,
                         "剔注释之后仍应是两枚（注释那一枚被剔掉）")

    def test_template_branches_yield_no_items(self):
        self.assertEqual(self.szse._parse_rendered(self.TEMPLATE), [])

    def test_rendered_page_still_parses_with_its_date(self):
        got = self.szse._parse_rendered(self.RENDERED)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["date"], "2026-01-01")
        self.assertTrue(got[0]["title"].startswith("深圳证券交易所股票上市规则"))

    def test_placeholder_is_dropped_without_touching_real_rows(self):
        """同一页里既真有渲染条目又有占位锚时，只丢占位锚。"""
        mixed = self.RENDERED + self.TEMPLATE
        got = self.szse._parse_rendered(mixed)
        self.assertEqual([r["title"] for r in got], ["深圳证券交易所股票上市规则（2025 年修订）"])


class TestBrowserChannelPaging(unittest.TestCase):
    """浏览器通道的页码收尾：只认站点自己写的那个数（2026-11-26 实测）。

    实测在 `rule/stock/trade/index.html` 等 11 枚通道页上，分页那行渲染成
    `当前第<span class="num-cur">1</span>页&nbsp;&nbsp;共<span
    class="num-all">1</span>页`：既没有连续的「共 1 页」文本（旧的 `_PAGES`
    匹配不到），第二屏地址 `index_1.html` 也压根不存在（静态 404、浏览器里
    是 128738 字节的错误页）。当时每枚通道都要白发一次错误页请求。
    """

    ROW = ('  <a class="ellipsis art-list-link" '
           'href="/www/lawrules/rule/stock/trade/t2026010{i}_1234{i}.html" '
           'title="业务规则第{i}条" target="_self">\n'
           '  <span class="time">2026-01-0{i}</span>\n')

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(doc_dir("szse-lawrules")))
        import szse as mod
        cls.szse = mod

    def page(self, total, idx=0):
        """造一枚渲染后的页面：一条条目 + 站点自报的页数（照实测 DOM 形状）。"""
        head = '<div class="list">' + self.ROW.format(i=idx + 1) + '</div>'
        nav = ('<div class="current-page">当前第'
               '<span class="num-cur">' + str(idx + 1) + '</span>页'
               '&nbsp;&nbsp;共<span class="num-all">' + str(total) + '</span>页</div>')
        return head + nav

    def test_the_paginator_text_defeats_the_legacy_regex(self):
        """旧锚认不出这行文本 —— 所以才需要第二枚页码锚。"""
        html = self.page(1)
        self.assertIsNone(self.szse._PAGES.search(html))
        self.assertEqual(self.szse._PAGES_R.search(html).group(1), "1")

    def test_one_page_site_makes_exactly_one_request(self):
        calls = []

        class Sess:
            def read_html(self, url):
                calls.append(url)
                return self.sz_page

        s = Sess()
        s.sz_page = self.page(1)
        got = self.szse._enumerate_browser("rule/stock/trade/index.html", s, 40)
        self.assertEqual(len(got), 1)
        self.assertEqual(len(calls), 1, "站点自报共 1 页时不该再猜第二屏地址：%s" % calls)
        self.assertNotIn("index_1.html", calls[0])

    def test_reported_page_count_is_honoured(self):
        """自报 3 页就取到第 3 屏为止，不多发。"""
        calls = []

        class Sess:
            def read_html(self, url):
                calls.append(url)
                return self.page_for(len(calls) - 1)

        s = Sess()
        s.page_for = lambda i: self.page(3, i)
        got = self.szse._enumerate_browser("rule/stock/trade/index.html", s, 40)
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(got), 3)

    def test_empty_second_page_still_stops_cleanly(self):
        """站点没写页数时，退回到旧行为：第二屏空就停，不报错也不越界。"""
        calls = []
        row = self.ROW.format(i=1)

        class Sess:
            def read_html(self, url):
                calls.append(url)
                if len(calls) == 1:
                    return '<div class="list">' + row + '</div>'
                return '<html><body>错误页</body></html>'

        got = self.szse._enumerate_browser("rule/stock/trade/index.html", Sess(), 40)
        self.assertEqual(len(got), 1)
        self.assertEqual(len(calls), 2)


# ── 7 上游镜像件的声明要有当日读数背书 ──────────────────────

# chenyiwei-bbs 那份 NOTE 长期写着「与上游字节一致，未作任何改写」，而本仓库没有任何
# 可复跑的东西量过上游：上面第 6 层哈希守卫只核对「盘上这份 == NOTE 声明的那串」。
# 2026-11-26 第一次量，上游那份只剩 7 枚端点（盘上 13 枚）、逐行不同 305 行，而且
# 盘上表里的 /api/public/related 今天回 410——照 NOTE 旧教的 `curl -o` 直接覆盖会把
# 一份更全的文档换成一份更旧的。这一层不问上游对不对，只问「这句声明有没有当日的
# 读数撑着」：没有日期的句子等于没量过。
MIRROR_DIR = SEARCH_SOURCE / "chenyiwei-bbs"
DATE_RE = re.compile(r"20\d\d-\d\d-\d\d")


def calibration_rows(text):
    """实测校正那张表的数据行（带粗体首格的那些），表头与分隔行不算。"""
    body = text.split("## 实测校正", 1)
    assert len(body) == 2, "NOTE 里没有「实测校正」那一节"
    rows = []
    for ln in body[1].split("## 主线里的唯一入口", 1)[0].splitlines():
        s = ln.strip()
        if not s.startswith("|") or s.count("|") < 4:
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if "**" in cells[0]:
            rows.append(ln)
    return rows


def probe_plan(path):
    """从探针源码里解出端点清单与请求上限（不发请求，纯静态读）。"""
    plan = cap = None
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign):
            name = getattr(node.targets[0], "id", "")
            if name == "ENDPOINT_PROBES":
                plan = ast.literal_eval(node.value)
            elif name == "MAX_REQUESTS":
                cap = ast.literal_eval(node.value)
    return plan, cap


def probe_extra_shots(path):
    """探针在端点清单之外固定发几发（上游镜像件、介绍页）。

    从 main() 里那行 `total = N + len(ENDPOINT_PROBES)` 解，不写死——2026-11-30
    介绍页进探针时这里跟着变成 2，写死的尺会漏掉那一发。
    """
    m = re.search(r"total\s*=\s*(\d+)\s*\+\s*len\(ENDPOINT_PROBES\)",
                  path.read_text(encoding="utf-8"))
    return int(m.group(1)) if m else 1


def probe_symbols(path):
    """探针里模块级定义的常量名与函数名（按 ast 解，不按字面子串搜）。

    为什么要 ast：只搜字面的话，把 `INTRO_PATH = …` 改名成 `INTRO_PATH_REMOVED = …`
    仍然"含 INTRO_PATH"，尺照样绿——而那发实际已经发不出去了。
    """
    names = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign):
            for tg in node.targets:
                if isinstance(tg, ast.Name):
                    names.add(tg.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
    return names


class TestSzseApiChannel(unittest.TestCase):
    """深交所业务规则通道改走站内列表接口（3.62.55 翻案那轮的尺）。

    现场证据（2026-11-30，`.tmp-inspect/probe55szse1.py`–`probe55szse9.py` 与
    `szse-rev.json`）：通道页自己 POST `http://www.szse.cn/api/search/content`，
    栏目码写死在页面 HTML 的 `currentMenuId:'…'` 里；JSON 体直接 400（只有
    表单体收）；`docpubtime` 是 epoch 毫秒。旧文档写的是「这类需浏览器渲染、
    没有可另走的列表接口」——那句从没被量过，是把一处探测失败当成了接口面没有。
    """

    PAGE = "<script>var currentMenuId:'szserulesStockTrade_news';</script>"
    # 真条目形状照 2026-11-30 的响应体裁剪（字段名一个没改）
    ITEM = ('{{"id":{i},"doctitle":"\u4ea4\u6613\u89c4\u5219 {i}",'
            '"docpuburl":"/lawrules/rule/trade/current/t20260424_{i}.html",'
            '"docpubtime":1745510400000,'
            '"chnlcode":"szserulesStockTrade_news",'
            '"navigation":"\u672c\u6240\u4e1a\u52a1\u89c4\u5219-'
            '\u80a1\u7968\u7c7b-\u4ea4\u6613"}}')

    def setUp(self):
        sys.path.insert(0, str(doc_dir("szse-lawrules")))
        import szse as mod
        self.szse = mod
        self.saved = (mod._get_retry, mod._post_json, mod.CATEGORIES,
                      mod._enumerate_api, mod._enumerate_browser,
                      mod._browser_session)

    def tearDown(self):
        m = self.szse
        (m._get_retry, m._post_json, m.CATEGORIES, m._enumerate_api,
         m._enumerate_browser, m._browser_session) = self.saved

    def _stub(self, sizes, total=None):
        """sizes＝每页回几条；翻过最后一篇回空，模拟按 totalSize 收尾。"""
        got = {"post": [], "get": 0}
        box = {"page": 0}

        def fake_get(url, tries=4):
            got["get"] += 1
            return self.PAGE

        def fake_post(url, pairs, referer=""):
            got["post"].append(dict(pairs))
            k = box["page"]
            box["page"] += 1
            n = sizes[k] if k < len(sizes) else 0
            tot = total if total is not None else sum(sizes)
            rows = ",".join(self.ITEM.format(i=k * 100 + q) for q in range(n))
            # 生产里 data 解出来就是 list，桩要给同形（真接口那发是 JSON 文本）
            return {"totalSize": tot, "data": json.loads("[" + rows + "]")}

        self.szse._get_retry = fake_get
        self.szse._post_json = fake_post
        return got

    def test_the_column_code_comes_from_the_page_itself(self):
        """栏目码既不在常量表也不在导航链接里，只有通道页那段脚本知道。"""
        got = self._stub([13])
        rows = self.szse._enumerate_api("rule/stock/trade/index.html", 40)
        self.assertEqual(got["get"], 1, "要一发页面把栏目码读出来")
        self.assertEqual(got["post"][0]["channelCode[]"], ["szserulesStockTrade_news"])
        self.assertEqual(rows[0]["chnlcode"], "szserulesStockTrade_news")

    def test_one_hundred_per_page_finishes_in_a_single_shot(self):
        """实测 11 枚通道最大 bond=30 条：pageSize=100 时没有一枚需要第二发。"""
        got = self._stub([13])
        rows = self.szse._enumerate_api("rule/stock/trade/index.html", 40)
        self.assertEqual(len(got["post"]), 1, "totalSize=13 不该再发第二页")
        self.assertEqual(len(rows), 13)
        self.assertEqual(got["post"][0]["pageSize"], 100)

    def test_the_publish_time_is_epoch_millis_not_a_local_day(self):
        """`docpubtime` 是毫秒，1745510400000＝UTC 2025-04-24 16:00＝境内 04-25。
        折算取本机时区的话，同一份数据在 UTC 机器上会折出前一天。"""
        got = self._stub([13])
        rows = self.szse._enumerate_api("rule/stock/trade/index.html", 40)
        self.assertEqual(rows[0]["date"], "2025-04-25")
        self.assertTrue(rows[0]["url"].startswith("http://www.szse.cn/"),
                        "docpuburl 是站内相对址，要补成绝对址才能点得开")
        self.assertIn("股票", rows[0]["navigation"])

    def test_it_keeps_paging_until_total_size_is_reached(self):
        """条目比 page_size 多时按 totalSize 续发，不能拿第一屏当全量。"""
        got = self._stub([100, 40])
        rows = self.szse._enumerate_api("rule/stock/trade/index.html", 40)
        self.assertEqual(len(got["post"]), 2)
        self.assertEqual(got["post"][1]["currentPage"], 2)
        self.assertEqual(len(rows), 140)

    def test_a_page_without_the_column_code_raises_instead_of_listing_everything(self):
        """读不到 currentMenuId 必须报错。拿空栏目码打接口会捞回全站——
        实测不带栏目码 totalSize=5,356,125、首条是基金披露。那是把「没读到」
        当成「读到全部」（红线⑦：缺席当证据）。"""

        def no_menu(url, tries=4):
            return "<html><body>没有那一行</body></html>"

        self._stub([13])          # 先立接口桩
        self.szse._get_retry = no_menu   # 再把页面那发换成"没有那一行"
        with self.assertRaises(RuntimeError):
            self.szse._enumerate_api("rule/stock/trade/index.html", 40)

    def test_build_degrades_to_the_browser_once_and_keeps_every_channel(self):
        """接口不通时降级走浏览器：同一次 build 只撞一次死接口（不能每通道重撞），
        且降级后一条通道都不能静默从索引里消失（3.62.36 那次就是这个样子）。"""
        m = self.szse
        m.CATEGORIES = {
            "stock": ("\u80a1\u7968", "rule/stock/trade/index.html", "browser"),
            "general": ("\u901a\u7528", "lawrules/index.html", "browser")}
        calls = {"api": 0, "browser": 0}

        def fake_api(rel, max_pages, page_size=100):
            calls["api"] += 1
            raise RuntimeError("接口 500")

        def fake_browser(rel, sess, max_pages):
            calls["browser"] += 1
            return [{"title": "\u4ea4\u6613\u89c4\u5219", "date": "2025-04-25",
                     "url": "http://www.szse.cn/x.html"}]

        class FakeSess:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        m._enumerate_api = fake_api
        m._enumerate_browser = fake_browser
        m._browser_session = lambda: FakeSess()
        # build 会往 INDEX_PATH 写盘，用例必须把它指进临时目录——
        # 上一版没指，一枚用例就把盘上那份 890 条的索引覆盖成了两键。
        tmp = Path(tempfile.mkdtemp(prefix="szse-idx-")) / "szse_index.json"
        saved_path = m.INDEX_PATH
        m.INDEX_PATH = str(tmp)
        try:
            out = m.build(use_browser=False, snapshot=False, max_pages=40, only="")
            disk = json.loads(Path(out["index_path"]).read_text(encoding="utf-8"))
        finally:
            m.INDEX_PATH = saved_path
            Path(out["index_path"]).unlink(missing_ok=True)
        self.assertEqual(calls["api"], 1, "只降级一次，不能每通道重撞死接口")
        self.assertEqual(calls["browser"], 2, "两条通道都要接上浏览器那条路")
        self.assertEqual(out["channels"], {"stock": 1, "general": 1})
        self.assertEqual(out["total"], 2, "降级后的条目要真写进索引")
        self.assertEqual(disk["channels"]["stock"]["render"], "browser",
                         "走了浏览器那条路就得如实标 render，别还挂着 api")

    def test_the_note_no_longer_claims_there_is_no_listing_api(self):
        """这轮的收获就是推翻那句断言，断言本身不许再留在文档正文里当结论。"""
        text = (doc_dir("szse-lawrules") / "NOTE.md").read_text(encoding="utf-8")
        self.assertIn("/api/search/content", text)
        self.assertIn("currentMenuId", text)
        self.assertIn("890", text)


class TestMirrorClaimBackedByReadings(unittest.TestCase):
    """镜像件的收录声明、实测校正表与常驻探针三者要互相对得上。"""

    @classmethod
    def setUpClass(cls):
        cls.note = (MIRROR_DIR / "NOTE.md").read_text(encoding="utf-8")
        cls.probe = MIRROR_DIR / "probe_mirror.py"

    def test_a_rerunnable_probe_exists_next_to_the_mirror(self):
        """没有可复跑的探针，「与上游比过」这句话就只是叙述。"""
        self.assertTrue(self.probe.exists(),
                        "chenyiwei-bbs 目录里没有 probe_mirror.py——镜像声明没人能复算")

    def test_the_source_table_admits_divergence_instead_of_claiming_identity(self):
        row = [ln for ln in self.note.splitlines() if ln.strip().startswith("| 文件 |")]
        self.assertEqual(1, len(row), "收录来源表里那一行「文件」不唯一")
        self.assertIn("分叉", row[0],
                      "「文件」那一行仍在声称与上游一致；上游已改，这句必须写成分叉")
        self.assertTrue(DATE_RE.search(row[0]), "分叉那句没带量到它的日期")

    def test_every_calibration_row_carries_a_measured_date(self):
        rows = calibration_rows(self.note)
        self.assertGreaterEqual(len(rows), 6,
                                "校正表少于 6 行（本轮 %d 行），判据面被改空了" % len(rows))
        undated = [ln.split("|")[1].strip()[:24] for ln in rows if not DATE_RE.search(ln)]
        self.assertEqual([], undated, "这些行没有日期，等于没量过：%s" % undated)

    def test_the_probe_plan_matches_the_request_count_the_note_promises(self):
        """NOTE 教的复测入口写了几发，探针就得计划几发（上游一发 + 介绍页一发 + 端点逐枚一发）。

        只认「复测入口」代码块里那条 `# N 发` 注释行——正文里的历史串（"由 14 发变 15 发"）
        也含「14 发」，全文匹配会让探针把介绍页那一发删掉还照样绿。
        """
        plan, cap = probe_plan(self.probe)
        self.assertTrue(plan, "探针里没有 ENDPOINT_PROBES 这张表")
        self.assertTrue(cap, "探针里没有 MAX_REQUESTS 这个上限")
        extra = probe_extra_shots(self.probe)
        total = extra + len(plan)
        self.assertLessEqual(total, cap, "计划 %d 发超过上限 %d" % (total, cap))
        entry = [ln for ln in self.note.splitlines()
                 if re.match(r"^\s*#\s*\d+ 发", ln) and "%d 发" % total in ln]
        self.assertEqual(1, len(entry),
                         "复测入口那条「%d 发」的注释行不在位（探针计划 %d 发文档件 + %d 枚端点；"
                         "命中 %d 行）" % (total, extra, len(plan), len(entry)))

    def test_the_intro_page_is_in_the_probe(self):
        """介绍页那发必须在探针里。

        NOTE 那句「介绍页接口表 8 枚、比 SKILL.md 多一枚 related」是从这页读来的，
        而 [1] 段只比两份 SKILL.md——这句话活了两个月没有任何可复跑的东西量过它。
        2026-11-30 复量：介绍页与上游 SKILL.md 同为 7 枚、related 两处都出现 0 次。
        """
        syms = probe_symbols(self.probe)
        self.assertIn("INTRO_PATH", syms,
                      "介绍页不在探针里——NOTE 关于上游端点集合的那半句没人能复算")
        self.assertIn("endpoints_in_html", syms,
                      "介绍页只取了字节数、没解端点集合，那句话照样复算不出来")
        self.assertGreaterEqual(probe_extra_shots(self.probe), 2,
                                "固定发数没算介绍页那一发（应 ≥2：上游镜像件 + 介绍页）")

    def test_the_note_does_not_keep_the_intro_page_byte_count_as_a_criterion(self):
        """介绍页是拼装页，字节数只作当日读数，不许当分叉判据（3.62.57/58 那两轮的同一课）。"""
        bad = [ln.strip()[:70] for ln in self.note.splitlines()
               if "介绍页" in ln and "字节" in ln and not DATE_RE.search(ln)]
        self.assertEqual([], bad, "这几行把介绍页字节数写成了无日期的判据：%s" % bad)
        for ln in self.note.splitlines():
            if "介绍页" in ln and "字节" in ln:
                self.assertTrue(DATE_RE.search(ln), "介绍页字节数那行没带日期：%s" % ln[:60])

    def test_the_wider_docs_do_not_repeat_the_byte_identity_claim(self):
        for rel in ("README.md", "references/out_of_library_layers.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            bad = [ln.strip()[:60] for ln in text.splitlines()
                   if "字节一致" in ln and ("chenyiwei" in ln.lower() or "auditdog" in ln)]
            self.assertEqual([], bad, "%s 还在声称那份镜像与上游字节一致：%s" % (rel, bad))

    def test_mutation_an_undated_calibration_row_is_caught(self):
        """把某一行里的日期全抹掉，那一行必须报红（判据不报红等于没有）。"""
        hit = next(ln for ln in calibration_rows(self.note) if DATE_RE.search(ln))
        broken = self.note.replace(hit, DATE_RE.sub("当日", hit), 1)
        self.assertNotEqual(broken, self.note, "注入没改动文本，注入点要重选")
        undated = [ln.split("|")[1].strip()[:24]
                   for ln in calibration_rows(broken) if not DATE_RE.search(ln)]
        self.assertEqual(1, len(undated), "无日期行没被抓到：%s" % undated)


class TestMaoDocsShapes(unittest.TestCase):
    """maodocs 两处形状的尺（2026-11-30 实测轮）。

    现场证据（`.tmp-inspect/probe61maoshape-run.txt`、`probe61d-run.txt`、
    `probe61c-run.txt`）：
    ① search 的 total 是「返回条数」不是「命中总数」——size=3 时 total=3、
      size=200 时 total=44、size=1000 仍 44；索引页把同一批条目挂两遍
      （本类原始 88 枚、去重后 44 枚、空标题 0 枚）⇒ 44 就是全量。
    ② 无 WAF 不等于无限制：连读过量被 ssl.SSLEOFError 掐掉（HTTP 层拿不到
      状态码），且按 host 计不按路径计——被掐那一刻 robots.txt 与首页仍 200。
    """

    # 同一枚挂两遍（目录一处、正文列表一处），另有前缀外的导航一枚
    PAGE = (
        '<a href="/accounting/ent/cas/00.html">基本准则</a>'
        '<a href="/accounting/ent/cas/00.html">基本准则</a>'
        '<a href="/accounting/ent/cas/01.html">第1号 存货</a>'
        '<a href="/accounting/ent/cas/02.html">第2号 长期股权投资</a>'
        '<a href="/law/accounting-law.html">中华人民共和国会计法</a>'
    )

    def setUp(self):
        sys.path.insert(0, str(doc_dir("maodocs")))
        import maodocs as mod
        self.mod = mod
        self.saved_get = mod._get

    def tearDown(self):
        self.mod._get = self.saved_get

    def test_total_counts_deduped_rows_not_raw_links(self):
        """挂两遍只算一条；前缀外的导航不计。"""
        self.mod._get = lambda url: self.PAGE
        got = self.mod.search("cas", "", size=100)
        self.assertEqual(3, got["total"], "三枚本类条目（去重后）应全带回")
        self.assertEqual(len(got["results"]), got["total"],
                         "total 与 results 不同长，就等于它在报别的数")
        hrefs = [r["href"] for r in got["results"]]
        self.assertEqual(len(hrefs), len(set(hrefs)), "同枚出现两次＝没去重")
        self.assertNotIn("/law/accounting-law.html", hrefs, "前缀外导航漏进来了")

    def test_size_truncates_and_total_follows(self):
        """size 截到几条，total 就报几条——它不是命中总数。"""
        self.mod._get = lambda url: self.PAGE
        small = self.mod.search("cas", "", size=2)
        self.assertEqual(2, small["total"])
        big = self.mod.search("cas", "", size=100)
        self.assertEqual(3, big["total"])
        self.assertLess(small["total"], big["total"],
                        "total 不随 size 变的话，这句语义就该改口")

    def test_the_docstring_says_total_is_a_return_count(self):
        """语义要写在函数自己脸上：按 total 判「站内只有这些」是误读。"""
        text = (doc_dir("maodocs") / "maodocs.py").read_text(encoding="utf-8")
        self.assertIn("total 是「返回条数」不是「命中总数」", text,
                      "docstring 没写这句——下一个按 total 判全量的人还会栽")
        self.assertIn("原始链接 88 枚、去重后 44 枚", text,
                      "去重链上没留当日读数，这句解释就没有现场依据")

    def test_a_tls_cut_becomes_an_error_not_an_empty_result(self):
        """被掐时 search 要带 _error 说清是取回失败，而不是回 0 条像「站内没有」。"""
        import ssl

        def cut(url):
            raise ssl.SSLEOFError(8, "[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred")

        self.mod._get = cut
        got = self.mod.search("cas", "长期股权投资", size=10)
        self.assertEqual(0, got["total"])
        self.assertIn("_error", got, "掐 TLS 被吞成空结果＝把「没拿到」报成「站内没有」")
        self.assertIn("索引页取回失败", got["_error"])
        self.assertIn("UNEXPECTED_EOF_WHILE_READING", got["_error"],
                      "错误文案要留住 SSL 层字样，判得出是 TLS 不是 404")

    def test_the_note_records_the_tls_throttle_with_a_date(self):
        note = (doc_dir("maodocs") / "NOTE.md").read_text(encoding="utf-8")
        for frag in ("SSLEOFError", "UNEXPECTED_EOF_WHILE_READING"):
            self.assertIn(frag, note, "掐 TLS 的现场字样不在 NOTE：%s" % frag)
        self.assertIn("按 **host** 计不按路径计", note,
                      "没写按 host 计，连读的人不会想到换路径也一样被掐")
        self.assertIn("26 秒", note, "没写恢复间隔，批量取文会按 4 秒连打")
        bad = [ln.strip()[:60] for ln in note.splitlines()
               if "掐 TLS" in ln and not DATE_RE.search(ln)]
        self.assertEqual([], bad, "「掐 TLS」那档没带日期，等于没量过：%s" % bad)

    def test_the_skill_file_claim_is_backed_by_readings(self):
        """「官方没有提供技能件」这句老判 2026-11-30 升成有实测依据。"""
        note = (doc_dir("maodocs") / "NOTE.md").read_text(encoding="utf-8")
        self.assertIn("官方没有提供技能件", note)
        for frag in ("9 枚技能件候选", "/llms.txt", "/ai-plugin.json",
                     "4,096 字节 VuePress 404 页", "1,242 枚 loc"):
            self.assertIn(frag, note, "技能件断言缺实测要件：%s" % frag)
        self.assertIn("2026-11-30", note)


# ── 8 子技能互相 import 的边必须登记，且声明要在依赖方那份文档里 ──────────

# 任务令③要的是「各搜索源子技能平行、并列，不重叠、不交叉、不互引」，可单独分发。
# 2026-12-01 用 AST 扫全部 16 枚子技能 .py（`search_source/*/*.py` +
# `subskills/*/*.py`，含探针）量到的是**两条边、三处语句**：
#   fgk/tax_fgk.py:82   from tax_web_search import (…10 枚名字…) → chinatax
#   shui5/tax_shui5.py:112 与 shui5/probe_shui5.py:210  from tax_sogou import sogou_search → sogou
# 3.64.15 落成常驻 `netpaper/probe_netpaper.py` 时添了第三条：那枚探针要同时打数字报
# 与中国税网两侧（重叠裁定比的就是这两侧），所以 `import tax_ctax` → ctaxnews。
# 这三条边本批都没拆：`search_source/chinatax/SKILL.md` 的「命令依赖」那节写着不搬的
# 理由（那几枚模块不只服务这一域，搬进子技能就要在两边各维护一份实现）。所以这一层
# 不承诺「零交叉 import」，钉的是**交叉必须可清点、有登记、且带上声明**：单独把 fgk
# 分发出去的人手上没有 chinatax 那本子技能，文档不写清他就不知道这份脚本为什么起不来。
# 新增一条没登记的边＝报红；登记了但边已经不在了＝报红；把某条边的声明抹掉＝报红。

CROSS_IMPORT_EDGES = {
    ("fgk", "chinatax", "tax_web_search"),
    ("shui5", "sogou", "tax_sogou"),
    ("netpaper", "ctaxnews", "tax_ctax"),
}

DYNAMIC_IMPORT_RE = re.compile(r"\b(?:importlib\.import_module|__import__)\s*\(")
EDGE_PATH_FORM = "search_source/%s/%s.py"
EDGE_SYM_FORM = r"`%s\.[A-Za-z_][A-Za-z0-9_]*`"


def subskill_py_sources():
    """两个子技能根下一级 .py：[(目录名, 模块名, 相对路径, 文本)]。

    交回文本而不是路径，注入自检才拿同一套判据跑内存副本——判据若是「读盘再算」，
    变异就只能靠改仓库文件来做，那种自检跑完还得还原，本层其余七件都不这么写。
    """
    return [(p.parent.name, p.stem, p.relative_to(ROOT).as_posix(),
             p.read_text(encoding="utf-8"))
            for base in DOC_ROOTS for p in sorted(base.glob("*/*.py"))]


def cross_import_edges(sources):
    """sources 同上 → 边集合 {(引方目录, 被引方目录, 模块名)}。

    只认顶层绝对导入（level==0）、且模块名落在**另一个**子技能目录。同目录自引、
    引 `scripts/` 下母技能共用模块（tax_http/tax_cache/…）都不算交叉——那些是母技能
    这一层的公共件，子技能对它们的依赖在「命令依赖」那节另有说法。
    """
    owners = {}
    for dir_name, stem, _rel, _text in sources:
        owners.setdefault(stem, set()).add(dir_name)
    edges = set()
    for dir_name, _stem, _rel, text in sources:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module.split(".")[0]] if (not node.level and node.module) else []
            else:
                continue
            for mod in mods:
                for other in owners.get(mod, ()):
                    if other != dir_name:
                        edges.add((dir_name, other, mod))
    return edges


def edge_declared(from_dir, to_dir, module, doc_texts):
    """该边在依赖方两份文档里有没有声明。doc_texts: [(文件名, 文本)]。

    两种形态都认：路径形 `search_source/<被引方>/<模块>.py`（fgk 用的是这种），
    或符号形 `` `<模块>.<任意成员>` ``（shui5 用的是这种）。
    """
    needle = EDGE_PATH_FORM % (to_dir, module)
    sym = re.compile(EDGE_SYM_FORM % re.escape(module))
    for _name, text in doc_texts:
        if needle in text or sym.search(text):
            return True
    return False


class TestCrossSkillImports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = subskill_py_sources()
        cls.edges = cross_import_edges(cls.sources)

    def test_the_corpus_is_the_whole_subskill_tree(self):
        """语料不能悄悄变空——空集会让「边集合与登记相等」恒真。"""
        self.assertEqual(17, len(self.sources),
                         "子技能 .py 枚数不再是 17，先重跑 AST 探针数一遍再动这条口径："
                         + ", ".join(rel for _d, _m, rel, _t in self.sources))
        rels = {rel for _d, _m, rel, _t in self.sources}
        for must in ("search_source/fgk/tax_fgk.py", "search_source/shui5/tax_shui5.py",
                     "search_source/chinatax/tax_web_search.py", "search_source/sogou/tax_sogou.py",
                     "search_source/netpaper/probe_netpaper.py"):
            self.assertIn(must, rels, "判据没扫到这份文件，边集合就是不可信的：%s" % must)

    def test_the_edges_are_exactly_the_registered_ones(self):
        self.assertEqual(set(CROSS_IMPORT_EDGES), self.edges,
                         "子技能之间的 import 边与登记表不符。多出来的： %s；少了的（边已拆，"
                         "登记表与文档声明要一并撤）： %s" % (
                             sorted(self.edges - set(CROSS_IMPORT_EDGES)),
                             sorted(set(CROSS_IMPORT_EDGES) - self.edges)))

    def test_no_dynamic_import_hides_an_edge(self):
        """白名单挡得住字面 import，挡不住 importlib——这条钉它没被用来引兄弟源。"""
        bad = [rel for _d, _m, rel, text in self.sources if DYNAMIC_IMPORT_RE.search(text)]
        self.assertEqual([], bad, "子技能里出现动态导入，交叉边就不止登记的那些：%s" % bad)

    def test_every_registered_edge_is_declared_by_the_importing_side(self):
        for from_dir, to_dir, module in sorted(CROSS_IMPORT_EDGES):
            docs = [(p.name, p.read_text(encoding="utf-8"))
                    for p in sorted(doc_dir(from_dir).glob("*.md"))]
            self.assertTrue(docs, "依赖方 %s 没有文档可声明" % from_dir)
            self.assertTrue(edge_declared(from_dir, to_dir, module, docs),
                            "%s 在 import %s，可它自己那两份文档里既没有 "
                            "`search_source/%s/%s.py` 也没有 `` `%s.…` `` 形引用——"
                            "单独分发 %s 的人拿到的是起不来的脚本" % (
                                from_dir, module, to_dir, module, module, from_dir))

    def test_mutation_an_undeclared_new_edge_is_caught(self):
        """注入 chinatax 的一枚脚本 import sogou 的模块：边集合必须多出来。"""
        poisoned = self.sources + [
            ("chinatax", "probe_injected", "search_source/chinatax/probe_injected.py",
             "import tax_sogou\n")]
        got = cross_import_edges(poisoned)
        self.assertIn(("chinatax", "sogou", "tax_sogou"), got, "注入的边没被扫出来")
        self.assertNotEqual(set(CROSS_IMPORT_EDGES), got, "边集合没变，那条相等断言是假的")

    def test_mutation_stripped_declaration_is_caught(self):
        """把 shui5 两份文档里的 `tax_sogou.sogou_search` 抹掉，声明判据要报缺。"""
        real = [(p.name, p.read_text(encoding="utf-8"))
                for p in sorted(doc_dir("shui5").glob("*.md"))]
        self.assertTrue(edge_declared("shui5", "sogou", "tax_sogou", real),
                        "对照：原文本来有声明")
        stripped = [(n, t.replace("`tax_sogou.sogou_search`", "`sogou 那一路`")
                     .replace("search_source/sogou/tax_sogou.py", "搜狗那份脚本"))
                    for n, t in real]
        changed = sum(1 for (n, t), (n2, t2) in zip(real, stripped) if t != t2)
        self.assertGreaterEqual(changed, 1, "注入锚一份文档都没落进去，这条自检是空的")
        self.assertFalse(edge_declared("shui5", "sogou", "tax_sogou", stripped),
                         "声明被抹干净了还算有声明——判据没在查东西")

if __name__ == "__main__":
    unittest.main(verbosity=2)
