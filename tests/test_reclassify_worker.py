"""测试 ReclassifyWorker (workers/reclassify_worker.py)。

测试重新分类流程、progress 信号、finished 信号返回结果。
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


def make_image(**kwargs):
    """创建测试 ImageRecord。"""
    defaults = {
        "id": 1,
        "path": "/test/image.jpg",
        "filename": "image.jpg",
    }
    defaults.update(kwargs)
    return ImageRecord(**defaults)


class TestReclassifyWorkerRun:
    """ReclassifyWorker.run() 方法测试。"""

    def test_empty_list_emits_finished(self, qapp):
        """空列表时 run 应发射 finished 信号。"""
        from workers.reclassify_worker import ReclassifyWorker

        mock_classifier = MagicMock()
        mock_db = MagicMock()

        worker = ReclassifyWorker([], mock_classifier, mock_db)
        with patch.object(worker, "emit_finished") as mock_finished, \
             patch.object(worker, "emit_progress") as mock_progress:
            worker.run()
            mock_progress.assert_called()
            mock_finished.assert_called_once()
            result = mock_finished.call_args[0][0]
            assert result["task_type"] == "reclassify"
            assert result["updated"] == 0

    def test_successful_reclassify(self, qapp):
        """成功重新分类时 updated 计数正确。"""
        from workers.reclassify_worker import ReclassifyWorker

        images = [
            make_image(id=1, path="/test/img1.jpg", filename="img1.jpg"),
            make_image(id=2, path="/test/img2.jpg", filename="img2.jpg"),
        ]
        mock_classifier = MagicMock()
        mock_classifier.reclassify_image.return_value = {
            "dominant_color": "#FF0000",
            "histogram_type": "中长调",
        }
        mock_db = MagicMock()
        mock_db.update_image_fields.return_value = True

        worker = ReclassifyWorker(images, mock_classifier, mock_db)
        with patch.object(worker, "emit_finished") as mock_finished:
            worker.run()
            result = mock_finished.call_args[0][0]
            assert result["updated"] == 2
            assert result["failed"] == 0
            assert result["total"] == 2

    def test_reclassify_with_null_result(self, qapp):
        """分析结果为 None 时计入 failed。"""
        from workers.reclassify_worker import ReclassifyWorker

        images = [make_image(id=1, path="/test/img.jpg")]
        mock_classifier = MagicMock()
        mock_classifier.reclassify_image.return_value = {
            "dominant_color": None,
            "histogram_type": None,
        }
        mock_db = MagicMock()

        worker = ReclassifyWorker(images, mock_classifier, mock_db)
        with patch.object(worker, "emit_finished") as mock_finished:
            worker.run()
            result = mock_finished.call_args[0][0]
            assert result["updated"] == 0
            assert result["failed"] == 1

    def test_reclassify_empty_path(self, qapp):
        """路径为空的图片跳过并计入 failed。"""
        from workers.reclassify_worker import ReclassifyWorker

        images = [make_image(id=1, path="")]
        mock_classifier = MagicMock()
        mock_db = MagicMock()

        worker = ReclassifyWorker(images, mock_classifier, mock_db)
        with patch.object(worker, "emit_finished") as mock_finished:
            worker.run()
            result = mock_finished.call_args[0][0]
            assert result["updated"] == 0
            assert result["failed"] == 1
            mock_classifier.reclassify_image.assert_not_called()

    def test_reclassify_none_id(self, qapp):
        """ID 为 None 的图片计入 failed。"""
        from workers.reclassify_worker import ReclassifyWorker

        images = [make_image(id=None, path="/test/img.jpg")]
        mock_classifier = MagicMock()
        mock_db = MagicMock()

        worker = ReclassifyWorker(images, mock_classifier, mock_db)
        with patch.object(worker, "emit_finished") as mock_finished:
            worker.run()
            result = mock_finished.call_args[0][0]
            assert result["updated"] == 0
            assert result["failed"] == 1

    def test_reclassify_db_update_fails(self, qapp):
        """数据库更新失败时计入 failed。"""
        from workers.reclassify_worker import ReclassifyWorker

        images = [make_image(id=1, path="/test/img.jpg")]
        mock_classifier = MagicMock()
        mock_classifier.reclassify_image.return_value = {
            "dominant_color": "#FF0000",
            "histogram_type": "中长调",
        }
        mock_db = MagicMock()
        mock_db.update_image_fields.return_value = False

        worker = ReclassifyWorker(images, mock_classifier, mock_db)
        with patch.object(worker, "emit_finished") as mock_finished:
            worker.run()
            result = mock_finished.call_args[0][0]
            assert result["updated"] == 0
            assert result["failed"] == 1

    def test_reclassify_exception_in_analysis(self, qapp):
        """分析过程抛异常时计入 failed。"""
        from workers.reclassify_worker import ReclassifyWorker

        images = [make_image(id=1, path="/test/img.jpg")]
        mock_classifier = MagicMock()
        mock_classifier.reclassify_image.side_effect = Exception("test error")
        mock_db = MagicMock()

        worker = ReclassifyWorker(images, mock_classifier, mock_db)
        with patch.object(worker, "emit_finished") as mock_finished:
            worker.run()
            result = mock_finished.call_args[0][0]
            assert result["updated"] == 0
            assert result["failed"] == 1

    def test_reclassify_progress_emitted(self, qapp):
        """重新分类过程中应发射 progress 信号。"""
        from workers.reclassify_worker import ReclassifyWorker

        images = [
            make_image(id=1, path="/test/img1.jpg", filename="img1.jpg"),
            make_image(id=2, path="/test/img2.jpg", filename="img2.jpg"),
        ]
        mock_classifier = MagicMock()
        mock_classifier.reclassify_image.return_value = {
            "dominant_color": "#FF0000",
            "histogram_type": "中长调",
        }
        mock_db = MagicMock()
        mock_db.update_image_fields.return_value = True

        worker = ReclassifyWorker(images, mock_classifier, mock_db)
        with patch.object(worker, "emit_progress") as mock_progress, \
             patch.object(worker, "emit_finished"):
            worker.run()
            # Should have at least progress calls for each image + final
            assert mock_progress.call_count >= 3  # 2 images + 1 final

    def test_task_type_is_reclassify(self, qapp):
        """_task_type 应为 'reclassify'。"""
        from workers.reclassify_worker import ReclassifyWorker

        mock_classifier = MagicMock()
        mock_db = MagicMock()
        worker = ReclassifyWorker([], mock_classifier, mock_db)
        assert worker._task_type == "reclassify"

    def test_partial_success(self, qapp):
        """部分成功部分失败时计数正确。"""
        from workers.reclassify_worker import ReclassifyWorker

        images = [
            make_image(id=1, path="/test/img1.jpg", filename="img1.jpg"),
            make_image(id=2, path="", filename="img2.jpg"),  # 空路径，失败
            make_image(id=3, path="/test/img3.jpg", filename="img3.jpg"),
        ]
        mock_classifier = MagicMock()
        mock_classifier.reclassify_image.return_value = {
            "dominant_color": "#FF0000",
            "histogram_type": "中长调",
        }
        mock_db = MagicMock()
        mock_db.update_image_fields.return_value = True

        worker = ReclassifyWorker(images, mock_classifier, mock_db)
        with patch.object(worker, "emit_finished") as mock_finished:
            worker.run()
            result = mock_finished.call_args[0][0]
            assert result["updated"] == 2
            assert result["failed"] == 1
            assert result["total"] == 3
