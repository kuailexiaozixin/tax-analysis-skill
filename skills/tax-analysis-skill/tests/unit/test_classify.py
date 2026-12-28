#!/usr/bin/env python3
"""阶段一「判定问题性质 + 明确检索词」契约测试与 classify.py 辅助归一边界。

判定方法已从脚本机械判定改为按 references/ 参考文档作语义分析：
SKILL.md ① 节与参考文档本体两份契约在此锁定；classify.py 已收敛为纯税种归一辅助模块。
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


C = _load("classify_mod", ROOT / "scripts" / "aggregate" / "classify.py")


def test_classify_is_tax_normalization_helper_only():
    """旧判定器与重复时效归一已移除，只保留税种归一辅助。"""
    for dead in ("PROBLEM_TYPES", "TAX_ELEMENTS", "TOPIC_TERMS", "classify",
                 "canonical_status", "_nature_of", "_elements_of", "_anchors", "_PRIORITY"):
        assert not hasattr(C, dead), f"classify.py 残留旧判定器 {dead}"
    out = C.resolve_tax_type("留抵退税怎么办理")
    assert out["type"] == "增值税" and out["matched_alias"] == "留抵退税"


def test_skill_step1_is_semantic_analysis_by_reference_doc():
    """SKILL.md 第①步：按 references/ 参考文档作语义分析判定性质，不调用脚本机械判定。
    classify.py 仅作税种归一辅助，不是判定入口。"""
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    i = skill.index("### ① 判定问题性质")
    j = skill.index("### ②", i)
    step1 = skill[i:j]
    assert "references/阶段一" in step1, "① 须指向 references/ 阶段一参考文档"
    assert "语义分析" in step1, "① 须明确按参考文档作语义分析"
    assert "机械判定" in step1 and "不调用脚本" in step1, "① 须声明不再由脚本机械判定"
    assert "classify.py" in step1 and "辅助" in step1, "① 须注明 classify.py 仅为辅助"
    assert "商品代码或商品名称" not in step1, "① 不得再内联七类性质表格"
    assert "征管口径、纳税咨询问答" not in step1


def test_reference_doc_is_semantic_method_not_signal_matching():
    """references/ 参考文档是语义分析方法（回答物识别/六类主轴/判定顺序/边界辨析），
    不得退化回信号词表机械匹配，也不复制 classify.py 的实现算法。"""
    p = ROOT / "references" / "阶段一-判定问题性质与明确检索词.md"
    assert p.is_file(), "references/ 阶段一参考文档缺失"
    text = p.read_text(encoding="utf-8")
    for section in ("语义分析", "识别回答物", "判定问题性质", "边界情形辨析", "明确检索词", "不推测"):
        assert section in text, f"参考文档缺方法节 {section!r}"
    assert "不再是阶段一的判定入口" in text, "参考文档须声明 classify.py 退出判定入口"
    # 一主轴 + 限定属性：六类主轴收敛为回答物，发文机关/权威层级/地域降为属性
    for axis in ("data_point", "status_check", "norm_text", "policy_doc",
                 "official_guidance", "practice_view"):
        assert axis in text, f"主轴缺失：{axis}"
    for attr in ("issuer", "authority", "region"):
        assert attr in text, f"限定属性缺失：{attr}"
    # 维度表正交化为 12 维
    for dim in ("课税对象", "计税依据", "税率", "纳税义务发生时间", "纳税环节",
                "纳税期限", "纳税地点", "优惠", "处罚与救济", "征收方式", "发票管理", "国际税收"):
        assert dim in text, f"正交维度缺失：{dim}"
    # 方法文档不复制实现算法（无正则字面、无信号词表全文）
    assert "re.compile" not in text
    # 语义方法非字面匹配：边界辨析须含字面相似而所问不同的案例
    assert "效力核验类（非法律规范类）" in text, "边界辨析须含字面提法而实为效力核验的案例"
