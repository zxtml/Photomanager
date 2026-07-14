"""异步任务 API 蓝图（含 SSE）。"""

from __future__ import annotations

import json
import time

from flask import Blueprint, Response, stream_with_context

from web.errors import ok, APIError

bp = Blueprint("tasks", __name__, url_prefix="/api/v1/tasks")


def _get_task_mgr():
    from flask import current_app
    return current_app.config["task_manager"]


@bp.route("", methods=["GET"])
def list_tasks():
    """所有任务列表。"""
    return ok(_get_task_mgr().get_all_tasks())


@bp.route("/<task_id>", methods=["GET"])
def get_task(task_id):
    """查询单个任务状态。"""
    status = _get_task_mgr().get_status(task_id)
    if not status:
        raise APIError("任务不存在", 404, 404)
    return ok(status)


@bp.route("/<task_id>/cancel", methods=["POST"])
def cancel_task(task_id):
    """取消任务。"""
    if not _get_task_mgr().cancel(task_id):
        raise APIError("任务不存在", 404, 404)
    return ok({"cancelled": True})


@bp.route("/<task_id>/events", methods=["GET"])
def task_events(task_id):
    """SSE 流：实时推送任务进度。

    前端使用 EventSource 订阅此端点。
    """
    mgr = _get_task_mgr()

    def generate():
        last_progress = -1
        last_state = ""
        while True:
            status = mgr.get_status(task_id)
            if not status:
                yield f"event: error\ndata: {json.dumps({'error': '任务不存在'})}\n\n"
                break

            # 只在状态变化时推送
            if status["progress"] != last_progress or status["state"] != last_state:
                last_progress = status["progress"]
                last_state = status["state"]
                yield f"data: {json.dumps(status)}\n\n"

            # 终态退出
            if status["state"] in ("done", "failed", "cancelled"):
                yield f"event: {status['state']}\ndata: {json.dumps(status)}\n\n"
                break

            time.sleep(0.5)

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
