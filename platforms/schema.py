"""
问卷题目标准 schema 定义。

所有平台适配器输出统一的题目结构，保证下游模块（ai_analyzer、filler）无需感知平台差异。
"""

from typing import Any, Dict, List, Optional, TypedDict


class MatrixData(TypedDict):
    rows: List[str]
    columns: List[str]


class Question(TypedDict, total=False):
    question_num: int          # 题目序号（从 1 开始）
    type: str                  # 平台原始题型编码
    type_name: str             # 统一题型名：fill_blank/single/multiple/scale/matrix/droplist/slider/reorder
    title: str                 # 题目标题
    options: List[str]         # 选项列表（single/multiple/scale/droplist/reorder）
    matrix: MatrixData         # 矩阵题行列信息
    platform: str              # 来源平台标识（wjx/tencent）
