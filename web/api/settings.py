"""设置与系统信息 API 蓝图。"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from flask import Blueprint, request

from config import (
    APP_NAME,
    APP_VERSION,
    APP_DATA_DIR,
    DB_PATH,
    THUMBNAIL_DIR,
    LOG_FILE_PATH,
    COLOR_CATEGORY_NAMES,
    HISTOGRAM_TYPES,
)
from web.errors import ok

bp = Blueprint("settings", __name__, url_prefix="/api/v1")


def _get_hub():
    from flask import current_app
    return current_app.config["service_hub"]


@bp.route("/system/info", methods=["GET"])
def system_info():
    """系统信息。"""
    hub = _get_hub()
    total = hub.db_manager.get_image_count()
    cache_count = hub.thumb_cache.get_cache_count()
    cache_size = hub.thumb_cache.get_cache_size()

    db_size = 0
    try:
        if DB_PATH.exists():
            db_size = DB_PATH.stat().st_size
    except OSError:
        pass

    return ok({
        "app_name": APP_NAME,
        "version": "2.8",
        "author": "ZXTML",
        "platform": sys.platform,
        "python_version": sys.version.split()[0],
        "data_dir": str(APP_DATA_DIR),
        "db_path": str(DB_PATH),
        "db_size": db_size,
        "thumbnail_dir": str(THUMBNAIL_DIR),
        "thumbnail_count": cache_count,
        "thumbnail_size": cache_size,
        "log_path": str(LOG_FILE_PATH),
        "image_count": total,
        "color_categories": COLOR_CATEGORY_NAMES,
        "histogram_types": HISTOGRAM_TYPES,
    })


@bp.route("/system/dirs", methods=["GET"])
def list_dirs():
    """列出指定路径下的子目录（用于目录浏览）。"""
    import os
    path = request.args.get("path", "")

    if not path:
        # 返回根驱动器（Windows）或根目录（Linux/Mac）
        if sys.platform == "win32":
            import string
            drives = []
            for letter in string.ascii_uppercase:
                drive = f"{letter}:\\"
                if os.path.exists(drive):
                    drives.append({"name": f"{letter}:", "path": drive, "is_dir": True})
            return ok({"current": "", "dirs": drives, "parent": ""})
        else:
            path = "/"

    try:
        path = os.path.abspath(path)
        if not os.path.isdir(path):
            return ok({"current": path, "dirs": [], "parent": os.path.dirname(path)})

        entries = []
        for name in os.listdir(path):
            full = os.path.join(path, name)
            if os.path.isdir(full):
                entries.append({"name": name, "path": full, "is_dir": True})

        entries.sort(key=lambda x: x["name"].lower())

        parent = os.path.dirname(path)
        if parent == path:
            parent = ""

        return ok({"current": path, "dirs": entries, "parent": parent})
    except (PermissionError, OSError) as exc:
        return ok({"current": path, "dirs": [], "parent": os.path.dirname(path), "error": str(exc)})


@bp.route("/settings", methods=["GET"])
def get_settings():
    """获取全部设置。"""
    hub = _get_hub()
    return ok({
        "theme": hub.settings_mgr.get_theme(),
        "showcase_config": hub.settings_mgr.get_showcase_config().to_dict(),
    })


@bp.route("/settings/theme", methods=["PUT"])
def set_theme():
    """切换主题。"""
    hub = _get_hub()
    data = request.get_json(silent=True) or {}
    theme = data.get("theme", "gray")
    hub.settings_mgr.set_theme(theme)
    return ok({"theme": theme})


@bp.route("/settings/themes", methods=["GET"])
def list_themes():
    """主题列表。"""
    themes_path = Path(__file__).parent.parent.parent / "resources" / "themes.json"
    try:
        with open(themes_path, "r", encoding="utf-8") as f:
            themes = json.load(f)
        return ok(themes)
    except Exception:
        return ok({})


@bp.route("/system/storage", methods=["GET"])
def storage_info():
    """存储位置信息。"""
    hub = _get_hub()

    db_size = 0
    try:
        if DB_PATH.exists():
            db_size = DB_PATH.stat().st_size
    except OSError:
        pass

    thumb_count, thumb_size = _dir_info(THUMBNAIL_DIR)
    log_size = _file_size(LOG_FILE_PATH)
    total_size = _dir_total_size(APP_DATA_DIR)

    return ok({
        "data_dir": str(APP_DATA_DIR),
        "database": {"path": str(DB_PATH), "size": db_size},
        "thumbnails": {"path": str(THUMBNAIL_DIR), "count": thumb_count, "size": thumb_size},
        "log": {"path": str(LOG_FILE_PATH), "size": log_size},
        "total_size": total_size,
    })


def _file_size(path: Path) -> int:
    try:
        if path.exists():
            return path.stat().st_size
    except OSError:
        pass
    return 0


def _dir_info(path: Path) -> tuple[int, int]:
    if not path.exists():
        return (0, 0)
    total = 0
    count = 0
    for root, _dirs, files in os.walk(str(path)):
        for f in files:
            fp = os.path.join(root, f)
            try:
                total += os.path.getsize(fp)
                count += 1
            except OSError:
                pass
    return (count, total)


def _dir_total_size(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for root, _dirs, files in os.walk(str(path)):
        for f in files:
            fp = os.path.join(root, f)
            try:
                total += os.path.getsize(fp)
            except OSError:
                pass
    return total
