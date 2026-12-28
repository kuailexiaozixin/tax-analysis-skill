#!/usr/bin/env python3
"""pywebview 应用内真实点击验收（connect_over_cdp 附着真实窗口，不启系统浏览器）。

前置：web/启动.bat 已启动应用（8765 服务 + 9333 CDP 壳）。
用法：python tests/live/app_in_clicks.py
"""
import sys
from pathlib import Path

VENV = Path(__file__).resolve().parents[2] / "web" / ".venv" / "Lib" / "site-packages"
if VENV.exists():
    sys.path.insert(0, str(VENV))
from playwright.sync_api import sync_playwright  # noqa: E402


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9333", timeout=10000)
        app = next((pg for ctx in b.contexts for pg in ctx.pages
                    if "127.0.0.1:8765" in pg.url), None)
        if app is None:
            print("未找到应用窗口"); return 1
        app.fill("#keyword", "增值税")
        app.click("#search-btn")
        app.wait_for_selector(".result-card", timeout=180000)
        assert app.locator(".result-card").count() > 10
        noise = [w for w in ("实时取证", "权威层", "复制链接", "来源与取证时间以页面实时查询为准")
                 if w in app.locator("#results").inner_text()]
        assert not noise, f"卡片含无效信息：{noise}"
        assert app.locator("#results-pager button").count() > 0

        src = app.locator('[data-filter-source]:not([data-filter-source="all"])').first
        total = int("".join(ch for ch in src.inner_text() if ch.isdigit()))
        src.click()
        assert app.evaluate("()=>[...document.querySelectorAll('.result-card')].filter(c=>!c.hidden).length") == min(total, 10)
        app.locator('[data-filter-source="all"]').click()

        app.locator(".result-card .result-title").first.click()
        app.wait_for_selector("#result-modal:not([hidden])", timeout=15000)
        assert "返回检索结果" in app.locator("[data-close-modal]").inner_text()
        app.click("[data-close-modal]")
        assert app.locator("#result-modal").get_attribute("hidden") is not None

        if app.locator("#detail-panel").count() == 0:
            app.locator(".btn-detail").first.click()
            app.wait_for_selector("#detail-panel", timeout=30000)
        assert app.locator("#detail-panel").count() > 0
        app.locator('#results-pager button:has-text("下一页")').click()
        assert "第 2 /" in app.locator(".pager-info").inner_text()
        if app.locator("#filters-wrap").get_attribute("hidden") is not None:
            app.click("#filters-toggle")
        assert app.locator("#filters-wrap").get_attribute("hidden") is None
        app.click("#health-refresh")
        app.wait_for_timeout(1500)
        assert "已连接" in app.locator("#health-panel").inner_text()
        app.locator(".quick-tax").first.click()
        app.wait_for_timeout(1000)
        print("APP-IN CLICKS PASS")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
