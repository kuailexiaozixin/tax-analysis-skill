"""acceptance_contracts 关注点的静态契约。"""

from __future__ import annotations

import re


def check_acceptance_no_business_mock(src: str, label: str) -> list[str]:
    """浏览器验收不得用 page.route 伪造 /search、/detail、/tool 业务响应。"""
    bad = []
    for route in ("/search", "/detail", "/tool/"):
        if re.search(r"page\.route\([^)]*" + re.escape(route), src):
            bad.append(f"{label} 用 page.route 伪做了 {route} 业务响应，点击验收不经过真实后端")
    return bad




def check_acceptance_strict_detail(src: str, label: str) -> list[str]:
    """详情正文断言不得以 readErr>0 放行，必须要求真实正文 bodyLen>20 且无错误。"""
    if re.search(r"bodyLen\s*>\s*\d+\s*\|\|\s*readErr\s*>\s*0", src):
        return [f"{label} 允许 readErr>0 也算通过，详情读取失败会被漏检"]
    if "bodyLen" in src and not re.search(r"bodyLen\s*>\s*\d+\s*&&\s*readErr\s*===\s*0", src):
        return [f"{label} 缺少 bodyLen>20 && readErr===0 的严格正文断言"]
    return []




def check_acceptance_port_dynamic(src: str, label: str) -> list[str]:
    bad = []
    if "8766" in src or "127.0.0.1:8765" in src:
        bad.append(f"{label} 写死端口，应与一键启动端口一致且由 TAX_VERIFY_PORT 控制")
    if re.search(r"['\"]BASE['\"]|['\"]BASE/", src):
        bad.append(f"{label} 把 BASE 当作字符串字面量而非 origin 变量，page.goto 必然导航到无效 URL")
    return bad





def check_acceptance_post_race(src: str, label: str) -> list[str]:
    """点击后必须先确认本次 POST 已发出，再视上一轮结果卡为通过。"""
    if "beforePosts" in src and ("posts.length >" not in src
                                 and "posts.slice(beforePosts)" not in src):
        return [f"{label} 未等待 posts.length > beforePosts，会被上一轮残留结果卡误判通过"]
    if "beforePosts" in src and "waitIdle" not in src:
        return [f"{label} 未等 htmx-request 空闲就连续点击，hx-sync=this:replace 会中止在途请求"]
    return []




def check_acceptance_self_contained(src: str, label: str) -> list[str]:
    """每份验收脚本必须自行打开本地应用，不依赖上一份脚本的页面残留状态。"""
    if not re.search(r"page\.goto\(BASE\s*\+\s*['\"]/", src):
        return [f"{label} 未自行 page.goto(BASE + '/')，依赖前序脚本页面状态会连锁误报"]
    return []




def check_acceptance_waitfn_closure(src: str, label: str) -> list[str]:
    """page.waitForFunction 的谓词运行在浏览器上下文，不得引用 Node 侧变量。"""
    bad = []
    for ln in src.splitlines():
        if ("page.waitForFunction" in ln or "waitFn(" in ln) and "=>" in ln:
            pred = ln.split("=>", 1)[1]
            if re.search(r"\b(posts|checks|consoleErrors|healthGets|quicks|beforePosts|beforeSearch)\b", pred):
                bad.append(f"{label} 的 waitForFunction 谓词引用了 Node 侧变量：{ln.strip()[:90]}")
    return bad




def check_acceptance_reports_errors(src: str, label: str) -> list[str]:
    """四份验收脚本返回载荷必须带控制台与本地网络错误，供门禁独立复核。"""
    bad = []
    if not re.search(r"return\s+JSON\.stringify\(\{[^}]*\bconsoleErrors\b", src, re.S):
        bad.append(f"{label} 返回载荷未包含 consoleErrors，门禁无法独立复核控制台错误")
    if not re.search(r"return\s+JSON\.stringify\(\{[^}]*\blocalBad\b", src, re.S):
        bad.append(f"{label} 返回载荷未包含 localBad，门禁无法独立复核本地 4xx/5xx")
    return bad


