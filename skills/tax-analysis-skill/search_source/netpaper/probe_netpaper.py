#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中国税务报数字报体检 — 把 NOTE.md 里那些带日期的读数变成一条命令。

为什么需要它：八源里只有 netpaper 没有常驻探针件，重叠裁定那一节的账一直躺在
仓外的一次性探针里（2026-12-02 那四枚在 .tmp-inspect，跑完就没人能重放）。
NOTE 里的数字一旦变成"上次是谁说的"，下一次怀疑改版就没有对照入口。

它只读、不调模型、不下载文件；全项约 84 个请求（版面页 6＋重叠三式 67＋
专名反证 9＋期次清单 2）。数字报侧走 `scripts/engines/tax_paper.py` 的生产函数，
中国税网侧走 `search_source/ctaxnews/tax_ctax.py` 的 `search_ctax`——**两侧
都不手写请求**（references/source_defects.md 记过手写 GET 撞 404 误判端点失效）。
每发之间留 `tax_ctax.READ_INTERVAL` = 1 秒的礼节间隔。

判据分四项，缺一项就报在哪一项上，不静默跳过：
  1. 版面页锚文本可当标题用（一天三版三发，排掉「六版图一」这类占位图题）。
     这一项决定第 2 项的发数——能解标题，扩样就不必读文章页。
  2. 重叠裁定三式（A `match="title"` 原样带标点／B `q=` 整串／C `q=` 前 12 字），
     先打 A、C，两式都空才补 B；判据＝去空白与中文标点后标题字面互相包含。
     报三个数：总命中率、**按版次拆开**的命中率、A 与 C 的分歧枚数。
  3. 专名反证：六枚长词配出报窗全文检索，看 `total=0` 与那句出口话术；
     另抽三枚不带窗复打，验那个 0 不是窗口筛掉的。
  4. 期次清单月度枚数：判据只是方向（「不列＝没报」可用、反向不行），
     某轮枚数不是定值——2026-11-26 记 202611＝16 期，2026-12-02 已是 17 期。

Usage:
  python search_source/netpaper/probe_netpaper.py                 # 全项
  python search_source/netpaper/probe_netpaper.py --items 1       # 只量版面页
  python search_source/netpaper/probe_netpaper.py --items 2,3     # 重叠＋反证
  python search_source/netpaper/probe_netpaper.py --days 2026-11-24,2026-12-01
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
# 本探针所在的源自成一体，但生产件 tax_paper.py 在仓库 scripts/、兄弟源 tax_ctax
# 在 search_source/ctaxnews/，所以三枚路径都要挂（3.62.62 迁移后统一这个形状）。
# 名字带 _SP_ 前缀：别撞本文件自有的短名（这轮在 tax_gov_list.py 上栽过一次）。
import os as _SP_OS
import sys as _SP_SYS
_SP_SELF = _SP_OS.path.dirname(_SP_OS.path.abspath(__file__))
_SP_ROOT = _SP_OS.path.dirname(_SP_OS.path.dirname(_SP_SELF))
for _SP_P in (_SP_OS.path.join(_SP_ROOT, "scripts"),
              _SP_OS.path.join(_SP_ROOT, "search_source", "ctaxnews"),
              _SP_SELF):
    if _SP_OS.path.isdir(_SP_P) and _SP_P not in _SP_SYS.path:
        _SP_SYS.path.insert(0, _SP_P)
try:
    import tax_srcpath as _shared_path
except ImportError:
    pass
else:
    _shared_path.install()

import tax_ctax as CT  # noqa: E402
import tax_paper as TP  # noqa: E402

# 各项声明请求数。第 2 项那枚 67 按 2026-12-02 那轮的样算（25 枚可比标题，每枚
# 先发 A、C 两式＝50，三式都定位不到的 17 枚才补 B）——换日重跑标题枚数会浮动，
# 所以末尾「实发 / 声明」对账只报差额，差额本身不是失败。
COST = {1: 6, 2: 67, 3: 9, 4: 2}

DAYS = ("2026-11-24", "2026-12-01")
EDITIONS = (1, 6, 8)
# 专名反证那六枚：从 2026-12-02 那轮三式都定位不到的清单里挑的（都是专名或长短语，
# 不是被日期窗筛掉的那类）。换样本要连带改 NOTE 第四节那句。
PROPER_NOUNS = ("河南制造业", "雄安新区离境退税", "直播电商监管",
                "省委党校讲税课", "双提醒", "近千万未缴税款")
WINDOW = ("2026-11-27", "2026-12-02")
NOUNS_NOWINDOW = 3
MONTHS = ("202611", "202612")

# 版面页里文章锚的形状：href 带 content_<数字>.html，文本就是标题
# （2026-12-02 实测：node_06 六枚里四枚真题＋两枚「六版图一」占位）。
# 生产件的 _article_links 只取 href、不要文本，所以文本得自己解这一枚。
_ANCHOR_RE = re.compile(r'<a\b[^>]*content_(\d+)\.html[^>]*>(.*?)</a>', re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
# 归一字符集与 2026-12-02 那轮一致：空白 + 中文标点 + 半角标点
_DROP = " \t\r\n《》〈〉“”‘’\"'（）()【】[],，。.;；:：、!！?？—–~-·　"

STATS = {"requests": 0}


def _line(msg):
    print("  " + msg)


def _norm(s):
    return "".join(ch for ch in (s or "") if ch not in _DROP)


def _contains(a, b):
    """字面互相包含（两侧都归一）。判据同 NOTE 第四节，别顺手改成相似度。"""
    na, nb = _norm(a), _norm(b)
    return bool(na) and bool(nb) and (na in nb or nb in na)


def _layout_page(iso, edition):
    """取一枚版面页，交回 (status, err, html, url)。"""
    ym, dd = TP._norm_date(iso)
    url = TP.LAYOUT_URL.format(yyyymm=ym, dd=dd, nn="%02d" % edition)
    st, _f, html, err = TP._http_get(url)
    STATS["requests"] += 1
    return st, err, html or "", url


def item1_layout(days, editions):
    """版面页锚文本＝可当标题用的样（排掉占位图题）。"""
    _line("── 第 1 项 版面页锚文本（一天三版三发）")
    pages, titles = [], []
    for iso in days:
        for ed in editions:
            st, err, html, url = _layout_page(iso, ed)
            name = TP._edition_name(html) if not err else ""
            ym, dd = TP._norm_date(iso)
            got = []
            for aid, raw in _ANCHOR_RE.findall(html):
                clean = re.sub(r"\s+", " ", _TAG_RE.sub("", raw)).strip()
                if not clean:
                    continue
                got.append({"aid": aid, "title": clean,
                            "url": TP.CON_URL.format(yyyymm=ym, dd=dd, aid=aid)})
            kept = [g for g in got if not TP._is_image_piece(g["title"])]
            _line("%s 第 %d 版（%s）HTTP %s err=%r 锚 %d 枚、排占位后 %d 枚、bytes=%d" % (
                iso, ed, name or "-", st, err, len(got), len(kept), len(html)))
            pages.append({"date": iso, "edition": ed, "status": st, "err": err,
                          "anchors": len(got), "comparable": len(kept)})
            for g in kept:
                titles.append({"date": iso, "edition": ed, "edition_name": name,
                               "title": g["title"], "url": g["url"]})
    if not titles:
        _line("!! 一枚可比标题都没解出来——要么这几天都没出报，要么版面改版；"
              "第 2 项无从下手，NOTE 第四节那三条读数本轮不可复算")
    _line("版面页 %d 发，可比标题 %d 枚" % (len(pages), len(titles)))
    return titles, pages


def _search(title, **kw):
    """一发生产检索。命中判据跑在**全部**取回行上（`titles` 是全表），存进读数的
    只是前三题面当样本——打印全表会把日志撑爆，但判据不能只跑这三行。"""
    out = CT.search_ctax(title, size=5, session=_CTAX_SESSION, **kw)
    STATS["requests"] += 1
    got = out.get("results") or []
    titles = [g.get("title", "") for g in got]
    return {"total": out.get("total"), "n": len(got), "titles": titles[:3],
            "status": out.get("_status", ""),
            "hit": any(_contains(title, x) for x in titles)}


_CTAX_SESSION = None


def item2_overlap(titles):
    """重叠裁定三式。报总数、按版次拆开、报 A 与 C 的分歧。"""
    global _CTAX_SESSION
    _CTAX_SESSION = CT._make_session()
    _line("── 第 2 项 重叠裁定三式（A 整题 match=title／C 前 12 字 q=，两空补 B）")
    rows = []
    for i, t in enumerate(titles, 1):
        title = t["title"]
        rec = dict(t)
        a = _search(title, match="title")
        time.sleep(CT.READ_INTERVAL)
        head = title[:12]
        c = _search(head, match="content") if len(_norm(head)) >= 4 else {}
        if c:
            time.sleep(CT.READ_INTERVAL)
        b = {}
        if not (a["hit"] or c.get("hit")):
            b = _search(title, match="content")
            time.sleep(CT.READ_INTERVAL)
        rec["A"], rec["C"], rec["B"] = a, c, b
        same = bool(a["hit"] or c.get("hit") or b.get("hit"))
        rows.append(rec)
        _line("[%2d/%2d] %s A=%s C=%s B=%s｜第%d版｜%s" % (
            i, len(titles), "同稿" if same else "定位不到",
            a["hit"], c.get("hit", "-"), b.get("hit", "-"), t["edition"], title[:26]))
    return rows


def item3_nouns():
    """专名反证：带窗六枚＋不带窗三枚，验那个 0 不是窗口筛掉的。"""
    _line("── 第 3 项 专名反证（窗 %s..%s）" % WINDOW)
    zeros = 0
    for w in PROPER_NOUNS:
        out = CT.search_ctax(w, size=5, date_from=WINDOW[0], date_to=WINDOW[1],
                             session=_CTAX_SESSION)
        STATS["requests"] += 1
        total = out.get("total")
        zeros += 1 if not total else 0
        _line("   %-12s total=%-5s 行数=%-2d status=%r" % (
            w, total, len(out.get("results") or []), (out.get("_status") or "")[:40]))
        time.sleep(CT.READ_INTERVAL)
    wide = []
    for w in PROPER_NOUNS[:NOUNS_NOWINDOW]:
        out = CT.search_ctax(w, size=5, session=_CTAX_SESSION)
        STATS["requests"] += 1
        got = out.get("results") or []
        first = (got[0].get("title", "") if got else "")[:44]
        wide.append((w, out.get("total"), first))
        _line("   不带窗 %-12s total=%-5s 首题=%r" % (w, out.get("total"), first))
        time.sleep(CT.READ_INTERVAL)
    _line("带窗六枚里 total=0 的 %d 枚；不带窗仍为 0 的 %d／%d 枚（那 1 枚命中的是别稿）" % (
        zeros, sum(1 for _w, t, _f in wide if not t), len(wide)))
    return zeros, wide


def item4_period():
    """期次清单枚数（判方向，不判定值）。"""
    _line("── 第 4 项 期次清单")
    for ym in MONTHS:
        dates, ok = TP.list_period_dates(ym, use_cache=False)
        STATS["requests"] += 1
        _line("   %s 取到了吗=%s 期次 %d 枚 尾六枚=%s" % (ym, ok, len(dates), dates[-6:]))
        if not ok:
            _line("   !! 这枚清单这一轮没读成（网络／非 200／解不出日期）——"
                  "不能读成那个月一枚报都没有")


def _report_overlap(rows):
    """NOTE 第四节那三条判据的当轮复算。"""
    same = [r for r in rows if r["A"]["hit"] or r["C"].get("hit") or r["B"].get("hit")]
    miss = [r for r in rows if r not in same]
    rate = 100.0 * len(same) / max(1, len(rows))
    print("── 汇总")
    _line("同稿 %d 枚／定位不到 %d 枚＝命中率 %.1f%%（NOTE 记 2026-12-02 那轮 32.0%%）" % (
        len(same), len(miss), rate))
    by_ed = {}
    for r in rows:
        hit = bool(r["A"]["hit"] or r["C"].get("hit") or r["B"].get("hit"))
        g = by_ed.setdefault(r["edition"], [0, 0])
        g[1] += 1
        g[0] += 1 if hit else 0
    for ed in sorted(by_ed):
        got, tot = by_ed[ed]
        _line("   第 %d 版：%d/%d＝%.0f%%" % (ed, got, tot, 100.0 * got / max(1, tot)))
    _line("   ↑ 按版次拆开才是「不进聚合」的凭据（NOTE：头版 60%／税务全版 29%／实务版 0%）")
    a_only = [r for r in rows if r["A"]["hit"] and not r["C"].get("hit")]
    c_only = [r for r in rows if r["C"].get("hit") and not r["A"]["hit"]]
    _line("A 命中而 C 不中 %d 枚；C 命中而 A 不中 %d 枚（NOTE 记 0 与 1——"
          "只看 A 就下「站点没有」的结论是错的）" % (len(a_only), len(c_only)))
    for r in c_only[:3]:
        _line("   C-only：%r" % r["title"][:48])
    nonzero = [r for r in miss if (r["A"]["total"] or 0) + (r["C"].get("total") or 0)
               + (r["B"].get("total") or 0)]
    _line("三式都定位不到而 total 非零的 %d 枚（NOTE 记 1 枚，那就是标题真不一样）" % len(nonzero))
    for r in nonzero[:3]:
        _line("   异题嫌疑：%r A/C/B total=%s/%s/%s" % (
            r["title"][:34], r["A"]["total"], r["C"].get("total"), r["B"].get("total")))


ITEMS = {1: "版面页锚文本", 2: "重叠裁定三式", 3: "专名反证", 4: "期次清单"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="中国税务报数字报站点体检（只读）")
    ap.add_argument("--items", default="", help="逗号分隔的项号，缺省全跑")
    ap.add_argument("--days", default=",".join(DAYS), help="取哪几天的版面页")
    ap.add_argument("--editions", default=",".join(str(e) for e in EDITIONS),
                    help="取哪几版")
    ap.add_argument("--out", default="",
                    help="把逐枚读数另存到这份 JSON（默认只打屏——其余六源的探针都不往仓里落盘）")
    args = ap.parse_args(argv)

    want = {int(x) for x in re.findall(r"\d+", args.items)} or set(ITEMS)
    days = tuple(d.strip() for d in args.days.split(",") if d.strip())
    editions = tuple(int(e) for e in re.findall(r"\d+", args.editions))
    declared = sum(COST[i] for i in want)
    print("netpaper 体检：项 %s；声明 %d 发" % (sorted(want), declared))

    titles, rows = [], []
    if 1 in want or 2 in want:
        titles, _pages = item1_layout(days, editions)
    if 2 in want:
        rows = item2_overlap(titles)
        _report_overlap(rows)
    if 3 in want:
        if _CTAX_SESSION is None:
            globals()["_CTAX_SESSION"] = CT._make_session()
        item3_nouns()
    if 4 in want:
        item4_period()

    print("实发 / 声明：%d / %d（第 2 项随可比标题枚数浮动，差额不是失败）" % (
        STATS["requests"], declared))
    if args.out:
        out = {"requests": STATS["requests"], "declared": declared,
               "days": list(days), "editions": list(editions),
               "comparable_titles": len(titles),
               "rows": [{k: v for k, v in r.items() if k in
                         ("date", "edition", "title", "A", "B", "C")} for r in rows]}
        dest = Path(args.out)
        dest.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print("WROTE", dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
