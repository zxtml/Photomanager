"""Windows Imaging Component (WIC) 缩略图提供者模块。

使用 winrt-Windows.Graphics.Imaging 包的 BitmapDecoder + BitmapTransform
生成缩略图，支持自动 EXIF 方向修正和 90+ 格式编解码器。
仅在 Windows 平台可用，其他平台或 winrt 未安装时 is_available() 返回 False。

对外暴露同步接口 get_thumbnail()，内部用 asyncio 包裹异步调用。
每个文件独立创建一个 event loop，避免跨文件状态泄漏。
"""

import asyncio
import os
from typing import Any

from utils.logger import get_logger

logger = get_logger(__name__)

# 条件导入 winrt
try:
    from winrt.windows.graphics.imaging import (
        BitmapDecoder,
        BitmapTransform,
        BitmapPixelFormat,
        ExifOrientationMode,
    )
    from winrt.windows.storage import StorageFile

    WIC_AVAILABLE: bool = True
except ImportError:
    WIC_AVAILABLE: bool = False
    logger.debug("winrt 未安装，WIC 缩略图不可用（非 Windows 平台或未安装 winrt 包）")


class WicThumbnailProvider:
    """Windows Imaging Component 缩略图提供者。

    使用 winrt-Windows.Graphics.Imaging 的 BitmapDecoder + BitmapTransform
    生成缩略图，支持自动 EXIF 方向修正和高质量缩放。

    仅在 Windows 平台且 winrt 包安装成功时可用。
    对外暴露同步接口 get_thumbnail()，内部用 asyncio 包裹异步调用。

    Attributes:
        _available: WIC 是否可用。
    """

    def __init__(self) -> None:
        """初始化 WIC 缩略图提供者。

        检测 winrt 包是否可用，设置 _available 标志。
        """
        self._available: bool = WIC_AVAILABLE
        if self._available:
            logger.info("WIC 缩略图提供者已启用")

    def is_available(self) -> bool:
        """检查 WIC 是否可用。

        Returns:
            WIC 是否可用。
        """
        return self._available

    def get_thumbnail(
        self,
        path: str,
        size: tuple[int, int] = (256, 256),
    ) -> Any:
        """获取缩略图（同步接口）。

        内部使用 asyncio.new_event_loop() 包裹异步调用。
        每次调用独立创建和关闭 event loop，避免状态泄漏。

        Args:
            path: 图片文件路径。
            size: 期望缩略图尺寸 (width, height)。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        if not self._available:
            return None

        if not path or not os.path.exists(path):
            logger.debug("WIC 缩略图请求路径无效: %s", path)
            return None

        try:
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(
                    self._get_thumbnail_async(path, size)
                )
            finally:
                loop.close()
        except Exception as exc:
            logger.debug("WIC 缩略图生成异常: %s, %s", path, exc)
            return None

    async def _get_thumbnail_async(
        self,
        path: str,
        size: tuple[int, int],
    ) -> Any:
        """异步获取缩略图。

        流程：
        1. StorageFile.get_file_from_path_async(path) 获取文件
        2. BitmapDecoder.create_async(file) 创建解码器
        3. BitmapTransform 设置缩放尺寸
        4. 设置 ExifOrientationMode.RESPECT_EXIF_ORIENTATION 自动方向修正
        5. decoder.get_pixel_data_async(transform) 获取像素数据
        6. pixel_data.detach_buffer() 获取字节缓冲区
        7. 转换为 PIL.Image

        Args:
            path: 图片文件路径。
            size: 期望缩略图尺寸。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        from PIL import Image as PILImage

        # 1. 从路径创建 StorageFile
        file = await StorageFile.get_file_from_path_async(path)

        # 2. 创建 BitmapDecoder
        decoder = await BitmapDecoder.create_async(file)

        # 3. 创建 BitmapTransform 并设置缩放
        transform = BitmapTransform()
        transform.scaled_width = size[0]
        transform.scaled_height = size[1]

        # 4. 设置 EXIF 方向修正
        transform.exif_orientation_mode = ExifOrientationMode.RESPECT_EXIF_ORIENTATION

        # 5. 获取像素数据
        pixel_data = await decoder.get_pixel_data_async(
            BitmapPixelFormat.Rgba8,
            transform,
        )

        # 6. 获取字节缓冲区
        data = pixel_data.detach_buffer()

        # 7. 转换为 PIL Image
        return self._winrt_to_pil(data, size[0], size[1])

    def _winrt_to_pil(
        self,
        pixel_data: Any,
        width: int,
        height: int,
    ) -> Any:
        """将 winrt 像素数据缓冲区转换为 PIL.Image。

        Args:
            pixel_data: winrt 字节缓冲区。
            width: 图像宽度。
            height: 图像高度。

        Returns:
            PIL.Image (RGBA) 对象。
        """
        from PIL import Image as PILImage

        # 将 winrt buffer 转换为 bytes
        # winrt IBuffer 的 detach_buffer() 返回 bytearray 或类似对象
        if isinstance(pixel_data, (bytes, bytearray)):
            raw_bytes = bytes(pixel_data)
        else:
            # 尝试通过内存视图转换
            try:
                raw_bytes = bytes(pixel_data)
            except Exception:
                # 某些 winrt 版本需要通过 memoryview
                mv = memoryview(pixel_data)
                raw_bytes = mv.tobytes()

        expected_size = width * height * 4  # RGBA = 4 bytes per pixel
        if len(raw_bytes) < expected_size:
            # 可能实际尺寸与请求不同，尝试用实际数据大小计算
            actual_pixels = len(raw_bytes) // 4
            if actual_pixels > 0:
                height = actual_pixels // width
                if height == 0:
                    height = 1
            else:
                logger.debug("WIC 像素数据为空")
                return None

        pil_image = PILImage.frombytes("RGBA", (width, height), raw_bytes)
        return pil_image
