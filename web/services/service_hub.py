"""服务注册中心模块。

在应用启动时一次性创建所有后端核心实例，注入各 API 蓝图。
等价于 GUI 版的 WorkersHub，但不依赖 PyQt6/QThread。
"""

from __future__ import annotations

from config import DB_PATH, THUMBNAIL_DIR, ensure_app_data_dir
from core.classifier import Classifier
from core.exif_parser import EXIFParser
from core.hash_calculator import HashCalculator
from core.image_loader import ImageLoader
from core.relinker import Relinker
from core.scanner import FolderScanner
from core.showcase_generator import ShowcaseGenerator
from core.tag_manager import TagManager
from core.thumbnail_generator import ThumbnailGenerator
from core.virtual_folder_manager import VirtualFolderManager
from database.db_manager import DatabaseManager
from utils.logger import get_logger
from utils.settings_manager import SettingsManager
from utils.thumbnail_cache import ThumbnailCache

logger = get_logger(__name__)


class ServiceHub:
    """服务注册中心，持有所有后端核心实例。

    在 Flask 应用启动时创建一次，通过 app.config["service_hub"] 注入各蓝图。
    线程安全：DatabaseManager 使用 threading.Lock + WAL 模式，
    其他服务对象为无状态或轻状态，可安全跨线程使用。
    """

    def __init__(self) -> None:
        """初始化所有后端服务实例。"""
        ensure_app_data_dir()

        # 数据层
        self.db_manager = DatabaseManager(DB_PATH)
        self.thumb_cache = ThumbnailCache()

        # 核心服务
        self.hash_calc = HashCalculator()
        self.exif_parser = EXIFParser()
        self.image_loader = ImageLoader()
        self.thumb_gen = ThumbnailGenerator(self.thumb_cache, self.image_loader)
        self.classifier = Classifier()
        self.scanner = FolderScanner(self.db_manager)
        self.relinker = Relinker(self.db_manager, self.hash_calc)
        self.showcase_gen = ShowcaseGenerator()

        # 管理器
        self.tag_manager = TagManager(self.db_manager)
        self.tag_manager.init_preset_tags()
        self.folder_manager = VirtualFolderManager(self.db_manager)
        self.settings_mgr = SettingsManager()

        logger.info("ServiceHub 初始化完成 (db=%s)", DB_PATH)

    def close(self) -> None:
        """关闭所有资源。"""
        try:
            self.db_manager.close()
            logger.info("ServiceHub 已关闭")
        except Exception as exc:
            logger.error("关闭 ServiceHub 异常: %s", exc)
