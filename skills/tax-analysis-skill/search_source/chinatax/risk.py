#!/usr/bin/env python3
"""国家税务总局「税务风险」专题取数工具（chinatax 源适配层内）。

定位：不新增适配源，复用 chinatax 现有 CDP 底座（scripts/fetch/_engine.py）、
HTML 解析（treaty._parse_html / _cache_html）与统一信封（scripts/core/_common.py）。

按官方实际分层组织，对应「看别人的风险 → 看跨境风险 → 看怎么防 → 查自己」四步：
  1. 总局官网三个核心风险栏目：合规经营 诚信纳税专题（c103042/hgjy.html）、
     税案通报（c102025）、合规纳税小课堂（fgk c103098/list_zcjd_video.html）。
  2. 跨境/走出去风险专题（税路通知识产品）：国别（地区）投资税收指南第六章、
     海外税收案例库（c102448/ssalk.html）、全球税讯（c102515/qgsx.html）、
     跨境纳税人缴费人常见问题解答（c102449/cjwtjd.html）、国际运输涉税服务指引。
  3. 指引与正面典型（怎么防）：政策指引库（fgk c100022/publist.html）、
     税务合规典型企业案例、纳税缴费信用修复典型案例。
  4. 查自己的风险：电子税务局「我的待办→风险疑点→风险提醒信息」、
     总局重大税收违法失信案件信息查询/纳税信用A级名单/欠税公告/涉税专业服务机构查询，
     以及第三方风险专题（税屋稽查案例、中国税网、中国税务报专题、商业库）。

合规边界：
  - 企业端风险疑点与自查反馈须由纳税人本人在电子税务局完成，Agent 只给入口与操作口径，
    不代登录、不代改申报、不代上传佐证材料；
  - 第三方与商业库条目一律标 authority_tier=T3，不得作正式执法依据；
  - 案例与辅导材料仅用于风险识别与合规培训，具体定性以正式文件与主管税务机关口径为准。
"""
from __future__ import annotations

import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.core._common import FetchError  # noqa: E402
from treaty import WWW, _cache_html, _parse_html  # noqa: E402

SOURCE = "chinatax"
TIER = "T1"
FGK = "https://fgk.chinatax.gov.cn"

# 分层入口总表（站点改版时集中调整本配置区）
PORTALS = [
    # 一、总局官网三个核心风险栏目
    {"key": "compliance_topic", "name": "「合规经营 诚信纳税」专题", "layer": "case_watch",
     "url": "https://www.chinatax.gov.cn/chinatax/c103042/hgjy.html", "authority_tier": "T1",
     "use": "合规宣传报道、新媒体解读产品、案件曝光；许会计讲合规、合规小贴士、骗取出口退税案件曝光、空转走单/开票经济解读"},
    {"key": "tax_case_bulletin", "name": "「税案通报」栏目", "layer": "case_watch",
     "url": "https://www.chinatax.gov.cn/chinatax/manuscriptList/c102025", "authority_tier": "T1",
     "use": "反面风险库：纠治开票经济、涉税中介虚开/虚列成本/违规享受优惠、央视《今日说法》涉税大案；全景式披露作案手法与资金流向"},
    {"key": "compliance_class", "name": "「合规纳税小课堂」", "layer": "case_watch",
     "url": "https://fgk.chinatax.gov.cn/zcfgk/c103098/list_zcjd_video.html", "authority_tier": "T1",
     "use": "视频化高频风险点：优惠滥用、收入拆分、虚开发票、对公收入不如实申报、一址多户、工资申报掺假、总店分店账混"},
    # 二、跨境/走出去风险专题
    {"key": "country_guide_ch6", "name": "《国别（地区）投资税收指南》第六章", "layer": "crossborder",
     "url": "https://www.chinatax.gov.cn/chinatax/c102035/gbtzsszn.html", "authority_tier": "T1",
     "use": "第六章专门提示境外税收风险；重点关注东道国税制、征管制度、关联交易、转让定价、相互协商程序（MAP）"},
    {"key": "overseas_cases", "name": "《海外税收案例库》", "layer": "crossborder",
     "url": "https://www.chinatax.gov.cn/chinatax/c102448/ssalk.html", "authority_tier": "T1",
     "use": "按季度更新境外公开税收案例；关键词/案例简介/争议焦点/最终裁决/对走出去企业的启示五段式"},
    {"key": "global_tax_news", "name": "《全球税讯》", "layer": "crossborder",
     "url": "https://www.chinatax.gov.cn/chinatax/c102515/qgsx.html", "authority_tier": "T1",
     "use": "按月更新各国遵从风险与税收协定变化，与国别指南配合做动态全景"},
    {"key": "crossborder_qa", "name": "《跨境纳税人缴费人常见问题解答》", "layer": "crossborder",
     "url": "https://www.chinatax.gov.cn/chinatax/c102449/cjwtjd.html", "authority_tier": "T1",
     "use": "按季度更新，覆盖税收协定享受、对外支付备案、出口退税等高频确定性事项"},
    {"key": "intl_transport_guide", "name": "《国际运输涉税服务指引》", "layer": "crossborder",
     "url": "https://www.chinatax.gov.cn/chinatax/n810219/n810744/n1671176/index.html", "authority_tier": "T1",
     "use": "引进来篇/走出去篇八维度（含涉税风险提示），每场景附风险提示与案例以案释法"},
    # 三、指引与正面典型（怎么防）
    {"key": "policy_guide_lib", "name": "政策法规库「政策指引」", "layer": "prevention",
     "url": "https://fgk.chinatax.gov.cn/zcfgk/c100022/publist.html", "authority_tier": "T1",
     "use": "研发费用加计扣除政策执行指引（2.0版）申报和后续管理、留存备查资料与口径"},
    {"key": "compliance_model", "name": "税务合规典型企业案例专栏", "layer": "prevention",
     "url": "https://www.chinatax.gov.cn/chinatax/c103042/hgjy.html", "authority_tier": "T1",
     "use": "按省份分行业发布正面典型；大企业内控案例（如发票管控、计税核算、优惠适用、申报校验指标体系）"},
    {"key": "credit_repair", "name": "纳税缴费信用修复典型案例", "layer": "prevention",
     "url": "https://www.chinatax.gov.cn/chinatax/c103042/hgjy.html", "authority_tier": "T1",
     "use": "轻微失信、整体守信、欠缴渐次修复、关联失信协同修复、破产重整专项修复"},
    # 四、查自己（企业端 + 对外查合作方）
    {"key": "etax_risk_todo", "name": "电子税务局「我的待办→风险疑点→风险提醒信息」", "layer": "self_check",
     "url": "https://etax.chinatax.gov.cn/", "authority_tier": "T1",
     "use": "税务局推送风险疑点，限期自查反馈；先更正申报补税，无问题也须填说明并上传佐证；口诀：及时看、认真查、尽快改、如实报",
     "note": "需纳税人登录，Agent 不代登录、不代改申报、不代上传佐证"},
    {"key": "major_violation_query", "name": "重大税收违法失信案件信息查询", "layer": "self_check",
     "url": "https://www.chinatax.gov.cn/chinatax/c101249/n2020011502/index.html", "authority_tier": "T1",
     "use": "对外查合作方是否列入重大税收违法失信主体；总局公布栏列各省独立查询入口"},
    {"key": "credit_a_query", "name": "纳税信用A级纳税人名单", "layer": "self_check",
     "url": "https://www.chinatax.gov.cn/chinatax/n810346/c102299/index.html", "authority_tier": "T1",
     "use": "对外查合作方纳税信用等级；总局公布栏按月更新，具体名单由各省级税务局独立系统提供"},
    {"key": "tax_arrears_query", "name": "欠税公告", "layer": "self_check",
     "url": "https://www.chinatax.gov.cn/", "authority_tier": "T1",
     "use": "对外查合作方欠税情况"},
    {"key": "tax_agent_query", "name": "涉税专业服务机构查询", "layer": "self_check",
     "url": "https://12366.chinatax.gov.cn/sszyfw/bulletinBoard/main", "authority_tier": "T1",
     "use": "查涉税中介执业与 TSC5/纳入监管/严重失信/未经行政登记名单；实时取数见 wantcheck.py tax_agent"},
    # 五、第三方风险专题（明确定位非官方依据）
    {"key": "shui5_audit", "name": "税屋「纳税评估→税务稽查案例」", "layer": "third_party",
     "url": "http://shui5.cn/article/ShuiWuJiChaAnLi", "authority_tier": "T3",
     "use": "持续更新真实稽查案例（跨境股权转让、涉税中介偷税、咨询费虚开等），带案情摘要与原文链接"},
    {"key": "ctaxnews_case", "name": "中国税网「政策解读」+「以案为鉴」", "layer": "third_party",
     "url": "https://www.ctaxnews.com.cn/", "authority_tier": "T3",
     "use": "如研发费用错误加计扣除典型案例，回扣 2.0 版指引留存备查要求；中国税务报新增合规经营专题与典型案例模块"},
    {"key": "commercial_db", "name": "威科先行等商业案例库", "layer": "third_party",
     "url": "https://wolterskluwer.com/", "authority_tier": "T3",
     "use": "稽查案例、转让定价实务案例与风险预警（需订阅），仅作辅助研究"},
]

LAYERS = ("case_watch", "crossborder", "prevention", "self_check", "third_party")
LAYER_ZH = {
    "case_watch": "看别人的风险",
    "crossborder": "看跨境风险",
    "prevention": "看怎么防",
    "self_check": "查自己",
    "third_party": "第三方专题",
}
_RE_DATE = re.compile(r"(?:19|20)\d{2}[-./年]\d{1,2}(?:[-./月]\d{1,2})?")
_RE_UPDATED = re.compile(r"页面生成时间\s*(\d{4}-\d{2}-\d{2})")


def portal_rows(layer: str = "") -> list[dict]:
    """按层筛选入口并补统一字段（离线纯函数）。"""
    if layer and layer not in LAYERS:
        raise FetchError("unsupported", f"未知风险分层: {layer}，须为 {LAYERS} 之一")
    return [dict(p, uid=f"chinatax:risk:{p['key']}", source=SOURCE,
                 layer=layer or p["layer"], layer_zh=LAYER_ZH[p["layer"]],
                 title=p["name"],
                 warning=(p.get("note") or ("第三方来源，不得作正式执法依据"
                                            if p["authority_tier"] == "T3" else "")))
            for p in PORTALS if not layer or p["layer"] == layer]


def fetch_portals(layer: str = "") -> dict:
    """风险专题入口清单 + 同源可达性与更新日期实测。"""
    rows = portal_rows(layer)
    urls = list(dict.fromkeys(r["url"] for r in rows if r["url"].startswith(("https://www.chinatax.gov.cn",
                                                                            "https://fgk.chinatax.gov.cn"))))
    html_map = _cache_html(urls)
    out = []
    for r in rows:
        text = html_map.get(r["url"], "") if r["url"] in html_map else None
        updated = ""
        if text:
            m = _RE_UPDATED.search(text)
            if m:
                updated = m.group(1)
            else:
                md = _RE_DATE.search(text)
                updated = md.group(0) if md else ""
        out.append(dict(r, reachable=(None if text is None else bool(text)), updated=updated))
    return {
        "mode": "risk", "action": "portals", "layer": layer,
        "status": "ok" if out else "empty_confirmed", "confirmed_empty": not out,
        "rows": out, "total": len(out), "returned": len(out),
        "layers": LAYER_ZH,
        "provenance": {"endpoint": WWW, "channel": "t2", "section": "税务风险专题分层入口"},
        "warnings": [], "errors": [],
    }


def _valid_date(text: str):
    """取首个合法年月日匹配（排除 URL 路径里 month>12 的伪匹配，如 c102025/2024 → 2025/20）。"""
    for m in _RE_DATE.finditer(text or ""):
        nums = re.findall(r"\d+", m.group(0))
        if len(nums) >= 2 and 1 <= int(nums[1]) <= 12 and (len(nums) < 3 or 1 <= int(nums[2]) <= 31):
            return m
    return None


def extract_list_items(url: str, text: str, limit: int = 20,
                       authority_tier: str = TIER, layer: str = "") -> list[dict]:
    """从栏目页 HTML 抽取「标题 + 链接 + 日期」条目（纯函数，便于离线单测）。"""
    parsed = _parse_html(text, url)
    seen, out = set(), []
    for link in parsed.get("links", []):
        href = str(link.get("href") or "").strip()
        title = re.sub(r"<[^>]+>", "", str(link.get("text") or "")).strip()
        if not href or not title or len(title) < 6:
            continue
        full = urllib.parse.urljoin(url, href)
        if full in seen or full == url:
            continue
        # 只保留内容详情页链接（content / article / list 下的具体页），剔除导航与静态资源
        if not re.search(r"(content_\d+|/\d{6,}/|/c\d{6}/|/article/)", full):
            continue
        m = _valid_date(title) or _valid_date(full)
        seen.add(full)
        out.append({
            "uid": "chinatax:risk:item:" + re.sub(r"[^A-Za-z0-9]+", "_", full)[-64:],
            "source": SOURCE, "source_type": "risk", "authority_tier": authority_tier,
            "layer": layer, "title": title[:160], "url": full, "date": m.group(0) if m else "",
        })
        if limit > 0 and len(out) >= limit:
            break
    return out


def fetch_column(action: str, limit: int = 20) -> dict:
    """按动作取对应栏目最新条目：cases / compliance / crossborder / prevention。"""
    action_keys = {
        "cases": ("tax_case_bulletin", "compliance_topic"),
        "compliance": ("compliance_topic", "compliance_class"),
        "crossborder": ("overseas_cases", "global_tax_news", "crossborder_qa"),
        "prevention": ("policy_guide_lib", "compliance_model", "credit_repair"),
    }
    if action not in action_keys:
        raise FetchError("unsupported", f"未知风险栏目动作: {action}")
    pmap = {p["key"]: p for p in PORTALS}
    urls = list(dict.fromkeys(pmap[k]["url"] for k in action_keys[action]))
    html_map = _cache_html(urls)
    rows = []
    for k in action_keys[action]:
        p = pmap[k]
        text = html_map.get(p["url"], "")
        if not text:
            continue
        items = extract_list_items(p["url"], text, limit=limit,
                                   authority_tier=p["authority_tier"], layer=p["layer"])
        for it in items:
            it["column_key"] = k
            it["column_name"] = p["name"]
        rows.extend(items)
    return {
        "mode": "risk", "action": action, "status": "ok" if rows else "empty_confirmed",
        "confirmed_empty": not rows,
        "rows": rows[:limit] if limit > 0 else rows,
        "total": len(rows), "returned": (min(len(rows), limit) if limit > 0 else len(rows)),
        "provenance": {"endpoints": urls, "channel": "t2", "section": LAYER_ZH.get(
            pmap[action_keys[action][0]]["layer"], "税务风险专题")},
        "warnings": ([] if rows else [{"code": "no_rows",
                                       "message": "栏目页未解析到内容条目（可能改版或壳页未就绪），可先用 portals 取直链"}]),
        "errors": [],
    }


def fetch_risk(action: str, **kwargs) -> dict:
    """统一动作分发（与 treaty.fetch_treaty 同形）。"""
    if action == "portals":
        return fetch_portals(kwargs.get("layer", ""))
    if action in ("cases", "compliance", "crossborder", "prevention"):
        return fetch_column(action, int(kwargs.get("limit", 20)))
    if action == "selfcheck":
        data = fetch_portals("self_check")
        data["action"] = "selfcheck"
        data["procedure"] = (
            "电子税务局「我的待办→风险疑点→风险提醒信息」：限期自查、反馈；"
            "有问题先更正申报补税，无问题也要填说明并上传佐证；"
            "口诀：及时看、认真查、尽快改、如实报。对外查合作方用重大税收违法失信/"
            "纳税信用A级名单/欠税公告/涉税专业服务机构查询。"
        )
        data["warnings"].append({"code": "human_in_loop",
                                 "message": "企业端风险疑点须纳税人本人登录处理，Agent 不代登录、不代改申报、不代传佐证"})
        return data
    raise FetchError("unsupported", f"未知风险工具动作: {action}")
