#!/usr/bin/env python3
"""微信公众号源契约回归：故障形态、退出码、零磁盘、通道与排序（TDD 先红后绿）。"""
from __future__ import annotations

import datetime
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "search_source" / "wechat"))

from scripts.fetch import _engine as eng
from scripts.fetch import fast_http as FH
from scripts.fetch import pacing as PC
from scripts.core import ranking as R
from scripts.core._common import FetchError
import fetch as W  # noqa: E402


def _invoke(argv, out):
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(sys, "argv", ["fetch.py", *argv, "--out", str(out)])
        with pytest.raises(SystemExit) as exc:
            W.main()
        return exc.value.code, json.loads(out.read_text(encoding="utf-8"))
    finally:
        monkeypatch.undo()


def test_pacing_recognizes_sogou_captcha_and_wechat_wall():
    assert "/captcha/" in PC.WAF_MARKS["wechat"]
    assert "tcaptcha" in PC.WAF_MARKS["wechat"]
    assert PC.is_challenge("wechat", "https://www.sogou.com/captcha/?tcaptcha=1")
    assert PC.is_challenge("wechat", "wappoc_appmsgcaptcha")
    assert not PC.is_challenge("wechat", "增值税政策解读与实务问答")


def test_short_circuit_and_captcha_are_blocked_antibot_not_empty_confirmed(tmp_path):
    for diag in ("元宝通道短接", "搜狗结果页已加载但无结果卡片：可能触发反爬验证"):
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(W, "_search", lambda *a, **kw: {
            "rows": [], "diagnosis": diag, "shortCircuit": "短接" in diag})
        out = tmp_path / "r.json"
        try:
            monkeypatch.setattr(sys, "argv", ["fetch.py", "search", "增值税", "--out", str(out)])
            with pytest.raises(SystemExit) as exc:
                W.main()
        finally:
            monkeypatch.undo()
        data = json.loads(out.read_text(encoding="utf-8"))
        assert exc.value.code == 4, diag
        assert data["status"] == "blocked_antibot"
        assert not data.get("confirmed_empty")


def test_genuine_zero_hit_still_empty_confirmed(tmp_path):
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(W, "_search", lambda *a, **kw: {
        "rows": [], "diagnosis": "本页 0 条：该词在公众号频道无结果", "zero_hit": True})
    out = tmp_path / "r.json"
    try:
        monkeypatch.setattr(sys, "argv", ["fetch.py", "search", "增值税", "--out", str(out)])
        with pytest.raises(SystemExit) as exc:
            W.main()
    finally:
        monkeypatch.undo()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert exc.value.code == 0 and data["status"] == "empty_confirmed"


@pytest.mark.parametrize("mode,argv", [
    ("search", ["search", "增值税"]),
    ("read", ["read", "https://mp.weixin.qq.com/s/x"]),
    ("open", ["open", "https://weixin.sogou.com/"]),
])
def test_shell_not_ready_emits_envelope_rc10(tmp_path, mode, argv):
    monkeypatch = pytest.MonkeyPatch()
    def boom(*a, **kw):
        raise eng.ShellNotReady("CDP 端点不可达")
    monkeypatch.setattr(W, "_search", boom) if mode == "search" else None
    if mode == "read":
        monkeypatch.setattr(W.eng, "read_body", boom)
    elif mode == "open":
        monkeypatch.setattr(W.eng, "open_page", boom)
    out = tmp_path / "r.json"
    try:
        monkeypatch.setattr(sys, "argv", ["fetch.py", *argv, "--out", str(out)])
        with pytest.raises(SystemExit) as exc:
            W.main()
    finally:
        monkeypatch.undo()
    assert exc.value.code == 10
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "shell_unavailable"


def test_yuanbao_pace_gate_is_memory_only(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(PC, "acquire", lambda site: True)
    W._yuanbao_pace_gate()
    assert list(tmp_path.rglob("*")) == []


def test_yuanbao_ui_captcha_marks_blocked(monkeypatch):
    PC.mark_ok("wechat")
    monkeypatch.setattr(W.eng, "navigate", lambda *a, **kw: 200)
    monkeypatch.setattr(W.eng, "last_page", lambda: type("P", (), {
        "url": "https://so.qq.com/captcha/?tcaptcha=1"})())
    data = W._search_yuanbao("增值税")
    assert PC.cooldown_left("wechat") > 0
    assert data["status"] == "blocked_antibot"


def test_total_matches_returned_after_dedup():
    data = {"rows": [
        {"title": "增值税问答", "date": "2026-12-20", "account": "国家税务总局", "snippet": "增值税"},
        {"title": "增值税问答", "date": "2026-12-20", "account": "国家税务总局", "snippet": "增值税"},
    ], "total": 2, "channel": "yuanbao"}
    out = W.finalize_search(data, "增值税", 0, "", "relevance")
    assert out["total"] == out["returned"] == 1
    assert out["page_cards"] == 2


def test_read_open_404_semantics(monkeypatch):
    monkeypatch.setattr(W.eng, "navigate", lambda *a, **kw: 404)
    monkeypatch.setattr(W.eng, "read_body", lambda *a, **kw: {"title": "微信公众平台", "body": ""})
    out = _invoke(["read", "https://mp.weixin.qq.com/s/xxx"], Path("D:/Loomy WorkSpace/_t.json"))
    Path("D:/Loomy WorkSpace/_t.json").unlink(missing_ok=True)
    assert out[1]["http_status"] == 404 and out[1]["not_found"] is True


def test_yuanbao_ui_login_wall_needs_human(monkeypatch):
    PC.mark_ok("wechat")
    monkeypatch.setattr(W.eng, "navigate", lambda *a, **kw: 200)
    monkeypatch.setattr(W.eng, "last_page", lambda: type("P", (), {
        "url": "https://so.qq.com/isearch?tab=weixin_article&query=x"})())
    monkeypatch.setattr(W, "classify_page", lambda *a, **kw: "login_wall")
    data = W._search("增值税", 0, "auto")
    assert data["status"] == "needs_human"


def test_authoritative_accounts_and_content_relevance():
    for acct in ("国家税务总局", "中国税务报", "第一财经", "普华永道", "金杜律师事务所", "税务研究"):
        assert R.account_tier({"account": acct}) != "unknown", acct
    rows = [
        {"title": "增值税惊爆！老板必看", "date": "2026-12-20",
         "account": "营销号", "summary": "震惊体标题，全文未涉及政策口径"},
        {"title": "关于小规模纳税人征收管理的实务解读", "date": "2026-12-20",
         "account": "国家税务总局", "summary": "增值税小规模纳税人免税额度、申报口径与 exceptions 逐条说明"},
    ]
    out = R.rank_rows(rows, "增值税")
    assert out[0]["account"] == "国家税务总局"


def test_sogou_source_removed_and_single_yuanbao_path():
    assert not hasattr(W, "_search_sogou")
    assert not hasattr(W, "SG_HOME")
    assert W.YB_TAB == "weixin_vertical"


def test_classify_yuanbao_page_shapes():
    assert W.classify_page("https://so.qq.com/captcha/?tcaptcha=1", "", "环境异常") == "captcha_wall"
    assert W.classify_page("https://so.qq.com/isearch", "", 'linkid&quot;:&quot;login_page') == "login_wall"
    assert W.classify_page("https://so.qq.com/isearch", "", "js-result-card") == "result"
    assert W.classify_page("https://so.qq.com/isearch", "", "某页面结构已变") == "structure_changed"


def test_body_gate_three_layers():
    ok = '<div id="js_content"><p>' + ("增值税政策要点。" * 100) + "</p></div>"
    assert W.body_gate(ok)["ok"] is True
    wall = '<div id="js_content">wappoc_appmsgcaptcha 环境异常</div>'
    assert W.body_gate(wall)["reason"] == "captcha_wall"
    short = '<div id="js_content"><p>短推送</p></div>'
    assert W.body_gate(short)["reason"] == "too_short"
    assert W.body_gate("<div>无正文节点</div>")["reason"] == "no_node"


def test_sort_date_local_without_global_changes():
    assert "date" not in R.SORT_CHOICES
    data = {"rows": [
        {"title": "旧", "date": "2026-01-01", "timestamp": 1767225600},
        {"title": "新", "date": "2026-12-20", "timestamp": 1797715200},
    ], "total": 2}
    out = W.finalize_search(data, "增值税", 0, "", "date")
    assert [r["title"] for r in out["rows"]] == ["新", "旧"]
    assert out["sort"] == "date"


def test_expand_time_slices_for_window_depth():
    qs = W.expand_time_slices("增值税", "1w", slices=3)
    assert len(qs) == 3 and all("增值税" in q for q in qs)
    assert qs[0] != qs[1]
    assert W.expand_time_slices("增值税", "", slices=3) == ["增值税"]


def test_ua_rotation_on_retry():
    seen = []
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(W, "YB_UA_POOL", ["UA-A", "UA-B"])
    monkeypatch.setattr(W, "_yuanbao_pace_gate", lambda: None)
    class Resp:
        status_code = 200
        def json(self):
            return {"cards": [], "timings": {"search": 1200}}
    class Sess:
        def __init__(self): self.headers = {}
        def get(self, *a, **kw): pass
        def post(self, *a, **kw):
            seen.append(self.headers.get("User-Agent"))
            if len(seen) == 1:
                raise W.requests.RequestException("transient")
            return Resp()
    monkeypatch.setattr(W.requests, "Session", Sess)
    try:
        W._search_yuanbao_http("增值税")
    finally:
        monkeypatch.undo()
    assert seen == ["UA-A", "UA-B"]


def test_screen_top_k_reads_body_and_selects_evidence():
    from scripts.aggregate import evidence as E
    rows = [
        {"title": "小规模纳税人增值税实务解读", "account": "国家税务总局", "summary": "增值税",
         "doc_no": "财政部 税务总局公告2023年第16号", "date": "2026-12-20",
         "url": "https://mp.weixin.qq.com/s/1"},
    ]
    seen = []
    def fake_read(url):
        seen.append(url)
        return {"body": "第一条 小微企业贷款利息免征增值税，依据财政部 税务总局公告2023年第16号。"}
    out = E.screen_top_k(rows, "增值税贷款利息免税", top_k=1, read_fn=fake_read)
    assert seen == [rows[0]["url"]]
    assert out["selected"] and out["selected"][0]["url"] == rows[0]["url"]
    assert out["receipt"]["read_count"] == 1


def test_web_wechat_sort_date_option_is_local_only():
    from web.config import catalog as C
    assert ("date", "发布时间↓") in C.FILTER_SPECS["wechat"][2]["options"]
    assert "date" not in R.SORT_CHOICES


def test_fast_http_wechat_applies_time_filter_and_date_sort(monkeypatch):
    from search_source.wechat import fetch as W
    PC.mark_ok("wechat")
    monkeypatch.setattr(W, "search_yuanbao_http", lambda kw: {
        "rows": [
            {"title": "旧增值税", "date": "2020-01-01", "timestamp": 1577836800,
             "account": "国家税务总局", "url": "https://mp.weixin.qq.com/s/1"},
            {"title": "新增值税", "date": datetime.date.today().isoformat(),
             "timestamp": time.time(), "account": "中国税务报", "url": "https://mp.weixin.qq.com/s/2"},
        ], "total": 2, "channel": "yuanbao"})
    monkeypatch.setattr(W, "expand_time_slices", lambda *a, **kw: ["增值税"])
    rows, src = FH._wechat("增值税", {"time_filter": "1w", "sort": "date"})
    assert src == "wechat" and [r["title"] for r in rows] == ["新增值税"]


def test_read_http_first_four_layers_and_quality_gate(monkeypatch, tmp_path):
    seen = []
    good = '<div id="js_content"><p>' + ("增值税政策要点。" * 100) + "</p></div>"
    class Resp:
        status_code = 200
        text = good
        def raise_for_status(self):
            return None
    def fake_get(url, **kw):
        seen.append(1)
        if len(seen) == 1:
            raise W.requests.RequestException("transient")
        return Resp()
    class Sess:
        def __init__(self): self.headers = {}
        def get(self, url, **kw):
            seen.append((self.headers.get("User-Agent"), self.headers.get("Referer"),
                         self.headers.get("Accept-Language")))
            if len(seen) == 1:
                raise W.requests.RequestException("transient")
            return Resp()
    monkeypatch.setattr(W.requests, "Session", Sess)
    out = W.read_article_http("https://mp.weixin.qq.com/s/1")
    assert len(seen) == 2 and out["quality_gate"] == ""
    assert "增值税政策要点" in out["body"]


def test_expand_queries_combines_terms_and_time_slices():
    qs = W.expand_queries("增值税法 实施条例", "1w", slices=3)
    assert len(qs) >= 3 and all("增值税法" in q or "实施条例" in q for q in qs)
    assert W.expand_queries("增值税", "", slices=3) == ["增值税"]


def test_login_wall_maps_needs_human_not_structure_changed():
    assert W.classify_page("https://so.qq.com/isearch", "", "请登录后继续查看内容") == "login_wall"
    assert "linkid&quot;:&quot;login_page" in W.LOGIN_ANCHORS
