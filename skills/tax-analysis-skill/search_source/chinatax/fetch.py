#!/usr/bin/env python3
"""国家税务总局取数：search/doc/list/read/assoc 五模式（统一信封 + 进程内 CDP）。

技术底座：pywebview 壳 + 进程内 Playwright connect_over_cdp 直连。
取数 = 驱动侧（Python 导航/重试）+ 页内 fetch（页内 JS 经 _engine.evaluate 在壳页执行）。
  search  七标签翻页合并去重（pageNum 0 基，pageSize 固定 10），保留全部候选；
  doc     文号定位（docType+docYear+docNo），未命中回退候选并告警；
  list    整栏清单（getFileListByCodeId）；
  read    单篇正文（.arc_cont，排除 .zscont，含表格）；
  assoc   关联文件：自动截取短数字 id。
统一信封/退出码/UTF-8 由 scripts/core/_common.py 提供。
前置：shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))  # 共用基座 _engine
from scripts.fetch import _engine as eng # noqa: E402
from scripts.core._common import COMMON_JS as _COMMON_JS
from scripts.core._common import FetchError, fail, finalize, setup_stdio # noqa: E402

SOURCE = "chinatax"
TIER = "T1"
# 站点接口配置（站点改版时集中调整本配置区）
WWW = "https://www.chinatax.gov.cn"
SEARCH_API = WWW + "/search5/search/s"
LIST_API = WWW + "/getFileListByCodeId"
ASSOC_API = WWW + "/queryManuscriptAssociation"
SITE_CODE = "bm29000002"
# 文件类标签：将检索范围限定为法规文件（七类之和为法规库全量）
FILE_LABELS = ["税务部门规章", "税务规范性文件", "财税文件", "法律", "行政法规", "国务院文件", "其他文件"]
# 排序语义 → search5 orderBy 码值（默认 date 即当前写死的 1）。
SORT_ORDERBY = {"date": "1", "date_asc": "3", "category": "2", "relevance": "5"}
# 主检索失败时的兜底频道：栏目清单接口按这些频道枚举，覆盖单一栏目、非全站。
FALLBACK_CHANNELS = {
    "税务规范性文件": "470b437b304f434396500a1e2edc7f28",
    "财税文件": "2cb303fdee614232b79552d52bb057d6",
    "其他文件": "4c1a5be62f6d44d48f386f630dcebbc5",
    "行政法规": "e1cd1569d1ea4a25a11041248925a081",
    "税务部门规章": "0ac34e96afbb4be28844f18eef412421",
}

# 页内公共 JS：日期/状态/数组/URL 解析 + 检索行构造（注入到 evaluate 上下文）
sys.path.insert(0, str(Path(__file__).resolve().parent))
from js_templates import _COMMON, _INP_SEARCH, _INP_DOC, _INP_LIST, _INP_FALLBACK, _INP_ASSOC, _INP_READ  # noqa: E402
from treaty import fetch_treaty  # noqa: E402

def _fetch(fn_js: str, cfg: dict | None, entry: str = WWW,
           wait_ms: int = 1200, nav_wait: str = "commit") -> dict:
    """驱动侧导航 + 页内 evaluate。壳未就绪时映射为 shell_unavailable。

    nav_wait：入口导航等待策略。默认 'commit'（search 仅页内 fetch，
    入口页不作正文提取，首字节即返回可省整页 DOM 解析）；
    站点 WAF JS 挑战依赖页面脚本执行，commit 时尚未执行——有挑战链的站点
    须先完成挑战再进入本函数。
    """
    try:
        eng.navigate(entry, wait_ms, wait_until=nav_wait)
        return eng.evaluate(fn_js, cfg) if cfg is not None else eng.evaluate(fn_js)
    except eng.ShellNotReady as exc:
        raise FetchError("shell_unavailable", str(exc), {"detail": {"hint": "shell.py 开壳并保持运行"}}) from exc


def _should_fallback(data: dict) -> bool:
    """仅当主检索为可重试的网络错误时才启用栏目清单兜底。"""
    if data.get("status") != "network_error":
        return False
    return any(e.get("retryable") for e in (data.get("errors") or []))


def _merge_fallback(primary: dict, fallback: dict) -> dict:
    """把兜底行并入主结果：按 uid/url 去重、标注兜底来源与告警；主结果契约不变。"""
    merged = dict(primary)
    seen = set()
    rows = []
    for r in (primary.get("rows") or []) + (fallback.get("rows") or []):
        key = r.get("uid") or r.get("url")
        if not key or key in seen:
            continue
        seen.add(key)
        rows.append(r)
    merged["rows"] = rows[: merged.get("returned", len(rows)) or None] or rows
    merged["candidates"] = len(rows)
    merged["status"] = "ok" if rows else (primary.get("status") or "empty_confirmed")
    merged["confirmed_empty"] = not rows
    merged["total"] = merged.get("total") or fallback.get("total", 0)
    merged["site_total"] = merged["total"]
    merged["site_total_reported"] = merged["total"]
    prov = dict(primary.get("provenance") or {})
    prov["fallback"] = True
    prov["fallback_channels"] = list(FALLBACK_CHANNELS)
    merged["provenance"] = prov
    warnings = list(primary.get("warnings") or [])
    warnings.append({"code": "fallback_used",
                     "message": "主检索接口失败，已用栏目清单按已知频道枚举兜底（仅覆盖所列栏目，非全站）"})
    merged["warnings"] = warnings
    merged["errors"] = []
    return merged


def _read_driver(url: str, max_len: int) -> dict:
    """read 模式：驱动侧重试 goto + 页内正文提取（2 次尝试 + 状态判定）。"""
    t0 = None
    import time
    t0 = time.time()
    err = ''
    ok = False
    for _ in range(2):
        st = eng.navigate(url, wait_ms=0)
        if st == 200:
            ok = True
            err = ''
            break
        err = ('HTTP ' + str(st)) if st else 'no response'
        eng.wait(1000)
    if not ok:
        return {
            "mode": "read", "url": url, "status": "network_error", "returned": 0,
            "errors": [{"code": "http_error", "message": err or 'goto failed', "retryable": True}], "warnings": [],
            "ms": int((time.time() - t0) * 1000),
        }
    eng.wait(400)
    d = eng.evaluate(_INP_READ, max_len)
    length = d["full_length"]
    return {
        "mode": "read", "url": url, "status": "ok" if length else "parse_error", "returned": 1 if length else 0,
        "title": d["doc_title"], "body": d["body"], "content_text": d["body"],
        "content_level": "full_text" if length >= 200 else ("abstract_only" if length else "empty"),
        "truncated": len(d["body"]) < length, "tableCount": d["tableCount"], "tables": d["tables"],
        "body_length": length,
        "ms": int((time.time() - t0) * 1000), "warnings": [],
        "errors": [] if length else [{"code": "empty_body", "message": "未找到 .arc_cont 正文容器"}],
        "provenance": {"endpoint": url, "channel": "t3"},
    }



def main() -> None:
    setup_stdio()
    from scripts.core._common import add_out_argument, init_cli
    init_cli()
    ap = argparse.ArgumentParser(description="国家税务总局取数（统一信封 + 进程内 CDP）")
    ap.add_argument("--session", default="tax", help="（兼容）CDP 会话名；取数经 TAX_CDP_ENDPOINT 直连壳")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)

    s = sub.add_parser("search", help="关键词检索（七标签翻页合并去重）")
    s.add_argument("keyword")
    s.add_argument("-n", "--limit", dest="n", type=int, default=0)
    s.add_argument("--label", help="文件类标签，限定法规类型")
    s.add_argument("--aging", help="时效：全文有效/已修改/全文失效/全文废止/尚未生效")
    s.add_argument("--effect", help="效力等级：法律/行政法规/税务部门规章/税务规范性文件等")
    s.add_argument("--tax-type", help="税种，如 增值税")
    s.add_argument("--date-from", help="成文日期起，yyyy-mm-dd")
    s.add_argument("--date-to", help="成文日期止，yyyy-mm-dd")
    s.add_argument("--in-title", action="store_true", help="仅标题匹配")
    s.add_argument("--sort", choices=list(SORT_ORDERBY), default="date", help="排序：date(默认,日期降序)/date_asc/category/relevance")
    s.add_argument("--page", type=int, default=0, help="起始页（0 基，默认 0）")
    s.add_argument("--pages", type=int, default=1, help="每个标签抓取的页数（默认 1）")

    d = sub.add_parser("doc", help="文号定位（docType+docYear+docNo）")
    d.add_argument("doc_number")

    l = sub.add_parser("list", help="整栏清单（getFileListByCodeId，channelId 为 32 位哈希）")
    l.add_argument("channel_id")
    l.add_argument("--page", type=int, default=1)
    l.add_argument("--size", type=int, default=100)

    r = sub.add_parser("read", help="单篇正文（.arc_cont，排除 .zscont）")
    r.add_argument("url")
    r.add_argument("--max-len", type=int, default=12000)

    a = sub.add_parser("assoc", help="关联文件（自动截取短数字 id）")
    a.add_argument("article_id")

    pf = sub.add_parser("preference", help="减免税政策代码目录（实时取数，按代码/税种/关键词/时效筛选）")
    pf.add_argument("keyword", nargs="?", default="", help="关键词（多词空格分隔取 AND）")
    pf.add_argument("--code", default="", help="减免性质代码")
    pf.add_argument("--type", default="", help="收入种类（如 增值税）")
    pf.add_argument("--status", choices=["有效", "失效"], default="", help="条目时效（默认全部）")

    tr = sub.add_parser("treaty", help="税收条约专栏取数（专栏一览表/国家文件包/生效公告/交叉核验/官方入口）")
    ta = tr.add_subparsers(dest="action", required=True)
    ti = ta.add_parser("index", help="专栏三张表 + 一览表结构化清单（签署/生效/执行三列日期）")
    ti.add_argument("--table", default="", choices=["", "multilateral", "dta", "hksar_mcsar",
                                                    "taiwan", "exchange"])
    ti.add_argument("--country", default="", help="按国家/地区筛选（中英文均可）")
    tc = ta.add_parser("country", help="按国家/地区取三列日期 + 专属页整套 PDF 文件包（作准/整合文本分级）")
    tc.add_argument("country")
    tn = ta.add_parser("announcements", help="政策法规库生效执行公告 + 正文日期链抽取")
    tn.add_argument("keyword", help="国家名、关键词或文号")
    tn.add_argument("--limit", type=int, default=5)
    tv = ta.add_parser("verify", help="专栏三列日期 × 生效执行公告日期链交叉核验")
    tv.add_argument("country")
    tv.add_argument("--limit", type=int, default=3)
    tl = ta.add_parser("links", help="官方入口与配套产品直链 + 可达性与英文版更新日期")
    for act in ta.choices.values():  # --out 在条约子命令前后均可写
        add_out_argument(act)

    rk = sub.add_parser("risk", help="税务风险专题（看别人的风险/跨境风险/怎么防/查自己）")
    ra = rk.add_subparsers(dest="action", required=True)
    rp = ra.add_parser("portals", help="风险分层入口清单 + 同源可达性实测")
    rp.add_argument("--layer", default="", choices=["", "case_watch", "crossborder",
                                                    "prevention", "self_check", "third_party"])
    for act_name, act_help in (("cases", "税案通报与曝光案例条目"),
                               ("compliance", "合规经营 诚信纳税专题与合规纳税小课堂"),
                               ("crossborder", "税路通跨境风险案例/全球税讯/常见问题"),
                               ("prevention", "政策指引库与合规典型/信用修复案例")):
        pa = ra.add_parser(act_name, help=act_help)
        pa.add_argument("--limit", type=int, default=20)
    ra.add_parser("selfcheck", help="电子税务局风险疑点自查口径与对外合作方查询入口")
    for act in ra.choices.values():
        add_out_argument(act)

    inc = sub.add_parser("incentive", help="税收优惠专题（专题专栏/指引库/主题页/代码目录/问答/2026新法）")
    ia = inc.add_subparsers(dest="action", required=True)
    ip = ia.add_parser("portals", help="优惠五层入口清单 + 同源可达性实测")
    ip.add_argument("--layer", default="", choices=["", "entry", "topic", "filing", "qa", "newlaw"])
    for act_name, act_help in (("guides", "税费优惠政策专栏与政策指引库条目"),
                               ("topics", "绿色发展/脱贫攻坚等单项主题专题页条目"),
                               ("newlaw", "2026 增值税法优惠衔接公告入口与核对线索")):
        pa = ia.add_parser(act_name, help=act_help)
        pa.add_argument("--keyword", default="", help="标题关键词（多词取 AND）")
        pa.add_argument("--limit", type=int, default=20)
    ic = ia.add_parser("codes", help="减免税政策代码目录实时取数（复用 preference）")
    ic.add_argument("keyword", nargs="?", default="")
    ic.add_argument("--code", default="")
    ic.add_argument("--type", default="")
    ic.add_argument("--status", choices=["有效", "失效"], default="")
    ia.add_parser("qa", help="12366/政策问答/留言公开/即问即答汇编入口与口径边界")
    for act in ia.choices.values():
        add_out_argument(act)

    # 「我要查」八项服务统一入口（入口页 n810346/index.html）
    want = sub.add_parser("wantcheck", help="总局「我要查」八项服务统一入口")
    wa = want.add_subparsers(dest="action", required=True)
    wa.add_parser("list", help="八项服务元数据（离线）")
    wa.add_parser("index", help="实测总局栏目页八项入口与直链")
    wa.add_parser("policy", help="政策法规库（转 flk 实时检索入口）")
    wa.add_parser("invoice", help="发票查验（验证码人工识读边界）")
    for key in ("credit_a", "major_violation"):
        p = wa.add_parser(key, help=("纳税信用A级纳税人名单" if key == "credit_a" else "重大税收违法案件查询"))
        p.add_argument("--region", default="", help="按省份名称筛选省级入口")
    ta = wa.add_parser("tax_agent", help="涉税专业服务机构查询（12366 公告栏实时取数）")
    ta.add_argument("--tab", default="tsc5",
                    choices=["tsc5", "supervised", "dishonest", "unregistered"], help="公告栏页签")
    ta.add_argument("--keyword", default="", help="机构名称/法定代表人")
    ta.add_argument("--org-type", default="", choices=["", "01", "02", "03", "04", "05", "06", "99"],
                    help="机构类别代码")
    ta.add_argument("--region", default="", help="省份名称（映射地区代码）")
    ta.add_argument("--region-code", default="", help="地区代码（9 位如 144000000；8 位省级码自动补前缀 1）")
    ta.add_argument("--page", type=int, default=1, help="页码（1 基）")
    er = wa.add_parser("export_refund", help="出口退税率查询（商品代码/名称）")
    er.add_argument("--code", default="", help="商品代码")
    er.add_argument("--name", default="", help="商品名称")
    er.add_argument("--page", type=int, default=0, help="起始页（0 基）")
    er.add_argument("--pages", type=int, default=1, help="抓取页数")
    cf = wa.add_parser("cit_filing", help="企业所得税申报事项目录（PDF 实时解析）")
    cf.add_argument("--keyword", default="", help="事项关键词（多词空格取 AND）")
    cf.add_argument("--table-no", default="", help="表号（如 3）")
    cf.add_argument("--section", default="", help="章节关键词")
    ec = wa.add_parser("exemption_codes", help="减免税政策代码目录（xlsx 实时解析）")
    ec.add_argument("keyword", nargs="?", default="", help="关键词（多词空格取 AND）")
    ec.add_argument("--keyword", dest="keyword_flag", default="", help="关键词（等价位置参数）")
    ec.add_argument("--code", default="", help="减免性质代码")
    ec.add_argument("--type", default="", help="收入种类（如 增值税）")
    ec.add_argument("--status", choices=["", "有效", "失效"], default="", help="条目时效")
    for act in wa.choices.values():
        add_out_argument(act)

    init_cli(ap, sub)
    ns = ap.parse_args()
    setattr(ns, "keyword", getattr(ns, "keyword", "") or getattr(ns, "keyword_flag", ""))
    out = getattr(ns, "out", None)

    try:
        if ns.mode == "search":
            cfg = {
                "kw": ns.keyword, "n": ns.n, "labels": FILE_LABELS, "label": ns.label or "",
                "siteCode": SITE_CODE, "searchApi": SEARCH_API,
                "aging": ns.aging or "", "effect": ns.effect or "", "taxType": ns.tax_type or "",
                "dateFrom": ns.date_from or "", "dateTo": ns.date_to or "", "inTitle": bool(ns.in_title),
                "orderBy": SORT_ORDERBY[ns.sort],
                "page": max(0, ns.page), "pages": max(1, ns.pages),
            }
            data = _fetch(_INP_SEARCH, cfg)
            if _should_fallback(data):
                fb_cfg = {"kw": ns.keyword, "n": ns.n,
                          "channels": FALLBACK_CHANNELS, "size": 100,
                          "listApi": LIST_API}
                fb = _fetch(_INP_FALLBACK, fb_cfg, entry=WWW, wait_ms=300)
                if fb.get("status") in ("ok", "empty_confirmed"):
                    data = _merge_fallback(data, fb)
        elif ns.mode == "doc":
            cfg = {"doc": ns.doc_number.strip(), "siteCode": SITE_CODE, "searchApi": SEARCH_API}
            data = _fetch(_INP_DOC, cfg)
        elif ns.mode == "list":
            size = min(100, max(1, ns.size))
            cfg = {"channelId": ns.channel_id.strip(), "listApi": LIST_API, "page": max(1, ns.page), "size": size}
            data = _fetch(_INP_LIST, cfg)
        elif ns.mode == "read":
            data = _read_driver(ns.url, max(1000, ns.max_len))
        elif ns.mode == "preference":
            from preference import fetch_preference
            data = fetch_preference(keyword=ns.keyword, code=ns.code,
                                    type_=ns.type, status=ns.status)
        elif ns.mode == "treaty":
            data = fetch_treaty(**vars(ns))
        elif ns.mode == "risk":
            from risk import fetch_risk
            data = fetch_risk(**vars(ns))
        elif ns.mode == "incentive":
            from incentive import fetch_incentive
            data = fetch_incentive(**vars(ns))
        elif ns.mode == "wantcheck":
            from wantcheck import fetch_index, fetch_service
            from wantcheck_spec import service_list
            if ns.action == "list":
                data = {"mode": "wantcheck", "action": "list", "status": "ok",
                        "confirmed_empty": False, "rows": service_list(),
                        "provenance": {"endpoint": "https://www.chinatax.gov.cn/chinatax/n810346/index.html"}}
            elif ns.action == "index":
                data = fetch_index()
            else:
                data = fetch_service(ns.action, **{
                    k: getattr(ns, k, "") for k in (
                        "region", "keyword", "code", "name", "type", "status",
                        "tab", "org_type", "region_code", "page", "pages", "table_no", "section")})
        else:  # assoc
            cfg = {"articleId": ns.article_id.strip(), "assocApi": ASSOC_API}
            data = _fetch(_INP_ASSOC, cfg)
    except FetchError as exc:
        fail(SOURCE, ns.mode, out, exc.status, exc.message, exc.detail, TIER)

    code = finalize(
        data, SOURCE, ns.mode, out=out, authority_tier=TIER,
        summary_keys=("label_totals", "matched", "doc_number", "short_id", "container", "count", "pages"),
    )
    raise SystemExit(code)


if __name__ == "__main__":
    main()
