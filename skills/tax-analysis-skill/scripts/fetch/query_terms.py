#!/usr/bin/env python3
"""多词检索词回退：整串 0 命中时逐词补查，仅保留所有词共现的行。

上游各站对空格串的分词支持不一，直接整串查询会把「离岸信托 个人所得税」
这类多主题检索误判为空；逐词补查并以共现过滤，可在不灌入无关命中的前提下
找回真实结果。中文无空格整串（如「消费税征收环节」）按我国税种名称优先切分。
"""
from __future__ import annotations

import re
import time

from scripts.core.tax_types import TAX_TYPES

_TEXT_KEYS = ("title", "snippet", "summary", "doc_no", "doc_num", "document_number",
              "content_text", "body", "abstract")
MAX_TERMS = 4        # 拆词上限：共现为 AND 语义，词多则召回低、请求多
FALLBACK_PAUSE = 0.5  # 逐词补查间隔：拆词后请求翻倍，留间隔尊重上游频控

# 税种名/别名切分词汇（仅含中文的词，最长优先匹配）
_TAX_WORDS = sorted(
    {a for info in TAX_TYPES.values() for a in info["aliases"]
     if re.search(r"[\u4e00-\u9fff]", a)},
    key=len, reverse=True)
_TAX_WORD_SET = frozenset(_TAX_WORDS)
# 法规标题模板字块（如「法」「实施办法」「暂行条例」）：切剩的纯模板残片无检索价值
_TEMPLATE_CHARS = set("法条例办法规施实理管暂若干细解释读定则")


def query_terms(keyword: str) -> list[str]:
    """切分检索词：先按空白；单块中文长词再按税种名优先切分，封顶防请求爆炸。"""
    tokens = [t for t in re.split(r"\s+", str(keyword or "").strip()) if t]
    if len(tokens) == 1:
        tokens = _split_cjk(tokens[0])
    return tokens[:MAX_TERMS]


def _split_cjk(token: str) -> list[str]:
    """税种名最长匹配切分（如「消费税征收环节」→ 消费税 + 征收环节）。

    无税种名命中、纯英文数字或不足 4 字的串不切；剩余片段剥去纯模板字块后
    不足 2 字即弃。与 scripts.core.ranking.query_terms（打分用，空白切分）口径
    刻意不同：本函数服务于上游召回（拆出上游能命中的可查词），ranking 服务于
    本地打分粒度（词元须与标题实际形态对齐）。
    """
    if len(token) < 4 or not re.search(r"[\u4e00-\u9fff]", token):
        return [token]
    parts: list[str] = []
    i = cut = 0
    while i < len(token):
        word = next((w for w in _TAX_WORDS if token.startswith(w, i)), None)
        if word:
            _keep_fragment(parts, token[cut:i])
            parts.append(word)
            i = cut = i + len(word)
        else:
            i += 1
    _keep_fragment(parts, token[cut:])
    return parts or [token]


def _keep_fragment(parts: list[str], frag: str) -> None:
    """保留有检索价值的残片：非纯模板字块且不少于 2 字。"""
    if len(frag) >= 2 and not all(c in _TEMPLATE_CHARS for c in frag):
        parts.append(frag)


def title_relevant(title: str, keyword: str, threshold: float = 0.5) -> bool:
    """标题是否代表该检索词：整串命中，或去空白后二元字组覆盖率 ≥ 阈值（容忍省略/换序）。"""
    t = re.sub(r"\s+", "", str(title or ""))
    kw = re.sub(r"\s+", "", str(keyword or ""))
    if not t or not kw:
        return False
    if kw in t:
        return True
    grams = {kw[i:i + 2] for i in range(len(kw) - 1)}
    if not grams:
        return False
    return sum(g in t for g in grams) / len(grams) >= threshold


def _row_text(row: dict) -> str:
    return " ".join(str(row.get(k) or "") for k in _TEXT_KEYS).lower()


def cooccur_rows(rows: list[dict], terms: list[str]) -> list[dict]:
    """仅保留所有检索词都在行文本中共现的记录；单词直接返回。"""
    if len(terms) < 2:
        return list(rows)
    return [r for r in rows if all(t.lower() in _row_text(r) for t in terms)]


def fallback_rows(rows: list[dict], terms: list[str]) -> list[dict]:
    """拆词补查合并后的保守过滤：全词共现优先，共现为 0 时降级锚词（税种名）。

    中国税务报等上游不切词：拆出的次词单查也可能 0 条，全词 AND 共现恒空，
    会使该来源整组静默消失。锚词降级只保留含税种名的行，主题相关性有界。"""
    both = cooccur_rows(rows, terms)
    if both:
        return both
    anchor = next((t for t in terms if t in _TAX_WORD_SET), "")
    keep = [r for r in rows if anchor and anchor.lower() in _row_text(r)]
    return keep or both


def dedup_rows(rows: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in rows:
        key = str(r.get("uid") or r.get("url") or r.get("title") or "")
        if key and key not in seen:
            seen.add(key)
            out.append(r)
    return out


def term_fallback(rows: list[dict], keyword: str, query_fn,
                  pause: float | None = None) -> list[dict]:
    """整串 0 命中且含多个词时串行逐词补查（词间节流），合并去重后按 fallback_rows 过滤。"""
    terms = query_terms(keyword)
    if rows or len(terms) < 2:
        return rows
    pause = FALLBACK_PAUSE if pause is None else pause
    parts: list[list[dict]] = []
    for i, term in enumerate(terms):
        if i and pause:
            time.sleep(pause)
        parts.append(query_fn(term))
    return fallback_rows(dedup_rows([r for part in parts for r in part]), terms)
