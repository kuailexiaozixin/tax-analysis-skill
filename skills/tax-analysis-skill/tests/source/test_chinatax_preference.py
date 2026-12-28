#!/usr/bin/env python3
"""减免税政策代码目录实时取数契约。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("ct_pref", ROOT / "search_source" / "chinatax" / "preference.py")
P = importlib.util.module_from_spec(spec)
sys.modules["ct_pref"] = P
spec.loader.exec_module(P)


def test_doc_no_extraction():
    assert P._RE_DOC.search("财政部 税务总局公告2023年第1号关于增值税").group(1) == "财政部 税务总局公告2023年第1号"
    assert P._RE_DOC.search("财税〔2016〕36号").group(1) == "财税〔2016〕36号"
    assert P._RE_DOC.search("国家税务总局令第58号").group(1) == "国家税务总局令第58号"


def test_parse_xlsx_synthesized():
    """合成最小 xlsx：双栏有效/失效，抽取代码、文号、状态与合并列填充。"""
    import io, zipfile
    from xml.etree import ElementTree as ET
    NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    def sheet(header, rows):
        root = ET.Element(f"{{{NS}}}worksheet")
        sd = ET.SubElement(root, f"{{{NS}}}sheetData")
        for ri, row in enumerate([header]+rows, 1):
            r = ET.SubElement(sd, f"{{{NS}}}row", r=str(ri))
            for ci, val in enumerate(row, 1):
                c = ET.SubElement(r, f"{{{NS}}}c", r=f"{chr(64+ci)}{ri}")
                ET.SubElement(c, f"{{{NS}}}v").text = str(val)
        return ET.tostring(root, encoding="utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{NS}"/>')
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{NS}"><sheets>'
                     f'<sheet name="有效"/><sheet name="失效"/></sheets></workbook>')
        z.writestr("xl/worksheets/sheet1.xml", sheet(
            ["收入种类","减免政策大类","减免性质代码","政策名称","减免项目名称","优惠条款"],
            [["增值税","小规模纳税人减免","01010503","财政部 税务总局公告2023年第1号","小规模减免","免征"]]))
        z.writestr("xl/worksheets/sheet2.xml", sheet(
            ["收入种类","减免政策大类","减免性质代码","政策名称","减免项目名称","优惠条款","有效期起","有效期止"],
            [["增值税","旧优惠","01019999","财税〔2016〕36号","旧项目","废止","2016-01-01","2023-12-31"]]))
    out = P.parse_xlsx(buf.getvalue())
    assert len(out) == 2
    a = next(r for r in out if r["代码"] == "01010503")
    assert a["status"] == "有效" and a["文号"] == "财政部 税务总局公告2023年第1号" and a["优惠条款"] == "免征"
    b = next(r for r in out if r["代码"] == "01019999")
    assert b["status"] == "失效" and b["文号"] == "财税〔2016〕36号"
