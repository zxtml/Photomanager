"""缩略图绘制代理模块。

ThumbnailDelegate(QStyledItemDelegate) 负责绘制缩略图网格中的每个单元格。
根据 Model data() 返回的 RowTypeRole 决定绘制方式：
- "image" → 绘制缩略图（或加载占位）+ 文件名 + 选中边框
- "header" → 绘制分组标题文本 + 浅色背景

Delegate 是无状态的，所有数据从 index.data(role) 获取。
加载动画通过 QTimer 驱动，定时触发视图重绘。
"""

from typing import Any

from PyQt6.QtCore import QEvent, QModelIndex, QRect, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QTransform
from PyQt6.QtWidgets import QStyleOptionViewItem, QStyledItemDelegate

from config import GRID_THUMBNAIL_SIZE
from gui.image_model import ImageModel
from utils.logger import get_logger

logger = get_logger(__name__)

try:
    import qtawesome as qta
    QTA_AVAILABLE: bool = True
except ImportError:
    QTA_AVAILABLE = False
    logger.warning("qtawesome 未安装，缩略图加载占位将使用文字")

# 选中边框颜色（与原实现一致）
SELECTED_BORDER_COLOR = "#4A90D9"
SELECTED_BORDER_WIDTH = 2


class ThumbnailDelegate(QStyledItemDelegate):
    """缩略图绘制代理。

    负责：
    1. 绘制图片行：缩略图（或加载占位 spinner）+ 文件名 + 选中边框
    2. 绘制标题行：粗体分组标题 + 浅色背景
    3. 处理鼠标事件路由（标题行不响应点击）

    Attributes:
        _loading_angle: 当前加载动画旋转角度。
        _loading_timer: 加载动画定时器（80ms 间隔）。
    """

    def __init__(self, parent: Any = None) -> None:
        """初始化缩略图绘制代理。

        Args:
            parent: 父 QObject（通常为 QListView）。
        """
        super().__init__(parent)
        self._loading_angle: int = 0
        self._loading_timer = QTimer(parent)
        self._loading_timer.timeout.connect(self._update_loading_angle)
        self._loading_timer.start(80)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        """绘制单元格。

        根据 RowTypeRole 分发到 _paint_image() 或 _paint_header()。

        Args:
            painter: 画笔。
            option: 样式选项（包含绘制区域 rect）。
            index: 模型索引。
        """
        if not index.isValid():
            return

        row_type = index.data(ImageModel.RowTypeRole)
        if row_type == "header":
            self._paint_header(painter, option, index)
        else:
            self._paint_image(painter, option, index)

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> QSize:
        """返回单元格尺寸。

        - 图片行：(GRID_THUMBNAIL_SIZE + 4, GRID_THUMBNAIL_SIZE + 44)
        - 标题行：宽行 × 30px（宽行强制独占一行）

        Args:
            option: 样式选项。
            index: 模型索引。

        Returns:
            单元格尺寸。
        """
        row_type = index.data(ImageModel.RowTypeRole)
        if row_type == "header":
            # 宽度设大值以强制标题行在 IconMode 流式布局中独占一行
            return QSize(9999, 30)
        else:
            return QSize(GRID_THUMBNAIL_SIZE + 4, GRID_THUMBNAIL_SIZE + 44)

    def editorEvent(
        self,
        event: QEvent,
        model: Any,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> bool:
        """处理鼠标事件 — 路由到 ThumbnailGrid 的信号。

        标题行消费所有鼠标事件（返回 True）以阻止选中；
        图片行不消费事件（返回 False），由 QListView 的 clicked /
        doubleClicked / customContextMenuRequested 信号处理。

        Args:
            event: 事件对象。
            model: 模型。
            option: 样式选项。
            index: 模型索引。

        Returns:
            True 表示事件已处理。
        """
        if not index.isValid():
            return False

        row_type = index.data(ImageModel.RowTypeRole)
        if row_type == "header":
            # 标题行：消费鼠标按下事件，阻止选中
            if event.type() == QEvent.Type.MouseButtonPress:
                return True
            if event.type() == QEvent.Type.MouseButtonDblClick:
                return True
            return False

        return False

    # ── 私有绘制方法 ────────────────────────────────────────

    def _paint_image(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        """绘制图片行：缩略图（或加载占位）+ 文件名 + 选中边框。

        Args:
            painter: 画笔。
            option: 样式选项。
            index: 模型索引。
        """
        record = index.data(ImageModel.ImageRole)
        if record is None:
            return

        rect = option.rect

        # 缩略图区域（cell 上部）
        thumb_x = rect.x() + 2
        thumb_y = rect.y() + 2
        thumb_w = GRID_THUMBNAIL_SIZE
        thumb_h = GRID_THUMBNAIL_SIZE

        thumb_rect = QRect(thumb_x, thumb_y, thumb_w, thumb_h)

        pixmap = index.data(Qt.ItemDataRole.DecorationRole)

        if pixmap is not None and not pixmap.isNull():
            # 绘制缩略图（pixmap 已在 Model.set_pixmap 中缩放）
            x = thumb_x + (thumb_w - pixmap.width()) // 2
            y = thumb_y + (thumb_h - pixmap.height()) // 2
            painter.drawPixmap(x, y, pixmap)
        else:
            # 绘制加载占位
            self._paint_placeholder(painter, thumb_rect)

        # 绘制文件名
        filename = record.filename or ""
        name_rect = QRect(
            rect.x() + 2,
            rect.y() + GRID_THUMBNAIL_SIZE + 4,
            GRID_THUMBNAIL_SIZE,
            40,
        )
        painter.setPen(QColor("#333333"))
        font = QFont()
        font.setPointSize(8)
        painter.setFont(font)
        painter.drawText(
            name_rect,
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            filename,
        )

        # 绘制选中边框
        selected = index.data(ImageModel.SelectedRole)
        if selected:
            self._paint_selection(painter, thumb_rect, True)

    def _paint_header(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        """绘制分组标题行：粗体文本 + 浅色背景。

        Args:
            painter: 画笔。
            option: 样式选项。
            index: 模型索引。
        """
        rect = option.rect

        # 浅色背景
        painter.fillRect(rect, QColor("#F0F0F0"))

        # 底部分隔线
        painter.setPen(QPen(QColor("#D0D0D0"), 1))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())

        # 粗体标题文本
        header_text = index.data(ImageModel.HeaderTextRole) or ""
        font = QFont()
        font.setBold(True)
        font.setPointSize(11)
        painter.setFont(font)
        painter.setPen(QColor("#333333"))

        text_rect = QRect(
            rect.x() + 4,
            rect.y(),
            rect.width() - 8,
            rect.height(),
        )
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            header_text,
        )

    def _paint_placeholder(self, painter: QPainter, rect: Any) -> None:
        """绘制加载占位图 — 旋转 spinner 动画。

        使用 qtawesome 的 fa5s.spinner 图标，根据 _loading_angle 旋转。
        qtawesome 不可用时回退到 "加载中..." 文本。

        Args:
            painter: 画笔。
            rect: 绘制区域。
        """
        painter.save()

        if QTA_AVAILABLE:
            try:
                icon = qta.icon("fa5s.spinner", color="#999999")
                pixmap = icon.pixmap(QSize(32, 32))
                transform = QTransform()
                transform.rotate(self._loading_angle)
                rotated = pixmap.transformed(
                    transform, Qt.TransformationMode.SmoothTransformation
                )
                # 居中绘制
                x = rect.x() + (rect.width() - rotated.width()) // 2
                y = rect.y() + (rect.height() - rotated.height()) // 2
                painter.drawPixmap(x, y, rotated)
            except Exception as exc:
                logger.debug("加载动画绘制失败: %s", exc)
                painter.setPen(QColor("#999999"))
                painter.drawText(
                    rect, Qt.AlignmentFlag.AlignCenter, "加载中..."
                )
        else:
            painter.setPen(QColor("#999999"))
            painter.drawText(
                rect, Qt.AlignmentFlag.AlignCenter, "加载中..."
            )

        painter.restore()

    def _paint_selection(
        self,
        painter: QPainter,
        rect: Any,
        selected: bool,
    ) -> None:
        """绘制选中状态边框。

        Args:
            painter: 画笔。
            rect: 绘制区域。
            selected: 是否选中。
        """
        if not selected:
            return

        painter.save()
        pen = QPen(QColor(SELECTED_BORDER_COLOR), SELECTED_BORDER_WIDTH)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 6, 6)
        painter.restore()

    def _update_loading_angle(self) -> None:
        """更新加载动画角度并触发视图重绘。

        每 80ms 将角度增加 30°（模 360°），然后触发父视图重绘。
        """
        self._loading_angle = (self._loading_angle + 30) % 360
        parent = self.parent()
        if parent is not None and hasattr(parent, "viewport"):
            parent.viewport().update()
