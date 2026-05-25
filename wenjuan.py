"""
CLI entrypoint for local survey analysis and execution.
"""

import argparse
import logging
import sys
import time

import config
from execution.local_executor import LocalExecutor
from services.survey_service import SurveyService
from services.task_service import TaskService
from utils.request_context import new_request_id, set_request_id, setup_logging

DEFAULT_URL = "https://v.wjx.cn/vm/mlfydbY.aspx"
CONTEXT = "大学生网络使用习惯调查"


def main():
    parser = argparse.ArgumentParser(description="问卷星 CLI 填写工具")
    parser.add_argument("--url", default=DEFAULT_URL, help="问卷链接")
    parser.add_argument("--target", type=int, default=config.DEFAULT_TARGET_NUM, help="目标填写份数")
    parser.add_argument("--threads", type=int, default=config.DEFAULT_THREAD_COUNT, help="并发线程数")
    parser.add_argument("--proxy", action="store_true", default=config.USE_PROXY, help="启用代理")
    parser.add_argument("--context", default=CONTEXT, help="问卷背景描述")
    parser.add_argument("--headless", action="store_true", default=config.FILL_HEADLESS, help="无头模式")
    args = parser.parse_args()

    setup_logging()
    rid = new_request_id()
    set_request_id(rid)

    print(f"问卷链接: {args.url}")
    print(f"目标份数: {args.target}，线程数: {args.threads}，代理: {'开启' if args.proxy else '关闭'}")
    print("=" * 50)

    survey_service = SurveyService()
    task_service = TaskService()

    print("正在分析问卷（抓取 + AI 分析）...")
    try:
        task = survey_service.analyze(
            session_id="cli",
            url=args.url,
            context=args.context,
            headless=args.headless,
        )
        print(f"分析完成，共 {len(task.questions)} 题")
    except Exception as exc:
        print(f"分析失败: {exc}")
        sys.exit(1)

    task_service.prepare_execution(
        task.task_id,
        {
            "target_num": args.target,
            "thread_count": args.threads,
            "use_proxy": args.proxy,
            "headless": args.headless,
        },
    )
    task_service.start_execution(task.task_id)

    print("=" * 50)
    print("开始自动填写...")
    start_time = time.time()

    executor = LocalExecutor()
    try:
        result = executor.execute(
            url=args.url,
            params=task.analysis_params,
            fill_blank_texts=task.fill_blank_texts or {},
            target_num=args.target,
            thread_count=args.threads,
            use_proxy=args.proxy,
            headless=args.headless,
        )
        task_service.complete_execution(
            task.task_id,
            completed=result["completed"],
            failed=result["failed"],
        )
    except Exception as exc:
        task_service.fail_execution(task.task_id, str(exc))
        print(f"执行失败: {exc}")
        sys.exit(1)

    elapsed = time.time() - start_time
    task = task_service.get_task(task.task_id)
    print("=" * 50)
    print(f"填写完成，成功 {task.completed} 份，失败 {task.failed} 份，耗时 {elapsed:.1f}s")


if __name__ == "__main__":
    main()
