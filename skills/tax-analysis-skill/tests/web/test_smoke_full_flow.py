#!/usr/bin/env python3
"""全链路离线冒烟：一条用例按真实用户路径走通首页→检索→流式→重试→原文→解读→引导。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fakes import make_client, HX  # noqa: E402
from scripts.fetch import fast_http as FH  # noqa: E402
from web import app as APP, catalog as C  # noqa: E402
from web.core import service as S  # noqa: E402


def _row(source, title, url):
    return {"source": source, "authority_tier": "T1", "title": title,
            "date": "2026-01-05", "status": "implicit_valid", "url": url}


def test_full_user_journey_offline_smoke(monkeypatch):
    c = make_client()

    # 1) 首页：应用标记、官网工具外链（全部 target=_blank）、引导与检索表单
    home = c.get("/")
    assert home.status_code == 200 and 'data-page="home"' in home.text
    assert home.text.count("data-tool-link=") == len(C.TOOL_LINKS) >= 8
    assert 'target="_blank"' in home.text and 'hx-post="/search"' in home.text
    assert 'id="guide-panel"' in home.text

    # 2) 聚合检索首屏：法律源快通道返回真实形状结果 + 流式占位
    chi = _row("chinatax", "关于增值税若干事项的公告", "https://fgk.chinatax.gov.cn/a.html")
    flk = _row("flk", "中华人民共和国增值税法", "https://flk.npc.gov.cn/detail2.html?id=abc")
    monkeypatch.setattr(FH, "fetch_law_status", lambda keyword, filters=None: (
        {"chinatax": [chi], "flk": [flk]}, []))
    monkeypatch.setattr(S, "fast_background_from_form", lambda form, source="mof": None)
    monkeypatch.setattr(S, "fast_source_from_form", lambda form, source, timeout=15: None)
    r = c.post("/search", data={"keyword": "增值税", "mode": "aggregate"}, headers=HX)
    assert r.status_code == 200 and "<html" not in r.text.lower()
    assert "检索结果" in r.text and "result-card" in r.text
    assert "中华人民共和国增值税法" in r.text
    assert "/search/practice?" in r.text and 'data-original="/original?' in r.text
    APP._JOBS.clear()

    # 3) 流式增量：财政部结果以 beforeend 追加并衔接 shui5
    req = {"mode": "aggregate", "keyword": "测试", "source": "", "filters": {}}
    law = S._outcome(req, kind="results", ok=True, status="ok", rows=[flk],
                     total=1, ok_sources=["flk"], source_summary={"flk": 1})
    mof = S._outcome(req, kind="results", ok=True, status="ok",
                     rows=[_row("mof", "财政部公告", "https://szs.mof.gov.cn/t20260105_1.htm")],
                     total=1, ok_sources=["mof"], source_summary={"mof": 1})
    job = APP._new_job(law, {"keyword": "测试", "mode": "aggregate"})
    APP._set_source_outcome(job, "mof", mof)
    delta = c.get("/search/practice", params={"job": job, "keyword": "测试"})
    assert delta.status_code == 200 and "财政部公告" in delta.text
    assert 'hx-swap-oob="beforeend:#results-list"' in delta.text
    assert "source=shui5" in delta.text

    # 4) 失败源可重试：wechat 空 → 出现重试按钮 → 重试成功追加卡片
    APP._set_source_outcome(job, "wechat", None)
    fail = c.get("/search/source", params={"job": job, "source": "wechat"})
    assert "重试该源" in fail.text and 'data-retry-source="wechat"' in fail.text
    recovered = S._outcome(req, kind="results", ok=True, status="ok",
                           rows=[_row("wechat", "公众号解读", "https://mp.weixin.qq.com/s/x")],
                           total=1, ok_sources=["wechat"], source_summary={"wechat": 1})
    monkeypatch.setattr(S, "fast_source_from_form",
                        lambda form, source, timeout=15: recovered)
    retried = c.post("/retry-source", data={"job": job, "source": "wechat"})
    assert retried.status_code == 200 and "公众号解读" in retried.text
    APP._JOBS.clear()

    # 5) 原文窗口：正文可读 + 官方解读异步标签挂载
    monkeypatch.setattr(FH, "fetch_read", lambda src, url: "第一条 在中华人民共和国境内销售货物或者加工、修理修配劳务，以及进口货物的单位和个人，为增值税的纳税人。")
    page = c.get("/original", params={"source": "flk", "title": "中华人民共和国增值税法",
                                      "url": "https://flk.npc.gov.cn/detail2.html?id=abc"})
    assert page.status_code == 200
    assert "中华人民共和国增值税法" in page.text and "第一条" in page.text
    assert "/original/interpretations?" in page.text

    # 6) 官方解读标签：只呈现官方渠道条目
    from scripts import official_interpretations as OI
    monkeypatch.setattr(OI, "fetch_official_interpretations", lambda title, keyword="": [
        {"title": "关于《中华人民共和国增值税法》的解读", "source": "国家税务总局",
         "url": "https://fgk.chinatax.gov.cn/b.html", "date": "2026-01-02"}])
    tab = c.get("/original/interpretations", params={"title": "中华人民共和国增值税法"})
    assert tab.status_code == 200 and "官方解读" in tab.text
    assert "关于《中华人民共和国增值税法》的解读" in tab.text
    assert 'https://fgk.chinatax.gov.cn/b.html' in tab.text

    # 7) 引导式提问：步骤推进并生成真实检索
    s1 = c.get("/guide", params={"step": "1"}, headers=HX)
    assert s1.status_code == 200 and "下一步" in s1.text
    s3 = c.get("/guide", params={"step": "3", "nature": "norm_text", "keyword": "增值税"}, headers=HX)
    assert s3.status_code == 200 and 'hx-post="/guide/apply"' in s3.text

    # 8) 已移除的假工具与健康诊断路由保持 404
    for path in ("/health", "/health-panel"):
        assert c.get(path).status_code == 404
    assert c.post("/tool/q12366", data={}).status_code == 404
