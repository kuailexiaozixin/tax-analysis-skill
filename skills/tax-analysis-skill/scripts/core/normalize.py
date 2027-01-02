"""归一规则唯一权威：日期、时效、文号与页内 JS 公共归一函数。"""

from __future__ import annotations

import re
from typing import Any

__all__ = ["CANONICAL_STATUSES", "DOC_NUM_RE", "clean_date", "canonical_status", "norm_doc_num",
           "strip_search_tags", "title_status_marker", "TITLE_STATUS_JS", "COMMON_JS"]

CANONICAL_STATUSES = ("valid", "revised", "repealed", "not_yet_effective", "unknown")

# 文号/文件标识：公告、财税/税总/国税发文号、部门规章令、国务院令及法律、行政法规名称。
# 供引文抽取（audit_citations/publication_errors）与页内 JS 文号兜底共用，单一权威。
DOC_NUM_RE = re.compile(
    r"国家税务总局公告\d{4}年第\d+号"
    r"|财政部\s*(?:海关总署\s*)?税务总局公告\d{4}年第\d+号"
    r"|(?:财税|国税发|国税函|税总发|税总函|财会|财关税|财预|财库|财资|财行)[\[〔(（]\d{4}[\]〕)）]\d+号"
    r"|(?:国务院|财政部|国家税务总局|海关总署|国家发展和改革委员会|生态环境部|中国证券监督管理委员会)令第\d+号"
    r"|中华人民共和国[^《》\s，。；：、（）()]{2,25}?(?:法|条例|典)(?:实施条例|实施细则|实施办法)?")

_CANON_RULES = (
    ("not_yet_effective", ("尚未生效", "未生效", "待生效", "尚未施行")),
    ("revised", ("已修改", "修订", "部分失效", "条款失效", "条款废止", "部分废止")),
    ("repealed", ("全文废止", "全文失效", "废止", "失效")),
    ("valid", ("全文有效", "现行有效", "有效", "现行")),
)

def clean_date(value: Any, require_full: bool = False) -> str:
    """把 2026-12-14 / 2026/12/14 / 2026年12月14日 / 20261214 归一为 ISO 日期。

    require_full=True 时，未识别到完整年月日则返回空串（供详情页严格日期标签使用）；
    默认保持兼容行为，返回截断原文，供站点原始日期字符串兜底展示。
    """
    if not value:
        return ""
    s = str(value).strip()
    m = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", s)
    if not m:
        m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s)
    if m:
        return "%04d-%02d-%02d" % (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return "" if require_full else (s[:10] if len(s) >= 10 else s)

def canonical_status(raw: Any) -> str:
    r = str(raw or "").strip()
    if not r:
        return "unknown"
    if r in CANONICAL_STATUSES:
        return r
    for status, keys in _CANON_RULES:
        if any(k in r for k in keys):
            return status
    return "unknown"

def norm_doc_num(value: str) -> str:
    """将文号的常见括号和空白统一为可比较的键。"""
    if not value:
        return ""
    brackets = str.maketrans("〔〕（）", "[]()")
    return re.sub(r"\s+", "", str(value).translate(brackets))


_SEARCH_TAG_RE = re.compile(r"<[^>]+>")


def strip_search_tags(value: Any) -> str:
    """移除检索字段中的高亮标签，避免截断标题标记和文号。"""
    return _SEARCH_TAG_RE.sub("", str(value or ""))


# 标题中的时效只取首尾的成对标记，兼容旧规则中的空白分隔尾标。
_TITLE_STATUS_WORDS = (
    "条款失效", "全文失效", "条款废止", "全文废止", "条款修订",
    "部分失效", "部分废止", "已废止", "已修改", "尚未生效", "全文有效", "现行有效",
)
_TITLE_STATUS_GROUP = "(" + "|".join(_TITLE_STATUS_WORDS) + ")"
_TITLE_STATUS_IN_BRACKETS = "(" + "|".join((*_TITLE_STATUS_WORDS, "废止", "失效", "有效")) + ")"
_TITLE_STATUS_BRACKETED = "(?:" + "|".join(
    re.escape(left) + r"\s*" + _TITLE_STATUS_IN_BRACKETS + r"\s*" + re.escape(right)
    for left, right in ("[]", "〔〕", "【】", "［］", "()", "（）")
) + ")"
_TITLE_STATUS_RE = re.compile(
    r"^\s*" + _TITLE_STATUS_BRACKETED + "|" + _TITLE_STATUS_BRACKETED + r"\s*$"
    + r"|\s+" + _TITLE_STATUS_GROUP + r"\s*$"
)


def title_status_marker(title: str) -> str:
    """提取显式时效标记，保留词项原文，供站点行归一使用。"""
    match = _TITLE_STATUS_RE.search(title)
    return next(filter(None, match.groups()), "") if match else ""


TITLE_STATUS_JS = r"""
const titleStatusMarker = title => {
  const match = String(title || '').match(/""" + _TITLE_STATUS_RE.pattern + r"""/);
  return match ? match.slice(1).find(Boolean) : '';
};
"""

COMMON_JS = r"""
const stripSearchTags = v => String(v || '').replace(/""" + _SEARCH_TAG_RE.pattern + r"""/g, '');
const cleanDateStr = v => {
  const s = String(v || '').trim();
  const m = s.match(/(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})/);
  if (m) return m[1] + '-' + String(m[2]).padStart(2, '0') + '-' + String(m[3]).padStart(2, '0');
  const c = s.match(/^(\d{4})(\d{2})(\d{2})$/);
  if (c) return c[1] + '-' + c[2] + '-' + c[3];
  return s.slice(0, 10);
};
const statusMarker = t => {
  const m = String(t || '').match(/[[〔【［(（\s](条款失效|全文失效|条款废止|全文废止|条款修订)[\ \]〕】］)）]?/);
  return m ? m[1] : '';
};
const absUrl = (u, base) => {
  if (!u) return '';
  u = String(u).trim();
  if (u.startsWith('http')) return u;
  if (u.startsWith('//')) return 'https:' + u;
  return (base || 'https://fgk.chinatax.gov.cn') + (u.startsWith('/') ? u : '/' + u);
};
const canonStatus = r => {
  r = String(r || '').trim();
  if (!r) return 'unknown';
  if (/^(valid|revised|repealed|not_yet_effective|unknown)$/.test(r)) return r;
  if (/尚未生效|未生效|待生效|尚未施行/.test(r)) return 'not_yet_effective';
  if (/已修改|修订|条款修订|部分失效|条款失效|条款废止|部分废止/.test(r)) return 'revised';
  if (/全文废止|全文失效|废止|失效/.test(r)) return 'repealed';
  if (/全文有效|现行有效|有效|现行/.test(r)) return 'valid';
  return 'unknown';
};
"""

