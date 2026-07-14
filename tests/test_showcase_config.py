"""测试 ShowcaseConfig (core/showcase_config.py)。

测试默认值、自定义值、分辨率解析、缩放规则、
字典序列化/反序列化。
"""

import pytest

from config import (
    SHOWCASE_DEFAULT_ASPECT_RATIO,
    SHOWCASE_DEFAULT_BG_COLOR,
    SHOWCASE_DEFAULT_FONT,
    SHOWCASE_DEFAULT_FORMAT,
    SHOWCASE_DEFAULT_RESOLUTION,
)
from core.showcase_config import ShowcaseConfig


class TestShowcaseConfigDefaults:
    """ShowcaseConfig 默认值测试。"""

    def test_default_aspect_ratio(self):
        """默认画布比例应为 16:9。"""
        config = ShowcaseConfig()
        assert config.aspect_ratio == SHOWCASE_DEFAULT_ASPECT_RATIO
        assert config.aspect_ratio == "16:9"

    def test_default_resolution(self):
        """默认分辨率应为 4K (3840x2160)。"""
        config = ShowcaseConfig()
        assert config.resolution == SHOWCASE_DEFAULT_RESOLUTION
        assert config.resolution == "3840x2160"

    def test_default_bg_color(self):
        """默认背景色。"""
        config = ShowcaseConfig()
        assert config.bg_color == SHOWCASE_DEFAULT_BG_COLOR

    def test_default_bg_type(self):
        """默认背景类型为 color。"""
        config = ShowcaseConfig()
        assert config.bg_type == "color"

    def test_default_font(self):
        """默认字体族。"""
        config = ShowcaseConfig()
        assert config.font_family == SHOWCASE_DEFAULT_FONT

    def test_default_font_size(self):
        """默认字体大小为 0（自适应）。"""
        config = ShowcaseConfig()
        assert config.font_size == 0

    def test_default_output_format(self):
        """默认输出格式为 JPEG。"""
        config = ShowcaseConfig()
        assert config.output_format == SHOWCASE_DEFAULT_FORMAT


class TestShowcaseConfigCustom:
    """ShowcaseConfig 自定义值测试。"""

    def test_custom_aspect_ratio(self):
        """自定义画布比例。"""
        config = ShowcaseConfig(aspect_ratio="1:1")
        assert config.aspect_ratio == "1:1"

    def test_custom_resolution(self):
        """自定义分辨率。"""
        config = ShowcaseConfig(resolution="1920x1080")
        assert config.resolution == "1920x1080"

    def test_custom_bg_type_image(self):
        """自定义背景类型为 image。"""
        config = ShowcaseConfig(bg_type="image", bg_image_path="/path/to/bg.jpg")
        assert config.bg_type == "image"
        assert config.bg_image_path == "/path/to/bg.jpg"

    def test_custom_output_format_png(self):
        """自定义输出格式为 PNG。"""
        config = ShowcaseConfig(output_format="PNG")
        assert config.output_format == "PNG"


class TestGetResolutionTuple:
    """get_resolution_tuple 测试。"""

    def test_valid_resolution(self):
        """合法分辨率字符串解析。"""
        config = ShowcaseConfig(resolution="3840x2160")
        assert config.get_resolution_tuple() == (3840, 2160)

    def test_custom_resolution(self):
        """自定义分辨率解析。"""
        config = ShowcaseConfig(resolution="1920x1080")
        assert config.get_resolution_tuple() == (1920, 1080)

    def test_invalid_resolution_returns_default(self):
        """无效分辨率返回默认 4K。"""
        config = ShowcaseConfig(resolution="invalid")
        assert config.get_resolution_tuple() == (3840, 2160)

    def test_empty_resolution_returns_default(self):
        """空分辨率返回默认 4K。"""
        config = ShowcaseConfig(resolution="")
        assert config.get_resolution_tuple() == (3840, 2160)


class TestGetScaleRatio:
    """get_scale_ratio 缩放规则测试。"""

    def test_landscape_image_half_width(self):
        """横图（宽>=高）缩放到画布宽度的 1/2。"""
        config = ShowcaseConfig(resolution="3840x2160")
        # 横图：宽 2000, 高 1000
        ratio = config.get_scale_ratio(2000, 1000)
        # target_width = 3840 * 0.5 = 1920
        # ratio = 1920 / 2000 = 0.96
        assert ratio == pytest.approx(0.96, abs=0.01)

    def test_portrait_image_three_quarters_width(self):
        """竖图（宽<高）缩放到画布宽度的 3/4。"""
        config = ShowcaseConfig(resolution="3840x2160")
        # 竖图：宽 1000, 高 2000
        ratio = config.get_scale_ratio(1000, 2000)
        # target_width = 3840 * 0.75 = 2880
        # ratio = 2880 / 1000 = 2.88
        assert ratio == pytest.approx(2.88, abs=0.01)

    def test_square_image_uses_half(self):
        """正方形图（宽==高）使用横图规则（1/2）。"""
        config = ShowcaseConfig(resolution="3840x2160")
        ratio = config.get_scale_ratio(1000, 1000)
        # target_width = 3840 * 0.5 = 1920
        # ratio = 1920 / 1000 = 1.92
        assert ratio == pytest.approx(1.92, abs=0.01)

    def test_zero_width_returns_one(self):
        """宽度为 0 时返回 1.0（避免除零）。"""
        config = ShowcaseConfig(resolution="3840x2160")
        ratio = config.get_scale_ratio(0, 1000)
        assert ratio == 1.0

    def test_custom_resolution_scale(self):
        """自定义分辨率下缩放规则。"""
        config = ShowcaseConfig(resolution="1920x1080")
        # 横图 1000x500: target = 1920*0.5 = 960, ratio = 0.96
        ratio = config.get_scale_ratio(1000, 500)
        assert ratio == pytest.approx(0.96, abs=0.01)

    def test_very_large_landscape(self):
        """大尺寸横图缩放比例小于 1。"""
        config = ShowcaseConfig(resolution="3840x2160")
        # 8000x4000 横图: target = 1920, ratio = 0.24
        ratio = config.get_scale_ratio(8000, 4000)
        assert ratio == pytest.approx(0.24, abs=0.01)


class TestShowcaseConfigSerialization:
    """ShowcaseConfig 序列化/反序列化测试。"""

    def test_to_dict_contains_all_fields(self):
        """to_dict 应包含所有字段。"""
        config = ShowcaseConfig()
        d = config.to_dict()
        assert "aspect_ratio" in d
        assert "resolution" in d
        assert "bg_color" in d
        assert "bg_type" in d
        assert "bg_image_path" in d
        assert "font_family" in d
        assert "font_size" in d
        assert "output_format" in d
        assert "output_path" in d

    def test_from_dict_creates_config(self):
        """from_dict 应创建正确的 ShowcaseConfig。"""
        data = {
            "aspect_ratio": "4:3",
            "resolution": "2880x2160",
            "bg_color": "#ABCDEF",
            "bg_type": "image",
            "bg_image_path": "/bg.png",
            "font_family": "SimHei",
            "font_size": 24,
            "output_format": "PNG",
            "output_path": "/out.png",
        }
        config = ShowcaseConfig.from_dict(data)
        assert config.aspect_ratio == "4:3"
        assert config.resolution == "2880x2160"
        assert config.bg_color == "#ABCDEF"
        assert config.bg_type == "image"
        assert config.bg_image_path == "/bg.png"
        assert config.font_family == "SimHei"
        assert config.font_size == 24
        assert config.output_format == "PNG"
        assert config.output_path == "/out.png"

    def test_from_dict_partial_uses_defaults(self):
        """from_dict 部分字段缺失时使用默认值。"""
        config = ShowcaseConfig.from_dict({})
        assert config.aspect_ratio == SHOWCASE_DEFAULT_ASPECT_RATIO
        assert config.resolution == SHOWCASE_DEFAULT_RESOLUTION
        assert config.bg_type == "color"

    def test_roundtrip_serialization(self):
        """to_dict → from_dict 往返序列化保持一致。"""
        original = ShowcaseConfig(
            aspect_ratio="9:16",
            resolution="2160x3840",
            bg_color="#123456",
            bg_type="image",
            bg_image_path="/bg.jpg",
            font_family="Arial",
            font_size=32,
            output_format="PNG",
            output_path="/out.png",
        )
        d = original.to_dict()
        restored = ShowcaseConfig.from_dict(d)
        assert restored.aspect_ratio == original.aspect_ratio
        assert restored.resolution == original.resolution
        assert restored.bg_color == original.bg_color
        assert restored.bg_type == original.bg_type
        assert restored.bg_image_path == original.bg_image_path
        assert restored.font_family == original.font_family
        assert restored.font_size == original.font_size
        assert restored.output_format == original.output_format
        assert restored.output_path == original.output_path
