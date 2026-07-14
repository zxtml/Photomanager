"""重复照片检测结果对话框模块。

每组重复照片一排，横向展示缩略图。
每张照片下方显示文件路径 + "删除索引"按钮 + "删除文件"按钮。
"""

from __future__ import annotations

import os
from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from utils.file_utils import FileUtils
from utils.logger import get_logger

logger = get_logger(__name__)


class DuplicateDialog(QDialog):
    """重复照片检测结果对话框。

    每组重复照片一排，横向展示缩略图。
    每张照片下方显示文件路径 + "删除索引"按钮 + "删除文件"按钮。

    Signals:
        delete_index_requested: 请求删除图片索引 (image_path, )。
        delete_file_requested: 请求删除磁盘文件 (file_path, )。
    """

    delete_index_requested = pyqtSignal(str)
    delete_file_requested = pyqtSignal(str)

    def __init__(
        self,
        groups: list[dict[str, Any]],
        parent: Any = None,
    ) -> None:
        """初始化重复照片结果对话框。

        Args:
            groups: 重复组列表，每组包含 hash / files / size。
            parent: 父窗口。
        """
        super().__init__(parent)
        self.setWindowTitle("重复照片检测结果")
        self.setMinimumSize(800, 600)
        self._groups = groups
        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建对话框 UI。"""
        layout = QVBoxLayout(self)

        # 标题
        total_groups = len(self._groups)
        total_dupes = sum(len(g["files"]) for g in self._groups)
        title_label = QLabel(
            f"<h3>检测到 {total_groups} 组重复照片"
            f"（共 {total_dupes} 个文件）</h3>"
        )
        layout.addWidget(title_label)

        if total_groups == 0:
            layout.addWidget(QLabel("未发现重复照片。"))
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
            buttons.accepted.connect(self.accept)
            layout.addWidget(buttons)
            return

        # 滚动区域
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setSpacing(12)

        for i, group in enumerate(self._groups):
            group_widget = self._create_group_widget(i + 1, group)
            scroll_layout.addWidget(group_widget)

        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        layout.addWidget(scroll, 1)

        # 底部按钮
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def _create_group_widget(
        self,
        index: int,
        group: dict[str, Any],
    ) -> QWidget:
        """创建单组重复照片的展示组件。

        Args:
            index: 组序号（从 1 开始）。
            group: 重复组数据。

        Returns:
            包含该组所有照片的 QWidget。
        """
        container = QWidget()
        container.setStyleSheet(
            "QWidget#GroupContainer { border: 1px solid #ddd; "
            "border-radius: 6px; padding: 8px; }"
        )
        container.setObjectName("GroupContainer")

        layout = QVBoxLayout(container)
        layout.setSpacing(6)

        # 组标题
        file_count = len(group["files"])
        file_size = group.get("size", 0)
        size_str = FileUtils.format_file_size(file_size) if file_size else "未知"
        hash_str = group.get("hash", "")[:16]
        title = QLabel(
            f"<b>重复组 {index}</b> — {file_count} 张相同照片 "
            f"| 大小: {size_str} | 哈希: {hash_str}..."
        )
        layout.addWidget(title)

        # 横向排列缩略图
        thumbs_layout = QHBoxLayout()
        thumbs_layout.setSpacing(8)

        for file_path in group["files"]:
            thumb_widget = self._create_thumb_widget(file_path)
            thumbs_layout.addWidget(thumb_widget)

        thumbs_layout.addStretch()
        layout.addLayout(thumbs_layout)
        return container

    def _create_thumb_widget(self, file_path: str) -> QWidget:
        """创建单个缩略图组件（含路径 + 按钮）。

        Args:
            file_path: 图片文件路径。

        Returns:
            包含缩略图、路径和操作按钮的 QWidget。
        """
        widget = QWidget()
        widget.setMinimumWidth(160)
        widget.setMaximumWidth(200)

        layout = QVBoxLayout(widget)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 缩略图
        thumb_label = QLabel()
        thumb_label.setFixedSize(140, 140)
        thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb_label.setStyleSheet(
            "QLabel { border: 1px solid #ccc; border-radius: 4px; "
            "background: #f5f5f5; }"
        )

        pixmap = QPixmap(file_path)
        if not pixmap.isNull():
            scaled = pixmap.scaled(
                140, 140,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            thumb_label.setPixmap(scaled)
        else:
            thumb_label.setText("无法预览")

        layout.addWidget(thumb_label)

        # 文件名
        filename = os.path.basename(file_path)
        name_label = QLabel(filename)
        name_label.setWordWrap(True)
        name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_label.setStyleSheet("font-size: 12px;")
        layout.addWidget(name_label)

        # 文件路径（截断显示）
        dir_path = os.path.dirname(file_path)
        if len(dir_path) > 30:
            dir_path = "..." + dir_path[-27:]
        path_label = QLabel(dir_path)
        path_label.setWordWrap(True)
        path_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        path_label.setStyleSheet("font-size: 10px; color: #888;")
        layout.addWidget(path_label)

        # 删除索引按钮
        del_index_btn = QPushButton("删除索引")
        del_index_btn.setStyleSheet(
            "QPushButton { font-size: 11px; padding: 2px 6px; }"
        )
        del_index_btn.clicked.connect(
            lambda checked, p=file_path: self._on_delete_index(p)
        )
        layout.addWidget(del_index_btn)

        # 删除文件按钮
        del_file_btn = QPushButton("删除文件")
        del_file_btn.setStyleSheet(
            "QPushButton { font-size: 11px; padding: 2px 6px; "
            "color: #d32f2f; }"
        )
        del_file_btn.clicked.connect(
            lambda checked, p=file_path: self._on_delete_file(p)
        )
        layout.addWidget(del_file_btn)

        return widget

    def _on_delete_index(self, file_path: str) -> None:
        """删除索引按钮回调。

        Args:
            file_path: 图片文件路径。
        """
        reply = QMessageBox.question(
            self, "确认删除索引",
            f"将从数据库中删除以下图片的索引记录（不会删除文件）：\n"
            f"  {os.path.basename(file_path)}\n\n是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.delete_index_requested.emit(file_path)
            logger.info("请求删除索引: %s", file_path)

    def _on_delete_file(self, file_path: str) -> None:
        """删除文件按钮回调。

        Args:
            file_path: 图片文件路径。
        """
        reply = QMessageBox.question(
            self, "确认删除文件",
            f"将删除以下磁盘文件（不可恢复）：\n"
            f"  {file_path}\n\n是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            try:
                os.remove(file_path)
                self.delete_index_requested.emit(file_path)
                logger.info("已删除文件: %s", file_path)
            except OSError as exc:
                logger.error("删除文件失败: %s, %s", file_path, exc)
                QMessageBox.warning(
                    self, "删除失败",
                    f"删除文件失败:\n{exc}",
                )
