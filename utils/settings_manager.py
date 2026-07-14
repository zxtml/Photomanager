"""设置管理器模块。

SettingsManager：管理 ~/.photomanager/settings.json 的读写，
持久化主题选择和展示图默认参数。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from config import APP_DATA_DIR, ensure_app_data_dir
from core.showcase_config import ShowcaseConfig
from utils.logger import get_logger

logger = get_logger(__name__)

# 设置文件路径
SETTINGS_FILE_NAME: str = "settings.json"
SETTINGS_FILE_PATH: Path = APP_DATA_DIR / SETTINGS_FILE_NAME


class SettingsManager:
    """设置管理器。

    负责 ~/.photomanager/settings.json 的读写，
    持久化用户偏好设置（主题选择、展示图默认参数等）。

    settings.json 结构：
    {
        "theme": {"current": "gray"},
        "showcase": {
            "aspect_ratio": "16:9",
            "resolution": "3840x2160",
            "bg_color": "#f5f0e6",
            "bg_type": "color",
            "bg_image_path": "",
            "font_family": "Microsoft YaHei",
            "font_size": 0,
            "output_format": "JPEG"
        }
    }

    Attributes:
        _settings: 内存中的设置字典。
    """

    def __init__(self) -> None:
        """初始化设置管理器，加载已有设置文件。"""
        self._settings: dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        """从 settings.json 加载设置。

        文件不存在或解析失败时使用默认空字典。
        """
        try:
            if SETTINGS_FILE_PATH.exists():
                with open(SETTINGS_FILE_PATH, "r", encoding="utf-8") as f:
                    self._settings = json.load(f)
                logger.info("设置文件加载成功: %s", SETTINGS_FILE_PATH)
            else:
                self._settings = {}
                logger.info("设置文件不存在，使用默认设置")
        except (json.JSONDecodeError, OSError) as exc:
            logger.error("设置文件加载失败: %s, %s", SETTINGS_FILE_PATH, exc)
            self._settings = {}

    def _save(self) -> bool:
        """保存设置到 settings.json。

        Returns:
            是否保存成功。
        """
        try:
            ensure_app_data_dir()
            with open(SETTINGS_FILE_PATH, "w", encoding="utf-8") as f:
                json.dump(self._settings, f, ensure_ascii=False, indent=2)
            logger.info("设置文件保存成功: %s", SETTINGS_FILE_PATH)
            return True
        except OSError as exc:
            logger.error("设置文件保存失败: %s, %s", SETTINGS_FILE_PATH, exc)
            return False

    def get_theme(self) -> str:
        """获取当前主题键名。

        Returns:
            主题键名，未设置时返回 "gray"。
        """
        theme_section = self._settings.get("theme", {})
        return theme_section.get("current", "gray")

    def set_theme(self, theme_key: str) -> bool:
        """设置当前主题。

        Args:
            theme_key: 主题键名。

        Returns:
            是否保存成功。
        """
        if "theme" not in self._settings:
            self._settings["theme"] = {}
        self._settings["theme"]["current"] = theme_key
        return self._save()

    def get_showcase_config(self) -> ShowcaseConfig:
        """获取展示图默认配置。

        Returns:
            ShowcaseConfig 实例。
        """
        showcase_section = self._settings.get("showcase", {})
        return ShowcaseConfig.from_dict(showcase_section)

    def set_showcase_config(self, config: ShowcaseConfig) -> bool:
        """保存展示图默认配置。

        Args:
            config: ShowcaseConfig 实例。

        Returns:
            是否保存成功。
        """
        # 序列化时排除 output_path（每次生成时动态指定）
        data = config.to_dict()
        data.pop("output_path", None)
        self._settings["showcase"] = data
        return self._save()

    def get(self, key: str, default: Any = None) -> Any:
        """获取任意设置值。

        Args:
            key: 设置键名。
            default: 默认值。

        Returns:
            设置值，不存在时返回 default。
        """
        return self._settings.get(key, default)

    def set(self, key: str, value: Any) -> bool:
        """设置任意值并保存。

        Args:
            key: 设置键名。
            value: 设置值。

        Returns:
            是否保存成功。
        """
        self._settings[key] = value
        return self._save()
