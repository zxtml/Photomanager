"""工具栏模块。

包含扫描按钮、增量扫描按钮、分类维度下拉框、搜索输入框、主题选择器。
所有按钮带 QtAwesome 图标，图标在文字左侧。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import pyqtSignal, QSize
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QToolBar,
    QWidget,
)

from utils.logger import get_logger

logger = get_logger(__name__)

try:
    import qtawesome as qta
    QTA_AVAILABLE: bool = True
except ImportError:
    QTA_AVAILABLE = False
    logger.warning("qtawesome 未安装，工具栏将不显示图标")


def _get_icon(name: str, color: str = "#FFFFFF") -> QIcon:
    """获取 QtAwesome 图标，失败时返回空图标。

    Args:
        name: 图标名称。
        color: 图标颜色。

    Returns:
        QIcon 实例。
    """
    if not QTA_AVAILABLE:
        return QIcon()
    try:
        return qta.icon(name, color=color)
    except Exception as exc:
        logger.debug("图标加载失败 %s: %s", name, exc)
        return QIcon()


class Toolbar(QToolBar):
    """主工具栏。

    包含：
    - 扫描按钮（全量扫描，带图标）
    - 增量扫描按钮（带图标）
    - 分类维度下拉框（无分类/时间/大小/颜色/直方图）
    - 搜索输入框 + 按钮（带图标）
    - 主题选择器下拉框

    Signals:
        scan_clicked(): 全量扫描按钮点击。
        incremental_clicked(): 增量扫描按钮点击。
        classify_changed(str): 分类维度变更。
        search_submitted(str): 搜索提交。
        theme_changed(str): 主题切换（发射主题键名）。
    """

    scan_clicked = pyqtSignal()
    incremental_clicked = pyqtSignal()
    classify_changed = pyqtSignal(str)
    search_submitted = pyqtSignal(str)
    theme_changed = pyqtSignal(str)
    stop_clicked = pyqtSignal()

    def __init__(self, parent: Any = None) -> None:
        """初始化工具栏。

        Args:
            parent: 父 QWidget。
        """
        super().__init__("工具栏", parent)
        self.setMovable(False)
        self.setIconSize(QSize(16, 16))
        self._theme_combo: QComboBox | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建工具栏 UI。"""
        # 扫描按钮
        self.scan_btn = QPushButton(" 扫描文件夹")
        self.scan_btn.setToolTip("选择文件夹进行全量扫描")
        self.scan_btn.setIcon(_get_icon("fa5s.folder-open"))
        self.scan_btn.clicked.connect(self.scan_clicked.emit)
        self.addWidget(self.scan_btn)

        self.addSeparator()

        # 增量扫描按钮
        self.incremental_btn = QPushButton(" 增量扫描")
        self.incremental_btn.setToolTip("仅扫描新增/变更的文件")
        self.incremental_btn.setIcon(_get_icon("fa5s.sync-alt"))
        self.incremental_btn.clicked.connect(self.incremental_clicked.emit)
        self.addWidget(self.incremental_btn)

        self.addSeparator()

        # 停止按钮（缩略图生成进行中时启用）
        self.stop_btn = QPushButton(" 停止")
        self.stop_btn.setToolTip("停止缩略图生成")
        self.stop_btn.setIcon(_get_icon("fa5s.stop"))
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_clicked.emit)
        self.addWidget(self.stop_btn)

        self.addSeparator()

        # 分类维度下拉框
        classify_label = QLabel("分类: ")
        classify_label.setStyleSheet("background: transparent;")
        self.addWidget(classify_label)
        self.classify_combo = QComboBox()
        self.classify_combo.addItem("无分类", "none")
        self.classify_combo.addItem("按时间", "time")
        self.classify_combo.addItem("按大小", "size")
        self.classify_combo.addItem("按颜色", "color")
        self.classify_combo.addItem("按直方图", "histogram")
        self.classify_combo.currentIndexChanged.connect(self._on_classify_changed)
        self.addWidget(self.classify_combo)

        self.addSeparator()

        # 搜索框
        search_label = QLabel("搜索: ")
        search_label.setStyleSheet("background: transparent;")
        self.addWidget(search_label)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("按文件名搜索...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.returnPressed.connect(self._on_search_submitted)
        self.search_input.setMinimumWidth(180)
        self.addWidget(self.search_input)

        self.search_btn = QPushButton(" 搜索")
        self.search_btn.setIcon(_get_icon("fa5s.search"))
        self.search_btn.clicked.connect(self._on_search_submitted)
        self.addWidget(self.search_btn)

        self.addSeparator()

        # 主题选择器
        theme_label = QLabel("主题: ")
        theme_label.setStyleSheet("background: transparent;")
        self.addWidget(theme_label)
        self._theme_combo = QComboBox()
        self._theme_combo.setToolTip("切换界面主题配色")
        self._theme_combo.addItem("选择主题...", "")
        self._theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self.addWidget(self._theme_combo)

        # 弹性间距
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.addWidget(spacer)

    def setup_themes(self, theme_names: list[tuple[str, str]], current_theme: str = "") -> None:
        """初始化主题选择器选项。

        Args:
            theme_names: 主题列表 [(theme_key, display_name), ...]。
            current_theme: 当前主题键名。
        """
        if self._theme_combo is None:
            return
        # 断开信号避免初始化时触发
        self._theme_combo.blockSignals(True)
        self._theme_combo.clear()
        self._theme_combo.addItem("选择主题...", "")
        for theme_key, display_name in theme_names:
            self._theme_combo.addItem(display_name, theme_key)
        # 选中当前主题
        if current_theme:
            idx = self._theme_combo.findData(current_theme)
            if idx >= 0:
                self._theme_combo.setCurrentIndex(idx)
        self._theme_combo.blockSignals(False)

    def _on_classify_changed(self, _index: int) -> None:
        """分类维度变更回调。"""
        data = self.classify_combo.currentData()
        if data:
            self.classify_changed.emit(data)

    def _on_search_submitted(self) -> None:
        """搜索提交回调。"""
        text = self.search_input.text().strip()
        if text:
            self.search_submitted.emit(text)

    def _on_theme_changed(self, _index: int) -> None:
        """主题切换回调。"""
        if self._theme_combo is None:
            return
        data = self._theme_combo.currentData()
        if data:
            self.theme_changed.emit(data)

    def get_classify_dimension(self) -> str:
        """获取当前选中的分类维度。

        Returns:
            分类维度字符串。
        """
        data = self.classify_combo.currentData()
        return data if data else "none"

    def set_theme_silently(self, theme_key: str) -> None:
        """静默设置主题选择器当前项（不触发信号）。

        Args:
            theme_key: 主题键名。
        """
        if self._theme_combo is None:
            return
        self._theme_combo.blockSignals(True)
        idx = self._theme_combo.findData(theme_key)
        if idx >= 0:
            self._theme_combo.setCurrentIndex(idx)
        self._theme_combo.blockSignals(False)

    def set_stop_button_enabled(self, enabled: bool) -> None:
        """设置停止按钮的启用/禁用状态。

        缩略图生成进行中时启用，空闲时禁用。

        Args:
            enabled: 是否启用停止按钮。
        """
        self.stop_btn.setEnabled(enabled)
