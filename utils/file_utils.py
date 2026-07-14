"""文件工具模块。

提供图片格式检测、路径处理、文件大小格式化等工具函数。
"""

import os
from pathlib import Path

from config import HEIC_FORMATS, RAW_FORMATS, SUPPORTED_FORMATS


class FileUtils:
    """文件工具类，提供静态方法用于格式检测和路径处理。"""

    @staticmethod
    def get_extension(path: str | Path) -> str:
        """获取文件扩展名（小写，不含点）。

        Args:
            path: 文件路径。

        Returns:
            小写扩展名字符串，无扩展名返回空字符串。
        """
        ext = Path(path).suffix.lower().lstrip(".")
        return ext

    @staticmethod
    def is_supported_format(path: str | Path) -> bool:
        """检测文件是否为支持的图片格式（普通格式 + RAW + HEIC）。

        Args:
            path: 文件路径。

        Returns:
            是否为支持的格式。
        """
        ext = FileUtils.get_extension(path)
        # jpeg 统一映射到 jpg
        if ext == "jpeg":
            ext = "jpg"
        return ext in SUPPORTED_FORMATS or ext in RAW_FORMATS or ext in HEIC_FORMATS

    @staticmethod
    def is_raw_file(path: str | Path) -> bool:
        """检测文件是否为 RAW 格式。

        Args:
            path: 文件路径。

        Returns:
            是否为 RAW 格式。
        """
        ext = FileUtils.get_extension(path)
        return ext in RAW_FORMATS

    @staticmethod
    def is_heic_file(path: str | Path) -> bool:
        """检测文件是否为 HEIC/HEIF 格式。

        Args:
            path: 文件路径。

        Returns:
            是否为 HEIC 格式。
        """
        ext = FileUtils.get_extension(path)
        return ext in HEIC_FORMATS

    @staticmethod
    def format_file_size(size: int) -> str:
        """将文件大小格式化为人可读字符串。

        Args:
            size: 文件大小（字节）。

        Returns:
            格式化后的大小字符串（如 "1.5 MB"）。
        """
        if size < 0:
            return "0 B"
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        if size < 1024 * 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        return f"{size / (1024 * 1024 * 1024):.2f} GB"

    @staticmethod
    def safe_path(path: str | Path) -> str:
        """跨平台路径规范化。

        将路径转换为绝对路径字符串，统一路径分隔符。

        Args:
            path: 输入路径。

        Returns:
            规范化后的绝对路径字符串。
        """
        try:
            resolved = Path(path).resolve()
            return str(resolved)
        except (OSError, ValueError) as exc:
            # 异常时返回原始字符串
            return str(path)

    @staticmethod
    def get_modified_time(path: str | Path) -> str | None:
        """获取文件最后修改时间（ISO 8601 格式字符串）。

        Args:
            path: 文件路径。

        Returns:
            ISO 8601 格式的时间字符串，失败返回 None。
        """
        try:
            from datetime import datetime

            mtime = os.path.getmtime(str(path))
            return datetime.fromtimestamp(mtime).isoformat()
        except (OSError, ValueError) as exc:
            return None

    @staticmethod
    def get_file_size(path: str | Path) -> int:
        """获取文件大小（字节）。

        Args:
            path: 文件路径。

        Returns:
            文件大小，失败返回 0。
        """
        try:
            return os.path.getsize(str(path))
        except OSError:
            return 0

    @staticmethod
    def file_exists(path: str | Path) -> bool:
        """检查文件是否存在。

        Args:
            path: 文件路径。

        Returns:
            是否存在。
        """
        return os.path.exists(str(path))
