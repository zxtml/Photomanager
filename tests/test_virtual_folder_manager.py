"""测试 VirtualFolderManager (core/virtual_folder_manager.py)。

测试虚拟文件夹 CRUD + 图片关联。
"""

import pytest

from core.virtual_folder_manager import VirtualFolderManager
from database.db_manager import DatabaseManager
from database.models import ImageRecord


class TestVirtualFolderManagerCRUD:
    """虚拟文件夹 CRUD 测试。"""

    def test_create_folder(self, db_manager):
        """测试创建虚拟文件夹。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("我的收藏")

        assert folder_id is not None
        assert folder_id > 0

    def test_create_folder_empty_name(self, db_manager):
        """测试空名称返回 None。"""
        vfm = VirtualFolderManager(db_manager)
        assert vfm.create_folder("") is None
        assert vfm.create_folder("   ") is None

    def test_create_folder_strips_whitespace(self, db_manager):
        """测试名称去除首尾空格。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("  带空格  ")
        assert folder_id is not None

        folders = vfm.get_all_folders()
        assert folders[0].name == "带空格"

    def test_create_folder_with_type(self, db_manager):
        """测试创建带类型的文件夹。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("智能夹", "smart")
        assert folder_id is not None

        folder = vfm.get_folder_by_id(folder_id)
        assert folder is not None
        assert folder.type == "smart"

    def test_get_all_folders(self, db_manager):
        """测试获取所有文件夹。"""
        vfm = VirtualFolderManager(db_manager)
        vfm.create_folder("文件夹A")
        vfm.create_folder("文件夹B")

        folders = vfm.get_all_folders()
        assert len(folders) == 2

    def test_get_folder_by_id(self, db_manager):
        """测试按 ID 获取文件夹。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("测试夹")

        folder = vfm.get_folder_by_id(folder_id)
        assert folder is not None
        assert folder.name == "测试夹"

    def test_get_folder_by_id_not_found(self, db_manager):
        """测试获取不存在的文件夹返回 None。"""
        vfm = VirtualFolderManager(db_manager)
        assert vfm.get_folder_by_id(99999) is None

    def test_rename_folder(self, db_manager):
        """测试重命名文件夹。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("旧名称")

        success = vfm.rename_folder(folder_id, "新名称")
        assert success is True

        folder = vfm.get_folder_by_id(folder_id)
        assert folder.name == "新名称"

    def test_rename_folder_empty_name(self, db_manager):
        """测试空名称重命名返回 False。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("夹")

        success = vfm.rename_folder(folder_id, "")
        assert success is False

    def test_delete_folder(self, db_manager):
        """测试删除文件夹。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("待删除")

        success = vfm.delete_folder(folder_id)
        assert success is True
        assert vfm.get_folder_by_id(folder_id) is None


class TestVirtualFolderImageAssociation:
    """虚拟文件夹图片关联测试。"""

    def test_add_image_to_folder(self, db_manager):
        """测试添加图片到文件夹。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("收藏")
        img_id = db_manager.insert_image(ImageRecord(
            path="/v/1.jpg", filename="1.jpg", file_hash="vfm1"
        ))

        success = vfm.add_image_to_folder(folder_id, img_id)
        assert success is True

        images = vfm.get_folder_images(folder_id)
        assert len(images) == 1

    def test_remove_image_from_folder(self, db_manager):
        """测试从文件夹移除图片。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("收藏")
        img_id = db_manager.insert_image(ImageRecord(
            path="/v/2.jpg", filename="2.jpg", file_hash="vfm2"
        ))
        vfm.add_image_to_folder(folder_id, img_id)
        assert len(vfm.get_folder_images(folder_id)) == 1

        success = vfm.remove_image_from_folder(folder_id, img_id)
        assert success is True
        assert vfm.get_folder_images(folder_id) == []

    def test_get_folder_image_count(self, db_manager):
        """测试获取文件夹图片数量。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("计数")

        assert vfm.get_folder_image_count(folder_id) == 0

        for i in range(3):
            img_id = db_manager.insert_image(ImageRecord(
                path=f"/v/c{i}.jpg", filename=f"c{i}.jpg", file_hash=f"vfc{i}"
            ))
            vfm.add_image_to_folder(folder_id, img_id)

        assert vfm.get_folder_image_count(folder_id) == 3

    def test_multiple_folders_share_image(self, db_manager):
        """测试同一图片可属于多个文件夹。"""
        vfm = VirtualFolderManager(db_manager)
        folder1 = vfm.create_folder("夹1")
        folder2 = vfm.create_folder("夹2")
        img_id = db_manager.insert_image(ImageRecord(
            path="/v/shared.jpg", filename="shared.jpg", file_hash="vfshared"
        ))

        vfm.add_image_to_folder(folder1, img_id)
        vfm.add_image_to_folder(folder2, img_id)

        assert len(vfm.get_folder_images(folder1)) == 1
        assert len(vfm.get_folder_images(folder2)) == 1

    def test_delete_folder_keeps_image(self, db_manager):
        """测试删除文件夹不影响图片记录。"""
        vfm = VirtualFolderManager(db_manager)
        folder_id = vfm.create_folder("待删")
        img_id = db_manager.insert_image(ImageRecord(
            path="/v/keep.jpg", filename="keep.jpg", file_hash="vfkeep"
        ))
        vfm.add_image_to_folder(folder_id, img_id)

        vfm.delete_folder(folder_id)

        # 图片记录应仍存在
        result = db_manager.get_image_by_id(img_id)
        assert result is not None
        assert result.path == "/v/keep.jpg"
