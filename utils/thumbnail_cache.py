"""缩略图缓存管理模块。

管理缩略图缓存目录，以 {blake2b_hash}.jpg 命名。
提供缓存查询、写入、LRU 清理功能。
"""

import os
from pathlib import Path

from config import THUMBNAIL_DIR, THUMBNAIL_JPEG_EXT
from utils.logger import get_logger

logger = get_logger(__name__)


class ThumbnailCache:
    """缩略图缓存管理器。

    缓存目录位于 ~/.photomanager/thumbnails/，缩略图文件名格式为 {blake2b_hash}.jpg。
    哈希值即文件名，天然去重（同内容图片共享同一缩略图缓存）。

    Attributes:
        cache_dir: 缓存目录路径。
    """

    def __init__(self, cache_dir: str | Path | None = None) -> None:
        """初始化缩略图缓存管理器。

        Args:
            cache_dir: 缓存目录路径，为 None 时使用默认配置路径。
        """
        self.cache_dir: Path = Path(cache_dir) if cache_dir else THUMBNAIL_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        logger.info("缩略图缓存目录: %s", self.cache_dir)

    def _get_cache_path(self, file_hash: str) -> Path:
        """构建缓存文件路径。

        Args:
            file_hash: 文件的 blake2b 哈希值。

        Returns:
            缓存文件路径对象。
        """
        return self.cache_dir / f"{file_hash}{THUMBNAIL_JPEG_EXT}"

    def get(self, file_hash: str) -> str | None:
        """检查缓存是否存在并返回路径。

        Args:
            file_hash: 文件的 blake2b 哈希值。

        Returns:
            缓存文件路径字符串，不存在返回 None。
        """
        if not file_hash:
            return None
        cache_path = self._get_cache_path(file_hash)
        if cache_path.exists():
            # 更新访问时间（用于 LRU 清理）
            try:
                os.utime(str(cache_path), None)
            except OSError:
                pass
            return str(cache_path)
        return None

    def put(self, file_hash: str, image_data: bytes) -> str:
        """将缩略图数据写入缓存。

        Args:
            file_hash: 文件的 blake2b 哈希值。
            image_data: 缩略图 JPEG 二进制数据。

        Returns:
            缓存文件路径字符串。
        """
        cache_path = self._get_cache_path(file_hash)
        try:
            cache_path.write_bytes(image_data)
            logger.debug("写入缩略图缓存: %s", cache_path)
        except OSError as exc:
            logger.error("写入缩略图缓存失败: %s, hash=%s", exc, file_hash)
        return str(cache_path)

    def put_image(self, file_hash: str, pil_image) -> str:
        """将 PIL Image 对象写入缓存。

        Args:
            file_hash: 文件的 blake2b 哈希值。
            pil_image: PIL.Image 对象（已缩放为缩略图尺寸）。

        Returns:
            缓存文件路径字符串。
        """
        from config import THUMBNAIL_QUALITY

        cache_path = self._get_cache_path(file_hash)
        try:
            # 确保图像为 RGB 模式（JPEG 不支持 RGBA）
            if pil_image.mode in ("RGBA", "P", "LA"):
                pil_image = pil_image.convert("RGB")
            pil_image.save(
                str(cache_path),
                format="JPEG",
                quality=THUMBNAIL_QUALITY,
            )
            logger.debug("写入缩略图缓存(PIL): %s", cache_path)
        except Exception as exc:
            logger.error("写入缩略图缓存失败(PIL): %s, hash=%s", exc, file_hash)
        return str(cache_path)

    def exists(self, file_hash: str) -> bool:
        """检查缓存是否存在。

        Args:
            file_hash: 文件的 blake2b 哈希值。

        Returns:
            是否存在。
        """
        if not file_hash:
            return False
        return self._get_cache_path(file_hash).exists()

    def delete(self, file_hash: str) -> bool:
        """删除指定哈希的缓存文件。

        用于重新生成缩略图时清除旧缓存。

        Args:
            file_hash: 文件的 blake2b 哈希值。

        Returns:
            是否删除成功（文件不存在也返回 True）。
        """
        if not file_hash:
            return False
        cache_path = self._get_cache_path(file_hash)
        try:
            if cache_path.exists():
                cache_path.unlink()
                logger.debug("删除缩略图缓存: %s", cache_path)
            return True
        except OSError as exc:
            logger.warning("删除缩略图缓存失败: %s, %s", cache_path, exc)
            return False

    def cache_path(self, file_hash: str) -> str:
        """获取缓存文件路径（不论是否存在）。

        Args:
            file_hash: 文件的 blake2b 哈希值。

        Returns:
            缓存文件路径字符串。
        """
        return str(self._get_cache_path(file_hash))

    def cleanup_lru(self, max_size_mb: int = 500) -> int:
        """LRU 清理：按最后访问时间排序，删除最久未访问的缓存。

        Args:
            max_size_mb: 缓存目录最大容量（MB），超出时清理最旧文件。

        Returns:
            清理的文件数量。
        """
        max_size_bytes = max_size_mb * 1024 * 1024
        total_size = 0
        file_list: list[tuple[Path, float, int]] = []

        try:
            for entry in self.cache_dir.iterdir():
                if not entry.is_file():
                    continue
                if entry.suffix.lower() != THUMBNAIL_JPEG_EXT:
                    continue
                try:
                    stat = entry.stat()
                    total_size += stat.st_size
                    file_list.append((entry, stat.st_atime, stat.st_size))
                except OSError:
                    continue
        except OSError as exc:
            logger.error("遍历缓存目录失败: %s", exc)
            return 0

        if total_size <= max_size_bytes:
            logger.info("缓存总大小 %.1f MB，未超过上限 %d MB，无需清理",
                        total_size / (1024 * 1024), max_size_mb)
            return 0

        # 按访问时间升序排列（最旧在前）
        file_list.sort(key=lambda x: x[1])

        cleaned = 0
        for cache_path, _atime, file_size in file_list:
            if total_size <= max_size_bytes:
                break
            try:
                cache_path.unlink()
                total_size -= file_size
                cleaned += 1
            except OSError as exc:
                logger.warning("删除缓存文件失败: %s, %s", cache_path, exc)

        logger.info("LRU 清理完成: 删除 %d 个文件，剩余 %.1f MB",
                    cleaned, total_size / (1024 * 1024))
        return cleaned

    def clear_all(self) -> int:
        """清空所有缓存文件。

        Returns:
            清理的文件数量。
        """
        cleaned = 0
        try:
            for entry in self.cache_dir.iterdir():
                if entry.is_file() and entry.suffix.lower() == THUMBNAIL_JPEG_EXT:
                    try:
                        entry.unlink()
                        cleaned += 1
                    except OSError:
                        pass
        except OSError as exc:
            logger.error("清空缓存失败: %s", exc)
        logger.info("已清空全部缓存: %d 个文件", cleaned)
        return cleaned

    def get_cache_size(self) -> int:
        """获取缓存目录总大小（字节）。

        Returns:
            缓存总大小。
        """
        total = 0
        try:
            for entry in self.cache_dir.iterdir():
                if entry.is_file() and entry.suffix.lower() == THUMBNAIL_JPEG_EXT:
                    try:
                        total += entry.stat().st_size
                    except OSError:
                        pass
        except OSError:
            pass
        return total

    def get_cache_count(self) -> int:
        """获取缓存文件数量。

        Returns:
            缓存文件数量。
        """
        count = 0
        try:
            for entry in self.cache_dir.iterdir():
                if entry.is_file() and entry.suffix.lower() == THUMBNAIL_JPEG_EXT:
                    count += 1
        except OSError:
            pass
        return count
