"""时间轴面板模块。

TimelinePanel：自绘柱状图/折线图显示图片按时间分布，
支持月/日/十年粒度切换，点击柱状图发射 timeline_clicked 信号。
"""

from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal, QRect, QPoint
from PyQt6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPen,
    QBrush,
    QMouseEvent,
)
from PyQt6.QtWidgets import QWidget

from utils.logger import get_logger

logger = get_logger(__name__)


class TimelinePanel(QWidget):
    """时间轴面板。

    自绘柱状图或折线图显示图片按时间分布。
    支持月/日/十年粒度切换，点击柱状图发射 timeline_clicked 信号。

    Signals:
        timeline_clicked(str): 时间轴点击（发射时间分组键）。
    """

    timeline_clicked = pyqtSignal(str)

    # 颜色常量
    BAR_COLOR = QColor("#4A90D9")
    BAR_HOVER_COLOR = QColor("#5BA0E9")
    BAR_SELECTED_COLOR = QColor("#2196F3")
    BAR_HIGHLIGHT_COLOR = QColor("#FF9800")  # 联动高亮（橙色）
    AXIS_COLOR = QColor("#CCCCCC")
    TEXT_COLOR = QColor("#333333")
    BG_COLOR = QColor(255, 255, 255, 0)  # 透明背景

    def __init__(self, parent: Any = None) -> None:
        """初始化时间轴面板。

        Args:
            parent: 父 QWidget。
        """
        super().__init__(parent)
        self._data: dict[str, int] = {}
        self._granularity: str = "month"
        self._chart_type: str = "bar"
        self._collapsed: bool = False
        self._hovered_bar: int = -1
        self._selected_key: str = ""
        self._highlight_prefix: str = ""  # 外部联动高亮前缀
        self._bar_rects: list[tuple[QRect, str]] = []
        self.setMinimumHeight(120)
        self.setMouseTracking(True)

    def set_data(self, data: dict[str, int]) -> None:
        """设置时间轴数据。

        Args:
            data: {时间分组键: 图片数量} 字典。
        """
        self._data = dict(sorted(data.items()))
        self._selected_key = ""
        self._highlight_prefix = ""
        self.update()
        logger.debug("时间轴数据更新: %d 个分组", len(self._data))

    def set_granularity(self, granularity: str) -> None:
        """设置时间粒度。

        Args:
            granularity: 粒度类型，"month" / "day" / "decade"。
        """
        self._granularity = granularity
        self.update()

    def paintEvent(self, event: Any) -> None:
        """绘制时间轴图表。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()
        margin_left = 40
        margin_right = 10
        margin_top = 10
        margin_bottom = 30

        chart_rect = QRect(
            rect.x() + margin_left,
            rect.y() + margin_top,
            rect.width() - margin_left - margin_right,
            rect.height() - margin_top - margin_bottom,
        )

        if not self._data:
            painter.setPen(QPen(self.TEXT_COLOR))
            painter.drawText(chart_rect, Qt.AlignmentFlag.AlignCenter, "暂无数据")
            painter.end()
            return

        # 计算最大值
        max_count = max(self._data.values()) if self._data else 1
        if max_count == 0:
            max_count = 1

        # 绘制坐标轴
        painter.setPen(QPen(self.AXIS_COLOR, 1))
        painter.drawLine(
            chart_rect.bottomLeft(),
            QPoint(chart_rect.right(), chart_rect.bottom()),
        )

        # 绘制 Y 轴刻度
        painter.setPen(QPen(self.TEXT_COLOR))
        font = QFont()
        font.setPointSize(8)
        painter.setFont(font)

        y_steps = 4
        for i in range(y_steps + 1):
            value = int(max_count * i / y_steps)
            y = chart_rect.bottom() - int(chart_rect.height() * i / y_steps)
            painter.drawText(
                QRect(0, y - 10, margin_left - 5, 20),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                str(value),
            )
            # 水平网格线
            painter.setPen(QPen(QColor(240, 240, 240), 1, Qt.PenStyle.DotLine))
            painter.drawLine(QPoint(chart_rect.left(), y), QPoint(chart_rect.right(), y))
            painter.setPen(QPen(self.TEXT_COLOR))

        # 绘制柱状图
        self._bar_rects.clear()
        bar_count = len(self._data)
        if bar_count == 0:
            painter.end()
            return

        bar_width = chart_rect.width() / bar_count
        bar_spacing = min(bar_width * 0.2, 4)
        actual_bar_width = bar_width - bar_spacing

        for i, (key, count) in enumerate(self._data.items()):
            bar_height = int(chart_rect.height() * count / max_count) if max_count > 0 else 0
            bar_x = chart_rect.left() + i * bar_width + bar_spacing / 2
            bar_y = chart_rect.bottom() - bar_height
            bar_rect = QRect(int(bar_x), bar_y, int(actual_bar_width), bar_height)

            # 选择颜色
            if key == self._selected_key:
                color = self.BAR_SELECTED_COLOR
            elif self._highlight_prefix and (
                key == self._highlight_prefix
                or key.startswith(self._highlight_prefix)
                or self._highlight_prefix.startswith(key)
            ):
                color = self.BAR_HIGHLIGHT_COLOR
            elif i == self._hovered_bar:
                color = self.BAR_HOVER_COLOR
            else:
                color = self.BAR_COLOR

            painter.setBrush(QBrush(color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRect(bar_rect)

            # 记录柱状图矩形和键
            self._bar_rects.append((bar_rect, key))

            # 绘制 X 轴标签
            label = self._format_label(key)
            painter.setPen(QPen(self.TEXT_COLOR))
            painter.drawText(
                QRect(int(bar_x), chart_rect.bottom() + 5, int(actual_bar_width), 20),
                Qt.AlignmentFlag.AlignCenter,
                label,
            )

        painter.end()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """鼠标移动事件，更新悬停状态。"""
        pos = event.position().toPoint()
        hovered = -1
        for i, (rect, _) in enumerate(self._bar_rects):
            if rect.contains(pos):
                hovered = i
                break

        if hovered != self._hovered_bar:
            self._hovered_bar = hovered
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """鼠标点击事件，发射 timeline_clicked 信号。"""
        if event.button() != Qt.MouseButton.LeftButton:
            return

        pos = event.position().toPoint()
        for rect, key in self._bar_rects:
            if rect.contains(pos):
                self._selected_key = key
                self._highlight_prefix = ""  # 清除外部联动高亮
                self.timeline_clicked.emit(key)
                self.update()
                logger.info("时间轴点击: %s", key)
                break

    def highlight_by_prefix(self, time_prefix: str) -> None:
        """根据时间前缀高亮对应柱状（外部联动用）。

        设置内部高亮标记并触发重绘。同时清除之前的点击选中状态，
        确保同一时刻只有一种高亮类型（点击蓝色或联动橙色）。

        Args:
            time_prefix: 时间前缀（如 "2024" 或 "2024-01"）。
        """
        self._highlight_prefix = time_prefix
        self._selected_key = ""  # 清除点击选中，避免双重高亮
        self.update()
        logger.debug("时间轴联动高亮: %s", time_prefix)

    def _format_label(self, key: str) -> str:
        """格式化 X 轴标签。

        Args:
            key: 时间分组键。

        Returns:
            格式化后的标签字符串。
        """
        if self._granularity == "decade":
            return key
        elif self._granularity == "month":
            # "2024-01" → "24-01"
            if len(key) >= 7:
                return key[2:]
            return key
        elif self._granularity == "day":
            # "2024-01-15" → "01-15"
            if len(key) >= 10:
                return key[5:]
            return key
        return key

    def leaveEvent(self, event: Any) -> None:
        """鼠标离开事件，清除悬停状态。"""
        self._hovered_bar = -1
        self.update()
