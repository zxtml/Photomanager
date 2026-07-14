"""展示图 API 蓝图。"""

from __future__ import annotations

import os
from pathlib import Path

from flask import Blueprint, request, send_file

from config import (
    SHOWCASE_ASPECT_RATIOS,
    SHOWCASE_RESOLUTIONS,
    SHOWCASE_DEFAULT_FONT,
    SHOWCASE_DEFAULT_FORMAT,
    SHOWCASE_DEFAULT_BG_COLOR,
)
from core.showcase_config import ShowcaseConfig
from web.errors import ok, APIError
from web.tasks.showcase_task import ShowcaseTask

bp = Blueprint("showcase", __name__, url_prefix="/api/v1/showcase")


def _get_hub():
    from flask import current_app
    return current_app.config["service_hub"]


def _get_task_mgr():
    from flask import current_app
    return current_app.config["task_manager"]


@bp.route("/config", methods=["GET"])
def get_config():
    """获取默认展示图配置。"""
    hub = _get_hub()
    config = hub.settings_mgr.get_showcase_config()
    return ok(config.to_dict())


@bp.route("/config", methods=["PUT"])
def save_config():
    """保存默认展示图配置。"""
    hub = _get_hub()
    data = request.get_json(silent=True) or {}
    config = ShowcaseConfig.from_dict(data)
    hub.settings_mgr.set_showcase_config(config)
    return ok({"saved": True})


@bp.route("/options", methods=["GET"])
def get_options():
    """获取可选项（比例/分辨率/字体等）。"""
    return ok({
        "aspect_ratios": SHOWCASE_ASPECT_RATIOS,
        "resolutions": SHOWCASE_RESOLUTIONS,
        "fonts": ["Microsoft YaHei", "SimHei", "SimSun", "Arial"],
        "formats": ["JPEG", "PNG"],
        "modes": ["bottom", "overlay"],
        "overlay_text_colors": ["white", "black"],
        "overlay_params": [
            {"key": "iso", "label": "ISO"},
            {"key": "aperture", "label": "光圈"},
            {"key": "shutter_speed", "label": "快门"},
            {"key": "focal_length", "label": "焦段"},
            {"key": "lens_model", "label": "镜头"},
            {"key": "camera_model", "label": "相机"},
        ],
        "color_categories": ["黄紫", "黄绿", "蓝绿", "蓝紫", "彩色", "黑白"],
        "histogram_types": ["中长调", "中短调", "暗长调", "暗短调", "亮长调", "亮短调", "U调"],
    })


@bp.route("", methods=["POST"])
def generate_single():
    """单张生成展示图。"""
    hub = _get_hub()
    data = request.get_json(silent=True) or {}

    image_id = data.get("image_id")
    config_dict = data.get("config", {})
    output_dir = data.get("output_dir", str(Path.home() / "Pictures" / "showcase"))

    if not image_id:
        raise APIError("需要 image_id")

    img = hub.db_manager.get_image_by_id(int(image_id))
    if not img:
        raise APIError("图片不存在", 404, 404)
    if not img.path or not os.path.exists(img.path):
        raise APIError("图片文件不存在", 404, 404)

    config = ShowcaseConfig.from_dict(config_dict)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = str(out_dir / f"showcase_{img.filename}")
    config.output_path = out_file

    result = hub.showcase_gen.generate(img, img.path, out_file, config)
    if not result:
        raise APIError("展示图生成失败", 500, 500)

    return ok({"output_path": result, "filename": os.path.basename(result)})


@bp.route("/batch", methods=["POST"])
def generate_batch():
    """批量生成展示图。"""
    data = request.get_json(silent=True) or {}
    image_ids = data.get("image_ids", [])
    output_dir = data.get("output_dir", str(Path.home() / "Pictures" / "showcase"))
    config_dict = data.get("config", {})

    if not image_ids:
        raise APIError("需要 image_ids")

    task_id = _get_task_mgr().submit(
        ShowcaseTask(),
        image_ids=[int(i) for i in image_ids],
        output_dir=output_dir,
        config_dict=config_dict,
    )
    return ok({"task_id": task_id})


@bp.route("/download/<path:filename>", methods=["GET"])
def download_showcase(filename):
    """下载已生成的展示图。"""
    # 在用户指定目录或默认目录中查找
    search_dirs = [
        Path.home() / "Pictures" / "showcase",
        Path.home() / ".photomanager",
    ]
    for d in search_dirs:
        filepath = d / filename
        if filepath.exists():
            return send_file(str(filepath), as_attachment=True)

    raise APIError("文件不存在", 404, 404)
