"""flk 官方 docx 正文解析（纯标准库：ZIP + XML，不装依赖）。"""
from __future__ import annotations

import zipfile
from io import BytesIO
from xml.etree import ElementTree as ET

_NS_W = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def parse_docx(data: bytes) -> list[str]:
    """解 docx 段落文本；损坏或非 docx 字节返回空列表。"""
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            tree = ET.parse(z.open("word/document.xml"))
        out = []
        for p in tree.findall(".//w:p", _NS_W):
            t = "".join(x.text or "" for x in p.findall(".//w:t", _NS_W)).strip()
            if t:
                out.append(t)
        return out
    except (zipfile.BadZipFile, ET.ParseError, OSError, ValueError, KeyError):
        return []
