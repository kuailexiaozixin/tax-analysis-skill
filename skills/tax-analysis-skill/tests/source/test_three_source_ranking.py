#!/usr/bin/env python3
"""三源（ctaxnews / shui5 / wechat）统一排序契约测试。

验证：页内 JS 不做 -n 截断 → Python 侧 rank_rows 先排序再截断 →
exactHits/candidates/truncation_loss/sort 契约一致；wechat 时间筛与推词兜底基于全页卡片。
"""
import importlib.util
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ctaxnews = _load("ctaxnews_fetch", "search_source/ctaxnews/fetch.py")
shui5 = _load("shui5_fetch", "search_source/shui5/fetch.py")
shui5_tpl = _load("shui5_js_templates", "search_source/shui5/js_templates.py")
wechat = _load("wechat_fetch", "search_source/wechat/fetch.py")


def _ctaxnews_payload():
    """模拟「增值税」实测形态：17 条上游返回，标题不命中与重复稿混在前排。"""
    titles = [
        ("增值税一般纳税人登记办法", "2026-12-12"),
        ("物流企业：享受优惠，莫忽视这3个税务风险点", "2026-12-23"),
        ("增值税留抵退税政策解读", "2026-12-20"),
        ("土地增值税清算管理规程", "2026-12-21"),
        ("增值税留抵退税政策解读", "2026-12-20"),
        ("增值税问答（一）", "2026-12-18"),
        ("物流企业：享受优惠，莫忽视这3个税务风险点", "2026-12-23"),
    ]
    arts = [{"articleid": str(i + 1), "title": t, "date": d,
             "url": f"https://www.ctaxnews.com.cn/2026-12/20/content_{i+1}.html",
             "enpcontent": "摘要", "nodesearchname": "政策", "sourcename": "中国税务报"}
            for i, (t, d) in enumerate(titles)]
    rows = [{"uid": "ctaxnews:" + str(i + 1), "title": t, "date": d,
             "url": a["url"], "snippet": "摘要", "column": "政策", "source_name": "中国税务报"}
            for i, (t, d) in enumerate(titles) for a in [arts[i]]]
    return {"mode": "search", "keyword": "增值税", "status": "ok",
            "foundNum": 17, "rows": rows, "article": arts,
            "warnings": [], "errors": []}


def _shui5_payload():
    items = [
        {"title": "河南省税务局12366热线2026年11月热点问题", "date": "2026-12-23", "url": "https://www.shui5.cn/article/a/1.html"},
        {"title": "增值税政策解读", "date": "2026-12-20", "url": "https://www.shui5.cn/article/a/2.html"},
        {"title": "土地增值税清算有关事项", "date": "2026-12-22", "url": "https://www.shui5.cn/article/a/3.html"},
        {"title": "增值税问答", "date": "2026-12-25", "url": "https://www.shui5.cn/article/a/4.html"},
    ]
    rows = [{"uid": "shui5:" + str(i + 1), "title": it["title"], "date": it["date"],
             "url": it["url"], "snippet": "", "column": "政策"} for i, it in enumerate(items)]
    return {"mode": "search", "keyword": "增值税", "status": "ok", "total": 27315,
            "rows": rows, "warnings": [], "errors": []}


def _days_ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


def _wechat_payload():
    return {"mode": "search", "keyword": "增值税", "channel": "yuanbao", "status": "ok",
            "total": 4, "rows": [
                {"title": "物流企业税务风险点", "date": _days_ago(3), "account": "国家税务总局", "summary": "税务风险", "url": "https://mp.weixin.qq.com/s/1"},
                {"title": "增值税政策解读", "date": _days_ago(12), "account": "国家税务总局", "summary": "增值税", "url": "https://mp.weixin.qq.com/s/2"},
                {"title": "增值税问答", "date": _days_ago(2), "account": "某实务号", "summary": "增值税", "url": "https://mp.weixin.qq.com/s/3"},
                {"title": "土地增值税清算", "date": _days_ago(1), "account": "第一财经", "summary": "土地增值税", "url": "https://mp.weixin.qq.com/s/4"},
            ]}


def test_js_templates_have_no_early_slice():
    assert "slice(0, cfg.n)" not in ctaxnews._INP_SEARCH
    assert "slice(0, cfg.n)" not in ctaxnews._INP_DOC
    assert "slice(0, cfg.n)" not in shui5_tpl._INP_SEARCH
    assert "slice(0, cfg.n)" not in wechat._YB_JS
    # 推词兜底须基于全页 rows，而非截断后的 out.rows
    assert "out.rows.some" not in wechat._YB_JS


def test_ctaxnews_search_rank_before_truncate(monkeypatch, tmp_path, capsys):
    captured = {}

    def fake_fetch(fn_js, cfg, *a, **kw):
        captured["cfg"] = cfg
        return json.loads(json.dumps(_ctaxnews_payload()))

    monkeypatch.setattr(ctaxnews, "_fetch", fake_fetch)
    out = tmp_path / "ctaxnews.json"
    monkeypatch.setattr(sys, "argv", ["fetch.py", "search", "增值税", "-n", "3",
                                      "--sort", "relevance", "--out", str(out)])
    with pytest.raises(SystemExit) as exc:
        ctaxnews.main()
    assert exc.value.code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert captured["cfg"]["sort"] == "relevance"
    assert data["candidates"] == 5  # 去重后（两条重复标题+重复风险点各合并一条）
    assert data["exactHits"] == 4
    assert data["returned"] == 3
    assert data["truncation_loss"] == {"dropped": 2, "dropped_title_hits": 1}
    assert "物流企业" not in " | ".join(r["title"] for r in data["rows"])
    assert data["rows"][0]["title"] == "增值税问答（一）"


def test_ctaxnews_doc_sort(monkeypatch, tmp_path):
    captured = {}

    def fake_fetch(fn_js, cfg, *a, **kw):
        captured["cfg"] = cfg
        return {"mode": "doc", "doc_number": "增值税", "status": "ok",
                "rows": [{"title": "无关", "date": "2026-12-26", "snippet": ""},
                         {"title": "增值税公告", "date": "2026-12-10", "snippet": ""}]}

    monkeypatch.setattr(ctaxnews, "_fetch", fake_fetch)
    out = tmp_path / "doc.json"
    monkeypatch.setattr(sys, "argv", ["fetch.py", "doc", "增值税", "-n", "1",
                                      "--sort", "relevance", "--out", str(out)])
    with pytest.raises(SystemExit) as exc:
        ctaxnews.main()
    assert exc.value.code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert captured["cfg"]["sort"] == "relevance"
    assert data["rows"][0]["title"] == "增值税公告"
    assert data["truncation_loss"] == {"dropped": 1, "dropped_title_hits": 0}


def test_shui5_search_rank_before_truncate(monkeypatch, tmp_path):
    captured = {}

    def fake_fetch(fn_js, cfg, *a, **kw):
        captured["cfg"] = cfg
        return json.loads(json.dumps(_shui5_payload()))

    monkeypatch.setattr(shui5, "_fetch", fake_fetch)
    out = tmp_path / "shui5.json"
    monkeypatch.setattr(sys, "argv", ["fetch.py", "search", "增值税", "-n", "2",
                                      "--sort", "relevance", "--out", str(out)])
    with pytest.raises(SystemExit) as exc:
        shui5.main()
    assert exc.value.code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert captured["cfg"]["sort"] == "relevance"
    assert [r["title"] for r in data["rows"]] == ["增值税问答", "增值税政策解读"]
    assert data["candidates"] == 4
    assert data["exactHits"] == 3
    assert data["truncation_loss"] == {"dropped": 2, "dropped_title_hits": 1}


def test_ctaxnews_date_passthrough_keeps_upstream_order(monkeypatch, tmp_path):
    """--sort date 透传官方 sort=date：页内 fetch 追加 &sort=date，本地仅去重截断、保留官方顺序。"""
    # 页内 JS 按官方排序参数拼接 URL
    assert "cfg.sort === 'date' ? '&sort=date' : ''" in ctaxnews._INP_SEARCH
    captured = {}

    def fake_fetch(fn_js, cfg, *a, **kw):
        captured["cfg"] = cfg
        payload = _ctaxnews_payload()
        # 官方 sort=date 返回发布日期降序：颠倒 payload 模拟官方顺序
        payload["rows"].reverse()
        return json.loads(json.dumps(payload))

    monkeypatch.setattr(ctaxnews, "_fetch", fake_fetch)
    out = tmp_path / "ctaxnews_date.json"
    monkeypatch.setattr(sys, "argv", ["fetch.py", "search", "增值税", "-n", "2",
                                      "--sort", "date", "--out", str(out)])
    with pytest.raises(SystemExit) as exc:
        ctaxnews.main()
    assert exc.value.code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert captured["cfg"]["sort"] == "date"
    assert data["sort"] == "date"
    # ordered=True：不本地重排，保留官方（颠倒）顺序仅去重后截前 2 条
    assert [r["title"] for r in data["rows"]] == [
        "物流企业：享受优惠，莫忽视这3个税务风险点", "增值税问答（一）"]
    assert data["candidates"] == 5  # 去重后 5 条（两条重复标题各合并）


def test_wechat_rank_time_filter_and_exact_hits(monkeypatch, tmp_path):
    captured = {}

    def fake_yb(kw, n=0, cooldown=True):
        captured["n"] = n
        return json.loads(json.dumps(_wechat_payload()))

    monkeypatch.setattr(wechat, "_search_yuanbao_http", lambda kw: {"rows": [], "channel": "yuanbao"})
    monkeypatch.setattr(wechat, "_search_yuanbao", fake_yb)
    out = tmp_path / "wechat.json"
    monkeypatch.setattr(sys, "argv", ["fetch.py", "search", "增值税", "-n", "2",
                                      "--channel", "yuanbao", "--sort", "relevance",
                                      "--out", str(out)])
    with pytest.raises(SystemExit) as exc:
        wechat.main()
    assert exc.value.code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert captured["n"] == 0  # 元宝页内 JS 不再先截断
    assert data["exactHits"] == 3
    assert data["candidates"] == 4
    assert data["returned"] == 2
    assert data["truncation_loss"] == {"dropped": 2, "dropped_title_hits": 1}
    assert [r["title"] for r in data["rows"]] == ["增值税问答", "增值税政策解读"]
    assert all("account_tier" in r for r in data["rows"])
    assert "total_caveat" in data


def test_wechat_time_filter_uses_full_page(monkeypatch):
    captured = {}

    def fake_yb(kw, n=0, cooldown=True):
        captured["n"] = n
        return json.loads(json.dumps(_wechat_payload()))

    monkeypatch.setattr(wechat, "_search_yuanbao_http", lambda kw: {"rows": [], "channel": "yuanbao"})
    monkeypatch.setattr(wechat, "_search_yuanbao", fake_yb)
    data = wechat._search("增值税", 2, "yuanbao", "1w")
    assert captured["n"] == 0
    # 全页 4 张：12-24/25/26 三张在 1w 内，12-20 被时间筛滤掉；
    # 之后按相关性排序，标题命中排前，截断损失基于时间筛后集合统计
    assert data["time_filter"] == "1w"
    assert data["candidates"] == 3
    assert data["exactHits"] == 2
    assert data["returned"] == 2
    assert data["truncation_loss"] == {"dropped": 1, "dropped_title_hits": 0}


def test_wechat_yuanbao_http_parse_matches_cdp_contract():
    """纯 HTTP 元宝解析与页内 _YB_JS 同口径：剥高亮符、白名单 jumpUrl、短接判读。"""
    payload = {
        "timings": {"search": 900},
        "cards": [
            {"data": {"vm": {"title": "中华人民共和国\ue40a增值税\ue40b法解读",
                             "summary": "要点", "authorName": "中国税务报",
                             "publishTime": "2026-12-20",
                             "jumpUrl": "https://mp.weixin.qq.com/s?src=11"},
                      "item": {"jsonData": {"pub_time": 1766188800}}}},
            {"data": {"vm": {"title": "外链应被丢弃", "jumpUrl": "https://example.com/x"}}},
        ],
    }
    from search_source.wechat import fetch as wechat
    d = wechat._parse_yuanbao_json(payload, "增值税")
    assert len(d["rows"]) == 1
    r = d["rows"][0]
    assert r["title"] == "中华人民共和国增值税法解读"
    assert r["account"] == "中国税务报" and r["url"].startswith("https://mp.weixin.qq.com/")
    assert d["badLink"] == 1 and not d.get("shortCircuit")
    sc = wechat._parse_yuanbao_json({"timings": {"search": 20}, "cards": []}, "增值税")
    assert sc["shortCircuit"] is True
