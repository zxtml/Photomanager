"""重复照片检测工作线程模块。

在后台线程执行磁盘扫描 + 哈希计算，逐文件发射进度。
支持取消操作。
"""

from typing import Any

from core.duplicate_detector import DuplicateDetector
from utils.logger import get_logger
from workers.base_worker import BaseWorker

logger = get_logger(__name__)


class DuplicateWorker(BaseWorker):
    """重复照片检测工作线程。

    在后台线程执行磁盘扫描和哈希计算：
    1. DuplicateDetector.detect_duplicates() 扫描目录
    2. 逐文件计算哈希并分组
    3. 返回重复组列表
    4. 支持取消（外部设置 is_cancelled）

    Attributes:
        detector: 重复照片检测器实例。
        scan_dirs: 扫描目录列表。
    """

    def __init__(
        self,
        detector: DuplicateDetector,
        scan_dirs: list[str],
        parent: Any = None,
    ) -> None:
        """初始化重复照片检测工作线程。

        Args:
            detector: 重复照片检测器实例。
            scan_dirs: 扫描目录列表。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._task_type = "duplicate"
        self.detector = detector
        self.scan_dirs = scan_dirs

    def run(self) -> None:
        """执行重复检测流程。"""
        try:
            logger.info("DuplicateWorker 启动: %d 个扫描目录", len(self.scan_dirs))
            self.emit_progress(0, "正在扫描目录...")

            groups = self.detector.detect_duplicates(
                self.scan_dirs,
                progress_callback=self._on_progress,
                is_cancelled=lambda: self.is_cancelled,
            )

            if self.is_cancelled:
                self.emit_progress(100, "重复检测已取消")
            else:
                total_dupes = sum(len(g["files"]) for g in groups)
                self.emit_progress(
                    100,
                    f"检测完成: {len(groups)} 组重复, 共 {total_dupes} 个文件",
                )

            self.emit_finished({
                "task_type": "duplicate",
                "groups": groups,
                "total_groups": len(groups),
                "total_duplicates": sum(len(g["files"]) for g in groups),
            })
            logger.info(
                "DuplicateWorker 完成: %d 组, %d 个重复文件",
                len(groups),
                sum(len(g["files"]) for g in groups),
            )

        except Exception as exc:
            logger.error("DuplicateWorker 异常: %s", exc, exc_info=True)
            self.error.emit(f"重复检测异常: {exc}")

    def _on_progress(
        self,
        current: int,
        total: int,
        current_file: str,
    ) -> None:
        """进度回调，将检测器进度转换为百分比。

        Args:
            current: 当前已处理文件数。
            total: 总文件数。
            current_file: 当前文件名。
        """
        if total > 0:
            percent = int(current / total * 100)
        else:
            percent = 0
        self.emit_progress(
            percent,
            f"重复检测: {current}/{total} - {current_file}",
        )
