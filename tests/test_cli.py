import sys
from types import SimpleNamespace

import wenjuan


def test_cli_headless_flag_flows_through(monkeypatch):
    calls = {}

    class FakeSurveyService:
        def analyze(self, session_id: str, url: str, context: str = "", headless: bool = True):
            calls["analyze_headless"] = headless
            return SimpleNamespace(
                task_id="task_1",
                questions=[{"question_num": 1}],
                analysis_params={},
                fill_blank_texts={},
            )

    class FakeTaskService:
        def prepare_execution(self, task_id, execution_config):
            calls["prepare_execution"] = execution_config

        def start_execution(self, task_id):
            calls["started"] = task_id

        def complete_execution(self, task_id, completed=0, failed=0):
            calls["completed"] = (task_id, completed, failed)

        def fail_execution(self, task_id, error_message):
            calls["failed"] = (task_id, error_message)

        def get_task(self, task_id):
            return SimpleNamespace(completed=1, failed=0)

    class FakeExecutor:
        def execute(
            self,
            url: str,
            params,
            fill_blank_texts,
            target_num: int = 10,
            thread_count: int = 1,
            use_proxy: bool = False,
            headless: bool = False,
        ):
            calls["execute_headless"] = headless
            return {"completed": 1, "failed": 0}

    monkeypatch.setattr(wenjuan, "SurveyService", FakeSurveyService)
    monkeypatch.setattr(wenjuan, "TaskService", FakeTaskService)
    monkeypatch.setattr(wenjuan, "LocalExecutor", FakeExecutor)
    monkeypatch.setattr(sys, "argv", ["wenjuan.py", "--headless"])

    wenjuan.main()

    assert calls["analyze_headless"] is True
    assert calls["prepare_execution"]["headless"] is True
    assert calls["execute_headless"] is True
