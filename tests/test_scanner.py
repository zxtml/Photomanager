"""测试 FolderScanner (core/scanner.py)。

测试递归扫描正确性、增量扫描过滤逻辑、格式过滤。
"""

from pathlib import Path

import pytest

from core.scanner import FolderScanner
from database.db_manager import DatabaseManager
from database.models import ImageRecord


class TestFolderScanner:
    """FolderScanner 测试。"""

    def test_scan_folder_full_scan(self, db_manager, image_folder):
        """测试全量扫描返回所有支持格式的图片。"""
        scanner = FolderScanner(db_manager)
        result, files = scanner.scan_folder(image_folder, incremental=False)

        assert result.total_files == 3  # red.jpg, green.png, blue.jpg
        assert result.new_files == 3
        assert len(files) == 3

    def test_scan_folder_recursive(self, db_manager, image_folder):
        """测试递归扫描子目录。"""
        scanner = FolderScanner(db_manager)
        result, files = scanner.scan_folder(image_folder, incremental=False)

        # 应找到子目录中的 blue.jpg
        paths = [f[0] for f in files]
        sub_paths = [p for p in paths if "subdir" in p]
        assert len(sub_paths) == 1
        assert sub_paths[0].endswith("blue.jpg")

    def test_scan_folder_format_filter(self, db_manager, image_folder):
        """测试格式过滤（非图片文件被忽略）。"""
        scanner = FolderScanner(db_manager)
        result, files = scanner.scan_folder(image_folder, incremental=False)

        # readme.txt 不应出现在结果中
        paths = [f[0] for f in files]
        assert not any("readme.txt" in p for p in paths)

    def test_scan_folder_nonexistent_path(self, db_manager):
        """测试扫描不存在的路径返回错误。"""
        scanner = FolderScanner(db_manager)
        result, files = scanner.scan_folder("/nonexistent/path", incremental=False)

        assert result.total_files == 0
        assert len(files) == 0
        assert len(result.errors) > 0
        assert "路径无效" in result.errors[0]

    def test_scan_folder_not_a_directory(self, db_manager, sample_jpg):
        """测试扫描文件而非目录返回错误。"""
        scanner = FolderScanner(db_manager)
        result, files = scanner.scan_folder(str(sample_jpg), incremental=False)

        assert result.total_files == 0
        assert len(result.errors) > 0

    def test_scan_folder_empty_directory(self, db_manager, tmp_path):
        """测试扫描空目录。"""
        empty_dir = tmp_path / "empty"
        empty_dir.mkdir()

        scanner = FolderScanner(db_manager)
        result, files = scanner.scan_folder(empty_dir, incremental=False)

        assert result.total_files == 0
        assert len(files) == 0

    def test_incremental_scan_all_new(self, db_manager, image_folder):
        """测试增量扫描（数据库为空，全部为新文件）。"""
        scanner = FolderScanner(db_manager)
        result, files = scanner.scan_folder(image_folder, incremental=True)

        assert result.total_files == 3
        assert result.new_files == 3
        assert result.skipped_files == 0
        assert len(files) == 3

    def test_incremental_scan_skip_unchanged(self, db_manager, image_folder):
        """测试增量扫描跳过未变更文件。"""
        scanner = FolderScanner(db_manager)

        # 第一次扫描
        result1, files1 = scanner.scan_folder(image_folder, incremental=True)
        assert result1.new_files == 3

        # 将文件插入数据库（模拟已索引）
        from utils.file_utils import FileUtils
        for file_path, file_size, modified_time in files1:
            record = ImageRecord(
                path=file_path,
                filename=Path(file_path).name,
                file_size=file_size,
                modified_time=modified_time,
                file_hash=f"hash_{Path(file_path).stem}",
            )
            db_manager.insert_image(record)

        # 第二次增量扫描 - 应全部跳过
        result2, files2 = scanner.scan_folder(image_folder, incremental=True)

        assert result2.total_files == 3
        assert result2.skipped_files == 3
        assert result2.new_files == 0
        assert len(files2) == 0

    def test_incremental_scan_detect_changed_size(self, db_manager, image_folder):
        """测试增量扫描检测文件大小变更。"""
        scanner = FolderScanner(db_manager)

        # 第一次扫描
        result1, files1 = scanner.scan_folder(image_folder, incremental=True)

        # 插入数据库但使用错误的大小（模拟文件已变更）
        for file_path, file_size, modified_time in files1:
            record = ImageRecord(
                path=file_path,
                filename=Path(file_path).name,
                file_size=file_size + 9999,  # 不同的大小
                modified_time=modified_time,
                file_hash=f"hash_{Path(file_path).stem}",
            )
            db_manager.insert_image(record)

        # 第二次增量扫描 - 应检测到变更
        result2, files2 = scanner.scan_folder(image_folder, incremental=True)

        assert result2.total_files == 3
        assert result2.skipped_files == 0
        assert result2.new_files == 3
        assert len(files2) == 3

    def test_scan_returns_file_info_tuple(self, db_manager, image_folder):
        """测试扫描返回的文件信息元组格式正确。"""
        scanner = FolderScanner(db_manager)
        result, files = scanner.scan_folder(image_folder, incremental=False)

        for file_path, file_size, modified_time in files:
            assert isinstance(file_path, str)
            assert isinstance(file_size, int)
            assert isinstance(modified_time, str)
            assert file_size > 0
            assert len(modified_time) > 0

    def test_scan_file_count_matches(self, db_manager, tmp_path):
        """测试扫描文件数与实际文件数一致。"""
        # 创建指定数量的图片
        for i in range(5):
            from PIL import Image
            img = Image.new("RGB", (50, 50), color=(i * 50, 0, 0))
            img.save(str(tmp_path / f"img{i}.jpg"), "JPEG")
            img.close()

        scanner = FolderScanner(db_manager)
        result, files = scanner.scan_folder(tmp_path, incremental=False)

        assert result.total_files == 5
        assert len(files) == 5
