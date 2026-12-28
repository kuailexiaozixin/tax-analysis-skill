#!/usr/bin/env python3
"""flk 官方文件下载：文件名净化与命令契约。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "search_source"))
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("flk_dl", ROOT / "search_source" / "flk" / "fetch.py")
F = importlib.util.module_from_spec(spec)
sys.modules["flk_dl"] = F
spec.loader.exec_module(F)


def test_download_filename_sanitization():
    """文件名净化非法字符、截断标题并附 bbbs 前缀与扩展名。"""
    name = F._download_filename("中华人民共和国增值税法（2026）/试行", "ff8081818e9d01a0", "docx")
    assert name.endswith("_ff808181.docx")
    assert "/" not in name and "（" not in name
    assert name.startswith("中华人民共和国增值税法")


def test_download_subcommand_exists():
    """download 子命令存在并支持 --format/--output。"""
    import subprocess
    p = subprocess.run([sys.executable, str(ROOT / "search_source" / "flk" / "fetch.py"),
                        "download", "--help"], capture_output=True, text=True)
    assert p.returncode == 0
    assert "--format" in p.stdout and "--output" in p.stdout

