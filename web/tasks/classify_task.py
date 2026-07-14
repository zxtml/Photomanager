"""分类任务模块。"""

from __future__ import annotations

from typing import Any

from web.tasks.task_base import BaseTask, ProgressCallback
from utils.logger import get_logger

logger = get_logger(__name__)


class ClassifyTask(BaseTask):
    """分类任务（颜色/直方图）。

    对指定图片列表执行颜色分类和/或直方图分类。
    """

    def __init__(self) -> None:
        super().__init__(name="classify")

    def run(
        self,
        callback: ProgressCallback,
        service_hub: Any,
        *,
        image_ids: list[int] | None = None,
        options: dict | None = None,
    ) -> dict[str, Any]:
        """执行分类。

        Args:
            callback: 进度回调。
            service_hub: 服务注册中心。
            image_ids: 指定图片 ID 列表，None 表示全部。
            options: {"color": True, "histogram": True}

        Returns:
            分类结果摘要。
        """
        opts = options or {"color": True, "histogram": True}

        if image_ids:
            images = [
                service_hub.db_manager.get_image_by_id(iid)
                for iid in image_ids
            ]
            images = [img for img in images if img is not None]
        else:
            images = service_hub.db_manager.get_all_images()

        total = len(images)
        if total == 0:
            callback.update(100, "无图片需要分类")
            return {"processed": 0, "total": 0}

        processed = 0
        color_count = 0
        hist_count = 0

        for img in images:
            if callback.is_cancelled():
                break

            try:
                if not img.path:
                    continue

                # 优先使用缩略图缓存
                thumb_path = None
                if hasattr(service_hub, 'thumb_cache') and img.file_hash:
                    thumb_path = service_hub.thumb_cache.get(img.file_hash)

                fields: dict[str, Any] = {}

                if opts.get("color"):
                    color = service_hub.classifier.extract_dominant_color(img.path, thumb_path)
                    if color:
                        fields["dominant_color"] = color
                        color_count += 1
                    mean_sat = service_hub.classifier.compute_mean_saturation(img.path, thumb_path)
                    if mean_sat is not None:
                        fields["mean_saturation"] = mean_sat

                if opts.get("histogram"):
                    hist_type = service_hub.classifier.compute_histogram_type(img.path, thumb_path)
                    if hist_type:
                        fields["histogram_type"] = hist_type
                        hist_count += 1

                if fields and img.id is not None:
                    service_hub.db_manager.update_image_fields(img.id, fields)

            except Exception as exc:
                logger.debug("分类失败: %s, %s", img.filename, exc)

            processed += 1
            callback.update(
                int(processed / total * 100),
                f"分类中: {processed}/{total}",
            )

        callback.update(100, f"分类完成: {processed}/{total}")
        return {
            "processed": processed,
            "total": total,
            "color_classified": color_count,
            "histogram_classified": hist_count,
        }
