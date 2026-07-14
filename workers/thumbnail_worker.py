"""缩略图工作线程模块。

批量生成未缓存缩略图，并提供按需生成单个缩略图的方法。
"""

from typing import Any

from config import THUMBNAIL_SIZE
from core.image_loader import ImageLoader
from core.thumbnail_generator import ThumbnailGenerator
from database.db_manager import DatabaseManager
from utils.logger import get_logger
from workers.base_worker import BaseWorker

logger = get_logger(__name__)


class ThumbnailWorker(BaseWorker):
    """缩略图工作线程。

    批量生成未缓存的缩略图，也提供 generate_single() 方法供
    ThumbnailGrid 懒加载按需调用。

    Attributes:
        thumb_gen: 缩略图生成器。
        image_loader: 图片加载器。
        db_manager: 数据库管理器。
    """

    def __init__(
        self,
        thumb_gen: ThumbnailGenerator,
        image_loader: ImageLoader,
        db_manager: DatabaseManager,
        parent: Any = None,
    ) -> None:
        """初始化缩略图工作线程。

        Args:
            thumb_gen: 缩略图生成器实例。
            image_loader: 图片加载器实例。
            db_manager: 数据库管理器实例。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._task_type = "thumbnail"
        self.thumb_gen = thumb_gen
        self.image_loader = image_loader
        self.db_manager = db_manager
        self._items: list[tuple[str, str]] = []

    def set_items(self, items: list[tuple[str, str]]) -> None:
        """设置要处理的缩略图列表。

        Args:
            items: (file_hash, file_path) 列表。
        """
        self._items = items

    def generate_single(
        self,
        file_hash: str,
        file_path: str,
        max_size: tuple[int, int] = THUMBNAIL_SIZE,
    ) -> str | None:
        """按需生成单个缩略图。

        供 ThumbnailGrid 懒加载调用。此方法在调用线程中同步执行。

        Args:
            file_hash: 文件哈希值。
            file_path: 文件路径。
            max_size: 缩略图最大尺寸。

        Returns:
            缩略图缓存路径，失败返回 None。
        """
        return self.thumb_gen.get_or_generate(file_hash, file_path, max_size)

    def run(self) -> None:
        """批量生成缩略图。"""
        try:
            if not self._items:
                # 查询所有未缓存的图片
                all_images = self.db_manager.get_all_images()
                self._items = [
                    (img.file_hash, img.path)
                    for img in all_images
                    if img.file_hash and not self.thumb_gen.cache.exists(img.file_hash)
                ]

            total = len(self._items)
            if total == 0:
                self.emit_progress(100, "所有缩略图已缓存")
                self.emit_finished({"task_type": "thumbnail", "generated": 0})
                return

            logger.info("ThumbnailWorker 启动: %d 个待生成", total)
            generated = 0

            for index, (file_hash, file_path) in enumerate(self._items):
                if self.is_cancelled:
                    logger.info("缩略图生成被取消")
                    break

                percent = int((index / total) * 100)
                filename = file_path.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
                self.emit_progress(percent, f"生成缩略图: {filename}")

                cache_path = self.thumb_gen.get_or_generate(file_hash, file_path)
                if cache_path:
                    generated += 1

            self.emit_progress(100, f"缩略图生成完成: {generated}/{total}")
            self.emit_finished({
                "task_type": "thumbnail",
                "generated": generated,
                "total": total,
            })
            logger.info("ThumbnailWorker 完成: %d/%d", generated, total)

        except Exception as exc:
            logger.error("ThumbnailWorker 异常: %s", exc, exc_info=True)
            self.error.emit(f"缩略图生成异常: {exc}")
