"""测试 Relinker (core/relinker.py)。

测试缺失检测、哈希搜索重链。
"""

from pathlib import Path

import pytest

from core.relinker import Relinker
from database.db_manager import DatabaseManager
from database.models import ImageRecord


class TestRelinkerCheckMissing:
    """缺失检测测试。"""

    def test_check_missing_finds_missing(self, db_manager, tmp_path):
        """测试检测到缺失文件。"""
        # 存在的文件
        existing = tmp_path / "exists.jpg"
        existing.write_bytes(b"fake jpg")

        # 插入两条记录：一条路径存在，一条不存在
        db_manager.insert_image(ImageRecord(
            path=str(existing), filename="exists.jpg", file_hash="h1"
        ))
        db_manager.insert_image(ImageRecord(
            path="/nonexistent/missing.jpg", filename="missing.jpg", file_hash="h2"
        ))

        relinker = Relinker(db_manager)
        missing = relinker.check_missing()

        assert len(missing) == 1
        assert missing[0].path == "/nonexistent/missing.jpg"

    def test_check_missing_no_missing(self, db_manager, tmp_path):
        """测试所有文件存在时返回空列表。"""
        existing = tmp_path / "ok.jpg"
        existing.write_bytes(b"data")
        db_manager.insert_image(ImageRecord(
            path=str(existing), filename="ok.jpg", file_hash="ok"
        ))

        relinker = Relinker(db_manager)
        missing = relinker.check_missing()
        assert missing == []

    def test_check_missing_empty_db(self, db_manager):
        """测试空数据库返回空列表。"""
        relinker = Relinker(db_manager)
        missing = relinker.check_missing()
        assert missing == []


class TestRelinkerRelink:
    """哈希搜索重链测试。"""

    def test_relink_finds_moved_file(self, db_manager, tmp_path):
        """测试重链找到移动后的文件。"""
        # 创建图片文件在新位置
        new_dir = tmp_path / "new_location"
        new_dir.mkdir()
        img_file = new_dir / "moved.jpg"

        from PIL import Image
        img = Image.new("RGB", (50, 50), color=(100, 150, 200))
        img.save(str(img_file), "JPEG")
        img.close()

        # 计算哈希
        from core.hash_calculator import HashCalculator
        file_hash = HashCalculator.calculate(str(img_file))

        # 插入旧路径记录（文件已不在旧位置）
        old_path = str(tmp_path / "old_location" / "moved.jpg")
        db_manager.insert_image(ImageRecord(
            path=old_path,
            filename="moved.jpg",
            file_hash=file_hash,
        ))

        relinker = Relinker(db_manager)
        missing = relinker.check_missing()
        assert len(missing) == 1

        result = relinker.relink(missing, [str(new_dir)])

        assert result.total_checked == 1
        assert result.fixed == 1
        assert result.still_missing == 0

        # 验证数据库中路径已更新
        updated = db_manager.get_image_by_hash(file_hash)
        assert updated is not None
        assert updated.path == str(img_file.resolve())

    def test_relink_no_match(self, db_manager, tmp_path):
        """测试搜索目录中无匹配文件。"""
        search_dir = tmp_path / "search"
        search_dir.mkdir()

        db_manager.insert_image(ImageRecord(
            path="/nonexistent/notfound.jpg",
            filename="notfound.jpg",
            file_hash="nonexistent_hash_12345",
        ))

        relinker = Relinker(db_manager)
        missing = relinker.check_missing()
        result = relinker.relink(missing, [str(search_dir)])

        assert result.total_checked == 1
        assert result.fixed == 0
        assert result.still_missing == 1

    def test_relink_empty_missing_list(self, db_manager):
        """测试空缺失列表返回空结果。"""
        relinker = Relinker(db_manager)
        result = relinker.relink([], ["/some/dir"])

        assert result.total_checked == 0
        assert result.fixed == 0
        assert result.still_missing == 0

    def test_relink_no_hash_records(self, db_manager):
        """测试缺失文件无哈希值时无法重链。"""
        db_manager.insert_image(ImageRecord(
            path="/nonexistent/no_hash.jpg",
            filename="no_hash.jpg",
            file_hash=None,
        ))

        relinker = Relinker(db_manager)
        missing = relinker.check_missing()
        result = relinker.relink(missing, ["/some/dir"])

        assert result.total_checked == 1
        assert result.fixed == 0
        assert result.still_missing == 1
        assert len(result.errors) > 0

    def test_relink_nonexistent_search_dir(self, db_manager):
        """测试搜索目录不存在时跳过。"""
        db_manager.insert_image(ImageRecord(
            path="/nonexistent/test.jpg",
            filename="test.jpg",
            file_hash="test_hash_12345",
        ))

        relinker = Relinker(db_manager)
        missing = relinker.check_missing()
        result = relinker.relink(missing, ["/nonexistent/search/dir"])

        assert result.fixed == 0
        assert result.still_missing == 1

    def test_relink_cancelled(self, db_manager, tmp_path):
        """测试取消回调中断搜索。"""
        search_dir = tmp_path / "search"
        search_dir.mkdir()

        db_manager.insert_image(ImageRecord(
            path="/nonexistent/cancel.jpg",
            filename="cancel.jpg",
            file_hash="cancel_hash",
        ))

        relinker = Relinker(db_manager)
        missing = relinker.check_missing()

        # is_cancelled 始终返回 True
        result = relinker.relink(missing, [str(search_dir)], is_cancelled=lambda: True)

        assert result.fixed == 0
        assert any("取消" in e for e in result.errors)

    def test_relink_fixed_records_populated(self, db_manager, tmp_path):
        """测试重链成功后 fixed_records 被填充。"""
        new_dir = tmp_path / "found"
        new_dir.mkdir()
        img_file = new_dir / "found.jpg"

        from PIL import Image
        img = Image.new("RGB", (50, 50), color=(200, 100, 50))
        img.save(str(img_file), "JPEG")
        img.close()

        from core.hash_calculator import HashCalculator
        file_hash = HashCalculator.calculate(str(img_file))

        old_path = str(tmp_path / "lost" / "found.jpg")
        db_manager.insert_image(ImageRecord(
            path=old_path,
            filename="found.jpg",
            file_hash=file_hash,
        ))

        relinker = Relinker(db_manager)
        missing = relinker.check_missing()
        result = relinker.relink(missing, [str(new_dir)])

        assert len(result.fixed_records) == 1
        record = result.fixed_records[0]
        assert record["old_path"] == old_path
        assert record["new_path"] == str(img_file.resolve())
        assert record["file_hash"] == file_hash

    def test_relink_missing_records_populated(self, db_manager, tmp_path):
        """测试未匹配的 missing_records 被填充。"""
        search_dir = tmp_path / "empty_search"
        search_dir.mkdir()

        db_manager.insert_image(ImageRecord(
            path="/nonexistent/unmatched.jpg",
            filename="unmatched.jpg",
            file_hash="unmatched_hash",
        ))

        relinker = Relinker(db_manager)
        missing = relinker.check_missing()
        result = relinker.relink(missing, [str(search_dir)])

        assert len(result.missing_records) == 1
        assert result.missing_records[0]["file_hash"] == "unmatched_hash"
