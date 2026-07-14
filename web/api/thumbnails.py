"""缩略图与缓存管理 API 蓝图。"""

from __future__ import annotations

from flask import Blueprint, request

from web.errors import ok
from web.tasks.thumbnail_task import ThumbnailTask

bp = Blueprint("thumbnails", __name__, url_prefix="/api/v1/thumbnails")


def _get_hub():
    from flask import current_app
    return current_app.config["service_hub"]


def _get_task_mgr():
    from flask import current_app
    return current_app.config["task_manager"]


@bp.route("/stats", methods=["GET"])
def cache_stats():
    """缓存统计。"""
    hub = _get_hub()
    count = hub.thumb_cache.get_cache_count()
    size = hub.thumb_cache.get_cache_size()
    return ok({
        "count": count,
        "size_bytes": size,
        "size_display": _format_size(size),
    })


@bp.route("/cache", methods=["DELETE"])
def clear_cache():
    """清空缓存。"""
    hub = _get_hub()
    deleted = hub.thumb_cache.clear_all()
    return ok({"deleted": deleted})


@bp.route("/cleanup", methods=["POST"])
def cleanup_lru():
    """LRU 清理。"""
    hub = _get_hub()
    max_mb = int(request.args.get("max_mb", 500))
    deleted = hub.thumb_cache.cleanup_lru(max_mb)
    return ok({"deleted": deleted})


@bp.route("/generate", methods=["POST"])
def generate_thumbnails():
    """批量生成未缓存缩略图。"""
    data = request.get_json(silent=True) or {}
    image_ids = data.get("image_ids")

    task_id = _get_task_mgr().submit(
        ThumbnailTask(), image_ids=image_ids
    )
    return ok({"task_id": task_id})


def _format_size(size_bytes: int) -> str:
    """格式化文件大小。"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"
