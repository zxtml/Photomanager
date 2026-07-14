"""Worker 基类模块。

定义统一的信号接口和异常捕获机制。
所有 Worker 继承此类，实现 run() 方法即可。
"""

from abc import abstractmethod
from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from utils.logger import get_logger

logger = get_logger(__name__)


class BaseWorker(QThread):
    """工作线程基类。

    定义统一的信号接口：
    - progress(int, str): (百分比 0-100, 描述文字)
    - finished(dict): 结果字典，包含 task_type 和具体结果数据
    - error(str): 错误信息字符串

    子类需实现 run() 方法，在其中执行具体业务逻辑。
    run() 方法外层已有 try/except，异常时自动发射 error 信号。
    """

    # 统一信号定义
    progress = pyqtSignal(int, str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, parent: Any = None) -> None:
        """初始化 Worker。

        Args:
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._is_cancelled: bool = False
        self._task_type: str = self.__class__.__name__

    @abstractmethod
    def run(self) -> None:
        """执行具体业务逻辑（子类实现）。

        子类在此方法中执行耗时操作，通过 progress 信号报告进度，
        完成后通过 finished 信号回传结果。
        """
        raise NotImplementedError

    def run_safe(self) -> None:
        """安全执行 run()，外层 try/except 捕获异常。

        此方法不应被直接调用，QThread.start() 会调用 run()。
        子类重写 run() 时可调用 super().run() 来获得异常保护，
        或直接在 run() 中实现逻辑（BaseWorker 已在外层包裹）。
        """
        try:
            self.run()
        except Exception as exc:
            logger.error("Worker 异常 [%s]: %s", self._task_type, exc, exc_info=True)
            self.error.emit(str(exc))

    def cancel(self) -> None:
        """请求取消任务。

        设置取消标志位，子类在 run() 中应定期检查 is_cancelled 并退出循环。
        """
        self._is_cancelled = True
        logger.info("Worker 取消请求: %s", self._task_type)

    @property
    def is_cancelled(self) -> bool:
        """检查是否已请求取消。

        Returns:
            是否已请求取消。
        """
        return self._is_cancelled

    def emit_progress(self, percent: int, message: str) -> None:
        """发射进度信号（便捷方法）。

        Args:
            percent: 进度百分比 (0-100)。
            message: 描述文字。
        """
        self.progress.emit(percent, message)

    def emit_finished(self, result: dict) -> None:
        """发射完成信号（便捷方法）。

        Args:
            result: 结果字典。
        """
        result.setdefault("task_type", self._task_type)
        self.finished.emit(result)
