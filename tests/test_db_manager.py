"""测试 DatabaseManager (database/db_manager.py)。

测试初始化建表、图片CRUD、批量插入、哈希/路径查询、
缺失文件查询、标签CRUD、虚拟文件夹CRUD、收藏功能、
搜索功能、扫描历史、线程安全。
"""

import os
import threading
from pathlib import Path

import pytest

from database.db_manager import DatabaseManager
from database.models import ImageRecord


# ── 初始化与建表 ──────────────────────────────────────────

class TestDatabaseInit:
    """数据库初始化与 Schema 测试。"""

    def test_init_creates_db_file(self, tmp_path):
        """测试初始化创建数据库文件。"""
        db_path = tmp_path / "test.db"
        manager = DatabaseManager(db_path)
        assert db_path.exists()
        manager.close()

    def test_all_tables_exist(self, db_manager):
        """测试所有 6 张表是否创建。"""
        cursor = db_manager.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = {row["name"] for row in cursor.fetchall()}
        expected = {"images", "tags", "image_tags", "virtual_folders",
                    "folder_images", "scan_history"}
        assert expected.issubset(tables)

    def test_indexes_exist(self, db_manager):
        """测试索引是否创建。"""
        cursor = db_manager.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' ORDER BY name"
        )
        indexes = {row["name"] for row in cursor.fetchall()}
        expected_indexes = {
            "idx_images_path", "idx_images_shoot_time",
            "idx_images_file_size", "idx_images_dominant_color",
            "idx_images_histogram_type", "idx_images_is_favorite",
            "idx_image_tags_tag_id", "idx_folder_images_folder_id",
        }
        assert expected_indexes.issubset(indexes)

    def test_wal_mode_enabled(self, db_manager):
        """测试 WAL 模式是否启用。"""
        cursor = db_manager.conn.execute("PRAGMA journal_mode")
        mode = cursor.fetchone()[0]
        assert mode.lower() == "wal"


# ── 图片 CRUD ─────────────────────────────────────────────

class TestImageCRUD:
    """图片记录 CRUD 测试。"""

    def test_insert_and_get_by_id(self, db_manager):
        """测试插入并按 ID 查询。"""
        record = ImageRecord(
            path="/photos/test.jpg",
            filename="test.jpg",
            file_size=102400,
            file_hash="hash001",
        )
        img_id = db_manager.insert_image(record)
        assert img_id is not None
        assert img_id > 0

        result = db_manager.get_image_by_id(img_id)
        assert result is not None
        assert result.path == "/photos/test.jpg"
        assert result.filename == "test.jpg"
        assert result.file_size == 102400
        assert result.file_hash == "hash001"
        assert result.is_favorite is False

    def test_insert_with_all_fields(self, db_manager):
        """测试插入包含所有字段的记录。"""
        record = ImageRecord(
            path="/photos/full.jpg",
            filename="full.jpg",
            file_size=204800,
            file_hash="hash_full",
            modified_time="2024-01-01T00:00:00",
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
        img_id = db_manager.insert_image(record)
        assert img_id is not None

        result = db_manager.get_image_by_id(img_id)
        assert result is not None
        assert result.iso == "400"
        assert result.aperture == "f/2.8"
        assert result.shutter_speed == "1/250s"
        assert result.focal_length == "50mm"
        assert result.lens_model == "Canon EF 50mm"
        assert result.camera_model == "Canon EOS R6"
        assert result.shoot_time == "2024-01-15T14:30:00"
        assert result.width == 1920
        assert result.height == 1080
        assert result.dominant_color == "#FF5733"
        assert result.histogram_type == "高对比度"
        assert result.is_favorite is True

    def test_insert_duplicate_hash_returns_none(self, db_manager):
        """测试重复哈希插入返回 None（UNIQUE 约束）。"""
        record1 = ImageRecord(
            path="/photos/a.jpg", filename="a.jpg", file_hash="dup_hash"
        )
        id1 = db_manager.insert_image(record1)
        assert id1 is not None

        record2 = ImageRecord(
            path="/photos/b.jpg", filename="b.jpg", file_hash="dup_hash"
        )
        id2 = db_manager.insert_image(record2)
        assert id2 is None

    def test_get_by_id_not_found(self, db_manager):
        """测试查询不存在的 ID 返回 None。"""
        result = db_manager.get_image_by_id(99999)
        assert result is None

    def test_get_by_hash(self, db_manager):
        """测试按哈希查询。"""
        record = ImageRecord(
            path="/photos/h.jpg", filename="h.jpg", file_hash="special_hash"
        )
        img_id = db_manager.insert_image(record)
        assert img_id is not None

        result = db_manager.get_image_by_hash("special_hash")
        assert result is not None
        assert result.id == img_id
        assert result.path == "/photos/h.jpg"

    def test_get_by_hash_not_found(self, db_manager):
        """测试查询不存在的哈希返回 None。"""
        result = db_manager.get_image_by_hash("nonexistent_hash")
        assert result is None

    def test_get_by_path(self, db_manager):
        """测试按路径查询。"""
        record = ImageRecord(
            path="/unique/path/img.jpg", filename="img.jpg", file_hash="path_hash"
        )
        img_id = db_manager.insert_image(record)
        assert img_id is not None

        result = db_manager.get_image_by_path("/unique/path/img.jpg")
        assert result is not None
        assert result.id == img_id

    def test_get_by_path_not_found(self, db_manager):
        """测试查询不存在的路径返回 None。"""
        result = db_manager.get_image_by_path("/nonexistent/path.jpg")
        assert result is None

    def test_get_all_images(self, db_manager):
        """测试获取所有图片。"""
        for i in range(5):
            record = ImageRecord(
                path=f"/photos/img{i}.jpg",
                filename=f"img{i}.jpg",
                file_hash=f"hash{i}",
            )
            db_manager.insert_image(record)

        all_images = db_manager.get_all_images()
        assert len(all_images) == 5

    def test_get_all_images_empty(self, db_manager):
        """测试空数据库获取所有图片返回空列表。"""
        assert db_manager.get_all_images() == []

    def test_update_image_path(self, db_manager):
        """测试更新图片路径。"""
        record = ImageRecord(
            path="/old/path.jpg", filename="path.jpg", file_hash="update_hash"
        )
        img_id = db_manager.insert_image(record)
        assert img_id is not None

        success = db_manager.update_image_path(img_id, "/new/path.jpg")
        assert success is True

        result = db_manager.get_image_by_id(img_id)
        assert result is not None
        assert result.path == "/new/path.jpg"
        assert result.filename == "path.jpg"

    def test_update_image_path_includes_filename(self, db_manager):
        """测试更新路径时自动提取文件名。"""
        record = ImageRecord(
            path="/old/old_name.jpg", filename="old_name.jpg", file_hash="fname_hash"
        )
        img_id = db_manager.insert_image(record)

        db_manager.update_image_path(img_id, "/new/new_name.jpg")
        result = db_manager.get_image_by_id(img_id)
        assert result.filename == "new_name.jpg"

    def test_update_image_fields(self, db_manager):
        """测试更新指定字段。"""
        record = ImageRecord(
            path="/photos/fields.jpg", filename="fields.jpg", file_hash="fields_hash"
        )
        img_id = db_manager.insert_image(record)

        success = db_manager.update_image_fields(img_id, {
            "dominant_color": "#ABCDEF",
            "histogram_type": "暗调",
            "width": 800,
            "height": 600,
        })
        assert success is True

        result = db_manager.get_image_by_id(img_id)
        assert result.dominant_color == "#ABCDEF"
        assert result.histogram_type == "暗调"
        assert result.width == 800
        assert result.height == 600

    def test_update_image_fields_empty_dict(self, db_manager):
        """测试空字典更新返回 True。"""
        record = ImageRecord(
            path="/photos/empty.jpg", filename="empty.jpg", file_hash="empty_hash"
        )
        img_id = db_manager.insert_image(record)
        success = db_manager.update_image_fields(img_id, {})
        assert success is True

    def test_delete_image(self, db_manager):
        """测试删除图片。"""
        record = ImageRecord(
            path="/photos/del.jpg", filename="del.jpg", file_hash="del_hash"
        )
        img_id = db_manager.insert_image(record)
        assert db_manager.get_image_by_id(img_id) is not None

        success = db_manager.delete_image(img_id)
        assert success is True
        assert db_manager.get_image_by_id(img_id) is None

    def test_delete_nonexistent_image(self, db_manager):
        """测试删除不存在的图片返回 True（DELETE 不报错）。"""
        success = db_manager.delete_image(99999)
        assert success is True

    def test_get_image_count(self, db_manager):
        """测试获取图片总数。"""
        assert db_manager.get_image_count() == 0
        for i in range(3):
            db_manager.insert_image(ImageRecord(
                path=f"/c/{i}.jpg", filename=f"{i}.jpg", file_hash=f"c{i}"
            ))
        assert db_manager.get_image_count() == 3


# ── 批量插入 ──────────────────────────────────────────────

class TestBatchInsert:
    """批量插入测试。"""

    def test_batch_insert(self, db_manager):
        """测试批量插入。"""
        records = [
            ImageRecord(path=f"/b/{i}.jpg", filename=f"{i}.jpg", file_hash=f"bh{i}")
            for i in range(10)
        ]
        count = db_manager.batch_insert_images(records)
        assert count == 10
        assert db_manager.get_image_count() == 10

    def test_batch_insert_empty(self, db_manager):
        """测试空列表批量插入返回 0。"""
        assert db_manager.batch_insert_images([]) == 0

    def test_batch_insert_with_duplicates(self, db_manager):
        """测试批量插入含重复哈希的记录。"""
        records = [
            ImageRecord(path="/b/a.jpg", filename="a.jpg", file_hash="dup_batch"),
            ImageRecord(path="/b/b.jpg", filename="b.jpg", file_hash="dup_batch"),
            ImageRecord(path="/b/c.jpg", filename="c.jpg", file_hash="unique_batch"),
        ]
        count = db_manager.batch_insert_images(records)
        assert count == 2  # 第二条重复被跳过
        assert db_manager.get_image_count() == 2


# ── 缺失文件查询 ──────────────────────────────────────────

class TestMissingFiles:
    """缺失文件查询测试。"""

    def test_get_missing_path_images(self, db_manager, tmp_path):
        """测试获取路径缺失的图片记录。"""
        # 存在的文件
        existing_file = tmp_path / "exists.jpg"
        existing_file.write_bytes(b"fake jpg")

        # 不存在的文件
        record_exist = ImageRecord(
            path=str(existing_file), filename="exists.jpg", file_hash="exist_hash"
        )
        record_missing = ImageRecord(
            path="/nonexistent/missing.jpg", filename="missing.jpg", file_hash="miss_hash"
        )
        db_manager.insert_image(record_exist)
        db_manager.insert_image(record_missing)

        missing = db_manager.get_missing_path_images()
        assert len(missing) == 1
        assert missing[0].path == "/nonexistent/missing.jpg"

    def test_no_missing_files(self, db_manager, tmp_path):
        """测试所有文件存在时返回空列表。"""
        existing_file = tmp_path / "ok.jpg"
        existing_file.write_bytes(b"data")
        db_manager.insert_image(ImageRecord(
            path=str(existing_file), filename="ok.jpg", file_hash="ok_hash"
        ))
        missing = db_manager.get_missing_path_images()
        assert missing == []


# ── 标签 CRUD ─────────────────────────────────────────────

class TestTagCRUD:
    """标签 CRUD 测试。"""

    def test_insert_tag(self, db_manager):
        """测试插入标签。"""
        tag_id = db_manager.insert_tag("风景", is_custom=False)
        assert tag_id is not None
        assert tag_id > 0

    def test_insert_duplicate_tag_returns_same_id(self, db_manager):
        """测试重复插入标签返回已存在的 ID。"""
        id1 = db_manager.insert_tag("人像", is_custom=False)
        id2 = db_manager.insert_tag("人像", is_custom=False)
        assert id1 == id2

    def test_get_all_tags(self, db_manager):
        """测试获取所有标签。"""
        db_manager.insert_tag("风景", is_custom=False)
        db_manager.insert_tag("人像", is_custom=False)
        db_manager.insert_tag("自定义", is_custom=True)

        tags = db_manager.get_all_tags()
        assert len(tags) == 3
        names = {t.name for t in tags}
        assert names == {"风景", "人像", "自定义"}

    def test_get_all_tags_empty(self, db_manager):
        """测试空数据库获取标签返回空列表。"""
        assert db_manager.get_all_tags() == []

    def test_add_image_tag(self, db_manager):
        """测试为图片添加标签。"""
        img_id = db_manager.insert_image(ImageRecord(
            path="/t/1.jpg", filename="1.jpg", file_hash="tag_hash1"
        ))
        tag_id = db_manager.insert_tag("风景")

        success = db_manager.add_image_tag(img_id, tag_id)
        assert success is True

    def test_get_image_tags(self, db_manager):
        """测试获取图片标签。"""
        img_id = db_manager.insert_image(ImageRecord(
            path="/t/2.jpg", filename="2.jpg", file_hash="tag_hash2"
        ))
        tag1 = db_manager.insert_tag("风景")
        tag2 = db_manager.insert_tag("人像")
        db_manager.add_image_tag(img_id, tag1)
        db_manager.add_image_tag(img_id, tag2)

        tags = db_manager.get_image_tags(img_id)
        assert len(tags) == 2
        names = {t.name for t in tags}
        assert names == {"风景", "人像"}

    def test_get_image_tags_empty(self, db_manager):
        """测试获取无标签图片返回空列表。"""
        img_id = db_manager.insert_image(ImageRecord(
            path="/t/3.jpg", filename="3.jpg", file_hash="tag_hash3"
        ))
        tags = db_manager.get_image_tags(img_id)
        assert tags == []

    def test_remove_image_tag(self, db_manager):
        """测试移除图片标签。"""
        img_id = db_manager.insert_image(ImageRecord(
            path="/t/4.jpg", filename="4.jpg", file_hash="tag_hash4"
        ))
        tag_id = db_manager.insert_tag("风景")
        db_manager.add_image_tag(img_id, tag_id)
        assert len(db_manager.get_image_tags(img_id)) == 1

        success = db_manager.remove_image_tag(img_id, tag_id)
        assert success is True
        assert db_manager.get_image_tags(img_id) == []

    def test_get_images_by_tag(self, db_manager):
        """测试按标签查询图片。"""
        img1 = db_manager.insert_image(ImageRecord(
            path="/t/a.jpg", filename="a.jpg", file_hash="ta"
        ))
        img2 = db_manager.insert_image(ImageRecord(
            path="/t/b.jpg", filename="b.jpg", file_hash="tb"
        ))
        tag_id = db_manager.insert_tag("风景")
        db_manager.add_image_tag(img1, tag_id)
        db_manager.add_image_tag(img2, tag_id)

        images = db_manager.get_images_by_tag(tag_id)
        assert len(images) == 2

    def test_delete_tag(self, db_manager):
        """测试删除标签。"""
        tag_id = db_manager.insert_tag("待删除")
        assert tag_id is not None

        success = db_manager.delete_tag(tag_id)
        assert success is True

        tags = db_manager.get_all_tags()
        assert all(t.id != tag_id for t in tags)


# ── 虚拟文件夹 CRUD ───────────────────────────────────────

class TestVirtualFolderCRUD:
    """虚拟文件夹 CRUD 测试。"""

    def test_insert_folder(self, db_manager):
        """测试创建虚拟文件夹。"""
        folder_id = db_manager.insert_virtual_folder("收藏夹")
        assert folder_id is not None
        assert folder_id > 0

    def test_insert_folder_with_type(self, db_manager):
        """测试创建带类型的虚拟文件夹。"""
        folder_id = db_manager.insert_virtual_folder("智能收藏", "smart")
        assert folder_id is not None

    def test_get_all_folders(self, db_manager):
        """测试获取所有虚拟文件夹。"""
        db_manager.insert_virtual_folder("文件夹1")
        db_manager.insert_virtual_folder("文件夹2")

        folders = db_manager.get_all_folders()
        assert len(folders) == 2
        names = {f.name for f in folders}
        assert names == {"文件夹1", "文件夹2"}

    def test_get_all_folders_empty(self, db_manager):
        """测试空数据库获取文件夹返回空列表。"""
        assert db_manager.get_all_folders() == []

    def test_rename_folder(self, db_manager):
        """测试重命名虚拟文件夹。"""
        folder_id = db_manager.insert_virtual_folder("旧名称")
        success = db_manager.rename_virtual_folder(folder_id, "新名称")
        assert success is True

        folders = db_manager.get_all_folders()
        assert folders[0].name == "新名称"

    def test_delete_folder(self, db_manager):
        """测试删除虚拟文件夹。"""
        folder_id = db_manager.insert_virtual_folder("待删除")
        success = db_manager.delete_virtual_folder(folder_id)
        assert success is True
        assert db_manager.get_all_folders() == []

    def test_add_image_to_folder(self, db_manager):
        """测试将图片添加到虚拟文件夹。"""
        img_id = db_manager.insert_image(ImageRecord(
            path="/f/1.jpg", filename="1.jpg", file_hash="fh1"
        ))
        folder_id = db_manager.insert_virtual_folder("收藏")

        success = db_manager.add_image_to_folder(folder_id, img_id)
        assert success is True

    def test_get_folder_images(self, db_manager):
        """测试获取虚拟文件夹图片。"""
        img1 = db_manager.insert_image(ImageRecord(
            path="/f/a.jpg", filename="a.jpg", file_hash="fha"
        ))
        img2 = db_manager.insert_image(ImageRecord(
            path="/f/b.jpg", filename="b.jpg", file_hash="fhb"
        ))
        folder_id = db_manager.insert_virtual_folder("收藏")
        db_manager.add_image_to_folder(folder_id, img1)
        db_manager.add_image_to_folder(folder_id, img2)

        images = db_manager.get_folder_images(folder_id)
        assert len(images) == 2

    def test_get_folder_images_empty(self, db_manager):
        """测试空文件夹返回空列表。"""
        folder_id = db_manager.insert_virtual_folder("空夹")
        images = db_manager.get_folder_images(folder_id)
        assert images == []

    def test_remove_image_from_folder(self, db_manager):
        """测试从虚拟文件夹移除图片。"""
        img_id = db_manager.insert_image(ImageRecord(
            path="/f/r.jpg", filename="r.jpg", file_hash="fhr"
        ))
        folder_id = db_manager.insert_virtual_folder("收藏")
        db_manager.add_image_to_folder(folder_id, img_id)
        assert len(db_manager.get_folder_images(folder_id)) == 1

        success = db_manager.remove_image_from_folder(folder_id, img_id)
        assert success is True
        assert db_manager.get_folder_images(folder_id) == []


# ── 收藏功能 ──────────────────────────────────────────────

class TestFavorite:
    """收藏功能测试。"""

    def test_set_favorite_true(self, db_manager):
        """测试设置收藏。"""
        img_id = db_manager.insert_image(ImageRecord(
            path="/fav/1.jpg", filename="1.jpg", file_hash="fav1"
        ))
        success = db_manager.set_favorite(img_id, True)
        assert success is True

        result = db_manager.get_image_by_id(img_id)
        assert result.is_favorite is True

    def test_set_favorite_false(self, db_manager):
        """测试取消收藏。"""
        img_id = db_manager.insert_image(ImageRecord(
            path="/fav/2.jpg", filename="2.jpg", file_hash="fav2", is_favorite=True
        ))
        db_manager.set_favorite(img_id, False)
        result = db_manager.get_image_by_id(img_id)
        assert result.is_favorite is False

    def test_get_favorite_images(self, db_manager):
        """测试获取收藏图片。"""
        db_manager.insert_image(ImageRecord(
            path="/fav/a.jpg", filename="a.jpg", file_hash="fava", is_favorite=True
        ))
        db_manager.insert_image(ImageRecord(
            path="/fav/b.jpg", filename="b.jpg", file_hash="favb", is_favorite=False
        ))
        db_manager.insert_image(ImageRecord(
            path="/fav/c.jpg", filename="c.jpg", file_hash="favc", is_favorite=True
        ))

        favorites = db_manager.get_favorite_images()
        assert len(favorites) == 2
        paths = {f.path for f in favorites}
        assert paths == {"/fav/a.jpg", "/fav/c.jpg"}


# ── 搜索功能 ──────────────────────────────────────────────

class TestSearch:
    """搜索功能测试。"""

    def test_search_by_filename(self, db_manager):
        """测试按文件名搜索。"""
        db_manager.insert_image(ImageRecord(
            path="/s/sunset_001.jpg", filename="sunset_001.jpg", file_hash="s1"
        ))
        db_manager.insert_image(ImageRecord(
            path="/s/sunset_002.jpg", filename="sunset_002.jpg", file_hash="s2"
        ))
        db_manager.insert_image(ImageRecord(
            path="/s/portrait.jpg", filename="portrait.jpg", file_hash="s3"
        ))

        results = db_manager.search_images("sunset")
        assert len(results) == 2

    def test_search_no_match(self, db_manager):
        """测试无匹配结果返回空列表。"""
        db_manager.insert_image(ImageRecord(
            path="/s/test.jpg", filename="test.jpg", file_hash="sn1"
        ))
        results = db_manager.search_images("nonexistent_keyword")
        assert results == []

    def test_search_empty_keyword(self, db_manager):
        """测试空关键词匹配所有。"""
        for i in range(3):
            db_manager.insert_image(ImageRecord(
                path=f"/s/{i}.jpg", filename=f"{i}.jpg", file_hash=f"se{i}"
            ))
        results = db_manager.search_images("")
        assert len(results) == 3


# ── 扫描历史 ──────────────────────────────────────────────

class TestScanHistory:
    """扫描历史测试。"""

    def test_insert_scan_history(self, db_manager):
        """测试插入扫描历史。"""
        history_id = db_manager.insert_scan_history("/photos", "completed", 100)
        assert history_id is not None
        assert history_id > 0

    def test_get_scan_history(self, db_manager):
        """测试获取扫描历史。"""
        db_manager.insert_scan_history("/path1", "completed", 50)
        db_manager.insert_scan_history("/path2", "interrupted", 30)

        history = db_manager.get_scan_history()
        assert len(history) == 2
        # 应按 ID 倒序
        assert history[0].path == "/path2"
        assert history[0].status == "interrupted"
        assert history[0].file_count == 30

    def test_get_scan_history_with_limit(self, db_manager):
        """测试扫描历史 limit 参数。"""
        for i in range(10):
            db_manager.insert_scan_history(f"/p{i}", "completed", i)

        history = db_manager.get_scan_history(limit=5)
        assert len(history) == 5

    def test_get_scan_history_empty(self, db_manager):
        """测试空数据库获取历史返回空列表。"""
        assert db_manager.get_scan_history() == []

    def test_scan_history_has_scan_time(self, db_manager):
        """测试扫描历史记录包含 scan_time。"""
        db_manager.insert_scan_history("/p", "completed", 1)
        history = db_manager.get_scan_history()
        assert len(history) == 1
        assert history[0].scan_time is not None
        assert len(history[0].scan_time) > 0


# ── 线程安全 ──────────────────────────────────────────────

class TestThreadSafety:
    """线程安全测试。"""

    def test_concurrent_inserts(self, db_manager):
        """测试多线程并发写入不报错。"""
        errors = []

        def insert_batch(start):
            try:
                for i in range(start, start + 20):
                    db_manager.insert_image(ImageRecord(
                        path=f"/thread/{i}.jpg",
                        filename=f"{i}.jpg",
                        file_hash=f"thread_{i}",
                    ))
            except Exception as exc:
                errors.append(str(exc))

        threads = []
        for t in range(5):
            thread = threading.Thread(target=insert_batch, args=(t * 20,))
            threads.append(thread)
            thread.start()

        for thread in threads:
            thread.join()

        assert len(errors) == 0
        assert db_manager.get_image_count() == 100
