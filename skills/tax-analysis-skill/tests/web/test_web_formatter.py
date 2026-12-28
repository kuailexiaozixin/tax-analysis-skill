#!/usr/bin/env python3
"""formatter 子集：来源标签、时效徽章、结果卡片、详情/工具/健康/引导片段。"""
import sys
from pathlib import Path

from fastcore.xml import to_xml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from web import formatter as F  # noqa: E402
from web.catalog import DISCLAIMER  # noqa: E402
from web.config import catalog as C  # noqa: E402


def html(comp):
    return to_xml(comp)


def sample_row(**kw):
    row = {
        "source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法",
        "doc_no": "主席令第四十一号", "date": "2024-12-25", "status": "valid",
        "department": "全国人民代表大会常务委员会", "snippet": "为了健全有利于高质量发展的增值税制度。",
        "url": "https://flk.npc.gov.cn/detail2.html?id=abc",
    }
    row.update(kw)
    return row


def test_format_source_tag_contains_label_realtime_and_time():
    out = html(F.format_source_tag("flk", "2026-12-23T10:30:00+08:00"))
    assert "来源：国家法律法规数据库" in out
    assert "实时取证" not in out
    assert "2026-12-23 10:30" not in out


def test_status_meta_maps_canonical_and_chinese_labels():
    assert F.status_meta("repealed")["label"] == "已废止"
    assert F.status_meta("已废止(标题标记)")["key"] == "repealed"
    assert F.status_meta("有效")["key"] == "valid"
    assert F.status_meta("尚未生效")["key"] == "not_yet_effective"
    assert F.status_meta("已修改")["key"] == "revised"
    assert F.status_meta("")["label"] == "时效未标注"


def test_result_card_escapes_untrusted_and_highlights_keyword():
    row = sample_row(
        title="<script>alert(1)</script> 增值税若干规定",
        snippet="<img src=x onerror=alert(1)> 增值税",
        url="javascript:alert(1)",
        status="现行有效",
    )
    out = html(F.result_card(row, 0, keyword="增值税", fetched_at="2026-12-23T10:30:00+08:00"))
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "<script>alert(1)</script>" not in out
    assert "&lt;img src=x onerror=alert(1)&gt;" in out
    assert "<mark>增值税</mark>" in out
    assert "href=\"javascript:" not in out.lower()
    assert "查看原文" not in out
    assert "复制链接" not in out
    assert "来源：国家法律法规数据库" in out
    assert "实时取证" not in out
    assert "现行有效" in out
    assert "展开依据" not in out


def test_result_card_safe_link_has_security_attrs_and_copy_button():
    out = html(F.result_card(sample_row(), 2, keyword="增值税", fetched_at="2026-12-23T10:30:00+08:00"))
    assert 'data-original="/original?' in out
    assert "复制链接" not in out
    assert 'target="_blank"' not in out
    assert "/original?" in out
    assert "权威层" not in out
    assert "来源与取证时间以页面实时查询为准" not in out
    assert "data-copy-url=" not in out
    assert 'data-original="/original?' in out
    assert "data-original=\"/original?" in out


def test_results_panel_lists_tax_filters_summary_and_disclaimer():
    outcome = {
        "kind": "results", "ok": True, "mode": "aggregate", "mode_label": "六源聚合",
        "keyword": "留抵退税", "tax": {"type": "增值税", "matched_alias": "留抵退税", "parent_law": "中华人民共和国增值税法"},
        "source": "", "source_label": "", "n": 10, "filters": {},
        "rows": [sample_row(source="chinatax", authority_tier="T1")],
        "total": 1, "status": "ok", "message": "", "diagnosis": "",
        "ok_sources": ["chinatax", "flk"], "failed_sources": ["wechat"],
        "source_summary": {"chinatax": 1, "flk": 2}, "retry": False,
        "fetched_at": "2026-12-23T10:30:00+08:00",
    }
    out = html(F.results_panel(outcome))
    assert 'id="results"' in out
    assert "税种归一" in out and "增值税" in out and "留抵退税" in out
    assert "国家税务总局" in out and "国家法律法规数据库" in out
    assert "共 1 条" in out
    assert "实时取证" not in out
    assert DISCLAIMER in out
    assert "failed" in out.lower() or "未取到" in out


def test_results_panel_error_has_retry_but_validation_has_none():
    err = {
        "kind": "error", "ok": False, "mode": "aggregate", "mode_label": "六源聚合",
        "keyword": "增值税", "tax": None, "source": "", "source_label": "", "n": 10,
        "filters": {}, "rows": [], "total": 0, "status": "shell_unavailable",
        "message": "数据源未连接：9333 CDP 壳未就绪。", "diagnosis": "", "ok_sources": [],
        "failed_sources": ["chinatax"], "source_summary": {}, "retry": True,
        "fetched_at": "2026-12-23T10:30:00+08:00",
    }
    out = html(F.results_panel(err))
    assert 'id="search-retry"' in out and 'hx-include="#search-form input, #search-form select"' in out
    assert 'hx-include="#search-form"' not in out
    assert "数据源未连接" in out
    bad = dict(err, kind="validation_error", retry=False, message="请输入检索关键词。")
    out2 = html(F.results_panel(bad))
    assert "请输入检索关键词" in out2
    assert 'id="search-retry"' not in out2


def test_results_panel_empty_state():
    empty = {
        "kind": "empty", "ok": True, "mode": "single", "mode_label": "单源精查",
        "keyword": "不存在的词", "tax": None, "source": "flk", "source_label": "国家法律法规数据库",
        "n": 10, "filters": {}, "rows": [], "total": 0, "status": "empty_confirmed",
        "message": "上游已明确返回 0 条结果。", "diagnosis": "", "ok_sources": ["flk"],
        "failed_sources": [], "source_summary": {"flk": 0}, "retry": False,
        "fetched_at": "2026-12-23T10:30:00+08:00",
    }
    out = html(F.results_panel(empty))
    assert 'id="results"' in out and "未检索到" in out
    assert "0 条" in out


def test_detail_panel_has_four_tabs_close_disclaimer_and_escaped_body():
    info = {
        "source": "flk", "title": "中华人民共和国增值税法", "doc_no": "主席令第四十一号",
        "date": "2024-12-25", "status": "valid", "status_raw": "有效", "tier": "T1",
        "department": "全国人大常委会", "snippet": "摘要", "url": "https://flk.npc.gov.cn/detail2.html?id=x",
        "read_ok": True, "body": "<script>alert(1)</script>\n第一条 在中华人民共和国境内销售货物。",
        "read_message": "", "fetched_at": "2026-12-23T10:30:00+08:00",
    }
    out = html(F.detail_panel(info))
    for tab in ("结论", "政策依据", "限制与风险", "原文正文"):
        assert tab in out
    assert 'data-detail-tab="conclusion"' in out
    assert 'data-detail-tab="text"' in out
    assert "data-close-detail" in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "<script>alert(1)</script>" not in out
    assert DISCLAIMER in out
    assert "实时取证" not in out


def test_detail_panel_without_body_shows_read_message():
    info = {
        "source": "chinatax", "title": "关于增值税的通知", "doc_no": "", "date": "",
        "status": "unknown", "status_raw": "", "tier": "T1", "department": "",
        "snippet": "", "url": "https://www.chinatax.gov.cn/a", "read_ok": False,
        "body": "", "read_message": "数据源未连接：9333 CDP 壳未就绪。",
        "fetched_at": "2026-12-23T10:30:00+08:00",
    }
    out = html(F.detail_panel(info))
    assert "数据源未连接" in out
    assert "原文地址" in out


def test_tool_result_panel_error_and_data():
    tool = {"label": "出口退税率查询", "desc": "按商品代码查退税率"}
    ok = {
        "tool": "qrefund", "label": "出口退税率查询", "ok": True, "status": "ok",
        "exit_code": 0, "message": "", "fetched_at": "2026-12-23T10:30:00+08:00",
        "data": {"service": "qrefund", "title": "出口退税率查询", "url": "https://hd.chinatax.gov.cn/x",
                 "filled": ["code", "name"], "resultText": "征税税率 9%\n增值税退税率 0%",
                 "tables": [{"rows": ["商品名称 | 征税税率", "野马 | 9%"]}],
                 "diagnosis": "结果以官方页面为准", "inputs": []},
    }
    out = html(F.tool_result_panel(ok))
    assert 'id="tool-result"' in out and "出口退税率查询" in out
    assert "征税税率 9%" in out and "野马 | 9%" in out
    assert "原始回执" in out
    err = dict(ok, ok=False, status="shell_unavailable", message="数据源未连接：9333 CDP 壳未就绪。",
               data={})
    out2 = html(F.tool_result_panel(err))
    assert "数据源未连接" in out2
    assert 'id="tool-retry"' in out2 and 'hx-include="#tool-form input"' in out2


def test_filters_fragment_aggregate_vs_single_real_controls():
    agg = html(F.filters_fragment({"mode": "aggregate"}))
    assert 'name="source"' in agg and 'name="n"' not in agg
    assert 'name="scope"' in agg and 'name="province"' not in agg
    assert 'name="status"' not in agg and 'name="date_from"' in agg
    flk = html(F.filters_fragment({"mode": "single", "source": "flk", "status": "现行有效", "sort": "relevance", "date_from": "2024-01-01", "date_to": "2024-12-31"}))
    assert 'name="source"' in flk and 'name="status"' in flk and 'name="sort"' in flk
    assert 'name="date_from"' in flk and 'name="date_to"' in flk
    assert 'value="现行有效" selected' in flk.replace(" selected=\"selected\"", " selected")
    assert 'value="relevance" selected' in flk.replace(" selected=\"selected\"", " selected")
    chinatax = html(F.filters_fragment({"mode": "single", "source": "chinatax"}))
    assert 'name="aging"' in chinatax and 'name="date_from"' in chinatax
    wechat = html(F.filters_fragment({"mode": "single", "source": "wechat"}))
    assert 'name="time_filter"' in wechat and 'name="channel"' in wechat


def test_guide_panel_steps_and_buttons():
    s1 = html(F.guide_panel(1))
    assert "下一步" in s1 and 'name="nature"' in s1
    assert s1.count('name="nature"') == len(C.GUIDE_NATURES) == 6
    s2 = html(F.guide_panel(2, "norm_text", "增值税"))
    assert "上一步" in s2 and "下一步" in s2 and 'value="增值税"' in s2
    s3 = html(F.guide_panel(3, "norm_text", "增值税"))
    assert "上一步" in s3 and "生成搜索" in s3
    assert 'hx-post="/guide/apply"' in s3
    assert "国家法律法规数据库" in s3


def test_health_panel_shows_connection_sources_and_refresh():
    data = {"ok": False, "endpoint": "http://127.0.0.1:9333", "cdp": "",
            "message": "未连接：连接被拒绝", "sources": ["chinatax", "flk", "qrefund", "q12366"],
            "last_diagnosis": "数据源未连接", "checked_at": "2026-12-23T10:30:00+08:00"}
    out = html(F.health_panel(data))
    assert 'id="health-panel"' in out and 'id="health-refresh"' in out
    assert "未连接" in out and "9333" in out
    assert "qrefund" in out and "数据源未连接" in out
    assert 'hx-get="/health-panel"' in out


def test_results_panel_has_source_filter_chips_and_pagination():
    """聚合结果提供可点击源标签与分页导航器。"""
    outcome = {
        "kind": "results", "ok": True, "mode": "aggregate", "mode_label": "六源聚合",
        "keyword": "增值税", "source": "", "source_label": "", "filters": {},
        "rows": [sample_row(source="chinatax"), sample_row(source="flk")],
        "total": 2, "status": "ok", "message": "", "diagnosis": "",
        "ok_sources": ["chinatax", "flk"], "failed_sources": [],
        "source_summary": {"chinatax": 1, "flk": 1}, "retry": False,
        "fetched_at": "2026-12-23T10:30:00+08:00",
    }
    out = html(F.results_panel(outcome))
    assert 'data-filter-source="chinatax"' in out
    assert 'data-filter-source="flk"' in out
    assert 'data-filter-source="all"' in out
    assert 'id="results-pager"' in out
    assert 'data-page-size="10"' in out


def test_web_js_has_source_filter_and_pagination_logic():
    """前端脚本包含源标签筛选与分页导航实现。"""
    from web import views
    assert "data-filter-source" in views.JS
    assert "results-pager" in views.JS
    assert "data-page-size" in views.JS
    assert "htmx:afterSwap" in views.JS


def test_subprocess_bridge_suppresses_console_window():
    """取数子进程不弹控制台窗口（后台静默执行）。"""
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.fetch import web_bridge as W
    import inspect
    src = inspect.getsource(W._run)
    assert "CREATE_NO_WINDOW" in src
