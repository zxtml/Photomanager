"""重新分类工作线程模块。

在后台线程对已有图片记录重新执行颜色和直方图分类，
更新数据库中的 dominant_color 和 histogram_type 字段。
"""

from typing import Any

from core.classifier import Classifier
from database.db_manager import DatabaseManager
from database.models import ImageRecord
from utils.logger import get_logger
from workers.base_worker import BaseWorker

logger = get_logger(__name__)


class ReclassifyWorker(BaseWorker):
    """重新分类工作线程。

    遍历图片列表，对每张图片重新提取主色调和计算直方图类型，
    将结果回写到数据库。

    Attributes:
        images: 待重新分类的图片记录列表。
        classifier: 分类引擎实例。
        db_manager: 数据库管理器实例。
    """

    def __init__(
        self,
        images: list[ImageRecord],
        classifier: Classifier,
        db_manager: DatabaseManager,
        thumb_cache: Any = None,
        parent: Any = None,
    ) -> None:
        """初始化重新分类工作线程。

        Args:
            images: 待重新分类的图片记录列表。
            classifier: 分类引擎实例。
            db_manager: 数据库管理器实例。
            thumb_cache: 缩略图缓存，用于查找已生成的缩略图进行分析。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._task_type = "reclassify"
        self.images = images
        self.classifier = classifier
        self.db_manager = db_manager
        self.thumb_cache = thumb_cache

    def run(self) -> None:
        """执行重新分类任务。"""
        try:
            total = len(self.images)
            if total == 0:
                self.emit_progress(100, "无图片需要重新分类")
                self.emit_finished({"task_type": "reclassify", "updated": 0})
                return

            logger.info("ReclassifyWorker 启动: %d 张图片", total)

            updated = 0
            failed = 0

            for index, image in enumerate(self.images):
                if self.is_cancelled:
                    logger.info("重新分类被取消")
                    break

                percent = int((index / total) * 100)
                self.emit_progress(percent, f"重新分类: {image.filename}")

                try:
                    if not image.path:
                        logger.warning("图片路径为空，跳过: id=%s", image.id)
                        failed += 1
                        continue

                    # 优先使用缩略图缓存
                    thumb_path = None
                    if self.thumb_cache and image.file_hash:
                        thumb_path = self.thumb_cache.get(image.file_hash)

                    result = self.classifier.reclassify_image(image, image.path, thumb_path)

                    # 更新数据库
                    if image.id is not None:
                        fields: dict[str, Any] = {}
                        if result.get("dominant_color") is not None:
                            fields["dominant_color"] = result["dominant_color"]
                        if result.get("histogram_type") is not None:
                            fields["histogram_type"] = result["histogram_type"]
                        if result.get("mean_saturation") is not None:
                            fields["mean_saturation"] = result["mean_saturation"]

                        if fields:
                            success = self.db_manager.update_image_fields(
                                image.id, fields
                            )
                            if success:
                                updated += 1
                            else:
                                failed += 1
                        else:
                            failed += 1
                    else:
                        failed += 1

                except Exception as exc:
                    logger.error("重新分类失败: %s, %s", image.path, exc)
                    failed += 1

            self.emit_progress(100, f"重新分类完成: {updated}/{total}")
            self.emit_finished({
                "task_type": "reclassify",
                "updated": updated,
                "failed": failed,
                "total": total,
            })
            logger.info("ReclassifyWorker 完成: %d/%d", updated, total)

        except Exception as exc:
            logger.error("ReclassifyWorker 异常: %s", exc, exc_info=True)
            self.error.emit(f"重新分类异常: {exc}")
