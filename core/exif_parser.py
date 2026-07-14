"""EXIF 元数据提取模块。

优先使用 ExifRead 提取完整 EXIF 信息，回退到 Pillow getexif()。
提取 ISO/光圈/快门/焦距/镜头/相机/拍摄时间。
"""

from pathlib import Path

from database.models import EXIFData
from utils.logger import get_logger

logger = get_logger(__name__)

# EXIF 标签名映射（ExifRead 使用标签名，Pillow 使用标签 ID）
_EXIF_TAG_MAP = {
    "iso": [
        "EXIF ISOSpeedRatings",
        "ISO Speed Ratings",
        "PhotographicSensitivity",
    ],
    "aperture": [
        "EXIF FNumber",
        "FNumber",
    ],
    "shutter_speed": [
        "EXIF ExposureTime",
        "ExposureTime",
    ],
    "focal_length": [
        "EXIF FocalLength",
        "FocalLength",
    ],
    "lens_model": [
        "EXIF LensModel",
        "LensModel",
    ],
    "camera_model": [
        "Image Model",
        "Model",
    ],
    "shoot_time": [
        "EXIF DateTimeOriginal",
        "DateTimeOriginal",
        "EXIF DateTimeDigitized",
        "DateTimeDigitized",
        "Image DateTime",
        "DateTime",
    ],
}


class EXIFParser:
    """EXIF 元数据解析器。

    双策略提取：优先 ExifRead（更全面），回退 Pillow getexif()。
    无 EXIF 时返回空 EXIFData。
    """

    def parse(self, file_path: str | Path) -> EXIFData:
        """从图片文件中提取 EXIF 元数据。

        优先使用 ExifRead，失败时回退到 Pillow getexif()。
        无 EXIF 数据时返回空 EXIFData。
        当 EXIF 中无拍摄时间时，回退到文件创建时间。

        Args:
            file_path: 图片文件路径。

        Returns:
            EXIFData 对象，包含提取到的元数据。
        """
        path_str = str(file_path)

        # 策略1：ExifRead
        exif_data = self._parse_with_exifread(path_str)
        if exif_data is not None:
            # EXIF 有数据但 shoot_time 可能为 None，回退文件创建时间
            if exif_data.shoot_time is None:
                creation_time = self._get_file_creation_time(path_str)
                if creation_time:
                    exif_data.shoot_time = creation_time
                    logger.debug("EXIF 无时间，回退文件修改时间: %s -> %s", path_str, creation_time)
            return exif_data

        # 策略2：Pillow getexif()
        exif_data = self._parse_with_pillow(path_str)
        if exif_data is not None:
            # EXIF 有数据但 shoot_time 可能为 None，回退文件修改时间
            if exif_data.shoot_time is None:
                creation_time = self._get_file_creation_time(path_str)
                if creation_time:
                    exif_data.shoot_time = creation_time
                    logger.debug("EXIF 无时间，回退文件修改时间: %s -> %s", path_str, creation_time)
            return exif_data

        # 无 EXIF 数据，使用文件创建时间作为 shoot_time
        logger.debug("未找到 EXIF 数据: %s", path_str)
        creation_time = self._get_file_creation_time(path_str)
        if creation_time:
            return EXIFData(shoot_time=creation_time)
        return EXIFData()

    def _parse_with_exifread(self, file_path: str) -> EXIFData | None:
        """使用 ExifRead 库提取 EXIF 数据。

        Args:
            file_path: 图片文件路径。

        Returns:
            EXIFData 对象，失败返回 None。
        """
        try:
            import exifread

            with open(file_path, "rb") as f:
                tags = exifread.process_file(
                    f, details=False, strict=False
                )

            if not tags:
                return None

            return self._extract_from_exifread_tags(tags)
        except ImportError:
            logger.debug("ExifRead 未安装，将使用 Pillow 回退")
            return None
        except Exception as exc:
            logger.debug("ExifRead 解析失败: %s, %s", file_path, exc)
            return None

    def _extract_from_exifread_tags(self, tags: dict) -> EXIFData:
        """从 ExifRead 标签字典中提取 EXIFData。

        Args:
            tags: ExifRead 返回的标签字典。

        Returns:
            EXIFData 对象。
        """
        def get_value(keys: list[str]) -> str | None:
            """从多个可能的标签名中获取第一个非空值。"""
            for key in keys:
                if key in tags:
                    val = str(tags[key]).strip()
                    if val and val != "[0]":
                        return val
            return None

        iso_raw = get_value(_EXIF_TAG_MAP["iso"])
        aperture_raw = get_value(_EXIF_TAG_MAP["aperture"])
        shutter_raw = get_value(_EXIF_TAG_MAP["shutter_speed"])
        focal_raw = get_value(_EXIF_TAG_MAP["focal_length"])
        lens_raw = get_value(_EXIF_TAG_MAP["lens_model"])
        camera_raw = get_value(_EXIF_TAG_MAP["camera_model"])
        time_raw = get_value(_EXIF_TAG_MAP["shoot_time"])

        return EXIFData(
            iso=self._format_iso(iso_raw),
            aperture=self._format_aperture(aperture_raw),
            shutter_speed=self._format_shutter(shutter_raw),
            focal_length=self._format_focal_length(focal_raw),
            lens_model=lens_raw,
            camera_model=camera_raw,
            shoot_time=self._format_datetime(time_raw),
        )

    def _parse_with_pillow(self, file_path: str) -> EXIFData | None:
        """使用 Pillow getexif() 提取 EXIF 数据。

        Args:
            file_path: 图片文件路径。

        Returns:
            EXIFData 对象，失败返回 None。
        """
        try:
            from PIL import Image
            from PIL.ExifTags import Tags as ExifTags

            with Image.open(file_path) as img:
                exif = img.getexif()
                if not exif:
                    return None

                # 构建 ID -> 名称的反向映射
                id_to_name = {v: k for k, v in ExifTags.__members__.items()}

                # 构建 EXIFData
                iso_raw = None
                aperture_raw = None
                shutter_raw = None
                focal_raw = None
                lens_raw = None
                camera_raw = None
                time_raw = None

                for tag_id, value in exif.items():
                    name = id_to_name.get(tag_id, str(tag_id))

                    if name in ("ISOSpeedRatings", "PhotographicSensitivity"):
                        iso_raw = str(value)
                    elif name == "FNumber":
                        aperture_raw = str(value)
                    elif name == "ExposureTime":
                        shutter_raw = str(value)
                    elif name == "FocalLength":
                        focal_raw = str(value)
                    elif name == "LensModel":
                        lens_raw = str(value)
                    elif name == "Model":
                        camera_raw = str(value)
                    elif name in ("DateTimeOriginal", "DateTimeDigitized", "DateTime"):
                        if time_raw is None:
                            time_raw = str(value)

                return EXIFData(
                    iso=self._format_iso(iso_raw),
                    aperture=self._format_aperture(aperture_raw),
                    shutter_speed=self._format_shutter(shutter_raw),
                    focal_length=self._format_focal_length(focal_raw),
                    lens_model=lens_raw,
                    camera_model=camera_raw,
                    shoot_time=self._format_datetime(time_raw),
                )
        except Exception as exc:
            logger.debug("Pillow EXIF 解析失败: %s, %s", file_path, exc)
            return None

    def _format_iso(self, raw: str | None) -> str | None:
        """格式化 ISO 值。

        Args:
            raw: 原始 ISO 字符串。

        Returns:
            格式化后的 ISO 字符串，如 "400"。
        """
        if not raw:
            return None
        # ExifRead 可能返回 "[400]" 格式
        cleaned = raw.strip("[]")
        try:
            return str(int(cleaned))
        except (ValueError, TypeError):
            return cleaned

    def _format_aperture(self, raw: str | None) -> str | None:
        """格式化光圈值。

        Args:
            raw: 原始光圈值（可能是分数如 "28/10"）。

        Returns:
            格式化后的光圈字符串，如 "f/2.8"。
        """
        if not raw:
            return None
        try:
            # 处理 ExifRead 的分数格式 "28/10"
            if "/" in raw:
                num, den = raw.split("/")
                value = float(num) / float(den)
            else:
                value = float(raw)
            if value <= 0:
                return None
            return f"f/{value:.1f}"
        except (ValueError, ZeroDivisionError):
            return raw

    def _format_shutter(self, raw: str | None) -> str | None:
        """格式化快门速度。

        Args:
            raw: 原始快门速度（可能是分数如 "1/250"）。

        Returns:
            格式化后的快门字符串，如 "1/250s"。
        """
        if not raw:
            return None
        cleaned = raw.strip()
        # 已经是分数格式
        if "/" in cleaned:
            return f"{cleaned}s"
        try:
            value = float(cleaned)
            if value < 1:
                # 转换为分数
                import fractions
                frac = fractions.Fraction(value).limit_denominator(1000)
                return f"{frac.numerator}/{frac.denominator}s"
            return f"{value:.0f}s"
        except (ValueError, TypeError):
            return f"{cleaned}s"

    def _format_focal_length(self, raw: str | None) -> str | None:
        """格式化焦距。

        Args:
            raw: 原始焦距值。

        Returns:
            格式化后的焦距字符串，如 "50mm"。
        """
        if not raw:
            return None
        cleaned = raw.strip("[]mm ")
        try:
            if "/" in cleaned:
                num, den = cleaned.split("/")
                value = float(num) / float(den)
            else:
                value = float(cleaned)
            return f"{value:.0f}mm"
        except (ValueError, ZeroDivisionError, TypeError):
            return f"{cleaned}mm"

    def _format_datetime(self, raw: str | None) -> str | None:
        """格式化日期时间为 ISO 8601 格式。

        Args:
            raw: 原始日期时间字符串（如 "2024:01:15 14:30:00"）。

        Returns:
            ISO 8601 格式的时间字符串，失败返回原始值。
        """
        if not raw:
            return None
        cleaned = raw.strip()
        try:
            # EXIF 日期格式通常是 "YYYY:MM:DD HH:MM:SS"
            if ":" in cleaned[:5]:
                cleaned = cleaned.replace(":", "-", 2)
            from datetime import datetime

            dt = datetime.fromisoformat(cleaned)
            return dt.isoformat()
        except (ValueError, TypeError):
            return raw

    def _get_file_creation_time(self, file_path: str) -> str | None:
        """获取文件修改时间作为拍摄时间的回退。

        当 EXIF 中无 DateTimeOriginal/DateTimeDigitized/DateTime 时，
        优先使用 os.path.getmtime()（文件修改时间），
        回退 os.path.getctime()（文件创建时间），格式化为 ISO 8601。

        Args:
            file_path: 图片文件路径。

        Returns:
            ISO 8601 格式的时间字符串，失败返回 None。
        """
        import os
        from datetime import datetime

        # 优先使用修改时间（mtime）
        try:
            mtime = os.path.getmtime(file_path)
            return datetime.fromtimestamp(mtime).isoformat()
        except (OSError, ValueError):
            pass

        # 回退创建时间（ctime）
        try:
            ctime = os.path.getctime(file_path)
            return datetime.fromtimestamp(ctime).isoformat()
        except (OSError, ValueError):
            logger.debug("获取文件时间失败: %s", file_path)
            return None
