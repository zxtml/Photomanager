"""详情面板模块。

EXIF 参数表格 + 操作按钮（生成展示图/打标签/标记喜爱）+ 展示图预览。
按钮带 QtAwesome 图标。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap, QIcon
from PyQt6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.models import ImageRecord, Tag
from utils.file_utils import FileUtils
from utils.logger import get_logger

logger = get_logger(__name__)

try:
    import qtawesome as qta
    QTA_AVAILABLE: bool = True
except ImportError:
    QTA_AVAILABLE = False
    logger.warning("qtawesome 未安装，详情面板按钮将不显示图标")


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


class DetailPanel(QWidget):
    """详情面板。

    显示选中图片的 EXIF 参数信息和操作按钮。

    Signals:
        favorite_toggled(int, bool): 喜爱标记切换（图片 ID, 是否喜爱）。
        showcase_requested(int): 请求生成展示图（图片 ID）。
        tag_requested(int): 请求打标签（图片 ID）。
    """

    favorite_toggled = pyqtSignal(int, bool)
    showcase_requested = pyqtSignal(int)
    tag_requested = pyqtSignal(int)

    def __init__(self, parent: Any = None) -> None:
        """初始化详情面板。

        Args:
            parent: 父 QWidget。
        """
        super().__init__(parent)
        self._current_image: ImageRecord | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建详情面板 UI。"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        # 标题
        title_label = QLabel("图片详情")
        title_font = title_label.font()
        title_font.setBold(True)
        title_font.setPointSize(12)
        title_label.setFont(title_font)
        layout.addWidget(title_label)

        # EXIF 参数表格
        exif_group = QGroupBox("EXIF 参数")
        exif_layout = QVBoxLayout(exif_group)

        self.exif_table = QTableWidget(0, 2)
        self.exif_table.setHorizontalHeaderLabels(["参数", "值"])
        self.exif_table.horizontalHeader().setStretchLastSection(True)
        self.exif_table.verticalHeader().setVisible(False)
        self.exif_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.exif_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        exif_layout.addWidget(self.exif_table)

        layout.addWidget(exif_group)

        # 操作按钮
        actions_group = QGroupBox("操作")
        actions_layout = QHBoxLayout(actions_group)

        self.showcase_btn = QPushButton(" 生成展示图")
        self.showcase_btn.setIcon(_get_icon("fa5s.camera"))
        self.showcase_btn.clicked.connect(self._on_showcase_clicked)
        actions_layout.addWidget(self.showcase_btn)

        self.tag_btn = QPushButton(" 打标签")
        self.tag_btn.setIcon(_get_icon("fa5s.tag"))
        self.tag_btn.clicked.connect(self._on_tag_clicked)
        actions_layout.addWidget(self.tag_btn)

        self.favorite_btn = QPushButton(" 标记喜爱")
        self.favorite_btn.setCheckable(True)
        self.favorite_btn.setIcon(_get_icon("fa5s.heart"))
        self.favorite_btn.clicked.connect(self._on_favorite_clicked)
        actions_layout.addWidget(self.favorite_btn)

        layout.addWidget(actions_group)

        # 展示图预览
        preview_group = QGroupBox("展示图预览")
        preview_layout = QVBoxLayout(preview_group)

        self.preview_label = QLabel()
        self.preview_label.setObjectName("PreviewLabel")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setMinimumHeight(200)
        self.preview_label.setText("无预览")
        preview_layout.addWidget(self.preview_label)

        layout.addWidget(preview_group)

        layout.addStretch()

    def display_image(self, image_record: ImageRecord) -> None:
        """更新面板内容，显示指定图片的详情。

        Args:
            image_record: 图片记录。
        """
        self._current_image = image_record

        # 更新 EXIF 表格
        rows: list[tuple[str, str]] = [
            ("文件名", image_record.filename),
            ("文件路径", image_record.path),
            ("文件大小", FileUtils.format_file_size(image_record.file_size)),
            ("修改时间", image_record.modified_time or "未知"),
            ("ISO", image_record.iso or "未知"),
            ("光圈", image_record.aperture or "未知"),
            ("快门速度", image_record.shutter_speed or "未知"),
            ("焦距", image_record.focal_length or "未知"),
            ("镜头", image_record.lens_model or "未知"),
            ("相机", image_record.camera_model or "未知"),
            ("拍摄时间", image_record.shoot_time or "未知"),
            ("宽度", f"{image_record.width}px" if image_record.width else "未知"),
            ("高度", f"{image_record.height}px" if image_record.height else "未知"),
            ("主色调", image_record.dominant_color or "未分析"),
            ("直方图类型", image_record.histogram_type or "未分析"),
            ("地理位置", getattr(self, '_geo_text', '无GPS信息')),
            ("哈希值", (image_record.file_hash[:16] + "...") if image_record.file_hash else "未知"),
        ]

        self.exif_table.setRowCount(len(rows))
        for i, (key, value) in enumerate(rows):
            key_item = QTableWidgetItem(key)
            key_item.setFlags(key_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            value_item = QTableWidgetItem(value)
            value_item.setFlags(value_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.exif_table.setItem(i, 0, key_item)
            self.exif_table.setItem(i, 1, value_item)

        # 更新喜爱按钮
        self.favorite_btn.setChecked(image_record.is_favorite)
        self.favorite_btn.setText(" 取消喜爱" if image_record.is_favorite else " 标记喜爱")
        if image_record.is_favorite:
            self.favorite_btn.setIcon(_get_icon("fa5s.heart", "#FF6B6B"))
        else:
            self.favorite_btn.setIcon(_get_icon("fa5s.heart"))

        # 清空预览
        self.preview_label.setText("无预览")
        self.preview_label.setPixmap(QPixmap())

        # 启用按钮
        has_id = image_record.id is not None
        self.showcase_btn.setEnabled(has_id)
        self.tag_btn.setEnabled(has_id)
        self.favorite_btn.setEnabled(has_id)

    def set_geo_info(self, geo: dict | None) -> None:
        """设置地理位置信息。

        Args:
            geo: 地理位置字典 (country/province/city/latitude/longitude)，None 清空。
        """
        if geo and (geo.get("country") or geo.get("province") or geo.get("city")):
            parts = [geo.get("country", ""), geo.get("province", ""), geo.get("city", "")]
            parts = [p for p in parts if p]
            lat = geo.get("latitude")
            lon = geo.get("longitude")
            coord = f" ({lat:.4f}, {lon:.4f})" if lat and lon else ""
            self._geo_text = " ".join(parts) + coord
        else:
            self._geo_text = "无GPS信息"

        # 如果当前有图片，刷新显示
        if self._current_image:
            self.display_image(self._current_image)

    def show_preview(self, pixmap: QPixmap) -> None:
        """显示展示图预览。

        Args:
            pixmap: 展示图 QPixmap。
        """
        scaled = pixmap.scaled(
            400,
            300,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_label.setPixmap(scaled)

    def _on_showcase_clicked(self) -> None:
        """生成展示图按钮点击回调。"""
        if self._current_image and self._current_image.id is not None:
            self.showcase_requested.emit(self._current_image.id)

    def _on_tag_clicked(self) -> None:
        """打标签按钮点击回调。"""
        if self._current_image and self._current_image.id is not None:
            self.tag_requested.emit(self._current_image.id)

    def _on_favorite_clicked(self) -> None:
        """标记喜爱按钮点击回调。"""
        if self._current_image and self._current_image.id is not None:
            is_fav = self.favorite_btn.isChecked()
            self.favorite_toggled.emit(self._current_image.id, is_fav)
            self.favorite_btn.setText(" 取消喜爱" if is_fav else " 标记喜爱")
            if is_fav:
                self.favorite_btn.setIcon(_get_icon("fa5s.heart", "#FF6B6B"))
            else:
                self.favorite_btn.setIcon(_get_icon("fa5s.heart"))
