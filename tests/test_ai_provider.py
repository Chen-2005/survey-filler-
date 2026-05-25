"""
AI provider 层测试。

覆盖：JSON 提取、schema 校验、provider 接口。
"""

import pytest
from ai.base import (
    validate_analysis_params,
    parse_raw_to_analysis_result,
    AnalysisResult,
)
from ai.openai_provider import _extract_json


class TestExtractJson:
    def test_direct_json(self):
        assert _extract_json('{"a": 1}') == {"a": 1}

    def test_json_in_code_block(self):
        text = '```json\n{"a": 1}\n```'
        assert _extract_json(text) == {"a": 1}

    def test_json_in_code_block_no_lang(self):
        text = '```\n{"a": 1}\n```'
        assert _extract_json(text) == {"a": 1}

    def test_json_with_surrounding_text(self):
        text = 'Here is the result:\n{"a": 1}\nDone.'
        assert _extract_json(text) == {"a": 1}

    def test_invalid_json(self):
        assert _extract_json("not json at all") is None

    def test_empty_string(self):
        assert _extract_json("") is None

    def test_array_json(self):
        assert _extract_json("[1, 2, 3]") == [1, 2, 3]


class TestValidateAnalysisParams:
    def _make_valid_params(self):
        return {
            "single": {"1": [0.3, 0.7]},
            "multiple": {"1": [50, 50]},
            "scale": {"1": [0.2, 0.3, 0.5]},
            "matrix": {"1": [0.5, 0.5]},
            "droplist": {"1": [0.5, 0.5]},
            "reorder": {},
            "slider": {},
            "fill_blank": {},
            "date": {},
            "address": {},
        }

    def test_valid_params(self):
        errors = validate_analysis_params(self._make_valid_params(), [])
        assert errors == []

    def test_missing_keys(self):
        params = {"single": {"1": [0.5, 0.5]}}
        errors = validate_analysis_params(params, [])
        assert len(errors) > 0
        assert any("缺少字段" in e for e in errors)

    def test_invalid_type_single(self):
        params = self._make_valid_params()
        params["single"] = "not a dict"
        errors = validate_analysis_params(params, [])
        assert any("single" in e for e in errors)

    def test_invalid_weights_type(self):
        params = self._make_valid_params()
        params["single"]["1"] = "not a list"
        errors = validate_analysis_params(params, [])
        assert any("single" in e for e in errors)

    def test_not_dict_at_all(self):
        errors = validate_analysis_params("not a dict", [])
        assert len(errors) == 1
        assert "字典" in errors[0]


class TestParseRawToAnalysisResult:
    def test_basic_parse(self):
        raw = {
            "single": {"1": [0.3, 0.7]},
            "multiple": {"1": [50, 50]},
            "scale": {},
            "matrix": {},
            "droplist": {},
            "fill_blank_answers": {"1": ["answer1", "answer2"]},
        }
        result = parse_raw_to_analysis_result(raw)
        assert isinstance(result, AnalysisResult)
        assert 1 in result.single
        assert result.single[1].weights == [0.3, 0.7]
        assert 1 in result.multiple
        assert result.multiple[1].probabilities == [50, 50]
        assert 1 in result.fill_blank
        assert result.fill_blank[1].answers == ["answer1", "answer2"]

    def test_empty_raw(self):
        result = parse_raw_to_analysis_result({})
        assert isinstance(result, AnalysisResult)
        assert result.single == {}

    def test_to_params_dict(self):
        raw = {
            "single": {"1": [0.3, 0.7]},
            "multiple": {"1": [50, 50]},
            "scale": {},
            "matrix": {},
            "droplist": {},
        }
        result = parse_raw_to_analysis_result(raw)
        params = result.to_params_dict()
        assert "single" in params
        assert params["single"]["1"] == [0.3, 0.7]

    def test_to_fill_blank_dict(self):
        raw = {"fill_blank_answers": {"1": ["a", "b"]}}
        result = parse_raw_to_analysis_result(raw)
        fb = result.to_fill_blank_dict()
        assert fb == {1: ["a", "b"]}
