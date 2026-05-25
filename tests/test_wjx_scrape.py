"""
校验问卷星抓取结果的字段结构。

使用 fixtures/wjx_sample.json 作为快照基线，
验证 scrape_survey 返回的每个题目都包含必要字段，
且题型特有字段（options、matrix）结构正确。
"""

import json
import os
import sys

import pytest

# 确保项目根目录在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FIXTURE_PATH = os.path.join(os.path.dirname(__file__), "fixtures", "wjx_sample.json")

# 必须存在的顶层字段
REQUIRED_FIELDS = {"question_num", "type", "type_name", "title"}

# 每种题型的 type_name 合法值
VALID_TYPE_NAMES = {
    "fill_blank", "single", "multiple", "scale",
    "matrix", "droplist", "slider", "reorder",
    "date", "address",
}

# 带 options 字段的题型
TYPES_WITH_OPTIONS = {"single", "multiple", "scale", "droplist", "reorder"}

# 带 matrix 字段的题型
TYPES_WITH_MATRIX = {"matrix"}


@pytest.fixture
def sample_questions():
    """加载 fixture 快照"""
    with open(FIXTURE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def test_fixture_loads(sample_questions):
    """fixture 文件能正常加载且非空"""
    assert len(sample_questions) > 0


def test_all_required_fields_present(sample_questions):
    """每道题都包含 question_num, type, type_name, title"""
    for q in sample_questions:
        missing = REQUIRED_FIELDS - set(q.keys())
        assert not missing, f"第{q.get('question_num', '?')}题缺少字段: {missing}"


def test_question_num_is_positive_int(sample_questions):
    """question_num 是正整数"""
    for q in sample_questions:
        assert isinstance(q["question_num"], int) and q["question_num"] > 0, \
            f"question_num 应为正整数，实际为 {q['question_num']}"


def test_type_is_string(sample_questions):
    """type 字段是字符串"""
    for q in sample_questions:
        assert isinstance(q["type"], str), f"第{q['question_num']}题 type 应为字符串"


def test_type_name_is_valid(sample_questions):
    """type_name 在合法题型集合内"""
    for q in sample_questions:
        assert q["type_name"] in VALID_TYPE_NAMES, \
            f"第{q['question_num']}题 type_name={q['type_name']!r} 不在合法集合中"


def test_options_field_for_applicable_types(sample_questions):
    """single/multiple/scale/droplist/reorder 题型必须有 options 字段且为列表"""
    for q in sample_questions:
        if q["type_name"] in TYPES_WITH_OPTIONS:
            assert "options" in q, f"第{q['question_num']}题 ({q['type_name']}) 缺少 options 字段"
            assert isinstance(q["options"], list), f"第{q['question_num']}题 options 应为列表"
            assert len(q["options"]) > 0, f"第{q['question_num']}题 options 不应为空"


def test_matrix_field_structure(sample_questions):
    """matrix 题型必须有 matrix 字段，且包含 rows 和 columns"""
    for q in sample_questions:
        if q["type_name"] in TYPES_WITH_MATRIX:
            assert "matrix" in q, f"第{q['question_num']}题 缺少 matrix 字段"
            matrix = q["matrix"]
            assert isinstance(matrix, dict), f"第{q['question_num']}题 matrix 应为字典"
            assert "rows" in matrix and "columns" in matrix, \
                f"第{q['question_num']}题 matrix 缺少 rows 或 columns"
            assert isinstance(matrix["rows"], list) and len(matrix["rows"]) > 0, \
                f"第{q['question_num']}题 matrix.rows 应为非空列表"
            assert isinstance(matrix["columns"], list) and len(matrix["columns"]) > 0, \
                f"第{q['question_num']}题 matrix.columns 应为非空列表"


def test_question_nums_sequential(sample_questions):
    """question_num 从 1 开始连续递增"""
    nums = [q["question_num"] for q in sample_questions]
    assert nums == list(range(1, len(sample_questions) + 1)), \
        f"question_num 不连续: {nums}"


def test_type_map_consistency(sample_questions):
    """type 字段与 type_name 的映射关系一致"""
    from platforms.wjx import TYPE_MAP
    for q in sample_questions:
        expected_name = TYPE_MAP.get(q["type"], "unknown")
        assert q["type_name"] == expected_name, \
            f"第{q['question_num']}题 type={q['type']} 映射到 {expected_name}，但 type_name={q['type_name']}"
