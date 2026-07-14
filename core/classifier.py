"""四维分类引擎模块。

支持按时间、大小、颜色、直方图四个维度对图片进行分类分组。
使用 OpenCV 计算直方图，colorthief 提取主色调。

直方图 7 调分类：中长调/中短调/暗长调/暗短调/亮长调/亮短调/U调。
颜色 6 组分类：黄紫/黄绿/蓝绿/蓝紫/彩色/黑白。
"""

import colorsys
from pathlib import Path
from typing import Any

from config import (
    COLOR_COLORFUL_SATURATION,
    COLOR_COLORFUL_SATURATION_MAX,
    COLOR_VALUE_THRESHOLD,
    HISTOGRAM_MEAN_BRIGHT,
    HISTOGRAM_MEAN_DARK,
    HISTOGRAM_STD_LONG,
    HISTOGRAM_TYPES,
    SIZE_BUCKETS,
)
from database.models import ImageRecord
from utils.file_utils import FileUtils
from utils.logger import get_logger

logger = get_logger(__name__)


class Classifier:
    """四维分类引擎。

    提供按时间、大小、颜色、直方图四个维度的分类方法，
    以及主色调提取和直方图类型计算辅助方法。
    """

    def classify_by_time(
        self,
        images: list[ImageRecord],
        granularity: str = "month",
    ) -> dict[str, list[ImageRecord]]:
        """按拍摄时间分类。

        Args:
            images: 图片记录列表。
            granularity: 分组粒度，"year" / "month" / "day"。

        Returns:
            分组字典 {分组键: [ImageRecord, ...]}。
        """
        groups: dict[str, list[ImageRecord]] = {}
        for img in images:
            if not img.shoot_time:
                key = "未知时间"
            else:
                try:
                    from datetime import datetime

                    dt = datetime.fromisoformat(img.shoot_time)
                    if granularity == "year":
                        key = f"{dt.year}年"
                    elif granularity == "day":
                        key = f"{dt.year}-{dt.month:02d}-{dt.day:02d}"
                    else:  # month
                        key = f"{dt.year}-{dt.month:02d}"
                except (ValueError, TypeError):
                    key = "未知时间"

            if key not in groups:
                groups[key] = []
            groups[key].append(img)

        # 按键排序
        return dict(sorted(groups.items(), reverse=True))

    def classify_by_size(
        self, images: list[ImageRecord]
    ) -> dict[str, list[ImageRecord]]:
        """按文件大小分类。

        使用 config.SIZE_BUCKETS 定义的区间分组。

        Args:
            images: 图片记录列表。

        Returns:
            分组字典 {区间名称: [ImageRecord, ...]}。
        """
        groups: dict[str, list[ImageRecord]] = {}
        # 初始化所有桶
        for name, _, _ in SIZE_BUCKETS:
            groups[name] = []

        for img in images:
            bucket_name = self._get_size_bucket(img.file_size)
            if bucket_name not in groups:
                groups[bucket_name] = []
            groups[bucket_name].append(img)

        # 移除空分组
        return {k: v for k, v in groups.items() if v}

    def _get_size_bucket(self, size: int) -> str:
        """获取文件大小所属的区间名称。

        Args:
            size: 文件大小（字节）。

        Returns:
            区间名称。
        """
        for name, min_size, max_size in SIZE_BUCKETS:
            if min_size is not None and size < min_size:
                continue
            if max_size is not None and size >= max_size:
                continue
            return name
        # 超过最大区间
        return SIZE_BUCKETS[-1][0]

    def classify_by_color(
        self, images: list[ImageRecord]
    ) -> dict[str, list[ImageRecord]]:
        """按主色调分类。

        优先用 mean_saturation（图像平均饱和度）判断黑白/彩色，
        回退到 dominant_color 的饱和度。

        Args:
            images: 图片记录列表。

        Returns:
            分组字典 {颜色类别名称: [ImageRecord, ...]}。
        """
        groups: dict[str, list[ImageRecord]] = {}

        for img in images:
            if not img.dominant_color:
                category = "未分析"
            else:
                category = self._color_to_category_smart(img)

            if category not in groups:
                groups[category] = []
            groups[category].append(img)

        return dict(sorted(groups.items()))

    def _color_to_category_smart(self, img: ImageRecord) -> str:
        """智能颜色分类：优先用 mean_saturation，回退到 dominant_color。"""
        # 如果有 mean_saturation，用它判断黑白
        mean_sat = getattr(img, 'mean_saturation', None)
        if mean_sat is not None:
            if mean_sat < 5.0:  # 平均饱和度 < 5% → 真正的黑白照片
                return "黑白"
            if mean_sat < 15.0:  # 低饱和度 → 彩色
                return "彩色"
        # 回退到 dominant_color 的饱和度
        return self._color_to_category(img.dominant_color or "")

    def _color_to_category(self, hex_color: str) -> str:
        """将 HEX 颜色转换为 6 组颜色分类。

        基于 HSV 色相分段：
        - 极低饱和度 (< 8%) → "黑白"（纯黑/纯白/灰色，无色调）
        - 低饱和度 (8%-15%) → "彩色"（有轻微色调但不明显）
        - 45° ≤ h < 135° → "黄绿"
        - 135° ≤ h < 225° → "蓝绿"
        - 225° ≤ h < 315° → "蓝紫"
        - 其他 (315°-360° 或 0°-45°) → "黄紫"

        Args:
            hex_color: HEX 颜色字符串（如 "#FF5733"）。

        Returns:
            颜色类别名称。
        """
        try:
            # 解析 HEX 颜色
            hex_clean = hex_color.lstrip("#")
            if len(hex_clean) == 3:
                hex_clean = "".join(c * 2 for c in hex_clean)
            r = int(hex_clean[0:2], 16)
            g = int(hex_clean[2:4], 16)
            b = int(hex_clean[4:6], 16)

            # 转换为 HSV
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            h_deg = h * 360  # 转为角度
            s_pct = s * 100
            v_pct = v * 100

            # 极低饱和度 → 黑白（纯黑/纯白/灰色，无色调）
            if s_pct < COLOR_COLORFUL_SATURATION:
                return "黑白"
            # 低饱和度但有色调 → 彩色（有轻微颜色但不够鲜明）
            if s_pct < COLOR_COLORFUL_SATURATION_MAX:
                return "彩色"

            # 按色相分段分类
            if 45 <= h_deg < 135:
                return "黄绿"
            elif 135 <= h_deg < 225:
                return "蓝绿"
            elif 225 <= h_deg < 315:
                return "蓝紫"
            else:
                # 315°-360° 或 0°-45° → 黄紫
                return "黄紫"
        except (ValueError, TypeError, IndexError) as exc:
            logger.warning("颜色分类失败: %s, %s", hex_color, exc)
            return "未分析"

    def classify_by_histogram(
        self, images: list[ImageRecord]
    ) -> dict[str, list[ImageRecord]]:
        """按直方图类型分类。

        按 histogram_type 字段分组。

        Args:
            images: 图片记录列表。

        Returns:
            分组字典 {直方图类型: [ImageRecord, ...]}。
        """
        groups: dict[str, list[ImageRecord]] = {}

        for img in images:
            if not img.histogram_type:
                category = "未分析"
            else:
                category = img.histogram_type

            if category not in groups:
                groups[category] = []
            groups[category].append(img)

        return dict(sorted(groups.items()))

    def compute_histogram_type(
        self, file_path: str | Path, thumb_path: str | Path | None = None
    ) -> str | None:
        """计算图片的直方图类型（7 调分类）。

        优先使用缩略图缓存进行分析，避免重复解码 RAW/HEIC 文件。

        使用 OpenCV 计算灰度直方图，根据均值和标准差判定类型：
        - U调：均值 ±20 区间像素占比 < 10%
        - 暗长调：均值 < 60 且标准差 ≥ 50
        - 暗短调：均值 < 60 且标准差 < 50
        - 亮长调：均值 > 200 且标准差 ≥ 50
        - 亮短调：均值 > 200 且标准差 < 50
        - 中长调：60 ≤ 均值 ≤ 200 且标准差 ≥ 50
        - 中短调：60 ≤ 均值 ≤ 200 且标准差 < 50

        Args:
            file_path: 原始图片文件路径。
            thumb_path: 缩略图路径（优先使用），None 则用原始路径。

        Returns:
            直方图类型字符串，失败返回 None。
        """
        # 优先使用缩略图
        analyze_path = str(thumb_path) if thumb_path else str(file_path)
        try:
            import cv2
            import numpy as np

            # 使用 imdecode 替代 imread，解决非 ASCII 路径乱码
            try:
                file_data = np.fromfile(analyze_path, dtype=np.uint8)
                img = cv2.imdecode(file_data, cv2.IMREAD_GRAYSCALE)
            except Exception:
                img = None
            if img is None and thumb_path:
                # 缩略图也失败，尝试原始路径（可能需要 rawpy）
                try:
                    file_data = np.fromfile(str(file_path), dtype=np.uint8)
                    img = cv2.imdecode(file_data, cv2.IMREAD_GRAYSCALE)
                except Exception:
                    img = None
            if img is None:
                # 尝试 Pillow 转换
                from PIL import Image as PILImage

                pil_img = PILImage.open(analyze_path)
                pil_img = pil_img.convert("L")
                img = np.array(pil_img)
                pil_img.close()

            if img is None or img.size == 0:
                logger.warning("无法读取图片用于直方图分析: %s", analyze_path)
                return None

            # 计算直方图
            hist = cv2.calcHist([img], [0], None, [256], [0, 256])
            hist_normalized = hist.flatten() / img.size

            # 计算均值和标准差
            mean_val = float(np.mean(img))
            std_val = float(np.std(img))

            # U调判定：均值 ±20 区间像素占比 < 10%
            lower = max(0, int(mean_val - 20))
            upper = min(255, int(mean_val + 20))
            mid_range_ratio = float(hist_normalized[lower:upper + 1].sum())
            if mid_range_ratio < 0.10:
                result = "U调"
            elif mean_val < HISTOGRAM_MEAN_DARK:
                result = "暗长调" if std_val >= HISTOGRAM_STD_LONG else "暗短调"
            elif mean_val > HISTOGRAM_MEAN_BRIGHT:
                result = "亮长调" if std_val >= HISTOGRAM_STD_LONG else "亮短调"
            else:
                result = "中长调" if std_val >= HISTOGRAM_STD_LONG else "中短调"

            logger.debug("直方图分析: %s, mean=%.1f, std=%.1f, mid_ratio=%.3f -> %s",
                        analyze_path, mean_val, std_val, mid_range_ratio, result)
            return result

        except ImportError:
            logger.warning("opencv-python 未安装，无法计算直方图类型")
            return None
        except Exception as exc:
            logger.error("直方图类型计算失败: %s, %s", analyze_path, exc)
            return None

    def extract_dominant_color(
        self, file_path: str | Path, thumb_path: str | Path | None = None
    ) -> str | None:
        """提取图片的主色调。

        优先使用缩略图缓存进行分析，避免重复解码 RAW/HEIC 文件。

        使用 colorthief 库提取主色调，返回 HEX 格式字符串。

        Args:
            file_path: 原始图片文件路径。
            thumb_path: 缩略图路径（优先使用），None 则用原始路径。

        Returns:
            HEX 格式颜色字符串（如 "#FF5733"），失败返回 None。
        """
        analyze_path = str(thumb_path) if thumb_path else str(file_path)
        try:
            from colorthief import ColorThief

            thief = ColorThief(analyze_path)
            color = thief.get_color(quality=10)
            if color:
                hex_color = "#{:02X}{:02X}{:02X}".format(color[0], color[1], color[2])
                logger.debug("主色调提取: %s -> %s", analyze_path, hex_color)
                return hex_color
            return None
        except ImportError:
            logger.warning("colorthief 未安装，使用 Pillow 回退提取主色调")
            return self._extract_color_with_pillow(analyze_path)
        except Exception as exc:
            logger.warning("colorthief 提取主色调失败: %s, %s", analyze_path, exc)
            # 如果缩略图失败，尝试原始路径
            if thumb_path and str(file_path) != analyze_path:
                return self._extract_color_with_pillow(str(file_path))
            return self._extract_color_with_pillow(analyze_path)

    def _extract_color_with_pillow(self, file_path: str) -> str | None:
        """使用 Pillow 回退提取主色调。

        将图片缩小到 1x1 像素获取平均颜色。

        Args:
            file_path: 图片文件路径。

        Returns:
            HEX 格式颜色字符串，失败返回 None。
        """
        try:
            from PIL import Image as PILImage

            with PILImage.open(file_path) as img:
                img = img.convert("RGB")
                img.thumbnail((50, 50))
                # 取中心像素
                w, h = img.size
                pixel = img.getpixel((w // 2, h // 2))
                hex_color = "#{:02X}{:02X}{:02X}".format(
                    pixel[0], pixel[1], pixel[2]
                )
                return hex_color
        except Exception as exc:
            logger.error("Pillow 提取主色调失败: %s, %s", file_path, exc)
            return None

    def compute_mean_saturation(
        self, file_path: str | Path, thumb_path: str | Path | None = None
    ) -> float | None:
        """计算图片的平均饱和度（0-100）。

        用 OpenCV 读取缩略图，转 HSV 后计算 S 通道均值。
        真正的黑白照片平均饱和度接近 0，彩色照片通常 > 15。

        Args:
            file_path: 原始图片路径。
            thumb_path: 缩略图路径（优先使用）。

        Returns:
            平均饱和度 (0-100)，失败返回 None。
        """
        import numpy as np
        analyze_path = str(thumb_path) if thumb_path else str(file_path)
        try:
            import cv2
            # 用 np.fromfile 解决中文路径
            data = np.fromfile(analyze_path, dtype=np.uint8)
            img = cv2.imdecode(data, cv2.IMREAD_COLOR)
            if img is None:
                return None
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            mean_s = float(cv2.mean(hsv)[1])  # S 通道均值 (0-255)
            return mean_s / 255.0 * 100.0  # 转为 0-100
        except Exception as exc:
            logger.debug("计算平均饱和度失败: %s, %s", analyze_path, exc)
            return None

    def reclassify_image(
        self,
        image: ImageRecord,
        file_path: str | Path,
        thumb_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """重新分析图片的分类属性（主色调 + 直方图类型）。

        优先使用缩略图进行分析，避免重复解码 RAW/HEIC 文件。

        Args:
            image: 图片记录。
            file_path: 原始图片文件路径。
            thumb_path: 缩略图路径（优先使用），None 则用原始路径。

        Returns:
            包含 dominant_color 和 histogram_type 的字典。
            值为 None 表示分析失败。
        """
        path_str = str(file_path)
        result: dict[str, Any] = {}

        result["dominant_color"] = self.extract_dominant_color(path_str, thumb_path)
        result["histogram_type"] = self.compute_histogram_type(path_str, thumb_path)
        result["mean_saturation"] = self.compute_mean_saturation(path_str, thumb_path)

        logger.info(
            "重新分类: %s -> color=%s, histogram=%s, mean_sat=%.1f%%",
            path_str,
            result["dominant_color"],
            result["histogram_type"],
            result["mean_saturation"] or -1,
        )
        return result
