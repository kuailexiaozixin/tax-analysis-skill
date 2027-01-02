#!/usr/bin/env python3
"""Web 展示与参数目录：来源标签与权威层级由 _common.SOURCES 派生，其余为展示字面表。"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from scripts.core._common import SOURCES as _SOURCES # noqa: E402
from scripts.core.ranking import SORT_CHOICES as _RANKING_SORT_CHOICES # noqa: E402
from scripts.core.tax_types import TAX_TYPES as _TAX_TYPES # noqa: E402
from search_source.chinatax import wantcheck_spec as _WC # noqa: E402

# 排序选项：本地排序键单一来源于 scripts.core.ranking.SORT_CHOICES（当前仅 relevance）；
# ctaxnews 额外暴露官方支持的“发布日期降序”（date，透传官方 &sort=date）。
_SORT_LABELS = {
    "relevance": "相关度", "date": "发布日期↓",
}
SORT_OPTIONS = tuple((key, _SORT_LABELS[key]) for key in _RANKING_SORT_CHOICES)

DISCLAIMER = "免责声明：本工具仅实时检索公开渠道的税法依据并作结构化呈现，不构成法律、税务或投资意见；具体适用请以官方原文及主管税务机关口径为准。"

SOURCE_LABELS = {k: v.label for k, v in _SOURCES.items()}

TOOL_LABELS = {
    "q12366": "12366 纳税咨询",
    "qinvoice": "发票查验",
    "qrefund": "出口退税率查询",
    "qetax": "电子税务局公众查询",
    **{f"wc_{s['key']}": s["name"] for s in _WC.SERVICES
       if s["key"] in ("tax_agent", "credit_a", "major_violation", "cit_filing", "exemption_codes")},
}

ALL_LABELS = {**SOURCE_LABELS, **TOOL_LABELS}

# 原文窗口 js_api 允许加载的域名白名单（最小暴露面，防页面脚本诱导加载任意外部 URL）：
# 本机回环地址 + 已登记的官方/检索来源域；匹配规则为精确相等或其子域。
ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
ALLOWED_ORIGIN_DOMAINS = (
    "chinatax.gov.cn", "mof.gov.cn", "npc.gov.cn", "gov.cn",
    "ctaxnews.com.cn", "shui5.cn", "so.qq.com", "sogou.com",
)
ALLOWED_ORIGINS = (ALLOWED_LOCAL_HOSTS, ALLOWED_ORIGIN_DOMAINS)

SOURCE_TIERS = {k: v.tier for k, v in _SOURCES.items()}

MODE_LABELS = {"aggregate": "六源聚合", "single": "单源精查"}

# 各源真实 CLI 参数白名单；options 为 (值, 展示文案)，flag 为透传给 fetch.py 的选项名。
FILTER_SPECS = {
    "chinatax": [
        {"name": "aging", "label": "时效", "kind": "select", "flag": "--aging",
         "options": [("", "不限"), ("全文有效", "全文有效"), ("已修改", "已修改"),
                     ("全文失效", "全文失效"), ("全文废止", "全文废止"), ("尚未生效", "尚未生效")]},
        {"name": "sort", "label": "排序", "kind": "select", "flag": "--sort",
         "options": [("relevance", "相关度"), ("category", "分类")]},
        {"name": "date_from", "label": "起始日期", "kind": "date", "flag": "--date-from", "options": []},
        {"name": "date_to", "label": "截止日期", "kind": "date", "flag": "--date-to", "options": []},
    ],
    "ctaxnews": [
        {"name": "max_len", "label": "摘要字数", "kind": "number", "flag": "--max-len",
         "options": [], "min": 50, "max": 5000},
        {"name": "sort", "label": "排序", "kind": "select", "flag": "--sort",
         "options": list(SORT_OPTIONS) + [("date", "发布日期↓")]},
    ],
    "mof": [
        {"name": "channel", "label": "栏目", "kind": "select", "flag": "--channel",
         "options": [("all", "全部"), ("szs", "税政司"), ("gss", "关税司")]},
    ],
    "flk": [
        {"name": "status", "label": "时效", "kind": "select", "flag": "--status",
         "options": [("", "不限"), ("现行有效", "现行有效"), ("有效", "有效"),
                     ("已修改", "已修改"), ("已废止", "已废止"), ("尚未生效", "尚未生效")]},
        {"name": "sort", "label": "排序", "kind": "select", "flag": "--sort",
         "options": [("relevance", "相关度")]},
        {"name": "date_from", "label": "起始日期", "kind": "date", "flag": "--from", "options": []},
        {"name": "date_to", "label": "截止日期", "kind": "date", "flag": "--to", "options": []},
    ],
    "shui5": [
        {"name": "sort", "label": "排序", "kind": "select", "flag": "--sort",
         "options": list(SORT_OPTIONS)},
    ],
    "wechat": [
        {"name": "channel", "label": "检索通道", "kind": "select", "flag": "--channel",
         "options": [("auto", "自动"), ("yuanbao", "元宝")]},
        {"name": "time_filter", "label": "时间范围", "kind": "select", "flag": "--time-filter",
         "options": [("", "不限"), ("1d", "近一天"), ("1w", "近一周"), ("1m", "近一月"),
                     ("1y", "近一年"), ("all", "全部")]},
        {"name": "sort", "label": "排序", "kind": "select", "flag": "--sort",
         "options": list(SORT_OPTIONS) + [("date", "发布时间↓")]},
    ],
}

# 业务工具：mode 为取数子命令，fields 为白名单字段（name/label/flag/max_len/required）。
TOOLS = {
    "q12366": {
        "label": TOOL_LABELS["q12366"],
        "desc": "向 12366 纳税咨询提交问题并查看官方答复",
        "mode": "query",
        "fields": [{"name": "question", "label": "咨询问题", "flag": "--question",
                    "max_len": 200, "required": True}],
    },
    "qinvoice": {
        "label": TOOL_LABELS["qinvoice"],
        "desc": "打开国家税务总局全国增值税发票查验平台",
        "mode": "open",
        "fields": [],
    },
    "qrefund": {
        "label": TOOL_LABELS["qrefund"],
        "desc": "按商品代码或商品名称查询出口退税率",
        "mode": "query",
        "fields": [
            {"name": "code", "label": "商品代码", "flag": "--code", "max_len": 30, "required": False},
            {"name": "name", "form_name": "goods_name", "label": "商品名称",
             "flag": "--name", "max_len": 60, "required": False},
        ],
    },
    "qetax": {
        "label": TOOL_LABELS["qetax"],
        "desc": "打开电子税务局公众查询入口",
        "mode": "open",
        "fields": [],
    },
}

# 「我要查」业务工具：标签/描述单一来源于 wantcheck_spec，字段白名单在此一处登记
_WANTCHECK_FIELDS = {
    key: [{"name": name, "label": label, "flag": "--" + name, "max_len": 100}]
    for key, name, label in (
        ("tax_agent", "keyword", "机构名称关键词"),
        ("credit_a", "region", "省份"),
        ("major_violation", "region", "省份"),
        ("cit_filing", "keyword", "事项关键词"),
        ("exemption_codes", "keyword", "优惠/代码关键词"),
    )
}
TOOLS.update({
    f"wc_{key}": {"label": TOOL_LABELS[f"wc_{key}"], "desc": _WC.SERVICE_BY_KEY[key]["desc"],
                  "mode": "wantcheck", "fields": fields}
    for key, fields in _WANTCHECK_FIELDS.items()
})

# 快捷税种列全我国现行 18 个法定税种，单一权威为 scripts.core.tax_types.TAX_TYPES；
# 「税收征管」「税收优惠」是主题分类而非税种，不入列。
QUICK_TAX_TYPES = tuple(k for k in _TAX_TYPES if k not in ("税收征管", "税收优惠"))

GUIDE_NATURES = (
    {"value": "data_point", "label": "业务数据（data_point）",
     "hint": "税率、退税率、税目税率、代码目录；商品代码或商品名称"},
    {"value": "status_check", "label": "效力状态（status_check）",
     "hint": "文件是否现行有效、如何修订；文号或法规名称"},
    {"value": "norm_text", "label": "规范文本（norm_text）",
     "hint": "法律、行政法规、司法解释条文；法规名称或条文主题词"},
    {"value": "policy_doc", "label": "政策文件（policy_doc）",
     "hint": "公告、通知、规范性文件的征免、期限、比例；政策主题词、文号"},
    {"value": "official_guidance", "label": "官方口径（official_guidance）",
     "hint": "办税指南、咨询答复、官方解读；咨询问题表述"},
    {"value": "practice_view", "label": "实务观点（practice_view）",
     "hint": "实务做法、地方口径、案例观点；实务主题词"},
)

GUIDE_PLANS = {
    "data_point": {"mode": "tool", "tool": "qrefund", "source": "qrefund", "label": "出口退税率查询",
                   "hint": "将查询出口退税率等业务数据：输入商品代码或商品名称，结果以官方页面为准。"},
    "status_check": {"mode": "single", "source": "flk", "label": "国家法律法规数据库",
                     "hint": "将按文号或法规名称核对时效与修订情况。"},
    "norm_text": {"mode": "single", "source": "flk", "label": "国家法律法规数据库",
                  "hint": "将检索国家法律法规数据库中的现行法律、行政法规与司法解释条文。"},
    "policy_doc": {"mode": "aggregate", "source": "", "label": "六源聚合",
                   "hint": "将聚合六源检索税收政策、公告与规范性文件；不限发文机关，发文机关记作限定属性。"},
    "official_guidance": {"mode": "single", "source": "chinatax", "label": "国家税务总局",
                          "hint": "将检索征管口径、办税指南、咨询答复与官方解读。"},
    "practice_view": {"mode": "single", "source": "shui5", "label": "税屋",
                      "hint": "将检索实务做法、地方口径与案例观点。"},
}

# 统一筛选（范围/匹配/时效/排序/数据源/日期/税种/文种/文号类型），对聚合与单源均生效。
# 税种取自 scripts/tax_types.py 静态词表；文种/文号类型取自通用财税法文种与文号前缀。
import sys as _sys
from pathlib import Path as _Path
_PKGROOT = _Path(__file__).resolve().parents[2]
if str(_PKGROOT) not in _sys.path:
    _sys.path.insert(0, str(_PKGROOT))
from scripts.aggregate import classify as _TT

DOC_TYPES = ("法律", "行政法规", "国务院文件", "司法解释", "税务部门规章",
             "税务规范性文件", "财税文件", "其他文件")
DOC_NO_TYPES = (
    "国务院令", "国发", "国办发",
    "国家税务总局令", "国家税务总局公告", "财税", "税总发",
)

COMMON_FILTERS = {
    "scope": {"label": "范围", "options": [("", "不限"), ("fulltext", "全文"), ("title", "标题")]},
    "match": {"label": "匹配", "options": [("", "不限"), ("fuzzy", "模糊"), ("exact", "精确")]},
    "expiry": {"label": "时效", "options": [("", "全部"), ("valid", "现行有效"),
                                        ("revised", "已修改"), ("repealed", "已废止/失效"),
                                        ("not_yet_effective", "尚未生效")]},
    "sort": {"label": "排序", "options": [SORT_OPTIONS[0]]},
    "tax_type": {"label": "税种", "options": [("", "全部税种")] + [(k, k) for k in _TT.TAX_TYPES]},
    "doc_type": {"label": "文种", "options": [("", "全部文种")] + [(k, k) for k in DOC_TYPES]},
    "doc_no_type": {"label": "文号类型", "options": [("", "全部文号类型")] + [(k, k) for k in DOC_NO_TYPES]},
    "source": {"label": "数据源", "options": [("aggregate", "六源聚合")] +
               [(k, v) for k, v in SOURCE_LABELS.items()]},
    "date": {"label": "日期", "kind": "date_range"},
}
