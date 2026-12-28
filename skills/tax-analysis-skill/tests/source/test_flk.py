#!/usr/bin/env python3
"""法规标识提取与 web 桥接结果契约测试。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "search_source"))
sys.path.insert(0, str(ROOT))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


flk = _load("flk_fetch", ROOT / "search_source" / "flk" / "fetch.py")
WB = _load("web_bridge_mod", ROOT / "scripts" / "fetch" / "web_bridge.py")


def test_extract_bbbs_from_url():
    url = "https://flk.npc.gov.cn/detail.html?id=ff8081818e9d"
    assert flk._extract_bbbs(url) == "ff8081818e9d"


def test_extract_bbbs_bare():
    bare = "ff8081818e9d01a0"
    assert flk._extract_bbbs(bare) == bare


def test_fetch_result_status_fallback():
    r = WB.FetchResult(source="s", mode="search", exit_code=0, data={})
    assert r.status == "ok"
    assert r.ok is True
    r2 = WB.FetchResult(source="s", mode="search", exit_code=10, data={})
    assert r2.status == "error"
    assert r2.ok is False


def test_fetch_result_rows_non_list():
    r = WB.FetchResult(source="s", mode="search", exit_code=0, data={"rows": 8})
    assert r.rows == []
    r2 = WB.FetchResult(source="s", mode="search", exit_code=0,
                        data={"rows": [{"title": "a"}]})
    assert len(r2.rows) == 1
