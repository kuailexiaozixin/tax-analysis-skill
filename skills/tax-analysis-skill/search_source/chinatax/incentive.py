#!/usr/bin/env python3
"""国家税务总局「税收优惠」专题取数工具（chinatax 源适配层内）。

定位：不新增适配源，复用 chinatax 现有 CDP 底座（scripts/fetch/_engine.py）、
HTML 解析（treaty._parse_html / _cache_html）与统一信封（scripts/core/_common.py）。

按官方五层体系组织，对应「先找到专题 → 看懂体例 → 落到申报」：
  1. 专题专栏 + 政策指引库：税费优惠政策专题专栏（n1636341/index.html）、
     政策法规库「政策指引」专栏（fgk c100022/publist_zczy.html，15 部指引）。
  2. 单项主题专题页：绿色发展（c102153/common_list_lsfz.html）、
     脱贫攻坚/老少边穷（c101404/common_list_tpgj_1.html）、双创、小微等。
  3. 申报落地：减免税政策代码目录（实时取数，复用 preference.fetch_preference，每月更新，
     代码用于「减免性质代码」栏、项目名称用于「减免项目」栏）。
  4. 问答与口径：12366 纳税服务平台、政策问答、留言公开、即问即答汇编（294 个口径，
     明确「不作为税收执法依据，政策执行以正式文件为准」）。
  5. 2026 新法衔接与追新：《增值税法》及实施条例自 2026-01-01 施行；
     财政部 税务总局公告2026年第10号《关于增值税法施行后增值税优惠政策衔接事项的公告》
     为当前优惠检索第一优先级；配合 fgk 最新文件/政策解读追新。

合规边界：
  - 指引、专题、即问即答汇编均为辅导参考资料，不作为税收执法依据；
    最终以正式文件、法规原文与生效公告为准；
  - 优惠有时效与叠加规则，查到「有这个优惠」后须再核执行期限、享受条件、
    分别核算义务与放弃减免的 36 个月锁定；失效条目不得作现行优惠依据。
"""
from __future__ import annotations

import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.core._common import FetchError  # noqa: E402
from risk import extract_list_items  # noqa: E402
from treaty import WWW, _cache_html  # noqa: E402

SOURCE = "chinatax"
TIER = "T1"
FGK = "https://fgk.chinatax.gov.cn"

PORTALS = [
    {"key": "preference_column", "name": "「税费优惠政策」专题专栏", "layer": "entry",
     "url": "https://www.chinatax.gov.cn/chinatax/n1636341/index.html", "authority_tier": "T1",
     "use": "总局专题专栏入口，与合规经营诚信纳税、税路通、便民办税春风行动并列"},
    {"key": "guide_library", "name": "政策法规库「政策指引」专栏", "layer": "entry",
     "url": "https://fgk.chinatax.gov.cn/zcfgk/c100022/publist_zczy.html", "authority_tier": "T1",
     "use": "15 部指引，优惠类为主体；体例：享受主体/优惠内容/享受条件/享受方式/政策依据/政策案例"},
    {"key": "green_topic", "name": "支持绿色发展税费优惠政策指引（专题页）", "layer": "topic",
     "url": "https://www.chinatax.gov.cn/chinatax/c102153/common_list_lsfz.html", "authority_tier": "T1",
     "use": "四大部分 56 项（环境保护/节能环保/资源综合利用/低碳产业），条目式展开四段式"},
    {"key": "poverty_topic", "name": "支持脱贫攻坚/老少边穷税收优惠专题页", "layer": "topic",
     "url": "https://www.chinatax.gov.cn/chinatax/c101404/common_list_tpgj_1.html", "authority_tier": "T1",
     "use": "按基础设施建设、农田水利、农民住宅、小微企业税收优惠分组"},
    {"key": "code_catalog", "name": "减免税政策代码目录", "layer": "filing",
     "url": "https://www.chinatax.gov.cn/chinatax/n810346/index.html", "authority_tier": "T1",
     "use": "每月更新；收入种类/减免大类小类/减免性质代码/政策名称/优惠条款/减免项目名称/关联条款"},
    {"key": "12366_platform", "name": "12366 纳税服务平台与智能咨询", "layer": "qa",
     "url": "https://12366.chinatax.gov.cn/", "authority_tier": "T1",
     "use": "税收优惠查询、税费政策专栏、即问即答口径检索；智能咨询答复仅供参考"},
    {"key": "fgk_qa", "name": "政策法规库「政策问答」与官网「留言公开」", "layer": "qa",
     "url": "https://fgk.chinatax.gov.cn/zcfgk/index.html", "authority_tier": "T1",
     "use": "口径核实；即问即答汇编 8 大类 34 专题 294 个答复口径明确不作为执法依据"},
    {"key": "gov_cut_tax", "name": "中国政府网「减税降费」主题服务", "layer": "qa",
     "url": "https://www.gov.cn/fuwu2016/zt/sscw/jsjf/", "authority_tier": "T1",
     "use": "小微与个体工商户所得税优惠、小规模免征增值税、留抵退税等文件聚合"},
    {"key": "newlaw_2026", "name": "财政部 税务总局公告2026年第10号（增值税优惠衔接）", "layer": "newlaw",
     "url": "https://fgk.chinatax.gov.cn/zcfgk/index.html", "authority_tier": "T1",
     "use": "2026-01-01 起增值税法及实施条例施行后的优惠衔接第一优先级；须在 fgk 以公告文号定位原文核验"},
    {"key": "fgk_latest", "name": "政策法规库「最新文件/政策解读」", "layer": "newlaw",
     "url": "https://fgk.chinatax.gov.cn/zcfgk/index.html", "authority_tier": "T1",
     "use": "追新延续类公告（公共租赁住房、养老托育家政、境外机构投资境内债券市场等）"},
]

BOUNDARY_NOTES = [
    "指引、专题、汇编与智能咨询均为辅导参考，不作为税收执法依据；以正式文件、法规原文和生效公告为准。",
    "优惠有时效与叠加规则：查到「有这个优惠」后务必再核执行期限、享受条件、分别核算义务与放弃减免的 36 个月锁定。",
    "减免税政策代码目录仅收录现行有效中央层面政策；地方政府依法制定的本地优惠以各地税务机关发布为准；失效条目不得作现行依据。",
]

# 2026 新法衔接线索（须回官方原文核验，不作为执法口径）
NEWLAW_2026_HINTS = [
    {"key": "vat_law_effective", "hint": "《增值税法》及实施条例自 2026-01-01 施行",
     "verify": "以 fgk 法规原文为准"},
    {"key": "announcement_10", "hint": "财政部 税务总局公告2026年第10号《关于增值税法施行后增值税优惠政策衔接事项的公告》为优惠检索第一优先级",
     "verify": "按文号在 fgk 定位公告原文逐条核对免税清单与执行期限"},
    {"key": "threshold", "hint": "小规模纳税人起征点线索：月 10 万/季 30 万（不含税），按次每次（日）1000 元；差额征税按差额后销售额判定",
     "verify": "以公告原文为准"},
    {"key": "separate_accounting", "hint": "分别核算免税、减税项目销售额，未分别核算不得享受；可放弃免税减税，一经选择 36 个月内不得变更",
     "verify": "以公告原文为准"},
]


def portal_rows(layer: str = "") -> list[dict]:
    """按层筛选优惠专题入口并补统一字段（离线纯函数）。"""
    if layer and layer not in {p["layer"] for p in PORTALS}:
        raise FetchError("unsupported", f"未知优惠分层: {layer}")
    return [dict(p, uid=f"chinatax:incentive:{p['key']}", source=SOURCE,
                 title=p["name"]) for p in PORTALS if not layer or p["layer"] == layer]


def fetch_portals(layer: str = "") -> dict:
    """优惠专题入口清单 + 同源可达性与更新日期实测。"""
    rows = portal_rows(layer)
    official = [r["url"] for r in rows
                if r["url"].startswith(("https://www.chinatax.gov.cn", "https://fgk.chinatax.gov.cn"))]
    html_map = _cache_html(list(dict.fromkeys(official)))
    out = []
    for r in rows:
        text = html_map.get(r["url"]) if r["url"] in html_map else None
        out.append(dict(r, reachable=(None if text is None else bool(text)),
                        updated=_extract_updated(text) if text else ""))
    return {
        "mode": "incentive", "action": "portals", "layer": layer,
        "status": "ok" if out else "empty_confirmed", "confirmed_empty": not out,
        "rows": out, "total": len(out), "returned": len(out),
        "boundary_notes": list(BOUNDARY_NOTES),
        "provenance": {"endpoint": WWW, "channel": "t2", "section": "税收优惠五层专题入口"},
        "warnings": [], "errors": [],
    }


def _extract_updated(text: str) -> str:
    m = re.search(r"页面生成时间\s*(\d{4}-\d{2}-\d{2})", text)
    return m.group(1) if m else ""


def fetch_list(action: str, keyword: str = "", limit: int = 20) -> dict:
    """按动作取指引/专题页条目：guides / topics / newlaw。"""
    keys = {
        "guides": ("guide_library", "preference_column"),
        "topics": ("green_topic", "poverty_topic"),
        "newlaw": ("newlaw_2026", "fgk_latest"),
    }
    if action not in keys:
        raise FetchError("unsupported", f"未知优惠栏目动作: {action}")
    pmap = {p["key"]: p for p in PORTALS}
    urls = list(dict.fromkeys(pmap[k]["url"] for k in keys[action]))
    html_map = _cache_html(urls)
    rows = []
    for k in keys[action]:
        p = pmap[k]
        text = html_map.get(p["url"], "")
        if not text:
            continue
        items = extract_list_items(p["url"], text, limit=max(limit, 20),
                                   authority_tier=p["authority_tier"], layer=p["layer"])
        for it in items:
            it["column_key"] = k
            it["column_name"] = p["name"]
        rows.extend(items)
    if keyword:
        words = keyword.split()
        rows = [r for r in rows if all(w.lower() in r["title"].lower() for w in words)]
    if limit > 0:
        rows = rows[:limit]
    return {
        "mode": "incentive", "action": action, "keyword": keyword,
        "status": "ok" if rows else "empty_confirmed", "confirmed_empty": not rows,
        "rows": rows, "total": len(rows), "returned": len(rows),
        "boundary_notes": list(BOUNDARY_NOTES),
        "newlaw_hints": NEWLAW_2026_HINTS if action == "newlaw" else [],
        "provenance": {"endpoints": urls, "channel": "t2", "section": action},
        "warnings": ([] if rows else [{"code": "no_rows",
                                       "message": "栏目页未解析到条目（可能改版或壳页未就绪）；newlaw_hints 为线索，须回官方原文核验"}]),
        "errors": [],
    }


def fetch_codes(keyword: str = "", code: str = "", type_: str = "", status: str = "") -> dict:
    """减免税政策代码目录实时取数（直接复用 preference.py，不重复实现）。"""
    from preference import fetch_preference
    data = fetch_preference(keyword=keyword, code=code, type_=type_, status=status)
    data["mode"] = "incentive"
    data["action"] = "codes"
    data["boundary_notes"] = list(BOUNDARY_NOTES)
    return data


def fetch_incentive(action: str, **kwargs) -> dict:
    """统一动作分发（与 treaty.fetch_treaty 同形）。"""
    if action == "portals":
        return fetch_portals(kwargs.get("layer", ""))
    if action in ("guides", "topics", "newlaw"):
        return fetch_list(action, kwargs.get("keyword", ""), int(kwargs.get("limit", 20)))
    if action == "codes":
        return fetch_codes(kwargs.get("keyword", ""), kwargs.get("code", ""),
                           kwargs.get("type", ""), kwargs.get("status", ""))
    if action == "qa":
        data = fetch_portals("qa")
        data["action"] = "qa"
        data["boundary_notes"] = list(BOUNDARY_NOTES)
        return data
    raise FetchError("unsupported", f"未知优惠工具动作: {action}")
