#!/usr/bin/env python3
"""广东省税务局独立备用源契约：固定广东、纯 HTTP search5、无省份筛选、无 jcms 族。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("local_tax", ROOT / "search_source" / "local_tax" / "fetch.py")
L = importlib.util.module_from_spec(spec)
sys.modules["local_tax"] = L
spec.loader.exec_module(L)


def test_local_tax_fixed_to_guangdong():
    """local_tax 是广东专属备用源：固定 guangdong、无省份参数、无 jcms 族 / province_host。"""
    assert L.PROVINCE == "guangdong"
    assert L.HOST == "https://guangdong.chinatax.gov.cn"
    assert not hasattr(L, "province_host")
    assert not hasattr(L, "family_for")
    assert not hasattr(L, "_search_jcms")
    assert not hasattr(L, "parse_jcms_rows")


def test_parse_search5_row():
    raw = {"title": "关于<span>企业</span>所得税政策的公告", "url": "https://guangdong.chinatax.gov.cn/gdsw/a.html",
           "cwrq": "2026-01-02", "xxgk_aging": "全文有效", "docNo": "国家税务总局公告2026年第1号"}
    row = L.parse_row(raw)
    assert row["title"] == "关于企业所得税政策的公告"
    assert row["source"] == "local_tax" and row["province"] == "guangdong"
    assert row["authority_tier"] == "T1" and row["date"] == "2026-01-02"


def test_search_guangdong_search5(monkeypatch):
    """search() 无 province 参数，固定走广东 search5（首页提 siteCode + 检索接口）。"""
    def fake_get(url, timeout=15):
        if "guangdong.chinatax.gov.cn" in url and "/search5" not in url:
            return "<html>bm29190001</html>"
        if "/search5/search/s" in url:
            assert "searchWord=" in url and "bm29190001" in url
            return ('{"searchResultAll": {"total": 1, "searchTotal": '
                    '[{"title": "广东省土地增值税清算管理办法", '
                    '"url": "https://guangdong.chinatax.gov.cn/a.html", "cwrq": "2026-01-02"}]}}')
        raise AssertionError(url)

    monkeypatch.setattr(L, "_get", fake_get)
    out = L.search("企业所得税")
    assert out["status"] == "ok" and out["province"] == "guangdong"
    assert out["rows"][0]["title"] == "广东省土地增值税清算管理办法"
    assert out["total"] == 1


def test_search5_missing_sitecode_unsupported(monkeypatch):
    """首页无 siteCode（未部署 search5 同族）→ 如实 unsupported，不伪造结果。"""
    import pytest as _pytest
    monkeypatch.setattr(L, "_get", lambda url, timeout=15: "<html>无 siteCode</html>")
    with _pytest.raises(L.FetchError) as ei:
        L.search("企业所得税")
    assert ei.value.status == "unsupported"


def test_web_service_single_source_local_tax(monkeypatch):
    """备用源单源入口：web 服务层 source=local_tax 可被表单接受并取数。"""
    import json as _json
    sys.path.insert(0, str(ROOT))
    from web import service as S
    from scripts.fetch.web_bridge import FetchResult
    calls = {}

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        calls.update(src=src, mode=mode, args=args)
        Path(out).write_text(_json.dumps({
            "status": "ok", "ok": True,
            "rows": [{"source": "local_tax", "title": "广东省土地增值税清算管理办法",
                      "url": "https://guangdong.chinatax.gov.cn/a.html", "date": "2026-01-02"}],
        }), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(S.web_bridge, "fetch", fake_fetch)
    out = S.search_from_form({"keyword": "土地增值税", "mode": "single", "source": "local_tax"})
    assert calls["src"] == "local_tax" and out["kind"] == "results"
    assert out["rows"][0]["title"] == "广东省土地增值税清算管理办法"


def test_aggregate_default_six_sources_excludes_local_tax(monkeypatch):
    """默认六源聚合不含 local_tax 备用源；备用源须显式指定才取数。"""
    import importlib.util
    spec2 = importlib.util.spec_from_file_location("agg", ROOT / "scripts" / "aggregate" / "aggregator.py")
    AGG = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(AGG)
    requested = []

    import json as _json
    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        requested.append(src)
        Path(out).write_text(_json.dumps({"status": "ok", "rows": []}), encoding="utf-8")
        return None

    monkeypatch.setattr(AGG, "fetch", fake_fetch)
    monkeypatch.setattr(AGG.FH, "fetch_source_confirmed", lambda kw, src, f=None: ([], False))
    AGG.fetch_all("企业所得税")
    assert "local_tax" not in requested, requested
    assert len(requested) == 6, requested
    # 显式指定备用源才取数
    requested.clear()
    AGG.fetch_all("企业所得税", sources=["local_tax"])
    assert requested == ["local_tax"], requested
