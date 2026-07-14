"""测试 TagManager (core/tag_manager.py)。

测试预设标签初始化、自定义标签 CRUD、图片-标签关联。
"""

import pytest

from core.tag_manager import TagManager
from database.db_manager import DatabaseManager
from database.models import ImageRecord
from config import PRESET_TAGS


class TestTagManagerInit:
    """标签管理器初始化测试。"""

    def test_init_preset_tags(self, db_manager):
        """测试预设标签初始化。"""
        tm = TagManager(db_manager)
        tm.init_preset_tags()

        tags = tm.get_all_tags()
        assert len(tags) == len(PRESET_TAGS)

        tag_names = {t.name for t in tags}
        for preset in PRESET_TAGS:
            assert preset in tag_names

    def test_init_preset_tags_is_not_custom(self, db_manager):
        """测试预设标签 is_custom=False。"""
        tm = TagManager(db_manager)
        tm.init_preset_tags()

        tags = tm.get_all_tags()
        for tag in tags:
            assert tag.is_custom is False

    def test_init_preset_tags_idempotent(self, db_manager):
        """测试重复初始化预设标签不产生重复。"""
        tm = TagManager(db_manager)
        tm.init_preset_tags()
        tm.init_preset_tags()

        tags = tm.get_all_tags()
        assert len(tags) == len(PRESET_TAGS)


class TestTagManagerCRUD:
    """标签 CRUD 测试。"""

    def test_create_tag(self, db_manager):
        """测试创建自定义标签。"""
        tm = TagManager(db_manager)
        tag_id = tm.create_tag("自定义标签")

        assert tag_id is not None
        tag = tm.get_tag_by_name("自定义标签")
        assert tag is not None
        assert tag.is_custom is True

    def test_create_tag_empty_name(self, db_manager):
        """测试空标签名返回 None。"""
        tm = TagManager(db_manager)
        assert tm.create_tag("") is None
        assert tm.create_tag("   ") is None

    def test_create_tag_strips_whitespace(self, db_manager):
        """测试标签名去除首尾空格。"""
        tm = TagManager(db_manager)
        tag_id = tm.create_tag("  带空格  ")
        assert tag_id is not None

        tag = tm.get_tag_by_name("带空格")
        assert tag is not None

    def test_get_tag_by_name_not_found(self, db_manager):
        """测试获取不存在的标签返回 None。"""
        tm = TagManager(db_manager)
        assert tm.get_tag_by_name("不存在") is None

    def test_delete_tag(self, db_manager):
        """测试删除标签。"""
        tm = TagManager(db_manager)
        tag_id = tm.create_tag("待删除")
        assert tag_id is not None

        success = tm.delete_tag(tag_id)
        assert success is True
        assert tm.get_tag_by_name("待删除") is None


class TestTagImageAssociation:
    """图片-标签关联测试。"""

    def test_add_tag_to_image(self, db_manager):
        """测试为图片添加标签。"""
        tm = TagManager(db_manager)
        tm.init_preset_tags()

        img_id = db_manager.insert_image(ImageRecord(
            path="/t/1.jpg", filename="1.jpg", file_hash="tm_h1"
        ))
        tag = tm.get_tag_by_name(PRESET_TAGS[0])

        success = tm.add_tag_to_image(img_id, tag.id)
        assert success is True

        tags = tm.get_image_tags(img_id)
        assert len(tags) == 1
        assert tags[0].name == PRESET_TAGS[0]

    def test_add_tag_by_name_existing(self, db_manager):
        """测试通过名称添加已存在的标签。"""
        tm = TagManager(db_manager)
        tm.init_preset_tags()

        img_id = db_manager.insert_image(ImageRecord(
            path="/t/2.jpg", filename="2.jpg", file_hash="tm_h2"
        ))
        success = tm.add_tag_to_image_by_name(img_id, PRESET_TAGS[0])
        assert success is True

        tags = tm.get_image_tags(img_id)
        assert len(tags) == 1

    def test_add_tag_by_name_new(self, db_manager):
        """测试通过名称添加新标签（自动创建）。"""
        tm = TagManager(db_manager)

        img_id = db_manager.insert_image(ImageRecord(
            path="/t/3.jpg", filename="3.jpg", file_hash="tm_h3"
        ))
        success = tm.add_tag_to_image_by_name(img_id, "新标签")
        assert success is True

        tags = tm.get_image_tags(img_id)
        assert len(tags) == 1
        assert tags[0].name == "新标签"
        assert tags[0].is_custom is True

    def test_remove_tag_from_image(self, db_manager):
        """测试移除图片标签。"""
        tm = TagManager(db_manager)
        tm.init_preset_tags()

        img_id = db_manager.insert_image(ImageRecord(
            path="/t/4.jpg", filename="4.jpg", file_hash="tm_h4"
        ))
        tag = tm.get_tag_by_name(PRESET_TAGS[0])
        tm.add_tag_to_image(img_id, tag.id)
        assert len(tm.get_image_tags(img_id)) == 1

        success = tm.remove_tag_from_image(img_id, tag.id)
        assert success is True
        assert tm.get_image_tags(img_id) == []

    def test_get_images_by_tag(self, db_manager):
        """测试按标签获取图片。"""
        tm = TagManager(db_manager)
        tm.init_preset_tags()

        img1 = db_manager.insert_image(ImageRecord(
            path="/t/a.jpg", filename="a.jpg", file_hash="tm_ha"
        ))
        img2 = db_manager.insert_image(ImageRecord(
            path="/t/b.jpg", filename="b.jpg", file_hash="tm_hb"
        ))
        tag = tm.get_tag_by_name(PRESET_TAGS[0])
        tm.add_tag_to_image(img1, tag.id)
        tm.add_tag_to_image(img2, tag.id)

        images = tm.get_images_by_tag(tag.id)
        assert len(images) == 2
