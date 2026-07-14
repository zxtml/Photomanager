"""图片相关 API 蓝图。"""

from __future__ import annotations

import os
from pathlib import Path

from flask import Blueprint, request, send_file, jsonify

from config import THUMBNAIL_DIR
from web.errors import ok, APIError
from web.services.dto import image_to_dict, tag_to_dict

bp = Blueprint("images", __name__, url_prefix="/api/v1/images")


def _get_hub():
    from flask import current_app
    return current_app.config["service_hub"]


def _get_task_mgr():
    from flask import current_app
    return current_app.config["task_manager"]


@bp.route("", methods=["GET"])
def list_images():
    """图片列表（分页+筛选+排序）。"""
    hub = _get_hub()
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("page_size", 60))
    favorite = request.args.get("favorite")
    tag_id = request.args.get("tag_id", type=int)
    folder_id = request.args.get("folder_id", type=int)
    color = request.args.get("color")
    histogram = request.args.get("histogram")
    time_prefix = request.args.get("time_prefix")
    sort = request.args.get("sort", "shoot_time_desc")
    missing = request.args.get("missing")
    untagged = request.args.get("untagged")
    geo_country = request.args.get("geo_country")
    geo_province = request.args.get("geo_province")
    geo_city = request.args.get("geo_city")

    # 获取基础列表
    if favorite:
        images = hub.db_manager.get_favorite_images()
    elif tag_id:
        images = hub.db_manager.get_images_by_tag(tag_id)
    elif folder_id:
        images = hub.db_manager.get_folder_images(folder_id)
    elif color:
        images = hub.db_manager.get_images_by_color_category(color)
    elif histogram:
        images = hub.db_manager.get_images_by_histogram_type(histogram)
    elif time_prefix:
        images = hub.db_manager.get_images_by_time_prefix(time_prefix)
    elif missing:
        images = hub.db_manager.get_missing_path_images()
    elif untagged:
        all_imgs = hub.db_manager.get_all_images()
        images = [img for img in all_imgs if img.id and not hub.tag_manager.get_image_tags(img.id)]
    elif geo_country or geo_province or geo_city:
        images = hub.db_manager.get_images_by_geo(geo_country, geo_province, geo_city)
    else:
        images = hub.db_manager.get_all_images()

    # 排序
    if sort == "shoot_time_desc":
        images.sort(key=lambda x: x.shoot_time or "", reverse=True)
    elif sort == "shoot_time_asc":
        images.sort(key=lambda x: x.shoot_time or "")
    elif sort == "file_size_desc":
        images.sort(key=lambda x: x.file_size, reverse=True)
    elif sort == "filename":
        images.sort(key=lambda x: x.filename)

    total = len(images)
    start = (page - 1) * page_size
    end = start + page_size
    page_images = images[start:end]

    return ok({
        "images": [image_to_dict(img) for img in page_images],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
    })


@bp.route("/search", methods=["GET"])
def search_images():
    """搜索图片。"""
    hub = _get_hub()
    q = request.args.get("q", "")
    if not q:
        return ok({"images": [], "total": 0})
    images = hub.db_manager.search_images(q)
    return ok({
        "images": [image_to_dict(img) for img in images],
        "total": len(images),
    })


@bp.route("/<int:image_id>", methods=["GET"])
def get_image(image_id):
    """图片详情。"""
    hub = _get_hub()
    img = hub.db_manager.get_image_by_id(image_id)
    if not img:
        raise APIError("图片不存在", 404, 404)
    tags = hub.db_manager.get_image_tags(image_id)
    data = image_to_dict(img)
    data["tags"] = [tag_to_dict(t) for t in tags]
    return ok(data)


@bp.route("/<int:image_id>/thumbnail", methods=["GET"])
def get_thumbnail(image_id):
    """获取缩略图。"""
    hub = _get_hub()
    img = hub.db_manager.get_image_by_id(image_id)
    if not img:
        raise APIError("图片不存在", 404, 404)

    # 尝试从缓存获取
    if img.file_hash:
        cache_path = hub.thumb_cache.get(img.file_hash)
        if cache_path and os.path.exists(cache_path):
            return send_file(cache_path, mimetype="image/jpeg")

    # 生成缩略图
    if img.file_hash and img.path and os.path.exists(img.path):
        result = hub.thumb_gen.get_or_generate(img.file_hash, img.path)
        if result and os.path.exists(result):
            return send_file(result, mimetype="image/jpeg")

    raise APIError("缩略图不可用", 404, 404)


@bp.route("/<int:image_id>/preview", methods=["GET"])
def get_preview(image_id):
    """获取预览图（中等尺寸）。"""
    hub = _get_hub()
    img = hub.db_manager.get_image_by_id(image_id)
    if not img:
        raise APIError("图片不存在", 404, 404)
    if not img.path or not os.path.exists(img.path):
        raise APIError("文件不存在", 404, 404)

    try:
        pil_img = hub.image_loader.load_thumbnail(img.path, (800, 800))
        import io
        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", quality=85)
        buf.seek(0)
        return send_file(buf, mimetype="image/jpeg")
    except Exception as exc:
        raise APIError(f"预览图生成失败: {exc}", 500, 500)


@bp.route("/<int:image_id>", methods=["PATCH"])
def update_image(image_id):
    """更新图片字段（喜爱等）。"""
    hub = _get_hub()
    img = hub.db_manager.get_image_by_id(image_id)
    if not img:
        raise APIError("图片不存在", 404, 404)

    data = request.get_json(silent=True) or {}
    fields: dict = {}

    if "is_favorite" in data:
        hub.db_manager.set_favorite(image_id, bool(data["is_favorite"]))
    if "shoot_time" in data:
        fields["shoot_time"] = data["shoot_time"]
    if "dominant_color" in data:
        fields["dominant_color"] = data["dominant_color"]
    if "histogram_type" in data:
        fields["histogram_type"] = data["histogram_type"]

    if fields:
        hub.db_manager.update_image_fields(image_id, fields)

    return ok({"id": image_id})


@bp.route("/<int:image_id>", methods=["DELETE"])
def delete_image(image_id):
    """删除图片索引（不删文件）。"""
    hub = _get_hub()
    img = hub.db_manager.get_image_by_id(image_id)
    if not img:
        raise APIError("图片不存在", 404, 404)

    if img.file_hash:
        try:
            hub.thumb_cache.delete(img.file_hash)
        except Exception:
            pass

    hub.db_manager.delete_image(image_id)
    return ok({"deleted": image_id})


@bp.route("/batch", methods=["DELETE"])
def delete_images_batch():
    """批量删除图片索引（不删文件）。

    请求体 JSON::
        {"image_ids": [1, 2, 3]}
    """
    hub = _get_hub()
    data = request.get_json(silent=True) or {}
    image_ids = data.get("image_ids", [])

    if not image_ids:
        raise APIError("image_ids 不能为空")

    if not isinstance(image_ids, list):
        raise APIError("image_ids 必须是列表")

    # 清理缩略图缓存
    for img_id in image_ids:
        img = hub.db_manager.get_image_by_id(int(img_id))
        if img and img.file_hash:
            try:
                hub.thumb_cache.delete(img.file_hash)
            except Exception:
                pass

    deleted = hub.db_manager.delete_images_batch([int(i) for i in image_ids])
    return ok({"deleted": deleted, "total": len(image_ids)})


@bp.route("/duplicates", methods=["GET"])
def detect_duplicates():
    """检测磁盘上的重复照片。

    查询参数:
        scan_dir: 扫描目录路径（默认使用已索引图片的父目录集合）。

    返回::
        {
            "groups": [
                {"hash": "...", "files": [...], "size": 12345},
                ...
            ],
            "total_groups": N,
            "total_duplicates": M,
        }
    """
    hub = _get_hub()

    from core.duplicate_detector import DuplicateDetector

    scan_dir = request.args.get("scan_dir", "")

    if scan_dir:
        scan_dirs = [scan_dir]
    else:
        # 默认：从已索引图片路径中提取所有唯一父目录
        all_images = hub.db_manager.get_all_images()
        parent_dirs: set[str] = set()
        for img in all_images:
            if img.path:
                parent = os.path.dirname(img.path)
                if parent and os.path.isdir(parent):
                    parent_dirs.add(parent)
        scan_dirs = list(parent_dirs)

    if not scan_dirs:
        return ok({
            "groups": [],
            "total_groups": 0,
            "total_duplicates": 0,
        })

    detector = DuplicateDetector(hub.hash_calc)
    groups = detector.detect_duplicates(scan_dirs)

    # 为每个文件查找对应的数据库 image_id（用于缩略图展示）
    for group in groups:
        enriched_files: list[dict] = []
        for file_path in group["files"]:
            img = hub.db_manager.get_image_by_path(file_path)
            enriched_files.append({
                "path": file_path,
                "image_id": img.id if img else None,
            })
        group["files"] = enriched_files

    total_dupes = sum(len(g["files"]) for g in groups)
    return ok({
        "groups": groups,
        "total_groups": len(groups),
        "total_duplicates": total_dupes,
    })


@bp.route("/<int:image_id>/histogram", methods=["GET"])
def get_histogram(image_id):
    """获取图片直方图分类信息。"""
    hub = _get_hub()
    img = hub.db_manager.get_image_by_id(image_id)
    if not img:
        raise APIError("图片不存在", 404, 404)

    hist_type = img.histogram_type or "未分类"

    # 如果有文件路径，计算直方图数据
    hist_data = None
    if img.path and os.path.exists(img.path):
        try:
            import cv2
            import numpy as np
            gray = cv2.imdecode(np.fromfile(img.path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            if gray is not None:
                hist = cv2.calcHist([gray], [0], None, [256], [0, 256])
                hist_data = [int(h[0]) for h in hist]
                mean_val = float(np.mean(gray))
                std_val = float(np.std(gray))
        except Exception:
            pass

    return ok({
        "histogram_type": hist_type,
        "histogram_data": hist_data,
        "mean": mean_val if hist_data else None,
        "std": std_val if hist_data else None,
    })


@bp.route("/<int:image_id>/color", methods=["GET"])
def get_color(image_id):
    """获取图片颜色分类信息。"""
    hub = _get_hub()
    img = hub.db_manager.get_image_by_id(image_id)
    if not img:
        raise APIError("图片不存在", 404, 404)

    color = img.dominant_color or "未分类"
    return ok({"dominant_color": color})


@bp.route("/<int:image_id>/tags", methods=["POST"])
def add_tag(image_id):
    """为图片添加标签。"""
    hub = _get_hub()
    data = request.get_json(silent=True) or {}

    if "tag_id" in data:
        hub.db_manager.add_image_tag(image_id, int(data["tag_id"]))
    elif "tag_name" in data:
        hub.tag_manager.add_tag_to_image_by_name(image_id, data["tag_name"])
    else:
        raise APIError("需要 tag_id 或 tag_name")

    return ok({"image_id": image_id})


@bp.route("/<int:image_id>/tags/<int:tag_id>", methods=["DELETE"])
def remove_tag(image_id, tag_id):
    """移除图片标签。"""
    hub = _get_hub()
    hub.db_manager.remove_image_tag(image_id, tag_id)
    return ok({"removed": True})


@bp.route("/<int:image_id>/open-folder", methods=["GET"])
def open_folder(image_id):
    """获取文件所在目录路径（供前端打开文件管理器）。"""
    hub = _get_hub()
    img = hub.db_manager.get_image_by_id(image_id)
    if not img or not img.path:
        raise APIError("图片不存在", 404, 404)
    return ok({
        "file_path": img.path,
        "folder": str(Path(img.path).parent),
    })
