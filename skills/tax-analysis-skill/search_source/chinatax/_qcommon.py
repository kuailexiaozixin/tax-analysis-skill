#!/usr/bin/env python3
"""chinatax 站群工具子域共享驱动：填表/提交/等待/页内提取（一子域一脚本共用）。

各 q*.py 只钉自己的 origin（入口 URL + 字段选择器 + 默认值 + 结果锚点），
驱动与页内提取逻辑统一在本模块，不重复实现。

技术底座：pywebview 壳 + 进程内 Playwright connect_over_cdp（scripts/fetch/_engine.py）。
前置：scripts/shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
命中验证码/登录态记 needs_human/blocked_antibot（见 SKILL.md 客观边界）。
"""

from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from scripts.fetch import _engine as eng # noqa: E402

# 页内 JS：结果块 + 表格提取
_INP_QUERY = r"""
cfg => {
    const out = {title:document.title.slice(0,60), url:location.href,
      tables:[], resultText:'', total:0};
    document.querySelectorAll('table').forEach(tb => {
      const rows = [...tb.querySelectorAll('tr')].map(tr =>
        [...tr.querySelectorAll('th,td')].map(c => (c.innerText||'').trim()).join(' | '));
      if (rows.length) out.tables.push({cls:(tb.className||'').slice(0,40), rows:rows.slice(0,15)});
    });
    const body = document.body.innerText||'';
    if (cfg.anchor) {
      const i = body.indexOf(cfg.anchor);
      if (i>=0) { const j = cfg.stop ? body.indexOf(cfg.stop, i) : -1;
        out.resultText = body.slice(i, j>=0?j:i+1200).trim(); }
    }
    if (!out.resultText && !out.tables.length) out.resultText = body.slice(0,2000);
    out.total = out.tables.reduce((n,t)=>n+t.rows.length,0);
    if (!out.total && out.resultText) {
      out.total = out.resultText.split(/\n/).map(s=>s.trim())
        .filter(s=>s && s!=='查询结果' && !/^(商品名称|商品编码|计量单位|征税税率|增值税退税率|特殊商品标识|注：)/.test(s)).length;
    }
    return out;
}
"""

# 页内 JS：结构提取
_INP_OPEN = r"""
() => ({
  title: document.title.slice(0,60),
  url: location.href,
  links: [...new Set([...document.querySelectorAll('a[href]')].map(a => ({t:(a.innerText||'').trim().slice(0,40), h:a.href})).map(x => JSON.stringify(x)))].slice(0,40).map(s => JSON.parse(s)),
  blocks: [...document.querySelectorAll('div,article,section')].map(el => ({len:(el.innerText||'').trim().length, p:el.querySelectorAll('p').length}))
    .filter(x => x.len>=150 && x.p>=2).sort((a,b) => b.len-a.len).slice(0,8).map(x => x.len),
  inputs: [...document.querySelectorAll('input,select,textarea')].slice(0,15).map(i => ({
    tag: i.tagName, type: i.type||'', cls:(i.className||'').toString().slice(0,40),
    ph: i.placeholder||'', vis: !!i.offsetParent
  }))
})
"""


def query_driver(cfg: dict) -> dict:
    """驱动侧：导航 → 按序填表 → 提交/回车 → 等待 → 页内提取结果块。"""
    eng.navigate(cfg["url"], wait_ms=cfg.get("preWait", 3000))
    filled = []
    fields, values, names = cfg["fields"], cfg.get("values", []), cfg.get("fieldNames", [])
    for i, sel in enumerate(fields):
        v = values[i] if i < len(values) else None
        if v in (None, ""):
            continue
        if eng.fill(sel, v):
            filled.append(names[i] if i < len(names) else sel)
    if cfg.get("submit"):
        eng.click(cfg["submit"])
    else:
        eng.press("Enter")
    eng.wait(cfg.get("wait", 3500))
    t = eng.evaluate(_INP_QUERY, {"anchor": cfg.get("anchor", ""), "stop": cfg.get("stop", "")})
    t["mode"] = "query"
    t["service"] = cfg["service"]
    t["filled"] = filled
    # 静默 0 结果断言
    if filled and cfg.get("anchor") and not t.get("resultText") and not t.get("tables"):
        t["diagnosis"] = "查询已提交（" + "/".join(filled) + "）但未捕获结果块，可能字段未生效或站点改版"
    if cfg.get("openOnly"):
        t["diagnosis"] = "该服务需真实发票号/登录态，query 仅作结构提取；请改用 open 或补齐业务值"
    return t


def open_driver(url: str, service: str, wait_ms: int = 1500) -> dict:
    eng.navigate(url, wait_ms)
    d = eng.evaluate(_INP_OPEN)
    d["mode"] = "open"
    d["service"] = service
    return d


def emit(data, source, mode, out=None, summary_keys=()):
    """工具子域统一收尾：补全统一信封、落盘、打印摘要，返回退出码。"""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from scripts.core._common import finalize
    return finalize(data, source, mode, out=out, authority_tier="T1",
                    summary_keys=summary_keys)
