"""分类工作线程模块。

在后台线程执行分类计算，完成后通过信号回传分组结果。
"""

from typing import Any

from core.classifier import Classifier
from database.models import ImageRecord
from utils.logger import get_logger
from workers.base_worker import BaseWorker

logger = get_logger(__name__)


class ClassifyWorker(BaseWorker):
    """分类工作线程。

    根据指定维度调用 Classifier 的对应方法，在后台线程完成分类计算，
    完成后通过 finished 信号回传分组结果。

    Attributes:
        classifier: 分类引擎实例。
        images: 待分类的图片记录列表。
        dimension: 分类维度（"time" / "size" / "color" / "histogram"）。
        granularity: 时间分类的粒度（仅 dimension="time" 时使用）。
    """

    def __init__(
        self,
        classifier: Classifier,
        images: list[ImageRecord],
        dimension: str,
        granularity: str = "month",
        parent: Any = None,
    ) -> None:
        """初始化分类工作线程。

        Args:
            classifier: 分类引擎实例。
            images: 待分类的图片记录列表。
            dimension: 分类维度。
            granularity: 时间分类粒度。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._task_type = "classify"
        self.classifier = classifier
        self.images = images
        self.dimension = dimension
        self.granularity = granularity

    def run(self) -> None:
        """执行分类计算。"""
        try:
            total = len(self.images)
            logger.info("ClassifyWorker 启动: %d 张图片, 维度=%s", total, self.dimension)
            self.emit_progress(0, f"开始分类: {self.dimension}")

            groups = {}

            if self.dimension == "time":
                self.emit_progress(30, "按时间分类中...")
                groups = self.classifier.classify_by_time(self.images, self.granularity)
            elif self.dimension == "size":
                self.emit_progress(30, "按大小分类中...")
                groups = self.classifier.classify_by_size(self.images)
            elif self.dimension == "color":
                self.emit_progress(30, "按颜色分类中...")
                groups = self.classifier.classify_by_color(self.images)
            elif self.dimension == "histogram":
                self.emit_progress(30, "按直方图分类中...")
                groups = self.classifier.classify_by_histogram(self.images)
            else:
                self.emit_progress(100, "未知分类维度")
                self.error.emit(f"未知分类维度: {self.dimension}")
                return

            self.emit_progress(100, f"分类完成: {len(groups)} 个分组")
            self.emit_finished({
                "task_type": "classify",
                "dimension": self.dimension,
                "groups": groups,
                "group_count": len(groups),
                "total_images": total,
            })
            logger.info("ClassifyWorker 完成: %d 个分组", len(groups))

        except Exception as exc:
            logger.error("ClassifyWorker 异常: %s", exc, exc_info=True)
            self.error.emit(f"分类异常: {exc}")
