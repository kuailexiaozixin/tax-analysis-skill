#!/usr/bin/env python3
"""Web 服务层：按问题性质展开引导式提问计划（只读配置表，不取数）。"""
from __future__ import annotations

from web.config import catalog as C


def guidance_plan(nature: str, keyword: str = "") -> dict:
    plan = C.GUIDE_PLANS.get(nature)
    if not plan:
        raise ValueError(f"未知问题性质：{nature}")
    out = dict(plan)
    out["nature"] = nature
    out["keyword"] = (keyword or "").strip() or "增值税"
    return out
