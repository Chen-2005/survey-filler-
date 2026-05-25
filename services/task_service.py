"""
任务管理服务。

封装任务创建、查询、状态流转等操作。
"""

import logging
from typing import Any, Dict, List, Optional

from storage.task_repository import TaskRecord, TaskRepository, TaskStatus, get_repository

logger = logging.getLogger(__name__)


class TaskService:
    def __init__(self, repository: TaskRepository = None):
        self.repository = repository or get_repository()

    def get_task(self, task_id: str) -> Optional[TaskRecord]:
        return self.repository.get(task_id)

    def get_task_for_session(self, task_id: str, session_id: str) -> Optional[TaskRecord]:
        """Return the task only when it matches the current anonymous owner."""
        task = self.repository.get(task_id)
        if task is None or task.session_id != session_id:
            return None
        return task

    def list_tasks(self, session_id: str) -> List[TaskRecord]:
        return self.repository.list_by_session(session_id)

    def prepare_execution(
        self,
        task_id: str,
        execution_config: Dict[str, Any],
        analysis_params: Optional[Dict[str, Any]] = None,
    ) -> TaskRecord:
        """
        将 analyzed 状态的任务转为 ready_to_run。

        Args:
            task_id: 任务 ID
            execution_config: 执行配置，包含 target_num, thread_count, use_proxy 等
            analysis_params: 用户修改后的分析参数，覆盖 AI 生成的默认值

        Returns:
            更新后的 TaskRecord
        """
        task = self.repository.get(task_id)
        if task is None:
            raise KeyError(f"任务不存在: {task_id}")
        if task.status != TaskStatus.ANALYZED:
            raise ValueError(f"任务状态不是 analyzed，当前: {task.status.value}")

        kwargs = {
            "execution_config": execution_config,
            "target_num": execution_config.get("target_num", 10),
        }
        if analysis_params is not None:
            kwargs["analysis_params"] = analysis_params

        return self.repository.update_status(
            task_id,
            TaskStatus.READY_TO_RUN,
            **kwargs,
        )

    def start_execution(self, task_id: str) -> TaskRecord:
        """将 ready_to_run 状态的任务转为 running。"""
        return self.repository.update_status(task_id, TaskStatus.RUNNING)

    def complete_execution(
        self, task_id: str, completed: int = 0, failed: int = 0
    ) -> TaskRecord:
        """标记任务执行完成。"""
        if failed > 0 and completed == 0:
            return self.repository.update_status(
                task_id,
                TaskStatus.FAILED,
                error_message=f"全部失败，成功 {completed}，失败 {failed}",
                completed=completed,
                failed=failed,
            )
        return self.repository.update_status(
            task_id,
            TaskStatus.SUCCEEDED,
            completed=completed,
            failed=failed,
        )

    def fail_execution(self, task_id: str, error_message: str) -> TaskRecord:
        """标记任务执行失败。"""
        return self.repository.update_status(
            task_id, TaskStatus.FAILED, error_message=error_message
        )

    def cancel_task(self, task_id: str) -> TaskRecord:
        """取消任务。"""
        return self.repository.update_status(task_id, TaskStatus.CANCELED)

    def delete_task(self, task_id: str) -> bool:
        """删除处于终态的任务（succeeded / failed / canceled）。"""
        task = self.repository.get(task_id)
        if task is None:
            raise KeyError(f"任务不存在: {task_id}")
        terminal = {TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELED}
        if task.status not in terminal:
            raise ValueError(f"只能删除终态任务，当前状态: {task.status.value}")
        return self.repository.delete(task_id)
