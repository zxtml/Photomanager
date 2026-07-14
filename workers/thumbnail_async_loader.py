"""异步缩略图加载器模块。

ThumbnailAsyncLoader：在后台线程异步生成缩略图，
通过信号通知主线程更新 UI，避免阻塞主线程。
"""

from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from config import THUMBNAIL_SIZE
from core.thumbnail_generator import ThumbnailGenerator
from database.models import ImageRecord
from utils.logger import get_logger

logger = get_logger(__name__)


class ThumbnailAsyncLoader(QThread):
    """异步缩略图加载器。

    在后台线程生成缩略图，通过 thumbnail_ready 信号通知主线程。
    支持批量提交和取消操作。

    Signals:
        thumbnail_ready(int, str): 缩略图就绪（row_index, cache_path）。
        batch_finished(): 批量加载完成。
    """

    thumbnail_ready = pyqtSignal(int, str)
    batch_finished = pyqtSignal()

    def __init__(
        self,
        thumb_gen: ThumbnailGenerator,
        parent: Any = None,
    ) -> None:
        """初始化异步缩略图加载器。

        Args:
            thumb_gen: 缩略图生成器实例。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._thumb_gen = thumb_gen
        self._items: list[tuple[int, str, str]] = []  # (row_index, file_hash, file_path)
        self._is_cancelled: bool = False

    def submit(
        self,
        items: list[tuple[str, str]],
        row_indices: list[int],
    ) -> None:
        """提交缩略图加载任务。

        Args:
            items: (file_hash, file_path) 列表。
            row_indices: 对应的 Model 行号列表。
        """
        self._items = []
        for (file_hash, file_path), row_index in zip(items, row_indices):
            self._items.append((row_index, file_hash, file_path))
        self._is_cancelled = False
        logger.debug("提交 %d 个缩略图加载任务", len(self._items))

    def run(self) -> None:
        """执行异步缩略图加载。"""
        for row_index, file_hash, file_path in self._items:
            if self._is_cancelled:
                logger.debug("异步缩略图加载被取消")
                break

            try:
                cache_path = self._thumb_gen.get_or_generate(
                    file_hash, file_path, THUMBNAIL_SIZE
                )
                if cache_path:
                    self.thumbnail_ready.emit(row_index, cache_path)
            except Exception as exc:
                logger.error("异步缩略图加载异常: %s, %s", file_path, exc)

        self.batch_finished.emit()
        logger.debug("异步缩略图批量加载完成")

    def cancel(self) -> None:
        """请求取消加载。"""
        self._is_cancelled = True
