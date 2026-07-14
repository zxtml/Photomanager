"""分类 API 蓝图。"""

from __future__ import annotations

from flask import Blueprint, request

from web.errors import ok, APIError
from web.services.dto import image_to_dict
from web.tasks.classify_task import ClassifyTask

bp = Blueprint("classify", __name__, url_prefix="/api/v1")


def _get_hub():
    from flask import current_app
    return current_app.config["service_hub"]


def _get_task_mgr():
    from flask import current_app
    return current_app.config["task_manager"]


@bp.route("/classify", methods=["GET"])
def classify_groups():
    """分类分组。

    Query: dimension=time/size/color/histogram&granularity=month
    """
    hub = _get_hub()
    dimension = request.args.get("dimension", "time")
    granularity = request.args.get("granularity", "month")

    images = hub.db_manager.get_all_images()

    if dimension == "time":
        groups = hub.classifier.classify_by_time(images, granularity)
    elif dimension == "size":
        groups = hub.classifier.classify_by_size(images)
    elif dimension == "color":
        groups = hub.classifier.classify_by_color(images)
    elif dimension == "histogram":
        groups = hub.classifier.classify_by_histogram(images)
    else:
        raise APIError(f"不支持的分类维度: {dimension}")

    result = {}
    for key, imgs in groups.items():
        result[key] = [image_to_dict(img) for img in imgs]

    return ok({"dimension": dimension, "groups": result})


@bp.route("/classify/reclassify", methods=["POST"])
def reclassify():
    """重新分类。"""
    data = request.get_json(silent=True) or {}
    image_ids = data.get("image_ids")
    options = data.get("options", {"color": True, "histogram": True})

    task_id = _get_task_mgr().submit(
        ClassifyTask(), image_ids=image_ids, options=options
    )
    return ok({"task_id": task_id})


@bp.route("/classify/status", methods=["GET"])
def classify_status():
    """检测分类状态。"""
    hub = _get_hub()
    images = hub.db_manager.get_all_images()
    total = len(images)
    has_histogram = sum(1 for img in images if img.histogram_type)
    has_color = sum(1 for img in images if img.dominant_color)

    return ok({
        "total": total,
        "histogram": {"generated": has_histogram, "missing": total - has_histogram},
        "color": {"generated": has_color, "missing": total - has_color},
    })


@bp.route("/regenerate", methods=["POST"])
def regenerate():
    """重新生成（缩略图/颜色/直方图）。"""
    data = request.get_json(silent=True) or {}
    image_ids = data.get("image_ids")
    options = data.get("options", {"thumb": True, "color": False, "histogram": False})

    if options.get("thumb") and not (options.get("color") or options.get("histogram")):
        from web.tasks.thumbnail_task import ThumbnailTask
        task_id = _get_task_mgr().submit(
            ThumbnailTask(), image_ids=image_ids
        )
    else:
        classify_opts = {
            "color": options.get("color", False),
            "histogram": options.get("histogram", False),
        }
        task_id = _get_task_mgr().submit(
            ClassifyTask(), image_ids=image_ids, options=classify_opts
        )

    return ok({"task_id": task_id})


@bp.route("/fix-missing-time", methods=["POST"])
def fix_missing_time():
    """修复缺失拍摄时间。"""
    hub = _get_hub()
    images = hub.db_manager.get_images_with_null_shoot_time()
    if not images:
        return ok({"fixed": 0, "total": 0})

    from core.exif_parser import EXIFParser
    parser = EXIFParser()
    fixed = 0

    for img in images:
        if img.id is None or not img.path:
            continue
        try:
            exif_data = parser.parse(img.path)
            if exif_data.shoot_time:
                hub.db_manager.update_image_fields(
                    img.id, {"shoot_time": exif_data.shoot_time}
                )
                fixed += 1
        except Exception:
            pass

    return ok({"fixed": fixed, "total": len(images)})
