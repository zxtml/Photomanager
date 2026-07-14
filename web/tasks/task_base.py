"""任务基类与进度回调模块。"""

from __future__ import annotations

import threading
import uuid
from enum import Enum
from typing import Any, Callable

from utils.logger import get_logger

logger = get_logger(__name__)


class TaskState(str, Enum):
    """任务状态枚举。"""
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ProgressCallback:
    """进度回调对象。

    任务执行过程中通过此对象上报进度和消息。
    线程安全：内部使用 threading.Lock 保护状态。
    """

    def __init__(self, task_id: str) -> None:
        self.task_id = task_id
        self._lock = threading.Lock()
        self._progress: int = 0
        self._message: str = ""
        self._state: TaskState = TaskState.PENDING
        self._result: Any = None
        self._error: str | None = None
        self._cancel_flag = threading.Event()

    def update(self, progress: int, message: str = "") -> None:
        """更新进度。"""
        with self._lock:
            self._progress = max(0, min(100, progress))
            if message:
                self._message = message

    def set_running(self) -> None:
        with self._lock:
            self._state = TaskState.RUNNING

    def set_done(self, result: Any = None) -> None:
        with self._lock:
            self._state = TaskState.DONE
            self._progress = 100
            self._result = result

    def set_failed(self, error: str) -> None:
        with self._lock:
            self._state = TaskState.FAILED
            self._error = error

    def set_cancelled(self) -> None:
        with self._lock:
            self._state = TaskState.CANCELLED

    def is_cancelled(self) -> bool:
        return self._cancel_flag.is_set()

    def cancel(self) -> None:
        self._cancel_flag.set()

    def to_dict(self) -> dict[str, Any]:
        """获取任务状态快照。"""
        with self._lock:
            return {
                "task_id": self.task_id,
                "state": self._state.value,
                "progress": self._progress,
                "message": self._message,
                "result": self._result,
                "error": self._error,
            }


class BaseTask:
    """任务基类。

    子类需实现 run(callback, service_hub, **kwargs) 方法。
    """

    def __init__(self, name: str = "task") -> None:
        self.name = name

    def run(self, callback: ProgressCallback, service_hub: Any, **kwargs) -> Any:
        """执行任务（子类实现）。

        Args:
            callback: 进度回调。
            service_hub: 服务注册中心。
            **kwargs: 任务参数。

        Returns:
            任务结果。
        """
        raise NotImplementedError

    def create_callback(self) -> ProgressCallback:
        """创建进度回调。"""
        return ProgressCallback(str(uuid.uuid4()))
