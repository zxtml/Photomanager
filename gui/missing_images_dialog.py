"""未链接图片处理对话框模块。

显示所有文件路径失效的图片列表。
每行：文件名 + 原路径 + "删除索引"按钮。
底部：全部删除索引 + 选择文件夹重新扫描。
"""

from __future__ import annotations

import os
from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.models import ImageRecord
from utils.file_utils import FileUtils
from utils.logger import get_logger

logger = get_logger(__name__)


class MissingImagesDialog(QDialog):
    """未链接图片处理对话框。

    显示所有文件路径失效的图片列表。
    每行：复选框 + 文件名 + 原路径 + "删除索引"按钮。
    底部：全部删除索引 + 选择文件夹重新扫描。

    Signals:
        delete_index_requested: 请求批量删除图片索引 (image_ids)。
        relink_requested: 请求重新扫描连接 (image_ids, search_dir)。
    """

    delete_index_requested = pyqtSignal(list)
    relink_requested = pyqtSignal(list, str)

    def __init__(
        self,
        missing_images: list[ImageRecord],
        parent: Any = None,
    ) -> None:
        """初始化未链接图片处理对话框。

        Args:
            missing_images: 路径失效的图片记录列表。
            parent: 父窗口。
        """
        super().__init__(parent)
        self.setWindowTitle("未链接图片处理")
        self.setMinimumSize(700, 500)
        self._missing_images = missing_images
        self._checkboxes: list[QCheckBox] = []
        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建对话框 UI。"""
        layout = QVBoxLayout(self)

        # 标题
        count = len(self._missing_images)
        title_label = QLabel(
            f"<h3>发现 {count} 张未链接图片</h3>"
            f"<span style='color: #666;'>"
            f"这些图片的文件路径已失效，可选择删除索引或重新扫描连接。"
            f"</span>"
        )
        title_label.setWordWrap(True)
        layout.addWidget(title_label)

        if count == 0:
            layout.addWidget(QLabel("没有未链接的图片，一切正常！"))
            close_btn = QPushButton("关闭")
            close_btn.clicked.connect(self.reject)
            layout.addWidget(close_btn)
            return

        # 表格
        self._table = QTableWidget(count, 4)
        self._table.setHorizontalHeaderLabels(["选择", "文件名", "原路径", "操作"])
        self._table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Fixed
        )
        self._table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self._table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self._table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Fixed
        )
        self._table.setColumnWidth(0, 50)
        self._table.setColumnWidth(3, 100)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        for i, img in enumerate(self._missing_images):
            # 复选框
            checkbox = QCheckBox()
            checkbox.setChecked(True)
            self._checkboxes.append(checkbox)
            checkbox_widget = QWidget()
            checkbox_layout = QHBoxLayout(checkbox_widget)
            checkbox_layout.addWidget(checkbox)
            checkbox_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            checkbox_layout.setContentsMargins(0, 0, 0, 0)
            self._table.setCellWidget(i, 0, checkbox_widget)

            # 文件名
            filename_item = QTableWidgetItem(img.filename or "未知")
            self._table.setItem(i, 1, filename_item)

            # 原路径
            path_item = QTableWidgetItem(img.path or "")
            self._table.setItem(i, 2, path_item)

            # 删除索引按钮
            del_widget = QWidget()
            del_layout = QHBoxLayout(del_widget)
            del_layout.setContentsMargins(2, 2, 2, 2)
            del_btn = QPushButton("删除索引")
            del_btn.setStyleSheet(
                "QPushButton { font-size: 11px; padding: 2px 6px; }"
            )
            img_id = img.id if img.id is not None else 0
            del_btn.clicked.connect(
                lambda checked, idx=img_id: self._on_delete_single(idx)
            )
            del_layout.addWidget(del_btn)
            self._table.setCellWidget(i, 3, del_widget)

        layout.addWidget(self._table, 1)

        # 底部操作栏
        bottom_layout = QHBoxLayout()

        select_all_btn = QPushButton("全选")
        select_all_btn.clicked.connect(self._on_select_all)
        bottom_layout.addWidget(select_all_btn)

        deselect_all_btn = QPushButton("取消全选")
        deselect_all_btn.clicked.connect(self._on_deselect_all)
        bottom_layout.addWidget(deselect_all_btn)

        bottom_layout.addStretch()

        # 全部删除索引按钮
        delete_all_btn = QPushButton(f"删除选中索引 ({count})")
        delete_all_btn.setStyleSheet(
            "QPushButton { background-color: #d32f2f; color: white; "
            "padding: 6px 16px; font-weight: bold; border-radius: 4px; }"
        )
        delete_all_btn.clicked.connect(self._on_delete_selected)
        bottom_layout.addWidget(delete_all_btn)

        # 重新扫描按钮
        relink_btn = QPushButton("选择文件夹重新扫描")
        relink_btn.setStyleSheet(
            "QPushButton { background-color: #1976d2; color: white; "
            "padding: 6px 16px; font-weight: bold; border-radius: 4px; }"
        )
        relink_btn.clicked.connect(self._on_relink)
        bottom_layout.addWidget(relink_btn)

        layout.addLayout(bottom_layout)

        # 关闭按钮
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.reject)
        layout.addWidget(close_btn)

    def _get_selected_ids(self) -> list[int]:
        """获取所有勾选的图片 ID 列表。

        Returns:
            勾选的图片 ID 列表。
        """
        selected: list[int] = []
        for i, checkbox in enumerate(self._checkboxes):
            if checkbox.isChecked() and i < len(self._missing_images):
                img_id = self._missing_images[i].id
                if img_id is not None:
                    selected.append(img_id)
        return selected

    def _on_select_all(self) -> None:
        """全选所有复选框。"""
        for checkbox in self._checkboxes:
            checkbox.setChecked(True)

    def _on_deselect_all(self) -> None:
        """取消全选。"""
        for checkbox in self._checkboxes:
            checkbox.setChecked(False)

    def _on_delete_single(self, image_id: int) -> None:
        """删除单条索引。

        Args:
            image_id: 图片 ID。
        """
        self.delete_index_requested.emit([image_id])
        logger.info("请求删除单条索引: id=%d", image_id)

    def _on_delete_selected(self) -> None:
        """删除所有勾选的索引。"""
        selected_ids = self._get_selected_ids()
        if not selected_ids:
            return
        self.delete_index_requested.emit(selected_ids)
        logger.info("请求删除 %d 条索引", len(selected_ids))

    def _on_relink(self) -> None:
        """选择文件夹重新扫描连接。"""
        folder = QFileDialog.getExistingDirectory(
            self,
            "选择搜索文件夹",
            "",
            QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks,
        )
        if not folder:
            return

        selected_ids = self._get_selected_ids()
        if not selected_ids:
            # 没有勾选任何项时，对所有缺失图片重新扫描
            selected_ids = [
                img.id for img in self._missing_images
                if img.id is not None
            ]

        self.relink_requested.emit(selected_ids, folder)
        logger.info(
            "请求重新扫描: %d 张图片, 搜索目录=%s",
            len(selected_ids), folder,
        )
        self.accept()
