from pathlib import Path  # noqa: E402
# -*- coding: utf-8 -*-
r"""3.64.14：ctaxnews 检索行的 title 带 <p> 标签，剥不剥。

真机读数（2026-12-02，`.tmp-inspect\probe_v_np_rawtitle.py`）：同一枚长题检索
交回 12 行里 **6 行** 的 `title` 字段是 `<p>…会议\xa0</p><p>专题…精神</p>` 这种
带标签的串——站点就是把排版用的 HTML 原样塞在 title 里（跨期次同形：五中全会／
四中全会／《习近平谈治国理政》第五卷都这样）。

这一层原先没剥：`tax_ctax._row_from_json` 对 title 只做 `.strip()`，而同一行的
snippet 走了 `_to_text`。带标签的题面会往下走三处：①`dedup_rows` 的去重键含
title；②`scripts/engines/tax_aggregator.py:292 deduplicate` 按 title 做字符三元 Jaccard
（阈值 0.7）；③界面直接显示。⇒ 先立红尺再改。

 join 成一行的取舍：题面里留换行符没好处——HTML 渲出来本来就折成空格，
而它要做去重键与相似度比较，留着会让「同一篇在别处写成空格」那行合不上。
"""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
for _n in ("core", "engines", "service"):
    _p = Path(__file__).resolve().parent.parent / "scripts" / _n
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
sys.path.insert(0, str(ROOT / "search_source" / "ctaxnews"))

import tax_ctax as CT  # noqa: E402

# 站点 2026-12-02 实际交回的那一行 title 字段（原样抄，含不换行空格）
TAGGED = ("<p>国家税务总局召开党委理论学习中心组学习（扩大）会议\xa0</p>"
          "<p>专题学习研讨党的二十届五中全会精神</p>")
JOINED = ("国家税务总局召开党委理论学习中心组学习（扩大）会议 "
          "专题学习研讨党的二十届五中全会精神")
DOC_TITLE = "财政部 税务总局公告2026年第29号"


def _row(title, aid="1016514", **extra):
    return CT._row_from_json({"title": title, "date": "2026-11-24",
                              "url": "https://www.ctaxnews.com.cn/zt/2026-11/24/content_112504.html",
                              "articleid": aid, "nodesearchname": "中央税收法规",
                              **extra})


class TestCtaxRowTitleIsPlainText(unittest.TestCase):
    def test_title_has_no_markup(self):
        row = _row(TAGGED)
        self.assertNotIn("<p>", row["title"], "站点塞进 title 的标签没剥掉")
        self.assertNotIn("\xa0", row["title"], "不换行空格留在题面上")
        self.assertNotIn("\n", row["title"], "题面里不该留换行符（它是去重键）")
        self.assertEqual(JOINED, row["title"])

    def test_clean_title_is_untouched(self):
        """政策行那种干净题面必须一字不动（不是所有行都带标签，别顺手改坏）。"""
        self.assertEqual(DOC_TITLE, _row(DOC_TITLE)["title"])

    def test_tagged_and_plain_versions_of_the_same_story_dedupe(self):
        """同一篇挂两栏、一行带标签一行不带，剥完仍是一篇。

        `dedup_rows` 的键含 title：不剥标签这两行就分成两条，一稿多发的合并失效。
        """
        rows = [_row(TAGGED, aid="1"), _row(JOINED, aid="2")]
        merged = CT.dedup_rows(rows)
        self.assertEqual(1, len(merged), "带标签与不带标签是同一篇，不许分成两条")

    def test_title_is_not_split_into_the_snippet_field(self):
        """剥标签不等于把摘要搬进 title：snippet 仍只吃 enpcontent。"""
        row = _row(TAGGED, enpcontent="正文起两行……")
        self.assertEqual("正文起两行……", row["snippet"])
        self.assertNotIn("正文起两行", row["title"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
