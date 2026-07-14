"""文件重链工作线程模块。

在后台线程执行缺失检测 + 哈希搜索重链，逐文件发射进度。
支持取消操作。
"""

from typing import Any

from core.relinker import Relinker
from utils.logger import get_logger
from workers.base_worker import BaseWorker

logger = get_logger(__name__)


class RelinkWorker(BaseWorker):
    """文件重链工作线程。

    在后台线程执行缺失检测和哈希搜索重链：
    1. Relinker.check_missing() 检测所有缺失路径
    2. 逐个 relink 在搜索目录中查找匹配文件
    3. 找到则更新数据库路径
    4. 支持取消（外部设置 is_cancelled）

    Attributes:
        relinker: 文件重链器实例。
        search_dirs: 搜索目录列表。
    """

    def __init__(
        self,
        relinker: Relinker,
        search_dirs: list[str],
        parent: Any = None,
    ) -> None:
        """初始化文件重链工作线程。

        Args:
            relinker: 文件重链器实例。
            search_dirs: 搜索目录列表。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._task_type = "relink"
        self.relinker = relinker
        self.search_dirs = search_dirs

    def run(self) -> None:
        """执行重链流程。"""
        try:
            logger.info("RelinkWorker 启动")
            self.emit_progress(0, "正在检测缺失文件...")

            # 1. 检测缺失文件
            missing_images = self.relinker.check_missing()

            if not missing_images:
                self.emit_progress(100, "未发现缺失文件")
                self.emit_finished({
                    "task_type": "relink",
                    "result": {
                        "total_checked": 0,
                        "fixed": 0,
                        "still_missing": 0,
                        "errors": [],
                        "fixed_records": [],
                        "missing_records": [],
                    },
                })
                return

            total = len(missing_images)
            logger.info("发现 %d 个缺失文件", total)
            self.emit_progress(5, f"发现 {total} 个缺失文件，开始搜索...")

            # 2. 执行重链
            result = self.relinker.relink(
                missing_images,
                self.search_dirs,
                is_cancelled=lambda: self.is_cancelled,
            )

            if self.is_cancelled:
                self.emit_progress(100, "重链任务已取消")
            else:
                self.emit_progress(
                    100,
                    f"重链完成: 已修复 {result.fixed}, 仍缺失 {result.still_missing}",
                )

            self.emit_finished({
                "task_type": "relink",
                "result": {
                    "total_checked": result.total_checked,
                    "fixed": result.fixed,
                    "still_missing": result.still_missing,
                    "errors": result.errors,
                    "fixed_records": result.fixed_records,
                    "missing_records": result.missing_records,
                },
            })
            logger.info(
                "RelinkWorker 完成: 已修复 %d, 仍缺失 %d, 总计 %d",
                result.fixed, result.still_missing, result.total_checked,
            )

        except Exception as exc:
            logger.error("RelinkWorker 异常: %s", exc, exc_info=True)
            self.error.emit(f"重链异常: {exc}")
