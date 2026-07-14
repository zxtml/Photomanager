"""展示图批量生成任务模块。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from core.showcase_config import ShowcaseConfig
from web.tasks.task_base import BaseTask, ProgressCallback
from utils.logger import get_logger

logger = get_logger(__name__)


class ShowcaseTask(BaseTask):
    """批量展示图生成任务。"""

    def __init__(self) -> None:
        super().__init__(name="showcase")

    def run(
        self,
        callback: ProgressCallback,
        service_hub: Any,
        *,
        image_ids: list[int],
        output_dir: str,
        config_dict: dict | None = None,
    ) -> dict[str, Any]:
        """执行批量展示图生成。

        Args:
            callback: 进度回调。
            service_hub: 服务注册中心。
            image_ids: 图片 ID 列表。
            output_dir: 输出目录。
            config_dict: ShowcaseConfig 字典。

        Returns:
            生成结果摘要。
        """
        config = ShowcaseConfig.from_dict(config_dict or {})
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        total = len(image_ids)
        processed = 0
        failed = 0
        outputs: list[str] = []

        for iid in image_ids:
            if callback.is_cancelled():
                break

            img = service_hub.db_manager.get_image_by_id(iid)
            if not img or not img.path:
                failed += 1
                continue

            try:
                out_file = str(output_path / f"showcase_{img.filename}")
                config.output_path = out_file
                result = service_hub.showcase_gen.generate(img, img.path, out_file, config)
                if result:
                    outputs.append(result)
                    processed += 1
                else:
                    failed += 1
            except Exception as exc:
                logger.debug("展示图生成失败: %s, %s", img.filename, exc)
                failed += 1

            callback.update(
                int((processed + failed) / max(total, 1) * 100),
                f"生成展示图: {processed + failed}/{total}",
            )

        callback.update(100, f"完成: {processed} 张, 失败 {failed}")
        return {"processed": processed, "failed": failed, "total": total, "outputs": outputs}
