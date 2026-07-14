"""缩略图重新生成工作线程模块。

在后台线程批量重新生成缩略图和/或重新分类颜色/直方图。
根据 options 字典决定执行哪些操作。
"""

from typing import Any

from core.classifier import Classifier
from core.thumbnail_generator import ThumbnailGenerator
from database.db_manager import DatabaseManager
from database.models import ImageRecord
from utils.logger import get_logger
from utils.thumbnail_cache import ThumbnailCache
from workers.base_worker import BaseWorker

logger = get_logger(__name__)


class RegenerateWorker(BaseWorker):
    """重新生成工作线程。

    根据选项对指定图片列表执行以下一种或多种操作：
    - 重新生成缩略图（先删除旧缓存再生成）
    - 重新提取主色调并更新数据库
    - 重新计算直方图类型并更新数据库

    Attributes:
        images: 待处理的图片记录列表。
        options: 选项字典 {"thumb": bool, "histogram": bool, "color": bool}。
        thumb_gen: 缩略图生成器实例。
        classifier: 分类引擎实例。
        db_manager: 数据库管理器实例。
        thumb_cache: 缩略图缓存管理器实例。
    """

    def __init__(
        self,
        images: list[ImageRecord],
        options: dict[str, Any],
        thumb_gen: ThumbnailGenerator,
        classifier: Classifier,
        db_manager: DatabaseManager,
        thumb_cache: ThumbnailCache,
        parent: Any = None,
    ) -> None:
        """初始化重新生成工作线程。

        Args:
            images: 待处理的图片记录列表。
            options: 选项字典 {"thumb": bool, "histogram": bool, "color": bool}。
            thumb_gen: 缩略图生成器实例。
            classifier: 分类引擎实例。
            db_manager: 数据库管理器实例。
            thumb_cache: 缩略图缓存管理器实例。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._task_type = "regenerate"
        self.images = images
        self.options = options
        self.thumb_gen = thumb_gen
        self.classifier = classifier
        self.db_manager = db_manager
        self.thumb_cache = thumb_cache

    def run(self) -> None:
        """执行重新生成任务。"""
        try:
            total = len(self.images)
            if total == 0:
                self.emit_progress(100, "无图片需要重新生成")
                self.emit_finished({
                    "task_type": "regenerate",
                    "processed": 0,
                    "failed": 0,
                    "total": 0,
                })
                return

            do_thumb: bool = self.options.get("thumb", False)
            do_color: bool = self.options.get("color", False)
            do_histogram: bool = self.options.get("histogram", False)

            logger.info(
                "RegenerateWorker 启动: %d 张图片, thumb=%s, color=%s, histogram=%s",
                total, do_thumb, do_color, do_histogram,
            )

            processed = 0
            failed = 0

            for index, image in enumerate(self.images):
                if self.is_cancelled:
                    logger.info("重新生成被取消")
                    break

                percent = int((index / total) * 100)
                self.emit_progress(percent, f"重新生成: {image.filename}")

                try:
                    if not image.path:
                        logger.warning("图片路径为空，跳过: id=%s", image.id)
                        failed += 1
                        continue

                    success = True

                    # 重新生成缩略图
                    if do_thumb and image.file_hash:
                        self.thumb_cache.delete(image.file_hash)
                        result = self.thumb_gen.get_or_generate(
                            image.file_hash, image.path
                        )
                        if not result:
                            logger.warning(
                                "缩略图重新生成失败: %s", image.path
                            )
                            success = False

                    # 重新提取主色调和/或直方图类型（优先用缩略图）
                    if do_color or do_histogram:
                        thumb_path = None
                        if self.thumb_cache and image.file_hash:
                            thumb_path = self.thumb_cache.get(image.file_hash)

                        reclassify_result = self.classifier.reclassify_image(
                            image, image.path, thumb_path
                        )

                        fields: dict[str, Any] = {}
                        if do_color and reclassify_result.get("dominant_color") is not None:
                            fields["dominant_color"] = reclassify_result["dominant_color"]
                        if do_histogram and reclassify_result.get("histogram_type") is not None:
                            fields["histogram_type"] = reclassify_result["histogram_type"]

                        if fields and image.id is not None:
                            db_success = self.db_manager.update_image_fields(
                                image.id, fields
                            )
                            if not db_success:
                                logger.warning(
                                    "数据库更新失败: id=%s", image.id
                                )
                                success = False

                    if success:
                        processed += 1
                    else:
                        failed += 1

                except Exception as exc:
                    logger.error("重新生成失败: %s, %s", image.path, exc)
                    failed += 1

            self.emit_progress(100, f"重新生成完成: {processed}/{total}")
            self.emit_finished({
                "task_type": "regenerate",
                "processed": processed,
                "failed": failed,
                "total": total,
            })
            logger.info(
                "RegenerateWorker 完成: %d/%d, 失败 %d",
                processed, total, failed,
            )

        except Exception as exc:
            logger.error("RegenerateWorker 异常: %s", exc, exc_info=True)
            self.error.emit(f"重新生成异常: {exc}")
