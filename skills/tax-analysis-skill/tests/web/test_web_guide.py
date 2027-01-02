#!/usr/bin/env python3
"""Web 视图域测试。"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fakes import make_client, HX, fake_search_fetch, _write_out  # noqa: E402
from web import catalog as C, service  # noqa: E402
from web.ui import panels as formatter  # noqa: E402
from scripts.fetch.web_bridge import FetchResult # noqa: E402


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
    assert "出口退税率" in tool_step.text and 'hx-post="/guide/apply"' in tool_step.text

    calls = {}
    monkeypatch.setattr(service.web_bridge, "fetch", fake_search_fetch(calls))
    applied = c.post("/guide/apply", data={
        "nature": "law", "mode": "single", "source": "flk", "keyword": "增值税", "n": "10",
    }, headers=HX)
    assert applied.status_code == 200 and "<html" not in applied.text.lower()
    assert calls["src"] == "flk" and calls["args"] == ("增值税",)
    assert "中华人民共和国增值税法" in applied.text
    assert "单源精查" in applied.text






