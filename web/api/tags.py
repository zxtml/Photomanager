"""标签 API 蓝图。"""

from __future__ import annotations

from flask import Blueprint, request

from web.errors import ok, APIError
from web.services.dto import tag_to_dict

bp = Blueprint("tags", __name__, url_prefix="/api/v1/tags")


def _get_hub():
    from flask import current_app
    return current_app.config["service_hub"]


@bp.route("", methods=["GET"])
def list_tags():
    """所有标签。"""
    hub = _get_hub()
    tags = hub.tag_manager.get_all_tags()
    result = []
    for tag in tags:
        d = tag_to_dict(tag)
        d["image_count"] = len(hub.db_manager.get_images_by_tag(tag.id))
        result.append(d)
    return ok(result)


@bp.route("", methods=["POST"])
def create_tag():
    """创建标签。"""
    hub = _get_hub()
    data = request.get_json(silent=True) or {}
    name = data.get("name", "").strip()
    if not name:
        raise APIError("标签名不能为空")
    tag_id = hub.tag_manager.create_tag(name)
    if tag_id is None:
        raise APIError("标签已存在")
    return ok({"id": tag_id, "name": name})


@bp.route("/<int:tag_id>", methods=["DELETE"])
def delete_tag(tag_id):
    """删除标签。"""
    hub = _get_hub()
    hub.tag_manager.delete_tag(tag_id)
    return ok({"deleted": tag_id})


@bp.route("/<int:tag_id>/images", methods=["GET"])
def tag_images(tag_id):
    """标签下的图片。"""
    hub = _get_hub()
    images = hub.db_manager.get_images_by_tag(tag_id)
    from web.services.dto import image_to_dict
    return ok({
        "images": [image_to_dict(img) for img in images],
        "total": len(images),
    })
