#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务契约层的形状尺（3.63.0 内嵌四端的地基）。

`scripts/service/tax_service.py` 与 `scripts/service/tax_doc.py` 从三个分发仓的适配器包里收上来做
唯一一份：API／CLI／MCP／桌面壳四端以后只认这一层的判据，不再各自解释引擎字段。
这一层一旦漂，四端一起漂，所以要有一枚只看它自身契约的尺：

  1. 它必须能被扁平 import（三仓里那句 `from . import tax_doc` 是包内相对写法，
     在母技能里必须改掉——留着就是 ImportError，四端全废）；
  2. 没 configure 之前不许碰任何取数函数，要按 ServiceError 的形抛，不能静默读空；
  3. 引擎根与模板路径的推导要落在母技能自己references/ 上，别够到仓外；
  4. 纯函数的输出形状是四端共同的表格依据，形状变了要在这一层就报，
     不要留到某一条路由里 500。

只打本地与形状，不发任何网络请求。
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("TAX_CACHE_DIR", tempfile.mkdtemp(prefix="tax-pytest-cache-"))

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
TESTS = ROOT / "tests"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
for _n in ("core", "engines", "service"):
    _p = Path(__file__).resolve().parent.parent / "scripts" / _n
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tax_srcpath  # noqa: E402

tax_srcpath.install()

import tax_doc  # noqa: E402
import tax_service as S  # noqa: E402


class TestLayerIsFlatImportable(unittest.TestCase):
    """三仓副本搬进来第一件事：不能有包内相对 import，也不能留包外路径假设。"""

    def test_no_relative_import_left(self):
        src = (SCRIPTS / "service/tax_service.py").read_text(encoding="utf-8")
        self.assertNotIn("from . import", src,
                         "包内相对 import 在母技能里会 ImportError；四端都靠这一层")
        self.assertIn("import tax_doc", src)

    def test_both_modules_are_one_copy(self):
        # 三仓那份逐字节相同的约定，在这里变成「母技能只有一枚」：别再出现第二副本。
        copies = sorted(str(p.relative_to(ROOT)).replace("\\", "/")
                        for p in ROOT.rglob("tax_service.py"))
        self.assertEqual(["scripts/service/tax_service.py"], copies,
                         f"tax_service 只能有一枚，实际：{copies}")

    def test_tax_doc_exposes_the_npc_downloader_and_interp_search(self):
        # 这两个名字是四端共用的出口：API 的 /api/text 与解读 tab 都从这儿走。
        self.assertTrue(callable(tax_doc.download_and_extract),
                        "tax_doc 必须仍暴露取 DOCX 正文的入口，四端的 docx 能力都走它")
        self.assertTrue(callable(tax_doc.search_interpretations),
                        "官方解读的多源检索出口不能在移植中丢掉")


class TestConfigureContract(unittest.TestCase):
    """引导顺序：configure 之前不许静默成功。"""

    def test_service_error_shape(self):
        err = S.ServiceError("internal_error", "样例话术", 500)
        d = err.as_dict()
        self.assertEqual(500, err.status)
        self.assertIn("error", d, "错误体必须有 error 这一层——母技能前端的 res.ok/r.error 判定按此")
        self.assertEqual("internal_error", d["error"]["code"])
        self.assertEqual("样例话术", d["error"]["message"])

    def test_unconfigured_call_raises_not_silently_empty(self):
        """冷启动没 configure 就不许给出一份看起来正常的模板清单。

        三件要一起清：`_template_sections()` 先看 `_SECTION_CACHE`，缓存命中就直接
        返回、压根不走到 `_require_ready()`。只清根路径会让这枚尺依赖运行顺序——
        单独跑过、和 MCP/接口套件合跑就红（本轮实测撞到）。
        """
        saved = (S.ENGINE_ROOT, S.TEMPLATE_PATH, S._SECTION_CACHE)
        try:
            S.ENGINE_ROOT = None
            S.TEMPLATE_PATH = None
            S._SECTION_CACHE = None
            with self.assertRaises(S.ServiceError) as cm:
                S.template_index()
            self.assertEqual(500, cm.exception.status)
            self.assertEqual("internal_error", cm.exception.code)
        finally:
            S.ENGINE_ROOT, S.TEMPLATE_PATH, S._SECTION_CACHE = saved

    def test_configure_points_at_skill_own_references(self):
        S.configure(ROOT)
        self.assertEqual((ROOT / "references" / "output_templates.md").resolve(),
                         S.TEMPLATE_PATH.resolve(),
                         "模板根必须落在母技能自己 references/，够到仓外就破坏了独立分发")
        self.assertTrue(S.TEMPLATE_PATH.exists(),
                        "output_templates.md 不在位，四端的模板类路由都会 500")


class TestPureFunctionShapes(unittest.TestCase):
    """这些形状是四端表格／渲染的共同依据：漂了一处就是四端一起错。"""

    @classmethod
    def setUpClass(cls):
        cls.saved = (S.ENGINE_ROOT, S.TEMPLATE_PATH)
        S.configure(ROOT)

    @classmethod
    def tearDownClass(cls):
        S.ENGINE_ROOT, S.TEMPLATE_PATH = cls.saved

    def test_tax_types_carry_name_and_aliases(self):
        # 现读契约：tax_service.tax_types() 出 {name, aliases, parent_law, authority, note}；
        # 路由层的 /api/quick-tax-types 另在外面压成 {label, keyword}，那是裁剪，不是这层的形状。
        rows = S.tax_types()
        self.assertIsInstance(rows, list)
        self.assertGreater(len(rows), 10, "税种表不该空——CLI/MCP 的列表端与页面 quick-tax-types 都用它")
        for r in rows:
            self.assertIn("name", r)
            self.assertIn("aliases", r)
            self.assertIsInstance(r["aliases"], list)

    def test_template_index_is_list_of_str(self):
        idx = S.template_index()
        self.assertIsInstance(idx, list)
        for key in idx:
            self.assertIsInstance(key, str)

    def test_template_keys_are_declared(self):
        # TEMPLATE_KEYS 是「输出骨架」的唯一表：路由／CLI／MCP 的校验都读它。
        self.assertIsInstance(S.TEMPLATE_KEYS, dict)
        self.assertTrue(all(isinstance(v, str) and v for v in S.TEMPLATE_KEYS.values()))

    def test_calc_list_shape(self):
        rows = S.calc_list()
        self.assertIsInstance(rows, list)
        self.assertTrue(rows, "算式骨架表为空，calc 端与页面的骨架下拉都会空")

    def test_health_is_plain_dict(self):
        h = S.health()
        self.assertIsInstance(h, dict)
        self.assertIn("status", h)


class TestNoSecretsOrAbsolutePaths(unittest.TestCase):
    def test_no_hardcoded_user_path(self):
        for name in ("tax_service.py", "tax_doc.py"):
            text = (SCRIPTS / "service" / name).read_text(encoding="utf-8")
            self.assertNotIn("C:\\Users", text, f"{name} 里写死了本机路径，技能无法分发")
            self.assertNotIn("D:\\", text, f"{name} 里写死了本机盘符")


class TestGateRunsThisFile(unittest.TestCase):
    """本尺必须真跑在门禁里——一枚没人调的尺比没尺更糟（假安全）。"""

    def test_listed_in_offline_group(self):
        text = (TESTS / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("test_service_layer.py", text,
                      "新增尺没登记进 run_all.OFFLINE_GROUP，改了也没人跑")


if __name__ == "__main__":
    unittest.main(verbosity=2)
