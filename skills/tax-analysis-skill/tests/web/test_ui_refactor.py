#!/usr/bin/env python3
"""首页交互重构 TDD：财政部预算收口、引导前置、官网工具标签、移除健康诊断与假工具。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fakes import make_client  # noqa: E402
from web import app as APP, catalog as C  # noqa: E402


def test_mof_budget_is_bounded_and_practice_slot_closes(monkeypatch):
    """财政部 HTTP 失败后的 CDP 兜底须受总预算约束，/search/practice 不再长期显示「检索中…」。"""
    seen = {}
    monkeypatch.setattr(APP.service, "fast_background_from_form", lambda form: None)

    def slow_cdp(form, source, timeout=20):
        seen["timeout"] = timeout
        return None

    monkeypatch.setattr(APP.service, "cdp_source_from_form", slow_cdp)
    law = APP.service._outcome(
        {"mode": "aggregate", "keyword": "增值税", "source": "", "filters": {}},
        rows=[{"uid": "chinatax:1", "source": "chinatax", "title": "增值税法", "url": "https://a"}],
        ok_sources=["chinatax"], source_summary={"chinatax": 1},
    )
    job = APP._new_job(law, {"keyword": "增值税", "mode": "aggregate"})
    APP._run_mof(job, {"keyword": "增值税", "mode": "aggregate"})
    assert 0 < seen["timeout"] <= APP.SOURCE_TIMEOUTS["mof"] <= 12.0
    r = make_client().get("/search/practice", params={"job": job, "keyword": "增值税"})
    assert "财政部：检索中" not in r.text
    assert "财政部 · 重试该源" in r.text
    APP._JOBS.clear()


def test_mof_cdp_fallback_gets_only_remaining_budget(monkeypatch):
    """HTTP 用掉 9.5 s 后，CDP 兜底只拿剩余预算（≤ 3 s），总耗时不超 12 s。"""
    clock = iter([0.0, 0.0, 9.5, 9.5, 9.5])
    monkeypatch.setattr(APP.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(APP.service, "fast_background_from_form", lambda form: None)
    seen = {}
    monkeypatch.setattr(APP.service, "cdp_source_from_form",
                        lambda form, source, timeout=20: seen.setdefault("timeout", timeout))
    APP._run_mof("fake-job", {"keyword": "增值税", "mode": "aggregate"})
    assert 0 < seen["timeout"] <= 3
    APP._JOBS.pop("fake-job", None)


def test_guide_precedes_results_in_page_and_nav():
    """引导式提问是入口步骤，须排在搜索结果区之前。"""
    t = make_client().get("/").text
    assert t.index('id="guide-panel"') < t.index('id="results"')
    assert t.index('href="#guide-panel"') < t.index('href="#results"')


def test_tool_tags_after_quick_taxes_link_to_official_sites():
    """工具标签紧接快捷税种，仅作官网跳转，不含站内假表单。"""
    t = make_client().get("/").text
    assert t.index('data-quick-tax="增值税"') < t.index('id="tools"') < t.index('id="guide-panel"')
    assert 'id="tool-form"' not in t and 'id="tool-result"' not in t
    assert 'hx-post="/tool/' not in t
    for label, url in C.TOOL_LINKS:
        assert f'href="{url}"' in t and label in t
    assert all(url.startswith("https://") and "chinatax.gov.cn" in url for _, url in C.TOOL_LINKS)


def test_guide_data_point_uses_real_search_and_health_removed():
    """引导的数据查询落到真实检索；健康诊断与假工具路由全部移除。"""
    c = make_client()
    t = c.get("/").text
    assert "健康诊断" not in t and 'id="health-panel"' not in t
    assert c.get("/health").status_code == 404
    assert c.get("/health-panel").status_code == 404
    assert c.post("/tool/qrefund", data={}).status_code == 404
    step = c.get("/guide", params={"step": 3, "nature": "data_point", "keyword": "0101210010"})
    assert 'hx-post="/guide/apply"' in step.text and 'hx-post="/tool/qrefund"' not in step.text
