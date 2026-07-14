"""磁盘重复照片检测模块。

扫描指定目录下的所有图片文件，计算 blake2b 哈希，
按哈希分组返回重复文件组。

优化策略：先按文件大小预分组，只对同大小的文件计算哈希，
大幅减少哈希计算量。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from core.hash_calculator import HashCalculator
from utils.file_utils import FileUtils
from utils.logger import get_logger

logger = get_logger(__name__)


class DuplicateDetector:
    """磁盘重复照片检测器。

    扫描指定目录下的所有图片文件，计算 blake2b 哈希，
    按哈希分组返回重复文件组。

    Attributes:
        _hash_calc: 哈希计算器实例。
    """

    def __init__(self, hash_calc: HashCalculator | None = None) -> None:
        """初始化重复照片检测器。

        Args:
            hash_calc: 哈希计算器实例，为 None 时自动创建。
        """
        self._hash_calc = hash_calc or HashCalculator()

    def detect_duplicates(
        self,
        scan_dirs: list[str],
        progress_callback: Callable[[int, int, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> list[dict[str, Any]]:
        """扫描目录检测重复照片。

        执行流程：
        1. 递归扫描所有图片文件
        2. 按文件大小预分组（大小不同的肯定不重复）
        3. 对同大小的文件计算 blake2b 哈希
        4. 按哈希分组，过滤掉只有 1 个文件的组
        5. 返回重复组列表

        Args:
            scan_dirs: 要扫描的目录列表。
            progress_callback: 进度回调 (current, total, current_file)。
            is_cancelled: 取消标志回调，返回 True 时中断扫描。

        Returns:
            重复组列表，每组::
                {
                    "hash": "abc123...",
                    "files": ["/path/to/file1.jpg", "/path/to/file2.jpg"],
                    "size": 1234567,
                }
        """
        # ── 阶段 1：递归扫描所有图片文件 ──
        if progress_callback:
            progress_callback(0, 0, "正在扫描目录...")

        all_files: list[tuple[str, int]] = []
        for scan_dir in scan_dirs:
            if is_cancelled is not None and is_cancelled():
                logger.info("重复检测被取消（扫描阶段）")
                return []

            scan_path = Path(scan_dir)
            if not scan_path.exists() or not scan_path.is_dir():
                logger.warning("扫描目录不存在: %s", scan_dir)
                continue

            logger.info("扫描目录: %s", scan_dir)
            try:
                for entry in scan_path.rglob("*"):
                    if not entry.is_file():
                        continue
                    if not FileUtils.is_supported_format(entry):
                        continue

                    if is_cancelled is not None and is_cancelled():
                        logger.info("重复检测被取消（扫描阶段）")
                        return []

                    try:
                        file_size = entry.stat().st_size
                    except OSError:
                        continue

                    all_files.append((str(entry.resolve()), file_size))
            except OSError as exc:
                logger.error("遍历扫描目录失败: %s, %s", scan_dir, exc)

        total_files = len(all_files)
        logger.info("扫描完成: 共 %d 个图片文件", total_files)

        if total_files == 0:
            if progress_callback:
                progress_callback(0, 0, "未找到图片文件")
            return []

        # ── 阶段 2：按文件大小预分组 ──
        if progress_callback:
            progress_callback(0, total_files, "正在按大小分组...")

        size_groups: dict[int, list[str]] = {}
        for file_path, file_size in all_files:
            if file_size not in size_groups:
                size_groups[file_size] = []
            size_groups[file_size].append(file_path)

        # 只保留同大小有多个文件的组（可能是重复）
        candidate_groups: list[tuple[int, list[str]]] = [
            (size, paths) for size, paths in size_groups.items()
            if len(paths) > 1
        ]

        # 计算需要哈希的文件总数
        files_to_hash = sum(len(paths) for _, paths in candidate_groups)
        logger.info(
            "大小预分组: %d 个大小组有候选, 需计算 %d 个文件哈希 (总文件 %d)",
            len(candidate_groups), files_to_hash, total_files,
        )

        if files_to_hash == 0:
            if progress_callback:
                progress_callback(total_files, total_files, "未发现重复文件")
            return []

        # ── 阶段 3：对候选文件计算哈希 ──
        hash_to_files: dict[str, list[str]] = {}
        hash_to_size: dict[str, int] = {}
        hashed_count = 0

        for file_size, file_paths in candidate_groups:
            if is_cancelled is not None and is_cancelled():
                logger.info("重复检测被取消（哈希阶段）")
                return []

            for file_path in file_paths:
                if is_cancelled is not None and is_cancelled():
                    logger.info("重复检测被取消（哈希阶段）")
                    return []

                file_hash = self._hash_calc.calculate(file_path)
                hashed_count += 1

                if progress_callback:
                    filename = os.path.basename(file_path)
                    progress_callback(hashed_count, files_to_hash, filename)

                if file_hash is None:
                    continue

                if file_hash not in hash_to_files:
                    hash_to_files[file_hash] = []
                    hash_to_size[file_hash] = file_size
                hash_to_files[file_hash].append(file_path)

        # ── 阶段 4：过滤出重复组 ──
        duplicate_groups: list[dict[str, Any]] = []
        for file_hash, file_paths in hash_to_files.items():
            if len(file_paths) > 1:
                duplicate_groups.append({
                    "hash": file_hash,
                    "files": file_paths,
                    "size": hash_to_size.get(file_hash, 0),
                })

        # 按组内文件数降序排列
        duplicate_groups.sort(key=lambda g: len(g["files"]), reverse=True)

        total_duplicates = sum(len(g["files"]) for g in duplicate_groups)
        logger.info(
            "重复检测完成: %d 组, 共 %d 个重复文件",
            len(duplicate_groups), total_duplicates,
        )

        if progress_callback:
            progress_callback(
                files_to_hash, files_to_hash,
                f"检测完成: {len(duplicate_groups)} 组重复",
            )

        return duplicate_groups
