#!/usr/bin/env python3
"""发布布局守门：本地技能目录必须是单层结构。

2026-12-04 事故：有人把 gh skill 的虚拟树（`skills/<name>/...`）直接铺进本地技能
目录，本地结构被改坏。发布仓库要虚拟树，本地必须保持单层——两者由
`f869d62f/publish_skill.py` 在发布时拼接，不需要在本地复制一份嵌套。

这枚用例只钉两件事：技能根有 SKILL.md、技能根没有 skills/ 嵌套。
"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestPublishLayout(unittest.TestCase):
    def test_skill_md_lives_at_the_root(self):
        self.assertTrue((ROOT / "SKILL.md").is_file(),
                        "技能根没有 SKILL.md：本地被改成发布仓库布局了？")

    def test_no_nested_skills_tree(self):
        self.assertFalse((ROOT / "skills").exists(),
                         "技能根出现 skills/ 嵌套：本地必须是单层结构，"
                         "虚拟树只在发布 worktree 里拼")


if __name__ == "__main__":
    unittest.main(verbosity=2)
