"""测试 ThumbnailAsyncLoader (workers/thumbnail_async_loader.py)。

测试优先级队列、thumbnail_ready 信号发射、cancel/quit 停止加载。
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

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


class TestThumbnailAsyncLoaderInit:
    """ThumbnailAsyncLoader 初始化测试。"""

    def test_can_be_instantiated(self, qapp):
        """应可正常实例化。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        mock_thumb_gen = MagicMock()
        loader = ThumbnailAsyncLoader(mock_thumb_gen)
        assert loader is not None
        assert loader._thumb_gen is mock_thumb_gen

    def test_has_thumbnail_ready_signal(self, qapp):
        """应有 thumbnail_ready 信号。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        assert hasattr(ThumbnailAsyncLoader, "thumbnail_ready")

    def test_has_batch_finished_signal(self, qapp):
        """应有 batch_finished 信号。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        assert hasattr(ThumbnailAsyncLoader, "batch_finished")

    def test_initial_items_empty(self, qapp):
        """初始状态下 _items 应为空列表。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        loader = ThumbnailAsyncLoader(MagicMock())
        assert loader._items == []

    def test_initial_not_cancelled(self, qapp):
        """初始状态下不应处于取消状态。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        loader = ThumbnailAsyncLoader(MagicMock())
        assert loader._is_cancelled is False


class TestThumbnailAsyncLoaderSubmit:
    """submit 方法测试。"""

    def test_submit_stores_items(self, qapp):
        """submit 应将任务存储到 _items。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        loader = ThumbnailAsyncLoader(MagicMock())
        items = [("hash1", "/path1.jpg"), ("hash2", "/path2.jpg")]
        indices = [0, 1]
        loader.submit(items, indices)

        assert len(loader._items) == 2
        assert loader._items[0] == (0, "hash1", "/path1.jpg")
        assert loader._items[1] == (1, "hash2", "/path2.jpg")

    def test_submit_resets_cancelled_flag(self, qapp):
        """submit 应重置取消标志。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        loader = ThumbnailAsyncLoader(MagicMock())
        loader._is_cancelled = True
        loader.submit([], [])
        assert loader._is_cancelled is False

    def test_submit_overwrites_previous_items(self, qapp):
        """submit 应覆盖之前的任务。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        loader = ThumbnailAsyncLoader(MagicMock())
        loader.submit([("old_hash", "/old.jpg")], [0])
        loader.submit([("new_hash", "/new.jpg")], [5])

        assert len(loader._items) == 1
        assert loader._items[0] == (5, "new_hash", "/new.jpg")


class TestThumbnailAsyncLoaderCancel:
    """cancel 方法测试。"""

    def test_cancel_sets_flag(self, qapp):
        """cancel 应设置取消标志。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        loader = ThumbnailAsyncLoader(MagicMock())
        loader.cancel()
        assert loader._is_cancelled is True


class TestThumbnailAsyncLoaderRun:
    """run 方法测试。"""

    def test_run_emits_thumbnail_ready(self, qapp):
        """run 应为每个成功生成的缩略图发射 thumbnail_ready 信号。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        mock_thumb_gen = MagicMock()
        mock_thumb_gen.get_or_generate.return_value = "/cache/thumb1.jpg"

        loader = ThumbnailAsyncLoader(mock_thumb_gen)
        loader.submit([("hash1", "/path1.jpg")], [0])

        with patch.object(loader, "thumbnail_ready") as mock_ready, \
             patch.object(loader, "batch_finished"):
            loader.run()
            mock_ready.emit.assert_called_once_with(0, "/cache/thumb1.jpg")

    def test_run_emits_batch_finished(self, qapp):
        """run 完成后应发射 batch_finished 信号。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        mock_thumb_gen = MagicMock()
        mock_thumb_gen.get_or_generate.return_value = "/cache/thumb.jpg"

        loader = ThumbnailAsyncLoader(mock_thumb_gen)
        loader.submit([("hash1", "/path1.jpg")], [0])

        with patch.object(loader, "batch_finished") as mock_batch:
            loader.run()
            mock_batch.emit.assert_called_once()

    def test_run_skips_when_cancelled(self, qapp):
        """取消后 run 应跳过所有任务但仍发射 batch_finished。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        mock_thumb_gen = MagicMock()
        loader = ThumbnailAsyncLoader(mock_thumb_gen)
        loader.submit([("hash1", "/path1.jpg"), ("hash2", "/path2.jpg")], [0, 1])
        loader.cancel()

        with patch.object(loader, "thumbnail_ready") as mock_ready, \
             patch.object(loader, "batch_finished") as mock_batch:
            loader.run()
            mock_ready.emit.assert_not_called()
            mock_batch.emit.assert_called_once()

    def test_run_handles_exception(self, qapp):
        """get_or_generate 抛异常时应跳过该图片继续处理。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        mock_thumb_gen = MagicMock()
        mock_thumb_gen.get_or_generate.side_effect = [
            Exception("test error"),
            "/cache/thumb2.jpg",
        ]

        loader = ThumbnailAsyncLoader(mock_thumb_gen)
        loader.submit([("hash1", "/path1.jpg"), ("hash2", "/path2.jpg")], [0, 1])

        with patch.object(loader, "thumbnail_ready") as mock_ready, \
             patch.object(loader, "batch_finished"):
            loader.run()
            # 第一个异常跳过，第二个成功
            mock_ready.emit.assert_called_once_with(1, "/cache/thumb2.jpg")

    def test_run_handles_none_result(self, qapp):
        """get_or_generate 返回 None 时不应发射 thumbnail_ready。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        mock_thumb_gen = MagicMock()
        mock_thumb_gen.get_or_generate.return_value = None

        loader = ThumbnailAsyncLoader(mock_thumb_gen)
        loader.submit([("hash1", "/path1.jpg")], [0])

        with patch.object(loader, "thumbnail_ready") as mock_ready, \
             patch.object(loader, "batch_finished"):
            loader.run()
            mock_ready.emit.assert_not_called()

    def test_run_multiple_items(self, qapp):
        """多个任务应依次处理。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        mock_thumb_gen = MagicMock()
        mock_thumb_gen.get_or_generate.side_effect = [
            "/cache/1.jpg",
            "/cache/2.jpg",
            "/cache/3.jpg",
        ]

        loader = ThumbnailAsyncLoader(mock_thumb_gen)
        items = [("h1", "/p1.jpg"), ("h2", "/p2.jpg"), ("h3", "/p3.jpg")]
        indices = [0, 1, 2]
        loader.submit(items, indices)

        with patch.object(loader, "thumbnail_ready") as mock_ready, \
             patch.object(loader, "batch_finished"):
            loader.run()
            assert mock_ready.emit.call_count == 3

    def test_run_empty_items(self, qapp):
        """空任务列表时仅发射 batch_finished。"""
        from workers.thumbnail_async_loader import ThumbnailAsyncLoader

        loader = ThumbnailAsyncLoader(MagicMock())
        loader.submit([], [])

        with patch.object(loader, "thumbnail_ready") as mock_ready, \
             patch.object(loader, "batch_finished") as mock_batch:
            loader.run()
            mock_ready.emit.assert_not_called()
            mock_batch.emit.assert_called_once()
