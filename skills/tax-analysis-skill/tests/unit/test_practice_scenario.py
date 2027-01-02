#!/usr/bin/env python3
"""面向实务场景的契约：实务问询判定与追问、实务交付结构、评测集仅开发期定位。

用户真正使用时以实务问询（口语化、缺要素、要结论）提问，而非考试题；
技能须先按合理情形作答并标注假设与追问，而不是一律停下；
评测集（CPA/税务师真题）仅作开发阶段有效性度量，不进入用户流程。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_stage1_practice_inquiry_path():
    """阶段一须区分「影响结论的缺失（必确认）」与「可合理推断的缺失（先答＋标注＋追问）」。"""
    text = (ROOT / "references" / "阶段一-判定问题性质与明确检索词.md").read_text(encoding="utf-8")
    for mark in ("实务问询", "可合理推断", "标注假设", "追问"):
        assert mark in text, f"阶段一缺实务问询处理要点 {mark!r}"
    # 仍须保留不推测红线：合理推断不等于臆造前提
    assert "不推测" in text and "不得以默认值" in text


def test_stage3_practice_delivery_structure():
    """阶段三交付步须给出体裁骨架且骨架是下限非上限：实务问询要点、九维度与零结构约束齐备。"""
    text = (ROOT / "references" / "阶段三-研究分析.md").read_text(encoding="utf-8")
    for mark in ("骨架是下限而非上限", "结论前置", "适用边界", "待核实", "追问",
                 "九维度骨架", "不得静默缺失", "交付层对篇幅与结构零约束"):
        assert mark in text, f"阶段三缺交付骨架要点 {mark!r}"
    # 结构上限类表述不得回流：语义键装配、要件齐备门槛已移除
    for banned in ("delivery_sections", "assemble_delivery", "缺少交付要件", "实务交付结构"):
        assert banned not in text, f"阶段三不得再出现结构上限表述 {banned!r}"


def test_eval_set_is_dev_only():
    """评测集定位：仅开发阶段内部有效性度量，不进入用户流程（docs/ 已移除，仅校验用户流程文档）。"""
    # 用户流程文档（SKILL.md 与三份阶段文档）不得把评测集写成用户使用步骤
    for rel in ("SKILL.md", "references/阶段一-判定问题性质与明确检索词.md",
                "references/阶段三-研究分析.md"):
        body = (ROOT / rel).read_text(encoding="utf-8")
        assert "tax_eval_set.jsonl" not in body, f"{rel} 不应把评测集产物写进用户流程"


def test_report_skeleton_doc_defines_nine_dimensions_and_floor_not_ceiling():
    """汇报骨架文档须存在：九维度齐备、骨架是下限非上限、写法规范要点齐备。"""
    path = ROOT / "references" / "汇报骨架.md"
    assert path.exists(), "缺 references/汇报骨架.md"
    text = path.read_text(encoding="utf-8")
    for dim in ("税要素解剖", "条文解读", "历史沿革", "立法意图与设计原理", "作用与影响",
                "争议与疑难点", "实务处理", "案例分析", "推理过程"):
        assert dim in text, f"骨架缺维度 {dim!r}"
    for mark in ("骨架是下限而非上限", "不得静默缺失", "先结论后论证", "取证时间"):
        assert mark in text, f"骨架缺要点 {mark!r}"
    assert "问题定性" not in text.split("九维度")[1].split("）")[0] if "九维度" in text else True


def test_stage1_defines_genre_dimension_and_stage2_genealogy_search():
    """阶段一新增体裁判定（适用问询型/解读研究型）；阶段二新增文件谱系检索四类派生。"""
    s1 = (ROOT / "references" / "阶段一-判定问题性质与明确检索词.md").read_text(encoding="utf-8")
    for mark in ("体裁判定", "解读研究型", "适用问询型"):
        assert mark in s1, f"阶段一缺体裁维度 {mark!r}"
    s2 = (ROOT / "references" / "阶段二-查找依据.md").read_text(encoding="utf-8")
    for mark in ("文件谱系检索", "前身", "上位法", "配套", "起草说明"):
        assert mark in s2, f"阶段二缺谱系检索 {mark!r}"


def test_stage3_seventh_release_condition_depth_completeness():
    """阶段三新增第七放行条件「深度完备性」（coverage_report 警告级）与解读型轮次预算 3。"""
    s3 = (ROOT / "references" / "阶段三-研究分析.md").read_text(encoding="utf-8")
    for mark in ("深度完备性", "coverage_report", "declared_absent", "补充分析"):
        assert mark in s3, f"阶段三缺第七放行条件要点 {mark!r}"
    # 维度计数必须与用户清单一致：九维度，不混入阶段一产出的问题定性
    assert "十维度" not in s3
    seg = s3.split("九维度骨架（")[1].split("）")[0]
    assert "问题定性" not in seg, "问题定性属阶段一产出，不入九维度骨架"


def test_report_skeleton_demotes_dimensions_to_material_checklist():
    """九维降级为素材清单：论证纲要先行、禁止按维度名填空、篇章衔接规范在场。"""
    text = (ROOT / "references" / "汇报骨架.md").read_text(encoding="utf-8")
    for mark in ("论证纲要", "素材清单", "禁止", "填空", "承上启下", "主线", "叙事整合"):
        assert mark in text, f"骨架缺写作范式要点 {mark!r}"


def test_stage3_depth_condition_checks_content_not_headings():
    """阶段三：深度完备性按素材内容判定（非标题字面），深化轮定义为叙事整合轮。"""
    s3 = (ROOT / "references" / "阶段三-研究分析.md").read_text(encoding="utf-8")
    assert "叙事整合" in s3, "深化轮未定义为叙事整合轮"
    bullet = next(l for l in s3.splitlines() if "深度完备性" in l)
    assert "素材" in bullet, "深度完备性未改为素材内容判定"
    assert "标题" not in bullet, "深度完备性不应再按标题字面判定"
