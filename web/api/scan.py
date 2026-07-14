"""扫描与重链 API 蓝图。"""

from __future__ import annotations

from flask import Blueprint, request

from web.errors import ok, APIError
from web.services.dto import scan_history_to_dict
from web.tasks.scan_task import ScanTask
from web.tasks.relink_task import RelinkTask

bp = Blueprint("scan", __name__, url_prefix="/api/v1")


def _get_hub():
    from flask import current_app
    return current_app.config["service_hub"]


def _get_task_mgr():
    from flask import current_app
    return current_app.config["task_manager"]


@bp.route("/scan", methods=["POST"])
def start_scan():
    """启动扫描。"""
    data = request.get_json(silent=True) or {}
    path = data.get("path", "").strip()
    incremental = data.get("incremental", True)

    if not path:
        raise APIError("扫描路径不能为空")

    import os
    if not os.path.isdir(path):
        raise APIError(f"路径不存在: {path}")

    task_id = _get_task_mgr().submit(
        ScanTask(), path=path, incremental=incremental
    )
    return ok({"task_id": task_id})


@bp.route("/scan/history", methods=["GET"])
def scan_history():
    """扫描历史。"""
    hub = _get_hub()
    history = hub.db_manager.get_scan_history(limit=50)
    return ok([scan_history_to_dict(h) for h in history])


@bp.route("/relink", methods=["POST"])
def start_relink():
    """启动重链。"""
    data = request.get_json(silent=True) or {}
    search_dirs = data.get("search_dirs", [])

    task_id = _get_task_mgr().submit(
        RelinkTask(), search_dirs=search_dirs
    )
    return ok({"task_id": task_id})


@bp.route("/relink/missing", methods=["GET"])
def missing_files():
    """查询缺失文件列表。"""
    hub = _get_hub()
    missing = hub.relinker.check_missing()
    from web.services.dto import image_to_dict
    return ok({
        "images": [image_to_dict(img) for img in missing],
        "total": len(missing),
    })
