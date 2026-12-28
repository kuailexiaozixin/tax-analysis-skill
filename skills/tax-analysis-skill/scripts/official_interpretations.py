#!/usr/bin/env python3
"""官方解读定向检索：按法规标题查总局政策解读栏与财政部解读，仅真实官方渠道。"""
from __future__ import annotations

import concurrent.futures
import html
import re
import urllib.parse

import requests

_OFFICIAL_HOSTS = ("chinatax.gov.cn", "mof.gov.cn", "gov.cn")
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
_TAG = re.compile(r"<[^>]+>")
_MOF_LINK = re.compile(r'<a[^>]+href=["\']([^"\']+/t\d{8}_\d+\.htm)["\'][^>]*>(.*?)</a>', re.S | re.I)
_MOF_JD = re.compile(r"zhengwjiedu|zhengcejiedu|/jd/", re.I)
_PREFIX = re.compile(r"^(中华人民共和国|国家税务总局关于|财政部\s*税务总局关于|国务院关于)")
_SUFFIX = re.compile(r"(的公告|的通知|的决定|的暂行条例|的实施条例)$")
_TIMEOUT = 1.5


def core_title(title: str) -> str:
    """从法规标题提取官方解读检索核心词，去除公布令与公文套语。"""
    s = str(title or "").strip().strip("《》")
    s = _PREFIX.sub("", s)
    s = _SUFFIX.sub("", s)
    return s.strip() or str(title or "").strip()


def _official_url(url: str) -> bool:
    host = urllib.parse.urlparse(str(url or "")).netloc.lower()
    return any(host == h or host.endswith("." + h) for h in _OFFICIAL_HOSTS)


def _chinatax(kw: str) -> list[dict]:
    r = requests.get(
        "https://www.chinatax.gov.cn/search5/search/s",
        params={"siteCode": "bm29000002", "searchWord": kw, "pageNum": "0",
                "pageSize": "10", "label": "", "column": "政策解读", "orderBy": "5"},
        headers=_HEADERS, timeout=_TIMEOUT,
    )
    rows = (r.json().get("searchResultAll") or {}).get("searchTotal") or []
    out = []
    for x in rows:
        url = str(x.get("url") or x.get("address") or "")
        title = html.unescape(_TAG.sub("", str(x.get("title") or ""))).strip()
        if not url or not title or not _official_url(url):
            continue
        out.append({
            "title": title, "url": url, "source": "国家税务总局",
            "date": str(x.get("pubDate") or x.get("cwrq") or "")[:10],
        })
    return out


def _mof_channel(kw: str, cid: str) -> list[dict]:
    out = []
    try:
        r = requests.get("https://search.mof.gov.cn/was5/web/search",
                         params={"channelid": cid, "searchword": kw,
                                 "perpage": "20", "page": "1"},
                         headers=_HEADERS, timeout=_TIMEOUT)
    except requests.RequestException:
        return out
    for url, title in _MOF_LINK.findall(r.text):
        url = urllib.parse.urljoin("https://www.mof.gov.cn", url.strip())
        title = html.unescape(_TAG.sub("", title)).strip()
        if not title or not _official_url(url):
            continue
        if not (_MOF_JD.search(url) or "解读" in title or "答记者问" in title):
            continue
        out.append({"title": title, "url": url, "source": "财政部", "date": ""})
    return out


def _mof(kw: str) -> list[dict]:
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        parts = list(pool.map(lambda cid: _mof_channel(kw, cid), ("231440", "230825")))
    return [r for part in parts for r in part]


def fetch_official_interpretations(title: str, keyword: str = "") -> list[dict]:
    """返回官方解读条目；只认官方域名与显式解读标记，单源超时不阻塞其余源。"""
    kw = core_title(title) or str(keyword or "").strip()
    if not kw:
        return []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f_cn = pool.submit(_chinatax, kw)
        f_mof = pool.submit(_mof, kw)
        rows = []
        for f in (f_cn, f_mof):
            try:
                rows.extend(f.result())
            except (requests.RequestException, ValueError, KeyError, RuntimeError):
                continue
    seen, out = set(), []
    for row in rows:
        key = row["url"].split("?")[0]
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out[:20]
