#!/usr/bin/env python3
"""Web 视图域测试。"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fakes import make_client, HX, fake_search_fetch, _write_out  # noqa: E402
from web import catalog as C, formatter, service  # noqa: E402
from scripts.fetch.web_bridge import FetchResult # noqa: E402


def test_tool_endpoints_query_open_and_unknown(monkeypatch):
    calls = []

    def fake(src, mode, *args, out=None, timeout=120, **kw):
        calls.append((src, mode, args))
        if src == "qrefund":
            _write_out(out, {
                "status": "ok", "ok": True, "service": "qrefund", "title": "出口退税率查询",
                "url": "https://hd.chinatax.gov.cn/x", "filled": ["code", "name"],
                "resultText": "征税税率 9%\n增值税退税率 0%",
                "tables": [{"rows": ["商品名称 | 征税税率", "野马 | 9%"]}],
                "diagnosis": "结果以官方页面为准", "inputs": [],
            })
        else:
            _write_out(out, {"status": "ok", "ok": True, "service": src, "inputs": []})
        return FetchResult("chinatax", mode, 0, {"status": "ok"})

    monkeypatch.setattr(service.web_bridge, "fetch", fake)
    c = make_client()
    r = c.post("/tool/qrefund", data={"code": "0101210010", "goods_name": "野马"}, headers=HX)
    assert r.status_code == 200 and "<html" not in r.text.lower()
    assert 'id="tool-result"' in r.text and "出口退税率查询" in r.text
    assert "征税税率 9%" in r.text and "野马 | 9%" in r.text and "原始回执" in r.text
    assert calls[0] == ("qrefund", "query", ("--code", "0101210010", "--name", "野马"))

    r2 = c.post("/tool/qetax", data={}, headers=HX)
    assert r2.status_code == 200 and calls[1] == ("qetax", "open", ())
    assert 'id="tool-result"' in r2.text and "数据源未连接" not in r2.text

    r3 = c.post("/tool/nope", data={}, headers=HX)
    assert r3.status_code == 200 and "未知工具" in r3.text

    r4 = c.post("/tool/q12366", data={"question": "x" * 300}, headers=HX)
    assert r4.status_code == 200 and "过长" in r4.text
    assert len(calls) == 2



def test_tool_shell_unavailable_has_retry_including_form(monkeypatch):
    def dead(src, mode, *args, out=None, timeout=120, **kw):
        return FetchResult("chinatax", mode, 10, {"status": "shell_unavailable"})

    monkeypatch.setattr(service.web_bridge, "fetch", dead)
    c = make_client()
    r = c.post("/tool/qrefund", data={"code": "1"}, headers=HX)
    assert "数据源未连接" in r.text
    assert 'id="tool-retry"' in r.text and 'hx-include="#tool-form input"' in r.text



def test_guide_steps_and_apply(monkeypatch):
    c = make_client()
    s1 = c.get("/guide?step=1", headers=HX)
    assert s1.status_code == 200 and 'id="guide-panel"' in s1.text and "下一步" in s1.text
    assert s1.text.count('name="nature"') == 6

    s2 = c.get("/guide", params={"step": 2, "nature": "norm_text", "keyword": "增值税"}, headers=HX)
    assert "上一步" in s2.text and "下一步" in s2.text and 'value="增值税"' in s2.text

    s3 = c.get("/guide", params={"step": 3, "nature": "norm_text", "keyword": "增值税"}, headers=HX)
    assert "生成搜索" in s3.text and 'hx-post="/guide/apply"' in s3.text
    assert "国家法律法规数据库" in s3.text

    tool_step = c.get("/guide", params={"step": 3, "nature": "data_point", "keyword": "0101210010"},
                      headers=HX)
    assert "出口退税率" in tool_step.text and 'hx-post="/tool/qrefund"' in tool_step.text

    calls = {}
    monkeypatch.setattr(service.web_bridge, "fetch", fake_search_fetch(calls))
    applied = c.post("/guide/apply", data={
        "nature": "law", "mode": "single", "source": "flk", "keyword": "增值税", "n": "10",
    }, headers=HX)
    assert applied.status_code == 200 and "<html" not in applied.text.lower()
    assert calls["src"] == "flk" and calls["args"] == ("增值税",)
    assert "中华人民共和国增值税法" in applied.text
    assert "单源精查" in applied.text



def test_health_json_and_panel_fragment(monkeypatch):
    monkeypatch.setattr(service, "probe_shell", lambda timeout=2.0: {
        "ok": False, "endpoint": "http://127.0.0.1:9333", "cdp": "",
        "message": "未连接：连接被拒绝",
    })
    monkeypatch.setattr(service.web_bridge, "list_sources",
                        lambda: ["chinatax", "flk", "qrefund", "q12366"])
    c = make_client()
    h = c.get("/health")
    assert h.status_code == 200
    data = h.json()
    assert data["ok"] is False and "9333" in data["endpoint"]
    assert data["sources"] == ["chinatax", "flk", "qrefund", "q12366"]
    assert "checked_at" in data

    p = c.get("/health-panel", headers=HX)
    assert p.status_code == 200 and "<html" not in p.text.lower()
    assert 'id="health-panel"' in p.text and 'id="health-refresh"' in p.text
    assert "未连接" in p.text and "9333" in p.text and "qrefund" in p.text
    assert 'hx-get="/health-panel"' in p.text



