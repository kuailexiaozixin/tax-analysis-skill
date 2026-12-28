#!/usr/bin/env python3
"""Web 服务层：URL 校验与原文正文提取（仅取数编排，不直接渲染）。"""
from __future__ import annotations

from urllib.parse import urlparse


def _valid_url(url: str) -> bool:
    try:
        u = urlparse(str(url or "").strip())
        return u.scheme.lower() in ("http", "https") and bool(u.netloc)
    except (ValueError, TypeError):
        return False


def _extract_body(data: dict) -> str:
    content = data.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                for key in ("t", "title", "c", "content", "text"):
                    value = str(item.get(key) or "").strip()
                    if value:
                        parts.append(value)
            elif isinstance(item, str) and item.strip():
                parts.append(item.strip())
        return "\n".join(parts)
    if isinstance(content, str) and content.strip():
        return content
    for key in ("body", "text", "content_text", "resultText"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""
