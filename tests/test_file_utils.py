"""测试 FileUtils (utils/file_utils.py)。

测试格式检测、文件大小格式化、路径处理。
"""

import os
from pathlib import Path

import pytest

from utils.file_utils import FileUtils


class TestGetExtension:
    """扩展名获取测试。"""

    def test_get_extension_jpg(self):
        assert FileUtils.get_extension("/path/to/file.jpg") == "jpg"

    def test_get_extension_uppercase(self):
        assert FileUtils.get_extension("/path/to/FILE.JPG") == "jpg"

    def test_get_extension_no_extension(self):
        assert FileUtils.get_extension("/path/to/file") == ""

    def test_get_extension_multiple_dots(self):
        assert FileUtils.get_extension("/path/to/file.tar.gz") == "gz"

    def test_get_extension_with_path_object(self):
        assert FileUtils.get_extension(Path("/path/to/file.png")) == "png"


class TestIsSupportedFormat:
    """格式检测测试。"""

    @pytest.mark.parametrize("ext", [
        "jpg", "jpeg", "png", "bmp", "gif", "tiff", "tif", "webp"
    ])
    def test_supported_normal_formats(self, ext):
        assert FileUtils.is_supported_format(f"file.{ext}") is True

    @pytest.mark.parametrize("ext", [
        "cr2", "cr3", "nef", "arw", "dng", "raf", "orf", "rw2"
    ])
    def test_supported_raw_formats(self, ext):
        assert FileUtils.is_supported_format(f"file.{ext}") is True

    @pytest.mark.parametrize("ext", ["heic", "heif"])
    def test_supported_heic_formats(self, ext):
        assert FileUtils.is_supported_format(f"file.{ext}") is True

    def test_unsupported_format(self):
        assert FileUtils.is_supported_format("file.txt") is False
        assert FileUtils.is_supported_format("file.pdf") is False
        assert FileUtils.is_supported_format("file.docx") is False

    def test_no_extension(self):
        assert FileUtils.is_supported_format("file") is False

    def test_uppercase_extension(self):
        assert FileUtils.is_supported_format("file.JPG") is True
        assert FileUtils.is_supported_format("file.CR2") is True


class TestIsRawFile:
    """RAW 格式检测测试。"""

    def test_is_raw_cr2(self):
        assert FileUtils.is_raw_file("photo.cr2") is True

    def test_is_raw_nef(self):
        assert FileUtils.is_raw_file("photo.nef") is True

    def test_is_not_raw_jpg(self):
        assert FileUtils.is_raw_file("photo.jpg") is False

    def test_is_not_raw_png(self):
        assert FileUtils.is_raw_file("photo.png") is False

    def test_is_raw_uppercase(self):
        assert FileUtils.is_raw_file("photo.DNG") is True


class TestIsHeicFile:
    """HEIC 格式检测测试。"""

    def test_is_heic(self):
        assert FileUtils.is_heic_file("photo.heic") is True

    def test_is_heif(self):
        assert FileUtils.is_heic_file("photo.heif") is True

    def test_is_not_heic_jpg(self):
        assert FileUtils.is_heic_file("photo.jpg") is False


class TestFormatFileSize:
    """文件大小格式化测试。"""

    def test_bytes(self):
        assert FileUtils.format_file_size(0) == "0 B"
        assert FileUtils.format_file_size(512) == "512 B"
        assert FileUtils.format_file_size(1023) == "1023 B"

    def test_kilobytes(self):
        assert FileUtils.format_file_size(1024) == "1.0 KB"
        assert FileUtils.format_file_size(1536) == "1.5 KB"
        assert FileUtils.format_file_size(1024 * 1024 - 1) == "1024.0 KB"

    def test_megabytes(self):
        assert FileUtils.format_file_size(1024 * 1024) == "1.0 MB"
        assert FileUtils.format_file_size(5 * 1024 * 1024) == "5.0 MB"
        assert FileUtils.format_file_size(int(1.5 * 1024 * 1024)) == "1.5 MB"

    def test_gigabytes(self):
        assert FileUtils.format_file_size(1024 * 1024 * 1024) == "1.00 GB"
        assert FileUtils.format_file_size(2 * 1024 * 1024 * 1024) == "2.00 GB"

    def test_negative_size(self):
        assert FileUtils.format_file_size(-100) == "0 B"


class TestSafePath:
    """路径规范化测试。"""

    def test_safe_path_normal(self, tmp_path):
        result = FileUtils.safe_path(str(tmp_path / "file.jpg"))
        assert isinstance(result, str)
        assert "file.jpg" in result

    def test_safe_path_with_path_object(self, tmp_path):
        result = FileUtils.safe_path(tmp_path / "test.png")
        assert isinstance(result, str)
        assert "test.png" in result

    def test_safe_path_absolute(self, tmp_path):
        result = FileUtils.safe_path(str(tmp_path))
        assert Path(result).is_absolute()


class TestGetModifiedTime:
    """修改时间获取测试。"""

    def test_get_modified_time(self, tmp_path):
        file_path = tmp_path / "test.txt"
        file_path.write_text("test")

        result = FileUtils.get_modified_time(str(file_path))
        assert result is not None
        assert isinstance(result, str)
        # ISO 8601 格式包含 "T"
        assert "T" in result

    def test_get_modified_time_nonexistent(self):
        result = FileUtils.get_modified_time("/nonexistent/file.txt")
        assert result is None


class TestGetFileSize:
    """文件大小获取测试。"""

    def test_get_file_size(self, tmp_path):
        file_path = tmp_path / "test.bin"
        file_path.write_bytes(b"Hello World!")

        assert FileUtils.get_file_size(str(file_path)) == 12

    def test_get_file_size_empty(self, tmp_path):
        file_path = tmp_path / "empty.bin"
        file_path.write_bytes(b"")

        assert FileUtils.get_file_size(str(file_path)) == 0

    def test_get_file_size_nonexistent(self):
        assert FileUtils.get_file_size("/nonexistent/file.bin") == 0


class TestFileExists:
    """文件存在检测测试。"""

    def test_file_exists_true(self, tmp_path):
        file_path = tmp_path / "exists.txt"
        file_path.write_text("test")
        assert FileUtils.file_exists(str(file_path)) is True

    def test_file_exists_false(self):
        assert FileUtils.file_exists("/nonexistent/file.txt") is False

    def test_file_exists_directory(self, tmp_path):
        """目录也算存在。"""
        assert FileUtils.file_exists(str(tmp_path)) is True
