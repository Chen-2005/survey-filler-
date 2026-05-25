"""
校验 _extract_json 的 JSON 提取逻辑。

覆盖三类场景：
1. 纯 JSON 字符串
2. 代码块包裹的 JSON（```json ... ```）
3. 含干扰文本的 JSON
4. 无效返回 → None
"""

import pytest

from ai.openai_provider import _extract_json


class TestExtractJsonPure:
    """纯 JSON 字符串"""

    def test_dict(self):
        assert _extract_json('{"a": 1}') == {"a": 1}

    def test_list(self):
        assert _extract_json('[1, 2, 3]') == [1, 2, 3]

    def test_nested(self):
        data = '{"single": {"1": [1, 2], "2": [3, 4]}}'
        assert _extract_json(data) == {"single": {"1": [1, 2], "2": [3, 4]}}


class TestExtractJsonCodeBlock:
    """代码块包裹的 JSON"""

    def test_json_block(self):
        text = '```json\n{"a": 1}\n```'
        assert _extract_json(text) == {"a": 1}

    def test_plain_block(self):
        text = '```\n{"a": 1}\n```'
        assert _extract_json(text) == {"a": 1}

    def test_block_with_surrounding_text(self):
        text = '以下是结果：\n```json\n{"x": [1,2]}\n```\n请查收。'
        assert _extract_json(text) == {"x": [1, 2]}


class TestExtractJsonMixed:
    """含干扰文本的 JSON"""

    def test_json_after_text(self):
        text = '好的，这是分析结果：\n{"single": {"1": [50, 50]}}'
        assert _extract_json(text) == {"single": {"1": [50, 50]}}

    def test_json_with_trailing_text(self):
        text = '{"a": 1}\n以上是分析结果。'
        assert _extract_json(text) == {"a": 1}


class TestExtractJsonInvalid:
    """无效返回"""

    def test_empty_string(self):
        assert _extract_json("") is None

    def test_no_json(self):
        assert _extract_json("这是一段普通文字，没有 JSON。") is None

    def test_malformed_json(self):
        assert _extract_json('{"a": 1,}') is None

    def test_incomplete_json(self):
        assert _extract_json('{"a": 1') is None
