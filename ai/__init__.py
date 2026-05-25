"""
AI provider 包。

通过 get_ai_provider() 工厂函数获取 AI provider 实例。
"""

from ai.base import (
    AIProvider,
    AnalysisResult,
    SingleQuestionAnalysis,
    MultipleQuestionAnalysis,
    ScaleQuestionAnalysis,
    MatrixQuestionAnalysis,
    DroplistQuestionAnalysis,
    FillBlankQuestionAnalysis,
    validate_analysis_params,
    parse_raw_to_analysis_result,
)
from ai.openai_provider import OpenAIProvider

import config


def get_ai_provider() -> AIProvider:
    """
    返回 OpenAI-compatible API provider 实例。

    需要配置 AI_BASE_URL, AI_API_KEY, AI_MODEL 环境变量。
    """
    base_url = getattr(config, "AI_BASE_URL", "")
    api_key = getattr(config, "AI_API_KEY", "")
    model = getattr(config, "AI_MODEL", "")
    if not api_key:
        raise RuntimeError("AI_API_KEY 未配置，请在 .env 文件中设置")
    if not model:
        raise RuntimeError("AI_MODEL 未配置，请在 .env 文件中设置")
    return OpenAIProvider(base_url=base_url, api_key=api_key, model=model)


__all__ = [
    "AIProvider",
    "AnalysisResult",
    "SingleQuestionAnalysis",
    "MultipleQuestionAnalysis",
    "ScaleQuestionAnalysis",
    "MatrixQuestionAnalysis",
    "DroplistQuestionAnalysis",
    "FillBlankQuestionAnalysis",
    "validate_analysis_params",
    "parse_raw_to_analysis_result",
    "OpenAIProvider",
    "get_ai_provider",
]
