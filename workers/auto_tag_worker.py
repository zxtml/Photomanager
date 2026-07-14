"""自动打标 Worker 模块。

在后台线程执行图像特征分析，自动为图片生成标签。
"""

from __future__ import annotations

import gc
from typing import Any

from PyQt6.QtCore import pyqtSignal, QThread

from core.image_analyzer import ImageAnalyzer, AUTO_TAGS
from core.tag_manager import TagManager
from utils.logger import get_logger

logger = get_logger(__name__)


class AutoTagWorker(QThread):
    """自动打标后台线程。

    Signals:
        progress(int, str): 进度回调 (percent, message)。
        finished(dict): 完成回调 (result summary)。
    """

    progress = pyqtSignal(int, str)
    finished = pyqtSignal(dict)

    def __init__(
        self,
        db_manager: Any,
        tag_manager: TagManager,
        image_ids: list[int] | None = None,
        thumb_cache: Any = None,
        force_reanalyze: bool = False,
    ) -> None:
        """初始化自动打标 Worker。

        Args:
            db_manager: 数据库管理器。
            tag_manager: 标签管理器。
            image_ids: 指定图片 ID，None 表示全部。
            thumb_cache: 缩略图缓存，用于查找已生成的缩略图进行分析。
            force_reanalyze: True 表示强制重新分析所有图片（清除旧候选）。
        """
        super().__init__()
        self._db_manager = db_manager
        self._tag_manager = tag_manager
        self._image_ids = image_ids
        self._thumb_cache = thumb_cache
        self._force_reanalyze = force_reanalyze
        self._cancelled = False
        # 延迟到 run() 中创建，确保模型在后台线程内初始化和使用
        # （避免跨线程使用 PyTorch/MediaPipe/SEP 导致段错误）
        self._analyzer = None

    def run(self) -> None:
        """执行自动打标。"""
        try:
            # 在后台线程内创建分析器，避免跨线程使用模型
            if self._analyzer is None:
                self.progress.emit(0, "正在加载分析模型...")
                self._analyzer = ImageAnalyzer()
            if self._image_ids:
                images = [
                    self._db_manager.get_image_by_id(iid)
                    for iid in self._image_ids
                ]
                images = [img for img in images if img is not None]
            else:
                images = self._db_manager.get_all_images()

            total = len(images)
            if total == 0:
                self.finished.emit({"processed": 0, "tagged": 0, "total": 0})
                return

            # 确保自动标签存在
            tag_map: dict[str, int] = {}
            for tag_name in AUTO_TAGS:
                tag = self._tag_manager.get_tag_by_name(tag_name)
                if tag is None:
                    new_id = self._tag_manager.create_tag(tag_name)
                    if new_id:
                        tag_map[tag_name] = new_id
                elif tag.id is not None:
                    tag_map[tag_name] = tag.id

            processed = 0
            tagged = 0
            skipped = 0

            for img in images:
                if self._cancelled:
                    break
                if not img.path or not img.id:
                    processed += 1
                    continue

                # 跳过已有标签或已自动标注过的图片
                existing_tags = self._tag_manager.get_image_tags(img.id)
                existing_candidates = self._db_manager.get_tag_candidates(img.id)
                if (existing_tags or existing_candidates) and not self._force_reanalyze:
                    skipped += 1
                    processed += 1
                    percent = int(processed / total * 100)
                    self.progress.emit(percent, f"自动打标: {processed}/{total} (跳过{skipped})")
                    continue

                # 优先使用缩略图缓存进行分析
                thumb_path = None
                if self._thumb_cache and img.file_hash:
                    thumb_path = self._thumb_cache.get(img.file_hash)

                try:
                    # 传入 EXIF 数据用于快速候选判断
                    exif_data = {
                        "iso": img.iso,
                        "aperture": img.aperture,
                        "shutter_speed": img.shutter_speed,
                        "focal_length": img.focal_length,
                    }
                    # v2.3: 使用详细分析，获取候选标签+置信度
                    result = self._analyzer.auto_tag_detailed(img.path, thumb_path, exif_data)
                    final_tags = result.get("final_tags", [])
                    candidates = result.get("candidates", [])

                    # 保存候选到数据库
                    if candidates:
                        self._db_manager.save_tag_candidates(img.id, candidates)

                    # 仅添加置信度 >= 0.7 的正式标签
                    if final_tags:
                        for tag_name in final_tags:
                            tag_id = tag_map.get(tag_name)
                            if tag_id:
                                self._tag_manager.add_tag_to_image(img.id, tag_id)
                        tagged += 1
                except Exception as exc:
                    logger.debug("自动打标失败: %s, %s", img.filename, exc)

                processed += 1
                percent = int(processed / total * 100)
                self.progress.emit(percent, f"自动打标: {processed}/{total}")

                # 每 10 张图片回收一次内存，防止 GPU/CPU 内存累积导致崩溃
                if processed % 10 == 0:
                    gc.collect()

            self.finished.emit({
                "processed": processed,
                "tagged": tagged,
                "skipped": skipped,
                "total": total,
            })
        except Exception as exc:
            logger.error("自动打标异常: %s", exc, exc_info=True)
            self.finished.emit({"error": str(exc)})

    def cancel(self) -> None:
        """取消任务。"""
        self._cancelled = True
