"""
Service 层单元测试。

覆盖 TaskRepository 状态机、TaskService、SurveyService 基本逻辑。
"""

import pytest
from storage.task_repository import TaskRepository, TaskStatus, TaskRecord
from services.task_service import TaskService


class TestTaskStatusTransitions:
    """测试状态机的合法/非法转换。"""

    def setup_method(self):
        self.repo = TaskRepository()
        self.task = self.repo.create(session_id="test", platform="wjx", url="http://example.com")

    def test_initial_status_is_pending(self):
        assert self.task.status == TaskStatus.PENDING

    def test_pending_to_analyzed(self):
        self.repo.update_status(self.task.task_id, TaskStatus.ANALYZED)
        task = self.repo.get(self.task.task_id)
        assert task.status == TaskStatus.ANALYZED

    def test_pending_to_failed(self):
        self.repo.update_status(self.task.task_id, TaskStatus.FAILED, error_message="test error")
        task = self.repo.get(self.task.task_id)
        assert task.status == TaskStatus.FAILED
        assert task.error_message == "test error"

    def test_pending_to_running_is_invalid(self):
        with pytest.raises(ValueError, match="非法状态转换"):
            self.repo.update_status(self.task.task_id, TaskStatus.RUNNING)

    def test_analyzed_to_ready_to_run(self):
        self.repo.update_status(self.task.task_id, TaskStatus.ANALYZED)
        self.repo.update_status(self.task.task_id, TaskStatus.READY_TO_RUN)
        task = self.repo.get(self.task.task_id)
        assert task.status == TaskStatus.READY_TO_RUN

    def test_ready_to_run_to_running(self):
        self.repo.update_status(self.task.task_id, TaskStatus.ANALYZED)
        self.repo.update_status(self.task.task_id, TaskStatus.READY_TO_RUN)
        self.repo.update_status(self.task.task_id, TaskStatus.RUNNING)
        task = self.repo.get(self.task.task_id)
        assert task.status == TaskStatus.RUNNING

    def test_running_to_succeeded(self):
        self.repo.update_status(self.task.task_id, TaskStatus.ANALYZED)
        self.repo.update_status(self.task.task_id, TaskStatus.READY_TO_RUN)
        self.repo.update_status(self.task.task_id, TaskStatus.RUNNING)
        self.repo.update_status(self.task.task_id, TaskStatus.SUCCEEDED, completed=10)
        task = self.repo.get(self.task.task_id)
        assert task.status == TaskStatus.SUCCEEDED
        assert task.completed == 10

    def test_running_to_failed(self):
        self.repo.update_status(self.task.task_id, TaskStatus.ANALYZED)
        self.repo.update_status(self.task.task_id, TaskStatus.READY_TO_RUN)
        self.repo.update_status(self.task.task_id, TaskStatus.RUNNING)
        self.repo.update_status(self.task.task_id, TaskStatus.FAILED, error_message="crash")
        task = self.repo.get(self.task.task_id)
        assert task.status == TaskStatus.FAILED

    def test_succeeded_cannot_transition(self):
        self.repo.update_status(self.task.task_id, TaskStatus.ANALYZED)
        self.repo.update_status(self.task.task_id, TaskStatus.READY_TO_RUN)
        self.repo.update_status(self.task.task_id, TaskStatus.RUNNING)
        self.repo.update_status(self.task.task_id, TaskStatus.SUCCEEDED)
        with pytest.raises(ValueError, match="非法状态转换"):
            self.repo.update_status(self.task.task_id, TaskStatus.RUNNING)

    def test_nonexistent_task_raises(self):
        with pytest.raises(KeyError):
            self.repo.update_status("nonexistent", TaskStatus.ANALYZED)


class TestTaskRepository:
    def setup_method(self):
        self.repo = TaskRepository()

    def test_create_returns_unique_ids(self):
        t1 = self.repo.create(session_id="s1")
        t2 = self.repo.create(session_id="s1")
        assert t1.task_id != t2.task_id

    def test_list_by_anonymous_owner(self):
        self.repo.create(session_id="s1")
        self.repo.create(session_id="s1")
        self.repo.create(session_id="s2")
        assert len(self.repo.list_by_session("s1")) == 2
        assert len(self.repo.list_by_session("s2")) == 1

    def test_delete(self):
        t = self.repo.create(session_id="s1")
        assert self.repo.delete(t.task_id) is True
        assert self.repo.get(t.task_id) is None
        assert self.repo.delete("nonexistent") is False

    def test_update_fields(self):
        t = self.repo.create(session_id="s1")
        self.repo.update_fields(t.task_id, platform="wjx", url="http://new.com")
        updated = self.repo.get(t.task_id)
        assert updated.platform == "wjx"
        assert updated.url == "http://new.com"


class TestTaskService:
    def setup_method(self):
        self.repo = TaskRepository()
        self.service = TaskService(repository=self.repo)
        self.task = self.repo.create(session_id="test", platform="wjx")
        self.repo.update_status(self.task.task_id, TaskStatus.ANALYZED)

    def test_get_task(self):
        task = self.service.get_task(self.task.task_id)
        assert task is not None
        assert task.status == TaskStatus.ANALYZED

    def test_get_nonexistent_returns_none(self):
        assert self.service.get_task("nonexistent") is None

    def test_get_task_for_anonymous_owner(self):
        task = self.service.get_task_for_session(self.task.task_id, "test")
        assert task is not None
        assert task.task_id == self.task.task_id

    def test_get_task_for_anonymous_owner_rejects_other_owner(self):
        assert self.service.get_task_for_session(self.task.task_id, "other") is None

    def test_prepare_execution(self):
        task = self.service.prepare_execution(
            self.task.task_id,
            {"target_num": 5, "thread_count": 1, "use_proxy": False},
        )
        assert task.status == TaskStatus.READY_TO_RUN
        assert task.execution_config["target_num"] == 5

    def test_prepare_execution_wrong_status(self):
        repo = TaskRepository()
        svc = TaskService(repository=repo)
        t = repo.create(session_id="test")
        with pytest.raises(ValueError, match="不是 analyzed"):
            svc.prepare_execution(t.task_id, {})

    def test_start_execution(self):
        self.service.prepare_execution(self.task.task_id, {})
        task = self.service.start_execution(self.task.task_id)
        assert task.status == TaskStatus.RUNNING

    def test_complete_execution(self):
        self.service.prepare_execution(self.task.task_id, {})
        self.service.start_execution(self.task.task_id)
        task = self.service.complete_execution(self.task.task_id, completed=10, failed=2)
        assert task.status == TaskStatus.SUCCEEDED
        assert task.completed == 10
        assert task.failed == 2

    def test_fail_execution(self):
        self.service.prepare_execution(self.task.task_id, {})
        self.service.start_execution(self.task.task_id)
        task = self.service.fail_execution(self.task.task_id, "timeout")
        assert task.status == TaskStatus.FAILED
        assert task.error_message == "timeout"

    def test_cancel_task(self):
        task = self.service.cancel_task(self.task.task_id)
        assert task.status == TaskStatus.CANCELED

    def test_cancel_running_task(self):
        self.service.prepare_execution(self.task.task_id, {})
        self.service.start_execution(self.task.task_id)
        task = self.service.cancel_task(self.task.task_id)
        assert task.status == TaskStatus.CANCELED

    def test_cannot_cancel_succeeded_task(self):
        self.service.prepare_execution(self.task.task_id, {})
        self.service.start_execution(self.task.task_id)
        self.service.complete_execution(self.task.task_id, completed=1, failed=0)
        with pytest.raises(ValueError):
            self.service.cancel_task(self.task.task_id)

    def test_list_tasks(self):
        tasks = self.service.list_tasks("test")
        assert len(tasks) >= 1

    def test_delete_succeeded_task(self):
        self.service.prepare_execution(self.task.task_id, {})
        self.service.start_execution(self.task.task_id)
        self.service.complete_execution(self.task.task_id, completed=1, failed=0)
        assert self.service.delete_task(self.task.task_id) is True
        assert self.service.get_task(self.task.task_id) is None

    def test_delete_failed_task(self):
        self.service.prepare_execution(self.task.task_id, {})
        self.service.start_execution(self.task.task_id)
        self.service.fail_execution(self.task.task_id, "crash")
        assert self.service.delete_task(self.task.task_id) is True
        assert self.service.get_task(self.task.task_id) is None

    def test_delete_canceled_task(self):
        self.service.cancel_task(self.task.task_id)
        assert self.service.delete_task(self.task.task_id) is True
        assert self.service.get_task(self.task.task_id) is None

    def test_cannot_delete_running_task(self):
        self.service.prepare_execution(self.task.task_id, {})
        self.service.start_execution(self.task.task_id)
        with pytest.raises(ValueError, match="只能删除终态任务"):
            self.service.delete_task(self.task.task_id)

    def test_cannot_delete_analyzed_task(self):
        with pytest.raises(ValueError, match="只能删除终态任务"):
            self.service.delete_task(self.task.task_id)

    def test_delete_nonexistent_task(self):
        with pytest.raises(KeyError):
            self.service.delete_task("nonexistent")
