"""
问卷分析服务。

封装"解析问卷 → AI 分析 → 生成填空答案"的完整流程。
"""

import logging
from typing import Any, Dict, List, Tuple

from ai import get_ai_provider
from platforms import get_adapter_for_url, get_supported_platforms
from storage.task_repository import TaskRecord, TaskRepository, TaskStatus, get_repository

logger = logging.getLogger(__name__)


class SurveyService:
    def __init__(self, repository: TaskRepository = None):
        self.repository = repository or get_repository()

    def analyze(
        self, session_id: str, url: str, context: str = "", headless: bool = True
    ) -> TaskRecord:
        """
        分析问卷并创建任务记录。

        流程：校验平台 → 抓取问卷 → AI 分析 → 生成填空答案 → 创建任务

        Returns:
            status=analyzed 的 TaskRecord

        Raises:
            ValueError: 平台不支持或 URL 无效
            RuntimeError: 抓取或 AI 分析失败
        """
        adapter = get_adapter_for_url(url)
        platform = adapter.platform_id

        task = self.repository.create(
            session_id=session_id,
            platform=platform,
            url=url,
            context=context,
        )

        try:
            questions = adapter.scrape(url, headless=headless)
            self.repository.update_fields(
                task.task_id, questions=questions
            )

            provider = get_ai_provider()
            params = provider.analyze_survey(questions, context=context)

            fill_blank_texts: Dict[int, List[str]] = {}
            fill_blank_qs = [q for q in questions if q["type_name"] == "fill_blank"]
            if fill_blank_qs:
                fill_blank_texts = provider.generate_fill_blank_answers(
                    questions, count=15, context=context
                )

            self.repository.update_status(
                task.task_id,
                TaskStatus.ANALYZED,
                analysis_params=params,
                fill_blank_texts=fill_blank_texts,
            )

            task = self.repository.get(task.task_id)
            return task

        except Exception as e:
            logger.exception("问卷分析失败")
            try:
                self.repository.update_status(
                    task.task_id, TaskStatus.FAILED, error_message=str(e)
                )
            except (KeyError, ValueError):
                pass
            raise
