"""统一图片加载模块。

区分普通格式（Pillow）、RAW 格式（rawpy 内嵌 JPEG）、HEIC 格式（pillow-heif）。
提供缩略图加载和全尺寸加载方法。
"""

from pathlib import Path

from config import THUMBNAIL_SIZE
from utils.file_utils import FileUtils
from utils.logger import get_logger

logger = get_logger(__name__)


class ImageLoader:
    """统一图片加载器。

    根据文件格式选择不同的加载策略：
    - 普通格式（JPG/PNG/BMP/GIF/TIFF/WebP）：Pillow
    - RAW 格式（CR2/NEF/ARW/DNG）：rawpy 提取内嵌 JPEG
    - HEIC 格式：pillow-heif

    所有方法均包裹 try/except，异常时记录日志并返回 None。
    """

    def __init__(self) -> None:
        """初始化图片加载器。"""
        self._heif_registered: bool = False

    def _ensure_heif_registered(self) -> None:
        """注册 pillow-heif 插件（延迟注册，仅首次调用时执行）。"""
        if self._heif_registered:
            return
        try:
            import pillow_heif

            pillow_heif.register_heif_opener()
            self._heif_registered = True
            logger.debug("pillow-heif 插件已注册")
        except ImportError:
            logger.warning("pillow-heif 未安装，HEIC 格式将无法加载")
        except Exception as exc:
            logger.warning("注册 pillow-heif 插件失败: %s", exc)

    def is_raw(self, path: str | Path) -> bool:
        """判断文件是否为 RAW 格式。

        Args:
            path: 文件路径。

        Returns:
            是否为 RAW 格式。
        """
        return FileUtils.is_raw_file(path)

    def is_heic(self, path: str | Path) -> bool:
        """判断文件是否为 HEIC 格式。

        Args:
            path: 文件路径。

        Returns:
            是否为 HEIC 格式。
        """
        return FileUtils.is_heic_file(path)

    def load_thumbnail(
        self,
        path: str | Path,
        max_size: tuple[int, int] = THUMBNAIL_SIZE,
    ):
        """加载缩略图。

        根据文件格式选择加载策略：
        - RAW 格式：rawpy 提取内嵌 JPEG 预览，再 Pillow 缩放
        - HEIC 格式：pillow-heif 加载后 Pillow 缩放
        - 普通格式：Pillow thumbnail()

        Args:
            path: 图片文件路径。
            max_size: 缩略图最大尺寸 (width, height)。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        path_str = str(path)

        # RAW 格式：优先使用 rawpy 提取内嵌预览
        if self.is_raw(path_str):
            img = self.load_raw_preview(path_str)
            if img is not None:
                try:
                    img.thumbnail(max_size)
                    return img
                except Exception as exc:
                    logger.warning("RAW 缩略图缩放失败: %s, %s", path_str, exc)
                    img.close()
            # rawpy 失败，回退 Pillow
            return self._load_with_pillow(path_str, max_size)

        # HEIC 格式
        if self.is_heic(path_str):
            self._ensure_heif_registered()
            return self._load_with_pillow(path_str, max_size)

        # 普通格式
        return self._load_with_pillow(path_str, max_size)

    def load_full(self, path: str | Path):
        """全尺寸加载图片。

        Args:
            path: 图片文件路径。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        path_str = str(path)

        if self.is_raw(path_str):
            # RAW 格式：使用 rawpy 全尺寸解码
            try:
                import rawpy
                from PIL import Image as PILImage

                with rawpy.imread(path_str) as raw:
                    rgb = raw.postprocess(
                        use_camera_wb=True,
                        output_color=rawpy.ColorSpace.sRGB,
                        no_auto_bright=False,
                    )
                    import numpy as np
                    return PILImage.fromarray(rgb)
            except ImportError:
                logger.warning("rawpy 未安装，尝试 Pillow 加载 RAW 文件: %s", path_str)
                return self._load_with_pillow(path_str, None)
            except Exception as exc:
                logger.error("RAW 全尺寸加载失败: %s, %s", path_str, exc)
                return None

        if self.is_heic(path_str):
            self._ensure_heif_registered()

        return self._load_with_pillow(path_str, None)

    def load_raw_preview(self, path: str | Path):
        """提取 RAW 文件的内嵌 JPEG 预览图。

        使用 rawpy 提取内嵌的低分辨率 JPEG 预览，
        速度快于全尺寸解码。

        Args:
            path: RAW 文件路径。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        path_str = str(path)
        try:
            import rawpy
            import io
            from PIL import Image as PILImage

            with rawpy.imread(path_str) as raw:
                # 尝试提取内嵌 JPEG 预览
                try:
                    thumb_list = raw.extract_thumb()
                    if thumb_list and thumb_list.format == rawpy.ThumbFormat.JPEG:
                        return PILImage.open(io.BytesIO(thumb_list.data))
                    elif thumb_list and thumb_list.format == rawpy.ThumbFormat.BITMAP:
                        import numpy as np
                        return PILImage.fromarray(thumb_list.data)
                except (rawpy.LibRawError, AttributeError, ValueError):
                    pass

                # 回退：使用 postprocess 生成低分辨率预览
                rgb = raw.postprocess(
                    use_camera_wb=True,
                    output_color=rawpy.ColorSpace.sRGB,
                    half_size=True,  # 半尺寸快速预览
                    no_auto_bright=False,
                )
                import numpy as np
                return PILImage.fromarray(rgb)
        except ImportError:
            logger.warning("rawpy 未安装，无法提取 RAW 预览: %s", path_str)
            return None
        except Exception as exc:
            logger.error("提取 RAW 预览失败: %s, %s", path_str, exc)
            return None

    def get_dimensions(self, path: str | Path) -> tuple[int, int] | None:
        """获取图片宽高尺寸。

        Args:
            path: 图片文件路径。

        Returns:
            (width, height) 元组，失败返回 None。
        """
        path_str = str(path)

        if self.is_raw(path_str):
            # RAW 格式：用 rawpy 获取尺寸
            try:
                import rawpy

                with rawpy.imread(path_str) as raw:
                    sizes = raw.sizes
                    return (sizes.width, sizes.height)
            except Exception as exc:
                logger.warning("获取 RAW 尺寸失败: %s, %s", path_str, exc)
                # 回退 Pillow
                img = self._load_with_pillow(path_str, None)
                if img is not None:
                    w, h = img.size
                    img.close()
                    return (w, h)
                return None

        # 普通格式/HEIC
        if self.is_heic(path_str):
            self._ensure_heif_registered()

        try:
            from PIL import Image as PILImage

            with PILImage.open(path_str) as img:
                return img.size
        except Exception as exc:
            logger.error("获取图片尺寸失败: %s, %s", path_str, exc)
            return None

    def _load_with_pillow(
        self,
        path: str,
        max_size: tuple[int, int] | None,
    ):
        """使用 Pillow 加载图片。

        Pillow 失败时尝试 imageio 回退。

        Args:
            path: 图片文件路径。
            max_size: 缩略图最大尺寸，None 表示全尺寸。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        try:
            from PIL import Image as PILImage

            img = PILImage.open(path)
            img.load()  # 确保数据加载

            # 处理 EXIF 旋转
            img = self._apply_exif_orientation(img)

            if max_size is not None:
                img.thumbnail(max_size, PILImage.Resampling.LANCZOS)

            return img
        except Exception as exc:
            logger.error("Pillow 加载失败: %s, %s", path, exc)
            # Pillow 失败，尝试 imageio 回退
            return self._load_with_imageio(path, max_size)

    def _load_with_imageio(
        self,
        path: str,
        max_size: tuple[int, int] | None,
    ):
        """使用 imageio 加载图片（Pillow 失败时的回退方案）。

        Args:
            path: 图片文件路径。
            max_size: 缩略图最大尺寸，None 表示全尺寸。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        try:
            import imageio.v3 as iio
            from PIL import Image as PILImage

            np_img = iio.imread(path)

            # 转换为 PIL Image
            if np_img.ndim == 2:
                img = PILImage.fromarray(np_img, mode="L").convert("RGB")
            elif np_img.shape[2] == 4:
                img = PILImage.fromarray(np_img, mode="RGBA").convert("RGB")
            else:
                img = PILImage.fromarray(np_img, mode="RGB")

            # 处理 EXIF 旋转
            img = self._apply_exif_orientation(img)

            if max_size is not None:
                img.thumbnail(max_size, PILImage.Resampling.LANCZOS)

            logger.debug("imageio 加载成功: %s", path)
            return img
        except ImportError:
            logger.debug("imageio 未安装，无法回退加载: %s", path)
            return None
        except Exception as exc:
            logger.error("imageio 加载失败: %s, %s", path, exc)
            return None

    def _apply_exif_orientation(self, img):
        """根据 EXIF Orientation 标签旋转图片。

        Args:
            img: PIL.Image 对象。

        Returns:
            旋转后的 PIL.Image 对象。
        """
        try:
            from PIL import ImageOps

            return ImageOps.exif_transpose(img)
        except Exception:
            return img
