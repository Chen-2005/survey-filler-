from flask import Flask

from services.task_service import TaskService
from storage.task_repository import TaskRepository, TaskStatus
from web.routes import create_blueprint


class StubSurveyService:
    def __init__(self, repository: TaskRepository):
        self.repository = repository

    def analyze(self, session_id: str, url: str, context: str = "", headless: bool = True):
        task = self.repository.create(session_id=session_id, platform="wjx", url=url, context=context)
        self.repository.update_fields(
            task.task_id,
            questions=[{"question_num": 1, "type_name": "single", "title": "Q1", "options": ["A", "B"]}],
        )
        self.repository.update_status(
            task.task_id,
            TaskStatus.ANALYZED,
            analysis_params={"single": {}, "multiple": {}, "scale": {}, "matrix": {}, "droplist": {}, "reorder": {}, "slider": {}, "fill_blank": {}, "date": {}, "address": {}},
            fill_blank_texts={},
        )
        return self.repository.get(task.task_id)


def create_test_client():
    repo = TaskRepository()
    survey_service = StubSurveyService(repo)
    task_service = TaskService(repository=repo)
    app = Flask(__name__)
    app.register_blueprint(create_blueprint(survey_service, task_service))
    return app.test_client(), repo, task_service


def test_analyze_sets_anonymous_ownership_cookie():
    client, _, _ = create_test_client()

    response = client.post("/api/surveys/analyze", json={"url": "https://v.wjx.cn/vm/test.aspx"})

    assert response.status_code == 200
    assert "session_id=" in response.headers["Set-Cookie"]


def test_get_task_requires_same_anonymous_owner():
    client, repo, _ = create_test_client()
    task = repo.create(session_id="owner", platform="wjx", url="https://v.wjx.cn/vm/test.aspx")
    repo.update_status(task.task_id, TaskStatus.ANALYZED, analysis_params={}, fill_blank_texts={})

    owner_response = client.get(f"/api/tasks/{task.task_id}", headers={"X-Session-Id": "owner"})
    other_response = client.get(f"/api/tasks/{task.task_id}", headers={"X-Session-Id": "other"})

    assert owner_response.status_code == 200
    assert other_response.status_code == 404


def test_create_task_requires_same_anonymous_owner():
    client, repo, _ = create_test_client()
    task = repo.create(session_id="owner", platform="wjx", url="https://v.wjx.cn/vm/test.aspx")
    repo.update_status(task.task_id, TaskStatus.ANALYZED, analysis_params={}, fill_blank_texts={})

    owner_response = client.post(
        "/api/tasks",
        json={"task_id": task.task_id},
        headers={"X-Session-Id": "owner"},
    )
    other_response = client.post(
        "/api/tasks",
        json={"task_id": task.task_id},
        headers={"X-Session-Id": "other"},
    )

    assert owner_response.status_code == 200
    assert other_response.status_code == 404


def test_legacy_start_rejects_unsupported_url():
    client, _, _ = create_test_client()

    response = client.post("/api/start", json={"url": "https://example.com/form"})

    assert response.status_code == 400


def test_cancel_task_requires_same_anonymous_owner():
    client, repo, _ = create_test_client()
    task = repo.create(session_id="owner", platform="wjx", url="https://v.wjx.cn/vm/test.aspx")
    repo.update_status(task.task_id, TaskStatus.ANALYZED, analysis_params={}, fill_blank_texts={})
    repo.update_status(task.task_id, TaskStatus.READY_TO_RUN)
    repo.update_status(task.task_id, TaskStatus.RUNNING)

    owner_response = client.post(f"/api/tasks/{task.task_id}/cancel", headers={"X-Session-Id": "owner"})
    other_response = client.post(f"/api/tasks/{task.task_id}/cancel", headers={"X-Session-Id": "other"})

    assert owner_response.status_code == 200
    assert other_response.status_code == 404


def test_cannot_cancel_completed_task():
    client, repo, _ = create_test_client()
    task = repo.create(session_id="owner", platform="wjx", url="https://v.wjx.cn/vm/test.aspx")
    repo.update_status(task.task_id, TaskStatus.ANALYZED, analysis_params={}, fill_blank_texts={})
    repo.update_status(task.task_id, TaskStatus.READY_TO_RUN)
    repo.update_status(task.task_id, TaskStatus.RUNNING)
    repo.update_status(task.task_id, TaskStatus.SUCCEEDED)

    response = client.post(f"/api/tasks/{task.task_id}/cancel", headers={"X-Session-Id": "owner"})

    assert response.status_code == 400


def test_owner_can_delete_terminal_task():
    client, repo, _ = create_test_client()
    task = repo.create(session_id="owner", platform="wjx", url="https://v.wjx.cn/vm/test.aspx")
    repo.update_status(task.task_id, TaskStatus.ANALYZED, analysis_params={}, fill_blank_texts={})
    repo.update_status(task.task_id, TaskStatus.READY_TO_RUN)
    repo.update_status(task.task_id, TaskStatus.RUNNING)
    repo.update_status(task.task_id, TaskStatus.SUCCEEDED)

    response = client.delete(f"/api/tasks/{task.task_id}", headers={"X-Session-Id": "owner"})

    assert response.status_code == 200
    assert response.get_json()["success"] is True
    assert repo.get(task.task_id) is None


def test_other_owner_cannot_delete_task():
    client, repo, _ = create_test_client()
    task = repo.create(session_id="owner", platform="wjx", url="https://v.wjx.cn/vm/test.aspx")
    repo.update_status(task.task_id, TaskStatus.ANALYZED, analysis_params={}, fill_blank_texts={})
    repo.update_status(task.task_id, TaskStatus.READY_TO_RUN)
    repo.update_status(task.task_id, TaskStatus.RUNNING)
    repo.update_status(task.task_id, TaskStatus.FAILED, error_message="crash")

    response = client.delete(f"/api/tasks/{task.task_id}", headers={"X-Session-Id": "other"})

    assert response.status_code == 404
    assert repo.get(task.task_id) is not None


def test_cannot_delete_running_task():
    client, repo, _ = create_test_client()
    task = repo.create(session_id="owner", platform="wjx", url="https://v.wjx.cn/vm/test.aspx")
    repo.update_status(task.task_id, TaskStatus.ANALYZED, analysis_params={}, fill_blank_texts={})
    repo.update_status(task.task_id, TaskStatus.READY_TO_RUN)
    repo.update_status(task.task_id, TaskStatus.RUNNING)

    response = client.delete(f"/api/tasks/{task.task_id}", headers={"X-Session-Id": "owner"})

    assert response.status_code == 400
    assert repo.get(task.task_id) is not None
