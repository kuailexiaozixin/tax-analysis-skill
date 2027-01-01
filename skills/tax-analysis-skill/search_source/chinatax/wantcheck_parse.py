#!/usr/bin/env python3
"""「我要查」纯解析层：HTML/JSON/PDF → 统一行字典，零网络、零磁盘。"""
from __future__ import annotations

import io
import re
import urllib.parse

import wantcheck_spec as S

_RE_LI = re.compile(r"<li\b[^>]*>\s*<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.S | re.I)
_RE_A = re.compile(r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.S | re.I)
_RE_PROVINCE_BLOCK = re.compile(r"<ul\s+class=[\"']nsrmdgbl_box_list[\"'][^>]*>(.*?)</ul>", re.S | re.I)
_RE_SECTION = re.compile(r"^[一二三四五六七八九十]+、")
_RE_TABLE = re.compile(r"^表\s*(\d+)\s*(.+)$")
_RE_CN_NUM = re.compile(r"^\d{1,3}$")


def _clean(html: str) -> str:
    return re.sub(r"<!--.*?-->", "", html, flags=re.S)


def parse_index(html: str) -> list[dict]:
    """从「我要查」栏目页 HTML 解析八项服务的官方名称与直链（离线纯函数）。"""
    clean = _clean(html)
    found: dict[str, dict] = {}
    norm = lambda s: re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", s))
    for m in _RE_LI.finditer(clean):
        name = norm(m.group(2))
        if not name:
            continue
        href = urllib.parse.urljoin(S.INDEX, m.group(1).replace("//n810346", "/n810346"))
        href = re.sub(r"(?<!:)//", "/", href)
        if href.startswith("http://hd.chinatax.gov.cn"):
            href = "https://" + href[len("http://"):]
        key = next((s["key"] for s in S.SERVICES if s["name"] == name), "")
        if key:
            found[key] = {"url": href, "matched": True}
    return [dict(s, uid=f"chinatax:wantcheck:{s['key']}", source=S.SOURCE,
                 authority_tier=S.TIER, title=s["name"],
                 official_url=found.get(s["key"], {}).get("url", ""),
                 matched=bool(found.get(s["key"]))) for s in S.SERVICES]


def parse_province_portals(html: str, base_url: str, *, kind: str = "portal") -> list[dict]:
    """解析总局公布栏中的省级查询入口（去除 HTML 注释内的下线链接）。"""
    m = _RE_PROVINCE_BLOCK.search(_clean(html))
    out = []
    for a in _RE_A.finditer(m.group(1) if m else ""):
        href, region = a.group(1).strip(), re.sub(r"<[^>]+>", "", a.group(2)).strip()
        if href and region:
            out.append({
                "uid": f"chinatax:wantcheck:{kind}:{region}",
                "source": S.SOURCE, "source_type": kind, "authority_tier": S.TIER,
                "region": region, "title": region, "url": urllib.parse.urljoin(base_url, href),
                "note": "省级税务局独立查询系统，总局公布栏提供入口；本适配层不代登录",
            })
    return out


def parse_tax_agent_rows(payload: dict, base: str = S.TAX_AGENT_MAIN) -> list[dict]:
    """解析 12366 公告栏 getBulletinBoardPage 返回的 JSON 行。"""
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or data.get("flag") is False:
        return []
    out = []
    for item in data.get("pageSet") or []:
        code = str(item.get("CODE") or "")
        title = str(item.get("TITLE") or "").strip()
        out.append({
            "uid": f"chinatax:wantcheck:tax_agent:{code or item.get('ID', '')}",
            "source": S.SOURCE, "source_type": "tax_agent", "authority_tier": S.TIER,
            "title": title, "机构名称": title,
            "法定代表人": str(item.get("UNITNAME") or "").strip(),
            "机构地址": str(item.get("CONTENT") or "").strip(),
            "机构编码": code, "机构类别代码": str(item.get("TYPE") or ""),
            "信用等级": str(item.get("SSLXMC") or ""),
            "地区代码": str(item.get("SSJG") or ""),
            "发布日期": str(item.get("FBSJ") or "")[:10],
            "url": (urllib.parse.urljoin(base, S.TAX_AGENT_DETAIL + code) if code else base),
        })
    return out


def parse_refund_rows(payload: dict) -> list[dict]:
    """解析出口退税率 /service/findChukou.do 的 JSON 行。"""
    out = []
    for v in payload.get("content") or []:
        rate = v.get("rateCollection")
        code = str(v.get("code") or "").strip()
        name = str(v.get("name") or "").strip()
        out.append({
            "uid": f"chinatax:wantcheck:export_refund:{code}",
            "source": S.SOURCE, "source_type": "export_refund", "authority_tier": S.TIER,
            "title": name, "商品名称": name, "商品编码": code,
            "计量单位": str(v.get("unit") or ""),
            "征税税率": "免税" if rate is None else str(rate),
            "增值税退税率": str(v.get("vatRebateRate", "")).replace(".0", ""),
            "特殊商品标识": str(v.get("specialtyGoods") or ""),
            "url": S.EXPORT_PAGE,
        })
    return out


def _pdf_runs(data: bytes) -> list[list[tuple[float, list[tuple[float, str]]]]]:
    """按页抽取带坐标的文本 run 并按 y 聚成视觉行（pypdf，零磁盘）。"""
    import pypdf
    pages = []
    for page in pypdf.PdfReader(io.BytesIO(data)).pages:
        lines: dict[float, list[tuple[float, str]]] = {}
        def visit(text, cm, tm, fd, fs):
            if text and text.strip():
                y = round(tm[5] / 2.5) * 2.5
                lines.setdefault(y, []).append((round(tm[4], 1), text.strip()))
        page.extract_text(visitor_text=visit)
        pages.append([(y, sorted(cs)) for y, cs in sorted(lines.items())])
    return pages


def parse_cit_pdf(data: bytes) -> list[dict]:
    """按表头列坐标解析《企业所得税申报事项目录》PDF 的全部事项行。"""
    rows: list[dict] = []
    state = {"section": "", "table_no": "", "table_title": "", "cols": {}, "seq": 1}

    def is_header(cs):
        joined = "".join(t for _, t in cs)
        return all(k in joined for k in ("序号", "事项名称", "预缴", "汇缴"))

    def update_meta(cs):
        joined = "".join(t for _, t in cs)
        if _RE_SECTION.match(joined) and cs[0][0] < 140:
            state.update(section=joined, cols={}, seq=1)
            return True
        m = _RE_TABLE.match(joined)
        if m:
            state.update(table_no=m.group(1), table_title=m.group(2).strip(), cols={}, seq=1)
            return True
        return False

    for lines in _pdf_runs(data):
        header_ys = {y for y, cs in lines if is_header(cs)}
        flat = [(y, x, t) for y, cs in lines if y not in header_ys for x, t in cs]
        seq_ys = [y for y, cs in lines if y not in header_ys and len(cs) >= 2
                  and _RE_CN_NUM.match(cs[0][1])]
        for y, cs in lines:
            if is_header(cs):
                state["cols"] = {t: x for x, t in cs
                                 if t in ("序号", "事项名称", "预缴", "汇缴", "备注", "类别")}
                state["seq"] = 1
                continue
            if update_meta(cs) or not state["cols"] or len(cs) < 2 or y in header_ys:
                continue
            cols = state["cols"]
            seq_x, pre_x, ann_x = cols["序号"], cols["预缴"], cols["汇缴"]
            note_x = cols.get("备注", ann_x + 40)
            cat_x = cols.get("类别")
            name_left = (cat_x + 15) if cat_x else (seq_x + 18)
            expected_seq = state["seq"]
            if not (_RE_CN_NUM.match(cs[0][1]) and cs[0][0] <= seq_x + 45
                    and int(cs[0][1]) == expected_seq):
                continue
            def in_band(yy):
                return abs(yy - y) <= 18 and min(seq_ys, key=lambda sy: abs(sy - yy)) == y
            band = [(yy, xx, tt) for yy, xx, tt in flat
                    if in_band(yy) and name_left <= xx < pre_x - 10]
            name = re.sub(r"\s+", "", "".join(tt for _, _, tt in sorted(band)))
            remark = re.sub(r"\s+", "", "".join(tt for yy, xx, tt in flat
                                                  if in_band(yy) and xx >= note_x - 25 and tt != "√"))
            checks = [(xx, tt) for yy, xx, tt in flat if in_band(yy) and tt.startswith("√")]
            rows.append({
                "uid": f"chinatax:wantcheck:cit_filing:{state['table_no']}:{expected_seq}",
                "source": S.SOURCE, "source_type": "cit_filing", "authority_tier": S.TIER,
                "title": name, "章节": state["section"], "表号": state["table_no"],
                "表名称": state["table_title"], "序号": expected_seq, "事项名称": name,
                "预缴": any(abs(xx - pre_x) <= 20 for xx, _ in checks),
                "汇缴": any(abs(xx - ann_x) <= 20 for xx, _ in checks),
                "备注": remark, "url": S.CIT_PDF,
            })
            state["seq"] = expected_seq + 1
    return rows
