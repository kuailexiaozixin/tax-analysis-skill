#!/usr/bin/env python3
"""Web 接入所需的业务层修正：参数顺序、超时、flk 计数参数与行来源补齐。"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.fetch import web_bridge
from scripts.fetch.web_bridge import FetchResult

spec = importlib.util.spec_from_file_location("web_business_aggregator", ROOT / "scripts" / "aggregate" / "aggregator.py")
W = importlib.util.module_from_spec(spec)
sys.modules["web_business_aggregator"] = W
spec.loader.exec_module(W)


def test_web_bridge_places_out_before_subcommand(monkeypatch):
    """--out 是各源顶层参数，必须写在子命令之前，子命令参数保持独立列表。"""
    seen = {}

    def fake_run(argv, cwd, timeout=None):
        seen["argv"], seen["cwd"], seen["timeout"] = argv, cwd, timeout
        return 0, '{"status":"ok"}', ""

    monkeypatch.setattr(web_bridge, "_run", fake_run)
    res = web_bridge.fetch("flk", "search", "增值税", "--size", "3", out="C:/tmp/out.json", timeout=7)
    argv = seen["argv"]
    assert argv[1:4] == ["--out", "C:/tmp/out.json", "search"]
    assert argv[4:] == ["增值税", "--size", "3"]
    assert seen["timeout"] == 7
    assert res.exit_code == 0


def test_web_bridge_timeout_is_reported(monkeypatch):
    """取数超时返回退出码 9 与 stderr 说明，不让 Web 请求无限挂起。"""
    def fake_subprocess_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="x", timeout=kwargs.get("timeout", 1))

    monkeypatch.setattr(web_bridge.subprocess, "run", fake_subprocess_run)
    rc, out, err = web_bridge._run(["x"], ROOT, timeout=5)
    assert rc == 9 and out == "" and "timeout" in err.lower()


def test_fetch_all_uses_flk_size_flag_and_stamps_rows(monkeypatch):
    """flk 的每页条数参数是 --size；取回的行必须补齐 source 与默认权威层。"""
    calls = []

    def fake_fetch(src, mode, *args, out=None, timeout=120, **kw):
        calls.append((src, mode, args, out))
        rows = [{
            "title": "中华人民共和国增值税法",
            "detailUrl": "https://flk.npc.gov.cn/detail2.html?id=abc",
            "publishDate": "2024-12-25",
            "authority": "全国人民代表大会常务委员会",
            "status": "有效",
        }]
        Path(out).write_text(json.dumps({"rows": rows}, ensure_ascii=False), encoding="utf-8")
        return FetchResult(src, mode, 0, {"status": "ok"})

    monkeypatch.setattr(W, "fetch", fake_fetch)
    monkeypatch.setattr(W.FH, "fetch_source_confirmed", lambda kw, src, f=None: ([], False))
    out = W.fetch_all("增值税", sources=["flk"])
    assert calls[0][0] == "flk" and calls[0][1] == "search"
    assert "--size" not in calls[0][2] and "-n" not in calls[0][2]
    assert out["rows"][0]["source"] == "flk"
    assert out["rows"][0]["authority_tier"] == "T1"
    assert out["source_summary"] == {"flk": 1}


def test_merge_keys_alias_flk_fields():
    """去重键识别 flk 行的 publishDate/detailUrl/authority 别名字段。"""
    a = {"source": "flk", "authority_tier": "T1", "title": "中华人民共和国增值税法",
         "authority": "全国人民代表大会常务委员会", "publishDate": "2024-12-25",
         "detailUrl": "https://flk.npc.gov.cn/detail2.html?id=1"}
    b = {"source": "chinatax", "authority_tier": "T1", "title": "中华人民共和国增值税法",
         "department": "全国人民代表大会常务委员会", "date": "2024-12-25",
         "url": "https://www.chinatax.gov.cn/a"}
    merged = W.merge_rows([a, b])
    assert len(merged) == 1
    assert merged[0]["provenance"]["sources"] == ["flk", "chinatax"]
