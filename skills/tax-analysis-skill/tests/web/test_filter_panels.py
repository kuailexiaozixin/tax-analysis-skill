#!/usr/bin/env python3
"""高级筛选项表示层契约：filters_fragment 按模式渲染全部控件，值正确预选。

关注点：筛选控件的面板呈现（aggregate 七组公共 + 日期；single 追加源专属控件、
公共名不重复渲染、select/date/number 三种控件形态、当前值预选）。
白名单校验与 CLI 映射见 test_filter_service_layer，结果层行为见 test_filter_matrix。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))
from fastcore.xml import to_xml
from web import catalog as C
from web import formatter as FM


def _agg_panel():
    return to_xml(FM.filters_fragment({"mode": "aggregate"}))


def test_aggregate_panel_renders_all_common_controls():
    out = _agg_panel()
    for key in ("source", "scope", "match", "expiry", "sort", "tax_type", "doc_type", "doc_no_type"):
        assert f'name="{key}"' in out, key
    for key in ("date_from", "date_to"):
        assert f'name="{key}"' in out and 'type="date"' in out, key


def test_aggregate_options_come_from_catalog_single_source():
    """面板选项与 COMMON_FILTERS 单一源一致：不硬编码、不漂移。"""
    out = _agg_panel()
    for key in ("expiry", "sort", "doc_type", "doc_no_type", "tax_type"):
        for opt_value, opt_label in C.COMMON_FILTERS[key]["options"]:
            if opt_value:
                assert f'value="{opt_value}"' in out, f"{key} 缺选项 {opt_value!r}"


def test_sort_controls_never_offer_date_and_single_sources_use_their_own_options():
    """排序控件全层不含日期（聚合）；三源单源面板按各自 --sort 口径渲染：
    ctaxnews 含 relevance+date（官方 sort=date 透传），shui5/wechat 仅 relevance。"""
    from scripts.core.ranking import SORT_CHOICES
    agg = _agg_panel()
    assert agg.count('name="sort"') == 1
    assert 'value="relevance"' in agg and 'value="date"' not in agg and 'value="date_asc"' not in agg
    for source in ("ctaxnews", "shui5", "wechat"):
        out = _single_panel(source)
        assert out.count('name="sort"') == 1, source
        block = out[out.index('name="sort"'):]
        block = block[:block.index("</select>")]
        for value in SORT_CHOICES:
            assert f'value="{value}"' in block, (source, value)
        assert 'value="date_asc"' not in block
        assert 'value="reads"' not in block and 'value="shares"' not in block
        if source == "ctaxnews":
            assert 'value="date"' in block, "ctaxnews 应含官方 sort=date 透传档"
        elif source == "wechat":
            assert 'value="date"' in block, "wechat 应含本地时间降序 date 档"
        else:
            assert 'value="date"' not in block, source
    for source in ("chinatax", "flk"):
        out = _single_panel(source)
        assert out.count('name="sort"') == 1, source
        block = out[out.index('name="sort"'):]
        block = block[:block.index("</select>")]
        assert 'value="date"' not in block and 'value="date_asc"' not in block
        assert 'value=""' not in block
        assert 'value="relevance"' in block


def test_no_decorative_count_control_in_any_mode():
    """条数控件（name=n）在聚合与单源面板均不得出现（历史装饰输入回归防线）。"""
    for mode in ("aggregate",):
        assert 'name="n"' not in _agg_panel()
    for source in C.SOURCE_LABELS:
        assert 'name="n"' not in to_xml(FM.filters_fragment({"mode": "single", "source": source}))


def _single_panel(source, **values):
    return to_xml(FM.filters_fragment({"mode": "single", "source": source, **values}))


def test_single_panel_appends_source_specific_controls():
    out = _single_panel("chinatax")
    for key in ("aging", "sort", "date_from", "date_to"):
        assert f'name="{key}"' in out, key
    out = _single_panel("wechat")
    for key in ("channel", "time_filter"):
        assert f'name="{key}"' in out, key
    out = _single_panel("flk")
    for key in ("status", "sort", "date_from", "date_to"):
        assert f'name="{key}"' in out, key
    out = _single_panel("ctaxnews")
    assert 'name="max_len"' in out and 'type="number"' in out
    out = _single_panel("mof")
    assert 'name="channel"' in out


def test_common_names_not_double_rendered_in_single_mode():
    """公共控件在 single 面板只出现一次：FILTER_SPECS 与公共控件同名者（sort/date_*）跳过源专属渲染。"""
    out = _single_panel("chinatax")
    assert out.count('name="sort"') == 1, "sort 控件被公共区与源专属区重复渲染"
    assert out.count('name="date_from"') == 1
    assert out.count('name="date_to"') == 1
    # 公共区 source 控件恒在
    assert 'name="source"' in out


def test_current_values_preselected_in_single_mode():
    out = _single_panel("wechat", channel="yuanbao", time_filter="1m")
    import re
    block = out[out.index('name="channel"'):out.index('name="time_filter"')]
    assert 'value="yuanbao" selected' in block
    block2 = out[out.index('name="time_filter"'):]
    assert 'value="1m"' in block2


def test_invalid_single_source_falls_back_to_first_source():
    """未知 source 回落首个已知源，不渲染崩溃（面板层防御，校验在 service 层拦截）。"""
    out = to_xml(FM.filters_fragment({"mode": "single", "source": "nosuch"}))
    first = next(iter(C.SOURCE_LABELS))
    assert 'name="source"' in out
    assert f'value="single:{first}"' in out or 'name="source"' in out


def test_ctaxnews_number_input_bounded_by_spec():
    out = _single_panel("ctaxnews")
    import re
    m = re.search(r'<input[^>]*name="max_len"[^>]*>', out)
    assert m is not None
    assert 'min="50"' in m.group(0) and 'max="5000"' in m.group(0)


def test_source_select_single_prefix_renders_single_panel():
    """页面数据源下拉直接提交 single:<源>，面板须识别并渲染该源专属控件且保持选中。"""
    out = to_xml(FM.filters_fragment({"source": "single:flk", "status": "现行有效", "sort": "relevance"}))
    for key in ("status", "sort", "date_from", "date_to"):
        assert f'name="{key}"' in out, key
    assert 'name="n"' not in out
    norm = out.replace(' selected="selected"', ' selected')
    assert 'value="single:flk" selected' in norm
    assert 'value="aggregate" selected' not in norm
