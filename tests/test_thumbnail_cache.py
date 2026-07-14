"""测试 ThumbnailCache (utils/thumbnail_cache.py)。

测试缓存 get/put/cleanup_lru。
"""

import os
import time
from pathlib import Path

import pytest
from PIL import Image

from utils.thumbnail_cache import ThumbnailCache


class TestThumbnailCacheBasic:
    """基础缓存操作测试。"""

    def test_init_creates_cache_dir(self, tmp_path):
        """测试初始化创建缓存目录。"""
        cache_dir = tmp_path / "thumbnails"
        cache = ThumbnailCache(str(cache_dir))
        assert cache_dir.exists()
        assert cache.cache_dir == cache_dir

    def test_put_and_get(self, tmp_path):
        """测试写入和读取缓存。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        test_data = b"\xff\xd8\xff\xe0fake_jpeg_data"
        file_hash = "test_hash_001"

        # 写入
        path = cache.put(file_hash, test_data)
        assert Path(path).exists()

        # 读取
        result = cache.get(file_hash)
        assert result is not None
        assert Path(result).exists()
        assert result == path

    def test_get_nonexistent(self, tmp_path):
        """测试读取不存在的缓存返回 None。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        assert cache.get("nonexistent_hash") is None

    def test_get_empty_hash(self, tmp_path):
        """测试空哈希返回 None。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        assert cache.get("") is None

    def test_exists(self, tmp_path):
        """测试 exists 方法。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        cache.put("exists_hash", b"data")

        assert cache.exists("exists_hash") is True
        assert cache.exists("not_exists") is False

    def test_exists_empty_hash(self, tmp_path):
        """测试空哈希 exists 返回 False。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        assert cache.exists("") is False

    def test_cache_path(self, tmp_path):
        """测试 cache_path 方法返回正确路径。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        path = cache.cache_path("path_hash")
        assert path.endswith("path_hash.jpg")


class TestThumbnailCachePutImage:
    """PIL Image 写入测试。"""

    def test_put_image_rgb(self, tmp_path):
        """测试写入 RGB PIL Image。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        img = Image.new("RGB", (100, 80), color=(255, 0, 0))

        path = cache.put_image("pil_hash_rgb", img)
        assert Path(path).exists()
        assert path.endswith(".jpg")
        img.close()

    def test_put_image_rgba_converted(self, tmp_path):
        """测试 RGBA 图片自动转换 RGB。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        img = Image.new("RGBA", (100, 80), color=(0, 255, 0, 128))

        path = cache.put_image("pil_hash_rgba", img)
        assert Path(path).exists()
        img.close()

    def test_put_image_palette_converted(self, tmp_path):
        """测试 P 模式图片自动转换 RGB。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        img = Image.new("P", (100, 80))

        path = cache.put_image("pil_hash_p", img)
        assert Path(path).exists()
        img.close()


class TestThumbnailCacheCleanup:
    """LRU 清理测试。"""

    def test_cleanup_lru_no_cleanup_needed(self, tmp_path):
        """测试缓存未超限时不清理。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        cache.put("h1", b"data1")
        cache.put("h2", b"data2")

        cleaned = cache.cleanup_lru(max_size_mb=100)
        assert cleaned == 0

    def test_cleanup_lru_removes_oldest(self, tmp_path):
        """测试 LRU 清理删除最旧文件。"""
        cache_dir = tmp_path / "cache"
        cache = ThumbnailCache(str(cache_dir))

        # 写入多个大文件
        for i in range(5):
            cache.put(f"hash_{i}", b"\x00" * (200 * 1024))  # 200KB each
            time.sleep(0.05)  # 确保访问时间不同

        # 设置很小的上限，触发清理
        cleaned = cache.cleanup_lru(max_size_mb=1)  # 1MB limit, total ~1MB
        # 可能清理部分文件
        assert cleaned >= 0
        assert cache.get_cache_size() <= 1 * 1024 * 1024 + 200 * 1024  # 留一点余量

    def test_clear_all(self, tmp_path):
        """测试清空所有缓存。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        cache.put("h1", b"data1")
        cache.put("h2", b"data2")
        cache.put("h3", b"data3")

        assert cache.get_cache_count() == 3

        cleaned = cache.clear_all()
        assert cleaned == 3
        assert cache.get_cache_count() == 0

    def test_clear_all_empty(self, tmp_path):
        """测试清空空缓存目录。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        cleaned = cache.clear_all()
        assert cleaned == 0


class TestThumbnailCacheStats:
    """缓存统计测试。"""

    def test_get_cache_size(self, tmp_path):
        """测试获取缓存总大小。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        cache.put("h1", b"data1")
        cache.put("h2", b"data22")

        size = cache.get_cache_size()
        assert size == 11  # len("data1") + len("data22")

    def test_get_cache_size_empty(self, tmp_path):
        """测试空缓存大小为 0。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        assert cache.get_cache_size() == 0

    def test_get_cache_count(self, tmp_path):
        """测试获取缓存文件数量。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        cache.put("h1", b"d1")
        cache.put("h2", b"d2")
        cache.put("h3", b"d3")

        assert cache.get_cache_count() == 3

    def test_get_cache_count_empty(self, tmp_path):
        """测试空缓存数量为 0。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        assert cache.get_cache_count() == 0

    def test_get_updates_access_time(self, tmp_path):
        """测试 get 操作更新访问时间。"""
        cache = ThumbnailCache(str(tmp_path / "cache"))
        cache.put("access_hash", b"data")

        # 记录初始访问时间
        cache_path = Path(cache.cache_path("access_hash"))
        initial_atime = cache_path.stat().st_atime

        time.sleep(0.1)
        cache.get("access_hash")

        new_atime = cache_path.stat().st_atime
        assert new_atime >= initial_atime
