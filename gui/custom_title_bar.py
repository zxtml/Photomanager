"""自定义标题栏模块。

CustomTitleBar：无边框窗口的标题栏组件，包含应用图标、标题文字、
最小化/最大化/关闭按钮，支持拖拽移动窗口和双击最大化/还原。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal, QPoint
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from utils.logger import get_logger

logger = get_logger(__name__)

try:
    import qtawesome as qta
    QTA_AVAILABLE: bool = True
except ImportError:
    QTA_AVAILABLE = False
    logger.warning("qtawesome 未安装，标题栏图标将不可用")


class CustomTitleBar(QWidget):
    """自定义标题栏。

    用于无边框窗口，提供：
    - 应用图标 + 标题文字
    - 最小化 / 最大化 / 关闭按钮
    - 鼠标拖拽移动窗口
    - 双击标题区域切换最大化/还原

    Attributes:
        title: 标题文字。
        parent_window: 所属窗口（用于控制最小化/最大化/关闭）。
    """

    def __init__(
        self,
        title: str = "PhotoManager",
        parent: Any = None,
    ) -> None:
        """初始化自定义标题栏。

        Args:
            title: 标题文字。
            parent: 父窗口（应为无边框 QMainWindow）。
        """
        super().__init__(parent)
        self.setObjectName("CustomTitleBar")
        self.title = title
        self._parent_window: Any = parent
        self._pressed: bool = False
        self._press_pos: QPoint = QPoint(0, 0)
        self._maximized: bool = False

        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建标题栏 UI。"""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 8, 4)
        layout.setSpacing(8)

        # 应用图标
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(20, 20)
        self._set_app_icon()
        layout.addWidget(self.icon_label)

        # 标题文字
        self.title_label = QLabel(self.title)
        self.title_label.setObjectName("TitleBarLabel")
        title_font = QFont()
        title_font.setPointSize(12)
        title_font.setWeight(QFont.Weight.Medium)
        self.title_label.setFont(title_font)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.title_label)

        # 弹性间距
        layout.addStretch()

        # 窗口控制按钮
        self._setup_window_buttons(layout)

    def _set_app_icon(self) -> None:
        """设置应用图标。"""
        if QTA_AVAILABLE:
            try:
                pixmap = qta.icon("fa5s.camera", color="#4A90D9").pixmap(20, 20)
                self.icon_label.setPixmap(pixmap)
                return
            except Exception as exc:
                logger.warning("设置标题栏图标失败: %s", exc)
        # 回退：文字图标
        self.icon_label.setText("📷")
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def _setup_window_buttons(self, layout: QHBoxLayout) -> None:
        """设置窗口控制按钮（最小化/最大化/关闭）。

        Args:
            layout: 水平布局。
        """
        # 最小化按钮
        self.minimize_btn = QPushButton()
        self.minimize_btn.setObjectName("WindowControlButton")
        self.minimize_btn.setToolTip("最小化")
        self.minimize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.minimize_btn.clicked.connect(self._on_minimize)
        self._set_button_icon(self.minimize_btn, "fa5s.window-minimize", "—")
        layout.addWidget(self.minimize_btn)

        # 最大化按钮
        self.maximize_btn = QPushButton()
        self.maximize_btn.setObjectName("WindowControlButton")
        self.maximize_btn.setToolTip("最大化")
        self.maximize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.maximize_btn.clicked.connect(self._on_toggle_maximize)
        self._set_button_icon(self.maximize_btn, "fa5s.window-maximize", "▢")
        layout.addWidget(self.maximize_btn)

        # 关闭按钮
        self.close_btn = QPushButton()
        self.close_btn.setObjectName("WindowControlButton")
        self.close_btn.setToolTip("关闭")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self._on_close)
        self._set_button_icon(self.close_btn, "fa5s.times", "✕")
        layout.addWidget(self.close_btn)

    def _set_button_icon(self, btn: QPushButton, icon_name: str, fallback_text: str) -> None:
        """设置按钮图标，失败时回退到文字。

        Args:
            btn: 按钮控件。
            icon_name: qtawesome 图标名。
            fallback_text: 回退文字。
        """
        if QTA_AVAILABLE:
            try:
                icon = qta.icon(icon_name, color="#666666")
                btn.setIcon(icon)
                btn.setIconSize(btn.sizeHint())
                return
            except Exception as exc:
                logger.debug("图标加载失败 %s: %s", icon_name, exc)
        btn.setText(fallback_text)
        btn.setStyleSheet(
            "QPushButton { font-size: 12px; font-weight: bold; color: #666; }"
        )

    def set_title(self, title: str) -> None:
        """设置标题文字。

        Args:
            title: 标题文字。
        """
        self.title = title
        self.title_label.setText(title)

    def _on_minimize(self) -> None:
        """最小化按钮回调。"""
        if self._parent_window is not None:
            self._parent_window.showMinimized()

    def _on_toggle_maximize(self) -> None:
        """最大化/还原按钮回调。"""
        if self._parent_window is None:
            return
        if self._parent_window.isMaximized():
            self._parent_window.showNormal()
            self._maximized = False
        else:
            self._parent_window.showMaximized()
            self._maximized = True

    def _on_close(self) -> None:
        """关闭按钮回调。"""
        if self._parent_window is not None:
            self._parent_window.close()

    def update_maximize_icon(self) -> None:
        """更新最大化按钮图标（最大化时显示还原图标）。"""
        if not QTA_AVAILABLE:
            return
        try:
            if self._parent_window is not None and self._parent_window.isMaximized():
                icon = qta.icon("fa5s.window-restore", color="#666666")
            else:
                icon = qta.icon("fa5s.window-maximize", color="#666666")
            self.maximize_btn.setIcon(icon)
        except Exception as exc:
            logger.debug("更新最大化图标失败: %s", exc)

    # ── 鼠标事件：拖拽移动窗口 ──────────────────────────────

    def mousePressEvent(self, event: Any) -> None:
        """鼠标按下事件：记录按下位置用于拖拽。

        Args:
            event: 鼠标事件。
        """
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self._press_pos = event.globalPosition().toPoint()
            if self._parent_window is not None:
                self._window_pos = self._parent_window.pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: Any) -> None:
        """鼠标移动事件：拖拽窗口。

        Args:
            event: 鼠标事件。
        """
        if self._pressed and self._parent_window is not None:
            # 如果窗口已最大化，拖拽时还原窗口
            if self._parent_window.isMaximized():
                self._parent_window.showNormal()
                self._maximized = False
                self.update_maximize_icon()
                # 将窗口移动到鼠标位置附近
                global_pos = event.globalPosition().toPoint()
                self._parent_window.move(
                    global_pos.x() - self._parent_window.width() // 2,
                    global_pos.y() - 18,
                )
                self._window_pos = self._parent_window.pos()
                self._press_pos = global_pos
                return

            delta = event.globalPosition().toPoint() - self._press_pos
            self._parent_window.move(self._window_pos + delta)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:
        """鼠标释放事件：停止拖拽。

        Args:
            event: 鼠标事件。
        """
        self._pressed = False
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: Any) -> None:
        """鼠标双击事件：切换最大化/还原。

        Args:
            event: 鼠标事件。
        """
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_toggle_maximize()
        super().mouseDoubleClickEvent(event)
