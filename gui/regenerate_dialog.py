"""缩略图重新生成对话框模块。

RegenerateDialog：选择需要重新生成缩略图的图片，
支持全选/取消全选，确认后发射 regenerate_requested 信号。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from database.models import ImageRecord
from utils.logger import get_logger

logger = get_logger(__name__)


class RegenerateDialog(QDialog):
    """缩略图重新生成对话框。

    显示图片列表，用户可勾选需要重新生成缩略图的图片。
    确认后发射 regenerate_requested 信号，携带选中的 ImageRecord 列表。

    Signals:
        regenerate_requested(list): 发射选中的 ImageRecord 列表。

    Attributes:
        images: 全部图片记录列表。
    """

    regenerate_requested = pyqtSignal(list)

    def __init__(
        self,
        images: list[ImageRecord],
        parent: Any = None,
    ) -> None:
        """初始化重新生成对话框。

        Args:
            images: 图片记录列表。
            parent: 父 QWidget。
        """
        super().__init__(parent)
        self.images = images
        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建对话框 UI。"""
        self.setWindowTitle("重新生成缩略图")
        self.setMinimumSize(500, 400)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # 说明文字
        info_label = QLabel(
            f"共 {len(self.images)} 张图片，选择需要重新生成缩略图的图片："
        )
        layout.addWidget(info_label)

        # 图片列表（带复选框）
        self.list_widget = QListWidget()
        for img in self.images:
            item = QListWidgetItem()
            item.setText(f"{img.filename}  ({img.path})")
            item.setData(Qt.ItemDataRole.UserRole, img)
            item.setCheckState(Qt.CheckState.Checked)
            self.list_widget.addItem(item)
        layout.addWidget(self.list_widget)

        # 全选/取消全选按钮
        select_layout = QHBoxLayout()
        self.select_all_btn = QPushButton("全选")
        self.select_all_btn.clicked.connect(self._on_select_all)
        select_layout.addWidget(self.select_all_btn)

        self.deselect_all_btn = QPushButton("取消全选")
        self.deselect_all_btn.clicked.connect(self._on_deselect_all)
        select_layout.addWidget(self.deselect_all_btn)

        select_layout.addStretch()
        layout.addLayout(select_layout)

        # 底部按钮区
        bottom_layout = QHBoxLayout()
        bottom_layout.addStretch()

        self.regenerate_btn = QPushButton("重新生成")
        self.regenerate_btn.clicked.connect(self._on_regenerate)
        bottom_layout.addWidget(self.regenerate_btn)

        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.clicked.connect(self.reject)
        bottom_layout.addWidget(self.cancel_btn)

        layout.addLayout(bottom_layout)

    def _on_select_all(self) -> None:
        """全选所有图片。"""
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            item.setCheckState(Qt.CheckState.Checked)

    def _on_deselect_all(self) -> None:
        """取消全选。"""
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            item.setCheckState(Qt.CheckState.Unchecked)

    def _on_regenerate(self) -> None:
        """确认重新生成。"""
        selected = self.get_selected_images()
        if not selected:
            return
        self.regenerate_requested.emit(selected)
        self.accept()

    def get_selected_images(self) -> list[ImageRecord]:
        """获取选中的图片列表。

        Returns:
            选中的 ImageRecord 列表。
        """
        selected: list[ImageRecord] = []
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                img = item.data(Qt.ItemDataRole.UserRole)
                if img is not None:
                    selected.append(img)
        return selected
