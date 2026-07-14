"""数据传输对象（DTO）模块。

将 database.models 中的 dataclass 序列化为 JSON 可传输的字典。
"""

from __future__ import annotations

from typing import Any

from database.models import (
    ImageRecord,
    Tag,
    VirtualFolder,
    ScanHistory,
    EXIFData,
    ScanResult,
    RelinkResult,
)


def image_to_dict(img: ImageRecord) -> dict[str, Any]:
    """将 ImageRecord 序列化为字典。

    Args:
        img: 图片记录。

    Returns:
        JSON 可序列化的字典。
    """
    return {
        "id": img.id,
        "path": img.path,
        "filename": img.filename,
        "file_size": img.file_size,
        "file_hash": img.file_hash,
        "modified_time": img.modified_time,
        "iso": img.iso,
        "aperture": img.aperture,
        "shutter_speed": img.shutter_speed,
        "focal_length": img.focal_length,
        "lens_model": img.lens_model,
        "camera_model": img.camera_model,
        "shoot_time": img.shoot_time,
        "width": img.width,
        "height": img.height,
        "dominant_color": img.dominant_color,
        "histogram_type": img.histogram_type,
        "is_favorite": img.is_favorite,
    }


def tag_to_dict(tag: Tag) -> dict[str, Any]:
    """将 Tag 序列化为字典。"""
    return {
        "id": tag.id,
        "name": tag.name,
        "is_custom": tag.is_custom,
    }


def folder_to_dict(folder: VirtualFolder, image_count: int = 0) -> dict[str, Any]:
    """将 VirtualFolder 序列化为字典。"""
    return {
        "id": folder.id,
        "name": folder.name,
        "type": folder.type,
        "image_count": image_count,
    }


def scan_history_to_dict(history: ScanHistory) -> dict[str, Any]:
    """将 ScanHistory 序列化为字典。"""
    return {
        "id": history.id,
        "path": history.path,
        "scan_time": history.scan_time,
        "status": history.status,
        "file_count": history.file_count,
    }


def exif_to_dict(exif: EXIFData) -> dict[str, Any]:
    """将 EXIFData 序列化为字典。"""
    return {
        "iso": exif.iso,
        "aperture": exif.aperture,
        "shutter_speed": exif.shutter_speed,
        "focal_length": exif.focal_length,
        "lens_model": exif.lens_model,
        "camera_model": exif.camera_model,
        "shoot_time": exif.shoot_time,
    }


def scan_result_to_dict(result: ScanResult) -> dict[str, Any]:
    """将 ScanResult 序列化为字典。"""
    return {
        "total_files": result.total_files,
        "new_files": result.new_files,
        "updated_files": result.updated_files,
        "skipped_files": result.skipped_files,
        "errors": result.errors,
    }


def relink_result_to_dict(result: RelinkResult) -> dict[str, Any]:
    """将 RelinkResult 序列化为字典。"""
    return {
        "total_checked": result.total_checked,
        "fixed": result.fixed,
        "still_missing": result.still_missing,
        "errors": result.errors,
        "fixed_records": result.fixed_records,
        "missing_records": result.missing_records,
    }
