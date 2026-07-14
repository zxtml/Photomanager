"""文件缺失检测与哈希重链模块。

遍历索引检查路径有效性；对缺失文件按 blake2b 哈希在指定搜索范围内递归查找匹配文件；
找到后更新数据库路径。
"""

import os
from pathlib import Path
from typing import Any

from core.hash_calculator import HashCalculator
from database.db_manager import DatabaseManager
from database.models import ImageRecord, RelinkResult
from utils.file_utils import FileUtils
from utils.logger import get_logger

logger = get_logger(__name__)


class Relinker:
    """文件重链器。

    检测数据库中路径缺失的图片记录，通过 blake2b 哈希值在指定搜索目录中
    递归查找匹配文件，找到后更新数据库中的路径。

    Attributes:
        db_manager: 数据库管理器实例。
        hash_calc: 哈希计算器实例。
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        hash_calc: HashCalculator | None = None,
    ) -> None:
        """初始化文件重链器。

        Args:
            db_manager: 数据库管理器实例。
            hash_calc: 哈希计算器实例，为 None 时自动创建。
        """
        self.db_manager = db_manager
        self.hash_calc = hash_calc or HashCalculator()

    def check_missing(self) -> list[ImageRecord]:
        """检查所有图片记录的路径有效性。

        遍历数据库中所有图片记录，使用 os.path.exists() 检查路径是否存在，
        收集所有缺失文件。

        Returns:
            缺失路径的图片记录列表。
        """
        all_images = self.db_manager.get_all_images()
        missing: list[ImageRecord] = []

        for img in all_images:
            if not FileUtils.file_exists(img.path):
                missing.append(img)

        logger.info("缺失文件检测完成: 总计 %d, 缺失 %d",
                    len(all_images), len(missing))
        return missing

    def relink(
        self,
        missing_images: list[ImageRecord],
        search_dirs: list[str | Path],
        is_cancelled: Any = None,
    ) -> RelinkResult:
        """对缺失文件进行哈希搜索重链。

        递归遍历搜索目录，对每个文件计算 blake2b 哈希值，
        与缺失文件的哈希值比对，匹配则更新数据库路径。

        Args:
            missing_images: 缺失的图片记录列表。
            search_dirs: 搜索目录列表。
            is_cancelled: 可选的取消检查回调，返回 True 时中断搜索。

        Returns:
            RelinkResult 重链结果汇总。
        """
        result = RelinkResult(total_checked=len(missing_images))

        if not missing_images:
            return result

        # 构建哈希到缺失记录的映射
        hash_to_missing: dict[str, ImageRecord] = {}
        for img in missing_images:
            if img.file_hash:
                hash_to_missing[img.file_hash] = img

        if not hash_to_missing:
            logger.warning("缺失文件均无哈希值，无法重链")
            result.still_missing = len(missing_images)
            result.errors.append("缺失文件均无哈希值")
            return result

        remaining_hashes = set(hash_to_missing.keys())
        logger.info("开始哈希搜索重链: %d 个缺失文件, %d 个搜索目录",
                    len(remaining_hashes), len(search_dirs))

        # 遍历搜索目录
        for search_dir in search_dirs:
            if not remaining_hashes:
                break

            # 检查取消
            if is_cancelled is not None and is_cancelled():
                logger.info("重链任务被取消")
                result.errors.append("任务被用户取消")
                break

            search_path = Path(search_dir)
            if not search_path.exists() or not search_path.is_dir():
                logger.warning("搜索目录不存在: %s", search_dir)
                continue

            logger.info("搜索目录: %s, 剩余 %d 个待匹配", search_dir, len(remaining_hashes))

            try:
                for entry in search_path.rglob("*"):
                    if not entry.is_file():
                        continue
                    if not FileUtils.is_supported_format(entry):
                        continue

                    # 检查取消
                    if is_cancelled is not None and is_cancelled():
                        logger.info("重链任务被取消")
                        result.errors.append("任务被用户取消")
                        return self._finalize_result(
                            result, hash_to_missing, remaining_hashes
                        )

                    file_hash = self.hash_calc.calculate(entry)
                    if file_hash is None:
                        continue

                    if file_hash in remaining_hashes:
                        # 找到匹配
                        new_path = str(entry.resolve())
                        missing_record = hash_to_missing[file_hash]

                        if missing_record.id is not None:
                            success = self.db_manager.update_image_path(
                                missing_record.id, new_path
                            )
                            if success:
                                result.fixed += 1
                                result.fixed_records.append({
                                    "image_id": missing_record.id,
                                    "old_path": missing_record.path,
                                    "new_path": new_path,
                                    "file_hash": file_hash,
                                })
                                remaining_hashes.discard(file_hash)
                                logger.info("重链成功: id=%d, %s -> %s",
                                          missing_record.id,
                                          missing_record.path, new_path)
                            else:
                                result.errors.append(
                                    f"更新路径失败: id={missing_record.id}"
                                )
            except OSError as exc:
                logger.error("遍历搜索目录失败: %s, %s", search_dir, exc)
                result.errors.append(f"遍历失败: {search_dir}, {exc}")

        return self._finalize_result(result, hash_to_missing, remaining_hashes)

    def _finalize_result(
        self,
        result: RelinkResult,
        hash_to_missing: dict[str, ImageRecord],
        remaining_hashes: set[str],
    ) -> RelinkResult:
        """整理最终结果。

        Args:
            result: 当前结果对象。
            hash_to_missing: 哈希到缺失记录的映射。
            remaining_hashes: 仍未匹配的哈希集合。

        Returns:
            整理后的 RelinkResult。
        """
        for file_hash in remaining_hashes:
            missing_record = hash_to_missing[file_hash]
            result.still_missing += 1
            result.missing_records.append({
                "image_id": missing_record.id,
                "path": missing_record.path,
                "file_hash": file_hash,
            })

        logger.info("重链完成: 已修复 %d, 仍缺失 %d, 总计 %d",
                    result.fixed, result.still_missing, result.total_checked)
        return result
