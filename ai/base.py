"""
AI provider 抽象基类与数据结构定义。

所有 AI provider 继承 AIProvider，
业务层只依赖此接口和标准化的 AnalysisResult。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class SingleQuestionAnalysis:
    weights: List[float]


@dataclass
class MultipleQuestionAnalysis:
    probabilities: List[float]


@dataclass
class ScaleQuestionAnalysis:
    weights: List[float]


@dataclass
class MatrixQuestionAnalysis:
    row_weights: List[List[float]]


@dataclass
class DroplistQuestionAnalysis:
    weights: List[float]


@dataclass
class FillBlankQuestionAnalysis:
    answers: List[str]


@dataclass
class AnalysisResult:
    """标准化的问卷分析结果，覆盖所有题型。"""

    single: Dict[int, SingleQuestionAnalysis] = field(default_factory=dict)
    multiple: Dict[int, MultipleQuestionAnalysis] = field(default_factory=dict)
    scale: Dict[int, ScaleQuestionAnalysis] = field(default_factory=dict)
    matrix: Dict[int, MatrixQuestionAnalysis] = field(default_factory=dict)
    droplist: Dict[int, DroplistQuestionAnalysis] = field(default_factory=dict)
    fill_blank: Dict[int, FillBlankQuestionAnalysis] = field(default_factory=dict)
    raw: Optional[Dict[str, Any]] = None

    def to_params_dict(self) -> Dict[str, Any]:
        """转换为 platforms/filler 可消费的 params 格式（兼容旧接口）。"""
        return {
            "single": {str(k): v.weights for k, v in self.single.items()},
            "multiple": {str(k): v.probabilities for k, v in self.multiple.items()},
            "scale": {str(k): v.weights for k, v in self.scale.items()},
            "matrix": {str(k): v.row_weights for k, v in self.matrix.items()},
            "droplist": {str(k): v.weights for k, v in self.droplist.items()},
            "reorder": {},
            "slider": {},
            "fill_blank": {},
            "date": {},
            "address": {},
        }

    def to_fill_blank_dict(self) -> Dict[int, List[str]]:
        """转换为 fill_blank_texts 格式。"""
        return {k: v.answers for k, v in self.fill_blank.items()}


def validate_analysis_params(params: Dict[str, Any], questions: List[Dict[str, Any]]) -> List[str]:
    """
    校验 AI 返回的 params 结构是否合法。

    Returns:
        错误信息列表，空列表表示校验通过。
    """
    errors: List[str] = []

    if not isinstance(params, dict):
        return ["分析结果必须是字典类型"]

    expected_keys = {"single", "multiple", "scale", "matrix", "droplist",
                     "reorder", "slider", "fill_blank", "date", "address"}
    missing = expected_keys - set(params.keys())
    if missing:
        errors.append(f"分析结果缺少字段: {missing}")

    for key in ("single", "scale", "droplist"):
        section = params.get(key, {})
        if not isinstance(section, dict):
            errors.append(f"{key} 必须是字典类型")
            continue
        for q_id, weights in section.items():
            if not isinstance(weights, list) and weights != -1:
                errors.append(f"{key}.{q_id} 必须是列表或 -1")

    multiple = params.get("multiple", {})
    if not isinstance(multiple, dict):
        errors.append("multiple 必须是字典类型")
    else:
        for q_id, probs in multiple.items():
            if not isinstance(probs, list):
                errors.append(f"multiple.{q_id} 必须是列表")

    matrix = params.get("matrix", {})
    if not isinstance(matrix, dict):
        errors.append("matrix 必须是字典类型")

    return errors


def parse_raw_to_analysis_result(raw: Dict[str, Any]) -> AnalysisResult:
    """将 AI 原始 JSON 响应解析为结构化的 AnalysisResult。"""
    result = AnalysisResult(raw=raw)

    for q_id, weights in raw.get("single", {}).items():
        result.single[int(q_id)] = SingleQuestionAnalysis(weights=weights)

    for q_id, probs in raw.get("multiple", {}).items():
        result.multiple[int(q_id)] = MultipleQuestionAnalysis(probabilities=probs)

    for q_id, weights in raw.get("scale", {}).items():
        result.scale[int(q_id)] = ScaleQuestionAnalysis(weights=weights)

    for q_id, weights in raw.get("matrix", {}).items():
        if isinstance(weights, list) and weights and isinstance(weights[0], list):
            result.matrix[int(q_id)] = MatrixQuestionAnalysis(row_weights=weights)
        else:
            result.matrix[int(q_id)] = MatrixQuestionAnalysis(row_weights=[weights])

    for q_id, weights in raw.get("droplist", {}).items():
        result.droplist[int(q_id)] = DroplistQuestionAnalysis(weights=weights)

    for q_id, answers in raw.get("fill_blank_answers", {}).items():
        result.fill_blank[int(q_id)] = FillBlankQuestionAnalysis(answers=answers)

    return result


class AIProvider(ABC):
    """AI provider 抽象基类。"""

    @abstractmethod
    def analyze_survey(self, questions: List[Dict[str, Any]], context: str = "") -> Dict[str, Any]:
        """
        分析问卷结构，生成填写策略。

        Args:
            questions: 题目列表（来自 platform adapter 的 scrape 结果）
            context: 可选的上下文描述

        Returns:
            标准化的 params 字典（兼容旧接口格式）
        """

    @abstractmethod
    def generate_fill_blank_answers(
        self, questions: List[Dict[str, Any]], count: int = 15, context: str = ""
    ) -> Dict[int, List[str]]:
        """
        为填空题生成多样化的答案。

        Args:
            questions: 题目列表
            count: 每道填空题生成的答案数量
            context: 可选的上下文描述

        Returns:
            {填空题序号: [答案列表]}
        """
