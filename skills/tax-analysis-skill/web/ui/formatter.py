#!/usr/bin/env python3
"""Web 展示组件：来源标签、时效徽章、结果卡片、详情/工具/健康/引导片段。"""
from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import urlencode, urlparse

from fasthtml.common import (
    A, Article, Aside, Button, Details, Div, Footer, Form, H2, H3, Header, Input,
    Label, Li, Main, Mark, Nav, Option, P, Pre, Section, Select, Small, Span,
    Strong, Summary, Table, Tbody, Td, Th, Thead, Tr, Ul,
)

from web.config import catalog as C

from web.ui.cards import *  # noqa: F401,F403
from web.ui.cards import _fmt_time  # noqa: F401
from web.ui.panels import *  # noqa: F401,F403


def health_panel(data: dict):
    data = data if isinstance(data, dict) else {}
    ok = bool(data.get("ok"))
    from scripts.core._common import Config
    endpoint = str(data.get("endpoint") or Config.cdp_endpoint())
    cdp = str(data.get("cdp") or "")
    message = str(data.get("message") or ("已连接" if ok else "未连接"))
    sources = data.get("sources") if isinstance(data.get("sources"), list) else []
    last_diagnosis = str(data.get("last_diagnosis") or "")
    checked_at = data.get("checked_at") or ""

    body = [
        Header(
            H2("数据源健康诊断", cls="health-title"),
            Button("刷新诊断", type="button", id="health-refresh", cls="btn",
                   **{"hx-get": "/health-panel", "hx-target": "#health-panel",
                      "hx-swap": "outerHTML"}),
            cls="health-head",
        ),
        Div(
            Span("已连接" if ok else "未连接",
                 cls="badge status-valid" if ok else "badge status-repealed"),
            Span(f"地址：{endpoint}", cls="health-endpoint"),
            cls="health-status",
        ),
        P(f"CDP 壳状态：{message}", cls="health-message"),
    ]
    if cdp:
        body.append(P(f"浏览器标识：{cdp}", cls="health-cdp"))
    if sources:
        body.append(Div(Span("可用数据源与工具：", cls="summary-label"),
                        *[Span(str(src), cls="source-chip") for src in sources],
                        cls="health-sources"))
    if last_diagnosis:
        body.append(P(f"最近诊断：{last_diagnosis}", cls="health-diagnosis"))
    if not ok:
        body.append(P("取数通道暂未就绪时，请先点击「刷新诊断」；"
                      "若仍未连接，请关闭本应用窗口后重新双击 启动.bat。", cls="notice"))
    if checked_at:
        body.append(P(f"检查时间：{_fmt_time(checked_at)}", cls="health-time"))
    return Section(*body, id="health-panel", cls="card health-panel")
