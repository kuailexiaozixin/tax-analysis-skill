#!/usr/bin/env python3
"""统一测试入口 —— 一键门禁。

默认只跑**本地组**：不碰网络，几秒出结果，改完代码随手就能跑。
加 `--online` 才带上联网 e2e 组（要打 NPC、总局、搜狗、税屋这些
真实站点，受网络和对方限流影响，不适合当"每次必过"的门禁）。

用法：
    python tests/run_all.py              # 本地门禁（默认）
    python tests/run_all.py --online     # 本地 + 联网都跑
    python tests/run_all.py --list       # 只列有哪些组，不执行

退出码：全过 0，有失败 1——可以直接挂到 CI 或 git hook 上。
"""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
SOURCE_DIR = PROJECT_ROOT / "search_source"
# 3.65.0：体检域（四引擎＋编排器＋四张注册表＋那份框架文档）共置进这里，
# 门禁的挂载面与编译面都要收 subskills/<名>/scripts/。
SUBSKILL_DIR = PROJECT_ROOT / "subskills"

PY = sys.executable

# 门禁整程共用一枚临时缓存目录，经 TAX_CACHE_DIR 传进每个子进程。
# 为什么放这儿：2026-11-24 逐文件实测（.tmp-inspect/cache_write_per_file.py，
# 31 枚本地文件）——只有 test_source_defects.py 会往用户真实缓存漏条目
# （每跑一遍 +2 枚 uuid 键详情档，只增不减），test_tax_search.py 那句
# CacheManager(enabled=True).clear() 更直接拿默认命名空间清用户盘。
# 各测试文件自己会在头部设这枚出口（挡住 python tests/test_x.py 直跑与
# pytest 两条路），这里再兜一层是防"以后某枚新测试忘了设"——run_all 是
# subprocess 直跑单文件、conftest.py 不参与那条路，env 是唯一能一处管住
# 全部门的落点。
GATE_CACHE_DIR = None


def _gate_env():
    global GATE_CACHE_DIR
    if GATE_CACHE_DIR is None:
        GATE_CACHE_DIR = tempfile.mkdtemp(prefix="tax-gate-cache-")
    env = dict(os.environ)
    env["TAX_CACHE_DIR"] = GATE_CACHE_DIR
    # 3.63.7：请求守卫量的是「getaddrinfo/connect 打了谁」；若开发机挂着
    # 系统代理（注册表 WinINET，requests 的 trust_env 会读到），被测代码
    # 拨号对象会变成 127.0.0.1:<代理端口>——回环地址被判 local、不当违规
    # 抛出，于是守卫段抛的是第一道「tried to resolve」话术，用例里那句
    # 「次真实连接」的断言就假红（2026-12-01 实测：GetSystemWebProxy 回
    # http://127.0.0.1:7897/）。门禁的环境要的是「没代理」这台机器本来的
    # 行为，所以给全部子进程钉死 NO_PROXY=*，实测同一条尺 1 failed → 7
    # passed；这不改任何判据，只是把环境变量面从「本机代理在不在」里解耦。
    env["NO_PROXY"] = "*"
    env["no_proxy"] = "*"
    # 3.62.62：七枚源脚本搬进 search_source/<源>/。门禁是 subprocess 逐文件直跑，
    # 测试文件里的 `import tax_search` 靠的是各自的引导层；但**测试文件本身**若
    # 在 sys.path 挂上之前就读 env（例如拼 PYTHONPATH 给被测子进程），这里兜一层
    # 能让那条路不必每枚文件重写一遍口径。空值不覆盖用户已有的 PYTHONPATH，
    # 只在没有时建。
    roots = ([str(SCRIPTS_DIR)]
             + [str(SCRIPTS_DIR / n) for n in ("core", "engines", "service")
                if (SCRIPTS_DIR / n).is_dir() and any((SCRIPTS_DIR / n).glob("*.py"))]
             + [str(p) for p in sorted(SOURCE_DIR.glob("*/"))
                if p.is_dir() and any(p.glob("*.py"))])
    # 3.65.0：体检域共置进 subskills/tax-risk/scripts/，同一口径再挂一层——
    # 只挂真放了 .py 的 subskills/<名>/scripts/，与 tax_srcpath.subskill_script_dirs()
    # 和 tests/conftest.py 那一式一致（三处口径不同步的话，pytest 那条路能 import
    # 而门禁这条路不能，红点会出现在与病因无关的地方）。
    if SUBSKILL_DIR.is_dir():
        roots += [str(p / "scripts") for p in sorted(SUBSKILL_DIR.glob("*/"))
                  if (p / "scripts").is_dir() and any((p / "scripts").glob("*.py"))]
    cur = env.get("PYTHONPATH", "")
    parts = [x for x in cur.split(os.pathsep) if x]
    for r in roots:
        if r not in parts:
            parts.append(r)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env


def _compile_all():
    """编译 scripts/、search_source/*/、subskills/*/scripts/ 与 tests/ 下所有 .py，挡住语法错误这道最基本的关。

    search_source/ 必须进编译面：3.62.62 起七枚取数脚本住在那儿，只编译 scripts/
    就等于"搬出去的文件不再被门禁编译"——语法错误要等到真跑那条命令才炸。
    subskills/*/scripts/ 同一条理由：3.65.0 起四引擎与编排器住在那儿。
    """
    targets = sorted(SCRIPTS_DIR.glob("*.py"))
    # 3.66.0：母技能 23 枚脚本搬进 scripts/{core,engines,service}/，编译面
    # 必须递归进层目录——只编译顶层等于"搬进去的文件不再被门禁编译"，语法
    # 错误要等到真跑那条命令才炸。三个适配器子目录同理。
    for _d in ("core", "engines", "service", "taxcli", "taxmcp", "taxweb"):
        p = SCRIPTS_DIR / _d
        if p.is_dir():
            targets += sorted(p.glob("*.py"))
    targets += sorted(TESTS_DIR.glob("*.py"))
    if SOURCE_DIR.is_dir():
        for sub in sorted(SOURCE_DIR.glob("*/")):
            targets += sorted(sub.glob("*.py"))
    if SUBSKILL_DIR.is_dir():
        for sub in sorted(SUBSKILL_DIR.glob("*/")):
            s = sub / "scripts"
            if s.is_dir():
                targets += sorted(s.glob("*.py"))
    if not targets:
        return False, "没找到任何 .py 文件"
    r = subprocess.run([PY, "-m", "py_compile", *[str(t) for t in targets]],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode == 0:
        return True, f"{len(targets)} 个文件编译通过"
    return False, (r.stderr or r.stdout or "").strip()


# 本地组：只依赖本地代码与打桩，跑得快、结果稳，适合做"每次必过"的门禁
OFFLINE_GROUP = [
    ("语法编译（scripts + tests）", _compile_all),
    ("文档-代码契约（CLI 参数是否真的存在）", [PY, str(TESTS_DIR / "check_doc_cli.py")]),
    ("文档契约规则自检（片段级检查确实有效）", [PY, str(TESTS_DIR / "test_check_doc_cli.py")]),
    ("统一请求层守门（禁止绕过 tax_http）", [PY, str(TESTS_DIR / "test_http_layer.py")]),
    ("算式展开器本地用例（零硬编码/参数清单/两式互验/已知答案/缺参数报全）",
     [PY, str(TESTS_DIR / "test_calc.py")]),
    ("证据覆盖率注册表契约（表与代码同源、四状态判得动、一处表三处消费）",
     [PY, str(TESTS_DIR / "test_evidence_coverage.py")]),
    ("研发三套口径对照回归（基准唯一/取值合原文/八行齐全/隔离纪律在场）",
     [PY, str(TESTS_DIR / "test_rd_calibers.py")]),
    ("fgk 本地用例（翻页/正文/缓存）", [PY, str(TESTS_DIR / "test_tax_fgk.py")]),
    ("fgk 清单落盘完整性用例（失败轮不写盘、旧残缺不回放、合法零命中仍缓存）",
     [PY, str(TESTS_DIR / "test_fgk_cache_completeness.py")]),
    ("同步器本地用例（直链diff/小内容守卫/内容hash复用）",
     [PY, str(TESTS_DIR / "test_tax_sync.py")]),
    ("文号链接缓存用例（官方域判据/缓存闭环/非官方不落库）",
     [PY, str(TESTS_DIR / "test_tax_cited.py")]),
    ("减免税目录子技能用例（抽取/AND打分/建索引/本地查）",
     [PY, str(TESTS_DIR / "test_preference.py")]),
    ("时效性分类状态判据用例（部分失效不误判为废止/枚举语义）",
     [PY, str(TESTS_DIR / "test_judge_validity.py")]),
    ("分页列表同步器用例（按total停止/check探量/集合SHA1复用/时效性翻转重建/空集与截断守卫）",
     [PY, str(TESTS_DIR / "test_gov_list.py")]),
    ("NPC 串行闸用例（含跨进程）", [PY, str(TESTS_DIR / "test_npc_gate.py")]),
    ("限流记录实测台账契约（三字段齐全、闸与记录一一对应）",
     [PY, str(TESTS_DIR / "test_rate_limit_ledger.py")]),
    ("detail 缓存用例（命名空间/留痕/正文红线）", [PY, str(TESTS_DIR / "test_detail_cache.py")]),
    ("缓存落点出口用例（TAX_CACHE_DIR 改道、用户盘计数不变、门禁子进程带出口）",
     [PY, str(TESTS_DIR / "test_cache_dir_exit.py")]),
    ("下载地址三档与格式白名单（不混报缺件、不猜扩展名）",
     [PY, str(TESTS_DIR / "test_download_reason.py")]),
    ("请求守卫（连接器真拦得住、点名定位路自带桩）",
     [PY, str(TESTS_DIR / "test_offline_guard.py")]),
    ("数字报第七源（版面抽取/四档状态/缓存键与复用）",
     [PY, str(TESTS_DIR / "test_paper_source.py")]),
    ("服务端路由用例（25 路由/状态码/打桩上游）", [PY, str(TESTS_DIR / "test_server_routes.py")]),
    ("日期区间用例（NPC 复核/只给单端/聚合下推与窗口内补筛/400/前端承接）",
     [PY, str(TESTS_DIR / "test_date_window.py")]),
    ("前端省份控件契约（控件在官方解读页、站点清单与后端一致）",
     [PY, str(TESTS_DIR / "test_frontend_province_ui.py")]),
    ("前端时效控件值域契约（按源换值域/选项两项齐全/赋值只走共享入口）",
     [PY, str(TESTS_DIR / "test_frontend_aging_control.py")]),
    ("前端属性位与取消面契约（值不进 onclick 字面量/href 过协议闸/旧回包不许写屏/含中文的 bat 必须 CRLF）",
     [PY, str(TESTS_DIR / "test_frontend_attr_escape.py")]),
    ("中国税网检索行题面回归（title 带 <p> 标签要剥/干净串一字不动/一脏一净合一条/不污染 snippet）",
     [PY, str(TESTS_DIR / "test_ctax_title_markup.py")]),
    ("源缺陷修复回归（深页标记转提醒/缺口说明/定级轴拆分/搜狗闸/下载收口/税屋两路与续页）",
     [PY, str(TESTS_DIR / "test_source_defects.py")]),
    ("检索词整形与路由用例（选项剥离/点名文件定位/短词降级/sta 检索词）",
     [PY, str(TESTS_DIR / "test_routing_terms.py")]),
    ("境外辖区专题用例（overseas 归类/轮次换层/服务端三路与探针分派）",
     [PY, str(TESTS_DIR / "test_overseas_topics.py")]),
    ("类案检索用例（三轮检索式/文件-案例判别/台账组装/与位阶正交/台账契约/四处挂线）",
     [PY, str(TESTS_DIR / "test_cases.py")]),
    ("稽查模拟用例（注册表形状与漂移/派生词表/六字段/三类缺口/比数与容差/覆盖诚实/四处挂线）",
     [PY, str(TESTS_DIR / "test_inspect.py")]),
    ("内控生成用例（注册表形状与九要素/门槛两侧/缺口匹配/覆盖诚实/命令行/文档挂线）",
     [PY, str(TESTS_DIR / "test_control.py")]),
    ("账套巡检用例（注册表形状与漂移/零数字/四层边界/各规则已知答案/三种判不动/覆盖诚实/命令行/文档挂线）",
     [PY, str(TESTS_DIR / "test_ledger.py")]),
    ("发票清单巡检用例（注册表形状与漂移/零数字/列名容错/五种已知答案/判不动非没发生/统计不越界/命令行/文档挂线）",
     [PY, str(TESTS_DIR / "test_invoice.py")]),
    ("多合同受理用例（十九张清单同源/零数字/出处三格/合同链只做候选/五种成因/覆盖诚实/命令行/文档挂线）",
     [PY, str(TESTS_DIR / "test_intake.py")]),
    ("评测集规则用例", [PY, str(TESTS_DIR / "test_eval_set.py")]),
    ("答题评测判分口径用例（输出格式轴/PROMPT 版本进指纹）",
     [PY, str(TESTS_DIR / "test_eval_answer.py")]),
    ("服务契约层地基用例（扁平 import/单一副本/configure 前不许静默成功/纯函数形状）",
     [PY, str(TESTS_DIR / "test_service_layer.py")]),
    ("服务载体契约用例（元组→真状态码/34 枚路由表/request 按请求隔离/正文解析口径/承载层只有一份/运行时零旧栈字面）",
     [PY, str(TESTS_DIR / "test_api_carrier.py")]),
    ("桌面壳用例（回环判据/端口顺延/就绪探测/daemon 线程与关停/壳指向 127.0.0.1 页面/不挂 js_api）",
     [PY, str(TESTS_DIR / "test_desktop_shell.py")]),
    ("页面装配用例（FastHTML 渲染与 index.html 逐字节相同/锚计数/缺锚即报错/路由交付这份/去重合并数与 NPC 总数口径说明披露）",
     [PY, str(TESTS_DIR / "test_frontend_pages.py")]),
    ("CSS 数据表还原用例（emit_css 与页面 <style> 逐字节相同/表体零裸 CSS 行/发货路径走表/摘一条声明必红）",
     [PY, str(TESTS_DIR / "test_frontend_assembly.py")]),
    ("FastHTML 重做面用例（源码零标记/页面只一枚本地脚本/结果片段每卡带弹窗/弹窗四页各取数且全页不起 socket/省份回服务端/url 过协议闸/注入自检）",
     [PY, str(TESTS_DIR / "test_frontend_ui.py")]),
    ("命令行端（内嵌）（裸 python 直跑/命令清单 22 枚/退出码 0-2-3-1/渲染诚实措辞/JSON 开关）",
     [PY, str(TESTS_DIR / "test_cli_embedded.py")]),
    ("MCP端（内嵌）（裸脚本直跑/20 工具 3 资源 11 prompt 目录齐全/错误 [code] 形/联网边界在发请求前/参数逐枚转达）",
     [PY, str(TESTS_DIR / "test_mcp_embedded.py")]),
    ("整体体检编排用例（五块齐全/空材料报未执行/禁收口话术/零分数/不写盘/认不出的材料项报错）",
     [PY, str(TESTS_DIR / "test_risk_checkup.py")]),
    ("文档指针落地用例（README/SKILL/references/十一源/两棵子技能树递归在内 564 枚反引号指针逐个验存在，含一枚变异自钉）",
     [PY, str(TESTS_DIR / "test_doc_pointers.py")]),
    ("文档内部契约用例（目录锚点/⑥形态清单/前向指针/归属表符号/⑦红线归属登记表/子技能指针小节）",
     [PY, str(TESTS_DIR / "test_doc_contract.py")]),
    ("子技能自成一体用例（两份文档齐全/不引主技能私有编号/路径与编号指针落地/符号可 import）",
     [PY, str(TESTS_DIR / "test_subskill_selfcontained.py")]),
    ("脚本层结构守门（scripts/ 顶层 import 无环/地基层不 import 其他引擎模块/分层表覆盖全盘）",
     [PY, str(TESTS_DIR / "test_arch_layers.py")]),
    ("发布布局守门（技能根必须有 SKILL.md / 不得出现 skills/ 嵌套）",
     [PY, str(TESTS_DIR / "test_publish_layout.py")]),
]

# 联网组：真打外部站点，通不过可能是网络或对方限流，不当作代码问题
ONLINE_GROUP = [
    ("全链路 e2e（联网）", [PY, str(TESTS_DIR / "test_tax_search.py")]),
]


def _tail(text, n=4):
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    return "\n".join(lines[-n:])


def _run_item(item):
    """跑一项。item 是 callable（返回 (ok, detail)）或 argv 列表。"""
    t0 = time.time()
    if callable(item):
        ok, detail = item()
    else:
        r = subprocess.run(item, capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           cwd=str(PROJECT_ROOT), env=_gate_env())
        ok = r.returncode == 0
        detail = _tail(r.stdout)
        if not ok:
            detail = _tail((r.stdout or "") + (r.stderr or ""), 8)
    return bool(ok), detail, time.time() - t0


def main():
    ap = argparse.ArgumentParser(description="统一测试门禁")
    ap.add_argument("--online", action="store_true",
                    help="额外跑联网 e2e 组（依赖真实站点，可能因限流失败）")
    ap.add_argument("--list", action="store_true", help="只列出有哪些组，不执行")
    args = ap.parse_args()

    groups = [("本地组（默认）", OFFLINE_GROUP)]
    if args.online:
        groups.append(("联网组（真打外部站点）", ONLINE_GROUP))

    if args.list:
        for gname, items in groups:
            print(f"\n[{gname}]")
            for name, _ in items:
                print(f"  - {name}")
        return 0

    total = passed = 0
    failed_names = []
    for gname, items in groups:
        print(f"\n{'=' * 64}")
        print(f"  {gname}")
        print("=" * 64)
        for name, item in items:
            total += 1
            ok, detail, dt = _run_item(item)
            if ok:
                passed += 1
            else:
                failed_names.append(name)
            print(f"  [{'PASS' if ok else 'FAIL'}] {name}  （{dt:.1f}s）")
            if detail:
                for ln in detail.splitlines():
                    print(f"         {ln}")

    print(f"\n{'=' * 64}")
    print(f"  门禁结果：{passed}/{total} 通过")
    if failed_names:
        print("  未通过：" + "、".join(failed_names))
    print("=" * 64)
    return 0 if passed == total else 1


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
