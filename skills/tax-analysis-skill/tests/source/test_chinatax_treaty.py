#!/usr/bin/env python3
"""chinatax「税收条约」专栏工具纯解析契约（离线、不依赖 CDP）。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location(
    "ct_treaty", ROOT / "search_source" / "chinatax" / "treaty.py")
T = importlib.util.module_from_spec(spec)
sys.modules["ct_treaty"] = T
spec.loader.exec_module(T)


def _cell(text, links=None):
    return {"text": text, "links": links or []}


def test_table_classification():
    assert T._classify_table("我国签订的多边税收条约", "名称 Designation 签署日期 Signed on") == "multilateral"
    assert T._classify_table("我国签订的避免双重征税协定一览表", "序号 国家或地区 Jurisdiction 签署日期") == "dta"
    assert T._classify_table("内地与港澳签订的避免双重征税安排一览表", "地区 Region 签署日期") == "hksar_mcsar"
    assert T._classify_table("大陆与台湾签订的避免双重征税协议", "地区 Region") == "taiwan"
    assert T._classify_table("我国签署的税收情报交换协定一览表", "国家或地区 Jurisdiction") == "exchange"
    assert T._classify_table("国际运输收入税收处理情况一览表(空运)", "项目 国家（或地区） 依据") == "transport_air"
    assert T._classify_table("大陆与台湾签订的避免双重征税协议", "注：（1）截至2025年7月底") == "note"


def test_date_row_three_columns_and_stage():
    row = T._parse_date_row([
        _cell("16"), _cell("意大利 ITALY", [{"text": "意大利 ITALY",
                                        "href": "https://www.chinatax.gov.cn/chinatax/n810341/n810770/c4210610/content.html"}]),
        _cell("2019.3.23"), _cell("2025.2.19"), _cell("2026.1.1")], "dta", 1, "一览表", T.WWW)
    assert row["country"] == "意大利 ITALY"
    assert row["country_zh"] == "意大利" and row["country_en"] == "ITALY"
    assert (row["date_signed"], row["date_effective"], row["date_applicable"]) == (
        "2019-03-23", "2025-02-19", "2026-01-01")
    assert row["treaty_stage"] == "in_force" and row["status"] == "valid"
    assert row["authenticity"] == "official_listing"
    assert row["package_url"].endswith("c4210610/content.html")


def test_signed_only_not_marked_valid():
    row = T._parse_date_row([_cell("1"), _cell("台湾 Taiwan"), _cell("2015.8.25"),
                             _cell("（尚未生效）"), _cell("")], "taiwan", 1, "台湾协议", T.WWW)
    assert row["treaty_stage"] == "not_yet_effective"
    assert row["status"] == "not_yet_effective"
    row2 = T._parse_date_row([_cell("1"), _cell("甲国 A"), _cell("2020.1.1"),
                              _cell(""), _cell("")], "dta", 1, "一览表", T.WWW)
    assert row2["treaty_stage"] == "signed_only" and row2["status"] == "unknown"


def test_split_applicable_dates_preserved():
    raw = "中（China）：2014.1.1 英（UK）：所得税和财产收益税 2014.4.6; 公司税 2014.4.1"
    row = T._parse_date_row([_cell("4"), _cell("英国 U.K."), _cell("2011.6.27"),
                             _cell("2013.12.13"), _cell(raw)], "dta", 2, "一览表", T.WWW)
    assert row["date_applicable"] == "2014-01-01"
    assert row["date_applicable_partial"] is True
    assert "2014.4.6" in row["date_applicable_raw"]


def test_pdf_kind_authenticity():
    assert T._pdf_kind("公约（MLI）和中国—韩国税收协定的整合文本") == ("synthesised", "reference_only")
    assert T._pdf_kind("Synthesised text of the MLI and the China-Korea DTA") == ("synthesised", "reference_only")
    assert T._pdf_kind("关于对所得避免双重征税和防止偷漏税的协定第二议定书") == ("protocol", "authentic_instrument")
    assert T._pdf_kind("税收协定谅解备忘录") == ("mou", "authentic_instrument")


def test_date_chain_from_announcement_body():
    body = ("《中华人民共和国政府和意大利共和国政府对所得消除双重征税和防止逃避税的协定》"
            "（以下简称《协定》）于2019年3月23日在罗马正式签署。中意双方已完成《协定》生效所必需的各自国内法律程序。"
            "《协定》于2025年2月19日生效，适用于2026年1月1日或以后取得所得的源泉扣缴的税收。")
    chain = T._date_chain(body)
    assert chain["signed"] == "2019-03-23"
    assert chain["effective"] == "2025-02-19"
    assert chain["applicable"] == "2026-01-01"
    assert "domestic_procedures" not in chain  # 无明确日期不得臆造


def test_html_parser_leaf_tables_and_heading():
    html = ("<strong>我国签订的多边税收条约</strong><table><tr><td>"
            "<strong>我国签订的避免双重征税协定一览表</strong>"
            "<table><tr><td>序号 Serial No.</td><td>国家或地区 Jurisdiction</td>"
            "<td>签署日期 Signed on</td><td>生效日期 Effective from</td>"
            "<td>执行日期 Applicable since</td></tr>"
            "<tr><td>16</td><td><a href='/c4210610/content.html'>意大利 ITALY</a></td>"
            "<td>2019.3.23</td><td>2025.2.19</td><td>2026.1.1</td></tr></table></td></tr></table>")
    p = T._parse_html(html, T.WWW)
    leaf = [t for t in p["tables"] if not t["has_child"] and t["rows"]]
    assert len(leaf) == 1
    assert leaf[0]["heading"] == "我国签订的避免双重征税协定一览表"
    rows, _ = T._column_rows(p)
    assert len(rows) == 1 and rows[0]["date_effective"] == "2025-02-19"


def test_unsupported_action():
    from scripts.core._common import FetchError
    try:
        T.fetch_treaty("nonexistent")
    except FetchError as exc:
        assert exc.status == "unsupported"
    else:
        raise AssertionError("未知动作应抛 FetchError(unsupported)")
