#!/usr/bin/env python3
"""微信公众号取数：主路走元宝 so.qq.com 纯 HTTP 取数接口（零 CDP 壳、零 WebView2 依赖），
搜狗微信 weixin.sogou.com（真实导航多跳 + DOM 解析）作兜底。

纯 HTTP 主路：Session GET 首页取 cookie → POST /searchweb/api/search/next-page，
按与页内 _YB_JS 完全同口径解析；实测约 2 s 返回 30 张带 mp.weixin.qq.com 直链的卡片。
CDP 兜底底座：pywebview 壳 + 进程内 Playwright connect_over_cdp 直连（scripts/fetch/_engine.py）。
取数 = 驱动侧（Python 导航到站点壳页）+ 页内 fetch / DOM 解析（页内 JS 经 _engine.evaluate_on 在壳页执行）。

两通道对比（同一批公众号文章、取数接口不同）：
  元宝 so.qq.com（主路）：结构化 JSON 取数接口，POST /searchweb/api/search/next-page，
    body {query, page, sp:{tab:"weixin_vertical"}}，请求头须另带
    x-original-uri: /iweixin?tab=weixin_article&query=<URL 编码词>，两枚缺一不可。
    卡片在 data.cards[].data.vm（title/summary/authorName/publishTime/jumpUrl），
    精确时间戳在 data.item.jsonData.pub_time（epoch 秒）。
    带 timings.search（通道命门：满档 700–1200ms，熔断短接 19–25ms），据此区分
    「通道短接（上游检索未执行）」与「真零命中」；但有频控窗口，间歇活批空回，不伪造结果。
  搜狗微信 weixin.sogou.com（兜底）：导航填词回车 → 多跳到 www.sogou.com/iweixin
    结果页 → DOM 解析卡片（标题/摘要/公众号/日期/mp.weixin.qq.com 直链），
    实测稳定可访问、卡片全带微信直链、账号/日期提取干净。

本源为实务解读层（T4），权威性低于法律与税务总局原文；取回的公众号观点只作线索，
须回官方源核验后方可采信。命中登录态/验证码/风控记 needs_human/blocked_antibot。
前置：元宝主路无需 CDP 壳；搜狗/CDP 兜底依赖 shell.py 开壳暴露 CDP 端口
（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""

import argparse
import datetime
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

import requests
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))  # 共用基座 _engine
from scripts.fetch import _engine as eng # noqa: E402
from scripts.fetch import pacing as _PC # noqa: E402
from scripts.core.ranking import SORT_CHOICES, account_tier, apply_rank_and_limit # noqa: E402

# 站点配置（站点改版时集中调整本配置区）
YB_HOME = "https://so.qq.com/"
YB_API = "/searchweb/api/search/next-page"
YB_TAB = "weixin_vertical"          # 公众号垂直档 tab 值（别名，页面 URL 上的 weixin_article 发进去会回 0 卡）
MP_HOST = "mp.weixin.qq.com"
# 通道命门阈值：timings.search 低于它即判「熔断短接」（上游检索未执行），不读成「站内没词」
YB_ALIVE_MS = 120
# 兜底通道：搜狗微信多跳
SG_HOME = "https://weixin.sogou.com/"
SG_SEARCH_INPUT = "input[name='query']"
SG_RESULT_HINTS = ("iweixin", "weixin")
SG_CARD_SEL = "li.js-result-card-data, li.result-card-wrap, .txt-box, .news-list li"

# ── 本地时间筛 / 限流冷却 / 跨进程节拍（§3.1 落地）──
# 参考 tax_wechat.py：站点 sp.timeFilter 在垂直档不执行（带与不带回同一批卡），故时间筛一律本地按发布日期做。
TIME_FILTER_DAYS = {"1d": 1, "1w": 7, "1m": 30, "1y": 365}   # 越界（如 2d）被 choices 拒
YB_COOLDOWN_SEC = 12.0      # 通道短接后冷却重发一次的时长（参考 NOTE §2 DEAD_COOLDOWN=12.0s）
# 跨进程最小请求间隔，单一派生自 pacing（公开名为进程内调用方正式入口）
YUANBAO_MIN_INTERVAL_SEC = YB_MIN_INTERVAL_SEC = float(_PC.MIN_INTERVAL["wechat"])
# 跨进程节拍文件：只存「上次请求时间戳」（限流状态），不存取回内容；非本地索引
YB_PACE_FILE = Path.home() / ".cache" / "tax-analysis-skill" / "wechat_yuanbao_pace.json"

# 页内 JS：元宝公众号垂直档取数（POST next-page + 剥私有区高亮符 + jumpUrl 白名单 + timings 判空）
_YB_JS = r"""
async cfg => {
    const t0 = performance.now();
    const enc = encodeURIComponent(cfg.kw);
    const headers = {
      'Content-Type': 'application/json',
      'x-original-uri': '/iweixin?tab=weixin_article&query=' + enc
    };
    let j;
    try {
      const r = await fetch(cfg.api, {method: 'POST', credentials: 'same-origin',
        headers, body: JSON.stringify({query: cfg.kw, page: 1, sp: {tab: cfg.tab}})});
      if (!r.ok) return {mode: 'search', keyword: cfg.kw, channel: 'yuanbao',
        httpError: 'HTTP ' + r.status, rows: [], total: 0};
      j = await r.json();
    } catch (e) {
      return {mode: 'search', keyword: cfg.kw, channel: 'yuanbao',
        apiError: String(e).slice(0, 200), rows: [], total: 0};
    }
    const raw = JSON.stringify(j);
    const cards = (j && j.cards) || [];
    const timings = (j && j.timings) || {};
    let alive = Number(timings.search);
    if (!isFinite(alive)) { try { alive = Number(String(timings.search).trim()); } catch (e) { alive = 0; } }
    // 剥站点高亮边界符（私有区 U+E40A/U+E40B）与标签
    const clean = s => String(s || '').replace(/[\uE400-\uE4FF]/g, '').replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim();
    const rows = [];
    let badLink = 0;
    const tokens = cfg.kw.toLowerCase().split(/\s+/).filter(Boolean);
    for (const c of cards) {
      if (!c || !c.data) continue;
      const vm = c.data.vm || {};
      const item = c.data.item || {};
      const jd = (item && item.jsonData) || {};
      const title = clean(vm.title);
      const link = String(vm.jumpUrl || '').trim();   // 只认 jumpUrl（host 是频道首页，点不进文章）
      let urlOk = false;
      if (link && /^https?:/.test(link)) {
        try { urlOk = new URL(link).host === cfg.mpHost; } catch (e) { urlOk = false; }
      }
      if (!urlOk) { if (title) badLink++; continue; }
      let date = clean(vm.publishTime);
      let ts = null;
      if (typeof jd.pub_time === 'number') {
        ts = jd.pub_time;
        if (!date) {
          const d = new Date(ts * 1000);
          date = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
        }
      }
      const rec = {title: title.slice(0, 80), account: clean(vm.authorName).slice(0, 40),
        date, timestamp: ts, url: link, summary: clean(vm.summary).slice(0, 300)};
      rows.push(rec);
    }
    // 页内 JS 交回全页卡片；排序与 -n 截断统一在 Python 侧 apply_rank_and_limit 执行
    const out = {mode: 'search', keyword: cfg.kw, channel: 'yuanbao', url: cfg.home,
      ms: Math.round(performance.now() - t0), timings: {search: timings.search},
      total: rows.length, rows: rows};
    // 通道命门：无卡且 timings.search 低于阈值 = 熔断短接（上游未检索），不报零命中
    if (rows.length === 0 && alive < cfg.aliveMs) {
      out.shortCircuit = true;
      out.diagnosis = '元宝通道短接（timings.search=' + (timings.search == null ? 'missing' : timings.search + 'ms')
        + '，上游检索未执行）；冷却后重试或改走搜狗兜底';
      return out;
    }
    // 相关性判读：基于全页卡片（非 -n 截断子集），整批无一张含检索词任一分词 = 推词兜底
    const hit = rows.some(r => {
      const hay = (r.title + ' ' + r.summary).toLowerCase();
      return tokens.some(t => hay.indexOf(t) >= 0);
    });
    if (out.rows.length && !hit) {
      out.pushFallback = true;
      out.diagnosis = '整批卡片无一张含检索词分词（推词兜底），结果不可直接采信';
    }
    out.badLink = badLink;
    if (raw.length > 0) out._rawLen = raw.length;
    return out;
}
"""

# 页内 JS：搜狗微信 DOM 多跳结果卡片解析（兜底）
_SG_JS = r"""
cfg => {
    const out = {mode: 'search', keyword: cfg.kw, channel: 'sogou', url: location.href,
      title: document.title.slice(0, 50), rows: []};
    const cards = [...document.querySelectorAll(cfg.cardSel)];
    const seen = new Set();
    for (const c of cards) {
      const txt = (c.innerText || '').trim().replace(/\n+/g, ' | ');
      if (!txt || txt.length < 15) continue;
      const links = [...c.querySelectorAll('a')].map(a => ({t: (a.innerText || '').trim(), h: a.href || ''}));
      const title = ((c.querySelector('h3 a, a')) || {}).innerText || '';
      const m = txt.match(/([\u4e00-\u9fa5\p{L}]{2,16})\s*\|\s*((?:19|20)\d{2}-\d{2}-\d{2})/);
      const acct = m ? m[1].trim() : '';
      const date = m ? m[2] : '';
      const mp = links.find(l => l.h.includes('mp.weixin.qq.com'));
      if (seen.has(title) || !title.trim()) continue;
      seen.add(title);
      out.rows.push({title: title.trim().slice(0, 80), account: acct.slice(0, 40), date,
        summary: txt.slice(0, 300), url: mp ? mp.h : ''});
    }
    out.total = out.rows.length;
    if (out.total === 0)
      out.diagnosis = '搜狗结果页已加载（' + location.host + '）但无结果卡片：可能触发反爬验证或确无结果，建议人工核对';
    return out;
}
"""


def _local_time_filter(rows: list, days: int) -> tuple:
    """按卡片发布日期本地筛选近 N 天（§3.1 时间筛本地化）。

    站点 sp.timeFilter 在垂直档不执行（带与不带回同一批卡，见参考 NOTE §1），故筛选一律本地做。
    优先级：epoch 秒 timestamp（元宝）> 日期串 date（搜狗）；两者都读不出的条目不计入并单独记账。
    窗口起点按本地时区日历天算（跨时区读数差一天，属已知边界）。全被窗清空时由调用方判 _zero_hit，
    不读成「站内没词」。返回 (kept_rows, note, undated)。
    """
    if days <= 0:
        return rows, "", 0
    now = datetime.datetime.now()
    cutoff = now - datetime.timedelta(days=days)
    kept, undated = [], 0
    for r in rows:
        kept_at = None
        ts = r.get("timestamp")
        if isinstance(ts, (int, float)) and ts > 0:
            kept_at = datetime.datetime.fromtimestamp(ts)
        else:
            d = str(r.get("date") or "").strip()
            m = d[:10].replace(".", "-")
            if len(m) == 10:
                try:
                    kept_at = datetime.datetime.strptime(m, "%Y-%m-%d")
                except ValueError:
                    kept_at = None
        if kept_at is None:
            undated += 1
            continue
        if kept_at >= cutoff:
            kept.append(r)
    label = {1: "1 天", 7: "1 周", 30: "1 月", 365: "1 年"}.get(days, f"{days} 天")
    if len(kept) == len(rows) and undated == 0:
        note = ""  # 一张没滤掉不写，免得「N 张里留 N 张」噪声
    else:
        note = f"已按发布日期本地筛近 {label}：{len(rows)} 张里留 {len(kept)} 张"
        if undated:
            note += f"；{undated} 张读不出发布日期未计入"
    return kept, note, undated


def _yuanbao_pace_gate() -> None:
    """跨进程串行节拍（§3.1 跨进程串行闸，最小安全锁）。

    参考 tax_wechat.yuanbao_gate：时间戳同时记在盘上（YB_PACE_FILE），
    使多进程并发时也能守住 YB_MIN_INTERVAL_SEC 最小间隔；只存取回时间戳（限流状态），不存内容。
    本管线当前单 worker 串行（scripts/fetch/_engine.py），多进程为可缓项——此锁只在真有并发时生效，单进程无副作用。
    """
    try:
        YB_PACE_FILE.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()
        last = 0.0
        if YB_PACE_FILE.exists():
            try:
                last = float(json.loads(YB_PACE_FILE.read_text(encoding="utf-8")).get("last", 0))
            except (OSError, ValueError, TypeError):
                last = 0.0
        wait = YB_MIN_INTERVAL_SEC - (now - last)
        if wait > 0:
            time.sleep(wait)
        YB_PACE_FILE.write_text(json.dumps({"last": time.time()}), encoding="utf-8")
    except (OSError, ValueError, TypeError):
        pass  # 节拍文件不可写不阻断取数，只记一次


def _total_caveat(data: dict, channel: str) -> None:
    """总数口径标注（§3.1）：两通道当页卡数都不等于站点总数。

    搜狗＝多跳单结果页（DOM 只解析当前结果页的卡片）；元宝＝垂直档 hasMore=false 单页（未翻后续页）。
    `total` 是当页解析出的卡片数，不是全站命中总数；有卡即标注口径，避免把当页数误读为全站命中数。
    无卡时不标（空结果另有 zero_hit/诊断）。"""
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows:
        return
    why = {"sogou": "搜狗多跳单结果页", "yuanbao": "元宝垂直档 hasMore=false 单页，未翻后续页"}.get(channel, channel)
    data["total_caveat"] = "当页卡数，非站点总数（" + why + "）"


# ── 纯 HTTP 元宝通道（零 CDP / 零 WebView2 壳）──
# 实测 GET 首页取 cookie + POST next-page 约 1.9 s 返回 30 张带 mp.weixin 直链的卡片。
# 与 _YB_JS 保持完全同口径：私有区高亮符剥离、jumpUrl 白名单、timings.search 判短接、
# 推词兜底判读；CDP 路径仅作为本通道失效时的兜底，避免 WebView2 渲染进程异常导致「未取到」。
_YB_HTTP_TIMEOUT = 8.0
_HIGHLIGHT_RE = re.compile(r"[\uE400-\uE4FF]")
_TAG_RE = re.compile(r"<[^>]+>")


def _clean_wechat_text(s) -> str:
    return re.sub(r"\s+", " ", _TAG_RE.sub("", _HIGHLIGHT_RE.sub("", str(s or "")))).strip()


def _parse_yuanbao_json(j: dict, kw: str) -> dict:
    """与 _YB_JS 等价的纯 Python 解析：卡片字段、短接判读、推词兜底判读。"""
    cards = (j or {}).get("cards") or []
    timings = (j or {}).get("timings") or {}
    try:
        alive = float(timings.get("search"))
    except (TypeError, ValueError):
        alive = 0.0
    rows = []
    bad_link = 0
    tokens = [t for t in str(kw or "").lower().split() if t]
    for c in cards:
        if not isinstance(c, dict) or not isinstance(c.get("data"), dict):
            continue
        data = c["data"]
        vm = data.get("vm") or {}
        item = data.get("item") or {}
        jd = (item.get("jsonData") or {}) if isinstance(item, dict) else {}
        title = _clean_wechat_text(vm.get("title"))[:80]
        link = str(vm.get("jumpUrl") or "").strip()
        try:
            url_ok = bool(link and re.match(r"^https?://", link)
                          and (urllib.parse.urlparse(link).hostname or "") == MP_HOST)
        except ValueError:
            url_ok = False
        if not url_ok:
            if title:
                bad_link += 1
            continue
        date = _clean_wechat_text(vm.get("publishTime"))
        ts = jd.get("pub_time") if isinstance(jd, dict) else None
        if not isinstance(ts, (int, float)):
            ts = None
        if ts is not None and not date:
            d = datetime.datetime.fromtimestamp(ts)
            date = d.strftime("%Y-%m-%d")
        rows.append({"title": title,
                     "account": _clean_wechat_text(vm.get("authorName"))[:40],
                     "date": date, "timestamp": ts, "url": link,
                     "summary": _clean_wechat_text(vm.get("summary"))[:300]})
    out = {"mode": "search", "keyword": kw, "channel": "yuanbao", "url": YB_HOME,
           "total": len(rows), "rows": rows, "timings": {"search": timings.get("search")}}
    if not rows and alive < YB_ALIVE_MS:
        out["shortCircuit"] = True
        out["diagnosis"] = ("元宝通道短接（timings.search="
                            + ("missing" if timings.get("search") is None else str(timings.get("search")) + "ms")
                            + "，上游检索未执行）；冷却后重试或改走搜狗兜底")
        return out
    if rows and tokens:
        hit = any(any(t in (r["title"] + " " + r["summary"]).lower() for t in tokens) for r in rows)
        if not hit:
            out["pushFallback"] = True
            out["diagnosis"] = "整批卡片无一张含检索词分词（推词兜底），结果不可直接采信"
    out["badLink"] = bad_link
    return out


def _search_yuanbao_http(kw: str) -> dict:
    """纯 HTTP 元宝公众号垂直档取数；任意网络/解析异常返回 0 卡供上层降级 CDP。"""
    try:
        s = requests.Session()
        s.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                                        "Chrome/159.0.0.0 Safari/537.36"})
        s.get(YB_HOME, timeout=_YB_HTTP_TIMEOUT)
        headers = {"Content-Type": "application/json",
                   "x-original-uri": "/iweixin?tab=weixin_article&query=" + urllib.parse.quote(kw)}
        r = s.post("https://so.qq.com" + YB_API, headers=headers,
                   json={"query": kw, "page": 1, "sp": {"tab": YB_TAB}},
                   timeout=_YB_HTTP_TIMEOUT)
        if r.status_code >= 400:
            return {"mode": "search", "keyword": kw, "channel": "yuanbao",
                    "httpError": "HTTP " + str(r.status_code), "rows": [], "total": 0}
        return _parse_yuanbao_json(r.json(), kw)
    except (requests.RequestException, ValueError, TypeError, KeyError) as e:
        return {"mode": "search", "keyword": kw, "channel": "yuanbao",
                "apiError": str(e)[:200], "rows": [], "total": 0}


def _search_yuanbao(kw: str, n: int = 0, cooldown: bool = True) -> dict:
    """兜底：导航 so.qq.com → 页内 POST next-page（垂直档）→ 解析卡片。

    跨进程节拍（_yuanbao_pace_gate）在取数前守住最小间隔；命中通道短接且允许冷却时，
    冷却 YB_COOLDOWN_SEC 秒后重发一次（参考 NOTE §2 DEAD_COOLDOWN），仍短接才返回；总数口径标注。
    页内 JS 不按 -n 截断（n 仅保留兼容参数）：时间筛与推词兜底须基于全页卡片。
    """
    _yuanbao_pace_gate()
    eng.navigate(YB_HOME, wait_ms=3000)
    data = eng.evaluate(_YB_JS, {"kw": kw, "n": 0, "api": YB_API, "tab": YB_TAB,
                                 "home": YB_HOME, "mpHost": MP_HOST, "aliveMs": YB_ALIVE_MS}) or {}
    if cooldown and data.get("shortCircuit"):
        time.sleep(YB_COOLDOWN_SEC)
        _yuanbao_pace_gate()
        retry = eng.evaluate(_YB_JS, {"kw": kw, "n": 0, "api": YB_API, "tab": YB_TAB,
                                      "home": YB_HOME, "mpHost": MP_HOST, "aliveMs": YB_ALIVE_MS}) or {}
        if retry.get("rows"):
            retry["fuse_cooldown_resend"] = True
            retry["diagnosis"] = ("首轮通道短接，冷却 " + str(int(YB_COOLDOWN_SEC)) + "s 重发后恢复；" + (retry.get("diagnosis") or ""))
            data = retry
    _total_caveat(data, "yuanbao")
    return data


def _search_sogou(kw: str, wait_ms: int = 2500) -> dict:
    """兜底：搜狗微信多跳 DOM 解析（weixin.sogou.com → www.sogou.com/iweixin）。"""
    eng.navigate(SG_HOME, wait_ms)
    box = eng.page().locator(SG_SEARCH_INPUT).first
    try:
        box.fill(kw, timeout=8000)
    except (TimeoutError, RuntimeError, OSError):
        pass
    eng.wait(300)
    try:
        box.press("Enter", timeout=5000)
    except (TimeoutError, RuntimeError, OSError):
        pass
    deadline = time.time() + 15
    while time.time() < deadline:
        target = eng.last_page()
        url = target.url
        if any(h in url for h in SG_RESULT_HINTS) and "weixin.sogou.com/" not in url:
            break
        time.sleep(0.5)
    eng.settle_load(wait_ms=wait_ms)
    return eng.evaluate_on(eng.last_page(), _SG_JS,
                           {"kw": kw, "cardSel": SG_CARD_SEL, "hints": list(SG_RESULT_HINTS)}) or {}


def _apply_time_filter(data: dict, time_filter: str) -> dict:
    """把本地时间筛应用到任一通道结果（搜狗/元宝通用，epoch 与日期串双轨）。§3.1 时间筛本地化。"""
    tf = (time_filter or "").lower()
    if tf in ("", "all"):
        return data
    days = TIME_FILTER_DAYS.get(tf)
    if days is None or not isinstance(data.get("rows"), list) or not data["rows"]:
        return data
    kept, note, undated = _local_time_filter(data["rows"], days)
    before = len(data["rows"])
    data["rows"] = kept
    data["total"] = len(kept)
    data["time_filter"] = tf
    label = {1: "1 天", 7: "1 周", 30: "1 月", 365: "1 年"}.get(days, str(days) + " 天")
    if kept:
        if note:
            data["time_filter_note"] = note
        return data
    # 全被窗清空：记 _zero_hit 成因（站点确有词、只是都不在窗内），不读成「站内没词」
    data["zero_hit"] = True
    data["time_filter_note"] = ("{} 张相关条目都不在所选时间窗（近 {}）内".format(before, label)
                                 + ("；{} 张读不出日期".format(undated) if undated else ""))
    return data


def _finalize_search(data: dict, kw: str, n: int, time_filter: str, sort: str) -> dict:
    """统一出口：本地时间筛 → 相关性排序 → -n 截断；补 account_tier 与截断损失统计。"""
    data = _apply_time_filter(data, time_filter)
    _total_caveat(data, str(data.get("channel") or ""))
    for row in data.get("rows") or []:
        if isinstance(row, dict):
            row["account_tier"] = account_tier(row)
    return apply_rank_and_limit(data, kw, sort, n)


def search_yuanbao_http(kw: str) -> dict:
    """进程内正式入口：元宝公众号纯 HTTP 检索（零 CDP 壳、零子进程）。"""
    return _search_yuanbao_http(kw)


def finalize_search(data: dict, kw: str, n: int, time_filter: str, sort: str) -> dict:
    """进程内正式入口：本地时间筛 → 相关性排序 → 截断，并补 account_tier。"""
    return _finalize_search(data, kw, n, time_filter, sort)


def _search(kw: str, n: int, channel: str, time_filter: str = "",
            sort: str = "relevance") -> dict:
    if channel == "sogou":
        data = _search_sogou(kw)
        _total_caveat(data, "sogou")
    elif channel == "yuanbao":
        data = _search_yuanbao_http(kw)
        if not data.get("rows"):
            fb = _search_yuanbao(kw, 0)
            if fb.get("rows"):
                data = fb
    else:
        # auto：纯 HTTP 元宝主路（零 CDP 壳、零 WebView2 依赖，实测 ~2 s）；
        # 命中短接时冷却重发一次，仍 0 卡才降 CDP 搜狗多跳 DOM 兜底。
        data = _search_yuanbao_http(kw)
        if data.get("shortCircuit"):
            time.sleep(YB_COOLDOWN_SEC)
            retry = _search_yuanbao_http(kw)
            if retry.get("rows"):
                retry["fuse_cooldown_resend"] = True
                data = retry
        if data.get("rows"):
            _total_caveat(data, "yuanbao")
            return _finalize_search(data, kw, n, time_filter, sort)
        sg = _search_sogou(kw)
        if sg.get("rows"):
            note = ("（元宝通道短接）" if data.get("shortCircuit") else "")
            sg["diagnosis"] = ("元宝 HTTP 本轮无有效卡片，已降搜狗兜底取数；" + note + (data.get("diagnosis") or ""))
            sg["fallback_from"] = "yuanbao_http"
            return _finalize_search(sg, kw, n, time_filter, sort)
        try:
            fb = _search_yuanbao(kw, 0)
        except Exception as e:
            fb = {"rows": [], "apiError": str(e)[:200]}
        if fb.get("rows"):
            note = ("（元宝通道短接）" if fb.get("shortCircuit") else "")
            fb["diagnosis"] = ("元宝 HTTP 与搜狗本轮均无有效卡片，已降 CDP 元宝兜底；"
                               + note + (data.get("diagnosis") or ""))
            fb["fallback_from"] = "yuanbao_http+sogou"
            return _finalize_search(fb, kw, n, time_filter, sort)
        data["diagnosis"] = (data.get("diagnosis") or "元宝与搜狗本轮均无有效卡片")
        return _finalize_search(data, kw, n, time_filter, sort)
    return _finalize_search(data, kw, n, time_filter, sort)


def main():
    from scripts.core.cli import init_cli
    init_cli()
    ap = argparse.ArgumentParser(description="微信公众号取数（主路元宝 so.qq.com 纯 HTTP，兜底搜狗微信/CDP）")
    ap.add_argument("--session", default="tax", help="（兼容）CDP 会话名；取数经 TAX_CDP_ENDPOINT 直连壳")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("search"); s.add_argument("keyword")
    s.add_argument("-n", "--limit", dest="n", type=int, default=0)
    s.add_argument("--sort", choices=SORT_CHOICES, default="relevance",
                   help="源内排序：relevance=本地相关性分层（默认且唯一，搜狗微信/元宝均无排序参数，2026-12-27 实测）")
    s.add_argument("--channel", default="auto", choices=["auto", "yuanbao", "sogou"],
                   help="取数通道：auto=元宝纯 HTTP 主路+搜狗兜底（默认）；yuanbao/sogou 强制单通道")
    s.add_argument("--time-filter", default="", choices=["", "all", "1d", "1w", "1m", "1y"],
                   help="本地时间筛（站点 sp.timeFilter 在垂直档不执行，一律本地按发布日期筛）：1d/1w/1m/1y，默认全收")
    r = sub.add_parser("read"); r.add_argument("url"); r.add_argument("--max-len", type=int, default=12000)
    o = sub.add_parser("open"); o.add_argument("url")
    init_cli(ap, sub)
    ns = ap.parse_args()
    if ns.mode == "search":
        data = _search(ns.keyword, ns.n, ns.channel, ns.time_filter, ns.sort)
    elif ns.mode == "read":
        data = eng.read_body(ns.session, ns.url, ns.max_len, 1200)
        data["mode"] = "read"
    else:
        data = eng.open_page(ns.session, ns.url, 1500)
        data["mode"] = "open"
    data.pop("_rawLen", None)
    # 两通道均无卡即已确认为空，避免统一信封把空搜索误判为上游故障。
    if ns.mode == "search" and not data.get("rows") and data.get("diagnosis"):
        data["confirmed_empty"] = True
    from scripts.core._common import finalize
    code = finalize(data, "wechat", ns.mode, out=ns.out, authority_tier="T4",
                    summary_keys=("channel", "title", "url", "total_caveat", "time_filter",
                                  "time_filter_note", "zero_hit", "fuse_cooldown_resend", "timings",
                                  "shortCircuit", "pushFallback", "fallback_from", "diagnosis",
                                  "sort", "truncation_loss"))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
