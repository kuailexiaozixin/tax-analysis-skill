#!/usr/bin/env python3
"""内存态取数节流与反爬冷却：零磁盘、零外部依赖、任意用户通用。

只保存进程内的最近请求时间戳与冷却截止时刻，不缓存任何政策文本或检索结果；
进程退出即清零，不占本地存储空间。供 HTTP 优先通道与 CDP 兜底共用。
"""
from __future__ import annotations

import threading
import time

# 实测最小间隔（秒）：flk 连续请求过快会断连、wechat 元宝须错峰
MIN_INTERVAL = {"flk": 0.6, "wechat": 1.5, "shui5": 0.3}
# 命中风控后的默认冷却（秒）
COOLDOWN = {"flk": 8.0, "shui5": 30.0, "wechat": 30.0}
# 瞬时网络异常的统一短冷却（秒）：避免一次抖动封禁整源，供 HTTP 快通道与 Web 后台链共用
TRANSIENT_COOLDOWN = 1.5
# 挑战页/风控显式标记（只认真实上游字面，不做泛词误判）
WAF_MARKS = {
    "flk": ("系统异常", "访问频繁", "challenge", "验证页面"),
    "shui5": ("arg1", "renderData", "acw_sc__v2"),
    "wechat": ("/antispider/", "antispider.min.js", "anti.min.css", "appmsgcaptcha",
               "wappoc_appmsgcaptcha", "/captcha/", "tcaptcha", "环境异常",
               "完成验证后即可继续访问", "请登录后继续查看内容",
               "linkid&quot;:&quot;login_page"),
}

_lock = threading.Lock()
_last_at: dict[str, float] = {}
_blocked: dict[str, tuple[float, str]] = {}


def cooldown_left(site: str) -> float:
    with _lock:
        until, _ = _blocked.get(site, (0.0, ""))
    return max(0.0, until - time.monotonic())


def acquire(site: str, timeout: float = 2.0) -> bool:
    """在内存态串行闸内按最小间隔放行；冷却期内直接返回 False（不重试）。"""
    gap = MIN_INTERVAL.get(site, 0.0)
    deadline = time.monotonic() + timeout
    with _lock:
        if time.monotonic() < _blocked.get(site, (0.0, ""))[0]:
            return False
    while True:
        with _lock:
            now = time.monotonic()
            if now >= _blocked.get(site, (0.0, ""))[0]:
                wait = gap - (now - _last_at.get(site, 0.0))
                if wait <= 0:
                    _last_at[site] = now
                    return True
            else:
                return False
        if time.monotonic() + wait >= deadline:
            return False
        time.sleep(min(wait, 0.1))


def mark_blocked(site: str, reason: str = "", seconds: float | None = None) -> None:
    with _lock:
        _blocked[site] = (time.monotonic() + (COOLDOWN.get(site, 10.0) if seconds is None else seconds),
                          reason)


def mark_ok(site: str) -> None:
    with _lock:
        _blocked.pop(site, None)


def is_challenge(site: str, text: str = "", status: int = 200) -> bool:
    """只认上游真实风控字面与限流状态码；正常空结果不误判。"""
    if status == 429:
        return True
    if not text:
        return False
    return any(m in text for m in WAF_MARKS.get(site, ()))
