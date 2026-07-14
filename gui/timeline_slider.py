"""横向时间轴滑轨组件。

横轴显示年份和月份刻度，用户拖动滑块选择时间段。
选中时间点后发射 time_selected 信号。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from utils.logger import get_logger

logger = get_logger(__name__)


class TimelineSlider(QWidget):
    """横向时间轴滑轨组件。

    横轴显示年份和月份刻度，用户拖动滑块选择时间段。
    选中时间点后发射 time_selected 信号。

    Signals:
        time_selected(str): 时间前缀，如 "2024" 或 "2024-01"。
    """

    time_selected = pyqtSignal(str)

    def __init__(self, parent: Any = None) -> None:
        """初始化时间轴滑轨。

        Args:
            parent: 父 QWidget。
        """
        super().__init__(parent)
        self._time_points: list[tuple[str, str]] = []  # [(label, time_prefix), ...]
        self._current_index: int = 0
        self._slider: QSlider | None = None
        self._scale_layout: QHBoxLayout | None = None
        self._current_label: QLabel | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建 UI 布局。

        布局结构：QLabel 标题 → QSlider 滑轨 → 刻度标签行 → QLabel 当前选中。
        """
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(2)

        # 顶部标题
        title_label = QLabel("时间轴")
        title_font = QFont()
        title_font.setBold(True)
        title_font.setPointSize(10)
        title_label.setFont(title_font)
        layout.addWidget(title_label)

        # 滑轨
        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setMinimum(0)
        self._slider.setMaximum(0)
        self._slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._slider.setTickInterval(1)
        layout.addWidget(self._slider)

        # 刻度标签行
        self._scale_layout = QHBoxLayout()
        self._scale_layout.setContentsMargins(0, 0, 0, 0)
        self._scale_layout.setSpacing(0)
        layout.addLayout(self._scale_layout)

        # 底部当前选中
        self._current_label = QLabel("—")
        current_font = QFont()
        current_font.setPointSize(9)
        self._current_label.setFont(current_font)
        layout.addWidget(self._current_label)

        # 滑块变化信号
        self._slider.valueChanged.connect(self._on_slider_changed)

        # 固定高度
        self.setFixedHeight(80)

    def set_time_points(self, points: list[tuple[str, str]]) -> None:
        """设置时间轴节点。

        重建滑轨刻度和标签。不会发射 time_selected 信号（仅用户拖动时发射）。

        Args:
            points: [(显示标签, 时间前缀), ...]
            例如 [("2024年", "2024"), ("  1月", "2024-01"), ...]
        """
        self._time_points = list(points)
        count = len(self._time_points)

        if count == 0:
            self._slider.setMaximum(0)
            self._current_label.setText("—")
            self._clear_scale_labels()
            return

        self._slider.setMaximum(count - 1)
        self._current_index = 0

        # 阻止信号，避免初始化时触发筛选
        self._slider.blockSignals(True)
        self._slider.setValue(0)
        self._slider.blockSignals(False)

        # 更新刻度标签
        self._update_scale_labels()

        # 更新当前选中显示（不发射信号）
        label, _prefix = self._time_points[0]
        self._current_label.setText(f"当前: {label.strip()}")
        logger.info("时间轴已加载 %d 个时间点", count)

    def _on_slider_changed(self, value: int) -> None:
        """滑块移动回调。

        Args:
            value: 滑块当前位置索引。
        """
        if not self._time_points:
            return

        if 0 <= value < len(self._time_points):
            self._current_index = value
            label, prefix = self._time_points[value]
            self._current_label.setText(f"当前: {label.strip()}")
            self.time_selected.emit(prefix)
            logger.debug("时间轴选择: %s (%s)", label.strip(), prefix)

    def set_current_by_prefix(self, time_prefix: str) -> None:
        """根据时间前缀定位滑块位置（外部联动用）。

        不会触发 time_selected 信号。

        Args:
            time_prefix: 时间前缀（如 "2024" 或 "2024-01"）。
        """
        if not self._time_points or not time_prefix or self._slider is None:
            return

        # 查找精确匹配的时间点
        target_idx = -1
        for i, (_label, prefix) in enumerate(self._time_points):
            if prefix == time_prefix:
                target_idx = i
                break

        # 精确匹配失败时尝试前缀匹配
        if target_idx < 0:
            for i, (_label, prefix) in enumerate(self._time_points):
                if prefix.startswith(time_prefix) or time_prefix.startswith(prefix):
                    target_idx = i
                    break

        if target_idx >= 0:
            self._slider.blockSignals(True)
            self._slider.setValue(target_idx)
            self._slider.blockSignals(False)
            self._current_index = target_idx
            label, _ = self._time_points[target_idx]
            self._current_label.setText(f"当前: {label.strip()}")
            logger.debug("滑轨联动定位: %s -> 索引 %d", time_prefix, target_idx)

    def _clear_scale_labels(self) -> None:
        """清空刻度标签行中的所有标签。"""
        if self._scale_layout is None:
            return
        while self._scale_layout.count() > 0:
            item = self._scale_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _update_scale_labels(self) -> None:
        """更新刻度标签显示。

        标签密度控制：时间点 > 20 个时只显示年份刻度，否则显示全部年月刻度。
        年份标签用粗体，月份标签用普通字体。
        """
        self._clear_scale_labels()

        count = len(self._time_points)
        if count == 0:
            return

        show_months = count <= 20

        for label, _prefix in self._time_points:
            is_year = label.strip().endswith("年")

            # 标签密度控制：时间点过多时跳过月份标签
            if not is_year and not show_months:
                continue

            lbl = QLabel(label.strip())
            font = lbl.font()
            font.setPointSize(8)
            font.setBold(is_year)
            lbl.setFont(font)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._scale_layout.addWidget(lbl, 1)
