"""测试 ShowcaseGenerator (core/showcase_generator.py)。

测试参数展示图生成。
"""

from pathlib import Path

import pytest

from core.showcase_config import ShowcaseConfig
from core.showcase_generator import ShowcaseGenerator
from database.models import ImageRecord


class TestShowcaseGenerator:
    """ShowcaseGenerator 测试。"""

    def test_generate_creates_output(self, sample_jpg, tmp_path):
        """测试生成展示图创建输出文件。"""
        record = ImageRecord(
            iso="400",
            aperture="f/2.8",
            shutter_speed="1/250s",
            focal_length="50mm",
            lens_model="Canon EF 50mm",
            camera_model="Canon EOS R6",
        )
        output_path = tmp_path / "output" / "showcase.jpg"

        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path))

        assert result is not None
        assert Path(result).exists()
        assert Path(result) == output_path

    def test_generate_output_dimensions(self, sample_jpg, tmp_path):
        """测试输出图片尺寸为画布尺寸。"""
        record = ImageRecord(iso="200", aperture="f/4.0")
        output_path = tmp_path / "showcase_dim.jpg"

        config = ShowcaseConfig(aspect_ratio="1:1", resolution="720x720")
        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path), config)

        assert result is not None

        from PIL import Image
        output = Image.open(str(output_path))

        out_w, out_h = output.size

        # 输出尺寸应等于画布配置的分辨率
        assert out_w == 720
        assert out_h == 720

        output.close()

    def test_generate_no_exif(self, sample_jpg, tmp_path):
        """测试无 EXIF 信息时生成展示图。"""
        record = ImageRecord()
        output_path = tmp_path / "no_exif.jpg"

        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path))

        assert result is not None
        assert Path(result).exists()

    def test_generate_nonexistent_input(self, tmp_path):
        """测试输入文件不存在返回 None。"""
        record = ImageRecord(iso="400")
        output_path = tmp_path / "out.jpg"

        gen = ShowcaseGenerator()
        result = gen.generate(record, "/nonexistent/input.jpg", str(output_path))

        assert result is None

    def test_generate_creates_output_dir(self, sample_jpg, tmp_path):
        """测试自动创建输出目录。"""
        record = ImageRecord(iso="100")
        output_path = tmp_path / "deep" / "nested" / "dir" / "out.jpg"

        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path))

        assert result is not None
        assert output_path.exists()

    def test_generate_with_default_config(self, sample_jpg, tmp_path):
        """测试使用默认配置（config=None）生成展示图。"""
        record = ImageRecord(iso="400", aperture="f/2.8")
        output_path = tmp_path / "default_config.jpg"

        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path), config=None)

        assert result is not None
        assert Path(result).exists()

    def test_generate_png_format(self, sample_jpg, tmp_path):
        """测试 PNG 格式输出。"""
        record = ImageRecord(iso="100")
        output_path = tmp_path / "output.png"

        config = ShowcaseConfig(output_format="PNG", resolution="720x720")
        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path), config)

        assert result is not None
        assert Path(result).exists()

    def test_format_params_text_full(self):
        """测试完整参数文字格式化（管道符分隔）。"""
        gen = ShowcaseGenerator()
        record = ImageRecord(
            iso="400",
            aperture="f/2.8",
            shutter_speed="1/250s",
            focal_length="50mm",
            lens_model="Canon EF 50mm",
            camera_model="Canon EOS R6",
        )
        text = gen._format_params_text(record)

        assert "ISO 400" in text
        assert "f/2.8" in text
        assert "1/250s" in text
        assert "50mm" in text
        assert "Canon EF 50mm" in text
        assert "Canon EOS R6" in text
        # 验证管道符分隔
        assert " | " in text

    def test_format_params_text_partial(self):
        """测试部分参数文字格式化。"""
        gen = ShowcaseGenerator()
        record = ImageRecord(iso="200", aperture="f/4.0")
        text = gen._format_params_text(record)

        assert "ISO 200" in text
        assert "f/4.0" in text
        assert "1/250s" not in text

    def test_format_params_text_empty(self):
        """测试无参数时返回默认文字。"""
        gen = ShowcaseGenerator()
        record = ImageRecord()
        text = gen._format_params_text(record)

        assert text == "无 EXIF 信息"

    def test_load_font_returns_object(self):
        """测试字体加载返回有效对象。"""
        gen = ShowcaseGenerator()
        font = gen._load_font(16)
        assert font is not None

    def test_load_font_with_family(self):
        """测试带字体族名称的字体加载。"""
        gen = ShowcaseGenerator()
        font = gen._load_font(16, "Microsoft YaHei")
        assert font is not None

    def test_hex_to_rgba_valid(self):
        """测试合法 HEX 转 RGBA。"""
        gen = ShowcaseGenerator()
        assert gen._hex_to_rgba("#FF5733") == (255, 87, 51, 255)
        assert gen._hex_to_rgba("#000000") == (0, 0, 0, 255)
        assert gen._hex_to_rgba("#FFFFFF") == (255, 255, 255, 255)

    def test_hex_to_rgba_with_alpha(self):
        """测试带透明度的 HEX 转 RGBA。"""
        gen = ShowcaseGenerator()
        assert gen._hex_to_rgba("#FF5733", 128) == (255, 87, 51, 128)

    def test_hex_to_rgba_short_hex(self):
        """测试 3 位 HEX 转 RGBA。"""
        gen = ShowcaseGenerator()
        assert gen._hex_to_rgba("#F00") == (255, 0, 0, 255)

    def test_hex_to_rgba_invalid_returns_default(self):
        """测试无效 HEX 返回默认色值。"""
        gen = ShowcaseGenerator()
        result = gen._hex_to_rgba("invalid")
        assert result == (245, 240, 230, 255)

    def test_hex_to_rgba_without_hash(self):
        """测试不带 # 的 HEX。"""
        gen = ShowcaseGenerator()
        assert gen._hex_to_rgba("FF5733") == (255, 87, 51, 255)

    def test_generate_with_custom_bg_color(self, sample_jpg, tmp_path):
        """测试自定义背景色生成。"""
        record = ImageRecord(iso="400")
        output_path = tmp_path / "custom_bg.jpg"
        config = ShowcaseConfig(
            bg_color="#FF0000",
            resolution="720x720",
        )
        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path), config)
        assert result is not None
        assert Path(result).exists()

    def test_generate_with_image_background(self, sample_jpg, tmp_path):
        """测试图片背景生成。"""
        # 创建背景图片
        from PIL import Image as PILImage
        bg_img = PILImage.new("RGB", (100, 100), color=(0, 255, 0))
        bg_path = tmp_path / "bg.jpg"
        bg_img.save(str(bg_path), "JPEG")
        bg_img.close()

        record = ImageRecord(iso="400")
        output_path = tmp_path / "image_bg.jpg"
        config = ShowcaseConfig(
            bg_type="image",
            bg_image_path=str(bg_path),
            resolution="720x720",
        )
        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path), config)
        assert result is not None
        assert Path(result).exists()

    def test_generate_image_bg_fallback_to_color(self, sample_jpg, tmp_path):
        """图片背景加载失败时回退到纯色背景。"""
        record = ImageRecord(iso="400")
        output_path = tmp_path / "fallback_bg.jpg"
        config = ShowcaseConfig(
            bg_type="image",
            bg_image_path="/nonexistent/bg.jpg",
            bg_color="#CCCCCC",
            resolution="720x720",
        )
        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path), config)
        assert result is not None
        assert Path(result).exists()

    def test_generate_4k_resolution(self, sample_jpg, tmp_path):
        """测试 4K 分辨率输出。"""
        record = ImageRecord(iso="100")
        output_path = tmp_path / "4k_output.jpg"
        config = ShowcaseConfig(resolution="3840x2160")
        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path), config)
        assert result is not None

        from PIL import Image
        output = Image.open(str(output_path))
        assert output.size == (3840, 2160)
        output.close()

    def test_generate_16_9_aspect_ratio(self, sample_jpg, tmp_path):
        """测试 16:9 画布比例。"""
        record = ImageRecord(iso="100")
        output_path = tmp_path / "aspect_16_9.jpg"
        config = ShowcaseConfig(aspect_ratio="16:9", resolution="1920x1080")
        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path), config)
        assert result is not None

        from PIL import Image
        output = Image.open(str(output_path))
        w, h = output.size
        # 16:9 比例验证
        assert abs(w / h - 16 / 9) < 0.01
        output.close()

    def test_generate_jpeg_quality(self, sample_jpg, tmp_path):
        """测试 JPEG 格式输出。"""
        record = ImageRecord(iso="100")
        output_path = tmp_path / "quality.jpg"
        config = ShowcaseConfig(output_format="JPEG", resolution="720x720")
        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path), config)
        assert result is not None
        # 文件应以 .jpg 扩展名
        assert str(output_path).endswith(".jpg")

    def test_generate_unknown_format_defaults_jpeg(self, sample_jpg, tmp_path):
        """未知格式默认保存为 JPEG。"""
        record = ImageRecord(iso="100")
        output_path = tmp_path / "unknown_fmt.jpg"
        config = ShowcaseConfig(output_format="WEBP", resolution="720x720")
        gen = ShowcaseGenerator()
        result = gen.generate(record, str(sample_jpg), str(output_path), config)
        assert result is not None
        assert Path(result).exists()

    def test_format_params_text_order(self):
        """测试参数文字顺序：ISO | 光圈 | 快门 | 焦距 | 镜头 | 相机。"""
        gen = ShowcaseGenerator()
        record = ImageRecord(
            iso="400",
            aperture="f/2.8",
            shutter_speed="1/250s",
            focal_length="50mm",
            lens_model="Canon EF 50mm",
            camera_model="Canon EOS R6",
        )
        text = gen._format_params_text(record)
        parts = text.split(" | ")
        assert parts[0] == "ISO 400"
        assert parts[1] == "f/2.8"
        assert parts[2] == "1/250s"
        assert parts[3] == "50mm"
        assert parts[4] == "Canon EF 50mm"
        assert parts[5] == "Canon EOS R6"
