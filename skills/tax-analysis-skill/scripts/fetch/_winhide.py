#!/usr/bin/env python3
"""Windows 隐藏 WebView2 后台页顶层窗口。

pywebview/WebView2 宿主中 `context.new_page()` 会创建独立顶层窗口（而非标签页），
取数导航时该窗口会显示目标站点，干扰用户前台任务。本模块在创建后台页前后采集
可见窗口差集，立即以 SW_HIDE 隐藏新增窗口；非 Windows 平台为空操作。
"""
from __future__ import annotations

import os


def _user32():
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM),
                              wintypes.LPARAM]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    return u, ctypes, wintypes


def visible_hwnds() -> set[int]:
    """当前可见顶层窗口句柄集合；非 Windows 返回空集。"""
    if os.name != "nt":
        return set()
    u, ctypes, wintypes = _user32()
    out: set[int] = set()

    def cb(hwnd, _):
        if u.IsWindowVisible(hwnd):
            out.add(int(hwnd))
        return True

    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.EnumWindows(proto(cb), 0)
    return out


def hide_new(before: set[int]) -> int:
    """隐藏相对 before 新增的可见窗口，返回隐藏数量；非 Windows 返回 0。"""
    if os.name != "nt" or not before:
        return 0
    u, _, _ = _user32()
    added = visible_hwnds() - before
    for hwnd in added:
        u.ShowWindow(hwnd, 0)  # SW_HIDE
    return len(added)
