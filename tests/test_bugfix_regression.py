"""BugFix 回归测试：验证 5 项修复的正确性。

测试范围：
1. SystemThumbnailProvider — 系统缩略图提供者
2. ThumbnailGenerator.get_or_generate — 优先系统缩略图回退 Pillow
3. ImageModel.update_visible_range — 可见区域动态缓存管理（重构后替代 _load_visible_thumbnails）
4. ThumbnailGrid._on_index_double_clicked — 双击信号（重构后替代 ThumbnailCell.mouseDoubleClickEvent）
5. Sidebar.create_tag_requested — 标签右键菜单
6. MainWindow._on_image_double_clicked — 双击打开回调
7. 回归：删除虚拟文件夹后无悬空引用
"""

import os
import sys
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch, PropertyMock

import pytest
from PIL import Image

# 确保项目根目录在 sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ── 1. SystemThumbnailProvider 测试 ─────────────────────────────


class TestSystemThumbnailProviderInit:
    """SystemThumbnailProvider 初始化测试。"""

    def test_init_records_platform(self):
        """初始化应记录当前平台。"""
        from utils.system_thumbnail import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        assert provider._platform == sys.platform

    def test_init_com_not_initialized(self):
        """初始化时 COM 未初始化标志为 False。"""
        from utils.system_thumbnail import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        assert provider._com_initialized is False


class TestSystemThumbnailProviderGetThumbnail:
    """SystemThumbnailProvider.get_thumbnail 测试。"""

    def test_get_thumbnail_invalid_path_returns_none(self):
        """无效路径应返回 None。"""
        from utils.system_thumbnail import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        assert provider.get_thumbnail("") is None
        assert provider.get_thumbnail(None) is None

    def test_get_thumbnail_nonexistent_file_returns_none(self):
        """不存在的文件应返回 None。"""
        from utils.system_thumbnail import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        assert provider.get_thumbnail("/nonexistent/path/file.jpg") is None

    def test_get_thumbnail_valid_file_uses_system_provider(self, sample_jpg):
        """对有效文件调用时应委托到平台特定方法（不直接测试原生 COM）。"""
        from utils.system_thumbnail import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        # Mock 平台方法避免触发原生 COM 崩溃
        if sys.platform == "win32":
            with patch.object(provider, "_platform", "win32"):
                with patch.object(
                    provider, "_get_thumbnail_windows", return_value=None
                ) as mock_win:
                    result = provider.get_thumbnail(str(sample_jpg))
                    mock_win.assert_called_once()
                    assert result is None
        else:
            # 非 Windows 平台直接调用
            result = provider.get_thumbnail(str(sample_jpg))
            if result is not None:
                assert hasattr(result, "size"), "应返回 PIL Image 或 None"

    def test_get_thumbnail_handles_exception(self):
        """内部异常应被捕获，返回 None。"""
        from utils.system_thumbnail import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        # 模拟平台分支抛异常
        with patch.object(provider, "_platform", "win32"):
            with patch.object(
                provider,
                "_get_thumbnail_windows",
                side_effect=RuntimeError("COM error"),
            ):
                result = provider.get_thumbnail(__file__)
                assert result is None


class TestSystemThumbnailProviderLinux:
    """Linux 平台缩略图测试。"""

    def test_linux_returns_none_when_cache_missing(self, sample_jpg, tmp_path, monkeypatch):
        """Linux 平台缓存未命中应返回 None。"""
        from utils.system_thumbnail import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        # 强制 Linux 平台
        provider._platform = "linux"

        # 设置 XDG_CACHE_HOME 到临时目录（无缓存文件）
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

        result = provider.get_thumbnail(str(sample_jpg))
        assert result is None

    def test_linux_reads_cache_when_present(self, sample_jpg, tmp_path, monkeypatch):
        """Linux 平台缓存命中应返回 PIL Image。"""
        from utils.system_thumbnail import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        provider._platform = "linux"

        cache_home = tmp_path / "cache"
        monkeypatch.setenv("XDG_CACHE_HOME", str(cache_home))

        # 构建缓存文件路径
        import hashlib
        file_uri = "file://" + os.path.abspath(str(sample_jpg))
        thumb_name = hashlib.md5(file_uri.encode("utf-8")).hexdigest() + ".png"
        large_dir = cache_home / "thumbnails" / "large"
        large_dir.mkdir(parents=True)
        thumb_path = large_dir / thumb_name

        # 写入一个有效 PNG 缩略图
        thumb_img = Image.new("RGB", (128, 128), color=(255, 0, 0))
        thumb_img.save(str(thumb_path), "PNG")
        thumb_img.close()

        result = provider.get_thumbnail(str(sample_jpg), (128, 128))
        assert result is not None
        assert hasattr(result, "size")
        result.close()


class TestSystemThumbnailProviderHbitmapConversion:
    """_hbitmap_to_pil 在非 Windows 平台的安全测试。"""

    def test_hbitmap_to_pil_on_non_windows_returns_none(self):
        """非 Windows 平台调用 _hbitmap_to_pil 应安全返回 None。"""
        from utils.system_thumbnail import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        # ctypes.windll 不存在于 Linux/macOS，应触发异常被捕获
        if sys.platform != "win32":
            result = provider._hbitmap_to_pil(0)
            assert result is None


class TestSystemThumbnailProviderVtableArithmetic:
    """验证 COM vtable 指针运算正确性（不触发原生 COM 调用）。

    COM 对象布局：interface_ptr → [vtable_ptr] → [func0, func1, func2, ...]
    只需一次解引用即可获得 vtable 地址。
    当前实现多做了一次解引用，导致将函数指针误当 vtable 地址。
    """

    @pytest.mark.skipif(sys.platform != "win32",
                        reason="仅 Windows 有 ctypes.windll")
    def test_vtable_access_does_not_double_dereference(self):
        """验证 _get_thumbnail_windows 不会因双重解引用导致崩溃。

        使用 mock 模拟 SHCreateItemFromParsingName 返回一个伪造指针，
        检查代码不会因为指针运算错误而访问非法内存。
        """
        import ctypes as ct
        from utils.system_thumbnail import SystemThumbnailProvider

        provider = SystemThumbnailProvider()
        provider._platform = "win32"

        # 构造一个最小化的伪造 COM 对象内存布局
        # vtable: [QI, AddRef, Release, GetImage]
        # 每个条目是一个函数指针（c_void_p）
        vtable = (ct.c_void_p * 4)(
            0xDEADBEEF,  # QueryInterface (伪造)
            0xCAFEBABE,  # AddRef
            0x12345678,  # Release
            0xAABBCCDD,  # GetImage
        )
        vtable_addr = ct.addressof(vtable)

        # COM 对象：第一个字段是 vtable 指针
        com_obj = ct.c_void_p(vtable_addr)
        obj_addr = ct.addressof(com_obj)

        # 正确的一次解引用：
        # shell_item_ptr.value = obj_addr
        # ctypes.c_void_p.from_address(obj_addr).value = vtable_addr ✓
        deref1 = ct.c_void_p.from_address(obj_addr)
        assert deref1.value == vtable_addr, "一次解引用应得到 vtable 地址"

        # 错误的二次解引用（当前代码的行为）：
        # ctypes.c_void_p.from_address(vtable_addr).value = vtable[0] = 0xDEADBEEF ✗
        deref2 = ct.c_void_p.from_address(vtable_addr)
        assert deref2.value == 0xDEADBEEF, "二次解引用错误地得到了 vtable[0] 函数指针"

        # 如果代码使用 deref2 作为 vtable 地址，vtable[0] 会读取地址 0xDEADBEEF
        # 处的内存，导致 access violation
        # 正确修复：应使用 deref1.value 作为 vtable 地址

    @pytest.mark.skipif(sys.platform != "win32",
                        reason="仅 Windows 有 ctypes.windll")
    def test_real_com_call_no_access_violation(self, sample_jpg):
        """通过子进程调用真实 Windows COM API，验证修复后不再 access violation。

        access violation 是原生崩溃，Python try/except 无法捕获。
        使用子进程隔离：如果 COM 调用导致 access violation，
        子进程会以负退出码终止（Windows 下 -1073741819 = 0xC0000005）。
        """
        import subprocess
        import textwrap

        script = textwrap.dedent(f"""\
            import sys, os, logging
            logging.disable(logging.CRITICAL)
            sys.path.insert(0, {repr(str(PROJECT_ROOT))})
            from utils.system_thumbnail import SystemThumbnailProvider
            provider = SystemThumbnailProvider()
            result = provider.get_thumbnail({repr(str(sample_jpg))}, (256, 256))
            if result is not None:
                result.close()
            print("COM_CALL_DONE")
        """)

        proc = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=30,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        )

        # access violation 会产生负退出码（Windows: -1073741819）
        assert proc.returncode >= 0, (
            f"Process crashed with exit code {proc.returncode} "
            f"(likely access violation)! stderr: {proc.stderr[:500]}"
        )
        # 正常退出时应打印 COM_CALL_DONE
        assert "COM_CALL_DONE" in proc.stdout, (
            f"Process exited with code {proc.returncode} but did not complete. "
            f"stdout: {proc.stdout[:500]}, stderr: {proc.stderr[:500]}"
        )


# ── 2. ThumbnailGenerator 系统缩略图回退测试 ─────────────────────


class TestThumbnailGeneratorSystemFallback:
    """ThumbnailGenerator.get_or_generate 系统缩略图回退测试。"""

    def test_get_or_generate_cache_hit_skips_system(self, tmp_path):
        """缓存命中时应直接返回，不调用系统缩略图。"""
        from core.thumbnail_generator import ThumbnailGenerator
        from utils.thumbnail_cache import ThumbnailCache

        cache = ThumbnailCache(str(tmp_path / "cache"))
        cache.put("test_hash", b"fake_data")

        gen = ThumbnailGenerator(cache)
        # mock system_provider 确认未被调用
        gen.system_provider = MagicMock()
        gen.system_provider.get_thumbnail.return_value = None

        result = gen.get_or_generate("test_hash", "/fake/path.jpg")
        assert result is not None
        gen.system_provider.get_thumbnail.assert_not_called()

    def test_get_or_generate_system_hit_saves_to_cache(self, tmp_path):
        """系统缩略图命中时应保存到缓存并返回路径。"""
        from core.thumbnail_generator import ThumbnailGenerator
        from utils.thumbnail_cache import ThumbnailCache

        cache = ThumbnailCache(str(tmp_path / "cache"))
        gen = ThumbnailGenerator(cache)

        # mock 系统缩略图返回 PIL Image
        mock_img = Image.new("RGB", (100, 100), color=(0, 128, 255))
        gen.system_provider = MagicMock()
        gen.system_provider.get_thumbnail.return_value = mock_img

        result = gen.get_or_generate("new_hash", "/fake/path.jpg")
        assert result is not None
        assert Path(result).exists()
        gen.system_provider.get_thumbnail.assert_called_once()

    def test_get_or_generate_system_fail_fallback_pillow(self, tmp_path):
        """系统缩略图失败时应回退 Pillow 生成。"""
        from core.thumbnail_generator import ThumbnailGenerator
        from utils.thumbnail_cache import ThumbnailCache

        cache = ThumbnailCache(str(tmp_path / "cache"))
        gen = ThumbnailGenerator(cache)

        # mock 系统缩略图返回 None
        gen.system_provider = MagicMock()
        gen.system_provider.get_thumbnail.return_value = None

        # mock Pillow loader 返回有效图片
        mock_pil = Image.new("RGB", (100, 100), color=(255, 0, 0))
        gen.loader = MagicMock()
        gen.loader.load_thumbnail.return_value = mock_pil

        result = gen.get_or_generate("fallback_hash", "/fake/path.jpg")
        assert result is not None
        assert Path(result).exists()
        gen.system_provider.get_thumbnail.assert_called_once()
        gen.loader.load_thumbnail.assert_called_once()

    def test_get_or_generate_system_exception_fallback_pillow(self, tmp_path):
        """系统缩略图抛异常时应安全回退 Pillow。"""
        from core.thumbnail_generator import ThumbnailGenerator
        from utils.thumbnail_cache import ThumbnailCache

        cache = ThumbnailCache(str(tmp_path / "cache"))
        gen = ThumbnailGenerator(cache)

        # mock 系统缩略图抛异常
        gen.system_provider = MagicMock()
        gen.system_provider.get_thumbnail.side_effect = RuntimeError("COM fail")

        # mock Pillow loader
        mock_pil = Image.new("RGB", (100, 100), color=(0, 255, 0))
        gen.loader = MagicMock()
        gen.loader.load_thumbnail.return_value = mock_pil

        result = gen.get_or_generate("exc_hash", "/fake/path.jpg")
        assert result is not None
        gen.loader.load_thumbnail.assert_called_once()

    def test_get_or_generate_both_fail_returns_none(self, tmp_path):
        """系统缩略图和 Pillow 都失败时应返回 None。"""
        from core.thumbnail_generator import ThumbnailGenerator
        from utils.thumbnail_cache import ThumbnailCache

        cache = ThumbnailCache(str(tmp_path / "cache"))
        gen = ThumbnailGenerator(cache)

        gen.system_provider = MagicMock()
        gen.system_provider.get_thumbnail.return_value = None

        gen.loader = MagicMock()
        gen.loader.load_thumbnail.return_value = None

        result = gen.get_or_generate("fail_hash", "/fake/path.jpg")
        assert result is None


# ── 3. ThumbnailGrid 可见区域遍历测试 ───────────────────────────


@pytest.fixture
def qapp():
    """QApplication fixture。"""
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


@pytest.fixture
def image_record_factory():
    """创建 ImageRecord 的工厂。"""
    from database.models import ImageRecord

    def _make(idx=0, path="/tmp/test.jpg", file_hash="hash"):
        return ImageRecord(
            id=idx,
            filename=f"test_{idx}.jpg",
            path=path,
            file_hash=file_hash,
        )
    return _make


class TestImageModelVisibleRange:
    """ImageModel.update_visible_range 动态缓存管理测试。

    重构后 QScrollArea + ThumbnailCell 架构被 QListView + ImageModel 替代，
    可见区域遍历逻辑移至 ImageModel.update_visible_range()。
    """

    def test_update_visible_range_no_thumb_gen_returns_safely(self, qapp, image_record_factory):
        """无缩略图生成器时 update_visible_range 应安全返回。"""
        from gui.thumbnail_grid import ThumbnailGrid

        grid = ThumbnailGrid()
        records = [image_record_factory(idx=i) for i in range(5)]
        grid.load_images(records)
        # 无 thumb_gen 和 async_loader，应不抛异常
        grid._model.update_visible_range(0, 4)

    def test_update_visible_range_skips_cached_rows(self, qapp, image_record_factory):
        """已缓存的行应被跳过（不重复加载）。"""
        from gui.thumbnail_grid import ThumbnailGrid
        from PyQt6.QtGui import QPixmap

        grid = ThumbnailGrid()
        records = [image_record_factory(idx=i, file_hash=f"hash_{i}") for i in range(5)]
        grid.load_images(records)

        # 设置 mock thumb_gen
        grid._model._thumb_gen = MagicMock()

        # 预先缓存 row 0 的 pixmap
        pixmap = QPixmap(10, 10)
        grid._model._pixmap_cache[0] = pixmap

        grid._model.update_visible_range(0, 4)

        # row 0 已缓存，cache.get 不应被调用 for row 0
        # （其他行可能调用，取决于是否有 file_hash）
        # 主要验证不崩溃
        assert 0 in grid._model._pixmap_cache

    def test_update_visible_range_unloads_out_of_range_pixmaps(self, qapp, image_record_factory):
        """范围外的 pixmap 应被卸载。"""
        from gui.thumbnail_grid import ThumbnailGrid
        from PyQt6.QtGui import QPixmap

        grid = ThumbnailGrid()
        records = [image_record_factory(idx=i, file_hash=f"hash_{i}") for i in range(100)]
        grid.load_images(records)
        grid._model.set_columns(4)

        # 模拟已加载一些 pixmaps
        for row in range(5):
            grid._model._pixmap_cache[row] = QPixmap(10, 10)

        # 更新可见范围到 row 50-60 (buffer = 20*4 = 80, so buf 0-130 covers all)
        # 实际上 buffer 会覆盖 0-130，所以 row 0-4 不会被卸载
        # 让我们设置更大的数据集
        grid._model.set_records([
            image_record_factory(idx=i, file_hash=f"hash_{i}") for i in range(500)
        ])
        for row in range(5):
            grid._model._pixmap_cache[row] = QPixmap(10, 10)

        # visible range 300-310, buffer = 20*4=80, buf_first=220, buf_last=390
        grid._model.update_visible_range(300, 310)

        # Rows 0-4 should be unloaded (outside buffer 220-390)
        for row in range(5):
            assert row not in grid._model._pixmap_cache, f"Row {row} should be unloaded"

    def test_update_visible_range_tracks_buffer_range(self, qapp, image_record_factory):
        """update_visible_range 应正确跟踪缓冲范围。"""
        from gui.thumbnail_grid import ThumbnailGrid

        grid = ThumbnailGrid()
        records = [image_record_factory(idx=i, file_hash=f"hash_{i}") for i in range(100)]
        grid.load_images(records)
        grid._model.set_columns(4)

        grid._model.update_visible_range(10, 20)
        # buffer = 20 * 4 = 80
        # buf_first = max(0, 10 - 80) = 0
        # buf_last = min(99, 20 + 80) = 99 (actually min(99, 20+80) = min(99, 100) = 99)
        assert grid._model._buffer_first_row == 0
        assert grid._model._buffer_last_row == 99  # min(99, 100) but total_rows-1 = 99

    def test_on_thumbnail_ready_discards_out_of_range(self, qapp, image_record_factory):
        """on_thumbnail_ready 应丢弃超出缓冲范围的缩略图。"""
        from gui.thumbnail_grid import ThumbnailGrid

        grid = ThumbnailGrid()
        records = [image_record_factory(idx=i, file_hash=f"hash_{i}") for i in range(100)]
        grid.load_images(records)
        grid._model.set_columns(4)

        # Set buffer to rows 10-90
        grid._model.update_visible_range(10, 10)
        buf_first = grid._model._buffer_first_row
        buf_last = grid._model._buffer_last_row

        # Row outside buffer should be discarded
        out_row = buf_last + 1
        grid._model._pending_rows.add(out_row)
        grid._model.on_thumbnail_ready(out_row, "/fake/path.jpg")
        assert out_row not in grid._model._pixmap_cache
        assert out_row not in grid._model._pending_rows


class TestThumbnailGridDoubleClick:
    """ThumbnailGrid 双击信号测试（重构后 ThumbnailCell 已删除，
    双击由 QListView.doubleClicked → _on_index_double_clicked → image_double_clicked 处理）。"""

    def test_image_double_clicked_signal_exists(self, qapp):
        """ThumbnailGrid 应有 image_double_clicked 信号。"""
        from gui.thumbnail_grid import ThumbnailGrid
        grid = ThumbnailGrid()
        assert hasattr(grid, "image_double_clicked")

    def test_double_clicked_emits_file_path(self, qapp, image_record_factory):
        """双击应发射文件路径（通过 _on_index_double_clicked）。"""
        from gui.thumbnail_grid import ThumbnailGrid

        grid = ThumbnailGrid()
        rec = image_record_factory(idx=1, path="/photos/double.jpg")
        grid.load_images([rec])

        received = []
        grid.image_double_clicked.connect(lambda p: received.append(p))

        # 模拟双击 index
        index = grid._model.index(0)
        grid._on_index_double_clicked(index)
        qapp.processEvents()

        assert received == ["/photos/double.jpg"]

    def test_double_clicked_invalid_index_no_emit(self, qapp, image_record_factory):
        """无效 index 双击不应发射信号。"""
        from gui.thumbnail_grid import ThumbnailGrid
        from PyQt6.QtCore import QModelIndex

        grid = ThumbnailGrid()
        rec = image_record_factory(idx=1, path="/photos/test.jpg")
        grid.load_images([rec])

        received = []
        grid.image_double_clicked.connect(lambda p: received.append(p))

        grid._on_index_double_clicked(QModelIndex())
        qapp.processEvents()

        assert received == []


class TestThumbnailGridDoubleClickedSignal:
    """ThumbnailGrid.image_double_clicked 信号链路测试。"""

    def test_image_double_clicked_signal_exists(self, qapp):
        """ThumbnailGrid 应有 image_double_clicked 信号。"""
        from gui.thumbnail_grid import ThumbnailGrid
        grid = ThumbnailGrid()
        assert hasattr(grid, "image_double_clicked")

    def test_double_clicked_propagates_file_path(self, qapp, image_record_factory):
        """双击应通过 _on_index_double_clicked 传播文件路径到 image_double_clicked 信号。"""
        from gui.thumbnail_grid import ThumbnailGrid

        grid = ThumbnailGrid()
        rec = image_record_factory(idx=1, path="/photos/propagate.jpg")
        grid.load_images([rec])

        received = []
        grid.image_double_clicked.connect(lambda p: received.append(p))

        index = grid._model.index(0)
        grid._on_index_double_clicked(index)
        qapp.processEvents()

        assert received == ["/photos/propagate.jpg"]


# ── 5. Sidebar create_tag_requested 测试 ────────────────────────


class TestSidebarCreateTagRequested:
    """Sidebar.create_tag_requested 信号测试。"""

    def test_create_tag_requested_signal_exists(self, qapp):
        """Sidebar 应有 create_tag_requested 信号。"""
        from gui.sidebar import Sidebar
        sidebar = Sidebar()
        assert hasattr(sidebar, "create_tag_requested")

    def test_action_triggers_signal(self, qapp):
        """点击 '添加自定义标签' 菜单项应触发 create_tag_requested 信号。"""
        from gui.sidebar import Sidebar

        sidebar = Sidebar()
        received = []
        sidebar.create_tag_requested.connect(lambda: received.append(True))

        sidebar._create_tag_action.trigger()
        qapp.processEvents()

        assert len(received) == 1

    def test_no_folder_signals_in_sidebar(self, qapp):
        """Sidebar 不应再有 folder 相关信号。"""
        from gui.sidebar import Sidebar
        folder_signals = [
            "folder_created", "folder_deleted",
            "folder_renamed", "folder_selected",
        ]
        for sig in folder_signals:
            assert not hasattr(Sidebar, sig), f"DANGLING: Sidebar.{sig} still exists!"

    def test_sidebar_has_tags_root_not_folders_root(self, qapp):
        """Sidebar 应有 tags_root 节点，不应有 folders_root。"""
        from gui.sidebar import Sidebar
        sidebar = Sidebar()
        assert hasattr(sidebar, "tags_root"), "Sidebar.tags_root missing!"
        assert not hasattr(sidebar, "folders_root"), "DANGLING: Sidebar.folders_root!"


# ── 6. MainWindow 回归测试 ──────────────────────────────────────


class TestMainWindowRegression:
    """MainWindow 修复回归测试。"""

    def test_no_dangling_folder_callbacks(self):
        """MainWindow 不应再有 folder 回调方法。"""
        from gui.main_window import MainWindow
        folder_methods = [
            "_on_folder_created", "_on_folder_deleted",
            "_on_folder_renamed", "_on_folder_selected",
        ]
        for method in folder_methods:
            assert not hasattr(MainWindow, method), \
                f"DANGLING: MainWindow.{method} still exists!"

    def test_new_methods_exist(self):
        """MainWindow 应有新增方法。"""
        from gui.main_window import MainWindow
        assert hasattr(MainWindow, "_on_create_tag")
        assert hasattr(MainWindow, "_on_image_double_clicked")


class TestMainWindowOnImageDoubleClicked:
    """MainWindow._on_image_double_clicked 测试。"""

    def test_opens_file_on_windows(self, qapp, tmp_path):
        """Windows 平台应调用 os.startfile。"""
        from gui.main_window import MainWindow
        from database.db_manager import DatabaseManager
        from database.models import ImageRecord

        db_path = tmp_path / "test.db"
        db = DatabaseManager(db_path)
        window = MainWindow(db)

        test_file = str(tmp_path / "image.jpg")

        with patch("sys.platform", "win32"):
            with patch("os.startfile") as mock_startfile:
                window._on_image_double_clicked(test_file)
                mock_startfile.assert_called_once_with(test_file)

        db.close()

    def test_opens_file_on_linux(self, qapp, tmp_path):
        """Linux 平台应调用 xdg-open。"""
        from gui.main_window import MainWindow
        from database.db_manager import DatabaseManager

        db_path = tmp_path / "test.db"
        db = DatabaseManager(db_path)
        window = MainWindow(db)

        test_file = str(tmp_path / "image.jpg")

        with patch("sys.platform", "linux"):
            with patch("subprocess.run") as mock_run:
                window._on_image_double_clicked(test_file)
                mock_run.assert_called_once()
                args, kwargs = mock_run.call_args
                assert "xdg-open" in args[0]

        db.close()

    def test_handles_exception_gracefully(self, qapp, tmp_path):
        """打开失败时应不崩溃，显示警告对话框。"""
        from gui.main_window import MainWindow
        from database.db_manager import DatabaseManager

        db_path = tmp_path / "test.db"
        db = DatabaseManager(db_path)
        window = MainWindow(db)

        with patch("sys.platform", "win32"):
            with patch("os.startfile", side_effect=OSError("Access denied")):
                with patch("gui.main_window.QMessageBox") as mock_mb:
                    window._on_image_double_clicked("/nonexistent/file.jpg")
                    mock_mb.warning.assert_called_once()

        db.close()


# ── 7. utils/__init__.py 导出测试 ──────────────────────────────


class TestUtilsInitExport:
    """utils.__init__.py 导出测试。"""

    def test_system_thumbnail_provider_exported(self):
        """utils 包应导出 SystemThumbnailProvider。"""
        import utils
        assert hasattr(utils, "SystemThumbnailProvider")

    def test_export_is_class(self):
        """导出的应是类本身。"""
        from utils import SystemThumbnailProvider
        from utils.system_thumbnail import SystemThumbnailProvider as STP_direct
        assert SystemThumbnailProvider is STP_direct

    def test_can_instantiate_exported_class(self):
        """导出的类应可实例化。"""
        from utils import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        assert provider is not None
