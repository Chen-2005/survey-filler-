"""
直连 OpenAI-compatible API 的 AI provider。

通过 openai SDK 或 requests 调用任意 OpenAI-compatible 端点。
"""

import json
import re
import logging
from difflib import SequenceMatcher
from typing import Any, Dict, List

import requests

from ai.base import AIProvider, validate_analysis_params

logger = logging.getLogger(__name__)


def _extract_json(text: str) -> Any:
    """从 AI 回复中提取 JSON 数据。"""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    for start_char, end_char in [("{", "}"), ("[", "]")]:
        start = text.find(start_char)
        if start == -1:
            continue
        depth = 0
        for i in range(start, len(text)):
            if text[i] == start_char:
                depth += 1
            elif text[i] == end_char:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except json.JSONDecodeError:
                        break
    return None


def _deduplicate_answers(answers: List[str], threshold: float = 0.75) -> List[str]:
    """Remove exact duplicates and highly similar answers.

    Short answers (<=4 chars) are only checked for exact duplicates,
    not similarity — since "无" and "没有" are both valid dismissive answers.
    """
    if not answers:
        return answers
    unique = [answers[0].strip()]
    for ans in answers[1:]:
        ans_stripped = ans.strip()
        is_dup = False
        for existing in unique:
            if ans_stripped == existing:
                is_dup = True
                break
            # Skip similarity check for short answers
            if len(ans_stripped) <= 4 or len(existing) <= 4:
                continue
            ratio = SequenceMatcher(None, ans_stripped, existing).ratio()
            if ratio >= threshold:
                is_dup = True
                break
        if not is_dup:
            unique.append(ans_stripped)
    return unique


class OpenAIProvider(AIProvider):
    """直连 OpenAI-compatible API 的 provider。"""

    def __init__(self, base_url: str, api_key: str, model: str, timeout: int = 300):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def _call_api(self, prompt: str) -> str:
        """调用 OpenAI-compatible chat completions API。"""
        if not self.api_key:
            raise RuntimeError("AI_API_KEY 未配置，请在环境变量或 .env 文件中设置")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.7,
        }

        try:
            resp = requests.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )
        except requests.exceptions.Timeout:
            raise TimeoutError(f"AI API 请求超时（{self.timeout}s），请检查服务是否正常: {self.base_url}")
        except requests.exceptions.ConnectionError:
            raise RuntimeError(f"无法连接 AI API，请检查地址是否正确: {self.base_url}")

        if resp.status_code == 401:
            raise RuntimeError("AI API 鉴权失败（401），请检查 AI_API_KEY 是否正确")

        try:
            resp.raise_for_status()
        except requests.exceptions.HTTPError as e:
            raise RuntimeError(f"AI API 返回异常 ({resp.status_code}): {e}")

        try:
            data = resp.json()
        except ValueError:
            raise ValueError(f"AI API 返回内容不是合法 JSON:\n{resp.text[:500]}")

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as e:
            raise ValueError(f"AI API 返回结构异常: {e}, 原始响应: {data}")

        return content

    def analyze_survey(self, questions: List[Dict[str, Any]], context: str = "") -> Dict[str, Any]:
        survey_desc = []
        for q in questions:
            desc = f"第{q['question_num']}题 [{q['type_name']}] {q['title']}"
            if q.get("options"):
                desc += f"\n  选项: {q['options']}"
            if q.get("matrix"):
                desc += f"\n  行: {q['matrix']['rows']}"
                desc += f"\n  列: {q['matrix']['columns']}"
            survey_desc.append(desc)

        survey_text = "\n".join(survey_desc)

        prompt = f"""你是一个问卷分析助手。请分析以下问卷的每道题目，为每道题生成合理的填写概率分布。

问卷内容：
{survey_text}

{f"背景信息：{context}" if context else ""}

请按以下 JSON 格式返回，不要包含其他内容：

```json
{{
  "single": {{
    "1": [权重列表, 与选项数一致],
    "2": [权重列表]
  }},
  "multiple": {{
    "1": [各选项被选中的百分比概率, 0-100],
    "2": [...]
  }},
  "scale": {{
    "1": [权重列表],
    "2": [权重列表]
  }},
  "matrix": {{
    "1": [权重列表, 与列数一致],
    "2": [权重列表]
  }},
  "droplist": {{
    "1": [权重列表],
    "2": [权重列表]
  }},
  "reorder": {{}},
  "slider": {{}},
  "fill_blank": {{}},
  "date": {{}},
  "address": {{}}
}}
```

规则：
1. single/scale/matrix/droplist 的值是权重列表，会被归一化为概率。设为 -1 表示完全随机。
2. multiple 的值是每个选项被选中的百分比概率（0-100），不是权重。
3. 矩阵题(matrix)的每个子行都需要独立的权重配置。
4. 概率分布要合理自然，不要全部平均分配，也不要极端偏向某一选项。
5. 注意：single、multiple 等键下的数字键是按该题型的出现顺序编号（从1开始），不是问卷的原始题号。
6. date 和 address 题型不需要权重，返回空对象即可，由系统自动生成。
7. 只返回 JSON，不要有其他文字。"""

        response = self._call_api(prompt)
        result = _extract_json(response)

        if result is None:
            raise ValueError(f"AI 返回的内容无法解析为 JSON:\n{response}")

        errors = validate_analysis_params(result, questions)
        if errors:
            raise ValueError(f"AI 返回的分析结果格式不合法: {'; '.join(errors)}")

        return result

    def generate_fill_blank_answers(
        self, questions: List[Dict[str, Any]], count: int = 15, context: str = ""
    ) -> Dict[int, List[str]]:
        fill_blank_qs = [q for q in questions if q["type_name"] == "fill_blank"]
        if not fill_blank_qs:
            return {}

        q_desc = "\n".join([f"- 第{q['question_num']}题: {q['title']}" for q in fill_blank_qs])

        prompt = f"""你是一个问卷填写助手。请为以下填空题生成多样化的回答。

填空题目：
{q_desc}

{f"背景信息：{context}" if context else ""}

要求：
1. 每道题生成 {count} 条回答
2. 回答要自然、口语化，像真实大学生写的
3. 认真回答之间必须用完全不同的文字表达，即使意思相近，措辞、句式、用词也要有明显差异
4. 从不同角度切入：比如个人感受、具体经历、他人影响、未来规划、客观分析等
5. 长度要有变化：有的短（5-15字），有的中等（20-50字），有的长（60-100字）
6. 模拟不认真填写的情况：约20%-30%的回答用简短敷衍的方式，如"无"、"没有"、"不清楚"、"随便"、"不知道"、"还好"、"一般"、"没什么"、"不太清楚"、"没想法"等，这些简短回答之间允许意思相近
7. 检查生成的每条认真回答，确保没有与其他认真回答使用相同的句子或短语

请按以下 JSON 格式返回：

```json
{{
  "1": ["答案1", "答案2", "答案3", ...],
  "2": ["答案1", "答案2", ...]
}}
```

键是填空题的序号（按出现顺序从1开始编号）。只返回 JSON。"""

        response = self._call_api(prompt)
        result = _extract_json(response)

        if result is None:
            raise ValueError(f"AI 返回的内容无法解析为 JSON:\n{response}")

        return {int(k): _deduplicate_answers(v) for k, v in result.items()}
