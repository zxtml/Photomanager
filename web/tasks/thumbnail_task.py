"""批量缩略图生成任务模块。"""

from __future__ import annotations

from typing import Any

from web.tasks.task_base import BaseTask, ProgressCallback
from utils.logger import get_logger

logger = get_logger(__name__)


class ThumbnailTask(BaseTask):
    """批量缩略图生成任务。"""

    def __init__(self) -> None:
        super().__init__(name="thumbnail")

    def run(
        self,
        callback: ProgressCallback,
        service_hub: Any,
        *,
        image_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """执行批量缩略图生成。

        Args:
            callback: 进度回调。
            service_hub: 服务注册中心。
            image_ids: 指定图片 ID，None 表示全部。

        Returns:
            生成结果摘要。
        """
        if image_ids:
            images = [
                service_hub.db_manager.get_image_by_id(iid)
                for iid in image_ids
            ]
            images = [img for img in images if img is not None]
        else:
            images = service_hub.db_manager.get_all_images()

        total = len(images)
        processed = 0
        failed = 0

        for img in images:
            if callback.is_cancelled():
                break
            if not img.file_hash or not img.path:
                continue
            try:
                result = service_hub.thumb_gen.get_or_generate(
                    img.file_hash, img.path
                )
                if result:
                    processed += 1
                else:
                    failed += 1
            except Exception:
                failed += 1

            callback.update(
                int((processed + failed) / max(total, 1) * 100),
                f"生成缩略图: {processed + failed}/{total}",
            )

        callback.update(100, f"完成: {processed} 张, 失败 {failed}")
        return {"processed": processed, "failed": failed, "total": total}
