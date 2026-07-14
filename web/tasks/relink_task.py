"""重链任务模块。"""

from __future__ import annotations

from typing import Any

from web.services.dto import relink_result_to_dict
from web.tasks.task_base import BaseTask, ProgressCallback
from utils.logger import get_logger

logger = get_logger(__name__)


class RelinkTask(BaseTask):
    """文件重链任务。

    检查数据库中路径失效的图片，在指定目录中搜索并更新路径。
    """

    def __init__(self) -> None:
        super().__init__(name="relink")

    def run(
        self,
        callback: ProgressCallback,
        service_hub: Any,
        *,
        search_dirs: list[str] | None = None,
    ) -> dict[str, Any]:
        """执行重链。

        Args:
            callback: 进度回调。
            service_hub: 服务注册中心。
            search_dirs: 搜索目录列表。

        Returns:
            重链结果字典。
        """
        callback.update(0, "检测缺失文件...")

        missing = service_hub.relinker.check_missing()
        total = len(missing)

        if total == 0:
            callback.update(100, "无缺失文件")
            return {"total_checked": 0, "fixed": 0, "still_missing": 0}

        callback.update(10, f"发现 {total} 个缺失文件，开始搜索...")

        dirs = search_dirs or []
        result = service_hub.relinker.relink(
            missing, dirs, is_cancelled=callback
        )

        if callback.is_cancelled():
            return {"cancelled": True}

        callback.update(100, f"重链完成: 修复 {result.fixed}/{total}")
        return relink_result_to_dict(result)
