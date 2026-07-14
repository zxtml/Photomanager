"""展示图批量生成工作线程模块。

在后台线程批量生成参数展示图。
"""

from pathlib import Path
from typing import Any

from core.showcase_config import ShowcaseConfig
from core.showcase_generator import ShowcaseGenerator
from database.models import ImageRecord
from utils.logger import get_logger
from workers.base_worker import BaseWorker

logger = get_logger(__name__)


class ShowcaseWorker(BaseWorker):
    """展示图批量生成工作线程。

    遍历图片列表，为每张图片生成带有 EXIF 参数信息的展示图，
    保存到指定输出目录。

    Attributes:
        generator: 展示图生成器实例。
        images_with_paths: (ImageRecord, file_path) 列表。
        output_dir: 输出目录路径。
        config: 展示图配置，为 None 时使用默认配置。
    """

    def __init__(
        self,
        generator: ShowcaseGenerator,
        images_with_paths: list[tuple[ImageRecord, str]],
        output_dir: str | Path,
        config: ShowcaseConfig | None = None,
        parent: Any = None,
    ) -> None:
        """初始化展示图工作线程。

        Args:
            generator: 展示图生成器实例。
            images_with_paths: (ImageRecord, file_path) 列表。
            output_dir: 输出目录路径。
            config: 展示图配置，为 None 时使用默认配置。
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._task_type = "showcase"
        self.generator = generator
        self.images_with_paths = images_with_paths
        self.output_dir = str(output_dir)
        self.config = config

    def run(self) -> None:
        """批量生成展示图。"""
        try:
            total = len(self.images_with_paths)
            if total == 0:
                self.emit_progress(100, "无图片需要生成展示图")
                self.emit_finished({"task_type": "showcase", "generated": 0})
                return

            logger.info("ShowcaseWorker 启动: %d 张图片", total)

            # 确保输出目录存在
            Path(self.output_dir).mkdir(parents=True, exist_ok=True)

            generated = 0
            failed = 0
            output_paths: list[str] = []

            for index, (image, file_path) in enumerate(self.images_with_paths):
                if self.is_cancelled:
                    logger.info("展示图生成被取消")
                    break

                percent = int((index / total) * 100)
                self.emit_progress(percent, f"生成展示图: {image.filename}")

                try:
                    # 构建输出路径
                    output_name = f"showcase_{image.filename}"
                    output_path = str(Path(self.output_dir) / output_name)

                    result_path = self.generator.generate(
                        image, file_path, output_path, self.config
                    )
                    if result_path:
                        generated += 1
                        output_paths.append(result_path)
                    else:
                        failed += 1
                except Exception as exc:
                    logger.error("生成展示图失败: %s, %s", file_path, exc)
                    failed += 1

            self.emit_progress(100, f"展示图生成完成: {generated}/{total}")
            self.emit_finished({
                "task_type": "showcase",
                "generated": generated,
                "failed": failed,
                "total": total,
                "output_paths": output_paths,
            })
            logger.info("ShowcaseWorker 完成: %d/%d", generated, total)

        except Exception as exc:
            logger.error("ShowcaseWorker 异常: %s", exc, exc_info=True)
            self.error.emit(f"展示图生成异常: {exc}")
