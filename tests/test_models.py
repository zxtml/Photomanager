"""测试数据模型 (database/models.py)。

测试所有 @dataclass 模型的创建、字段默认值、序列化。
"""

from database.models import (
    EXIFData,
    ImageRecord,
    RelinkResult,
    ScanHistory,
    ScanResult,
    Tag,
    VirtualFolder,
)


class TestImageRecord:
    """ImageRecord 模型测试。"""

    def test_default_values(self):
        """测试默认值：id=None, path='', is_favorite=False 等。"""
        record = ImageRecord()
        assert record.id is None
        assert record.path == ""
        assert record.filename == ""
        assert record.file_size == 0
        assert record.file_hash is None
        assert record.modified_time is None
        assert record.iso is None
        assert record.aperture is None
        assert record.shutter_speed is None
        assert record.focal_length is None
        assert record.lens_model is None
        assert record.camera_model is None
        assert record.shoot_time is None
        assert record.width is None
        assert record.height is None
        assert record.dominant_color is None
        assert record.histogram_type is None
        assert record.is_favorite is False

    def test_custom_values(self):
        """测试自定义字段值。"""
        record = ImageRecord(
            id=1,
            path="/photos/test.jpg",
            filename="test.jpg",
            file_size=102400,
            file_hash="abc123def456",
            iso="400",
            aperture="f/2.8",
            shutter_speed="1/250s",
            focal_length="50mm",
            lens_model="Canon EF 50mm",
            camera_model="Canon EOS R6",
            shoot_time="2024-01-15T14:30:00",
            width=1920,
            height=1080,
            dominant_color="#FF5733",
            histogram_type="高对比度",
            is_favorite=True,
        )
        assert record.id == 1
        assert record.path == "/photos/test.jpg"
        assert record.filename == "test.jpg"
        assert record.file_size == 102400
        assert record.file_hash == "abc123def456"
        assert record.iso == "400"
        assert record.aperture == "f/2.8"
        assert record.shutter_speed == "1/250s"
        assert record.focal_length == "50mm"
        assert record.lens_model == "Canon EF 50mm"
        assert record.camera_model == "Canon EOS R6"
        assert record.shoot_time == "2024-01-15T14:30:00"
        assert record.width == 1920
        assert record.height == 1080
        assert record.dominant_color == "#FF5733"
        assert record.histogram_type == "高对比度"
        assert record.is_favorite is True

    def test_partial_values(self):
        """测试部分字段赋值。"""
        record = ImageRecord(path="/a.jpg", filename="a.jpg", file_size=500)
        assert record.path == "/a.jpg"
        assert record.filename == "a.jpg"
        assert record.file_size == 500
        assert record.id is None
        assert record.is_favorite is False


class TestTag:
    """Tag 模型测试。"""

    def test_default_values(self):
        tag = Tag()
        assert tag.id is None
        assert tag.name == ""
        assert tag.is_custom is False

    def test_custom_values(self):
        tag = Tag(id=1, name="风景", is_custom=True)
        assert tag.id == 1
        assert tag.name == "风景"
        assert tag.is_custom is True


class TestVirtualFolder:
    """VirtualFolder 模型测试。"""

    def test_default_values(self):
        folder = VirtualFolder()
        assert folder.id is None
        assert folder.name == ""
        assert folder.type == "custom"

    def test_custom_values(self):
        folder = VirtualFolder(id=1, name="收藏夹", type="smart")
        assert folder.id == 1
        assert folder.name == "收藏夹"
        assert folder.type == "smart"


class TestScanHistory:
    """ScanHistory 模型测试。"""

    def test_default_values(self):
        history = ScanHistory()
        assert history.id is None
        assert history.path == ""
        assert history.scan_time is None
        assert history.status == ""
        assert history.file_count == 0

    def test_custom_values(self):
        history = ScanHistory(
            id=1,
            path="/photos",
            scan_time="2024-01-15T14:30:00",
            status="completed",
            file_count=100,
        )
        assert history.id == 1
        assert history.path == "/photos"
        assert history.scan_time == "2024-01-15T14:30:00"
        assert history.status == "completed"
        assert history.file_count == 100


class TestEXIFData:
    """EXIFData 模型测试。"""

    def test_default_values(self):
        data = EXIFData()
        assert data.iso is None
        assert data.aperture is None
        assert data.shutter_speed is None
        assert data.focal_length is None
        assert data.lens_model is None
        assert data.camera_model is None
        assert data.shoot_time is None

    def test_custom_values(self):
        data = EXIFData(
            iso="400",
            aperture="f/2.8",
            shutter_speed="1/250s",
            focal_length="50mm",
            lens_model="Canon EF 50mm",
            camera_model="Canon EOS R6",
            shoot_time="2024-01-15T14:30:00",
        )
        assert data.iso == "400"
        assert data.aperture == "f/2.8"
        assert data.shutter_speed == "1/250s"
        assert data.focal_length == "50mm"
        assert data.lens_model == "Canon EF 50mm"
        assert data.camera_model == "Canon EOS R6"
        assert data.shoot_time == "2024-01-15T14:30:00"


class TestScanResult:
    """ScanResult 模型测试。"""

    def test_default_values(self):
        result = ScanResult()
        assert result.total_files == 0
        assert result.new_files == 0
        assert result.updated_files == 0
        assert result.skipped_files == 0
        assert result.errors == []

    def test_errors_is_new_list_each_time(self):
        """确保 errors 默认值不是共享的可变对象。"""
        r1 = ScanResult()
        r2 = ScanResult()
        r1.errors.append("error1")
        assert r2.errors == []
        assert r1.errors == ["error1"]


class TestRelinkResult:
    """RelinkResult 模型测试。"""

    def test_default_values(self):
        result = RelinkResult()
        assert result.total_checked == 0
        assert result.fixed == 0
        assert result.still_missing == 0
        assert result.errors == []
        assert result.fixed_records == []
        assert result.missing_records == []

    def test_lists_are_independent(self):
        """确保 list 默认值不是共享的可变对象。"""
        r1 = RelinkResult()
        r2 = RelinkResult()
        r1.errors.append("e")
        r1.fixed_records.append({"id": 1})
        r1.missing_records.append({"id": 2})
        assert r2.errors == []
        assert r2.fixed_records == []
        assert r2.missing_records == []
