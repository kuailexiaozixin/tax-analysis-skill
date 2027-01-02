#!/usr/bin/env python3
"""topics/ 专题知识底座联动：发现、匹配与联动告警（警告级，不裁剪不报错）。

新专题零代码接入——在专题 SKILL.md frontmatter 写一行 `match:` 关键词即自动纳入；
本模块只做静态联动判定，不承担现行有效性核验（实时取数依据为准）。"""
import re
from pathlib import Path

_FM = re.compile(r"^---\s*\n(.*?)\n---", re.S)
_NO_CASE = re.compile(r"未检索到[^\n。]{0,20}(?:案例|裁判|判例)|无类案")


def _match_line(skill_md: Path) -> str:
    fm = _FM.match(skill_md.read_text(encoding="utf-8"))
    line = next((l for l in (fm.group(1).splitlines() if fm else [])
                 if l.strip().startswith("match:")), "")
    return line.partition(":")[2].strip().strip("'\"")


def match_topics(question: str, topics_root) -> list[str]:
    """按各专题 SKILL.md frontmatter 的 match 关键词（任一命中即算）返回命中专题名。"""
    root = Path(topics_root)
    if not root.is_dir():
        return []
    hits = []
    for d in sorted(root.iterdir()):
        sk = d / "SKILL.md"
        if not d.is_dir() or not sk.exists():
            continue
        kws = re.split(r"[,，]", _match_line(sk))
        if any(k and k in question for k in kws):
            hits.append(d.name)
    return hits


def topic_cases(topic_dir) -> list[str]:
    """专题案例清单（cases/*.md 文件名主干，排序稳定）。"""
    cdir = Path(topic_dir) / "cases"
    return sorted(p.stem for p in cdir.glob("*.md")) if cdir.is_dir() else []


def warnings(draft: str, question: str, topics_root) -> list[str]:
    """阶段二/四联动自检：命中专题而草稿未标注 topics/<名> 联动出处 → 提示载入；
    草稿声明「未检索到类案」而本地专题案例库有案例 → 提示先查用再如实声明。"""
    w = []
    text = str(draft or "")
    for name in match_topics(question, topics_root):
        if f"topics/{name}" not in text:
            w.append(f"命中专题知识底座 topics/{name}（阶段二第6条）未标注联动出处")
        n = len(topic_cases(Path(topics_root) / name))
        if n and _NO_CASE.search(text):
            w.append(f"草稿声明未检索到类案，但 topics/{name}/cases/ 有 {n} 个本地案例，先查用再如实声明")
    return w
