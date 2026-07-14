"""参数展示图生成模块。

使用 Pillow 创建高分辨率画布，将原图缩放居中放置，
底部绘制半透明信息条叠加 EXIF 参数文字。
格式：ISO 400 | F/11 | 1/2500s | NIKKOR 24-70mm f/4 | Nikon Z5II
"""

from pathlib import Path
from typing import Any

from config import (
    SHOWCASE_BAR_HEIGHT_RATIO,
    SHOWCASE_BG_ALPHA,
    SHOWCASE_FONT_SIZE_RATIO,
    SHOWCASE_JPEG_QUALITY,
)
from core.showcase_config import ShowcaseConfig
from database.models import ImageRecord
from utils.logger import get_logger

logger = get_logger(__name__)


class ShowcaseGenerator:
    """参数展示图生成器。

    在高分辨率画布上居中放置缩放后的原图，
    底部绘制半透明信息条叠加白色参数文字，
    生成带有 EXIF 参数信息的展示图。
    """

    def generate(
        self,
        image: ImageRecord,
        file_path: str | Path,
        output_path: str | Path,
        config: ShowcaseConfig | None = None,
    ) -> str | None:
        """生成参数展示图。

        根据 config.mode 分支：
        - "bottom"：图片 + 底部信息条（当前逻辑），支持 logo
        - "overlay"：文字叠加在图片上，不增加画布高度

        Args:
            image: 图片记录（含 EXIF 参数）。
            file_path: 原图文件路径。
            output_path: 输出文件路径。
            config: 展示图配置，为 None 时使用默认配置。

        Returns:
            输出文件路径字符串，失败返回 None。
        """
        if config is None:
            config = ShowcaseConfig()

        path_str = str(file_path)
        output_str = str(output_path)

        try:
            from PIL import Image as PILImage, ImageDraw, ImageFont

            # 加载原图
            original = self._load_original(path_str)
            if original is None:
                logger.error("无法加载原图: %s", path_str)
                return None

            original = original.convert("RGBA")
            orig_w, orig_h = original.size

            # 计算缩放比例并缩放原图
            scale_ratio = config.get_scale_ratio(orig_w, orig_h)
            new_w = max(1, int(orig_w * scale_ratio))
            new_h = max(1, int(orig_h * scale_ratio))
            scaled = original.resize(
                (new_w, new_h), PILImage.Resampling.LANCZOS
            )
            original.close()

            if config.mode == "overlay":
                # 覆盖模式：画布 = 配置分辨率，绘制背景，图片居中，文字叠加在图片上
                canvas_w, canvas_h = config.get_resolution_tuple()
                canvas = self._create_canvas(canvas_w, canvas_h, config)

                # 绘制背景（纯色或图片）
                self._draw_background(canvas, config, canvas_w, canvas_h)

                # 居中粘贴缩放后的图片
                self._scale_and_place(canvas, scaled, canvas_w, canvas_h, new_w, new_h)
                scaled.close()

                # 绘制叠加文字（在图片区域内）
                self._draw_overlay_text(canvas, image, canvas_w, canvas_h, config)
            else:
                # 底部模式：画布 = 配置分辨率，图片居中 + 底部信息条
                canvas_w, canvas_h = config.get_resolution_tuple()
                canvas = self._create_canvas(canvas_w, canvas_h, config)

                # 绘制背景
                self._draw_background(canvas, config, canvas_w, canvas_h)

                # 居中粘贴缩放后的图片
                self._scale_and_place(canvas, scaled, canvas_w, canvas_h, new_w, new_h)
                scaled.close()

                # 绘制底部信息条
                self._draw_info_bar(
                    canvas, image, canvas_w, canvas_h, new_h, config
                )

            # 保存
            final = canvas.convert("RGB")
            Path(output_str).parent.mkdir(parents=True, exist_ok=True)

            fmt = config.output_format.upper()
            if fmt == "JPEG":
                final.save(output_str, format="JPEG", quality=SHOWCASE_JPEG_QUALITY)
            elif fmt == "PNG":
                final.save(output_str, format="PNG")
            else:
                final.save(output_str, format="JPEG", quality=SHOWCASE_JPEG_QUALITY)

            final.close()
            canvas.close()

            logger.info("展示图生成完成: %s -> %s", path_str, output_str)
            return output_str

        except Exception as exc:
            logger.error("生成展示图失败: %s, %s", path_str, exc, exc_info=True)
            return None

    def _load_original(self, path_str: str):
        """加载原图文件。

        Args:
            path_str: 原图文件路径。

        Returns:
            PIL.Image 对象，失败返回 None。
        """
        try:
            from PIL import Image as PILImage

            return PILImage.open(path_str)
        except Exception as exc:
            logger.error("加载原图失败: %s, %s", path_str, exc)
            return None

    def _create_canvas(
        self,
        width: int,
        height: int,
        config: ShowcaseConfig,
    ):
        """创建画布。

        Args:
            width: 画布宽度。
            height: 画布高度。
            config: 展示图配置。

        Returns:
            PIL.Image (RGBA) 画布对象。
        """
        from PIL import Image as PILImage

        canvas = PILImage.new("RGBA", (width, height), (0, 0, 0, 0))
        return canvas

    def _draw_background(
        self,
        canvas,
        config: ShowcaseConfig,
        width: int,
        height: int,
    ) -> None:
        """绘制画布背景。

        支持纯色背景和图片背景两种模式。

        Args:
            canvas: PIL.Image 画布对象。
            config: 展示图配置。
            width: 画布宽度。
            height: 画布高度。
        """
        from PIL import Image as PILImage, ImageDraw

        if config.bg_type == "image" and config.bg_image_path:
            # 图片背景
            try:
                bg_img = PILImage.open(config.bg_image_path)
                bg_img = bg_img.convert("RGBA")
                bg_img = bg_img.resize((width, height), PILImage.Resampling.LANCZOS)
                canvas.paste(bg_img, (0, 0))
                bg_img.close()
                logger.debug("使用图片背景: %s", config.bg_image_path)
            except Exception as exc:
                logger.warning("背景图片加载失败，使用纯色: %s, %s",
                               config.bg_image_path, exc)
                self._draw_color_background(canvas, config, width, height)
        else:
            # 纯色背景
            self._draw_color_background(canvas, config, width, height)

    def _draw_color_background(
        self,
        canvas,
        config: ShowcaseConfig,
        width: int,
        height: int,
    ) -> None:
        """绘制纯色背景。

        Args:
            canvas: PIL.Image 画布对象。
            config: 展示图配置。
            width: 画布宽度。
            height: 画布高度。
        """
        from PIL import ImageDraw

        draw = ImageDraw.Draw(canvas)
        bg_color = self._hex_to_rgba(config.bg_color, 255)
        draw.rectangle([(0, 0), (width, height)], fill=bg_color)

    def _scale_and_place(
        self,
        canvas,
        scaled_img,
        canvas_w: int,
        canvas_h: int,
        img_w: int,
        img_h: int,
    ) -> None:
        """将缩放后的图片居中粘贴到画布上。

        Args:
            canvas: PIL.Image 画布对象。
            scaled_img: 缩放后的 PIL.Image 对象。
            canvas_w: 画布宽度。
            canvas_h: 画布高度。
            img_w: 缩放后图片宽度。
            img_h: 缩放后图片高度。
        """
        # 计算居中位置（略偏上，为底部信息条留空间）
        bar_height = max(int(canvas_h * SHOWCASE_BAR_HEIGHT_RATIO), 40)
        available_h = canvas_h - bar_height
        x = (canvas_w - img_w) // 2
        y = (available_h - img_h) // 2
        if y < 0:
            y = 0

        # 使用 alpha 通道粘贴
        canvas.paste(scaled_img, (x, y), scaled_img)

    def _draw_info_bar(
        self,
        canvas,
        image: ImageRecord,
        canvas_w: int,
        canvas_h: int,
        img_h: int,
        config: ShowcaseConfig,
    ) -> None:
        """绘制底部半透明信息条和参数文字。

        若 config.logo_enabled 且 logo_path 有效，在信息条左侧粘贴 logo。

        Args:
            canvas: PIL.Image 画布对象。
            image: 图片记录。
            canvas_w: 画布宽度。
            canvas_h: 画布高度。
            img_h: 缩放后图片高度。
            config: 展示图配置。
        """
        from PIL import Image as PILImage, ImageDraw

        bar_height = max(int(canvas_h * SHOWCASE_BAR_HEIGHT_RATIO), 40)

        # 创建半透明信息条
        bar = PILImage.new("RGBA", (canvas_w, bar_height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(bar)
        draw.rectangle(
            [(0, 0), (canvas_w, bar_height)],
            fill=(0, 0, 0, SHOWCASE_BG_ALPHA),
        )

        # 粘贴信息条到画布底部
        canvas.paste(bar, (0, canvas_h - bar_height), bar)
        bar.close()

        # 绘制 logo（如果启用）
        logo_width = 0
        if config.logo_enabled and config.logo_path:
            logo_width = self._draw_logo(canvas, config, bar_height)

        # 绘制参数文字
        params_text = self._format_params_text(image)
        font_size = config.font_size if config.font_size > 0 else max(
            int(canvas_h * SHOWCASE_FONT_SIZE_RATIO), 14
        )
        font = self._load_font(font_size, config.font_family, config.font_path)

        draw = ImageDraw.Draw(canvas)
        text_color = (255, 255, 255, 255)

        # 计算文字位置（水平居中，垂直居中在信息条内）
        try:
            if font is not None:
                text_bbox = draw.textbbox((0, 0), params_text, font=font)
            else:
                text_bbox = draw.textbbox((0, 0), params_text)
            text_w = text_bbox[2] - text_bbox[0]
            text_h = text_bbox[3] - text_bbox[1]
        except Exception:
            text_w = canvas_w * 0.8
            text_h = font_size

        # 如果有 logo，文字从 logo 右侧开始
        if logo_width > 0:
            x = logo_width + 20
        else:
            x = max((canvas_w - text_w) // 2, 10)
        y = canvas_h - bar_height + (bar_height - text_h) // 2

        draw.text((x, y), params_text, fill=text_color, font=font)

    def _draw_overlay_text(
        self,
        canvas,
        image: ImageRecord,
        canvas_w: int,
        canvas_h: int,
        config: ShowcaseConfig,
    ) -> None:
        """在覆盖模式下绘制叠加文字。

        根据 overlay_bottom_percent（距底部百分比）计算文字垂直位置，
        根据 overlay_opacity 创建半透明背景条，
        根据 overlay_params 选择展示的参数内容，
        根据 overlay_text_size 设置文字大小。

        Args:
            canvas: PIL.Image 画布对象。
            image: 图片记录。
            canvas_w: 画布宽度。
            canvas_h: 画布高度。
            config: 展示图配置。
        """
        from PIL import Image as PILImage, ImageDraw

        params_text = self._format_params_text(image, config.overlay_params)

        # 文字大小：用户指定 > 自适应
        if config.overlay_text_size > 0:
            font_size = config.overlay_text_size
        elif config.font_size > 0:
            font_size = config.font_size
        else:
            font_size = max(int(canvas_h * SHOWCASE_FONT_SIZE_RATIO), 14)
        font = self._load_font(font_size, config.font_family, config.font_path)

        draw = ImageDraw.Draw(canvas)

        # 计算文字尺寸
        try:
            if font is not None:
                text_bbox = draw.textbbox((0, 0), params_text, font=font)
            else:
                text_bbox = draw.textbbox((0, 0), params_text)
            text_w = text_bbox[2] - text_bbox[0]
            text_h = text_bbox[3] - text_bbox[1]
        except Exception:
            text_w = int(canvas_w * 0.8)
            text_h = font_size

        padding = max(int(canvas_h * 0.01), 10)

        # 根据距底部百分比计算垂直位置
        # percent=0 → 底部, percent=100 → 顶部
        percent = max(0, min(100, config.overlay_bottom_percent))
        bg_h = text_h + padding * 2
        # 文字背景条底部 Y 坐标
        bg_bottom = canvas_h - int((canvas_h - bg_h) * percent / 100) - 1
        bg_bottom = max(bg_h, min(bg_bottom, canvas_h))
        bg_y = bg_bottom - bg_h
        bg_x = 0
        bg_w = canvas_w
        text_x = max((canvas_w - text_w) // 2, padding)
        text_y = bg_y + padding

        # 绘制半透明背景条
        opacity = config.overlay_opacity
        if opacity > 0:
            alpha = int(255 * opacity / 100)
            overlay = PILImage.new("RGBA", (bg_w, bg_h), (0, 0, 0, 0))
            overlay_draw = ImageDraw.Draw(overlay)
            overlay_draw.rectangle(
                [(0, 0), (bg_w, bg_h)],
                fill=(0, 0, 0, alpha),
            )
            canvas.paste(overlay, (bg_x, bg_y), overlay)
            overlay.close()

        # 绘制文字（用户选择的颜色）
        if config.overlay_text_color == "black":
            text_color = (0, 0, 0, 255)
        else:
            text_color = (255, 255, 255, 255)
        draw.text((text_x, text_y), params_text, fill=text_color, font=font)

    def _draw_logo(
        self,
        canvas,
        config: ShowcaseConfig,
        bar_height: int,
    ) -> int:
        """在信息条左侧粘贴品牌 logo。

        Args:
            canvas: PIL.Image 画布对象。
            config: 展示图配置。
            bar_height: 信息条高度。

        Returns:
            logo 占用的宽度（0 表示未粘贴 logo）。
        """
        from PIL import Image as PILImage

        try:
            logo = PILImage.open(config.logo_path)
            logo = logo.convert("RGBA")

            # 缩放到信息条高度
            logo_ratio = logo.width / logo.height if logo.height > 0 else 1
            target_h = int(bar_height * 0.6)
            target_w = int(target_h * logo_ratio)
            if target_w > 0 and target_h > 0:
                logo = logo.resize(
                    (target_w, target_h), PILImage.Resampling.LANCZOS
                )

                # 粘贴到信息条左侧
                canvas_h = canvas.height
                paste_y = canvas_h - bar_height + (bar_height - target_h) // 2
                paste_x = 20  # 左边距

                canvas.paste(logo, (paste_x, paste_y), logo)
                logo.close()

                logger.debug("Logo 粘贴成功: %s", config.logo_path)
                return paste_x + target_w
            else:
                logo.close()
                return 0
        except Exception as exc:
            logger.debug("Logo 加载失败，静默跳过: %s, %s", config.logo_path, exc)
            return 0

    def _format_params_text(self, image: ImageRecord, selected_params: list[str] | None = None) -> str:
        """格式化参数文字。

        格式：ISO 400 | F/11 | 1/2500s | NIKKOR 24-70mm f/4 | Nikon Z5II
        使用管道符分隔，缺失字段自动跳过。

        Args:
            image: 图片记录。
            selected_params: 选择的参数列表，元素为 "iso"/"aperture"/"shutter_speed"/
                "focal_length"/"lens_model"/"camera_model"。
                为 None 或空列表时显示全部。

        Returns:
            格式化后的参数文字字符串。
        """
        # 默认显示全部参数
        if not selected_params:
            selected_params = ["iso", "aperture", "shutter_speed",
                               "focal_length", "lens_model", "camera_model"]

        parts: list[str] = []

        if "iso" in selected_params and image.iso:
            parts.append(f"ISO {image.iso}")
        if "aperture" in selected_params and image.aperture:
            parts.append(image.aperture)
        if "shutter_speed" in selected_params and image.shutter_speed:
            parts.append(image.shutter_speed)
        if "focal_length" in selected_params and image.focal_length:
            parts.append(image.focal_length)
        if "lens_model" in selected_params and image.lens_model:
            parts.append(image.lens_model)
        if "camera_model" in selected_params and image.camera_model:
            parts.append(image.camera_model)

        if not parts:
            return "无 EXIF 信息"

        # 使用管道符分隔
        return " | ".join(parts)

    def _load_font(self, size: int, font_family: str = "", font_path: str = ""):
        """加载合适大小的字体。

        优先检查 font_path 自定义字体文件，其次使用 font_family 系统字体，
        最终回退默认字体。

        Args:
            size: 字体大小。
            font_family: 字体族名称（如 "Microsoft YaHei"）。
            font_path: 自定义字体文件路径（如 "custom.ttf"），优先使用。

        Returns:
            PIL ImageFont 对象。
        """
        from PIL import ImageFont

        # 优先检查自定义字体文件
        if font_path:
            try:
                if Path(font_path).exists():
                    return ImageFont.truetype(font_path, size)
            except Exception as exc:
                logger.debug("自定义字体加载失败: %s, %s", font_path, exc)

        import platform

        system = platform.system()
        font_candidates: list[str] = []

        # 根据字体族名称和系统构建候选列表
        if font_family:
            if system == "Windows":
                font_map = {
                    "Microsoft YaHei": "C:/Windows/Fonts/msyh.ttc",
                    "SimHei": "C:/Windows/Fonts/simhei.ttf",
                    "SimSun": "C:/Windows/Fonts/simsun.ttc",
                    "KaiTi": "C:/Windows/Fonts/kaiti.ttf",
                    "Arial": "C:/Windows/Fonts/arial.ttf",
                }
                if font_family in font_map:
                    font_candidates.append(font_map[font_family])
            elif system == "Darwin":
                font_map = {
                    "PingFang SC": "/System/Library/Fonts/PingFang.ttc",
                    "Helvetica": "/System/Library/Fonts/Helvetica.ttc",
                }
                if font_family in font_map:
                    font_candidates.append(font_map[font_family])

        # 系统默认候选
        if system == "Windows":
            font_candidates.extend([
                "C:/Windows/Fonts/msyh.ttc",
                "C:/Windows/Fonts/simhei.ttf",
                "C:/Windows/Fonts/arial.ttf",
            ])
        elif system == "Linux":
            font_candidates.extend([
                "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            ])
        else:  # Darwin (macOS)
            font_candidates.extend([
                "/System/Library/Fonts/PingFang.ttc",
                "/System/Library/Fonts/Helvetica.ttc",
            ])

        for font_path in font_candidates:
            try:
                if Path(font_path).exists():
                    return ImageFont.truetype(font_path, size)
            except Exception:
                continue

        # 回退到默认字体
        try:
            return ImageFont.load_default()
        except Exception:
            return None

    @staticmethod
    def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
        """将 HEX 颜色字符串转换为 RGBA 元组。

        Args:
            hex_color: HEX 颜色字符串（如 "#f5f0e6"）。
            alpha: 透明度 (0-255)。

        Returns:
            (r, g, b, a) 元组。
        """
        try:
            hex_clean = hex_color.lstrip("#")
            if len(hex_clean) == 3:
                hex_clean = "".join(c * 2 for c in hex_clean)
            r = int(hex_clean[0:2], 16)
            g = int(hex_clean[2:4], 16)
            b = int(hex_clean[4:6], 16)
            return (r, g, b, alpha)
        except (ValueError, IndexError):
            return (245, 240, 230, alpha)
