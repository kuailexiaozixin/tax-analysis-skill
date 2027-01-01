#!/usr/bin/env python3
"""发票查验平台（inv-veri.chinatax.gov.cn 子域，chinatax 站群）。

业务频控（站点写死）：每份发票每天最多查验 5 次，当日票当日可查，可查最近 5 年。
  open    导航到查验页 → 返回渲染后页面结构（表单字段清单）
  verify  按发票要素填表；图形验证码须人工识读后经 --captcha 传入，
          未传时返回 needs_human 与验证码图片，不代识别、不绕过验证码。
          查验结果受频控与验证码约束，命中风控记 needs_human/blocked_antibot。
前置：scripts/shell.py 开壳暴露 CDP 端口（端点见 scripts/core/_common.py::Config（TAX_CDP_ENDPOINT））。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _qcommon as qd  # noqa: E402
from scripts.fetch import _engine as eng  # noqa: E402

SERVICE = "qinvoice"
URL = "https://inv-veri.chinatax.gov.cn/fpcygzfw/national-invoice-check"
FREQ_POLICY = "每份发票每天最多查验 5 次；当日票当日可查；可查最近 5 年内发票（站点业务频控，勿高频循环）"
# 页内第 1-4 个通用输入框顺序：发票代码 / 发票号码 / 开具金额(不含税) / 验证码；日期框按 placeholder 定位
FIELDS = [
    ':nth-match(input.t-input__inner, 1)',
    ':nth-match(input.t-input__inner, 2)',
    'input.t-input__inner[placeholder="YYYYMMDD"]',
    ':nth-match(input.t-input__inner, 3)',
    ':nth-match(input.t-input__inner, 4)',
]
FIELD_NAMES = ["code", "number", "date", "amount", "captcha"]
SUBMIT = 'button:has-text("查 验")'

_INP_STATE = r"""() => {
  const inputs = [...document.querySelectorAll('input.t-input__inner')].map((i, idx) => ({
    idx, placeholder: i.placeholder || '', value: i.value || ''
  }));
  const captcha = [...document.querySelectorAll('img')].find(i => (i.src || '').startsWith('data:image/png;base64,'));
  return {
    title: document.title.slice(0, 80), url: location.href,
    inputs, captcha_image: captcha ? captcha.src : '',
    text: (document.body.innerText || '').slice(0, 1200),
    tables: [...document.querySelectorAll('table')].map(tb =>
      [...tb.querySelectorAll('tr')].map(tr =>
        [...tr.querySelectorAll('th,td')].map(c => (c.innerText || '').trim()).join(' | '))).filter(r => r.length)
  };
}"""


def _state() -> dict:
    return eng.evaluate(_INP_STATE)


def verify(code: str = "", number: str = "", date: str = "", amount: str = "",
           captcha: str = "") -> dict:
    """填表并识读结果；无验证码时返回 needs_human + 验证码图片供用户人工识读。"""
    eng.navigate(URL, wait_ms=5000)
    values = [code, number, date, amount, captcha]
    filled = []
    for sel, val, name in zip(FIELDS, values, FIELD_NAMES):
        if val and eng.fill(sel, val):
            filled.append(name)
    state = _state()
    data = {
        "mode": "verify", "service": SERVICE, "url": state["url"], "title": state["title"],
        "filled": filled, "inputs": state["inputs"], "frequency_policy": FREQ_POLICY,
        "tables": state["tables"],
    }
    if not captcha:
        data.update(status="needs_human", confirmed_empty=False, rows=[],
                    captcha_image=state["captcha_image"],
                    diagnosis="图形验证码须人工识读后经 --captcha 传入，本适配器不代识别、不绕过验证码；" + FREQ_POLICY)
        return data
    if not eng.click(SUBMIT):
        data.update(status="needs_human", rows=[],
                    diagnosis="未定位到「查 验」按钮，页面可能改版；" + FREQ_POLICY)
        return data
    eng.wait(3500)
    after = _state()
    text = after["text"]
    data.update(url=after["url"], result_text=text[:1000], tables=after["tables"],
                captcha_image="")
    blocked = any(k in text for k in ("验证码错误", "验证码不正确", "请输入正确的验证码", "频繁"))
    data["status"] = "needs_human" if blocked else "ok"
    data["confirmed_empty"] = False
    data["diagnosis"] = ("验证码或频控校验未通过，请人工核对后重试；" if blocked else "") + FREQ_POLICY
    return data


def main():
    ap = argparse.ArgumentParser(description="发票查验取数（inv-veri.chinatax.gov.cn）")
    ap.add_argument("--out")
    sub = ap.add_subparsers(dest="mode", required=True)
    o = sub.add_parser("open")
    o.add_argument("url", nargs="?", default=URL)
    v = sub.add_parser("verify", help="填写发票要素查验；验证码须人工识读传入")
    v.add_argument("--code", default="", help="发票代码（数电票可留空）")
    v.add_argument("--number", required=True, help="发票号码")
    v.add_argument("--date", required=True, help="开票日期（YYYYMMDD）")
    v.add_argument("--amount", required=True, help="开具金额（不含税）")
    v.add_argument("--captcha", default="", help="人工识读的图形验证码")
    ns = ap.parse_args()

    if ns.mode == "open":
        data = qd.open_driver(ns.url, SERVICE, wait_ms=5000)
        data["diagnosis"] = "发票查验需真实发票号码/开票日期；本管线仅作结构提取，业务频控：" + FREQ_POLICY
        code = qd.emit(data, SERVICE, ns.mode, out=ns.out,
                       summary_keys=("service", "title", "url", "inputs", "diagnosis"))
    else:
        data = verify(code=ns.code, number=ns.number, date=ns.date,
                      amount=ns.amount, captcha=ns.captcha)
        code = qd.emit(data, SERVICE, ns.mode, out=ns.out,
                       summary_keys=("service", "title", "url", "filled", "frequency_policy", "diagnosis"))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
