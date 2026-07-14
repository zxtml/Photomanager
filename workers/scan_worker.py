"""扫描工作线程模块。

在后台线程执行完整扫描流程：遍历目录 → 增量过滤 → 哈希计算 →
EXIF 提取 → 图片尺寸获取 → 批量入库。
"""

from pathlib import Path
from typing import Any

from core.exif_parser import EXIFParser
from core.hash_calculator import HashCalculator
from core.image_loader import ImageLoader
from core.scanner import FolderScanner
from database.db_manager import DatabaseManager
from database.models import ImageRecord, ScanResult
from utils.logger import get_logger
from workers.base_worker import BaseWorker

logger = get_logger(__name__)


class ScanWorker(BaseWorker):
    """扫描工作线程。

    在后台线程执行完整的扫描流程：
    1. FolderScanner 递归遍历目录
    2. 增量过滤未变文件
    3. HashCalculator 计算 blake2b 哈希
    4. EXIFParser 提取 EXIF 元数据
    5. ImageLoader 获取图片尺寸
    6. DatabaseManager 入库（去重处理）
    7. 完成后计算 dominant_color 和 histogram_type

    Attributes:
        scanner: 文件夹扫描器。
        exif_parser: EXIF 解析器。
        hash_calc: 哈希计算器。
        image_loader: 图片加载器。
        db_manager: 数据库管理器。
        root_path: 扫描根路径。
        incremental: 是否增量扫描。
    """

    def __init__(
        self,
        scanner: FolderScanner,
        exif_parser: EXIFParser,
        hash_calc: HashCalculator,
        image_loader: ImageLoader,
        db_manager: DatabaseManager,
        root_path: str | Path,
        incremental: bool = True,
        parent: Any = None,
    ) -> None:
        """初始化扫描工作线程。

        Args:
            scanner: 文件夹扫描器实例。
            exif_parser: EXIF 解析器实例。
            hash_calc: 哈希计算器实例。
            image_loader: 图片加载器实例。
            db_manager: 数据库管理器实例。
            root_path: 扫描根路径。
            incremental: 是否增量扫描。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._task_type = "scan"
        self.scanner = scanner
        self.exif_parser = exif_parser
        self.hash_calc = hash_calc
        self.image_loader = image_loader
        self.db_manager = db_manager
        self.root_path = str(root_path)
        self.incremental = incremental

    def run(self) -> None:
        """执行扫描流程。"""
        try:
            logger.info("ScanWorker 启动: %s (增量=%s)", self.root_path, self.incremental)
            self.emit_progress(0, "开始扫描...")

            # 1. 扫描文件夹
            scan_result, to_process = self.scanner.scan_folder(
                self.root_path, self.incremental
            )

            if not to_process:
                self.emit_progress(100, "扫描完成，无新文件")
                self.emit_finished({
                    "task_type": "scan",
                    "scan_result": {
                        "total_files": scan_result.total_files,
                        "new_files": 0,
                        "updated_files": 0,
                        "skipped_files": scan_result.skipped_files,
                        "errors": scan_result.errors,
                    },
                })
                return

            total = len(to_process)
            new_count = 0
            updated_count = 0
            errors: list[str] = list(scan_result.errors)
            new_image_ids: list[int] = []

            # 2. 逐文件处理
            for index, (file_path, file_size, modified_time) in enumerate(to_process):
                # 检查取消
                if self.is_cancelled:
                    logger.info("扫描被用户取消")
                    errors.append("扫描被用户取消")
                    break

                filename = Path(file_path).name
                percent = int((index / total) * 100)
                self.emit_progress(percent, f"正在处理: {filename}")

                try:
                    # 计算哈希
                    file_hash = self.hash_calc.calculate(file_path)
                    if file_hash is None:
                        errors.append(f"哈希计算失败: {file_path}")
                        continue

                    # 检查是否已存在（去重）
                    existing = self.db_manager.get_image_by_hash(file_hash)
                    if existing is not None:
                        # 同内容不同路径：更新路径
                        if existing.path != file_path:
                            if existing.id is not None:
                                self.db_manager.update_image_path(existing.id, file_path)
                                updated_count += 1
                                logger.debug("更新路径(哈希去重): %s -> %s",
                                           existing.path, file_path)
                        else:
                            # 完全相同的记录，更新 size/mtime
                            if existing.id is not None:
                                self.db_manager.update_image_fields(
                                    existing.id,
                                    {"file_size": file_size, "modified_time": modified_time},
                                )
                        continue

                    # 提取 EXIF
                    exif_data = self.exif_parser.parse(file_path)

                    # 获取尺寸
                    dimensions = self.image_loader.get_dimensions(file_path)
                    width = dimensions[0] if dimensions else None
                    height = dimensions[1] if dimensions else None

                    # 构建记录
                    record = ImageRecord(
                        path=file_path,
                        filename=filename,
                        file_size=file_size,
                        file_hash=file_hash,
                        modified_time=modified_time,
                        iso=exif_data.iso,
                        aperture=exif_data.aperture,
                        shutter_speed=exif_data.shutter_speed,
                        focal_length=exif_data.focal_length,
                        lens_model=exif_data.lens_model,
                        camera_model=exif_data.camera_model,
                        shoot_time=exif_data.shoot_time,
                        width=width,
                        height=height,
                    )

                    # 入库
                    image_id = self.db_manager.insert_image(record)
                    if image_id is not None:
                        new_count += 1
                        new_image_ids.append(image_id)
                        # 自动提取GPS
                        try:
                            from core.geo_parser import GeoParser
                            geo_parser = GeoParser()
                            gps = geo_parser.parse_gps_from_exif(file_path)
                            if gps:
                                geo_info = geo_parser.reverse_geocode(gps["latitude"], gps["longitude"])
                                self.db_manager.upsert_geo_location(
                                    image_id, geo_info["country"], geo_info["province"],
                                    geo_info["city"], gps["latitude"], gps["longitude"]
                                )
                        except Exception:
                            pass
                    else:
                        errors.append(f"入库失败: {file_path}")

                except Exception as exc:
                    logger.error("处理文件异常: %s, %s", file_path, exc)
                    errors.append(f"处理异常: {file_path}, {exc}")

            # 3. 记录扫描历史
            self.db_manager.insert_scan_history(
                self.root_path,
                "completed" if not self.is_cancelled else "interrupted",
                scan_result.total_files,
            )

            # 4. 完成
            final_percent = 100
            self.emit_progress(final_percent, f"扫描完成: 新增 {new_count}, 更新 {updated_count}")

            result = {
                "task_type": "scan",
                "scan_result": {
                    "total_files": scan_result.total_files,
                    "new_files": new_count,
                    "updated_files": updated_count,
                    "skipped_files": scan_result.skipped_files,
                    "errors": errors,
                },
                "new_image_ids": new_image_ids,
            }
            self.emit_finished(result)
            logger.info("ScanWorker 完成: 新增 %d, 更新 %d, 跳过 %d",
                       new_count, updated_count, scan_result.skipped_files)

        except Exception as exc:
            logger.error("ScanWorker 异常: %s", exc, exc_info=True)
            self.error.emit(f"扫描异常: {exc}")
