"""标签管理模块。

预设标签初始化 + 自定义标签 CRUD + 图片-标签多对多关联管理。
"""

from database.db_manager import DatabaseManager
from database.models import Tag
from utils.logger import get_logger

from config import PRESET_TAGS

logger = get_logger(__name__)


class TagManager:
    """标签管理器。

    管理标签的创建、查询、删除，以及图片与标签的多对多关联。

    Attributes:
        db_manager: 数据库管理器实例。
    """

    def __init__(self, db_manager: DatabaseManager) -> None:
        """初始化标签管理器。

        Args:
            db_manager: 数据库管理器实例。
        """
        self.db_manager = db_manager

    def init_preset_tags(self) -> None:
        """初始化预设标签。

        将 config.PRESET_TAGS 中定义的标签插入数据库（已存在则跳过）。
        """
        for tag_name in PRESET_TAGS:
            self.db_manager.insert_tag(tag_name, is_custom=False)
        logger.info("预设标签初始化完成: %s", PRESET_TAGS)

    def create_tag(self, name: str) -> int | None:
        """创建自定义标签。

        Args:
            name: 标签名称。

        Returns:
            标签 ID，失败返回 None。
        """
        if not name or not name.strip():
            logger.warning("标签名称不能为空")
            return None
        tag_id = self.db_manager.insert_tag(name.strip(), is_custom=True)
        if tag_id is not None:
            logger.info("创建自定义标签: id=%d, name=%s", tag_id, name)
        return tag_id

    def get_all_tags(self) -> list[Tag]:
        """获取所有标签。

        Returns:
            标签列表。
        """
        return self.db_manager.get_all_tags()

    def get_tag_by_name(self, name: str) -> Tag | None:
        """根据名称获取标签。

        Args:
            name: 标签名称。

        Returns:
            Tag 对象，不存在返回 None。
        """
        tags = self.get_all_tags()
        for tag in tags:
            if tag.name == name:
                return tag
        return None

    def add_tag_to_image(self, image_id: int, tag_id: int) -> bool:
        """为图片添加标签。

        Args:
            image_id: 图片 ID。
            tag_id: 标签 ID。

        Returns:
            是否成功。
        """
        return self.db_manager.add_image_tag(image_id, tag_id)

    def add_tag_to_image_by_name(self, image_id: int, tag_name: str) -> bool:
        """通过标签名称为图片添加标签（标签不存在则创建）。

        Args:
            image_id: 图片 ID。
            tag_name: 标签名称。

        Returns:
            是否成功。
        """
        tag = self.get_tag_by_name(tag_name)
        if tag is None:
            tag_id = self.create_tag(tag_name)
            if tag_id is None:
                return False
        else:
            tag_id = tag.id
            if tag_id is None:
                return False
        return self.add_tag_to_image(image_id, tag_id)

    def remove_tag_from_image(self, image_id: int, tag_id: int) -> bool:
        """移除图片的标签。

        Args:
            image_id: 图片 ID。
            tag_id: 标签 ID。

        Returns:
            是否成功。
        """
        return self.db_manager.remove_image_tag(image_id, tag_id)

    def get_image_tags(self, image_id: int) -> list[Tag]:
        """获取图片关联的所有标签。

        Args:
            image_id: 图片 ID。

        Returns:
            标签列表。
        """
        return self.db_manager.get_image_tags(image_id)

    def get_images_by_tag(self, tag_id: int):
        """获取带有指定标签的所有图片。

        Args:
            tag_id: 标签 ID。

        Returns:
            图片记录列表。
        """
        return self.db_manager.get_images_by_tag(tag_id)

    def delete_tag(self, tag_id: int) -> bool:
        """删除标签（级联删除关联）。

        Args:
            tag_id: 标签 ID。

        Returns:
            是否成功。
        """
        return self.db_manager.delete_tag(tag_id)
