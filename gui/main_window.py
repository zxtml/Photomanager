"""主窗口模块。

MainWindow(QMainWindow)：无边框窗口 + 自定义标题栏，三栏 QSplitter 布局，
菜单栏，初始化 WorkersHub 和 ThemeManager，连接所有信号路由，启动时触发 RelinkWorker。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QMainWindow,
    QMenuBar,
    QMessageBox,
    QSplitter,
    QWidget,
    QVBoxLayout,
)

from config import APP_DATA_DIR
from core.tag_manager import TagManager
from core.virtual_folder_manager import VirtualFolderManager
from database.db_manager import DatabaseManager
from database.models import ImageRecord
from gui.custom_title_bar import CustomTitleBar
from gui.detail_panel import DetailPanel
from gui.dialogs import (
    RelinkReportDialog,
    ScanFolderDialog,
    ShowcaseExportDialog,
    TagEditorDialog,
)
from gui.duplicate_dialog import DuplicateDialog
from gui.missing_images_dialog import MissingImagesDialog
from gui.preferences_dialog import PreferencesDialog
from gui.regenerate_dialog import RegenerateDialog
from gui.showcase_settings_dialog import ShowcaseSettingsDialog
from gui.sidebar import Sidebar
from gui.status_bar import StatusBar
from gui.theme_manager import ThemeManager
from gui.thumbnail_grid import ThumbnailGrid
from gui.timeline_panel import TimelinePanel
from gui.timeline_slider import TimelineSlider
from gui.toolbar import Toolbar
from gui.workers_hub import WorkersHub
from utils.logger import get_logger
from utils.settings_manager import SettingsManager
from utils.thumbnail_cache import ThumbnailCache
from workers.thumbnail_async_loader import ThumbnailAsyncLoader

logger = get_logger(__name__)


class MainWindow(QMainWindow):
    """主窗口。

    无边框窗口 + 自定义标题栏，三栏 QSplitter 布局：
    Sidebar | (Toolbar + ThumbnailGrid + StatusBar) | DetailPanel。
    管理所有组件的信号路由，初始化 WorkersHub 和 ThemeManager，
    启动时自动触发 RelinkWorker。

    Attributes:
        db_manager: 数据库管理器。
        thumb_cache: 缩略图缓存。
        tag_manager: 标签管理器。
        folder_manager: 虚拟文件夹管理器。
        workers_hub: Worker 生命周期管理器。
        settings_mgr: 设置管理器。
        theme_manager: 主题管理器。
        async_loader: 异步缩略图加载器。
        timeline_panel: 时间轴面板。
        title_bar: 自定义标题栏。
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        parent: Any = None,
    ) -> None:
        """初始化主窗口。

        Args:
            db_manager: 数据库管理器实例。
            parent: 父窗口。
        """
        super().__init__(parent)
        self.db_manager = db_manager
        self.thumb_cache = ThumbnailCache()
        self.tag_manager = TagManager(db_manager)
        self.folder_manager = VirtualFolderManager(db_manager)
        self.workers_hub = WorkersHub(db_manager, self.thumb_cache)

        # 活跃筛选器字典 {"color": "蓝绿", "histogram": "中长调", "time": "2024-01"}
        self._active_filters: dict[str, str] = {}

        # 设置管理器
        self.settings_mgr = SettingsManager()

        # 主题管理器（注入 settings_mgr 用于持久化）
        self.theme_manager = ThemeManager(settings_mgr=self.settings_mgr)

        # 设置无边框窗口（保留任务栏最小化能力）
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowMinimizeButtonHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.setWindowTitle("PhotoManager - 智能图片管理")
        self.setMinimumSize(1200, 800)

        self._setup_ui()
        self._setup_menu()
        self._connect_signals()
        self._refresh_sidebar()

        # 检查自动打标模型依赖
        self._check_model_dependencies()

        # 设置缩略图生成器到网格
        self.thumbnail_grid.set_thumbnail_generator(
            self.workers_hub.get_thumbnail_generator()
        )

        # 创建异步缩略图加载器并注入到网格
        self.async_loader = ThumbnailAsyncLoader(
            self.workers_hub.get_thumbnail_generator()
        )
        self.thumbnail_grid.set_thumbnail_async_loader(self.async_loader)

        # 连接异步加载器状态到停止按钮
        self.async_loader.started.connect(
            lambda: self.toolbar.set_stop_button_enabled(True)
        )
        self.async_loader.finished.connect(
            lambda: self.toolbar.set_stop_button_enabled(False)
        )

        # 应用默认主题（从 SettingsManager 读取）
        self._apply_default_theme()

        # 初始加载图片
        self._load_all_images()

        # 启动时自动触发重链检测
        self._start_auto_relink()

        logger.info("MainWindow 初始化完成")

    def _setup_ui(self) -> None:
        """构建主窗口 UI。"""
        # 中央容器（带圆角背景，由 QSS 主题控制）
        self._central_widget = QWidget()
        self._central_widget.setObjectName("CentralWidget")

        main_layout = QVBoxLayout(self._central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 自定义标题栏
        self.title_bar = CustomTitleBar("PhotoManager - 智能图片管理", self)
        main_layout.addWidget(self.title_bar)

        # 菜单栏（作为 widget 嵌入布局）
        self._menu_bar = QMenuBar()
        self._menu_bar.setStyleSheet("QMenuBar { background: transparent; border: none; }")
        main_layout.addWidget(self._menu_bar)

        # 三栏布局
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # 左栏：侧边栏
        self.sidebar = Sidebar()
        self.sidebar.set_db_manager(self.db_manager)
        splitter.addWidget(self.sidebar)

        # 中栏：工具栏 + 缩略图网格 + 状态栏
        center_widget = QWidget()
        center_layout = QVBoxLayout(center_widget)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(0)

        self.toolbar = Toolbar()
        center_layout.addWidget(self.toolbar)

        # 时间轴面板（可折叠，嵌入工具栏下方）
        self.timeline_panel = TimelinePanel()
        self.timeline_panel.setMaximumHeight(140)
        self.timeline_panel.setVisible(False)
        center_layout.addWidget(self.timeline_panel)

        # 横向时间轴滑轨
        self.timeline_slider = TimelineSlider()
        center_layout.addWidget(self.timeline_slider)

        self.thumbnail_grid = ThumbnailGrid()
        center_layout.addWidget(self.thumbnail_grid, 1)

        self.status_bar = StatusBar()
        center_layout.addWidget(self.status_bar)

        splitter.addWidget(center_widget)

        # 右栏：详情面板
        self.detail_panel = DetailPanel()
        splitter.addWidget(self.detail_panel)

        # 设置分割比例
        splitter.setSizes([200, 700, 300])

        main_layout.addWidget(splitter, 1)

        self.setCentralWidget(self._central_widget)

    def _setup_menu(self) -> None:
        """构建菜单栏。"""
        # 文件菜单
        file_menu = self._menu_bar.addMenu("文件")
        scan_action = QAction("扫描文件夹...", self)
        scan_action.triggered.connect(self._on_scan_clicked)
        file_menu.addAction(scan_action)

        incremental_action = QAction("增量扫描...", self)
        incremental_action.triggered.connect(self._on_incremental_clicked)
        file_menu.addAction(incremental_action)

        file_menu.addSeparator()

        exit_action = QAction("退出", self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # 编辑菜单
        edit_menu = self._menu_bar.addMenu("编辑")
        preferences_action = QAction("偏好设置...", self)
        preferences_action.triggered.connect(self._show_preferences)
        edit_menu.addAction(preferences_action)

        # 视图菜单
        view_menu = self._menu_bar.addMenu("视图")
        no_classify_action = QAction("无分类", self)
        no_classify_action.triggered.connect(lambda: self._on_classify_changed("none"))
        view_menu.addAction(no_classify_action)

        time_classify_action = QAction("按时间分类", self)
        time_classify_action.triggered.connect(lambda: self._on_classify_changed("time"))
        view_menu.addAction(time_classify_action)

        size_classify_action = QAction("按大小分类", self)
        size_classify_action.triggered.connect(lambda: self._on_classify_changed("size"))
        view_menu.addAction(size_classify_action)

        color_classify_action = QAction("按颜色分类", self)
        color_classify_action.triggered.connect(lambda: self._on_classify_changed("color"))
        view_menu.addAction(color_classify_action)

        histogram_classify_action = QAction("按直方图分类", self)
        histogram_classify_action.triggered.connect(lambda: self._on_classify_changed("histogram"))
        view_menu.addAction(histogram_classify_action)

        # 工具菜单
        tools_menu = self._menu_bar.addMenu("工具")
        relink_action = QAction("检测缺失文件...", self)
        relink_action.triggered.connect(self._on_manual_relink)
        tools_menu.addAction(relink_action)

        missing_action = QAction("处理未链接图片...", self)
        missing_action.triggered.connect(self._on_missing_images)
        tools_menu.addAction(missing_action)

        duplicate_action = QAction("检测重复照片...", self)
        duplicate_action.triggered.connect(self._on_detect_duplicates)
        tools_menu.addAction(duplicate_action)

        reclassify_action = QAction("重新分类", self)
        reclassify_action.triggered.connect(self._on_reclassify)
        tools_menu.addAction(reclassify_action)

        timeline_action = QAction("显示时间轴", self)
        timeline_action.triggered.connect(self._on_toggle_timeline)
        tools_menu.addAction(timeline_action)

        clear_cache_action = QAction("清理缩略图缓存", self)
        clear_cache_action.triggered.connect(self._on_clear_cache)
        tools_menu.addAction(clear_cache_action)

        tools_menu.addSeparator()

        gen_histogram_action = QAction("生成直方图分类", self)
        gen_histogram_action.triggered.connect(self._on_generate_histogram)
        tools_menu.addAction(gen_histogram_action)

        gen_color_action = QAction("生成颜色分类", self)
        gen_color_action.triggered.connect(self._on_generate_color)
        tools_menu.addAction(gen_color_action)

        tools_menu.addSeparator()

        check_action = QAction("检测分类状态...", self)
        check_action.triggered.connect(self._on_check_classification)
        tools_menu.addAction(check_action)

        fix_time_action = QAction("修复缺失时间...", self)
        fix_time_action.triggered.connect(self._on_fix_missing_time)
        tools_menu.addAction(fix_time_action)

        tools_menu.addSeparator()

        auto_tag_action = QAction("自动打标...", self)
        auto_tag_action.triggered.connect(self._on_auto_tag)
        tools_menu.addAction(auto_tag_action)

        geo_action = QAction("解析GPS地理位置...", self)
        geo_action.triggered.connect(self._on_parse_gps)
        tools_menu.addAction(geo_action)

        map_action = QAction("地图视图", self)
        map_action.triggered.connect(self._on_show_map)
        tools_menu.addAction(map_action)

        # 帮助菜单
        help_menu = self._menu_bar.addMenu("帮助")
        about_action = QAction("关于", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _connect_signals(self) -> None:
        """连接所有信号槽。"""
        # 工具栏信号
        self.toolbar.scan_clicked.connect(self._on_scan_clicked)
        self.toolbar.incremental_clicked.connect(self._on_incremental_clicked)
        self.toolbar.classify_changed.connect(self._on_classify_changed)
        self.toolbar.search_submitted.connect(self._on_search_submitted)
        self.toolbar.theme_changed.connect(self._on_theme_changed)
        self.toolbar.stop_clicked.connect(self._on_stop_clicked)

        # 侧边栏信号
        self.sidebar.navigation_changed.connect(self._on_navigation_changed)
        self.sidebar.tag_selected.connect(self._on_tag_selected)
        self.sidebar.create_tag_requested.connect(self._on_create_tag)
        self.sidebar.filter_requested.connect(self._on_filter_requested)
        self.sidebar.request_time_years.connect(self._on_request_time_years)
        self.sidebar.request_time_months.connect(self._on_request_time_months)
        self.sidebar.request_time_days.connect(self._on_request_time_days)

        # 缩略图网格信号
        self.thumbnail_grid.image_selected.connect(self._on_image_selected)
        self.thumbnail_grid.image_double_clicked.connect(self._on_image_double_clicked)
        self.thumbnail_grid.showcase_context_requested.connect(
            self._on_showcase_context_requested
        )
        self.thumbnail_grid.tag_context_requested.connect(
            self._on_tag_requested
        )
        self.thumbnail_grid.delete_index_requested.connect(
            self._on_delete_index
        )
        self.thumbnail_grid.batch_tag_requested.connect(
            self._on_batch_tag
        )
        self.thumbnail_grid.batch_delete_requested.connect(
            self._on_batch_delete
        )
        self.thumbnail_grid.open_folder_requested.connect(
            self._on_open_folder
        )
        self.thumbnail_grid.open_with_requested.connect(
            self._on_open_with
        )
        self.thumbnail_grid.view_histogram_requested.connect(
            self._on_view_histogram
        )
        self.thumbnail_grid.view_color_requested.connect(
            self._on_view_color
        )

        # 时间轴信号
        self.timeline_panel.timeline_clicked.connect(self._on_timeline_clicked)
        self.timeline_slider.time_selected.connect(self._on_timeline_selected)

        # 详情面板信号
        self.detail_panel.favorite_toggled.connect(self._on_favorite_toggled)
        self.detail_panel.showcase_requested.connect(self._on_showcase_requested)
        self.detail_panel.tag_requested.connect(self._on_tag_requested)

        # WorkersHub 信号
        self.workers_hub.scan_progress.connect(self.status_bar.update_progress)
        self.workers_hub.scan_finished.connect(self._on_scan_finished)
        self.workers_hub.thumbnail_progress.connect(self.status_bar.update_progress)
        self.workers_hub.thumbnail_finished.connect(self._on_thumbnail_finished)
        self.workers_hub.classify_progress.connect(self.status_bar.update_progress)
        self.workers_hub.classify_finished.connect(self._on_classify_finished)
        self.workers_hub.relink_progress.connect(self.status_bar.update_progress)
        self.workers_hub.relink_finished.connect(self._on_relink_finished)
        self.workers_hub.showcase_progress.connect(self.status_bar.update_progress)
        self.workers_hub.showcase_finished.connect(self._on_showcase_finished)
        self.workers_hub.reclassify_progress.connect(self.status_bar.update_progress)
        self.workers_hub.reclassify_finished.connect(self._on_reclassify_finished)
        self.workers_hub.timeline_progress.connect(self.status_bar.update_progress)
        self.workers_hub.timeline_finished.connect(self._on_timeline_finished)
        self.workers_hub.regenerate_progress.connect(self.status_bar.update_progress)
        self.workers_hub.regenerate_finished.connect(self._on_regenerate_finished)
        self.workers_hub.duplicate_progress.connect(self.status_bar.update_progress)
        self.workers_hub.duplicate_finished.connect(self._on_duplicate_finished)
        self.workers_hub.worker_error.connect(self._on_worker_error)

    def _apply_default_theme(self) -> None:
        """应用默认主题并初始化主题选择器。

        从 SettingsManager 读取上次保存的主题，若无则使用默认主题。
        """
        app = QApplication.instance()
        if app is not None:
            self.theme_manager.set_app(app)

        # 从 SettingsManager 读取上次保存的主题
        saved_theme = self.settings_mgr.get_theme()
        if saved_theme and saved_theme in self.theme_manager.themes:
            self.theme_manager.current_theme = saved_theme
            logger.info("从设置加载主题: %s", saved_theme)
        else:
            saved_theme = self.theme_manager.get_current_theme()

        # 初始化工具栏主题选择器
        theme_names = self.theme_manager.get_theme_names()
        current = self.theme_manager.get_current_theme()
        self.toolbar.setup_themes(theme_names, current)

        # 应用主题
        self.theme_manager.apply_theme(current)

    def _on_theme_changed(self, theme_key: str) -> None:
        """主题切换回调。

        Args:
            theme_key: 主题键名。
        """
        success = self.theme_manager.apply_theme(theme_key)
        if success:
            logger.info("主题切换: %s", theme_key)
        else:
            logger.warning("主题切换失败: %s", theme_key)

    def _refresh_sidebar(self) -> None:
        """刷新侧边栏的标签列表、地理分类和时间分类。"""
        tags = self.tag_manager.get_all_tags()
        self.sidebar.refresh_tags(tags)
        self.sidebar.refresh_geo()

        # 主动加载时间分类年份（不等用户展开节点）
        years = self.db_manager.get_distinct_years()
        self.sidebar.load_time_years(years)

        # 刷新横向时间轴滑轨数据
        self._refresh_timeline()

    def _load_all_images(self) -> None:
        """加载所有图片到网格。"""
        images = self.db_manager.get_all_images()
        self.thumbnail_grid.load_images(images)
        self.status_bar.update_count(len(images))
        logger.info("加载 %d 张图片", len(images))

    # ── 工具栏回调 ──────────────────────────────────────────

    def _on_scan_clicked(self) -> None:
        """扫描按钮点击回调。"""
        folder = ScanFolderDialog.get_folder(self)
        if not folder:
            return
        self.workers_hub.start_scan(folder, incremental=False)

    def _on_incremental_clicked(self) -> None:
        """增量扫描按钮点击回调。"""
        folder = ScanFolderDialog.get_folder(self)
        if not folder:
            return
        self.workers_hub.start_scan(folder, incremental=True)

    def _on_classify_changed(self, dimension: str) -> None:
        """分类维度变更回调。

        Args:
            dimension: 分类维度。
        """
        if dimension == "none":
            self._load_all_images()
            return

        images = self.db_manager.get_all_images()
        if not images:
            QMessageBox.information(self, "提示", "暂无图片可分类")
            return

        self.workers_hub.start_classify(images, dimension)

    def _on_search_submitted(self, keyword: str) -> None:
        """搜索回调。

        Args:
            keyword: 搜索关键词。
        """
        results = self.db_manager.search_images(keyword)
        self.thumbnail_grid.load_images(results)
        self.status_bar.update_count(len(results))
        logger.info("搜索 '%s' 结果: %d 张", keyword, len(results))

    # ── 侧边栏回调 ──────────────────────────────────────────

    def _on_navigation_changed(self, nav_type: str) -> None:
        """导航变更回调。

        切换到"所有图片"或"喜爱"时清除活跃筛选器。

        Args:
            nav_type: 导航类型。
        """
        # 清除活跃筛选器
        if self._active_filters:
            self._active_filters.clear()
            self.sidebar.set_active_filters({})

        if nav_type == "all":
            self._load_all_images()
        elif nav_type == "favorites":
            favorites = self.db_manager.get_favorite_images()
            self.thumbnail_grid.load_images(favorites)
            self.status_bar.update_count(len(favorites))
        elif nav_type == "untagged":
            untagged = self._get_untagged_images()
            self.thumbnail_grid.load_images(untagged)
            self.status_bar.update_count(len(untagged))

    def _get_untagged_images(self) -> list:
        """获取未标注的图片（没有任何标签的图片，与自动打标无关）。"""
        try:
            all_images = self.db_manager.get_all_images()
            untagged = []
            for img in all_images:
                if not img.id:
                    continue
                tags = self.tag_manager.get_image_tags(img.id)
                if not tags:
                    untagged.append(img)
            return untagged
            return untagged
        except Exception as exc:
            logger.warning("获取未标注图片失败: %s", exc)
            return []

    def _on_tag_selected(self, tag_id: int) -> None:
        """标签选中回调。

        Args:
            tag_id: 标签 ID。
        """
        images = self.db_manager.get_images_by_tag(tag_id)
        self.thumbnail_grid.load_images(images)
        self.status_bar.update_count(len(images))

    def _on_create_tag(self) -> None:
        """创建自定义标签回调。

        弹出输入对话框获取标签名称，创建后刷新侧边栏。
        """
        from PyQt6.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(
            self, "添加自定义标签", "标签名称:"
        )
        if ok and name.strip():
            tag_id = self.tag_manager.create_tag(name.strip())
            if tag_id is not None:
                self._refresh_sidebar()
                logger.info("自定义标签已创建: %s", name.strip())
            else:
                QMessageBox.warning(self, "失败", f"创建标签失败: {name.strip()}")

    def _on_filter_requested(self, filter_str: str) -> None:
        """侧边栏筛选请求回调。

        解析 "prefix:value" 格式的筛选请求，toggle 该筛选条件，
        然后将所有活跃筛选条件以 AND 逻辑组合查询并更新网格。

        支持颜色/直方图/时间分类同时筛选。

        Args:
            filter_str: 筛选字符串，格式如 "color:蓝绿" / "histogram:中长调" / "time:2024-01"。
        """
        if not filter_str:
            return

        parts = filter_str.split(":", 1)
        if len(parts) != 2:
            return

        prefix, value = parts[0], parts[1]

        # Toggle：如果该分类已有相同值则取消，否则设置
        if self._active_filters.get(prefix) == value:
            del self._active_filters[prefix]
            logger.info("取消筛选: %s=%s", prefix, value)
        else:
            self._active_filters[prefix] = value
            logger.info("添加筛选: %s=%s", prefix, value)

        # 更新侧边栏选中状态
        self.sidebar.set_active_filters(dict(self._active_filters))

        # 应用组合筛选
        images = self._apply_combined_filters()
        self.thumbnail_grid.load_images(images)
        self.status_bar.update_count(len(images))
        logger.info("组合筛选 %s: %d 张图片", self._active_filters, len(images))

        # 时间筛选时同步滑轨和时间轴面板（source="" 表示两者都同步）
        if prefix == "time":
            time_value = self._active_filters.get("time", "")
            self.timeline_slider.set_current_by_prefix(time_value)
            self.timeline_panel.highlight_by_prefix(time_value)

    def _apply_combined_filters(self) -> list[ImageRecord]:
        """应用所有活跃筛选条件，返回满足全部条件的图片列表（AND 逻辑）。

        Returns:
            筛选后的图片记录列表。无活跃筛选时返回全部图片。
        """
        if not self._active_filters:
            return self.db_manager.get_all_images()

        # 从第一个筛选条件开始获取候选集，然后逐个条件过滤
        all_images = self.db_manager.get_all_images()
        result = all_images

        for prefix, value in self._active_filters.items():
            if prefix == "color":
                color_set = set(
                    img.id for img in self.db_manager.get_images_by_color_category(value)
                    if img.id is not None
                )
                result = [img for img in result if img.id in color_set]
            elif prefix == "histogram":
                hist_set = set(
                    img.id for img in self.db_manager.get_images_by_histogram_type(value)
                    if img.id is not None
                )
                result = [img for img in result if img.id in hist_set]
            elif prefix == "time":
                result = [
                    img for img in result
                    if img.shoot_time and img.shoot_time.startswith(value)
                ]
            elif prefix == "geo":
                # value 格式: "country:province:city"
                # 最多分3段，防止国家/省份/城市中包含 ":" 字符时出错
                geo_parts = value.split(":", 2)
                country = geo_parts[0] if len(geo_parts) > 0 and geo_parts[0] else None
                province = geo_parts[1] if len(geo_parts) > 1 and geo_parts[1] else None
                city = geo_parts[2] if len(geo_parts) > 2 and geo_parts[2] else None
                geo_set = set(
                    img.id for img in self.db_manager.get_images_by_geo(country, province, city)
                    if img.id is not None
                )
                result = [img for img in result if img.id in geo_set]

        return result

    def _on_request_time_years(self) -> None:
        """请求时间分类年份列表回调。"""
        years = self.db_manager.get_distinct_years()
        self.sidebar.load_time_years(years)
        logger.info("时间分类年份: %s", years)

    def _on_request_time_months(self, year: str) -> None:
        """请求指定年份的月份列表回调。

        Args:
            year: 年份字符串（如 "2024"）。
        """
        months = self.db_manager.get_distinct_months(year)
        self.sidebar.load_time_months(year, months)
        logger.info("时间分类 %s 年月份: %s", year, months)

    def _on_request_time_days(self, year: str, month: str) -> None:
        """请求指定年月的日期列表回调。

        Args:
            year: 年份字符串。
            month: 月份字符串。
        """
        days = self.db_manager.get_distinct_days(year, month)
        self.sidebar.load_time_days(year, month, days)
        logger.info("时间分类 %s-%s 日期: %s", year, month, days)

    def _on_stop_clicked(self) -> None:
        """停止按钮点击回调，取消异步缩略图加载和批量生成任务。"""
        # 取消异步缩略图加载器（懒加载）
        if hasattr(self, "async_loader") and self.async_loader is not None:
            self.async_loader.cancel()
        # 取消批量缩略图生成任务
        self.workers_hub.cancel_task("thumbnail")
        self.toolbar.set_stop_button_enabled(False)
        logger.info("已请求停止缩略图生成")

    def _on_delete_index(self, image_id: int) -> None:
        """删除单个图片的数据库索引（不删除文件）。

        Args:
            image_id: 图片 ID。
        """
        image = self.db_manager.get_image_by_id(image_id)
        if not image:
            return

        reply = QMessageBox.question(
            self, "确认删除索引",
            f"将从数据库中删除以下图片的索引记录（不会删除文件）：\n"
            f"  {image.filename}\n\n是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        # 删除缩略图缓存
        if image.file_hash:
            try:
                self.thumb_cache.delete(image.file_hash)
            except Exception:
                pass

        # 删除数据库记录
        self.db_manager.delete_image(image_id)
        self._load_all_images()
        self._refresh_sidebar()
        logger.info("已删除图片索引: id=%d, %s", image_id, image.filename)

    def _on_batch_tag(self, image_ids: list) -> None:
        """批量编辑标签。

        打开标签编辑对话框，选择的标签将应用到所有选中图片。

        Args:
            image_ids: 图片 ID 列表。
        """
        if not image_ids:
            return

        all_tags = self.tag_manager.get_all_tags()

        # 用第一张图片的当前标签作为初始选中
        current_tags = self.tag_manager.get_image_tags(image_ids[0])
        current_tag_ids = [t.id for t in current_tags if t.id is not None]

        dialog = TagEditorDialog(all_tags, current_tag_ids, self)
        dialog.setWindowTitle(f"批量编辑标签 ({len(image_ids)} 张图片)")
        if dialog.exec() == dialog.DialogCode.Accepted:
            selected_ids = dialog.get_selected_tag_ids()
            new_tag_name = dialog.get_new_tag_name()

            # 创建新标签
            if new_tag_name:
                new_tag_id = self.tag_manager.create_tag(new_tag_name)
                if new_tag_id is not None:
                    selected_ids.append(new_tag_id)

            # 对每张图片应用选中的标签（添加+移除）
            for img_id in image_ids:
                existing = self.tag_manager.get_image_tags(img_id)
                existing_ids = {t.id for t in existing if t.id is not None}

                # 添加新选中的
                for tag_id in selected_ids:
                    if tag_id not in existing_ids:
                        self.tag_manager.add_tag_to_image(img_id, tag_id)

                # 移除未选中的（取消标签）
                for tag_id in existing_ids:
                    if tag_id not in selected_ids:
                        self.tag_manager.remove_tag_from_image(img_id, tag_id)

            self._refresh_sidebar()
            logger.info("批量打标签完成: %d 张图片, %d 个标签", len(image_ids), len(selected_ids))
            QMessageBox.information(
                self, "完成", f"已为 {len(image_ids)} 张图片添加标签",
            )

    def _on_batch_delete(self, image_ids: list) -> None:
        """批量删除图片索引（不删除文件）。

        Args:
            image_ids: 图片 ID 列表。
        """
        if not image_ids:
            return

        reply = QMessageBox.question(
            self, "确认批量删除",
            f"将从数据库中删除 {len(image_ids)} 张图片的索引记录\n"
            f"（不会删除实际文件）。\n\n是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        deleted = 0
        for img_id in image_ids:
            image = self.db_manager.get_image_by_id(img_id)
            if image and image.file_hash:
                try:
                    self.thumb_cache.delete(image.file_hash)
                except Exception:
                    pass
            self.db_manager.delete_image(img_id)
            deleted += 1

        self._load_all_images()
        self._refresh_sidebar()
        logger.info("批量删除索引完成: %d 张", deleted)
        QMessageBox.information(self, "完成", f"已删除 {deleted} 条索引")

    def _on_regenerate(self) -> None:
        """重新生成回调，打开对话框选择重新生成选项。"""
        images = self.db_manager.get_all_images()
        if not images:
            QMessageBox.information(self, "提示", "暂无图片可重新生成")
            return

        dialog = RegenerateDialog(images, self)
        dialog.regenerate_requested.connect(self._on_regenerate_confirmed)
        dialog.exec()

    def _on_regenerate_confirmed(self, selected_images: list) -> None:
        """重新生成确认回调。

        Args:
            selected_images: 选中的图片记录列表。
        """
        if not selected_images:
            return

        # 默认重新生成缩略图
        options = {"thumb": True, "histogram": False, "color": False}
        self.workers_hub.start_regenerate(selected_images, options)
        logger.info("重新生成任务已启动: %d 张图片", len(selected_images))

    def _on_regenerate_finished(self, result: dict) -> None:
        """重新生成完成回调。

        Args:
            result: 结果字典。
        """
        processed = result.get("processed", 0)
        total = result.get("total", 0)
        failed = result.get("failed", 0)
        self.status_bar.set_ready()
        self._load_all_images()
        logger.info(
            "重新生成完成: %d/%d, 失败 %d", processed, total, failed
        )
        QMessageBox.information(
            self, "完成",
            f"重新生成完成: {processed}/{total} 张" +
            (f"，失败 {failed}" if failed > 0 else ""),
        )

    def _on_fix_missing_time(self) -> None:
        """修复缺失拍摄时间的图片记录。

        查询数据库中 shoot_time 为 NULL 或空字符串的记录，
        重新解析 EXIF（含文件修改时间回退），更新数据库。
        """
        images = self.db_manager.get_images_with_null_shoot_time()
        if not images:
            QMessageBox.information(self, "提示", "没有缺失时间的图片，无需修复")
            return

        reply = QMessageBox.question(
            self, "确认",
            f"发现 {len(images)} 张缺失拍摄时间的图片，\n"
            f"将重新提取 EXIF 时间或回退文件修改时间。\n是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        from core.exif_parser import EXIFParser

        parser = EXIFParser()
        fixed = 0
        failed = 0
        self.status_bar.update_progress(0, f"修复缺失时间: 0/{len(images)}")

        for i, img in enumerate(images):
            if img.id is None or not img.path:
                failed += 1
                continue
            try:
                exif_data = parser.parse(img.path)
                if exif_data.shoot_time:
                    self.db_manager.update_image_fields(
                        img.id, {"shoot_time": exif_data.shoot_time}
                    )
                    fixed += 1
                    logger.debug("修复时间: %s -> %s", img.filename, exif_data.shoot_time)
                else:
                    failed += 1
            except Exception as exc:
                logger.error("修复时间失败: %s, %s", img.path, exc)
                failed += 1

            percent = int((i + 1) / len(images) * 100)
            self.status_bar.update_progress(percent, f"修复缺失时间: {i+1}/{len(images)}")

        self.status_bar.set_ready()
        self._load_all_images()
        self._refresh_sidebar()
        logger.info("修复缺失时间完成: 修复 %d, 失败 %d", fixed, failed)
        QMessageBox.information(
            self, "完成",
            f"修复完成: 成功 {fixed} 张" +
            (f"，失败 {failed}" if failed > 0 else ""),
        )

    def _on_generate_histogram(self) -> None:
        """为所有图片生成直方图分类。"""
        images = self.db_manager.get_all_images()
        if not images:
            QMessageBox.information(self, "提示", "暂无图片")
            return

        reply = QMessageBox.question(
            self, "确认",
            f"将对 {len(images)} 张图片生成直方图分类，是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        options = {"thumb": False, "histogram": True, "color": False}
        self.workers_hub.start_regenerate(images, options)
        logger.info("直方图分类任务已启动: %d 张", len(images))

    def _on_generate_color(self) -> None:
        """为所有图片生成颜色分类。"""
        images = self.db_manager.get_all_images()
        if not images:
            QMessageBox.information(self, "提示", "暂无图片")
            return

        reply = QMessageBox.question(
            self, "确认",
            f"将对 {len(images)} 张图片生成颜色分类，是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        options = {"thumb": False, "histogram": False, "color": True}
        self.workers_hub.start_regenerate(images, options)
        logger.info("颜色分类任务已启动: %d 张", len(images))

    def _on_check_classification(self) -> None:
        """检测直方图和颜色分类的生成状态。"""
        images = self.db_manager.get_all_images()
        if not images:
            QMessageBox.information(self, "提示", "暂无图片")
            return

        total = len(images)
        has_histogram = sum(1 for img in images if img.histogram_type)
        has_color = sum(1 for img in images if img.dominant_color)
        missing_histogram = total - has_histogram
        missing_color = total - has_color

        msg = (
            f"图片总数: {total}\n\n"
            f"直方图分类:\n"
            f"  已生成: {has_histogram} / {total}\n"
            f"  未生成: {missing_histogram}\n\n"
            f"颜色分类:\n"
            f"  已生成: {has_color} / {total}\n"
            f"  未生成: {missing_color}\n"
        )
        if missing_histogram > 0 or missing_color > 0:
            msg += "\n建议: 使用「工具 → 生成直方图分类」和「生成颜色分类」补全。"

        QMessageBox.information(self, "分类状态", msg)

    def _on_view_histogram(self, image_id: int) -> None:
        """查看图片的直方图分类信息。

        Args:
            image_id: 图片 ID。
        """
        image = self.db_manager.get_image_by_id(image_id)
        if not image:
            return

        hist_type = image.histogram_type or "未分类"
        msg = f"文件: {image.filename}\n直方图分类: {hist_type}"

        if image.histogram_type:
            msg += "\n\n(7调分类: 中长调/中短调/暗长调/暗短调/亮长调/亮短调/U调)"

        QMessageBox.information(self, "直方图分类", msg)

    def _on_view_color(self, image_id: int) -> None:
        """查看图片的颜色分类信息。

        Args:
            image_id: 图片 ID。
        """
        image = self.db_manager.get_image_by_id(image_id)
        if not image:
            return

        color_type = image.dominant_color or "未分类"
        msg = f"文件: {image.filename}\n颜色分类: {color_type}"

        if image.dominant_color:
            msg += "\n\n(6组分类: 黄紫/黄绿/蓝绿/蓝紫/黑白/彩色)"

        QMessageBox.information(self, "颜色分类", msg)

    def _check_model_dependencies(self) -> None:
        """启动时检查自动打标模型依赖，缺失则弹出安装对话框。

        打包后的 exe (sys.frozen) 已经包含所有打包的模型依赖，跳过检查避免误报。
        """
        # 打包后的 exe 跳过依赖检查（PyInstaller 已打包所有模型）
        if getattr(sys, "frozen", False):
            logger.info("打包模式运行，跳过模型依赖检查")
            return
        try:
            from gui.model_install_dialog import check_missing_dependencies, ModelInstallDialog
            missing = check_missing_dependencies()
            if missing:
                logger.info("检测到缺失模型依赖: %s", [m[0] for m in missing])
                dialog = ModelInstallDialog(missing, self)
                dialog.exec()
        except Exception as exc:
            logger.warning("模型依赖检查失败: %s", exc)

    def _on_auto_tag(self) -> None:
        """自动打标：基于传统CV特征为图片生成标签。"""
        images = self.db_manager.get_all_images()
        if not images:
            QMessageBox.information(self, "提示", "暂无图片")
            return

        # 自动打标确认
        reply = QMessageBox.question(
            self, "自动打标",
            f"将对没有标签且未进行过自动打标的图片进行分析\n"
            f"（鸟/猫/狗/人像/风景/静物/星星，五层多模型融合）。\n\n"
            f"⚠ 注意：并非所有图片都会被打标。\n"
            f"置信度 \u2265 70% 才会自动打标，低于阈值的不会打标。\n"
            f"算法具有一定偶然性，结果仅供参考，可在详情面板手动修正。\n\n"
            f"已有标签或已自动打标过的图片将自动跳过。\n"
            f"是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        from workers.auto_tag_worker import AutoTagWorker

        self._auto_tag_worker = AutoTagWorker(
            self.db_manager, self.tag_manager,
            thumb_cache=self.thumb_cache,
        )
        self._auto_tag_worker.progress.connect(
            lambda p, m: self.status_bar.update_progress(p, m)
        )
        self._auto_tag_worker.finished.connect(self._on_auto_tag_finished)
        self._auto_tag_worker.start()
        self.status_bar.update_progress(0, "自动打标启动中...")
        logger.info("自动打标任务已启动")

    def _on_auto_tag_finished(self, result: dict) -> None:
        """自动打标完成回调。"""
        self.status_bar.set_ready()
        if "error" in result:
            QMessageBox.warning(self, "失败", f"自动打标失败: {result['error']}")
            return
        processed = result.get("processed", 0)
        tagged = result.get("tagged", 0)
        skipped = result.get("skipped", 0)
        analyzed = processed - skipped
        self._refresh_sidebar()
        logger.info("自动打标完成: 总计 %d, 跳过 %d, 分析 %d, 打标 %d", processed, skipped, analyzed, tagged)
        QMessageBox.information(
            self, "完成",
            f"自动打标完成\n"
            f"此次已打标: {tagged} 张",
        )

    def _on_parse_gps(self) -> None:
        """解析图片GPS地理位置。"""
        images = self.db_manager.get_all_images()
        if not images:
            QMessageBox.information(self, "提示", "暂无图片")
            return

        reply = QMessageBox.question(
            self, "确认",
            f"将对 {len(images)} 张图片解析GPS地理位置信息。\n"
            f"（离线逆地理编码，首次使用需加载数据库）\n是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        from workers.geo_worker import GeoWorker

        self._geo_worker = GeoWorker(self.db_manager)
        self._geo_worker.progress.connect(
            lambda p, m: self.status_bar.update_progress(p, m)
        )
        self._geo_worker.finished.connect(self._on_parse_gps_finished)
        self._geo_worker.start()
        self.status_bar.update_progress(0, "GPS解析启动中...")
        logger.info("GPS解析任务已启动")

    def _on_parse_gps_finished(self, result: dict) -> None:
        """GPS解析完成回调。"""
        self.status_bar.set_ready()
        if "error" in result:
            QMessageBox.warning(self, "失败", f"GPS解析失败: {result['error']}")
            return
        processed = result.get("processed", 0)
        geo_found = result.get("geo_found", 0)
        skipped = result.get("skipped", 0)
        logger.info("GPS解析完成: 处理 %d, 有GPS %d, 跳过 %d", processed, geo_found, skipped)
        # 刷新侧边栏地理分类
        self.sidebar.refresh_geo()
        QMessageBox.information(
            self, "完成",
            f"GPS解析完成\n此次已找到GPS: {geo_found} 张\n跳过（已解析过）: {skipped} 张",
        )

    def _on_show_map(self) -> None:
        """显示地图视图。"""
        from gui.map_view import MapView
        from PyQt6.QtWidgets import QDialog, QVBoxLayout

        dialog = QDialog(self)
        dialog.setWindowTitle("地图视图 - PhotoManager")
        dialog.setMinimumSize(900, 600)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)

        map_view = MapView()
        layout.addWidget(map_view)

        # 获取地理统计
        geo_stats = self.db_manager.get_geo_stats()
        if geo_stats:
            map_view.update_map(geo_stats)
            map_view.location_selected.connect(
                lambda country, province, city: self._on_map_location_selected(dialog, country, province, city)
            )
        else:
            map_view.update_map([])

        dialog.exec()

    def _on_map_location_selected(self, dialog, country: str, province: str, city: str = "") -> None:
        """地图标记点击回调，筛选对应位置图片。"""
        dialog.close()
        # base64 解码
        import base64
        try:
            country = base64.b64decode(country).decode("utf-8") if country else ""
            province = base64.b64decode(province).decode("utf-8") if province else ""
            city = base64.b64decode(city).decode("utf-8") if city else ""
        except Exception:
            pass
        # 用 get_images_by_geo 筛选
        filtered = self.db_manager.get_images_by_geo(
            country if country and country != "未知" else None,
            province if province and province != "未知" else None,
            city if city and city != "未知" else None,
        )

        self.thumbnail_grid.load_images(filtered)
        self.status_bar.update_count(len(filtered))
        self.status_bar.showMessage(f"地图筛选: {country} {province} {city} ({len(filtered)} 张)")
        logger.info("地图筛选: %s %s %s, %d 张", country, province, city, len(filtered))

    # ── 缩略图网格回调 ──────────────────────────────────────

    def _on_image_selected(self, image_id: int) -> None:
        """图片选中回调。

        Args:
            image_id: 图片 ID。
        """
        image = self.db_manager.get_image_by_id(image_id)
        if image:
            self.detail_panel.display_image(image)
            # 加载地理位置信息
            geo = self.db_manager.get_geo_location(image_id)
            self.detail_panel.set_geo_info(geo)

    def _on_image_double_clicked(self, path: str) -> None:
        """图片双击回调，用系统默认图片浏览器打开。

        Args:
            path: 图片文件路径。
        """
        import sys
        import os
        import subprocess

        try:
            if sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.run(["open", path], check=False)
            else:
                subprocess.run(["xdg-open", path], check=False)
            logger.info("系统默认程序打开图片: %s", path)
        except Exception as exc:
            logger.error("打开图片失败: %s, %s", path, exc)
            QMessageBox.warning(self, "打开失败", f"无法用系统程序打开图片:\n{exc}")

    def _on_open_folder(self, path: str) -> None:
        """打开图片所在的文件夹（在文件管理器中定位到该文件）。

        Args:
            path: 图片文件路径。
        """
        import sys
        import os
        import subprocess

        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "提示", "文件路径无效或文件不存在")
            return

        try:
            if sys.platform == "win32":
                # Windows: explorer /select, 打开资源管理器并选中文件
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            elif sys.platform == "darwin":
                # macOS: open -R 在 Finder 中显示文件
                subprocess.Popen(["open", "-R", path])
            else:
                # Linux: 打开所在目录
                folder = os.path.dirname(path)
                subprocess.Popen(["xdg-open", folder])
            logger.info("打开所在文件夹: %s", path)
        except Exception as exc:
            logger.error("打开文件夹失败: %s, %s", path, exc)
            QMessageBox.warning(self, "打开失败", f"无法打开文件夹:\n{exc}")

    def _on_open_with(self, path: str) -> None:
        """弹出"打开方式"对话框，让用户选择程序打开文件。

        Args:
            path: 图片文件路径。
        """
        import sys
        import os
        import subprocess

        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "提示", "文件路径无效或文件不存在")
            return

        try:
            if sys.platform == "win32":
                # Windows: rundll32 shell32.dll,OpenAs_RunDLL 显示"打开方式"对话框
                subprocess.Popen([
                    "rundll32", "shell32.dll,OpenAs_RunDLL", path
                ])
            elif sys.platform == "darwin":
                # macOS: 没有直接等效的"打开方式"对话框，用 open -a 提示
                subprocess.Popen(["open", path])
            else:
                # Linux: 用 xdg-open 打开
                subprocess.Popen(["xdg-open", path])
            logger.info("用其他程序打开: %s", path)
        except Exception as exc:
            logger.error("用其他程序打开失败: %s, %s", path, exc)
            QMessageBox.warning(self, "打开失败", f"无法打开文件:\n{exc}")

    # ── 详情面板回调 ────────────────────────────────────────

    def _on_favorite_toggled(self, image_id: int, is_favorite: bool) -> None:
        """喜爱标记切换回调。

        Args:
            image_id: 图片 ID。
            is_favorite: 是否喜爱。
        """
        self.db_manager.set_favorite(image_id, is_favorite)
        logger.info("图片 %d 喜爱状态: %s", image_id, is_favorite)

    def _on_showcase_requested(self, image_id: int) -> None:
        """生成展示图回调。

        打开 ShowcaseSettingsDialog 配置展示图参数并生成。

        Args:
            image_id: 图片 ID。
        """
        image = self.db_manager.get_image_by_id(image_id)
        if not image:
            return

        dialog = ShowcaseSettingsDialog(
            image=image,
            settings_mgr=self.settings_mgr,
            parent=self,
        )
        if dialog.exec() == dialog.DialogCode.Accepted:
            config = dialog.get_config()
            if config.output_path:
                # 生成成功后在详情面板显示预览
                pixmap = QPixmap(config.output_path)
                if not pixmap.isNull():
                    self.detail_panel.show_preview(pixmap)
                logger.info("展示图已生成: %s", config.output_path)

    def _on_showcase_context_requested(self, image_id: int) -> None:
        """缩略图右键菜单「生成展示图」回调。

        与详情面板的 showcase_requested 走同一处理逻辑。

        Args:
            image_id: 图片 ID。
        """
        self._on_showcase_requested(image_id)

    def _on_tag_requested(self, image_id: int) -> None:
        """打标签回调。

        Args:
            image_id: 图片 ID。
        """
        all_tags = self.tag_manager.get_all_tags()
        current_tags = self.tag_manager.get_image_tags(image_id)
        current_tag_ids = [t.id for t in current_tags if t.id is not None]

        dialog = TagEditorDialog(all_tags, current_tag_ids, self)
        if dialog.exec() == dialog.DialogCode.Accepted:
            selected_ids = dialog.get_selected_tag_ids()
            new_tag_name = dialog.get_new_tag_name()

            # 创建新标签
            if new_tag_name:
                new_tag_id = self.tag_manager.create_tag(new_tag_name)
                if new_tag_id is not None:
                    selected_ids.append(new_tag_id)

            # 更新标签关联
            current_set = set(current_tag_ids)
            selected_set = set(selected_ids)

            # 添加新选中的
            for tag_id in selected_set - current_set:
                self.tag_manager.add_tag_to_image(image_id, tag_id)

            # 移除取消选中的
            for tag_id in current_set - selected_set:
                self.tag_manager.remove_tag_from_image(image_id, tag_id)

            self._refresh_sidebar()

    # ── Worker 完成回调 ────────────────────────────────────

    def _on_scan_finished(self, result: dict) -> None:
        """扫描完成回调。

        Args:
            result: 扫描结果字典。
        """
        scan_result = result.get("scan_result", {})
        new_files = scan_result.get("new_files", 0)
        updated_files = scan_result.get("updated_files", 0)
        skipped_files = scan_result.get("skipped_files", 0)
        errors = scan_result.get("errors", [])

        self._load_all_images()
        self._refresh_sidebar()

        # 自动生成缩略图
        if new_files > 0:
            self.workers_hub.start_thumbnails()

        msg = f"扫描完成: 新增 {new_files}, 更新 {updated_files}, 跳过 {skipped_files}"
        if errors:
            msg += f", 错误 {len(errors)}"
        self.status_bar.update_progress(100, msg)
        logger.info(msg)

    def _on_thumbnail_finished(self, result: dict) -> None:
        """缩略图完成回调。

        Args:
            result: 结果字典。
        """
        generated = result.get("generated", 0)
        total = result.get("total", 0)
        self.status_bar.set_ready()
        logger.info("缩略图生成完成: %d/%d", generated, total)

    def _on_classify_finished(self, result: dict) -> None:
        """分类完成回调。

        Args:
            result: 分类结果字典。
        """
        groups = result.get("groups", {})
        dimension = result.get("dimension", "unknown")
        self.thumbnail_grid.load_grouped_images(groups)
        self.status_bar.set_ready()
        logger.info("分类完成: 维度=%s, 分组=%d", dimension, len(groups))

    def _on_relink_finished(self, result: dict) -> None:
        """重链完成回调。

        Args:
            result: 重链结果字典。
        """
        relink_result = result.get("result", {})
        total = relink_result.get("total_checked", 0)
        fixed = relink_result.get("fixed", 0)
        still_missing = relink_result.get("still_missing", 0)
        errors = relink_result.get("errors", [])
        fixed_records = relink_result.get("fixed_records", [])
        missing_records = relink_result.get("missing_records", [])

        self.status_bar.set_ready()

        if total > 0:
            dialog = RelinkReportDialog(
                total, fixed, still_missing, errors,
                fixed_records, missing_records, self,
            )
            dialog.exec()

        # 重链后刷新图片列表
        self._load_all_images()
        logger.info("重链完成: 总计 %d, 修复 %d, 仍缺失 %d", total, fixed, still_missing)

    def _on_showcase_finished(self, result: dict) -> None:
        """展示图完成回调。

        Args:
            result: 结果字典。
        """
        generated = result.get("generated", 0)
        total = result.get("total", 0)
        self.status_bar.set_ready()
        QMessageBox.information(self, "完成", f"展示图生成完成: {generated}/{total}")

    def _on_reclassify_finished(self, result: dict) -> None:
        """重新分类完成回调。

        Args:
            result: 结果字典。
        """
        updated = result.get("updated", 0)
        total = result.get("total", 0)
        failed = result.get("failed", 0)
        self.status_bar.set_ready()

        # 刷新图片列表
        self._load_all_images()
        logger.info(
            "重新分类完成: 更新 %d/%d, 失败 %d", updated, total, failed
        )
        QMessageBox.information(
            self, "完成",
            f"重新分类完成: 更新 {updated}/{total} 张" +
            (f"，失败 {failed}" if failed > 0 else ""),
        )

    def _on_timeline_finished(self, result: dict) -> None:
        """时间轴分析完成回调。

        Args:
            result: 结果字典。
        """
        data = result.get("data", {})
        granularity = result.get("granularity", "month")
        self.timeline_panel.set_granularity(granularity)
        self.timeline_panel.set_data(data)
        self.status_bar.set_ready()
        logger.info("时间轴分析完成: %d 个分组", len(data))

    def _on_worker_error(self, error_msg: str) -> None:
        """Worker 错误回调。

        Args:
            error_msg: 错误信息。
        """
        self.status_bar.set_ready()
        QMessageBox.critical(self, "错误", error_msg)
        logger.error("Worker 错误: %s", error_msg)

    # ── 菜单回调 ────────────────────────────────────────────

    def _show_preferences(self) -> None:
        """显示偏好设置对话框。"""
        dialog = PreferencesDialog(
            settings_mgr=self.settings_mgr,
            theme_mgr=self.theme_manager,
            parent=self,
        )
        dialog.exec()

        # 偏好设置可能修改了主题选择器，刷新工具栏
        theme_names = self.theme_manager.get_theme_names()
        current = self.theme_manager.get_current_theme()
        self.toolbar.setup_themes(theme_names, current)

    def _on_manual_relink(self) -> None:
        """手动触发重链检测。"""
        folder = ScanFolderDialog.get_folder(self)
        if not folder:
            return
        self.workers_hub.start_relink([folder])

    def _on_missing_images(self) -> None:
        """处理未链接图片：检测路径失效的图片并提供删除/重链选项。"""
        missing_images = self.db_manager.get_missing_path_images()
        if not missing_images:
            QMessageBox.information(self, "提示", "没有未链接的图片")
            return

        dialog = MissingImagesDialog(missing_images, self)
        dialog.delete_index_requested.connect(self._on_delete_missing_index)
        dialog.relink_requested.connect(self._on_relink_missing)
        dialog.exec()

    def _on_delete_missing_index(self, image_ids: list[int]) -> None:
        """删除未链接图片的索引。

        Args:
            image_ids: 图片 ID 列表。
        """
        if not image_ids:
            return

        # 清理缩略图缓存
        for img_id in image_ids:
            image = self.db_manager.get_image_by_id(img_id)
            if image and image.file_hash:
                try:
                    self.thumb_cache.delete(image.file_hash)
                except Exception:
                    pass

        deleted = self.db_manager.delete_images_batch(image_ids)
        self._load_all_images()
        self._refresh_sidebar()
        logger.info("删除未链接图片索引: %d/%d", deleted, len(image_ids))
        QMessageBox.information(self, "完成", f"已删除 {deleted} 条索引")

    def _on_relink_missing(self, image_ids: list[int], search_dir: str) -> None:
        """对未链接图片重新扫描连接。

        Args:
            image_ids: 图片 ID 列表。
            search_dir: 搜索目录。
        """
        self.workers_hub.start_relink([search_dir])
        logger.info("重新扫描未链接图片: %d 张, 目录=%s", len(image_ids), search_dir)

    def _on_detect_duplicates(self) -> None:
        """检测重复照片：弹文件夹选择 → 启动后台检测。"""
        folder = ScanFolderDialog.get_folder(self)
        if not folder:
            return
        self.workers_hub.start_duplicate_detection([folder])

    def _on_duplicate_finished(self, result: dict) -> None:
        """重复检测完成回调。

        Args:
            result: 结果字典，包含 groups / total_groups / total_duplicates。
        """
        self.status_bar.set_ready()
        groups = result.get("groups", [])
        total_groups = result.get("total_groups", 0)
        total_dupes = result.get("total_duplicates", 0)

        logger.info(
            "重复检测完成: %d 组, %d 个重复文件", total_groups, total_dupes
        )

        if not groups:
            QMessageBox.information(self, "重复检测", "未发现重复照片")
            return

        dialog = DuplicateDialog(groups, self)
        dialog.delete_index_requested.connect(self._on_delete_duplicate_index)
        dialog.exec()

    def _on_delete_duplicate_index(self, file_path: str) -> None:
        """删除重复照片的数据库索引（按路径查找）。

        Args:
            file_path: 图片文件路径。
        """
        image = self.db_manager.get_image_by_path(file_path)
        if not image or image.id is None:
            QMessageBox.warning(
                self, "提示",
                f"数据库中未找到该图片的索引记录:\n{file_path}",
            )
            return

        if image.file_hash:
            try:
                self.thumb_cache.delete(image.file_hash)
            except Exception:
                pass

        self.db_manager.delete_image(image.id)
        self._load_all_images()
        self._refresh_sidebar()
        logger.info("已删除重复照片索引: id=%d, %s", image.id, file_path)
        QMessageBox.information(self, "完成", "索引已删除")

    def _on_clear_cache(self) -> None:
        """清理缩略图缓存。"""
        reply = QMessageBox.question(
            self, "确认",
            "确定要清空所有缩略图缓存吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            count = self.thumb_cache.clear_all()
            QMessageBox.information(self, "完成", f"已清理 {count} 个缓存文件")

    def _on_reclassify(self) -> None:
        """触发重新分类任务。"""
        images = self.db_manager.get_all_images()
        if not images:
            QMessageBox.information(self, "提示", "暂无图片可重新分类")
            return

        reply = QMessageBox.question(
            self, "确认",
            f"将对 {len(images)} 张图片重新进行颜色和直方图分类，是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.workers_hub.start_reclassify(images)

    def _on_toggle_timeline(self) -> None:
        """切换时间轴面板显示/隐藏。"""
        is_visible = self.timeline_panel.isVisible()
        if is_visible:
            self.timeline_panel.setVisible(False)
        else:
            self.timeline_panel.setVisible(True)
            # 触发时间轴数据计算
            images = self.db_manager.get_all_images()
            if images:
                self.workers_hub.start_timeline(images, granularity="month")

    def _sync_time_components(self, time_prefix: str, source: str = "") -> None:
        """统一时间组件联动。

        任一时间组件选中时间后，同步其他两个组件的高亮/位置，
        并应用时间筛选加载图片。

        Args:
            time_prefix: 时间前缀（如 "2024" 或 "2024-01"）。
            source: 触发来源（"slider" / "panel" / "sidebar"），
                    避免循环触发来源组件。
        """
        if not time_prefix:
            return

        # 1. 设置筛选条件
        self._active_filters["time"] = time_prefix

        # 2. 同步 sidebar 高亮（set_active_filters 只设置高亮，不触发信号）
        self.sidebar.set_active_filters(dict(self._active_filters))

        # 3. 同步滑轨位置（如果来源不是滑轨）
        if source != "slider":
            self.timeline_slider.set_current_by_prefix(time_prefix)

        # 4. 同步时间轴面板高亮（如果来源不是面板）
        if source != "panel":
            self.timeline_panel.highlight_by_prefix(time_prefix)

        # 5. 应用筛选并加载图片
        images = self._apply_combined_filters()
        self.thumbnail_grid.load_images(images)
        self.status_bar.update_count(len(images))
        logger.info("时间联动 [%s]: %s, %d 张图片", source, time_prefix, len(images))

    def _on_timeline_clicked(self, key: str) -> None:
        """时间轴面板点击回调。

        通过统一联动方法同步滑轨和侧边栏。

        Args:
            key: 时间分组键（如 "2024-01"）。
        """
        if not key or key == "未知":
            return
        self._sync_time_components(key, source="panel")

    def _on_timeline_selected(self, time_prefix: str) -> None:
        """时间轴滑轨选择回调。

        通过统一联动方法同步时间轴面板和侧边栏。

        Args:
            time_prefix: 时间前缀（如 "2024" 或 "2024-01"）。
        """
        self._sync_time_components(time_prefix, source="slider")

    def _refresh_timeline(self) -> None:
        """刷新横向时间轴滑轨数据。

        查询数据库获取所有年月组合，构建时间点列表。
        """
        years = self.db_manager.get_distinct_years()
        points: list[tuple[str, str]] = []
        for year in years:
            points.append((f"{year}年", year))
            months = self.db_manager.get_distinct_months(year)
            for month in months:
                # month 格式如 "01"，转换为整数去除前导零
                try:
                    month_num = int(month)
                except ValueError:
                    month_num = 0
                points.append((f"  {month_num}月", f"{year}-{month}"))
        self.timeline_slider.set_time_points(points)

    def _show_about(self) -> None:
        """显示关于对话框。"""
        QMessageBox.about(
            self, "关于 PhotoManager",
            "PhotoManager v3.1\n\n"
            "跨平台智能图片管理软件\n"
            "多层自动打标 + GPS地图 + Web管理\n\n"
            "作者: ZXTML\n\n"
            "━━━ 开源库致谢 ━━━\n"
            "PyQt6 — GUI 框架\n"
            "OpenCV — 计算机视觉\n"
            "Pillow — 图像处理\n"
            "PyTorch — 深度学习框架\n"
            "YOLOv8 (ultralytics) — 目标检测\n"
            "OpenAI CLIP — 零样本分类\n"
            "MediaPipe — 人脸检测\n"
            "SEP — 天文源提取\n"
            "Flask — Web 服务\n"
            "folium — 地图可视化\n"
            "reverse_geocoder — 逆地理编码\n"
            "ExifRead — EXIF 元数据\n"
            "rawpy — RAW 文件处理\n"
            "colorthief — 主色调提取\n"
            "pillow-heif — HEIC 格式支持\n"
            "watchdog — 文件系统监控\n"
            "qtawesome — 图标库\n"
            "waitress — WSGI 服务器",
        )

    # ── 启动时自动操作 ──────────────────────────────────────

    def _start_auto_relink(self) -> None:
        """启动时自动触发重链检测。"""
        # 使用应用数据目录作为默认搜索目录
        search_dirs = [str(APP_DATA_DIR)]
        self.workers_hub.start_relink(search_dirs)

    # ── 窗口事件 ────────────────────────────────────────────

    def resizeEvent(self, event: Any) -> None:
        """窗口大小变化事件。

        最大化时更新标题栏最大化图标。

        Args:
            event: 调整大小事件。
        """
        super().resizeEvent(event)
        # 更新标题栏最大化按钮图标
        if hasattr(self, "title_bar"):
            self.title_bar.update_maximize_icon()

    def changeEvent(self, event: Any) -> None:
        """窗口状态变化事件。

        处理无边框窗口从任务栏最小化/还原的问题。
        Windows 任务栏点击两次会触发 WindowStateChange，
        但无边框窗口可能不正确响应，这里手动处理。

        Args:
            event: 状态变化事件。
        """
        from PyQt6.QtCore import QEvent
        if event.type() == QEvent.Type.WindowStateChange:
            if hasattr(self, "title_bar"):
                self.title_bar.update_maximize_icon()
        super().changeEvent(event)

    def closeEvent(self, event: Any) -> None:
        """窗口关闭事件。

        取消所有运行中的 Worker，清理异步加载器。

        Args:
            event: 关闭事件。
        """
        # 取消异步缩略图加载器
        if hasattr(self, "async_loader") and self.async_loader is not None:
            self.async_loader.cancel()
            self.async_loader.quit()
            self.async_loader.wait(3000)

        # 取消所有运行中的 Worker
        for task_type in [
            "scan", "thumbnail", "classify", "relink", "showcase",
            "reclassify", "timeline", "regenerate", "duplicate",
        ]:
            self.workers_hub.cancel_task(task_type)

        logger.info("主窗口关闭")
        super().closeEvent(event)
