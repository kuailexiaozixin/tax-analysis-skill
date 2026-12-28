#!/usr/bin/env python3
"""税屋取数：search/doc/list/read 四模式（统一信封 + 进程内 CDP）。

技术底座：pywebview 壳 + 进程内 Playwright connect_over_cdp 直连。
取数 = 驱动侧（Python 导航到站点壳页）+ 页内 fetch（页内 JS 经 _engine.evaluate 在壳页执行）。
  search  POST /e/search/index.php 后只解析结果区 .left2c .xwt2（30 条/页），不含页头/侧栏导航；
          提取 searchid 与最大页，--page（0 基）/--pages 翻页；返回站点总数；只返回元数据，不抓正文；
  doc     文号三档变换（半角→全角→去机关名核心文号），show=title 检索后按标题命中；
  list    任意清单页翻页取链接（栏目/标签统一为"给URL翻页取链接"）；
  read    单篇正文（续页拼接 + 时效标记 + 元信息，日期转 ISO）；
统一信封/退出码/UTF-8 由 scripts/core/_common.py 提供。
前置：shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))  # 共用基座 _engine
from scripts.fetch import _engine as eng # noqa: E402
from scripts.core._common import COMMON_JS as _COMMON_JS
from scripts.core.ranking import SORT_CHOICES, apply_rank_and_limit # noqa: E402
from scripts.core._common import FetchError, fail, finalize, setup_stdio # noqa: E402

SOURCE = "shui5"
TIER = "T4"
# 站点搜索配置（站点改版时集中调整本配置区）
SITE = "https://www.shui5.cn/"
SEARCH_ENDPOINT = "/e/search/index.php"
SEARCH_FIELDS = {"tbname": "article", "tempid": "2",
                 "show": "title,keyboard,smalltext", "Submit": "站内搜税"}
ARTICLE_RE = r"/article/\w+/\d+\.html"
BODY_SELECTORS = "#js_content,.arcContent,.left2"
# 时效标记值域（站点标题方括号标记）
STATUS_MARK = "条款失效|全文失效|条款废止|全文废止|条款修订"
MAX_CONT = 12  # 长文续页上限

# WAF / 限流判据与冷却策略（提入配置区，单一修改源）
# 阿里云 WAF JS 挑战页认 arg1 + renderData 两枚字面（须同时命中，不认字节数：模板改文案即漂）
WAF_MARKS = ("arg1", "renderData")
# 站点提示页文案（三份页不共用，按各自文案判）
RATE_LIMIT_MARK = "系统限制的搜索时间间隔"   # 搜索间隔限流页＝请求过密
SEARCH_MIN_GAP_MS = 3000   # 站点检索最小间隔（站点提示页明写的检索间隔）
WAF_COOLDOWN_MS = 60000   # WAF/限流冷却时长（站点实测 60–90s，取 60s 下限）
WAF_RETRY = 1             # 冷却后重试次数（至多一次；仍命中 → blocked_antibot）

# 2026-12-23 闭环验证：两次检索间隔不足 3 秒时会命中频控页（blocked_antibot），
# 即使生产口径（wait_ms=1000）也不能根治连续检索。本站点的 3 秒检索间隔须在
# _fetch 入口以等待闸强制守住，避免每次都依赖 60s 冷却重试兜底。
PACE_FILE = Path.home() / ".cache" / "tax-analysis-skill" / "shui5_pace.json"


def _pace_gate() -> None:
    """两次检索间隔最小闸（SEARCH_MIN_GAP_MS），跨进程持久化时间戳。

    参考 wechat 元宝闸（_yuanbao_pace_gate）：节奏时间戳写在磁盘，多进程
    并发时也能守住最小间隔；只存取时间戳，不存内容。节拍文件不可写不
    阻断取数，只一次失败即 pass。
    """
    try:
        PACE_FILE.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()
        last = 0.0
        if PACE_FILE.exists():
            try:
                last = float(json.loads(PACE_FILE.read_text(encoding="utf-8")).get("last", 0))
            except (OSError, ValueError, TypeError):
                last = 0.0
        wait = SEARCH_MIN_GAP_MS / 1000.0 - (now - last)
        if wait > 0:
            time.sleep(wait)
        PACE_FILE.write_text(json.dumps({"last": time.time()}), encoding="utf-8")
    except (OSError, ValueError, TypeError):
        pass

# 页内公共 JS：日期/状态解析 + 正文提取（续页拼接 + 时效标记 + 元信息）
sys.path.insert(0, str(Path(__file__).resolve().parent))
from js_templates import _COMMON, _INP_SEARCH, _INP_DOC, _INP_LIST, _INP_READ  # noqa: E402

def _fetch(fn_js: str, cfg: dict, wait_ms: int = 1000,
           nav_wait: str = "commit") -> dict:
    """导航到壳页 → 页内取数；命中 WAF/限流时按配置冷却并重试（至多 WAF_RETRY 次）。

    nav_wait：入口导航等待策略。默认 'commit'（search/doc/list 仅页内 fetch，
    入口页不作正文提取，首字节即返回可省整页 DOM 解析）；read 需从 DOM 提取正文，
    调用方传 'domcontentloaded'。WAF JS 挑战依赖页面脚本执行，commit 时未执行；
    站点有 WAF 挑战链时须先完成挑战再进入本函数。
    """
    try:
        _pace_gate()
        eng.navigate(SITE, wait_ms, wait_until=nav_wait)
    except eng.ShellNotReady as exc:
        raise FetchError("shell_unavailable", str(exc)) from exc
    data = eng.evaluate(fn_js, cfg) or {}
    for _ in range(WAF_RETRY):
        if data.get("_cool") not in ("waf", "rate"):
            break
        eng.wait(WAF_COOLDOWN_MS)
        data = eng.evaluate(fn_js, cfg) or {}
    if data.get("_cool") in ("waf", "rate"):
        which = data["_cool"]
        data["status"] = "blocked_antibot"
        data["diagnosis"] = (f"命中{'阿里云 WAF JS 挑战页' if which == 'waf' else '站点搜索间隔限流页'}，"
                              f"冷却 {WAF_COOLDOWN_MS // 1000}s 并重试 {WAF_RETRY} 次仍被拦；"
                              "按客观边界记录")
        data.setdefault("warnings", []).insert(0, {"code": "waf_cooled", "message": data["diagnosis"]})
    data.pop("_cool", None)
    return data



def main() -> None:
    setup_stdio()
    from scripts.core._common import init_cli
    init_cli()
    ap = argparse.ArgumentParser(description="税屋取数：search/doc/list/read（统一信封 + 进程内 CDP）")
    ap.add_argument("--session", default="tax", help="（兼容）CDP 会话名；取数经 TAX_CDP_ENDPOINT 直连壳")
    ap.add_argument("--out")
    ap.add_argument("--max-len", type=int, default=None, help="正文最大字符数（也可写在 read/doc 子命令后）")
    sub = ap.add_subparsers(dest="mode", required=True)

    p = sub.add_parser("search", help="关键词检索（结果区元数据，不抓正文）")
    p.add_argument("keyword")
    p.add_argument("-n", "--limit", dest="n", type=int, default=0)
    p.add_argument("--sort", choices=SORT_CHOICES, default="relevance",
                   help="源内排序：relevance=本地相关性分层（默认且唯一，官方搜索接口无排序参数，2026-12-27 实测）")
    p.add_argument("--page", type=int, default=0, help="起始页（0 基，默认 0）")
    p.add_argument("--pages", type=int, default=1, help="抓取页数（默认 1，每页 30 条）")

    p = sub.add_parser("doc", help="文号定位（半角→全角→去机关名三档）")
    p.add_argument("doc_number")
    p.add_argument("-n", "--limit", dest="n", type=int, default=0)
    p.add_argument("--sort", choices=SORT_CHOICES, default="relevance",
                   help="源内排序：relevance=本地相关性分层（默认且唯一，官方搜索接口无排序参数，2026-12-27 实测）")
    p.add_argument("--body-n", type=int, default=5)
    p.add_argument("--max-len", type=int, default=None)

    p = sub.add_parser("list", help="任意清单页翻页取链接")
    p.add_argument("url")
    p.add_argument("--pages", type=int, default=1)

    p = sub.add_parser("read", help="单篇正文（续页拼接 + 时效标记 + 元信息）")
    p.add_argument("url")
    p.add_argument("--max-len", type=int, default=None)

    init_cli(ap, sub)
    ns = ap.parse_args()
    out = getattr(ns, "out", None)
    base = {"fields": SEARCH_FIELDS, "endpoint": SEARCH_ENDPOINT, "artRe": ARTICLE_RE, "site": SITE,
            "sel": BODY_SELECTORS, "status": STATUS_MARK, "tipMax": 300, "maxCont": MAX_CONT,
            "wafMarks": list(WAF_MARKS), "rateMark": RATE_LIMIT_MARK,
            "maxLen": max(1000, ns.max_len if ns.max_len is not None else 12000)}

    try:
        if ns.mode == "search":
            cfg = dict(base, kw=ns.keyword, n=ns.n, sort=ns.sort,
                       page=max(0, ns.page), pages=max(1, ns.pages))
            data = _fetch(_INP_SEARCH, cfg)
            apply_rank_and_limit(data, ns.keyword, ns.sort, ns.n)
        elif ns.mode == "doc":
            cfg = dict(base, kw=ns.doc_number, n=ns.n, sort=ns.sort, bodyN=max(0, ns.body_n))
            data = _fetch(_INP_DOC, cfg)
            apply_rank_and_limit(data, ns.doc_number, ns.sort, ns.n)
        elif ns.mode == "list":
            cfg = dict(base, url=ns.url, pages=max(1, ns.pages))
            data = _fetch(_INP_LIST, cfg)
        else:
            cfg = dict(base, url=ns.url)
            data = _fetch(_INP_READ, cfg, nav_wait="domcontentloaded")
    except FetchError as exc:
        fail(SOURCE, ns.mode, out, exc.status, exc.message, exc.detail, TIER)

    code = finalize(
        data, SOURCE, ns.mode, out=out, authority_tier=TIER,
        summary_keys=("searchid", "max_page", "pages", "queries_tried", "used_query", "statusMark",
                      "canonical_status", "continuityPages", "date", "truncated", "sort",
                      "truncation_loss"),
    )
    raise SystemExit(code)


if __name__ == "__main__":
    main()
