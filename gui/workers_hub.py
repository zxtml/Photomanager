"""Worker 生命周期管理模块。

集中管理所有 Worker 实例的生命周期，防止重复启动同类 Worker，
将 Worker 信号路由到 MainWindow 的回调方法。
"""

from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal

from core.classifier import Classifier
from core.duplicate_detector import DuplicateDetector
from core.exif_parser import EXIFParser
from core.hash_calculator import HashCalculator
from core.image_loader import ImageLoader
from core.relinker import Relinker
from core.scanner import FolderScanner
from core.showcase_config import ShowcaseConfig
from core.showcase_generator import ShowcaseGenerator
from core.thumbnail_generator import ThumbnailGenerator
from database.db_manager import DatabaseManager
from database.models import ImageRecord
from utils.logger import get_logger
from utils.thumbnail_cache import ThumbnailCache
from workers.classify_worker import ClassifyWorker
from workers.duplicate_worker import DuplicateWorker
from workers.reclassify_worker import ReclassifyWorker
from workers.regenerate_worker import RegenerateWorker
from workers.relink_worker import RelinkWorker
from workers.scan_worker import ScanWorker
from workers.showcase_worker import ShowcaseWorker
from workers.thumbnail_worker import ThumbnailWorker
from workers.timeline_worker import TimelineWorker

logger = get_logger(__name__)


class WorkersHub(QObject):
    """Worker 生命周期管理器。

    集中创建和管理所有 Worker 实例，防止重复启动同类任务。
    Worker 完成后自动清理引用（deleteLater）。

    信号转发：
    - scan_progress(int, str): 扫描进度
    - scan_finished(dict): 扫描完成
    - thumbnail_progress(int, str): 缩略图进度
    - thumbnail_finished(dict): 缩略图完成
    - classify_progress(int, str): 分类进度
    - classify_finished(dict): 分类完成
    - relink_progress(int, str): 重链进度
    - relink_finished(dict): 重链完成
    - showcase_progress(int, str): 展示图进度
    - showcase_finished(dict): 展示图完成
    - worker_error(str): Worker 错误
    """

    # 转发信号
    scan_progress = pyqtSignal(int, str)
    scan_finished = pyqtSignal(dict)
    thumbnail_progress = pyqtSignal(int, str)
    thumbnail_finished = pyqtSignal(dict)
    classify_progress = pyqtSignal(int, str)
    classify_finished = pyqtSignal(dict)
    relink_progress = pyqtSignal(int, str)
    relink_finished = pyqtSignal(dict)
    showcase_progress = pyqtSignal(int, str)
    showcase_finished = pyqtSignal(dict)
    reclassify_progress = pyqtSignal(int, str)
    reclassify_finished = pyqtSignal(dict)
    timeline_progress = pyqtSignal(int, str)
    timeline_finished = pyqtSignal(dict)
    regenerate_progress = pyqtSignal(int, str)
    regenerate_finished = pyqtSignal(dict)
    duplicate_progress = pyqtSignal(int, str)
    duplicate_finished = pyqtSignal(dict)
    worker_error = pyqtSignal(str)

    def __init__(
        self,
        db_manager: DatabaseManager,
        thumb_cache: ThumbnailCache,
        parent: Any = None,
    ) -> None:
        """初始化 WorkersHub。

        Args:
            db_manager: 数据库管理器实例。
            thumb_cache: 缩略图缓存管理器实例。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self.db_manager = db_manager
        self.thumb_cache = thumb_cache

        # 核心组件实例（复用）
        self._scanner = FolderScanner(db_manager)
        self._exif_parser = EXIFParser()
        self._hash_calc = HashCalculator()
        self._image_loader = ImageLoader()
        self._thumb_gen = ThumbnailGenerator(thumb_cache, self._image_loader)
        self._classifier = Classifier()
        self._relinker = Relinker(db_manager, self._hash_calc)
        self._showcase_gen = ShowcaseGenerator()
        self._duplicate_detector = DuplicateDetector(self._hash_calc)

        # Worker 引用
        self._workers: dict[str, BaseWorkerLike] = {}

    def is_running(self, task_type: str) -> bool:
        """查询是否有指定类型的任务正在运行。

        Args:
            task_type: 任务类型（"scan" / "thumbnail" / "classify" / "relink" / "showcase"）。

        Returns:
            是否正在运行。
        """
        worker = self._workers.get(task_type)
        if worker is None:
            return False
        return worker.isRunning()

    def start_scan(
        self, root_path: str, incremental: bool = True
    ) -> bool:
        """启动扫描任务。

        Args:
            root_path: 扫描根路径。
            incremental: 是否增量扫描。

        Returns:
            是否成功启动。
        """
        if self.is_running("scan"):
            logger.warning("扫描任务已在运行")
            return False

        worker = ScanWorker(
            scanner=self._scanner,
            exif_parser=self._exif_parser,
            hash_calc=self._hash_calc,
            image_loader=self._image_loader,
            db_manager=self.db_manager,
            root_path=root_path,
            incremental=incremental,
        )
        self._connect_worker("scan", worker)
        worker.start()
        logger.info("扫描任务已启动: %s", root_path)
        return True

    def start_thumbnails(
        self, items: list[tuple[str, str]] | None = None
    ) -> bool:
        """启动缩略图批量生成任务。

        Args:
            items: (file_hash, file_path) 列表，为 None 时自动查询未缓存的图片。

        Returns:
            是否成功启动。
        """
        if self.is_running("thumbnail"):
            logger.warning("缩略图任务已在运行")
            return False

        worker = ThumbnailWorker(
            thumb_gen=self._thumb_gen,
            image_loader=self._image_loader,
            db_manager=self.db_manager,
        )
        if items:
            worker.set_items(items)
        self._connect_worker("thumbnail", worker)
        worker.start()
        logger.info("缩略图任务已启动")
        return True

    def start_classify(
        self,
        images: list[ImageRecord],
        dimension: str,
        granularity: str = "month",
    ) -> bool:
        """启动分类任务。

        Args:
            images: 待分类的图片记录列表。
            dimension: 分类维度。
            granularity: 时间分类粒度。

        Returns:
            是否成功启动。
        """
        if self.is_running("classify"):
            logger.warning("分类任务已在运行")
            return False

        worker = ClassifyWorker(
            classifier=self._classifier,
            images=images,
            dimension=dimension,
            granularity=granularity,
        )
        self._connect_worker("classify", worker)
        worker.start()
        logger.info("分类任务已启动: 维度=%s", dimension)
        return True

    def start_relink(self, search_dirs: list[str]) -> bool:
        """启动文件重链任务。

        Args:
            search_dirs: 搜索目录列表。

        Returns:
            是否成功启动。
        """
        if self.is_running("relink"):
            logger.warning("重链任务已在运行")
            return False

        worker = RelinkWorker(
            relinker=self._relinker,
            search_dirs=search_dirs,
        )
        self._connect_worker("relink", worker)
        worker.start()
        logger.info("重链任务已启动")
        return True

    def start_duplicate_detection(self, scan_dirs: list[str]) -> bool:
        """启动重复照片检测任务。

        扫描指定目录下的所有图片文件，计算 blake2b 哈希，
        按哈希分组返回重复文件组。

        Args:
            scan_dirs: 要扫描的目录列表。

        Returns:
            是否成功启动。
        """
        if self.is_running("duplicate"):
            logger.warning("重复检测任务已在运行")
            return False

        worker = DuplicateWorker(
            detector=self._duplicate_detector,
            scan_dirs=scan_dirs,
        )
        self._connect_worker("duplicate", worker)
        worker.start()
        logger.info("重复检测任务已启动: %d 个目录", len(scan_dirs))
        return True

    def start_showcase(
        self,
        images_with_paths: list[tuple[ImageRecord, str]],
        output_dir: str,
        config: ShowcaseConfig | None = None,
    ) -> bool:
        """启动展示图批量生成任务。

        Args:
            images_with_paths: (ImageRecord, file_path) 列表。
            output_dir: 输出目录路径。
            config: 展示图配置，为 None 时使用默认配置。

        Returns:
            是否成功启动。
        """
        if self.is_running("showcase"):
            logger.warning("展示图任务已在运行")
            return False

        worker = ShowcaseWorker(
            generator=self._showcase_gen,
            images_with_paths=images_with_paths,
            output_dir=output_dir,
            config=config,
        )
        self._connect_worker("showcase", worker)
        worker.start()
        logger.info("展示图任务已启动")
        return True

    def start_reclassify(
        self,
        images: list[ImageRecord],
    ) -> bool:
        """启动重新分类任务。

        对已有图片记录重新执行颜色和直方图分类，
        更新数据库中的 dominant_color 和 histogram_type 字段。

        Args:
            images: 待重新分类的图片记录列表。

        Returns:
            是否成功启动。
        """
        if self.is_running("reclassify"):
            logger.warning("重新分类任务已在运行")
            return False

        worker = ReclassifyWorker(
            images=images,
            classifier=self._classifier,
            db_manager=self.db_manager,
            thumb_cache=self.thumb_cache,
        )
        self._connect_worker("reclassify", worker)
        worker.start()
        logger.info("重新分类任务已启动: %d 张图片", len(images))
        return True

    def start_timeline(
        self,
        images: list[ImageRecord],
        granularity: str = "month",
    ) -> bool:
        """启动时间轴分布计算任务。

        在后台线程计算图片按时间分布的统计数据。

        Args:
            images: 图片记录列表。
            granularity: 分组粒度，"month" / "day" / "decade"。

        Returns:
            是否成功启动。
        """
        if self.is_running("timeline"):
            logger.warning("时间轴任务已在运行")
            return False

        worker = TimelineWorker(
            images=images,
            granularity=granularity,
        )
        self._connect_worker("timeline", worker)
        worker.start()
        logger.info("时间轴任务已启动: 粒度=%s", granularity)
        return True

    def start_regenerate(
        self,
        images: list[ImageRecord],
        options: dict,
    ) -> bool:
        """启动重新生成任务。

        根据 options 执行缩略图/直方图/颜色的重新生成。

        Args:
            images: 待处理的图片记录列表。
            options: 选项字典 {"thumb": bool, "histogram": bool, "color": bool, "scope": str}。

        Returns:
            是否成功启动。
        """
        if self.is_running("regenerate"):
            logger.warning("重新生成任务已在运行")
            return False

        worker = RegenerateWorker(
            images=images,
            options=options,
            thumb_gen=self._thumb_gen,
            classifier=self._classifier,
            db_manager=self.db_manager,
            thumb_cache=self.thumb_cache,
        )
        self._connect_worker("regenerate", worker)
        worker.start()
        logger.info(
            "重新生成任务已启动: %d 张图片, 选项=%s", len(images), options
        )
        return True

    def get_thumbnail_generator(self) -> ThumbnailGenerator:
        """获取缩略图生成器实例（供 ThumbnailGrid 懒加载使用）。

        Returns:
            缩略图生成器实例。
        """
        return self._thumb_gen

    def get_image_loader(self) -> ImageLoader:
        """获取图片加载器实例。

        Returns:
            图片加载器实例。
        """
        return self._image_loader

    def cancel_task(self, task_type: str) -> bool:
        """取消指定类型的任务。

        Args:
            task_type: 任务类型。

        Returns:
            是否成功发送取消请求。
        """
        worker = self._workers.get(task_type)
        if worker is None or not worker.isRunning():
            return False
        worker.cancel()
        return True

    def _connect_worker(self, task_type: str, worker: Any) -> None:
        """连接 Worker 信号并注册到管理器。

        Args:
            task_type: 任务类型。
            worker: Worker 实例。
        """
        self._workers[task_type] = worker

        # 进度信号
        progress_signal = {
            "scan": self.scan_progress,
            "thumbnail": self.thumbnail_progress,
            "classify": self.classify_progress,
            "relink": self.relink_progress,
            "showcase": self.showcase_progress,
            "reclassify": self.reclassify_progress,
            "timeline": self.timeline_progress,
            "regenerate": self.regenerate_progress,
            "duplicate": self.duplicate_progress,
        }.get(task_type)
        if progress_signal:
            worker.progress.connect(progress_signal)

        # 完成信号
        finished_signal = {
            "scan": self.scan_finished,
            "thumbnail": self.thumbnail_finished,
            "classify": self.classify_finished,
            "relink": self.relink_finished,
            "showcase": self.showcase_finished,
            "reclassify": self.reclassify_finished,
            "timeline": self.timeline_finished,
            "regenerate": self.regenerate_finished,
            "duplicate": self.duplicate_finished,
        }.get(task_type)
        if finished_signal:
            worker.finished.connect(finished_signal)

        # 错误信号
        worker.error.connect(self.worker_error)

        # 完成后清理
        worker.finished.connect(lambda _: self._cleanup_worker(task_type))
        worker.error.connect(lambda _: self._cleanup_worker(task_type))

    def _cleanup_worker(self, task_type: str) -> None:
        """清理已完成的 Worker。

        Args:
            task_type: 任务类型。
        """
        worker = self._workers.pop(task_type, None)
        if worker is not None:
            try:
                worker.deleteLater()
            except Exception:
                pass
            logger.debug("Worker 已清理: %s", task_type)


# 类型别名，用于类型提示
class BaseWorkerLike:
    """Worker 类型提示占位类。"""

    def isRunning(self) -> bool:
        return False

    def cancel(self) -> None:
        pass

    def deleteLater(self) -> None:
        pass
