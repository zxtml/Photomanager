"""展示图配置数据模型。

ShowcaseConfig：定义展示图的画布比例、分辨率、背景、字体、输出格式等配置。
用于 ShowcaseSettingsDialog 和 ShowcaseGenerator 之间传递参数。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config import (
    SHOWCASE_DEFAULT_ASPECT_RATIO,
    SHOWCASE_DEFAULT_BG_COLOR,
    SHOWCASE_DEFAULT_FONT,
    SHOWCASE_DEFAULT_FORMAT,
    SHOWCASE_DEFAULT_MODE,
    SHOWCASE_DEFAULT_OVERLAY_OPACITY,
    SHOWCASE_DEFAULT_OVERLAY_POSITION,
    SHOWCASE_DEFAULT_RESOLUTION,
)


@dataclass
class ShowcaseConfig:
    """展示图生成配置。

    定义展示图的画布参数、背景样式、字体和输出格式。
    支持底部模式和覆盖模式两种生成方式。
    可通过 SettingsManager 持久化到 settings.json。

    Attributes:
        aspect_ratio: 画布比例（如 "16:9"）。
        resolution: 分辨率字符串（如 "3840x2160"）。
        bg_color: 背景颜色（HEX 格式，如 "#f5f0e6"）。
        bg_type: 背景类型，"color" 或 "image"。
        bg_image_path: 背景图片路径（bg_type 为 "image" 时使用）。
        font_family: 字体族名称。
        font_size: 字体大小（0 表示自适应）。
        output_format: 输出格式，"JPEG" 或 "PNG"。
        output_path: 输出文件路径。
        mode: 生成模式，"bottom"（底部信息条）或 "overlay"（文字叠加图片上）。
        overlay_position: 覆盖模式文字位置，"bottom"/"top_left"/"bottom_right"/"center"。
        overlay_opacity: 覆盖模式背景条不透明度 (0-100)。
        logo_path: 品牌 Logo 文件路径，空字符串表示无。
        logo_enabled: 是否启用 Logo（仅 bottom 模式生效）。
        font_path: 自定义字体文件路径，空字符串表示用系统字体。
    """

    aspect_ratio: str = SHOWCASE_DEFAULT_ASPECT_RATIO
    resolution: str = SHOWCASE_DEFAULT_RESOLUTION
    bg_color: str = SHOWCASE_DEFAULT_BG_COLOR
    bg_type: str = "color"
    bg_image_path: str = ""
    font_family: str = SHOWCASE_DEFAULT_FONT
    font_size: int = 0
    output_format: str = SHOWCASE_DEFAULT_FORMAT
    output_path: str = ""
    mode: str = SHOWCASE_DEFAULT_MODE
    overlay_position: str = SHOWCASE_DEFAULT_OVERLAY_POSITION
    overlay_opacity: int = SHOWCASE_DEFAULT_OVERLAY_OPACITY
    overlay_text_color: str = "white"  # "white" 或 "black"
    overlay_bottom_percent: int = 5  # 距离底部的相对距离百分比 (0=底部, 100=顶部)
    overlay_text_size: int = 0  # 文字大小，0=自适应
    overlay_params: list = field(default_factory=lambda: ["iso", "aperture", "shutter_speed", "focal_length", "lens_model", "camera_model"])  # 选择展示的参数
    logo_path: str = ""
    logo_enabled: bool = False
    font_path: str = ""

    def get_resolution_tuple(self) -> tuple[int, int]:
        """解析分辨率字符串为 (width, height) 元组。

        Returns:
            (width, height) 整数元组。解析失败时返回默认 (3840, 2160)。
        """
        try:
            parts = self.resolution.split("x")
            if len(parts) == 2:
                return (int(parts[0]), int(parts[1]))
        except (ValueError, IndexError):
            pass
        return (3840, 2160)

    def get_scale_ratio(self, width: int, height: int) -> float:
        """计算原图到画布的缩放比例。

        缩放规则：
        - 宽 >= 高 → 缩放到画布宽度的 1/2
        - 宽 < 高 → 缩放到画布宽度的 3/4

        Args:
            width: 原图宽度。
            height: 原图高度。

        Returns:
            缩放比例（0-1 之间）。
        """
        canvas_w, canvas_h = self.get_resolution_tuple()
        target_width = canvas_w * 0.5 if width >= height else canvas_w * 0.75
        if width <= 0:
            return 1.0
        return target_width / width

    @staticmethod
    def from_dict(data: dict[str, Any]) -> ShowcaseConfig:
        """从字典创建 ShowcaseConfig 实例。

        Args:
            data: 包含配置字段的字典。

        Returns:
            ShowcaseConfig 实例。
        """
        return ShowcaseConfig(
            aspect_ratio=data.get("aspect_ratio", SHOWCASE_DEFAULT_ASPECT_RATIO),
            resolution=data.get("resolution", SHOWCASE_DEFAULT_RESOLUTION),
            bg_color=data.get("bg_color", SHOWCASE_DEFAULT_BG_COLOR),
            bg_type=data.get("bg_type", "color"),
            bg_image_path=data.get("bg_image_path", ""),
            font_family=data.get("font_family", SHOWCASE_DEFAULT_FONT),
            font_size=data.get("font_size", 0),
            output_format=data.get("output_format", SHOWCASE_DEFAULT_FORMAT),
            output_path=data.get("output_path", ""),
            mode=data.get("mode", SHOWCASE_DEFAULT_MODE),
            overlay_position=data.get("overlay_position", SHOWCASE_DEFAULT_OVERLAY_POSITION),
            overlay_opacity=data.get("overlay_opacity", SHOWCASE_DEFAULT_OVERLAY_OPACITY),
            overlay_text_color=data.get("overlay_text_color", "white"),
            overlay_bottom_percent=data.get("overlay_bottom_percent", 5),
            overlay_text_size=data.get("overlay_text_size", 0),
            overlay_params=data.get("overlay_params", ["iso", "aperture", "shutter_speed", "focal_length", "lens_model", "camera_model"]),
            logo_path=data.get("logo_path", ""),
            logo_enabled=data.get("logo_enabled", False),
            font_path=data.get("font_path", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        """将配置序列化为字典。

        Returns:
            包含所有配置字段的字典。
        """
        return {
            "aspect_ratio": self.aspect_ratio,
            "resolution": self.resolution,
            "bg_color": self.bg_color,
            "bg_type": self.bg_type,
            "bg_image_path": self.bg_image_path,
            "font_family": self.font_family,
            "font_size": self.font_size,
            "output_format": self.output_format,
            "output_path": self.output_path,
            "mode": self.mode,
            "overlay_position": self.overlay_position,
            "overlay_opacity": self.overlay_opacity,
            "overlay_text_color": self.overlay_text_color,
            "overlay_bottom_percent": self.overlay_bottom_percent,
            "overlay_text_size": self.overlay_text_size,
            "overlay_params": self.overlay_params,
            "logo_path": self.logo_path,
            "logo_enabled": self.logo_enabled,
            "font_path": self.font_path,
        }
