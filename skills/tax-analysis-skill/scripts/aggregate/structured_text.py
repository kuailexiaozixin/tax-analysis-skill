#!/usr/bin/env python3
"""结构化阅读：基于已取回正文做条文切分、条号目录与关键词高亮（零第三方依赖）。"""
from __future__ import annotations

import html
import re

_ARTICLE_RE = re.compile(r"^(第[一二三四五六七八九十百千零〇\d]+条)(?:\s|$)")
_CHAPTER_RE = re.compile(r"^(第[一二三四五六七八九十百千零〇\d]+[章节编])(?:\s|$)")


def split_articles(body: str) -> list[dict]:
    """把正文按章节/条号切分为带锚点的节；无条号时退化为普通段落。"""
    lines = [re.sub(r"\s+", " ", str(line or "")).strip()
             for line in str(body or "").splitlines()]
    sections: list[dict] = []
    for line in lines:
        if not line:
            continue
        m = _ARTICLE_RE.match(line)
        ch = _CHAPTER_RE.match(line)
        if m or ch:
            no = (m or ch).group(1)
            kind = "article" if m else "chapter"
            sections.append({"type": kind, "no": no, "anchor": f"sec-{len(sections) + 1}",
                             "text": line})
        elif sections:
            sections[-1]["text"] += " " + line
        else:
            sections.append({"type": "text", "no": "", "anchor": f"sec-{len(sections) + 1}",
                             "text": line})
    return sections


def article_toc(sections: list[dict]) -> list[dict]:
    """条号目录：仅列条文与章节，供原文窗口顶部跳转。"""
    return [{"no": s["no"], "anchor": s["anchor"], "text": s["text"][:48]}
            for s in sections if s["type"] in ("article", "chapter")]


def highlight_text(text: str, keyword: str = "") -> str:
    """先做 HTML 转义，再对检索词分词高亮，避免原文标签造成 XSS。"""
    safe = html.escape(str(text or ""), quote=False)
    terms = sorted({t for t in re.split(r"\s+", str(keyword or "").strip()) if t},
                   key=len, reverse=True)
    if not terms:
        return safe
    pat = re.compile("|".join(re.escape(html.escape(t, quote=False)) for t in terms), re.I)
    return pat.sub(lambda m: "<mark>" + m.group(0) + "</mark>", safe)
