"""偏好设置对话框模块。

PreferencesDialog：主题选择 + 展示图默认参数配置 + 存储位置查看与修改。
7 个主题 QRadioButton + 色值预览 + 展示图默认参数区 + 存储位置区。
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap, QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from config import APP_DATA_DIR, DB_PATH, LOG_FILE_PATH, THUMBNAIL_DIR, SHOWCASE_ASPECT_RATIOS, SHOWCASE_RESOLUTIONS
from core.showcase_config import ShowcaseConfig
from utils.logger import get_logger

logger = get_logger(__name__)


class PreferencesDialog(QDialog):
    """偏好设置对话框。

    提供：
    1. 主题选择（7 个 QRadioButton + 色值预览方块）
    2. 展示图默认参数配置（画布比例、分辨率、背景色、字体等）

    Attributes:
        settings_mgr: SettingsManager 实例。
        theme_mgr: ThemeManager 实例。
    """

    def __init__(
        self,
        settings_mgr: Any,
        theme_mgr: Any,
        parent: Any = None,
    ) -> None:
        """初始化偏好设置对话框。

        Args:
            settings_mgr: SettingsManager 实例。
            theme_mgr: ThemeManager 实例。
            parent: 父 QWidget。
        """
        super().__init__(parent)
        self.settings_mgr = settings_mgr
        self.theme_mgr = theme_mgr
        self._theme_radios: dict[str, QRadioButton] = {}
        self._setup_ui()
        self._load_current_settings()

    def _setup_ui(self) -> None:
        """构建对话框 UI。"""
        self.setWindowTitle("偏好设置")
        self.setMinimumWidth(500)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # ── 主题选择区 ──
        theme_group = QGroupBox("主题选择")
        theme_layout = QVBoxLayout(theme_group)

        # 主题单选按钮 + 色值预览
        theme_names = self.theme_mgr.get_theme_names()
        for key, display_name in theme_names:
            row_layout = QHBoxLayout()

            radio = QRadioButton(display_name)
            radio.setProperty("theme_key", key)
            self._theme_radios[key] = radio
            row_layout.addWidget(radio)

            # 色值预览方块
            colors = self.theme_mgr.themes.get(key, {})
            for field in ["accent_color", "window_bg", "sidebar_bg", "content_bg"]:
                color_hex = colors.get(field, "#CCCCCC")
                swatch = self._create_color_swatch(color_hex)
                row_layout.addWidget(swatch)

            row_layout.addStretch()
            theme_layout.addLayout(row_layout)

        layout.addWidget(theme_group)

        # ── 展示图默认参数区 ──
        showcase_group = QGroupBox("展示图默认参数")
        showcase_form = QFormLayout(showcase_group)

        self.aspect_combo = QComboBox()
        self.aspect_combo.addItems(SHOWCASE_ASPECT_RATIOS)
        showcase_form.addRow("画布比例:", self.aspect_combo)

        self.resolution_combo = QComboBox()
        showcase_form.addRow("分辨率:", self.resolution_combo)
        self._update_resolutions(SHOWCASE_ASPECT_RATIOS[0])

        self.aspect_combo.currentTextChanged.connect(self._on_aspect_changed)

        self.bg_color_label = QLabel()
        self.bg_color_label.setText("#f5f0e6")
        showcase_form.addRow("背景色:", self.bg_color_label)

        self.font_combo = QComboBox()
        self.font_combo.addItems(["Microsoft YaHei", "SimHei", "SimSun", "Arial"])
        showcase_form.addRow("字体:", self.font_combo)

        self.format_combo = QComboBox()
        self.format_combo.addItems(["JPEG", "PNG"])
        showcase_form.addRow("输出格式:", self.format_combo)

        layout.addWidget(showcase_group)

        # ── 存储位置区 ──
        storage_group = QGroupBox("存储位置")
        storage_layout = QVBoxLayout(storage_group)

        # 存储路径信息
        info_form = QFormLayout()

        self._data_dir_label = QLabel(str(APP_DATA_DIR))
        self._data_dir_label.setWordWrap(True)
        info_form.addRow("数据目录:", self._data_dir_label)

        self._db_label = QLabel()
        self._db_label.setWordWrap(True)
        info_form.addRow("数据库:", self._db_label)

        self._thumb_label = QLabel()
        self._thumb_label.setWordWrap(True)
        info_form.addRow("缩略图缓存:", self._thumb_label)

        self._log_label = QLabel()
        self._log_label.setWordWrap(True)
        info_form.addRow("日志文件:", self._log_label)

        self._total_label = QLabel()
        info_form.addRow("总占用:", self._total_label)

        storage_layout.addLayout(info_form)

        # 刷新和更改按钮
        storage_btn_layout = QHBoxLayout()
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self._refresh_storage_info)
        storage_btn_layout.addWidget(refresh_btn)

        change_btn = QPushButton("更改存储位置...")
        change_btn.clicked.connect(self._on_change_storage)
        storage_btn_layout.addWidget(change_btn)

        storage_btn_layout.addStretch()
        storage_layout.addLayout(storage_btn_layout)

        layout.addWidget(storage_group)

        # 初始加载存储信息
        self._refresh_storage_info()

        # ── 按钮区 ──
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        ok_btn = QPushButton("确定")
        ok_btn.clicked.connect(self._on_ok)
        btn_layout.addWidget(ok_btn)

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)

        layout.addLayout(btn_layout)

    def _create_color_swatch(self, color_hex: str) -> QLabel:
        """创建色值预览方块。

        Args:
            color_hex: HEX 颜色字符串。

        Returns:
            显示该颜色的 QLabel。
        """
        swatch = QLabel()
        swatch.setFixedSize(24, 24)
        swatch.setStyleSheet(
            f"QLabel {{ background-color: {color_hex}; "
            f"border: 1px solid #999; border-radius: 4px; }}"
        )
        return swatch

    def _load_current_settings(self) -> None:
        """加载当前设置。"""
        # 主题
        current_theme = self.theme_mgr.get_current_theme()
        radio = self._theme_radios.get(current_theme)
        if radio:
            radio.setChecked(True)

        # 展示图配置
        config = self.settings_mgr.get_showcase_config()
        self.aspect_combo.setCurrentText(config.aspect_ratio)
        self._update_resolutions(config.aspect_ratio)
        self.resolution_combo.setCurrentText(config.resolution)
        self.bg_color_label.setText(config.bg_color)
        self.font_combo.setCurrentText(config.font_family)
        self.format_combo.setCurrentText(config.output_format)

    def _on_aspect_changed(self, aspect: str) -> None:
        """画布比例变更回调。

        Args:
            aspect: 新的画布比例。
        """
        self._update_resolutions(aspect)

    def _update_resolutions(self, aspect: str) -> None:
        """更新分辨率下拉列表。

        Args:
            aspect: 画布比例。
        """
        self.resolution_combo.clear()
        resolutions = SHOWCASE_RESOLUTIONS.get(aspect, [])
        self.resolution_combo.addItems(resolutions)

    def _on_ok(self) -> None:
        """确定按钮回调。"""
        # 保存主题
        selected_theme = self.get_selected_theme()
        if selected_theme:
            self.theme_mgr.apply_theme(selected_theme)

        # 保存展示图配置
        config = self.get_showcase_config()
        self.settings_mgr.set_showcase_config(config)

        logger.info("偏好设置已保存: theme=%s", selected_theme)
        self.accept()

    def _refresh_storage_info(self) -> None:
        """刷新存储位置信息，计算各部分大小。"""
        # 数据库
        db_size = self._file_size(DB_PATH)
        self._db_label.setText(f"{DB_PATH}  ({db_size})")

        # 缩略图缓存
        thumb_count, thumb_size = self._dir_info(THUMBNAIL_DIR)
        self._thumb_label.setText(
            f"{THUMBNAIL_DIR}  ({thumb_count} 个文件, {thumb_size})"
        )

        # 日志文件
        log_size = self._file_size(LOG_FILE_PATH)
        self._log_label.setText(f"{LOG_FILE_PATH}  ({log_size})")

        # 总占用
        total_size = self._dir_total_size(APP_DATA_DIR)
        self._total_label.setText(f"<b>{total_size}</b>")

    def _on_change_storage(self) -> None:
        """更改存储位置：选择新目录，复制文件，保存路径。"""
        new_dir = QFileDialog.getExistingDirectory(
            self, "选择新的存储位置",
            str(APP_DATA_DIR.parent),
        )
        if not new_dir:
            return

        new_path = Path(new_dir) / "photomanager"

        # 确认操作
        reply = QMessageBox.warning(
            self, "确认更改存储位置",
            f"将把所有数据从:\n  {APP_DATA_DIR}\n复制到:\n  {new_path}\n\n"
            f"更改将在下次启动后生效。\n是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            # 创建目标目录
            new_path.mkdir(parents=True, exist_ok=True)

            # 复制所有文件
            for item in APP_DATA_DIR.iterdir():
                dest = new_path / item.name
                if item.is_file():
                    shutil.copy2(str(item), str(dest))
                elif item.is_dir():
                    if dest.exists():
                        shutil.rmtree(str(dest))
                    shutil.copytree(str(item), str(dest))

            # 保存新路径到设置
            self.settings_mgr.set("custom_data_dir", str(new_path))

            QMessageBox.information(
                self, "完成",
                f"数据已复制到:\n{new_path}\n\n"
                f"请重启应用以使更改生效。\n"
                f"确认无误后可删除旧目录:\n{APP_DATA_DIR}",
            )
            logger.info("存储位置已更改: %s -> %s", APP_DATA_DIR, new_path)

        except Exception as exc:
            QMessageBox.critical(
                self, "错误", f"更改存储位置失败:\n{exc}",
            )
            logger.error("更改存储位置失败: %s", exc, exc_info=True)

    @staticmethod
    def _file_size(path: Path) -> str:
        """获取文件大小（可读格式）。

        Args:
            path: 文件路径。

        Returns:
            如 "1.5 MB" 的字符串，不存在返回 "不存在"。
        """
        try:
            if path.exists():
                size = path.stat().st_size
                return PreferencesDialog._format_size(size)
        except OSError:
            pass
        return "不存在"

    @staticmethod
    def _dir_info(path: Path) -> tuple[int, str]:
        """获取目录信息（文件数 + 总大小）。

        Args:
            path: 目录路径。

        Returns:
            (文件数, 可读大小字符串)。
        """
        if not path.exists():
            return (0, "不存在")
        total = 0
        count = 0
        try:
            for root, _dirs, files in os.walk(str(path)):
                for f in files:
                    fp = os.path.join(root, f)
                    try:
                        total += os.path.getsize(fp)
                        count += 1
                    except OSError:
                        pass
        except OSError:
            pass
        return (count, PreferencesDialog._format_size(total))

    @staticmethod
    def _dir_total_size(path: Path) -> str:
        """获取目录总大小（可读格式）。

        Args:
            path: 目录路径。

        Returns:
            如 "125.3 MB" 的字符串。
        """
        if not path.exists():
            return "0 B"
        total = 0
        try:
            for root, _dirs, files in os.walk(str(path)):
                for f in files:
                    fp = os.path.join(root, f)
                    try:
                        total += os.path.getsize(fp)
                    except OSError:
                        pass
        except OSError:
            pass
        return PreferencesDialog._format_size(total)

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        """将字节数格式化为可读字符串。

        Args:
            size_bytes: 字节数。

        Returns:
            如 "1.5 MB" 的字符串。
        """
        if size_bytes < 1024:
            return f"{size_bytes} B"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f} KB"
        elif size_bytes < 1024 * 1024 * 1024:
            return f"{size_bytes / (1024 * 1024):.1f} MB"
        else:
            return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"

    def get_selected_theme(self) -> str:
        """获取选中的主题键名。

        Returns:
            主题键名。
        """
        for key, radio in self._theme_radios.items():
            if radio.isChecked():
                return key
        return "gray"

    def get_showcase_config(self) -> ShowcaseConfig:
        """获取展示图配置。

        Returns:
            ShowcaseConfig 实例。
        """
        return ShowcaseConfig(
            aspect_ratio=self.aspect_combo.currentText(),
            resolution=self.resolution_combo.currentText(),
            bg_color=self.bg_color_label.text(),
            bg_type="color",
            bg_image_path="",
            font_family=self.font_combo.currentText(),
            font_size=0,
            output_format=self.format_combo.currentText(),
        )
