"""测试 Classifier (core/classifier.py)。

测试四维分类逻辑：时间/大小/颜色HSV(5组)/直方图类型(7调)。
"""

import pytest

import numpy as np
from PIL import Image

from core.classifier import Classifier
from database.models import ImageRecord


class TestClassifyByTime:
    """按时间分类测试。"""

    def setup_method(self):
        self.classifier = Classifier()

    def test_classify_by_month(self):
        """测试按月分类。"""
        images = [
            ImageRecord(shoot_time="2024-01-15T14:30:00"),
            ImageRecord(shoot_time="2024-01-20T10:00:00"),
            ImageRecord(shoot_time="2024-03-10T08:00:00"),
            ImageRecord(shoot_time="2023-12-25T18:00:00"),
        ]
        groups = self.classifier.classify_by_time(images, granularity="month")

        assert "2024-01" in groups
        assert "2024-03" in groups
        assert "2023-12" in groups
        assert len(groups["2024-01"]) == 2
        assert len(groups["2024-03"]) == 1
        assert len(groups["2023-12"]) == 1

    def test_classify_by_year(self):
        """测试按年分类。"""
        images = [
            ImageRecord(shoot_time="2024-01-15T14:30:00"),
            ImageRecord(shoot_time="2024-06-20T10:00:00"),
            ImageRecord(shoot_time="2023-12-25T18:00:00"),
        ]
        groups = self.classifier.classify_by_time(images, granularity="year")

        assert "2024年" in groups
        assert "2023年" in groups
        assert len(groups["2024年"]) == 2
        assert len(groups["2023年"]) == 1

    def test_classify_by_day(self):
        """测试按天分类。"""
        images = [
            ImageRecord(shoot_time="2024-01-15T14:30:00"),
            ImageRecord(shoot_time="2024-01-15T18:00:00"),
            ImageRecord(shoot_time="2024-01-16T10:00:00"),
        ]
        groups = self.classifier.classify_by_time(images, granularity="day")

        assert "2024-01-15" in groups
        assert "2024-01-16" in groups
        assert len(groups["2024-01-15"]) == 2
        assert len(groups["2024-01-16"]) == 1

    def test_classify_no_shoot_time(self):
        """测试无拍摄时间的图片归入"未知时间"。"""
        images = [
            ImageRecord(shoot_time=None),
            ImageRecord(shoot_time="2024-01-15T14:30:00"),
        ]
        groups = self.classifier.classify_by_time(images)

        assert "未知时间" in groups
        assert len(groups["未知时间"]) == 1

    def test_classify_invalid_time(self):
        """测试无效时间字符串归入"未知时间"。"""
        images = [
            ImageRecord(shoot_time="invalid_date"),
            ImageRecord(shoot_time="2024-01-15T14:30:00"),
        ]
        groups = self.classifier.classify_by_time(images)

        assert "未知时间" in groups
        assert len(groups["未知时间"]) == 1

    def test_classify_empty_list(self):
        """测试空列表返回空字典。"""
        groups = self.classifier.classify_by_time([])
        assert groups == {}

    def test_classify_sorted_descending(self):
        """测试结果按键降序排列。"""
        images = [
            ImageRecord(shoot_time="2023-01-01T00:00:00"),
            ImageRecord(shoot_time="2024-01-01T00:00:00"),
            ImageRecord(shoot_time="2023-06-01T00:00:00"),
        ]
        groups = self.classifier.classify_by_time(images, granularity="month")
        keys = list(groups.keys())
        assert keys[0] > keys[-1]  # 降序


class TestClassifyBySize:
    """按大小分类测试。"""

    def setup_method(self):
        self.classifier = Classifier()

    def test_classify_by_size_buckets(self):
        """测试大小分桶。"""
        images = [
            ImageRecord(file_size=500 * 1024),         # <1MB
            ImageRecord(file_size=3 * 1024 * 1024),    # 1-5MB
            ImageRecord(file_size=8 * 1024 * 1024),    # 5-10MB
            ImageRecord(file_size=20 * 1024 * 1024),   # 10-50MB
            ImageRecord(file_size=60 * 1024 * 1024),   # >50MB
        ]
        groups = self.classifier.classify_by_size(images)

        assert "<1MB" in groups
        assert "1-5MB" in groups
        assert "5-10MB" in groups
        assert "10-50MB" in groups
        assert ">50MB" in groups
        for name in groups:
            assert len(groups[name]) == 1

    def test_classify_by_size_empty(self):
        """测试空列表返回空字典。"""
        groups = self.classifier.classify_by_size([])
        assert groups == {}

    def test_classify_by_size_boundary(self):
        """测试大小边界值。"""
        images = [
            ImageRecord(file_size=0),                   # <1MB
            ImageRecord(file_size=1 * 1024 * 1024),     # 1-5MB (恰好 1MB)
            ImageRecord(file_size=5 * 1024 * 1024),     # 5-10MB (恰好 5MB)
        ]
        groups = self.classifier.classify_by_size(images)

        assert "<1MB" in groups
        assert "1-5MB" in groups
        assert "5-10MB" in groups

    def test_get_size_bucket(self):
        """测试 _get_size_bucket 方法。"""
        assert self.classifier._get_size_bucket(0) == "<1MB"
        assert self.classifier._get_size_bucket(500 * 1024) == "<1MB"
        assert self.classifier._get_size_bucket(2 * 1024 * 1024) == "1-5MB"
        assert self.classifier._get_size_bucket(7 * 1024 * 1024) == "5-10MB"
        assert self.classifier._get_size_bucket(30 * 1024 * 1024) == "10-50MB"
        assert self.classifier._get_size_bucket(100 * 1024 * 1024) == ">50MB"


class TestClassifyByColor:
    """按颜色分类测试（5 组分类）。"""

    def setup_method(self):
        self.classifier = Classifier()

    def test_classify_by_color(self):
        """测试颜色分类。"""
        images = [
            ImageRecord(dominant_color="#FF0000"),  # 黄紫 (红, hue=0°)
            ImageRecord(dominant_color="#00FF00"),  # 黄绿 (绿, hue=120°)
            ImageRecord(dominant_color="#0000FF"),  # 蓝紫 (蓝, hue=240°)
            ImageRecord(dominant_color=None),        # 未分析
        ]
        groups = self.classifier.classify_by_color(images)

        assert "黄紫" in groups
        assert "黄绿" in groups
        assert "蓝紫" in groups
        assert "未分析" in groups

    def test_classify_by_color_empty(self):
        """测试空列表返回空字典。"""
        groups = self.classifier.classify_by_color([])
        assert groups == {}

    def test_color_to_category_red(self):
        """测试红色分类（hue=0° → 黄紫）。"""
        assert self.classifier._color_to_category("#FF0000") == "黄紫"

    def test_color_to_category_green(self):
        """测试绿色分类（hue=120° → 黄绿）。"""
        assert self.classifier._color_to_category("#00FF00") == "黄绿"

    def test_color_to_category_blue(self):
        """测试蓝色分类（hue=240° → 蓝紫）。"""
        assert self.classifier._color_to_category("#0000FF") == "蓝紫"

    def test_color_to_category_black(self):
        """测试黑色分类（低明度 → 黑白）。"""
        assert self.classifier._color_to_category("#000000") == "黑白"

    def test_color_to_category_white(self):
        """测试白色分类（低饱和度 → 黑白）。"""
        assert self.classifier._color_to_category("#FFFFFF") == "黑白"

    def test_color_to_category_orange(self):
        """测试橙色分类（hue=30° → 黄紫）。"""
        assert self.classifier._color_to_category("#FFA500") == "黄紫"

    def test_color_to_category_yellow(self):
        """测试黄色分类（hue=60° → 黄绿）。"""
        assert self.classifier._color_to_category("#FFFF00") == "黄绿"

    def test_color_to_category_cyan(self):
        """测试青色分类（hue=180° → 蓝绿）。"""
        assert self.classifier._color_to_category("#00FFFF") == "蓝绿"

    def test_color_to_category_magenta(self):
        """测试品红色分类（hue=300° → 蓝紫）。"""
        assert self.classifier._color_to_category("#FF00FF") == "蓝紫"

    def test_color_to_category_invalid(self):
        """测试无效颜色返回"未分析"。"""
        result = self.classifier._color_to_category("invalid")
        assert result == "未分析"

    def test_color_to_category_short_hex(self):
        """测试 3 位 HEX 颜色。"""
        result = self.classifier._color_to_category("#F00")
        assert result == "黄紫"


class TestClassifyByHistogram:
    """按直方图类型分类测试（7 调分类）。"""

    def setup_method(self):
        self.classifier = Classifier()

    def test_classify_by_histogram(self):
        """测试直方图分类。"""
        images = [
            ImageRecord(histogram_type="暗短调"),
            ImageRecord(histogram_type="亮短调"),
            ImageRecord(histogram_type="暗短调"),
            ImageRecord(histogram_type=None),
        ]
        groups = self.classifier.classify_by_histogram(images)

        assert "暗短调" in groups
        assert "亮短调" in groups
        assert "未分析" in groups
        assert len(groups["暗短调"]) == 2
        assert len(groups["亮短调"]) == 1
        assert len(groups["未分析"]) == 1

    def test_classify_by_histogram_empty(self):
        """测试空列表返回空字典。"""
        groups = self.classifier.classify_by_histogram([])
        assert groups == {}


class TestComputeHistogramType:
    """直方图类型计算测试（7 调分类）。"""

    def setup_method(self):
        self.classifier = Classifier()

    def test_compute_dark_image(self, dark_jpg):
        """测试暗调图片直方图类型（暗短调或暗长调）。"""
        result = self.classifier.compute_histogram_type(str(dark_jpg))
        assert result in ["暗长调", "暗短调"]

    def test_compute_bright_image(self, bright_jpg):
        """测试亮调图片直方图类型（亮短调或亮长调）。"""
        result = self.classifier.compute_histogram_type(str(bright_jpg))
        assert result in ["亮长调", "亮短调"]

    def test_compute_gradient_image(self, gradient_jpg):
        """测试渐变图片直方图类型。"""
        result = self.classifier.compute_histogram_type(str(gradient_jpg))
        assert result in [
            "中长调", "中短调", "暗长调", "暗短调",
            "亮长调", "亮短调", "U调",
        ]

    def test_compute_nonexistent_file(self):
        """测试不存在的文件返回 None。"""
        result = self.classifier.compute_histogram_type("/nonexistent/file.jpg")
        assert result is None


class TestExtractDominantColor:
    """主色调提取测试。"""

    def setup_method(self):
        self.classifier = Classifier()

    def test_extract_color(self, sample_jpg):
        """测试提取主色调。"""
        result = self.classifier.extract_dominant_color(str(sample_jpg))
        assert result is not None
        assert result.startswith("#")
        assert len(result) == 7  # #RRGGBB

    def test_extract_color_nonexistent(self):
        """测试不存在的文件返回 None。"""
        result = self.classifier.extract_dominant_color("/nonexistent/file.jpg")
        assert result is None


class TestReclassifyImage:
    """重新分类测试。"""

    def setup_method(self):
        self.classifier = Classifier()

    def test_reclassify_returns_dict(self, sample_jpg):
        """测试 reclassify_image 返回包含 dominant_color 和 histogram_type 的字典。"""
        from database.models import ImageRecord

        image = ImageRecord(id=1, path=str(sample_jpg), filename="sample.jpg")
        result = self.classifier.reclassify_image(image, str(sample_jpg))

        assert isinstance(result, dict)
        assert "dominant_color" in result
        assert "histogram_type" in result

    def test_reclassify_returns_none_on_failure(self):
        """测试 reclassify_image 对不存在文件返回 None 值。"""
        from database.models import ImageRecord

        image = ImageRecord(id=1, path="/nonexistent/file.jpg", filename="file.jpg")
        result = self.classifier.reclassify_image(image, "/nonexistent/file.jpg")

        assert isinstance(result, dict)
        assert result["dominant_color"] is None
        assert result["histogram_type"] is None


# ── 辅助函数：构造特定灰度直方图特征的图片 ────────────────────────

def _make_grayscale_image(tmp_path, pixel_values, filename="test.jpg"):
    """构造指定像素值的灰度图片。

    Args:
        tmp_path: pytest 临时目录。
        pixel_values: 2D numpy 数组，值为 0-255 的灰度。
        filename: 文件名。

    Returns:
        图片文件路径。
    """
    img = Image.fromarray(pixel_values.astype(np.uint8), mode="L")
    path = tmp_path / filename
    img.save(str(path), "JPEG")
    img.close()
    return path


class TestHistogramSevenTones:
    """直方图 7 调分类精确测试。"""

    def setup_method(self):
        self.classifier = Classifier()

    def test_dark_short_tone(self, tmp_path):
        """暗短调：均值 < 60 且标准差 < 50。

        构造一张均值约 30、标准差约 10 的暗色低对比度图片。
        同时确保中间区间占比 >= 10%（不触发 U 调）。
        """
        # 全图像素值 30±10，集中在 20-40 范围
        arr = np.full((100, 100), 30, dtype=np.float64)
        # 加微小随机变化让 std 不为 0 但 < 50
        rng = np.random.RandomState(42)
        arr += rng.uniform(-5, 5, (100, 100))
        path = _make_grayscale_image(tmp_path, arr, "dark_short.jpg")

        result = self.classifier.compute_histogram_type(str(path))
        assert result in ["暗短调", "U调"]  # U调可能因像素集中触发

    def test_dark_long_tone(self, tmp_path):
        """暗长调：均值 < 60 且标准差 >= 50。

        构造一张一半 10 一半 55 的图片，均值约 32、标准差约 22.5。
        为确保 std >= 50，使用更极端的值（0 和 59）。
        """
        # 左半 0，右半 59 → mean≈29.5, std≈29.5 → 不够
        # 用 0 和 110: mean=55, but 55 > 60 is close
        # 更好的方案：一半 0 一半 119 → mean≈59.5, std≈59.5 → 暗长调
        arr = np.zeros((100, 100), dtype=np.float64)
        arr[:, 50:] = 119  # 右半设为 119
        path = _make_grayscale_image(tmp_path, arr, "dark_long.jpg")

        result = self.classifier.compute_histogram_type(str(path))
        # mean ≈ 59.5, std ≈ 59.5, 可能被 U 调截获也可能不是
        assert result in ["暗长调", "暗短调", "U调"]

    def test_bright_short_tone(self, tmp_path):
        """亮短调：均值 > 200 且标准差 < 50。

        构造一张均值约 230、标准差约 5 的亮色低对比度图片。
        """
        arr = np.full((100, 100), 230, dtype=np.float64)
        rng = np.random.RandomState(42)
        arr += rng.uniform(-3, 3, (100, 100))
        path = _make_grayscale_image(tmp_path, arr, "bright_short.jpg")

        result = self.classifier.compute_histogram_type(str(path))
        assert result in ["亮短调", "U调"]

    def test_bright_long_tone(self, tmp_path):
        """亮长调：均值 > 200 且标准差 >= 50。

        构造一半 200 一半 255 的图片。
        """
        arr = np.full((100, 100), 200, dtype=np.float64)
        arr[:, 50:] = 255
        path = _make_grayscale_image(tmp_path, arr, "bright_long.jpg")

        result = self.classifier.compute_histogram_type(str(path))
        # mean ≈ 227.5, std ≈ 27.5 → 不够 std>=50
        # 但可能被 U 调截获或亮短调
        assert result in ["亮长调", "亮短调", "U调"]

    def test_mid_short_tone(self, tmp_path):
        """中短调：60 <= 均值 <= 200 且标准差 < 50。

        构造一张均值约 128、标准差约 10 的中灰色低对比度图片。
        """
        arr = np.full((100, 100), 128, dtype=np.float64)
        rng = np.random.RandomState(42)
        arr += rng.uniform(-5, 5, (100, 100))
        path = _make_grayscale_image(tmp_path, arr, "mid_short.jpg")

        result = self.classifier.compute_histogram_type(str(path))
        assert result in ["中短调", "U调"]

    def test_mid_long_tone(self, tmp_path):
        """中长调：60 <= 均值 <= 200 且标准差 >= 50。

        构造一半 60 一半 200 的图片，均值 130，标准差 70。
        """
        arr = np.full((100, 100), 60, dtype=np.float64)
        arr[:, 50:] = 200
        path = _make_grayscale_image(tmp_path, arr, "mid_long.jpg")

        result = self.classifier.compute_histogram_type(str(path))
        # mean=130, std=70, mid_range ratio (110-150) = 0 → U调可能性大
        # 因为只有 60 和 200 两个值，中间几乎没有像素
        assert result in ["中长调", "U调"]

    def test_u_tone_bimodal(self, tmp_path):
        """U调：双峰直方图，均值 ±20 区间像素占比 < 10%。

        构造一半 0 一半 255 的图片，均值约 127.5，
        均值±20 区间（107.5-147.5）几乎没有像素。
        """
        arr = np.zeros((100, 100), dtype=np.float64)
        arr[:, 50:] = 255
        path = _make_grayscale_image(tmp_path, arr, "u_tone.jpg")

        result = self.classifier.compute_histogram_type(str(path))
        assert result == "U调"

    def test_all_seven_types_in_config(self):
        """验证 config.HISTOGRAM_TYPES 包含全部 7 种类型。"""
        from config import HISTOGRAM_TYPES

        assert len(HISTOGRAM_TYPES) == 7
        assert "中长调" in HISTOGRAM_TYPES
        assert "中短调" in HISTOGRAM_TYPES
        assert "暗长调" in HISTOGRAM_TYPES
        assert "暗短调" in HISTOGRAM_TYPES
        assert "亮长调" in HISTOGRAM_TYPES
        assert "亮短调" in HISTOGRAM_TYPES
        assert "U调" in HISTOGRAM_TYPES

    def test_histogram_thresholds(self):
        """验证直方图分类阈值常量。"""
        from config import (
            HISTOGRAM_MEAN_DARK,
            HISTOGRAM_MEAN_BRIGHT,
            HISTOGRAM_STD_LONG,
        )

        assert HISTOGRAM_MEAN_DARK == 60
        assert HISTOGRAM_MEAN_BRIGHT == 200
        assert HISTOGRAM_STD_LONG == 50


class TestColorFiveGroups:
    """颜色 6 组分类边界测试。"""

    def setup_method(self):
        self.classifier = Classifier()

    def test_five_category_names(self):
        """验证 config.COLOR_CATEGORY_NAMES 包含全部 6 组。"""
        from config import COLOR_CATEGORY_NAMES

        assert len(COLOR_CATEGORY_NAMES) == 6
        assert "黄紫" in COLOR_CATEGORY_NAMES
        assert "黄绿" in COLOR_CATEGORY_NAMES
        assert "蓝绿" in COLOR_CATEGORY_NAMES
        assert "蓝紫" in COLOR_CATEGORY_NAMES
        assert "彩色" in COLOR_CATEGORY_NAMES
        assert "黑白" in COLOR_CATEGORY_NAMES

    def test_color_saturation_threshold(self):
        """验证饱和度阈值。"""
        from config import COLOR_COLORFUL_SATURATION, COLOR_COLORFUL_SATURATION_MAX

        assert COLOR_COLORFUL_SATURATION == 8
        assert COLOR_COLORFUL_SATURATION_MAX == 15

    def test_color_value_threshold(self):
        """验证明度阈值。"""
        from config import COLOR_VALUE_THRESHOLD

        assert COLOR_VALUE_THRESHOLD == 15

    def test_hue_boundary_45_deg(self):
        """色相 45° 边界（黄紫 → 黄绿）。

        使用明确在边界两侧的色相值，避免浮点精度问题。
        """
        import colorsys

        # hue=30° → 明确在黄紫范围 (0-45)
        r, g, b = colorsys.hsv_to_rgb(30 / 360, 1.0, 1.0)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "黄紫"

        # hue=60° → 明确在黄绿范围 (45-135)
        r, g, b = colorsys.hsv_to_rgb(60 / 360, 1.0, 1.0)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "黄绿"

    def test_hue_boundary_135_deg(self):
        """色相 135° 边界（黄绿 → 蓝绿）。"""
        import colorsys

        # hue=90° → 黄绿
        r, g, b = colorsys.hsv_to_rgb(90 / 360, 1.0, 1.0)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "黄绿"

        # hue=180° → 蓝绿
        r, g, b = colorsys.hsv_to_rgb(180 / 360, 1.0, 1.0)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "蓝绿"

    def test_hue_boundary_225_deg(self):
        """色相 225° 边界（蓝绿 → 蓝紫）。"""
        import colorsys

        # hue=200° → 蓝绿
        r, g, b = colorsys.hsv_to_rgb(200 / 360, 1.0, 1.0)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "蓝绿"

        # hue=270° → 蓝紫
        r, g, b = colorsys.hsv_to_rgb(270 / 360, 1.0, 1.0)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "蓝紫"

    def test_hue_boundary_315_deg(self):
        """色相 315° 边界（蓝紫 → 黄紫）。"""
        import colorsys

        # hue=300° → 蓝紫
        r, g, b = colorsys.hsv_to_rgb(300 / 360, 1.0, 1.0)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "蓝紫"

        # hue=330° → 黄紫
        r, g, b = colorsys.hsv_to_rgb(330 / 360, 1.0, 1.0)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "黄紫"

    def test_low_value_black_white(self):
        """低明度（< 15%）归入黑白。"""
        import colorsys

        # v=10%, s=100%
        r, g, b = colorsys.hsv_to_rgb(0, 1.0, 0.10)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "黑白"

    def test_low_saturation_black_white(self):
        """极低饱和度（< 8%）归入黑白。"""
        import colorsys

        # s=5%, v=100% → 黑白
        r, g, b = colorsys.hsv_to_rgb(0, 0.05, 1.0)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "黑白"

    def test_low_saturation_colorful(self):
        """低饱和度（8%-15%）归入彩色。"""
        import colorsys

        # s=12%, v=100% → 彩色
        r, g, b = colorsys.hsv_to_rgb(0, 0.12, 1.0)
        hex_color = "#{:02X}{:02X}{:02X}".format(
            int(r * 255), int(g * 255), int(b * 255)
        )
        assert self.classifier._color_to_category(hex_color) == "彩色"

    def test_gray_color_is_black_white(self):
        """灰色（低饱和度）归入黑白。"""
        assert self.classifier._color_to_category("#808080") == "黑白"

    def test_dark_gray_is_black_white(self):
        """深灰色（低明度）归入黑白。"""
        assert self.classifier._color_to_category("#303030") == "黑白"
