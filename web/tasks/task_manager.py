"""任务管理器模块。

使用 ThreadPoolExecutor 管理异步任务的提交、执行、查询和取消。
等价于 GUI 版的 WorkersHub，但不依赖 QThread。
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor, Future
from typing import Any

from utils.logger import get_logger
from web.tasks.task_base import BaseTask, ProgressCallback, TaskState

logger = get_logger(__name__)


class TaskManager:
    """异步任务管理器。

    使用 ThreadPoolExecutor 执行耗时任务（扫描/分类/重链等），
    通过 ProgressCallback 跟踪每个任务的状态和进度。
    """

    def __init__(self, service_hub: Any, max_workers: int = 4) -> None:
        """初始化任务管理器。

        Args:
            service_hub: 服务注册中心，注入各任务。
            max_workers: 线程池最大工作线程数。
        """
        self.service_hub = service_hub
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="pm-task")
        self._callbacks: dict[str, ProgressCallback] = {}
        self._futures: dict[str, Future] = {}
        self._lock = threading.Lock()

    def submit(self, task: BaseTask, **kwargs) -> str:
        """提交任务到线程池。

        Args:
            task: 任务实例。
            **kwargs: 传递给 task.run 的参数。

        Returns:
            任务 ID。
        """
        callback = task.create_callback()
        task_id = callback.task_id

        with self._lock:
            self._callbacks[task_id] = callback

        callback.set_running()

        future = self._executor.submit(self._run_task, task, callback, kwargs)
        with self._lock:
            self._futures[task_id] = future

        logger.info("任务已提交: %s (id=%s)", task.name, task_id)
        return task_id

    def _run_task(self, task: BaseTask, callback: ProgressCallback, kwargs: dict) -> None:
        """实际执行任务的内部方法。"""
        try:
            result = task.run(callback, self.service_hub, **kwargs)

            if callback.is_cancelled():
                callback.set_cancelled()
            else:
                callback.set_done(result)

        except Exception as exc:
            logger.error("任务执行失败: %s, %s", task.name, exc, exc_info=True)
            callback.set_failed(str(exc))

    def get_status(self, task_id: str) -> dict[str, Any] | None:
        """获取任务状态。

        Args:
            task_id: 任务 ID。

        Returns:
            任务状态字典，不存在返回 None。
        """
        with self._lock:
            callback = self._callbacks.get(task_id)
        if callback:
            return callback.to_dict()
        return None

    def get_all_tasks(self) -> list[dict[str, Any]]:
        """获取所有任务状态。"""
        with self._lock:
            callbacks = list(self._callbacks.values())
        return [cb.to_dict() for cb in callbacks]

    def cancel(self, task_id: str) -> bool:
        """取消任务。

        Args:
            task_id: 任务 ID。

        Returns:
            是否成功发送取消信号。
        """
        with self._lock:
            callback = self._callbacks.get(task_id)
        if callback:
            callback.cancel()
            return True
        return False

    def shutdown(self) -> None:
        """关闭任务管理器，等待所有任务完成。"""
        self._executor.shutdown(wait=True)
        logger.info("任务管理器已关闭")
