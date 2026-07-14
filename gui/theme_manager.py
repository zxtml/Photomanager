"""主题管理器模块。

ThemeManager：加载 themes.json，生成完整 QSS 字符串并应用到 QApplication，
支持运行时切换主题并刷新所有控件。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PyQt6.QtWidgets import QApplication

from utils.logger import get_logger

logger = get_logger(__name__)

# 主题文件路径
THEMES_FILE: Path = Path(__file__).resolve().parent.parent / "resources" / "themes.json"

# 圆角常量
WINDOW_RADIUS: int = 14
CONTROL_RADIUS: int = 8
PROGRESS_RADIUS: int = 4


class ThemeManager:
    """主题管理器。

    负责：
    1. 加载 themes.json 配置文件
    2. 根据主题色值生成完整 QSS 字符串
    3. 应用 QSS 到 QApplication
    4. 运行时切换主题并刷新所有顶级控件

    Attributes:
        themes: 所有主题字典 {theme_key: {色值}}。
        default_theme: 默认主题键名。
        current_theme: 当前主题键名。
        app: QApplication 实例。
    """

    def __init__(
        self,
        app: QApplication | None = None,
        settings_mgr: Any = None,
    ) -> None:
        """初始化主题管理器。

        Args:
            app: QApplication 实例（可为 None，后续通过 set_app 设置）。
            settings_mgr: SettingsManager 实例（可选，用于持久化主题选择）。
        """
        self.themes: dict[str, dict[str, str]] = {}
        self.default_theme: str = "white"
        self.current_theme: str = "white"
        self._app: QApplication | None = app
        self._settings_mgr = settings_mgr
        self._load_themes()

    def _load_themes(self) -> None:
        """从 themes.json 加载主题配置。

        加载失败时回退到内置默认主题。
        """
        try:
            with open(THEMES_FILE, "r", encoding="utf-8") as f:
                data: dict[str, Any] = json.load(f)
            self.themes = data.get("themes", {})
            self.default_theme = data.get("default", "gray")
            self.current_theme = self.default_theme
            logger.info(
                "主题配置加载成功: %d 个主题, 默认=%s",
                len(self.themes), self.default_theme,
            )
        except FileNotFoundError:
            logger.warning("主题文件不存在: %s, 使用内置默认主题", THEMES_FILE)
            self._load_builtin_themes()
        except (json.JSONDecodeError, KeyError) as exc:
            logger.error("主题文件解析失败: %s, 使用内置默认主题", exc)
            self._load_builtin_themes()

    def _load_builtin_themes(self) -> None:
        """加载内置默认主题（文件加载失败的回退方案）。"""
        self.themes = {
            "gray": {
                "name": "灰",
                "window_bg": "#b2bbbe",
                "sidebar_bg": "#a8b1b4",
                "content_bg": "#c7d0d3",
                "accent_color": "#5a6164",
                "text_color": "#3a4042",
                "progress_bar": "#d4dee1",
                "text_secondary": "#5a6164",
            },
            "pink": {
                "name": "粉",
                "window_bg": "#ffdee5",
                "sidebar_bg": "#f5d0d8",
                "content_bg": "#fff0f3",
                "accent_color": "#d63384",
                "text_color": "#6b1f3a",
                "progress_bar": "#855159",
                "text_secondary": "#855159",
            },
            "dai": {
                "name": "黛",
                "window_bg": "#a5aeb3",
                "sidebar_bg": "#6a747a",
                "content_bg": "#c5cdd2",
                "accent_color": "#4a5560",
                "text_color": "#2a3038",
                "progress_bar": "#aca3a7",
                "text_secondary": "#dfe8ed",
            },
            "white": {
                "name": "白",
                "window_bg": "#FFFFFF",
                "sidebar_bg": "#F5F7FA",
                "content_bg": "#FFFFFF",
                "accent_color": "#22C55E",
                "text_color": "#1F2937",
                "progress_bar": "#E5F5FF",
                "text_secondary": "#6B7280",
            },
        }
        self.default_theme = "white"
        self.current_theme = "white"

    def set_app(self, app: QApplication) -> None:
        """设置 QApplication 实例。

        Args:
            app: QApplication 实例。
        """
        self._app = app

    def get_theme_names(self) -> list[tuple[str, str]]:
        """获取所有主题列表。

        Returns:
            主题元组列表 [(theme_key, display_name), ...]。
        """
        result: list[tuple[str, str]] = []
        for key, theme in self.themes.items():
            display_name = theme.get("name", key)
            result.append((key, display_name))
        return result

    def get_current_theme(self) -> str:
        """获取当前主题键名。

        Returns:
            当前主题键名。
        """
        return self.current_theme

    def get_current_colors(self) -> dict[str, str]:
        """获取当前主题的色值字典。

        Returns:
            色值字典。
        """
        return self.themes.get(self.current_theme, self.themes.get(self.default_theme, {}))

    def apply_theme(self, theme_key: str) -> bool:
        """应用指定主题。

        Args:
            theme_key: 主题键名。

        Returns:
            是否成功应用。
        """
        if theme_key not in self.themes:
            logger.warning("主题不存在: %s, 回退到默认主题", theme_key)
            theme_key = self.default_theme
            if theme_key not in self.themes:
                logger.error("默认主题也不存在，无法应用主题")
                return False

        self.current_theme = theme_key
        colors = self.themes[theme_key]
        qss = self.generate_qss(colors)

        if self._app is not None:
            self._app.setStyleSheet(qss)
            logger.info("主题已应用: %s (%s)", theme_key, colors.get("name", theme_key))
            # 持久化主题选择
            self.persist_theme(theme_key)
            return True
        else:
            logger.warning("QApplication 未设置，QSS 未应用")
            return False

    def persist_theme(self, theme_key: str) -> None:
        """持久化主题选择到 SettingsManager。

        Args:
            theme_key: 主题键名。
        """
        if self._settings_mgr is not None:
            try:
                self._settings_mgr.set_theme(theme_key)
                logger.debug("主题已持久化: %s", theme_key)
            except Exception as exc:
                logger.warning("主题持久化失败: %s, %s", theme_key, exc)

    def generate_qss(self, colors: dict[str, str]) -> str:
        """根据主题色值生成完整 QSS 字符串。

        Args:
            colors: 主题色值字典。

        Returns:
            完整 QSS 字符串。
        """
        window_bg = colors.get("window_bg", "#ECECEC")
        sidebar_bg = colors.get("sidebar_bg", "#DCDCDC")
        content_bg = colors.get("content_bg", "#F5F5F5")
        accent = colors.get("accent_color", "#4A90D9")
        text_color_raw = colors.get("text_color", "#333333")
        text_secondary = colors.get("text_secondary", "#888888")
        progress_bar = colors.get("progress_bar", accent)

        # 对浅色 text_color 自动加深，保证对比度
        text_color = self._ensure_text_contrast(text_color_raw, window_bg)

        # 判断是否深色主题（通过 sidebar_bg 亮度判断）
        is_dark = self._is_dark_color(sidebar_bg)
        hover_bg = self._lighten_color(sidebar_bg, 0.08) if not is_dark else self._lighten_color(sidebar_bg, 0.12)
        selected_bg = self._lighten_color(sidebar_bg, 0.15) if not is_dark else self._lighten_color(sidebar_bg, 0.20)
        border_color = self._lighten_color(sidebar_bg, 0.05) if is_dark else self._darken_color(window_bg, 0.10)
        input_bg = content_bg

        qss = f"""
        /* ── 全局 ────────────────────────────────────────── */
        QWidget {{
            background-color: {window_bg};
            color: {text_color};
            font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
            font-size: 13px;
        }}

        /* ── 主窗口 ──────────────────────────────────────── */
        QMainWindow {{
            background-color: transparent;
        }}

        /* ── 中央容器（无边框窗口的内容容器，带圆角） ────────── */
        QWidget#CentralWidget {{
            background-color: {window_bg};
            border-radius: {WINDOW_RADIUS}px;
        }}

        /* ── 自定义标题栏 ────────────────────────────────── */
        #CustomTitleBar {{
            background-color: {sidebar_bg};
            border-top-left-radius: {WINDOW_RADIUS}px;
            border-top-right-radius: {WINDOW_RADIUS}px;
            min-height: 36px;
            max-height: 36px;
        }}
        #TitleBarLabel {{
            background-color: transparent;
            color: {text_color};
            font-size: 13px;
            font-weight: 500;
        }}
        #WindowControlButton {{
            background-color: transparent;
            border: none;
            border-radius: 12px;
            min-width: 24px;
            max-width: 24px;
            min-height: 24px;
            max-height: 24px;
        }}
        #WindowControlButton:hover {{
            background-color: {hover_bg};
        }}

        /* ── 侧边栏 ──────────────────────────────────────── */
        #Sidebar {{
            background-color: {sidebar_bg};
            border-top-left-radius: {WINDOW_RADIUS}px;
            border-bottom-left-radius: {WINDOW_RADIUS}px;
        }}
        QTreeWidget {{
            background-color: {sidebar_bg};
            border: none;
            color: {text_color};
            outline: none;
            padding: 8px 4px;
        }}
        QTreeWidget::item {{
            padding: 6px 8px;
            margin: 3px 4px;
            border-radius: {CONTROL_RADIUS}px;
            color: {text_color};
        }}
        QTreeWidget::item:hover {{
            background-color: {hover_bg};
        }}
        QTreeWidget::item:selected {{
            background-color: {accent};
            color: #FFFFFF;
        }}
        QTreeWidget::branch {{
            background-color: {sidebar_bg};
        }}
        QTreeView::branch:has-siblings:!adjoins-item {{
            background-color: {sidebar_bg};
        }}
        QTreeView::branch:has-siblings:adjoins-item {{
            background-color: {sidebar_bg};
        }}
        QTreeView::branch:!has-children:!has-siblings:adjoins-item {{
            background-color: {sidebar_bg};
        }}
        QTreeView::branch:closed:has-children:has-siblings {{
            background-color: {sidebar_bg};
        }}
        QTreeView::branch:open:has-children:has-siblings:adjoins-item {{
            background-color: {sidebar_bg};
        }}
        QTreeView::branch:open:has-children:!has-siblings {{
            background-color: {sidebar_bg};
        }}
        QTreeView::branch:has-children:!has-siblings:closed {{
            background-color: {sidebar_bg};
        }}

        /* ── 工具栏 ──────────────────────────────────────── */
        QToolBar {{
            background-color: {content_bg};
            border: none;
            border-bottom: 1px solid {border_color};
            spacing: 6px;
            padding: 6px 8px;
        }}
        QToolBar::separator {{
            background-color: {border_color};
            width: 1px;
            margin: 4px 6px;
        }}

        /* ── 按钮 ────────────────────────────────────────── */
        QPushButton {{
            background-color: {accent};
            color: #FFFFFF;
            border: none;
            border-radius: {CONTROL_RADIUS}px;
            padding: 7px 16px;
            font-size: 13px;
            font-weight: 500;
        }}
        QPushButton:hover {{
            background-color: {self._lighten_color(accent, 0.10)};
        }}
        QPushButton:pressed {{
            background-color: {self._darken_color(accent, 0.10)};
        }}
        QPushButton:disabled {{
            background-color: {border_color};
            color: {text_secondary};
        }}
        QPushButton:checked {{
            background-color: {self._darken_color(accent, 0.15)};
            border: 1px solid {self._lighten_color(accent, 0.20)};
        }}

        /* ── 输入框 ──────────────────────────────────────── */
        QLineEdit {{
            background-color: {input_bg};
            color: {text_color};
            border: 1px solid {border_color};
            border-radius: {CONTROL_RADIUS}px;
            padding: 6px 10px;
            selection-background-color: {accent};
            selection-color: #FFFFFF;
        }}
        QLineEdit:focus {{
            border: 2px solid {accent};
            padding: 5px 9px;
        }}
        QLineEdit:disabled {{
            background-color: {window_bg};
            color: {text_secondary};
        }}

        /* ── 下拉框 ──────────────────────────────────────── */
        QComboBox {{
            background-color: {input_bg};
            color: {text_color};
            border: 1px solid {border_color};
            border-radius: {CONTROL_RADIUS}px;
            padding: 6px 10px;
            min-width: 80px;
        }}
        QComboBox:hover {{
            border: 1px solid {accent};
        }}
        QComboBox::drop-down {{
            border: none;
            width: 24px;
        }}
        QComboBox::down-arrow {{
            image: none;
            border-left: 4px solid transparent;
            border-right: 4px solid transparent;
            border-top: 5px solid {text_secondary};
            margin-right: 8px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {content_bg};
            color: {text_color};
            border: 1px solid {border_color};
            border-radius: {CONTROL_RADIUS}px;
            padding: 4px;
            selection-background-color: {accent};
            selection-color: #FFFFFF;
            outline: none;
        }}

        /* ── 滚动条 ──────────────────────────────────────── */
        QScrollArea {{
            background-color: {content_bg};
            border: none;
        }}
        QScrollBar:vertical {{
            background-color: transparent;
            width: 12px;
            margin: 0;
            border-radius: 6px;
        }}
        QScrollBar::handle:vertical {{
            background-color: {text_secondary};
            border-radius: 6px;
            min-height: 30px;
        }}
        QScrollBar::handle:vertical:hover {{
            background-color: {text_color};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0;
            background: none;
        }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background: none;
        }}
        QScrollBar:horizontal {{
            background-color: transparent;
            height: 12px;
            margin: 0;
            border-radius: 6px;
        }}
        QScrollBar::handle:horizontal {{
            background-color: {text_secondary};
            border-radius: 6px;
            min-width: 30px;
        }}
        QScrollBar::handle:horizontal:hover {{
            background-color: {text_color};
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
            width: 0;
            background: none;
        }}
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
            background: none;
        }}

        /* ── 进度条 ──────────────────────────────────────── */
        QProgressBar {{
            background-color: {border_color};
            color: {text_color};
            border: none;
            border-radius: {PROGRESS_RADIUS}px;
            text-align: center;
            min-height: 14px;
            max-height: 14px;
        }}
        QProgressBar::chunk {{
            background-color: {progress_bar};
            border-radius: {PROGRESS_RADIUS}px;
        }}

        /* ── 标签 ────────────────────────────────────────── */
        QLabel {{
            background-color: transparent;
            color: {text_color};
        }}

        /* ── 状态栏 ──────────────────────────────────────── */
        QStatusBar {{
            background-color: {sidebar_bg};
            color: {text_color};
            border-top: 1px solid {border_color};
        }}
        QStatusBar::item {{
            border: none;
        }}
        QStatusBar QLabel {{
            color: {text_color};
            padding: 0 6px;
        }}

        /* ── 分组框 ──────────────────────────────────────── */
        QGroupBox {{
            background-color: {content_bg};
            border: 1px solid {border_color};
            border-radius: {CONTROL_RADIUS}px;
            margin-top: 12px;
            padding-top: 14px;
            font-weight: 600;
            color: {text_color};
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            subcontrol-position: top left;
            padding: 0 8px;
            color: {accent};
        }}

        /* ── 表格 ────────────────────────────────────────── */
        QTableWidget {{
            background-color: {content_bg};
            color: {text_color};
            border: 1px solid {border_color};
            border-radius: {CONTROL_RADIUS}px;
            gridline-color: {border_color};
            outline: none;
        }}
        QTableWidget::item {{
            padding: 4px 8px;
        }}
        QTableWidget::item:selected {{
            background-color: {accent};
            color: #FFFFFF;
        }}
        QHeaderView::section {{
            background-color: {sidebar_bg};
            color: {text_color};
            border: none;
            border-right: 1px solid {border_color};
            border-bottom: 1px solid {border_color};
            padding: 6px 8px;
            font-weight: 600;
        }}

        /* ── 列表 ────────────────────────────────────────── */
        QListWidget {{
            background-color: {content_bg};
            color: {text_color};
            border: 1px solid {border_color};
            border-radius: {CONTROL_RADIUS}px;
            outline: none;
            padding: 4px;
        }}
        QListWidget::item {{
            padding: 6px 8px;
            border-radius: {CONTROL_RADIUS}px;
        }}
        QListWidget::item:hover {{
            background-color: {hover_bg};
        }}
        QListWidget::item:selected {{
            background-color: {accent};
            color: #FFFFFF;
        }}

        /* ── 菜单 ────────────────────────────────────────── */
        QMenu {{
            background-color: {content_bg};
            color: {text_color};
            border: 1px solid {border_color};
            border-radius: {CONTROL_RADIUS}px;
            padding: 6px;
        }}
        QMenu::item {{
            padding: 6px 24px 6px 16px;
            border-radius: {CONTROL_RADIUS}px;
        }}
        QMenu::item:selected {{
            background-color: {accent};
            color: #FFFFFF;
        }}
        QMenu::separator {{
            height: 1px;
            background-color: {border_color};
            margin: 4px 8px;
        }}

        /* ── 对话框 ──────────────────────────────────────── */
        QDialog {{
            background-color: {window_bg};
            color: {text_color};
        }}

        /* ── 输入对话框 ──────────────────────────────────── */
        QInputDialog {{
            background-color: {window_bg};
            color: {text_color};
        }}

        /* ── 消息框 ──────────────────────────────────────── */
        QMessageBox {{
            background-color: {window_bg};
            color: {text_color};
        }}
        QMessageBox QLabel {{
            color: {text_color};
            min-width: 280px;
        }}

        /* ── 单选按钮 ────────────────────────────────────── */
        QRadioButton {{
            background-color: transparent;
            color: {text_color};
            spacing: 8px;
            padding: 4px;
        }}
        QRadioButton::indicator {{
            width: 16px;
            height: 16px;
            border-radius: 8px;
            border: 2px solid {border_color};
            background-color: {content_bg};
        }}
        QRadioButton::indicator:checked {{
            border: 2px solid {accent};
            background-color: {accent};
        }}

        /* ── 复选框 ──────────────────────────────────────── */
        QCheckBox {{
            background-color: transparent;
            color: {text_color};
            spacing: 8px;
            padding: 4px;
        }}
        QCheckBox::indicator {{
            width: 16px;
            height: 16px;
            border-radius: 4px;
            border: 2px solid {border_color};
            background-color: {content_bg};
        }}
        QCheckBox::indicator:checked {{
            border: 2px solid {accent};
            background-color: {accent};
        }}

        /* ── 分割器 ──────────────────────────────────────── */
        QSplitter::handle {{
            background-color: {border_color};
        }}
        QSplitter::handle:horizontal {{
            width: 1px;
        }}
        QSplitter::handle:vertical {{
            height: 1px;
        }}

        /* ── 文件对话框辅助 ──────────────────────────────── */
        QFileDialog {{
            background-color: {window_bg};
            color: {text_color};
        }}

        /* ── 滚动区域内容 ────────────────────────────────── */
        QWidget#ThumbnailContainer {{
            background-color: {content_bg};
        }}
        """
        return qss

    @staticmethod
    def _is_dark_color(hex_color: str) -> bool:
        """判断颜色是否为深色。

        Args:
            hex_color: 十六进制颜色字符串。

        Returns:
            是否为深色。
        """
        try:
            hex_clean = hex_color.lstrip("#")
            r = int(hex_clean[0:2], 16)
            g = int(hex_clean[2:4], 16)
            b = int(hex_clean[4:6], 16)
            # 相对亮度公式
            luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
            return luminance < 0.5
        except (ValueError, IndexError):
            return False

    @staticmethod
    def _ensure_text_contrast(text_color: str, bg_color: str) -> str:
        """检测 text_color 亮度，过亮时自动加深 20% 以保证对比度。

        当 text_color 的相对亮度 > 0.7 时，对其加深 20%。

        Args:
            text_color: 文字颜色（HEX 格式）。
            bg_color: 背景颜色（HEX 格式，当前未使用但保留用于未来扩展）。

        Returns:
            调整后的颜色（HEX 格式）。若无需调整则返回原色。
        """
        try:
            hex_clean = text_color.lstrip("#")
            r = int(hex_clean[0:2], 16)
            g = int(hex_clean[2:4], 16)
            b = int(hex_clean[4:6], 16)
            luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
            if luminance > 0.7:
                # 加深 20%
                r = max(0, int(r * 0.8))
                g = max(0, int(g * 0.8))
                b = max(0, int(b * 0.8))
                return f"#{r:02X}{g:02X}{b:02X}"
            return text_color
        except (ValueError, IndexError):
            return text_color

    @staticmethod
    def _lighten_color(hex_color: str, factor: float) -> str:
        """提亮颜色。

        Args:
            hex_color: 十六进制颜色字符串。
            factor: 提亮因子 (0-1)。

        Returns:
            提亮后的十六进制颜色字符串。
        """
        try:
            hex_clean = hex_color.lstrip("#")
            r = int(hex_clean[0:2], 16)
            g = int(hex_clean[2:4], 16)
            b = int(hex_clean[4:6], 16)
            r = min(255, int(r + (255 - r) * factor))
            g = min(255, int(g + (255 - g) * factor))
            b = min(255, int(b + (255 - b) * factor))
            return f"#{r:02X}{g:02X}{b:02X}"
        except (ValueError, IndexError):
            return hex_color

    @staticmethod
    def _darken_color(hex_color: str, factor: float) -> str:
        """变暗颜色。

        Args:
            hex_color: 十六进制颜色字符串。
            factor: 变暗因子 (0-1)。

        Returns:
            变暗后的十六进制颜色字符串。
        """
        try:
            hex_clean = hex_color.lstrip("#")
            r = int(hex_clean[0:2], 16)
            g = int(hex_clean[2:4], 16)
            b = int(hex_clean[4:6], 16)
            r = max(0, int(r * (1 - factor)))
            g = max(0, int(g * (1 - factor)))
            b = max(0, int(b * (1 - factor)))
            return f"#{r:02X}{g:02X}{b:02X}"
        except (ValueError, IndexError):
            return hex_color
