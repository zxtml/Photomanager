"""测试 EXIFParser (core/exif_parser.py)。

测试 EXIF 解析正确性（有EXIF/无EXIF的图片）、各字段提取。
"""

import pytest

from core.exif_parser import EXIFParser
from database.models import EXIFData


class TestEXIFParser:
    """EXIFParser 测试。"""

    def test_parse_no_exif_returns_empty(self, sample_jpg):
        """测试无 EXIF 图片返回空 EXIFData。

        V4 变更：无 EXIF 时间时回退到文件创建时间，
        因此 shoot_time 不再为 None，但其他 EXIF 字段仍应为 None。
        """
        parser = EXIFParser()
        result = parser.parse(str(sample_jpg))

        assert isinstance(result, EXIFData)
        assert result.iso is None
        assert result.aperture is None
        assert result.shutter_speed is None
        assert result.focal_length is None
        assert result.lens_model is None
        assert result.camera_model is None
        # shoot_time 回退到文件创建时间，应为有效 ISO 字符串
        assert result.shoot_time is not None
        assert isinstance(result.shoot_time, str)

    def test_parse_with_exif(self, jpg_with_exif):
        """测试有 EXIF 信息的图片解析。"""
        parser = EXIFParser()
        result = parser.parse(str(jpg_with_exif))

        assert isinstance(result, EXIFData)
        # 至少应该提取到部分字段（取决于 ExifRead 或 Pillow 哪个生效）
        # 由于测试图片写入了 Model, DateTimeOriginal 等，至少 camera_model 或 shoot_time 应有值
        has_data = any([
            result.iso, result.aperture, result.shutter_speed,
            result.focal_length, result.lens_model, result.camera_model,
            result.shoot_time,
        ])
        assert has_data, "至少应提取到部分 EXIF 字段"

    def test_parse_nonexistent_file(self):
        """测试解析不存在的文件返回空 EXIFData。"""
        parser = EXIFParser()
        result = parser.parse("/nonexistent/file.jpg")

        assert isinstance(result, EXIFData)
        assert result.iso is None

    def test_parse_corrupted_file(self, tmp_path):
        """测试解析损坏的图片文件返回空 EXIFData。"""
        bad_file = tmp_path / "corrupted.jpg"
        bad_file.write_bytes(b"not a real image file")

        parser = EXIFParser()
        result = parser.parse(str(bad_file))

        assert isinstance(result, EXIFData)

    def test_parse_png_without_exif(self, sample_png):
        """测试 PNG 图片（通常无 EXIF）解析。"""
        parser = EXIFParser()
        result = parser.parse(str(sample_png))

        assert isinstance(result, EXIFData)


class TestEXIFFormatters:
    """EXIF 格式化辅助方法测试。"""

    def setup_method(self):
        self.parser = EXIFParser()

    def test_format_iso_normal(self):
        """测试 ISO 格式化 - 正常值。"""
        assert self.parser._format_iso("400") == "400"
        assert self.parser._format_iso("100") == "100"

    def test_format_iso_brackets(self):
        """测试 ISO 格式化 - ExifRead 括号格式。"""
        assert self.parser._format_iso("[400]") == "400"

    def test_format_iso_none(self):
        """测试 ISO 格式化 - None 返回 None。"""
        assert self.parser._format_iso(None) is None
        assert self.parser._format_iso("") is None

    def test_format_iso_non_numeric(self):
        """测试 ISO 格式化 - 非数字返回原值。"""
        result = self.parser._format_iso("auto")
        assert result == "auto"

    def test_format_aperture_fraction(self):
        """测试光圈格式化 - 分数格式。"""
        result = self.parser._format_aperture("28/10")
        assert result == "f/2.8"

    def test_format_aperture_decimal(self):
        """测试光圈格式化 - 小数格式。"""
        result = self.parser._format_aperture("2.8")
        assert result == "f/2.8"

    def test_format_aperture_none(self):
        """测试光圈格式化 - None 返回 None。"""
        assert self.parser._format_aperture(None) is None

    def test_format_aperture_zero(self):
        """测试光圈格式化 - 零值返回 None。"""
        result = self.parser._format_aperture("0")
        assert result is None

    def test_format_shutter_fraction(self):
        """测试快门格式化 - 分数格式。"""
        result = self.parser._format_shutter("1/250")
        assert result == "1/250s"

    def test_format_shutter_decimal_below_one(self):
        """测试快门格式化 - 小于1的小数转分数。"""
        result = self.parser._format_shutter("0.004")
        assert result is not None
        assert "s" in result

    def test_format_shutter_above_one(self):
        """测试快门格式化 - 大于1的值。"""
        result = self.parser._format_shutter("2")
        assert result == "2s"

    def test_format_shutter_none(self):
        """测试快门格式化 - None 返回 None。"""
        assert self.parser._format_shutter(None) is None

    def test_format_focal_length_normal(self):
        """测试焦距格式化 - 正常值。"""
        result = self.parser._format_focal_length("50")
        assert result == "50mm"

    def test_format_focal_length_fraction(self):
        """测试焦距格式化 - 分数格式。"""
        result = self.parser._format_focal_length("500/10")
        assert result == "50mm"

    def test_format_focal_length_with_mm(self):
        """测试焦距格式化 - 带mm后缀。"""
        result = self.parser._format_focal_length("50mm")
        assert result == "50mm"

    def test_format_focal_length_none(self):
        """测试焦距格式化 - None 返回 None。"""
        assert self.parser._format_focal_length(None) is None

    def test_format_datetime_exif_format(self):
        """测试日期时间格式化 - EXIF 格式。"""
        result = self.parser._format_datetime("2024:01:15 14:30:00")
        assert result is not None
        assert "2024" in result

    def test_format_datetime_none(self):
        """测试日期时间格式化 - None 返回 None。"""
        assert self.parser._format_datetime(None) is None

    def test_format_datetime_iso_format(self):
        """测试日期时间格式化 - 已是 ISO 格式。"""
        result = self.parser._format_datetime("2024-01-15T14:30:00")
        assert result is not None
        assert "2024" in result
