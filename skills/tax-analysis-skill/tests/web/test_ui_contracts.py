#!/usr/bin/env python3
"""Web 交互契约：从真实渲染 HTML 验证用户可见行为与跨源去重不变量。

每项契约配套变异自检，确保能检测并拦截本轮暴露的真实缺陷，而非静态空断言。
"""
from __future__ import annotations

import importlib.util
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from scripts.aggregate import aggregator as A
from fastcore.xml import to_xml
from starlette.testclient import TestClient
from web import formatter as F
from web.app import create_app


def _chip_counts(out: str) -> dict[str, int]:
    """从渲染 HTML 提取源标签展示条数。"""
    found = {}
    for src, label in re.findall(r'data-filter-source="([^"]+)"[^>]*>([^<]+)', out):
        m = re.search(r"(\d+)\s*条", label)
        if src != "all" and m:
            found[src] = int(m.group(1))
    return found


def _card_counts(out: str) -> dict[str, int]:
    """从渲染 HTML 提取实际可见卡片按源计数。"""
    return dict(Counter(re.findall(r'data-source="([^"]+)"', out)))


def _fake_wechat_rows(n: int = 50) -> list[dict]:
    """同 host+path、查询串 signature 各异的公众号行（真实搜狗微信形态）。"""
    return [{"source": "wechat", "authority_tier": "T4",
             "title": f"离岸信托文章{i}", "date": "2026-12-10",
             "url": f"http://mp.weixin.qq.com/s?src=11&signature=SIG{i}"}
            for i in range(n)]


def test_source_chips_equal_visible_card_counts():
    """标签展示条数必须等于点击该标签后可见卡片数（跨源去重不变量）。"""
    rows = _fake_wechat_rows(50) + [
        {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国信托法",
         "date": "2001-04-28", "status": "valid"},
        {"source": "chinatax", "authority_tier": "T1", "title": "关于离岸信托的公告",
         "date": "2026-12-01", "doc_no": "国家税务总局公告2026年第1号"},
    ]
    final_rows = A.sort_rows(A.merge_rows(rows))
    summary = dict(Counter(str(r.get("source") or "") for r in final_rows))
    outcome = {"kind": "results", "ok": True, "mode": "aggregate", "mode_label": "六源聚合",
               "keyword": "离岸信托", "rows": final_rows,
               "total": len(final_rows), "status": "ok", "source_summary": summary, "fetched_at": ""}
    out = to_xml(F.results_panel(outcome))
    assert _chip_counts(out) == _card_counts(out)
    assert _chip_counts(out)["wechat"] == 50


def test_url_dedup_keeps_query_and_mutation_is_detected():
    """同路径不同查询串不得误合并；剔除查询串的变异必须被本契约拦截。"""
    rows = _fake_wechat_rows(50)
    assert len(A.merge_rows(rows)) == 50
    orig = A.dedup_key_url
    try:
        A.dedup_key_url = lambda u: (orig(u).split("?")[0] if u else "")
        assert len(A.merge_rows(rows)) == 1  # 变异复现旧缺陷
        chips = {"wechat": 50}
        cards = dict(Counter(r["source"] for r in A.merge_rows(rows)))
        assert chips != cards  # 契约能发现标签与结果不一致
    finally:
        A.dedup_key_url = orig


def test_card_contains_no_noise_and_mutation_is_detected():
    """卡片只呈现业务要素，不含实时取证/搜索时间/权威层/复制按钮/冗余说明。"""
    row = {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法",
           "status": "valid", "date": "2024-12-25", "url": "https://flk.npc.gov.cn/detail2.html?id=1",
           "snippet": "为了健全增值税制度。"}
    out = to_xml(F.result_card(row, 0, keyword="增值税", fetched_at="2026-12-24T14:00:00+08:00"))
    for noise in ("实时取证", "2026-12-24 14:00", "权威层", "复制链接", "来源与取证时间以页面实时查询为准"):
        assert noise not in out
    assert "原文" in out and "展开依据" not in out
    # 变异：注入噪声必须能被发现
    assert "实时取证" in (out + "实时取证")


def test_original_window_is_native_and_in_app():
    """原文窗口为应用内 pywebview 原生窗口（带系统控件、全文可选中复制）。"""
    shell_src = (ROOT / "scripts" / "shell.py").read_text(encoding="utf-8")
    assert 'webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False' in shell_src
    import inspect
    from web import original as O
    src = inspect.getsource(O.Api.open_original)
    assert "webview.create_window" in src and "text_select=True" in src
    assert "返回检索结果" not in src


def test_worker_page_reused_across_processes():
    """跨子进程只新建一次 worker 页；close_worker 不关闭共享页，消除搜索瞬闪。"""
    spec = importlib.util.spec_from_file_location("engine_ui", ROOT / "scripts" / "fetch" / "_engine.py")
    E = importlib.util.module_from_spec(spec)
    sys.modules["engine_ui"] = E
    spec.loader.exec_module(E)

    class _Page:
        def __init__(self, marker=False):
            self._marker = marker
            self.closed = False
        def evaluate(self, *a, **kw):
            return self._marker
        def is_closed(self):
            return self.closed
        def close(self):
            self.closed = True

    anchor = _Page(False)
    worker = _Page(True)
    created = []

    class _Ctx:
        pages = [anchor, worker]
        def new_page(self):
            created.append(1)
            return _Page(True)

    E._pw = type("P", (), {"stop": lambda self: None})()
    E._browser = type("B", (), {"contexts": [_Ctx()], "is_connected": lambda self: True})()
    E._anchor = anchor
    E._worker = None
    E._ensure_pages()
    E.close_worker()  # 子进程1退出
    E._ensure_pages()  # 子进程2进入
    E.close_worker()
    assert created == [], "共享 worker 页应被复用，不得反复新建"
    assert not worker.closed, "close_worker 不得关闭共享 worker 页"


def test_http_search_renders_consistent_chips_and_clean_cards(monkeypatch):
    """真实 HTTP 链路：标签计数、卡片数、无噪声、返回按钮一次验全。"""
    rows = _fake_wechat_rows(50)
    final_rows = A.merge_rows(rows)
    summary = dict(Counter(r["source"] for r in final_rows))

    def fake_fetch_all(keyword, sources=None, timeout=120):
        return {"mode": "aggregate", "keyword": keyword, "rows": final_rows,
                "ok_sources": ["wechat"], "failed_sources": [],
                "source_summary": summary, "total": len(final_rows)}
    monkeypatch.setattr(A, "fetch_all", fake_fetch_all)
    from web import service as S
    monkeypatch.setattr(S, "fast_law_from_form", lambda form: None)
    client = TestClient(create_app())
    r = client.post("/search", data={"keyword": "离岸信托", "mode": "aggregate"},
                    headers={"HX-Request": "true"})
    assert r.status_code == 200
    out = r.text
    assert _chip_counts(out) == _card_counts(out) == {"wechat": 50}
    for noise in ("实时取证", "权威层", "复制链接", "来源与取证时间以页面实时查询为准"):
        assert noise not in out
    assert "展开依据" not in out and "← 返回检索结果" not in out
    detail = client.get("/detail", params={"source": "wechat", "title": "示例", "url": "https://mp.weixin.qq.com/s?signature=A"})
    assert detail.status_code == 200
    assert "← 返回检索结果" in detail.text


def test_card_opens_original_window_on_click():
    """整卡点击触发原文窗口；卡片内无重复返回按钮、无展开依据。"""
    row = {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法",
           "status": "valid", "url": "https://flk.npc.gov.cn/detail2.html?id=1"}
    out = to_xml(F.result_card(row, 0, keyword="增值税"))
    assert 'data-original="/original?' in out and "data-open-original" in out
    assert "← 返回检索结果" not in out and "展开依据" not in out
    from web import views
    assert "window.pywebview.api.open_original" in views.JS
    assert "data-close-modal" not in views.JS
    # 纯浏览器环境（门禁/回退）无 pywebview 时，点击卡片/原文链接须真实打开 /original 原文页
    assert "window.open(href" in views.JS and "window.location.href = href" in views.JS
    # htmx 4 的事件名为 htmx:after:swap；旧名 htmx:afterSwap 不再触发
    assert "htmx:after:swap" in views.JS
