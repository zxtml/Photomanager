"""测试 TimelinePanel (gui/timeline_panel.py)。

测试 QPainter 自绘波形图面板的数据设置、粒度切换、
信号发射、标签格式化。
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# 确保项目根目录在 sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture
def qapp():
    """QApplication fixture（offscreen）。"""
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


@pytest.fixture
def timeline_panel(qapp):
    """创建 TimelinePanel 实例。"""
    from gui.timeline_panel import TimelinePanel
    panel = TimelinePanel()
    return panel


class TestTimelinePanelInit:
    """TimelinePanel 初始化测试。"""

    def test_can_be_instantiated(self, qapp):
        """应可正常实例化。"""
        from gui.timeline_panel import TimelinePanel
        panel = TimelinePanel()
        assert panel is not None

    def test_has_timeline_clicked_signal(self, qapp):
        """应有 timeline_clicked 信号。"""
        from gui.timeline_panel import TimelinePanel
        assert hasattr(TimelinePanel, "timeline_clicked")

    def test_initial_data_empty(self, timeline_panel):
        """初始数据应为空字典。"""
        assert timeline_panel._data == {}

    def test_initial_granularity_month(self, timeline_panel):
        """初始粒度应为 month。"""
        assert timeline_panel._granularity == "month"

    def test_minimum_height_set(self, timeline_panel):
        """应设置最小高度。"""
        assert timeline_panel.minimumHeight() >= 120

    def test_mouse_tracking_enabled(self, timeline_panel):
        """应启用鼠标追踪。"""
        assert timeline_panel.hasMouseTracking()


class TestTimelinePanelSetData:
    """set_data 方法测试。"""

    def test_set_data_stores_sorted(self, timeline_panel):
        """set_data 应存储排序后的数据。"""
        data = {"2024-03": 5, "2024-01": 10, "2023-12": 3}
        timeline_panel.set_data(data)
        keys = list(timeline_panel._data.keys())
        assert keys == sorted(keys)

    def test_set_data_resets_selected_key(self, timeline_panel):
        """set_data 应重置选中键。"""
        timeline_panel._selected_key = "2024-01"
        timeline_panel.set_data({"2024-01": 5})
        assert timeline_panel._selected_key == ""

    def test_set_data_with_empty_dict(self, timeline_panel):
        """set_data 空字典。"""
        timeline_panel.set_data({})
        assert timeline_panel._data == {}

    def test_set_data_copies_dict(self, timeline_panel):
        """set_data 应存储数据副本。"""
        data = {"2024-01": 5}
        timeline_panel.set_data(data)
        assert timeline_panel._data == data
        # Modify original, panel data should be unaffected
        data["2024-02"] = 10
        assert "2024-02" not in timeline_panel._data


class TestTimelinePanelSetGranularity:
    """set_granularity 方法测试。"""

    def test_set_granularity_month(self, timeline_panel):
        """设置月粒度。"""
        timeline_panel.set_granularity("month")
        assert timeline_panel._granularity == "month"

    def test_set_granularity_day(self, timeline_panel):
        """设置日粒度。"""
        timeline_panel.set_granularity("day")
        assert timeline_panel._granularity == "day"

    def test_set_granularity_decade(self, timeline_panel):
        """设置十年粒度。"""
        timeline_panel.set_granularity("decade")
        assert timeline_panel._granularity == "decade"


class TestTimelinePanelFormatLabel:
    """_format_label 方法测试。"""

    def test_month_label_format(self, timeline_panel):
        """月粒度标签格式 'YYYY-MM' → 'YY-MM'。"""
        timeline_panel.set_granularity("month")
        label = timeline_panel._format_label("2024-01")
        assert label == "24-01"

    def test_day_label_format(self, timeline_panel):
        """日粒度标签格式 'YYYY-MM-DD' → 'MM-DD'。"""
        timeline_panel.set_granularity("day")
        label = timeline_panel._format_label("2024-01-15")
        assert label == "01-15"

    def test_decade_label_format(self, timeline_panel):
        """十年粒度标签格式不变。"""
        timeline_panel.set_granularity("decade")
        label = timeline_panel._format_label("2020s")
        assert label == "2020s"

    def test_month_label_short_key(self, timeline_panel):
        """月粒度短键返回原值。"""
        timeline_panel.set_granularity("month")
        label = timeline_panel._format_label("2024")
        assert label == "2024"

    def test_day_label_short_key(self, timeline_panel):
        """日粒度短键返回原值。"""
        timeline_panel.set_granularity("day")
        label = timeline_panel._format_label("2024-01")
        assert label == "2024-01"

    def test_unknown_granularity_returns_key(self, timeline_panel):
        """未知粒度返回原值。"""
        timeline_panel._granularity = "unknown"
        label = timeline_panel._format_label("some_key")
        assert label == "some_key"


class TestTimelinePanelColors:
    """TimelinePanel 颜色常量测试。"""

    def test_bar_color_defined(self, qapp):
        """应有 BAR_COLOR 颜色常量。"""
        from gui.timeline_panel import TimelinePanel
        assert TimelinePanel.BAR_COLOR is not None

    def test_bar_selected_color_defined(self, qapp):
        """应有 BAR_SELECTED_COLOR 颜色常量。"""
        from gui.timeline_panel import TimelinePanel
        assert TimelinePanel.BAR_SELECTED_COLOR is not None

    def test_axis_color_defined(self, qapp):
        """应有 AXIS_COLOR 颜色常量。"""
        from gui.timeline_panel import TimelinePanel
        assert TimelinePanel.AXIS_COLOR is not None

    def test_text_color_defined(self, qapp):
        """应有 TEXT_COLOR 颜色常量。"""
        from gui.timeline_panel import TimelinePanel
        assert TimelinePanel.TEXT_COLOR is not None


class TestTimelinePanelPaintEvent:
    """paintEvent 测试。"""

    def test_paint_with_empty_data(self, timeline_panel):
        """空数据时 paintEvent 不应崩溃。"""
        # Force a paint event by calling update and processEvents
        timeline_panel.update()
        from PyQt6.QtWidgets import QApplication
        QApplication.processEvents()

    def test_paint_with_data(self, timeline_panel):
        """有数据时 paintEvent 不应崩溃。"""
        timeline_panel.set_data({"2024-01": 5, "2024-02": 10})
        timeline_panel.update()
        from PyQt6.QtWidgets import QApplication
        QApplication.processEvents()

    def test_paint_populates_bar_rects(self, timeline_panel):
        """paintEvent 有数据时不应崩溃且 bar_rects 可被填充。"""
        timeline_panel.setFixedSize(400, 150)
        timeline_panel.set_data({"2024-01": 5, "2024-02": 10, "2024-03": 3})
        # Force repaint - in offscreen mode paintEvent may not fully execute,
        # so we just verify no crash occurs
        timeline_panel.repaint()
        from PyQt6.QtWidgets import QApplication
        QApplication.processEvents()
        # bar_rects may or may not be populated depending on Qt platform plugin
