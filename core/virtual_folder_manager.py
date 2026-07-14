"""虚拟文件夹管理模块。

虚拟文件夹 CRUD + 图片-文件夹多对多关联管理。
删除文件夹仅删关联，不删图片文件。
"""

from database.db_manager import DatabaseManager
from database.models import ImageRecord, VirtualFolder
from utils.logger import get_logger

logger = get_logger(__name__)


class VirtualFolderManager:
    """虚拟文件夹管理器。

    管理虚拟文件夹的创建、删除、重命名，以及图片与虚拟文件夹的多对多关联。
    删除虚拟文件夹时仅删除文件夹记录和关联关系，不影响图片文件本身。

    Attributes:
        db_manager: 数据库管理器实例。
    """

    def __init__(self, db_manager: DatabaseManager) -> None:
        """初始化虚拟文件夹管理器。

        Args:
            db_manager: 数据库管理器实例。
        """
        self.db_manager = db_manager

    def create_folder(
        self, name: str, folder_type: str = "custom"
    ) -> int | None:
        """创建虚拟文件夹。

        Args:
            name: 文件夹名称。
            folder_type: 文件夹类型，默认 "custom"。

        Returns:
            文件夹 ID，失败返回 None。
        """
        if not name or not name.strip():
            logger.warning("虚拟文件夹名称不能为空")
            return None
        folder_id = self.db_manager.insert_virtual_folder(
            name.strip(), folder_type
        )
        if folder_id is not None:
            logger.info("创建虚拟文件夹: id=%d, name=%s", folder_id, name)
        return folder_id

    def delete_folder(self, folder_id: int) -> bool:
        """删除虚拟文件夹（仅删关联不删图片文件）。

        Args:
            folder_id: 文件夹 ID。

        Returns:
            是否成功。
        """
        success = self.db_manager.delete_virtual_folder(folder_id)
        if success:
            logger.info("删除虚拟文件夹: id=%d", folder_id)
        return success

    def rename_folder(self, folder_id: int, new_name: str) -> bool:
        """重命名虚拟文件夹。

        Args:
            folder_id: 文件夹 ID。
            new_name: 新名称。

        Returns:
            是否成功。
        """
        if not new_name or not new_name.strip():
            logger.warning("新名称不能为空")
            return False
        return self.db_manager.rename_virtual_folder(
            folder_id, new_name.strip()
        )

    def get_all_folders(self) -> list[VirtualFolder]:
        """获取所有虚拟文件夹。

        Returns:
            虚拟文件夹列表。
        """
        return self.db_manager.get_all_folders()

    def get_folder_by_id(self, folder_id: int) -> VirtualFolder | None:
        """根据 ID 获取虚拟文件夹。

        Args:
            folder_id: 文件夹 ID。

        Returns:
            VirtualFolder 对象，不存在返回 None。
        """
        folders = self.get_all_folders()
        for folder in folders:
            if folder.id == folder_id:
                return folder
        return None

    def add_image_to_folder(self, folder_id: int, image_id: int) -> bool:
        """将图片添加到虚拟文件夹。

        Args:
            folder_id: 文件夹 ID。
            image_id: 图片 ID。

        Returns:
            是否成功。
        """
        return self.db_manager.add_image_to_folder(folder_id, image_id)

    def remove_image_from_folder(self, folder_id: int, image_id: int) -> bool:
        """从虚拟文件夹移除图片。

        Args:
            folder_id: 文件夹 ID。
            image_id: 图片 ID。

        Returns:
            是否成功。
        """
        return self.db_manager.remove_image_from_folder(folder_id, image_id)

    def get_folder_images(self, folder_id: int) -> list[ImageRecord]:
        """获取虚拟文件夹中的所有图片。

        Args:
            folder_id: 文件夹 ID。

        Returns:
            图片记录列表。
        """
        return self.db_manager.get_folder_images(folder_id)

    def get_folder_image_count(self, folder_id: int) -> int:
        """获取虚拟文件夹中的图片数量。

        Args:
            folder_id: 文件夹 ID。

        Returns:
            图片数量。
        """
        return len(self.get_folder_images(folder_id))
