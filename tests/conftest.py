"""共享测试夹具。

提供临时数据库、临时图片、临时目录等通用 fixture，
确保测试独立运行不污染真实数据。
"""

import sys
from pathlib import Path

import pytest
from PIL import Image

# 将项目根目录添加到 sys.path，使相对导入正常工作
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ── 数据库夹具 ───────────────────────────────────────────

@pytest.fixture
def db_manager(tmp_path):
    """创建临时数据库管理器，每个测试用例独立。"""
    from database.db_manager import DatabaseManager

    db_path = tmp_path / "test.db"
    manager = DatabaseManager(db_path)
    yield manager
    manager.close()


# ── 图片生成夹具 ─────────────────────────────────────────

@pytest.fixture
def sample_jpg(tmp_path):
    """生成一张简单的纯色 JPEG 测试图片。"""
    img = Image.new("RGB", (100, 80), color=(128, 64, 192))
    path = tmp_path / "sample.jpg"
    img.save(str(path), "JPEG")
    img.close()
    return path


@pytest.fixture
def sample_png(tmp_path):
    """生成一张简单的纯色 PNG 测试图片。"""
    img = Image.new("RGB", (100, 80), color=(64, 128, 32))
    path = tmp_path / "sample.png"
    img.save(str(path), "PNG")
    img.close()
    return path


@pytest.fixture
def gradient_jpg(tmp_path):
    """生成一张渐变 JPEG 测试图片（有亮度变化，便于直方图测试）。"""
    img = Image.new("RGB", (200, 200))
    pixels = img.load()
    for x in range(200):
        for y in range(200):
            pixels[x, y] = (x, y, (x + y) // 2)
    path = tmp_path / "gradient.jpg"
    img.save(str(path), "JPEG")
    img.close()
    return path


@pytest.fixture
def dark_jpg(tmp_path):
    """生成一张暗色调 JPEG 图片（均值 < 60）。"""
    img = Image.new("RGB", (100, 100), color=(20, 15, 10))
    path = tmp_path / "dark.jpg"
    img.save(str(path), "JPEG")
    img.close()
    return path


@pytest.fixture
def bright_jpg(tmp_path):
    """生成一张亮色调 JPEG 图片（均值 > 200）。"""
    img = Image.new("RGB", (100, 100), color=(240, 235, 230))
    path = tmp_path / "bright.jpg"
    img.save(str(path), "JPEG")
    img.close()
    return path


@pytest.fixture
def jpg_with_exif(tmp_path):
    """生成一张带 EXIF 信息的 JPEG 图片。"""
    from PIL.ExifTags import Base as ExifBase

    img = Image.new("RGB", (200, 150), color=(100, 100, 100))
    exif_data = img.getexif()
    # 使用 Pillow ExifTags 的 ID 写入 EXIF
    # 0x010F = Make, 0x0110 = Model, 0x9003 = DateTimeOriginal
    exif_data[0x010F] = "TestCamera"
    exif_data[0x0110] = "TestModel X100"
    exif_data[0x9003] = "2024:01:15 14:30:00"
    exif_data[0x829A] = "1/250"  # ExposureTime
    exif_data[0x920A] = "50"     # FocalLength
    exif_data[0x8827] = "400"    # ISOSpeedRatings
    exif_data[0x829D] = "28/10"  # FNumber

    path = tmp_path / "with_exif.jpg"
    img.save(str(path), "JPEG", exif=exif_data)
    img.close()
    return path


# ── 目录结构夹具 ─────────────────────────────────────────

@pytest.fixture
def image_folder(tmp_path):
    """创建一个包含多种格式图片的临时文件夹。"""
    folder = tmp_path / "test_images"
    folder.mkdir()

    # 创建子目录
    subfolder = folder / "subdir"
    subfolder.mkdir()

    # 生成不同格式的图片
    images = []

    # JPG in root
    img = Image.new("RGB", (100, 80), color=(255, 0, 0))
    p = folder / "red.jpg"
    img.save(str(p), "JPEG")
    img.close()
    images.append(p)

    # PNG in root
    img = Image.new("RGB", (100, 80), color=(0, 255, 0))
    p = folder / "green.png"
    img.save(str(p), "PNG")
    img.close()
    images.append(p)

    # JPG in subfolder
    img = Image.new("RGB", (100, 80), color=(0, 0, 255))
    p = subfolder / "blue.jpg"
    img.save(str(p), "JPEG")
    img.close()
    images.append(p)

    # 非图片文件
    (folder / "readme.txt").write_text("not an image")

    return folder
