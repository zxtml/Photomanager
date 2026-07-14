"""虚拟文件夹 API 蓝图。"""

from __future__ import annotations

from flask import Blueprint, request

from web.errors import ok, APIError
from web.services.dto import folder_to_dict, image_to_dict

bp = Blueprint("folders", __name__, url_prefix="/api/v1/folders")


def _get_hub():
    from flask import current_app
    return current_app.config["service_hub"]


@bp.route("", methods=["GET"])
def list_folders():
    """所有虚拟文件夹。"""
    hub = _get_hub()
    folders = hub.folder_manager.get_all_folders()
    result = []
    for f in folders:
        count = hub.folder_manager.get_folder_image_count(f.id)
        result.append(folder_to_dict(f, count))
    return ok(result)


@bp.route("", methods=["POST"])
def create_folder():
    """创建文件夹。"""
    hub = _get_hub()
    data = request.get_json(silent=True) or {}
    name = data.get("name", "").strip()
    if not name:
        raise APIError("文件夹名不能为空")
    folder_id = hub.folder_manager.create_folder(name)
    if folder_id is None:
        raise APIError("创建失败")
    return ok({"id": folder_id, "name": name})


@bp.route("/<int:folder_id>", methods=["DELETE"])
def delete_folder(folder_id):
    """删除文件夹。"""
    hub = _get_hub()
    hub.folder_manager.delete_folder(folder_id)
    return ok({"deleted": folder_id})


@bp.route("/<int:folder_id>/images", methods=["GET"])
def folder_images(folder_id):
    """文件夹内图片。"""
    hub = _get_hub()
    images = hub.folder_manager.get_folder_images(folder_id)
    return ok({
        "images": [image_to_dict(img) for img in images],
        "total": len(images),
    })


@bp.route("/<int:folder_id>/images", methods=["POST"])
def add_to_folder(folder_id):
    """加入图片到文件夹。"""
    hub = _get_hub()
    data = request.get_json(silent=True) or {}
    image_ids = data.get("image_ids", [])
    added = 0
    for iid in image_ids:
        if hub.folder_manager.add_image_to_folder(folder_id, iid):
            added += 1
    return ok({"added": added})


@bp.route("/<int:folder_id>/images/<int:image_id>", methods=["DELETE"])
def remove_from_folder(folder_id, image_id):
    """从文件夹移除图片。"""
    hub = _get_hub()
    hub.folder_manager.remove_image_from_folder(folder_id, image_id)
    return ok({"removed": True})
