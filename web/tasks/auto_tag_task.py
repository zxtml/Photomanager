"""自动打标任务模块。"""

from __future__ import annotations

from typing import Any

from web.tasks.task_base import BaseTask, ProgressCallback
from utils.logger import get_logger

logger = get_logger(__name__)


class AutoTagTask(BaseTask):
    """自动打标任务。

    跳过已有标签或已自动打标的图片，对剩余图片进行五层分析。
    """

    def __init__(self) -> None:
        super().__init__(name="auto_tag")

    def run(
        self,
        callback: ProgressCallback,
        service_hub: Any,
        **kwargs: Any,
    ) -> dict[str, Any]:
        hub = service_hub
        db = hub.db_manager
        tag_mgr = hub.tag_manager

        images = db.get_all_images()
        total = len(images)

        callback.update(0, f"正在加载AI模型（YOLO/CLIP/MediaPipe）...")

        from core.image_analyzer import ImageAnalyzer, AUTO_TAGS

        analyzer = ImageAnalyzer()

        callback.update(1, f"模型加载完成，开始分析 {total} 张图片...")

        # 确保标签存在
        tag_map = {}
        for tag_name in AUTO_TAGS:
            tag = tag_mgr.get_tag_by_name(tag_name)
            if tag is None:
                new_id = tag_mgr.create_tag(tag_name)
                if new_id:
                    tag_map[tag_name] = new_id
            elif tag.id is not None:
                tag_map[tag_name] = tag.id

        processed = 0
        tagged = 0
        skipped = 0

        for img in images:
            if not img.path or not img.id:
                processed += 1
                continue

            # 跳过已有标签或已自动标注过的图片
            existing_tags = tag_mgr.get_image_tags(img.id)
            existing_candidates = db.get_tag_candidates(img.id)
            if existing_tags or existing_candidates:
                skipped += 1
                processed += 1
                pct = int(processed / total * 100) if total else 100
                callback.update(pct, f"自动打标: {processed}/{total} (跳过{skipped})")
                continue

            # 获取缩略图
            thumb_path = None
            if hasattr(hub, "thumb_cache") and img.file_hash:
                thumb_path = hub.thumb_cache.get(img.file_hash)

            exif_data = {
                "iso": img.iso,
                "aperture": img.aperture,
                "shutter_speed": img.shutter_speed,
                "focal_length": img.focal_length,
            }

            try:
                result = analyzer.auto_tag_detailed(img.path, thumb_path, exif_data)
                final_tags = result.get("final_tags", [])
                candidates = result.get("candidates", [])

                if candidates:
                    db.save_tag_candidates(img.id, candidates)

                if final_tags:
                    for tag_name in final_tags:
                        tag_id = tag_map.get(tag_name)
                        if tag_id:
                            tag_mgr.add_tag_to_image(img.id, tag_id)
                    tagged += 1
            except Exception as exc:
                logger.debug("自动打标失败: %s, %s", img.filename, exc)

            processed += 1
            pct = int(processed / total * 100) if total else 100
            callback.update(pct, f"自动打标 {processed}/{total} 已打标{tagged}张 | {img.filename}")

        return {
            "processed": processed,
            "tagged": tagged,
            "skipped": skipped,
            "total": total,
        }
