#!/usr/bin/env python3
"""「我要查」站点事实与注册表：纯数据，不含解析、网络或业务编排。"""
from __future__ import annotations

SOURCE = "chinatax"
TIER = "T1"
WWW = "https://www.chinatax.gov.cn"
INDEX = WWW + "/chinatax/n810346/index.html"
FGK = "https://fgk.chinatax.gov.cn"
SERVICE_12366 = "https://12366.chinatax.gov.cn"
PROVINCE_CREDIT_A = WWW + "/chinatax/n810346/c102299/index.html"
PROVINCE_MAJOR_VIOLATION = WWW + "/chinatax/c101249/n2020011502/index.html"
TAX_AGENT_MAIN = SERVICE_12366 + "/sszyfw/bulletinBoard/main"
TAX_AGENT_API = SERVICE_12366 + "/sszyfw/bulletinBoard/getBulletinBoardPage"
TAX_AGENT_DETAIL = SERVICE_12366 + "/sszyfw/bulletinBoard/detail?bh="
EXPORT_PAGE = "https://hd.chinatax.gov.cn/nszx2023/cktslcx2023.html"
EXPORT_API = "https://hd.chinatax.gov.cn/service/findChukou.do"
INVOICE_PAGE = "https://inv-veri.chinatax.gov.cn/fpcygzfw/national-invoice-check"
CIT_PDF = WWW + "/chinatax/c102276/c5181990/5181990/files/e6a0323aaef848c996da13198d4a07de.pdf"
EXEMPTION_XLSX = WWW + "/chinatax/n810346/c102373/c5252158/5252158/files/9f9d973672da48c7b9d062ed3415906c.xlsx"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept-Language": "zh-CN,zh;q=0.9",
}
TIMEOUT = 20

# 八项官方「我要查」服务（名称与顺序与总局栏目页一致）
SERVICES = [
    {"key": "policy", "name": "政策法规库", "url": FGK, "kind": "policy",
     "desc": "总局政策法规库，实时文件检索由 search_source/flk/fetch.py 承接"},
    {"key": "invoice", "name": "发票查验", "url": INVOICE_PAGE, "kind": "captcha",
     "desc": "全国增值税发票查验平台，需真实票面要素与图形验证码；由 qinvoice.py 承接"},
    {"key": "credit_a", "name": "纳税信用A级纳税人名单", "url": PROVINCE_CREDIT_A, "kind": "province_portal",
     "desc": "总局公布栏按月更新，实际名单由各省级税务局独立系统提供"},
    {"key": "major_violation", "name": "重大税收违法案件查询", "url": PROVINCE_MAJOR_VIOLATION, "kind": "province_portal",
     "desc": "总局公布栏汇总，实际案件查询由各省级税务局独立系统提供"},
    {"key": "tax_agent", "name": "涉税专业服务机构查询", "url": TAX_AGENT_MAIN, "kind": "api",
     "desc": "12366 公告栏四类名单及人员/重点监管查询，实时 JSON 接口"},
    {"key": "export_refund", "name": "出口退税率查询", "url": EXPORT_PAGE, "kind": "api",
     "desc": "按商品代码或商品名称查征税税率与增值税退税率，实时 JSON 接口"},
    {"key": "cit_filing", "name": "企业所得税申报事项目录", "url": CIT_PDF, "kind": "pdf",
     "desc": "官方 PDF 目录，按章节/事项表解析预缴与汇缴填报事项"},
    {"key": "exemption_codes", "name": "减免税政策代码目录", "url": EXEMPTION_XLSX, "kind": "xlsx",
     "desc": "官方 xlsx 目录实时解析，按代码/税种/关键词/时效筛选"},
]
SERVICE_KEYS = tuple(s["key"] for s in SERVICES)
SERVICE_BY_KEY = {s["key"]: s for s in SERVICES}

# 涉税专业服务机构公告栏四个页签与机构类别（与页内 tabvalue 对齐）
TAX_AGENT_TABS = {
    "tsc5": {"fl": "", "tscdj": "TSC5", "name": "TSC5级涉税专业服务机构"},
    "supervised": {"fl": "01", "tscdj": "", "name": "纳入监管的涉税专业服务机构"},
    "dishonest": {"fl": "02", "tscdj": "", "name": "涉税服务(严重)失信主体"},
    "unregistered": {"fl": "03", "tscdj": "", "name": "未经行政登记的税务师事务所"},
}
TAX_AGENT_ORG_TYPES = {
    "": "全部", "01": "税务师事务所", "02": "会计师事务所", "03": "律师事务所",
    "04": "代理记账机构", "05": "税务代理公司", "06": "财税类咨询公司", "99": "其他",
}


def service_list() -> list[dict]:
    """总局「我要查」八项服务元数据（离线纯函数）。"""
    return [dict(s, uid=f"chinatax:wantcheck:{s['key']}", source=SOURCE,
                 authority_tier=TIER, title=s["name"]) for s in SERVICES]
