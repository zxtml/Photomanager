"""扫描任务模块。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from database.models import ImageRecord, ScanResult
from web.services.dto import scan_result_to_dict
from web.tasks.task_base import BaseTask, ProgressCallback
from utils.logger import get_logger

logger = get_logger(__name__)


class ScanTask(BaseTask):
    """目录扫描任务。

    扫描目录 → 计算哈希 → 提取EXIF → 分类 → 入库 → 生成缩略图。
    """

    def __init__(self) -> None:
        super().__init__(name="scan")

    def run(
        self,
        callback: ProgressCallback,
        service_hub: Any,
        *,
        path: str,
        incremental: bool = True,
    ) -> dict[str, Any]:
        hub = service_hub
        db = hub.db_manager

        callback.update(0, f"开始扫描: {path}")

        # 1. 扫描文件
        scan_result, to_process = hub.scanner.scan_folder(path, incremental=incremental)

        if callback.is_cancelled():
            return {"cancelled": True}

        if not to_process:
            callback.update(100, f"扫描完成: 无新文件 (跳过{scan_result.skipped_files}张)")
            return {
                "scan_result": scan_result_to_dict(scan_result),
                "errors": [],
            }

        total = len(to_process)
        callback.update(5, f"扫描到 {total} 个新文件, 开始处理...")

        # 2. 逐文件处理
        new_count = 0
        updated_count = 0
        errors: list[str] = list(scan_result.errors)

        for index, (file_path, file_size, modified_time) in enumerate(to_process):
            if callback.is_cancelled():
                errors.append("扫描被用户取消")
                break

            filename = Path(file_path).name
            pct = 5 + int(index / total * 70)  # 5% → 75%
            callback.update(pct, f"处理文件: {filename} ({index+1}/{total})")

            try:
                # 计算哈希
                file_hash = hub.hash_calc.calculate(file_path)
                if file_hash is None:
                    errors.append(f"哈希计算失败: {file_path}")
                    continue

                # 去重检查
                existing = db.get_image_by_hash(file_hash)
                if existing is not None:
                    if existing.path != file_path:
                        if existing.id is not None:
                            db.update_image_path(existing.id, file_path)
                            updated_count += 1
                    else:
                        if existing.id is not None:
                            db.update_image_fields(existing.id,
                                {"file_size": file_size, "modified_time": modified_time})
                    continue

                # 提取 EXIF
                exif_data = hub.exif_parser.parse(file_path)

                # 获取尺寸
                dimensions = hub.image_loader.get_dimensions(file_path)
                width = dimensions[0] if dimensions else None
                height = dimensions[1] if dimensions else None

                # 颜色分类
                dominant_color = None
                color_category = None
                try:
                    img_cv = hub.image_loader.load_for_thumbnail(file_path)
                    if img_cv is not None:
                        dominant_color, color_category = hub.classifier.classify_color(img_cv)
                except Exception:
                    pass

                # 直方图分类
                histogram_type = None
                try:
                    if img_cv is not None:
                        histogram_type = hub.classifier.classify_histogram(img_cv)
                except Exception:
                    pass

                # 入库
                record = ImageRecord(
                    path=file_path,
                    filename=filename,
                    file_size=file_size,
                    file_hash=file_hash,
                    modified_time=modified_time,
                    iso=exif_data.iso,
                    aperture=exif_data.aperture,
                    shutter_speed=exif_data.shutter_speed,
                    focal_length=exif_data.focal_length,
                    shoot_time=exif_data.shoot_time,
                    camera_model=exif_data.camera_model,
                    lens_model=exif_data.lens_model,
                    width=width,
                    height=height,
                )

                image_id = db.insert_image(record)
                if image_id:
                    new_count += 1
                    # 入库后更新颜色/直方图分类
                    if dominant_color or histogram_type:
                        update_fields = {}
                        if dominant_color:
                            update_fields["dominant_color"] = dominant_color
                        if histogram_type:
                            update_fields["histogram_type"] = histogram_type
                        if update_fields:
                            db.update_image_fields(image_id, update_fields)
                    # 自动提取GPS
                    try:
                        from core.geo_parser import GeoParser
                        geo_parser = GeoParser()
                        gps = geo_parser.parse_gps_from_exif(file_path)
                        if gps:
                            geo_info = geo_parser.reverse_geocode(gps["latitude"], gps["longitude"])
                            db.upsert_geo_location(image_id, geo_info["country"], geo_info["province"], geo_info["city"], gps["latitude"], gps["longitude"])
                    except Exception:
                        pass
                else:
                    errors.append(f"入库失败: {file_path}")

            except Exception as exc:
                errors.append(f"处理失败: {file_path}, {exc}")
                logger.warning("处理文件失败: %s, %s", file_path, exc)

        # 3. 生成缩略图
        callback.update(75, f"处理完成: 新增{new_count}张, 开始生成缩略图...")

        images = db.get_all_images()
        img_count = len(images)
        done = 0
        for img in images:
            if callback.is_cancelled():
                break
            if img.file_hash and img.path:
                try:
                    hub.thumb_gen.get_or_generate(img.file_hash, img.path)
                except Exception:
                    pass
            done += 1
            pct = 75 + int(done / max(img_count, 1) * 25)  # 75% → 100%
            callback.update(pct, f"生成缩略图: {done}/{img_count}")

        # 更新扫描结果
        scan_result.new_files = new_count
        scan_result.updated_files = updated_count

        callback.update(100, f"全部完成: 新增{new_count}张, 更新{updated_count}张")
        return {
            "scan_result": scan_result_to_dict(scan_result),
            "errors": errors[:50],
        }
