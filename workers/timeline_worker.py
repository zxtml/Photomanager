"""时间轴分布计算工作线程模块。

在后台线程计算图片按时间分布的统计数据，
支持月/日/十年粒度。
"""

from typing import Any

from database.models import ImageRecord
from utils.logger import get_logger
from workers.base_worker import BaseWorker

logger = get_logger(__name__)


class TimelineWorker(BaseWorker):
    """时间轴分布计算工作线程。

    遍历图片列表，按指定粒度统计时间分布，
    将结果通过 finished 信号回传。

    Attributes:
        images: 图片记录列表。
        granularity: 分组粒度，"month" / "day" / "decade"。
    """

    def __init__(
        self,
        images: list[ImageRecord],
        granularity: str = "month",
        parent: Any = None,
    ) -> None:
        """初始化时间轴工作线程。

        Args:
            images: 图片记录列表。
            granularity: 分组粒度。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._task_type = "timeline"
        self.images = images
        self.granularity = granularity

    def run(self) -> None:
        """执行时间轴分布计算。"""
        try:
            total = len(self.images)
            if total == 0:
                self.emit_progress(100, "无图片需要分析")
                self.emit_finished({"task_type": "timeline", "data": {}})
                return

            logger.info("TimelineWorker 启动: %d 张图片, 粒度=%s", total, self.granularity)

            data = self._compute_distribution(self.images, self.granularity)

            self.emit_progress(100, f"时间轴分析完成: {len(data)} 个分组")
            self.emit_finished({
                "task_type": "timeline",
                "data": data,
                "granularity": self.granularity,
            })
            logger.info("TimelineWorker 完成: %d 个分组", len(data))

        except Exception as exc:
            logger.error("TimelineWorker 异常: %s", exc, exc_info=True)
            self.error.emit(f"时间轴分析异常: {exc}")

    def _compute_distribution(
        self,
        images: list[ImageRecord],
        granularity: str,
    ) -> dict[str, int]:
        """计算时间分布统计。

        Args:
            images: 图片记录列表。
            granularity: 分组粒度，"month" / "day" / "decade"。

        Returns:
            {时间分组键: 图片数量} 字典。
        """
        distribution: dict[str, int] = {}

        for img in images:
            if not img.shoot_time:
                key = "未知"
            else:
                try:
                    from datetime import datetime

                    dt = datetime.fromisoformat(img.shoot_time)

                    if granularity == "decade":
                        # 十年分组：如 "2020s", "2010s"
                        decade_start = (dt.year // 10) * 10
                        key = f"{decade_start}s"
                    elif granularity == "day":
                        key = f"{dt.year}-{dt.month:02d}-{dt.day:02d}"
                    else:  # month
                        key = f"{dt.year}-{dt.month:02d}"

                except (ValueError, TypeError):
                    key = "未知"

            distribution[key] = distribution.get(key, 0) + 1

        # 按键排序
        return dict(sorted(distribution.items()))
