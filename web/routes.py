"""
Flask API routes with anonymous task ownership.
"""

import logging
import threading
import traceback
import uuid

from flask import Blueprint, jsonify, make_response, request

import config
from execution.local_executor import LocalExecutor
from platforms import get_adapter_for_url, get_supported_platforms
from services.survey_service import SurveyService
from services.task_service import TaskService
from storage.task_repository import TaskRecord, TaskStatus

logger = logging.getLogger(__name__)


def create_blueprint(
    survey_service: SurveyService,
    task_service: TaskService,
) -> Blueprint:
    bp = Blueprint("api", __name__)
    executor = LocalExecutor()

    @bp.route("/api/surveys/analyze", methods=["POST"])
    def analyze_survey():
        data = request.json or {}
        url = data.get("url", "").strip()
        context = data.get("context", "").strip()
        owner_id = _get_owner_id()

        if not url:
            return _jsonify_with_owner({"error": "请输入问卷链接"}, owner_id, 400)

        try:
            get_adapter_for_url(url)
        except ValueError:
            platforms = ", ".join(get_supported_platforms())
            return _jsonify_with_owner(
                {"error": f"不支持的问卷平台，当前支持: {platforms}"},
                owner_id,
                400,
            )

        try:
            task = survey_service.analyze(
                session_id=owner_id,
                url=url,
                context=context,
                headless=config.SCRAPE_HEADLESS,
            )
            return _jsonify_with_owner(
                {
                    "success": True,
                    "task_id": task.task_id,
                    "questions": task.questions,
                    "params": task.analysis_params,
                    "fill_blank_texts": (
                        {str(k): v for k, v in task.fill_blank_texts.items()}
                        if task.fill_blank_texts
                        else {}
                    ),
                },
                owner_id,
            )
        except Exception as exc:
            traceback.print_exc()
            return _jsonify_with_owner({"error": str(exc)}, owner_id, 500)

    @bp.route("/api/tasks", methods=["POST"])
    def create_task():
        data = request.json or {}
        task_id = data.get("task_id", "").strip()
        owner_id = _get_owner_id()

        if not task_id:
            return _jsonify_with_owner({"error": "缺少 task_id"}, owner_id, 400)

        task = _get_owned_task(task_service, task_id, owner_id)
        if task is None:
            return _jsonify_with_owner({"error": "任务不存在"}, owner_id, 404)

        execution_config = {
            "target_num": int(data.get("target_num", config.DEFAULT_TARGET_NUM)),
            "thread_count": int(data.get("thread_count", config.DEFAULT_THREAD_COUNT)),
            "use_proxy": data.get("use_proxy", False),
            "proxy_url": data.get("proxy_url", "").strip(),
            "delay_min": float(data.get("delay_min", config.DELAY_MIN)),
            "delay_max": float(data.get("delay_max", config.DELAY_MAX)),
            "headless": data.get("headless", config.FILL_HEADLESS),
        }
        analysis_params = data.get("analysis_params")

        try:
            task = task_service.prepare_execution(task_id, execution_config, analysis_params=analysis_params)
            return _jsonify_with_owner({"success": True, "task": task.to_dict()}, owner_id)
        except KeyError as exc:
            return _jsonify_with_owner({"error": str(exc)}, owner_id, 404)
        except ValueError as exc:
            return _jsonify_with_owner({"error": str(exc)}, owner_id, 400)

    @bp.route("/api/tasks/<task_id>", methods=["GET"])
    def get_task(task_id):
        owner_id = _get_owner_id()
        task = _get_owned_task(task_service, task_id, owner_id)
        if task is None:
            return _jsonify_with_owner({"error": "任务不存在"}, owner_id, 404)
        return _jsonify_with_owner(task.to_dict(), owner_id)

    @bp.route("/api/tasks/<task_id>/run", methods=["POST"])
    def run_task(task_id):
        owner_id = _get_owner_id()
        task = _get_owned_task(task_service, task_id, owner_id)
        if task is None:
            return _jsonify_with_owner({"error": "任务不存在"}, owner_id, 404)

        if task.status != TaskStatus.READY_TO_RUN:
            return _jsonify_with_owner(
                {"error": f"任务状态不是 ready_to_run，当前: {task.status.value}"},
                owner_id,
                400,
            )

        try:
            task_service.start_execution(task_id)
        except ValueError as exc:
            return _jsonify_with_owner({"error": str(exc)}, owner_id, 400)

        def stop_checker() -> bool:
            current = task_service.get_task(task_id)
            return current is None or current.status == TaskStatus.CANCELED

        def on_progress(completed: int, failed: int):
            task_service.repository.update_fields(task_id, completed=completed, failed=failed)

        def _run():
            try:
                current_task = task_service.get_task(task_id)
                cfg = current_task.execution_config or {}
                result = executor.execute(
                    url=current_task.url,
                    params=current_task.analysis_params,
                    fill_blank_texts=current_task.fill_blank_texts or {},
                    target_num=cfg.get("target_num", config.DEFAULT_TARGET_NUM),
                    thread_count=cfg.get("thread_count", config.DEFAULT_THREAD_COUNT),
                    use_proxy=cfg.get("use_proxy", False),
                    proxy_url=cfg.get("proxy_url", ""),
                    delay_min=cfg.get("delay_min", config.DELAY_MIN),
                    delay_max=cfg.get("delay_max", config.DELAY_MAX),
                    headless=cfg.get("headless", config.FILL_HEADLESS),
                    stop_checker=stop_checker,
                    on_progress=on_progress,
                )
                latest = task_service.get_task(task_id)
                if latest is None or latest.status == TaskStatus.CANCELED:
                    return
                task_service.complete_execution(
                    task_id,
                    completed=result["completed"],
                    failed=result["failed"],
                )
            except Exception as exc:
                latest = task_service.get_task(task_id)
                if latest is None or latest.status == TaskStatus.CANCELED:
                    return
                logger.exception("任务执行失败")
                task_service.fail_execution(task_id, str(exc))

        threading.Thread(target=_run, daemon=True).start()
        return _jsonify_with_owner({"success": True, "task_id": task_id}, owner_id)

    @bp.route("/api/tasks/<task_id>/cancel", methods=["POST"])
    def cancel_task(task_id):
        owner_id = _get_owner_id()
        task = _get_owned_task(task_service, task_id, owner_id)
        if task is None:
            return _jsonify_with_owner({"error": "任务不存在"}, owner_id, 404)

        try:
            task = task_service.cancel_task(task_id)
            return _jsonify_with_owner({"success": True, "task": task.to_dict()}, owner_id)
        except ValueError as exc:
            return _jsonify_with_owner({"error": str(exc)}, owner_id, 400)

    @bp.route("/api/tasks/<task_id>", methods=["DELETE"])
    def delete_task(task_id):
        owner_id = _get_owner_id()
        task = _get_owned_task(task_service, task_id, owner_id)
        if task is None:
            return _jsonify_with_owner({"error": "任务不存在"}, owner_id, 404)

        try:
            task_service.delete_task(task_id)
            return _jsonify_with_owner({"success": True}, owner_id)
        except ValueError as exc:
            return _jsonify_with_owner({"error": str(exc)}, owner_id, 400)

    @bp.route("/api/platforms", methods=["GET"])
    def list_platforms():
        return jsonify({"platforms": get_supported_platforms()})

    @bp.route("/api/analyze", methods=["POST"])
    def legacy_analyze():
        return analyze_survey()

    @bp.route("/api/start", methods=["POST"])
    def legacy_start():
        data = request.json or {}
        url = data.get("url", "").strip()
        params = data.get("params", {})
        fill_blank_texts = data.get("fill_blank_texts", {})
        target_num = int(data.get("target_num", config.DEFAULT_TARGET_NUM))
        thread_count = int(data.get("thread_count", config.DEFAULT_THREAD_COUNT))
        use_proxy = data.get("use_proxy", False)
        proxy_url = data.get("proxy_url", "")
        delay_min = float(data.get("delay_min", config.DELAY_MIN))
        delay_max = float(data.get("delay_max", config.DELAY_MAX))
        headless = data.get("headless", config.FILL_HEADLESS)
        owner_id = _get_owner_id()

        if not url:
            return _jsonify_with_owner({"error": "请输入问卷链接"}, owner_id, 400)

        try:
            adapter = get_adapter_for_url(url)
        except ValueError:
            platforms = ", ".join(get_supported_platforms())
            return _jsonify_with_owner(
                {"error": f"不支持的问卷平台，当前支持: {platforms}"},
                owner_id,
                400,
            )

        task = survey_service.repository.create(
            session_id=owner_id,
            platform=adapter.platform_id,
            url=url,
        )
        survey_service.repository.update_status(
            task.task_id,
            TaskStatus.ANALYZED,
            analysis_params=params,
            fill_blank_texts={int(k): v for k, v in fill_blank_texts.items()},
        )
        task_service.prepare_execution(
            task.task_id,
            {
                "target_num": target_num,
                "thread_count": thread_count,
                "use_proxy": use_proxy,
                "headless": headless,
            },
        )
        task_service.start_execution(task.task_id)

        def stop_checker() -> bool:
            current = task_service.get_task(task.task_id)
            return current is None or current.status == TaskStatus.CANCELED

        def on_progress(completed: int, failed: int):
            task_service.repository.update_fields(task.task_id, completed=completed, failed=failed)

        def _run():
            try:
                result = executor.execute(
                    url=url,
                    params=params,
                    fill_blank_texts={int(k): v for k, v in fill_blank_texts.items()},
                    target_num=target_num,
                    thread_count=thread_count,
                    use_proxy=use_proxy,
                    proxy_url=proxy_url,
                    delay_min=delay_min,
                    delay_max=delay_max,
                    headless=headless,
                    stop_checker=stop_checker,
                    on_progress=on_progress,
                )
                latest = task_service.get_task(task.task_id)
                if latest is None or latest.status == TaskStatus.CANCELED:
                    return
                task_service.complete_execution(
                    task.task_id,
                    completed=result["completed"],
                    failed=result["failed"],
                )
            except Exception as exc:
                latest = task_service.get_task(task.task_id)
                if latest is None or latest.status == TaskStatus.CANCELED:
                    return
                logger.exception("任务执行失败")
                task_service.fail_execution(task.task_id, str(exc))

        threading.Thread(target=_run, daemon=True).start()
        return _jsonify_with_owner({"success": True, "task_id": task.task_id}, owner_id)

    @bp.route("/api/status/<task_id>", methods=["GET"])
    def legacy_status(task_id):
        return get_task(task_id)

    return bp


def _get_owner_id() -> str:
    owner_id = request.headers.get("X-Session-Id", "")
    if not owner_id:
        owner_id = request.cookies.get("session_id", "")
    if not owner_id:
        owner_id = f"anon_{uuid.uuid4().hex[:12]}"
    return owner_id


def _get_owned_task(task_service: TaskService, task_id: str, owner_id: str) -> TaskRecord | None:
    return task_service.get_task_for_session(task_id, owner_id)


def _jsonify_with_owner(payload, owner_id: str, status_code: int = 200):
    response = make_response(jsonify(payload), status_code)
    response.set_cookie("session_id", owner_id, httponly=True, samesite="Lax")
    return response
