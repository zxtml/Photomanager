"""系统内置缩略图提供者模块。

跨平台获取操作系统自带的缩略图：
- Windows：优先使用 WIC (winrt)，回退 IShellItemImageFactory COM 接口。
- Linux：按 freedesktop.org 规范读取 ~/.cache/thumbnails/ 下的缩略图缓存。
- macOS：使用 qlmanage（Quick Look）生成缩略图，回退 sips 命令行工具。

所有外部调用均包裹 try/except，失败时安全返回 None。
"""

import hashlib
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from utils.logger import get_logger
from utils.wic_thumbnail import WicThumbnailProvider

logger = get_logger(__name__)


class SystemThumbnailProvider:
    """系统内置缩略图提供者。

    根据当前操作系统平台选择不同的策略获取系统缩略图：
    - Windows：优先使用 WIC (winrt)，回退 IShellItemImageFactory COM 接口。
    - Linux：读取 freedesktop.org 规范的缩略图缓存文件。
    - macOS/其他：返回 None，由调用方回退到 Pillow。

    所有方法均安全包裹异常，失败时返回 None。

    Attributes:
        _platform: 当前操作系统平台标识。
        _com_initialized: Windows COM 初始化标志。
        _wic_provider: WIC 缩略图提供者实例（Windows 优先）。
    """

    def __init__(self) -> None:
        """初始化系统缩略图提供者。"""
        self._platform: str = sys.platform
        # Windows COM 初始化标志
        self._com_initialized: bool = False
        # WIC 提供者（Windows 优先路径）
        self._wic_provider: WicThumbnailProvider = WicThumbnailProvider()
        logger.debug(
            "SystemThumbnailProvider 初始化, platform=%s, wic=%s",
            self._platform,
            self._wic_provider.is_available(),
        )

    def get_thumbnail(
        self,
        path: str,
        size: tuple[int, int] = (256, 256),
    ) -> Any:
        """获取系统缩略图。

        根据平台调用对应的提取方法，返回 PIL.Image 对象。
        失败时返回 None，由调用方回退到 Pillow 生成。

        Args:
            path: 图片文件路径。
            size: 期望缩略图尺寸 (width, height)。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        if not path or not os.path.exists(path):
            logger.debug("系统缩略图请求路径无效: %s", path)
            return None

        try:
            if self._platform == "win32":
                return self._get_thumbnail_windows(path, size)
            elif self._platform.startswith("linux"):
                return self._get_thumbnail_linux(path, size)
            elif self._platform == "darwin":
                return self._get_thumbnail_macos(path, size)
            else:
                logger.debug("当前平台 %s 不支持系统缩略图", self._platform)
                return None
        except Exception as exc:
            logger.warning("获取系统缩略图失败: %s, %s", path, exc)
            return None

    # ── Windows 平台 ──────────────────────────────────────

    def _get_thumbnail_windows(
        self,
        path: str,
        size: tuple[int, int],
    ) -> Any:
        """Windows 平台：优先使用 WIC，回退 IShellItemImageFactory。

        优先级链：WIC → COM(IShellItemImageFactory) → 返回 None（由上层回退 Pillow）

        Args:
            path: 图片文件路径。
            size: 期望缩略图尺寸。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        # 优先尝试 WIC（winrt）
        if self._wic_provider.is_available():
            try:
                wic_thumb = self._wic_provider.get_thumbnail(path, size)
                if wic_thumb is not None:
                    logger.debug("WIC 缩略图生成成功: %s", path)
                    return wic_thumb
            except Exception as exc:
                logger.debug("WIC 缩略图生成失败，回退 COM: %s, %s", path, exc)

        # WIC 不可用或失败，回退 COM (IShellItemImageFactory)
        return self._get_thumbnail_com(path, size)

    def _get_thumbnail_com(
        self,
        path: str,
        size: tuple[int, int],
    ) -> Any:
        """Windows 平台 COM 回退：通过 IShellItemImageFactory 获取系统缩略图。

        使用 ctypes 调用 shell32.SHCreateItemFromParsingName 获取 IShellItem，
        再 QueryInterface 获取 IShellItemImageFactory，调用 GetImage 提取缩略图。

        Args:
            path: 图片文件路径。
            size: 期望缩略图尺寸。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        try:
            import ctypes
            from ctypes import wintypes

            # COM GUID 结构
            class GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", ctypes.c_ulong),
                    ("Data2", ctypes.c_ushort),
                    ("Data3", ctypes.c_ushort),
                    ("Data4", ctypes.c_ubyte * 8),
                ]

            # IShellItem IID: {43826d1e-e718-42ee-bc55-a1e261c37bfe}
            IID_IShellItem = GUID(
                0x43826D1E,
                0xE718,
                0x42EE,
                (ctypes.c_ubyte * 8)(
                    0xBC, 0x55, 0xA1, 0xE2, 0x61, 0xC3, 0x7B, 0xFE
                ),
            )

            # IShellItemImageFactory IID: {BCC18B79-BA16-442F-80C4-8A59C30C463B}
            IID_IShellItemImageFactory = GUID(
                0xBCC18B79,
                0xBA16,
                0x442F,
                (ctypes.c_ubyte * 8)(
                    0x80, 0xC4, 0x8A, 0x59, 0xC3, 0x0C, 0x46, 0x3B
                ),
            )

            # 初始化 COM
            self._init_com()

            # SHCreateItemFromParsingName 返回 IShellItem 指针
            shell32 = ctypes.windll.shell32

            # 函数原型:
            # HRESULT SHCreateItemFromParsingName(PCWSTR pszPath, IBindCtx *pbc, REFIID riid, void **ppv)
            shell32.SHCreateItemFromParsingName.restype = ctypes.c_long  # HRESULT
            shell32.SHCreateItemFromParsingName.argtypes = [
                wintypes.LPCWSTR,
                ctypes.c_void_p,
                ctypes.POINTER(GUID),
                ctypes.POINTER(ctypes.c_void_p),
            ]

            shell_item_ptr = ctypes.c_void_p()
            hr = shell32.SHCreateItemFromParsingName(
                path,
                None,
                ctypes.byref(IID_IShellItem),
                ctypes.byref(shell_item_ptr),
            )

            if hr != 0 or not shell_item_ptr.value:
                logger.debug("SHCreateItemFromParsingName 失败: hr=0x%08X", hr & 0xFFFFFFFF)
                return None

            try:
                # QueryInterface 获取 IShellItemImageFactory
                # COM 对象的 vtable 前三个方法是:
                #   [0] QueryInterface, [1] AddRef, [2] Release
                # QueryInterface(this, REFIID, void**)
                # COM 接口指针指向 vtable 指针，只需一次解引用
                vtable_ptr = ctypes.c_void_p.from_address(shell_item_ptr.value)
                vtable = ctypes.POINTER(ctypes.c_void_p).from_address(vtable_ptr.value)

                query_interface = ctypes.CFUNCTYPE(
                    ctypes.c_long,  # HRESULT
                    ctypes.c_void_p,  # this
                    ctypes.POINTER(GUID),  # REFIID
                    ctypes.POINTER(ctypes.c_void_p),  # void**
                )(vtable[0])

                factory_ptr = ctypes.c_void_p()
                hr = query_interface(
                    shell_item_ptr,
                    ctypes.byref(IID_IShellItemImageFactory),
                    ctypes.byref(factory_ptr),
                )

                if hr != 0 or not factory_ptr.value:
                    logger.debug("QueryInterface IShellItemImageFactory 失败: hr=0x%08X", hr & 0xFFFFFFFF)
                    return None

                try:
                    # IShellItemImageFactory vtable:
                    #   [0] QueryInterface, [1] AddRef, [2] Release, [3] GetImage
                    factory_vtable_ptr = ctypes.c_void_p.from_address(factory_ptr.value)
                    factory_vtable = ctypes.POINTER(ctypes.c_void_p).from_address(factory_vtable_ptr.value)

                    # GetImage(this, SIZE size, SIIGBF flags, HBITMAP *phbm)
                    # SIIGBF_BIGGERSIZEOK = 0x0001
                    # SIIGBF_RESIZETOFIT = 0x0000
                    get_image = ctypes.CFUNCTYPE(
                        ctypes.c_long,  # HRESULT
                        ctypes.c_void_p,  # this
                        wintypes.SIZE,  # size
                        ctypes.c_uint,  # flags
                        ctypes.POINTER(wintypes.HBITMAP),  # phbm
                    )(factory_vtable[3])

                    bitmap_handle = wintypes.HBITMAP()
                    desired_size = wintypes.SIZE(size[0], size[1])

                    # SIIGBF_BIGGERSIZEOK | SIIGBF_RESIZETOFIT = 0x0001
                    flags = 0x0001
                    hr = get_image(
                        factory_ptr,
                        desired_size,
                        flags,
                        ctypes.byref(bitmap_handle),
                    )

                    if hr != 0 or not bitmap_handle.value:
                        logger.debug("IShellItemImageFactory.GetImage 失败: hr=0x%08X", hr & 0xFFFFFFFF)
                        return None

                    try:
                        return self._hbitmap_to_pil(bitmap_handle.value)
                    finally:
                        # 释放 HBITMAP
                        gdi32 = ctypes.windll.gdi32
                        gdi32.DeleteObject(bitmap_handle.value)

                finally:
                    # Release IShellItemImageFactory
                    release_factory = ctypes.CFUNCTYPE(
                        ctypes.c_ulong,  # ULONG
                        ctypes.c_void_p,  # this
                    )(factory_vtable[2])
                    release_factory(factory_ptr)

            finally:
                # Release IShellItem
                shell_vtable_ptr = ctypes.c_void_p.from_address(shell_item_ptr.value)
                shell_vtable = ctypes.POINTER(ctypes.c_void_p).from_address(shell_vtable_ptr.value)
                release_shell = ctypes.CFUNCTYPE(
                    ctypes.c_ulong,
                    ctypes.c_void_p,
                )(shell_vtable[2])
                release_shell(shell_item_ptr)

        except Exception as exc:
            logger.debug("Windows 系统缩略图提取异常: %s, %s", path, exc)
            return None

    def _hbitmap_to_pil(self, hbitmap: int) -> Any:
        """将 Windows HBITMAP 转换为 PIL.Image 对象。

        使用 GetObject 获取 BITMAP 信息，再通过 GetDIBits 提取像素数据。

        Args:
            hbitmap: HBITMAP 句柄。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        try:
            import ctypes
            from ctypes import wintypes

            class BITMAP(ctypes.Structure):
                _fields_ = [
                    ("bmType", ctypes.c_long),
                    ("bmWidth", ctypes.c_long),
                    ("bmHeight", ctypes.c_long),
                    ("bmWidthBytes", ctypes.c_long),
                    ("bmPlanes", ctypes.c_ushort),
                    ("bmBitsPixel", ctypes.c_ushort),
                    ("bmBits", ctypes.c_void_p),
                ]

            bmp = BITMAP()
            gdi32 = ctypes.windll.gdi32

            # int GetObject(HGDIOBJ, int, LPVOID)
            gdi32.GetObjectW.restype = ctypes.c_int
            gdi32.GetObjectW.argtypes = [
                wintypes.HGDIOBJ,
                ctypes.c_int,
                ctypes.c_void_p,
            ]

            result = gdi32.GetObjectW(
                hbitmap,
                ctypes.sizeof(BITMAP),
                ctypes.byref(bmp),
            )

            if result == 0:
                logger.debug("GetObject 失败")
                return None

            width = bmp.bmWidth
            height = bmp.bmHeight

            if width <= 0 or height <= 0:
                return None

            # 使用 GetDIBits 获取像素数据（32位 BGRA）
            class BITMAPINFOHEADER(ctypes.Structure):
                _fields_ = [
                    ("biSize", ctypes.c_ulong),
                    ("biWidth", ctypes.c_long),
                    ("biHeight", ctypes.c_long),
                    ("biPlanes", ctypes.c_ushort),
                    ("biBitCount", ctypes.c_ushort),
                    ("biCompression", ctypes.c_ulong),
                    ("biSizeImage", ctypes.c_ulong),
                    ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long),
                    ("biClrUsed", ctypes.c_ulong),
                    ("biClrImportant", ctypes.c_ulong),
                ]

            class BITMAPINFO(ctypes.Structure):
                _fields_ = [
                    ("bmiHeader", BITMAPINFOHEADER),
                    ("bmiColors", ctypes.c_ulong * 3),
                ]

            info = BITMAPINFO()
            info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            info.bmiHeader.biWidth = width
            info.bmiHeader.biHeight = -height  # 负值 = top-down DIB
            info.bmiHeader.biPlanes = 1
            info.bmiHeader.biBitCount = 32
            info.bmiHeader.biCompression = 0  # BI_RGB
            info.bmiHeader.biSizeImage = width * height * 4

            buffer_size = width * height * 4
            pixel_buffer = (ctypes.c_ubyte * buffer_size)()

            # 获取设备上下文
            user32 = ctypes.windll.user32
            hdc = user32.GetDC(None)
            if not hdc:
                logger.debug("GetDC 失败")
                return None

            try:
                # int GetDIBits(HDC, HBITMAP, UINT, UINT, LPVOID, LPBITMAPINFO, UINT)
                gdi32.GetDIBits.restype = ctypes.c_int
                gdi32.GetDIBits.argtypes = [
                    wintypes.HDC,
                    wintypes.HBITMAP,
                    ctypes.c_uint,
                    ctypes.c_uint,
                    ctypes.c_void_p,
                    ctypes.c_void_p,
                    ctypes.c_uint,
                ]

                copied = gdi32.GetDIBits(
                    hdc,
                    hbitmap,
                    0,
                    height,
                    pixel_buffer,
                    ctypes.byref(info),
                    0,  # DIB_RGB_COLORS
                )

                if copied == 0:
                    logger.debug("GetDIBits 失败")
                    return None
            finally:
                user32.ReleaseDC(None, hdc)

            # 将 BGRA 数据转换为 PIL Image (RGBA)
            from PIL import Image as PILImage
            import numpy as np

            arr = np.frombuffer(pixel_buffer, dtype=np.uint8)
            arr = arr.reshape((height, width, 4))

            # BGRA → RGBA
            rgba = arr[:, :, [2, 1, 0, 3]].copy()

            pil_image = PILImage.fromarray(rgba, mode="RGBA")
            return pil_image

        except Exception as exc:
            logger.debug("HBITMAP 转 PIL 异常: %s", exc)
            return None

    def _init_com(self) -> None:
        """初始化 COM 库（仅 Windows）。"""
        if self._com_initialized:
            return
        try:
            import ctypes

            # COINIT_APARTMENTTHREADED = 0x2
            # COINIT_DISABLE_OLE1DDE = 0x4
            ole32 = ctypes.windll.ole32
            ole32.CoInitializeEx(None, 0x2 | 0x4)
            self._com_initialized = True
        except Exception as exc:
            logger.debug("COM 初始化失败: %s", exc)
            self._com_initialized = True  # 可能已初始化，继续尝试

    # ── Linux 平台 ────────────────────────────────────────

    def _get_thumbnail_linux(
        self,
        path: str,
        size: tuple[int, int],
    ) -> Any:
        """Linux 平台：读取 freedesktop.org 规范的缩略图缓存。

        按 XDG Thumbnail Management Standard 规范读取：
        - ~/.cache/thumbnails/large/{md5(file_uri)}.png (256x256)
        - ~/.cache/thumbnails/normal/{md5(file_uri)}.png (128x128)

        Args:
            path: 图片文件路径。
            size: 期望缩略图尺寸。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        try:
            from PIL import Image as PILImage

            # 构建文件 URI
            file_uri = "file://" + os.path.abspath(path)

            # MD5 哈希（freedesktop.org 规范使用 MD5）
            thumb_name = hashlib.md5(file_uri.encode("utf-8")).hexdigest() + ".png"

            # XDG 缓存目录
            cache_home = os.environ.get(
                "XDG_CACHE_HOME",
                os.path.join(os.path.expanduser("~"), ".cache"),
            )

            # 尝试 large (256x256) 然后 normal (128x128)
            candidates = [
                os.path.join(cache_home, "thumbnails", "large", thumb_name),
                os.path.join(cache_home, "thumbnails", "normal", thumb_name),
            ]

            for candidate_path in candidates:
                if os.path.exists(candidate_path):
                    try:
                        img = PILImage.open(candidate_path)
                        img.load()
                        # 确保缩放到期望尺寸
                        img.thumbnail(size, PILImage.Resampling.LANCZOS)
                        logger.debug("Linux 系统缩略图命中: %s", candidate_path)
                        return img
                    except Exception as exc:
                        logger.debug("读取缩略图缓存失败: %s, %s", candidate_path, exc)
                        continue

            logger.debug("Linux 系统缩略图缓存未命中: %s", path)
            return None

        except ImportError:
            logger.debug("Pillow 未安装，无法加载 Linux 系统缩略图")
            return None
        except Exception as exc:
            logger.debug("Linux 系统缩略图读取异常: %s, %s", path, exc)
            return None

    # ── macOS 平台 ────────────────────────────────────────

    def _get_thumbnail_macos(
        self,
        path: str,
        size: tuple[int, int],
    ) -> Any:
        """macOS 平台：使用 qlmanage（Quick Look）生成缩略图，回退 sips。

        优先级链：qlmanage → sips → 返回 None（由上层回退 Pillow）

        qlmanage 利用 macOS Quick Look 系统缓存，速度快且支持所有
        Quick Look 支持的格式（包括 RAW/HEIC）。
        sips 是 macOS 内置图像处理工具，可生成指定尺寸的缩略图。

        Args:
            path: 图片文件路径。
            size: 期望缩略图尺寸。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        import tempfile

        max_dim = max(size)

        # 优先尝试 qlmanage（Quick Look 缩略图）
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                result = subprocess.run(
                    ["qlmanage", "-t", "-s", str(max_dim), "-o", tmp_dir, path],
                    capture_output=True,
                    timeout=10,
                )
                if result.returncode == 0:
                    # qlmanage 输出文件名 = 原文件名 + .png
                    basename = os.path.basename(path)
                    thumb_path = os.path.join(tmp_dir, basename + ".png")
                    if os.path.exists(thumb_path):
                        from PIL import Image as PILImage
                        img = PILImage.open(thumb_path)
                        img.load()
                        img.thumbnail(size, PILImage.Resampling.LANCZOS)
                        logger.debug("qlmanage 缩略图生成成功: %s", path)
                        return img
        except FileNotFoundError:
            logger.debug("qlmanage 不可用，尝试 sips")
        except subprocess.TimeoutExpired:
            logger.debug("qlmanage 超时，尝试 sips: %s", path)
        except Exception as exc:
            logger.debug("qlmanage 缩略图生成异常: %s, %s", path, exc)

        # qlmanage 失败，回退 sips
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".jpg", delete=False
            ) as tmp_file:
                tmp_path = tmp_file.name

            result = subprocess.run(
                [
                    "sips", "-s", "format", "jpeg",
                    "-z", str(size[1]), str(size[0]),
                    path, "--out", tmp_path,
                ],
                capture_output=True,
                timeout=10,
            )

            if result.returncode == 0 and os.path.exists(tmp_path):
                from PIL import Image as PILImage
                img = PILImage.open(tmp_path)
                img.load()
                img.thumbnail(size, PILImage.Resampling.LANCZOS)
                logger.debug("sips 缩略图生成成功: %s", path)
                return img
        except FileNotFoundError:
            logger.debug("sips 不可用")
        except subprocess.TimeoutExpired:
            logger.debug("sips 超时: %s", path)
        except Exception as exc:
            logger.debug("sips 缩略图生成异常: %s, %s", path, exc)
        finally:
            # 清理临时文件
            try:
                if "tmp_path" in locals() and os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass

        logger.debug("macOS 系统缩略图生成失败（qlmanage + sips 均失败）: %s", path)
        return None
