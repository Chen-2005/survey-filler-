"""
In-memory task storage and task status transitions.
"""

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional


class TaskStatus(str, Enum):
    PENDING = "pending"
    ANALYZED = "analyzed"
    READY_TO_RUN = "ready_to_run"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELED = "canceled"


_VALID_TRANSITIONS: Dict[TaskStatus, set] = {
    TaskStatus.PENDING: {TaskStatus.ANALYZED, TaskStatus.FAILED},
    TaskStatus.ANALYZED: {TaskStatus.READY_TO_RUN, TaskStatus.FAILED, TaskStatus.CANCELED},
    TaskStatus.READY_TO_RUN: {TaskStatus.RUNNING, TaskStatus.CANCELED},
    TaskStatus.RUNNING: {TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELED},
    TaskStatus.SUCCEEDED: set(),
    TaskStatus.FAILED: set(),
    TaskStatus.CANCELED: set(),
}


@dataclass
class TaskRecord:
    task_id: str
    session_id: str
    platform: str
    status: TaskStatus = TaskStatus.PENDING
    url: str = ""
    context: str = ""
    questions: List[Dict[str, Any]] = field(default_factory=list)
    analysis_params: Optional[Dict[str, Any]] = None
    fill_blank_texts: Optional[Dict[int, List[str]]] = None
    execution_config: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    completed: int = 0
    failed: int = 0
    target_num: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    user_id: Optional[str] = None  # Reserved for future account ownership.

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "session_id": self.session_id,
            "platform": self.platform,
            "status": self.status.value,
            "url": self.url,
            "context": self.context,
            "questions": self.questions,
            "analysis_params": self.analysis_params,
            "fill_blank_texts": {str(k): v for k, v in self.fill_blank_texts.items()} if self.fill_blank_texts else None,
            "execution_config": self.execution_config,
            "error_message": self.error_message,
            "completed": self.completed,
            "failed": self.failed,
            "target_num": self.target_num,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "user_id": self.user_id,
        }


class TaskRepository:
    """Thread-safe in-memory task storage."""

    def __init__(self):
        self._tasks: Dict[str, TaskRecord] = {}
        self._lock = threading.Lock()

    def create(self, session_id: str, platform: str = "", url: str = "", context: str = "") -> TaskRecord:
        """Create a task bound to the current anonymous ownership marker."""
        with self._lock:
            task_id = f"task_{uuid.uuid4().hex[:12]}"
            record = TaskRecord(
                task_id=task_id,
                session_id=session_id,
                platform=platform,
                url=url,
                context=context,
            )
            self._tasks[task_id] = record
            return record

    def get(self, task_id: str) -> Optional[TaskRecord]:
        return self._tasks.get(task_id)

    def update_status(self, task_id: str, target_status: TaskStatus, **kwargs) -> TaskRecord:
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None:
                raise KeyError(f"任务不存在: {task_id}")

            allowed = _VALID_TRANSITIONS.get(record.status, set())
            if target_status not in allowed:
                raise ValueError(f"非法状态转换: {record.status.value} -> {target_status.value}")

            record.status = target_status
            record.updated_at = datetime.now(timezone.utc).isoformat()

            for key, value in kwargs.items():
                if hasattr(record, key):
                    setattr(record, key, value)

            return record

    def update_fields(self, task_id: str, **kwargs) -> TaskRecord:
        """Update task fields without changing the task status."""
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None:
                raise KeyError(f"任务不存在: {task_id}")

            for key, value in kwargs.items():
                if hasattr(record, key):
                    setattr(record, key, value)

            record.updated_at = datetime.now(timezone.utc).isoformat()
            return record

    def list_by_session(self, session_id: str) -> List[TaskRecord]:
        """List tasks that belong to the same anonymous ownership marker."""
        return [record for record in self._tasks.values() if record.session_id == session_id]

    def delete(self, task_id: str) -> bool:
        with self._lock:
            return self._tasks.pop(task_id, None) is not None


_repository = TaskRepository()


def get_repository() -> TaskRepository:
    return _repository
