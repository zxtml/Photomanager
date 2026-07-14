"""测试 TimelineWorker (workers/timeline_worker.py)。

测试十年/月/日三种粒度的时间分布计算，
以及数据结构验证和边界条件。
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# 确保项目根目录在 sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from database.models import ImageRecord


@pytest.fixture
def qapp():
    """QApplication fixture（offscreen）。"""
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


def make_image(shoot_time=None, **kwargs):
    """创建测试 ImageRecord。"""
    return ImageRecord(shoot_time=shoot_time, **kwargs)


class TestTimelineWorkerMonth:
    """月粒度分组测试。"""

    def test_month_grouping(self, qapp):
        """测试按月分组。"""
        from workers.timeline_worker import TimelineWorker

        images = [
            make_image(shoot_time="2024-01-15T10:00:00"),
            make_image(shoot_time="2024-01-20T14:00:00"),
            make_image(shoot_time="2024-03-10T08:00:00"),
            make_image(shoot_time="2023-12-25T18:00:00"),
        ]
        worker = TimelineWorker(images, granularity="month")
        data = worker._compute_distribution(images, "month")

        assert data["2024-01"] == 2
        assert data["2024-03"] == 1
        assert data["2023-12"] == 1

    def test_month_key_format(self, qapp):
        """月粒度键格式为 YYYY-MM。"""
        from workers.timeline_worker import TimelineWorker

        images = [make_image(shoot_time="2024-05-03T12:00:00")]
        worker = TimelineWorker(images, granularity="month")
        data = worker._compute_distribution(images, "month")
        assert "2024-05" in data

    def test_month_zero_padding(self, qapp):
        """月粒度月份应补零。"""
        from workers.timeline_worker import TimelineWorker

        images = [make_image(shoot_time="2024-01-03T12:00:00")]
        worker = TimelineWorker(images, granularity="month")
        data = worker._compute_distribution(images, "month")
        assert "2024-01" in data  # 不是 "2024-1"


class TestTimelineWorkerDay:
    """日粒度分组测试。"""

    def test_day_grouping(self, qapp):
        """测试按日分组。"""
        from workers.timeline_worker import TimelineWorker

        images = [
            make_image(shoot_time="2024-01-15T10:00:00"),
            make_image(shoot_time="2024-01-15T18:00:00"),
            make_image(shoot_time="2024-01-16T08:00:00"),
        ]
        worker = TimelineWorker(images, granularity="day")
        data = worker._compute_distribution(images, "day")

        assert data["2024-01-15"] == 2
        assert data["2024-01-16"] == 1

    def test_day_key_format(self, qapp):
        """日粒度键格式为 YYYY-MM-DD。"""
        from workers.timeline_worker import TimelineWorker

        images = [make_image(shoot_time="2024-05-03T12:00:00")]
        worker = TimelineWorker(images, granularity="day")
        data = worker._compute_distribution(images, "day")
        assert "2024-05-03" in data


class TestTimelineWorkerDecade:
    """十年粒度分组测试。"""

    def test_decade_grouping(self, qapp):
        """测试按十年分组。"""
        from workers.timeline_worker import TimelineWorker

        images = [
            make_image(shoot_time="2024-01-15T10:00:00"),
            make_image(shoot_time="2023-06-20T14:00:00"),
            make_image(shoot_time="2015-03-10T08:00:00"),
            make_image(shoot_time="2008-12-25T18:00:00"),
            make_image(shoot_time="1999-01-01T00:00:00"),
        ]
        worker = TimelineWorker(images, granularity="decade")
        data = worker._compute_distribution(images, "decade")

        assert data["2020s"] == 2   # 2024, 2023
        assert data["2010s"] == 1   # 2015
        assert data["2000s"] == 1   # 2008
        assert data["1990s"] == 1   # 1999

    def test_decade_key_format(self, qapp):
        """十年粒度键格式为 NNNNs。"""
        from workers.timeline_worker import TimelineWorker

        images = [make_image(shoot_time="2024-01-15T10:00:00")]
        worker = TimelineWorker(images, granularity="decade")
        data = worker._compute_distribution(images, "decade")
        assert "2020s" in data

    def test_decade_boundary_year(self, qapp):
        """测试十年边界年份（如 2020 应归入 2020s）。"""
        from workers.timeline_worker import TimelineWorker

        images = [
            make_image(shoot_time="2019-06-15T10:00:00"),
            make_image(shoot_time="2020-01-01T00:00:00"),
        ]
        worker = TimelineWorker(images, granularity="decade")
        data = worker._compute_distribution(images, "decade")
        assert data["2010s"] == 1
        assert data["2020s"] == 1


class TestTimelineWorkerEdgeCases:
    """TimelineWorker 边界条件测试。"""

    def test_no_shoot_time(self, qapp):
        """无拍摄时间的图片归入 '未知'。"""
        from workers.timeline_worker import TimelineWorker

        images = [
            make_image(shoot_time=None),
            make_image(shoot_time="2024-01-15T10:00:00"),
        ]
        worker = TimelineWorker(images, granularity="month")
        data = worker._compute_distribution(images, "month")
        assert data["未知"] == 1
        assert data["2024-01"] == 1

    def test_invalid_shoot_time(self, qapp):
        """无效时间字符串归入 '未知'。"""
        from workers.timeline_worker import TimelineWorker

        images = [make_image(shoot_time="invalid_date")]
        worker = TimelineWorker(images, granularity="month")
        data = worker._compute_distribution(images, "month")
        assert data["未知"] == 1

    def test_empty_list(self, qapp):
        """空列表返回空字典。"""
        from workers.timeline_worker import TimelineWorker

        worker = TimelineWorker([], granularity="month")
        data = worker._compute_distribution([], "month")
        assert data == {}

    def test_result_is_sorted(self, qapp):
        """结果应按键排序。"""
        from workers.timeline_worker import TimelineWorker

        images = [
            make_image(shoot_time="2024-01-15T10:00:00"),
            make_image(shoot_time="2022-06-20T14:00:00"),
            make_image(shoot_time="2023-03-10T08:00:00"),
        ]
        worker = TimelineWorker(images, granularity="month")
        data = worker._compute_distribution(images, "month")
        keys = list(data.keys())
        assert keys == sorted(keys)

    def test_result_values_are_int(self, qapp):
        """结果值应为整数。"""
        from workers.timeline_worker import TimelineWorker

        images = [make_image(shoot_time="2024-01-15T10:00:00")]
        worker = TimelineWorker(images, granularity="month")
        data = worker._compute_distribution(images, "month")
        for v in data.values():
            assert isinstance(v, int)


class TestTimelineWorkerRun:
    """TimelineWorker.run() 方法测试。"""

    def test_run_empty_emits_finished(self, qapp):
        """空列表时 run 应发射 finished 信号。"""
        from workers.timeline_worker import TimelineWorker

        worker = TimelineWorker([], granularity="month")
        # Mock the signal emission
        with patch.object(worker, "emit_finished") as mock_finished, \
             patch.object(worker, "emit_progress") as mock_progress:
            worker.run()
            mock_progress.assert_called()
            mock_finished.assert_called_once()
            result = mock_finished.call_args[0][0]
            assert result["task_type"] == "timeline"
            assert result["data"] == {}

    def test_run_with_data_emits_correct_result(self, qapp):
        """有数据时 run 应发射正确的分组结果。"""
        from workers.timeline_worker import TimelineWorker

        images = [
            make_image(shoot_time="2024-01-15T10:00:00"),
            make_image(shoot_time="2024-01-20T14:00:00"),
            make_image(shoot_time="2024-03-10T08:00:00"),
        ]
        worker = TimelineWorker(images, granularity="month")
        with patch.object(worker, "emit_finished") as mock_finished:
            worker.run()
            result = mock_finished.call_args[0][0]
            assert result["task_type"] == "timeline"
            assert result["data"]["2024-01"] == 2
            assert result["data"]["2024-03"] == 1
            assert result["granularity"] == "month"

    def test_task_type_is_timeline(self, qapp):
        """_task_type 应为 'timeline'。"""
        from workers.timeline_worker import TimelineWorker

        worker = TimelineWorker([], granularity="month")
        assert worker._task_type == "timeline"
