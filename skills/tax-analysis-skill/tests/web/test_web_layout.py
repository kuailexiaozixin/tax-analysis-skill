#!/usr/bin/env python3
"""FastHTML 路由/HTMX 片段端到端（离线）契约：整页、搜索、筛选、详情、工具、引导、健康。"""
import json
import re
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from web import catalog as C  # noqa: E402
from web import service  # noqa: E402
from scripts.fetch.web_bridge import FetchResult # noqa: E402



def make_client():
    from web.app import create_app
    return TestClient(create_app())


HX = {"HX-Request": "true"}


def _write_out(out, data):
    Path(out).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def fake_search_fetch(calls):
    def fake(src, mode, *args, out=None, timeout=120, **kw):
        calls.update(src=src, mode=mode, args=args, out=out, timeout=timeout)
        if src == "flk":
            rows = [{
                "title": "中华人民共和国增值税法", "doc_no": "主席令第四十一号",
                "date": "2024-12-25", "status": "valid", "department": "全国人大常委会",
                "snippet": "为了健全有利于高质量发展的增值税制度。",
                "url": "https://flk.npc.gov.cn/detail2.html?id=abc",
            }]
        else:
            rows = [{
                "title": "关于增值税若干事项的公告", "doc_no": "公告2026年第1号",
                "date": "2026-01-05", "status": "现行有效",
                "department": "国家税务总局", "snippet": "增值税征管事项。",
                "url": "https://www.chinatax.gov.cn/a.html",
            }]
        _write_out(out, {
            "status": "ok", "ok": True, "source": src, "fetched_at": "2026-12-23T10:30:00+08:00",
            "rows": rows, "authority_tier": "T1",
        })
        return FetchResult(src, mode, 0, {"status": "ok"})
    return fake




def test_web_app_entry_lives_inside_web_directory():
    cfg = json.loads((ROOT / "web" / "launcher.json").read_text(encoding="utf-8"))
    assert cfg["entry"] == "main.py", "launcher.json 迁入 web/ 后入口应相对 web/ 指向 main.py"
    assert (ROOT / "web" / cfg["entry"]).is_file()
    assert not (ROOT / "main.py").exists(), "根目录不应残留 Web 应用入口 main.py"



def test_fast_app_writes_session_key_inside_web(tmp_path, monkeypatch):
    """FastHTML 默认在 cwd 写 .sesskey；须固定落在 web/，不污染技能根目录。"""
    monkeypatch.chdir(tmp_path)
    make_client()
    assert not (tmp_path / ".sesskey").exists()
    assert (ROOT / "web" / ".sesskey").is_file()



def test_all_web_app_files_live_inside_web_directory():
    """启动器、配置与运行产物统一收进 web/；根 README 仅限仓库级说明职责。"""
    web_files = (
        ".env.example", ".gitignore", ".sesskey", "launcher.json", "launcher.py",
        "pyproject.toml", "requirements.txt", "启动.bat", "README.md",
    )
    for name in web_files:
        if name == "README.md" and (ROOT / name).exists():
            text = (ROOT / name).read_text(encoding="utf-8", errors="replace")
            assert all(m in text for m in ("skills/", "安装", "目录")), \
                "根 README.md 只能是仓库级说明（技能入口/安装/目录对照）"
        else:
            assert not (ROOT / name).exists(), f"Web 应用文件不得留在根目录：{name}"
        assert (ROOT / "web" / name).is_file(), f"Web 应用文件应位于 web/：{name}"
    # 临时运行产物（pid / 诊断日志）不得散落在根目录，也不要求常驻
    for name in (".launcher-test.pid", ".verify-shell.pid", ".verify-web.pid", "启动诊断.log"):
        assert not (ROOT / name).exists(), f"临时运行产物不得留在根目录：{name}"


