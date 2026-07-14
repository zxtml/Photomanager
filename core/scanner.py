"""文件夹递归扫描模块。

使用 pathlib.Path.rglob() 递归遍历目录树，
识别支持格式，增量模式下比对 file_size + modified_time 过滤未变文件。
"""

from datetime import datetime
from pathlib import Path

from database.db_manager import DatabaseManager
from database.models import ScanResult
from utils.file_utils import FileUtils
from utils.logger import get_logger

logger = get_logger(__name__)


class FolderScanner:
    """文件夹扫描器。

    递归遍历目录树，识别支持的图片格式。
    增量扫描时通过 file_size + modified_time 比对过滤未变文件。

    Attributes:
        db_manager: 数据库管理器实例。
    """

    def __init__(self, db_manager: DatabaseManager) -> None:
        """初始化文件夹扫描器。

        Args:
            db_manager: 数据库管理器实例。
        """
        self.db_manager = db_manager

    def scan_folder(
        self, root_path: str | Path, incremental: bool = True
    ) -> tuple[ScanResult, list[tuple[str, int, str]]]:
        """扫描文件夹，返回扫描结果和待处理文件列表。

        Args:
            root_path: 扫描根路径。
            incremental: 是否增量扫描（比对 size+mtime 过滤未变文件）。

        Returns:
            元组 (ScanResult, 待处理文件列表)。
            待处理文件列表每项为 (file_path, file_size, modified_time)。
        """
        root = Path(root_path)
        if not root.exists() or not root.is_dir():
            logger.error("扫描路径不存在或不是目录: %s", root_path)
            return ScanResult(errors=[f"路径无效: {root_path}"]), []

        logger.info("开始扫描: %s (增量=%s)", root_path, incremental)

        # 收集所有支持格式的文件
        all_files: list[tuple[str, int, str]] = []
        errors: list[str] = []

        try:
            for entry in root.rglob("*"):
                if not entry.is_file():
                    continue
                if not FileUtils.is_supported_format(entry):
                    continue
                try:
                    file_size = FileUtils.get_file_size(entry)
                    modified_time = FileUtils.get_modified_time(entry)
                    all_files.append((str(entry.resolve()), file_size, modified_time))
                except OSError as exc:
                    errors.append(f"读取文件信息失败: {entry}, {exc}")
                    logger.warning("读取文件信息失败: %s, %s", entry, exc)
        except OSError as exc:
            logger.error("遍历目录失败: %s, %s", root_path, exc)
            return ScanResult(errors=[f"遍历失败: {exc}"]), []

        total_files = len(all_files)
        logger.info("扫描到 %d 个图片文件", total_files)

        if not incremental:
            # 全量扫描：所有文件都待处理
            result = ScanResult(
                total_files=total_files,
                new_files=total_files,
                errors=errors,
            )
            return result, all_files

        # 增量扫描：比对 size + modified_time 过滤未变文件
        paths = [f[0] for f in all_files]
        existing_records = self.db_manager.get_images_by_paths(paths)

        to_process: list[tuple[str, int, str]] = []
        skipped = 0
        for file_path, file_size, modified_time in all_files:
            existing = existing_records.get(file_path)
            if existing is not None:
                # 比对 size 和 modified_time
                if (existing.file_size == file_size and
                        existing.modified_time == modified_time):
                    skipped += 1
                    continue
            to_process.append((file_path, file_size, modified_time))

        result = ScanResult(
            total_files=total_files,
            new_files=len(to_process),
            skipped_files=skipped,
            errors=errors,
        )
        logger.info("扫描完成: 总计 %d, 待处理 %d, 跳过 %d",
                     total_files, len(to_process), skipped)
        return result, to_process
