"""测试 SettingsManager (utils/settings_manager.py)。

测试主题设置和展示图默认参数的持久化、
文件不存在时的默认值、JSON 序列化/反序列化。
"""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from core.showcase_config import ShowcaseConfig


@pytest.fixture
def temp_settings_dir(tmp_path, monkeypatch):
    """将 SETTINGS_FILE_PATH 指向临时目录。"""
    settings_file = tmp_path / "settings.json"
    # patch both SETTINGS_FILE_PATH and APP_DATA_DIR
    import utils.settings_manager as sm_module
    monkeypatch.setattr(sm_module, "SETTINGS_FILE_PATH", settings_file)
    monkeypatch.setattr(sm_module, "APP_DATA_DIR", tmp_path)
    # Also patch config.APP_DATA_DIR used by ensure_app_data_dir
    import config as config_module
    monkeypatch.setattr(config_module, "APP_DATA_DIR", tmp_path)
    return settings_file


class TestSettingsManagerBasic:
    """SettingsManager 基本读写测试。"""

    def test_file_not_exist_returns_defaults(self, temp_settings_dir):
        """文件不存在时 get_theme 返回默认值 'gray'。"""
        from utils.settings_manager import SettingsManager

        sm = SettingsManager()
        assert sm.get_theme() == "gray"

    def test_get_showcase_config_returns_defaults(self, temp_settings_dir):
        """文件不存在时 get_showcase_config 返回默认 ShowcaseConfig。"""
        from utils.settings_manager import SettingsManager

        sm = SettingsManager()
        config = sm.get_showcase_config()
        assert isinstance(config, ShowcaseConfig)
        assert config.aspect_ratio == "16:9"
        assert config.resolution == "3840x2160"
        assert config.bg_color == "#f5f0e6"
        assert config.output_format == "JPEG"

    def test_set_and_get_theme(self, temp_settings_dir):
        """保存主题后重新加载应返回保存的值。"""
        from utils.settings_manager import SettingsManager

        sm = SettingsManager()
        result = sm.set_theme("dai")
        assert result is True

        # 重新加载
        sm2 = SettingsManager()
        assert sm2.get_theme() == "dai"

    def test_set_and_get_showcase_config(self, temp_settings_dir):
        """保存展示图配置后重新加载应返回保存的值。"""
        from utils.settings_manager import SettingsManager

        sm = SettingsManager()
        config = ShowcaseConfig(
            aspect_ratio="4:3",
            resolution="2880x2160",
            bg_color="#FF0000",
            bg_type="color",
            font_family="SimHei",
            output_format="PNG",
        )
        result = sm.set_showcase_config(config)
        assert result is True

        # 重新加载
        sm2 = SettingsManager()
        loaded = sm2.get_showcase_config()
        assert loaded.aspect_ratio == "4:3"
        assert loaded.resolution == "2880x2160"
        assert loaded.bg_color == "#FF0000"
        assert loaded.font_family == "SimHei"
        assert loaded.output_format == "PNG"

    def test_set_showcase_config_excludes_output_path(self, temp_settings_dir):
        """保存展示图配置时应排除 output_path。"""
        from utils.settings_manager import SettingsManager

        sm = SettingsManager()
        config = ShowcaseConfig(output_path="/some/path/out.jpg")
        sm.set_showcase_config(config)

        # 读取原始 JSON 验证 output_path 不在其中
        with open(temp_settings_dir, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert "output_path" not in data.get("showcase", {})

    def test_corrupt_json_returns_defaults(self, temp_settings_dir):
        """JSON 文件损坏时返回默认值。"""
        temp_settings_dir.write_text("{ invalid json }}}", encoding="utf-8")

        from utils.settings_manager import SettingsManager

        sm = SettingsManager()
        assert sm.get_theme() == "gray"
        config = sm.get_showcase_config()
        assert config.aspect_ratio == "16:9"


class TestSettingsManagerGeneric:
    """SettingsManager 通用 get/set 测试。"""

    def test_get_nonexistent_key_returns_default(self, temp_settings_dir):
        """get 不存在的 key 返回默认值。"""
        from utils.settings_manager import SettingsManager

        sm = SettingsManager()
        assert sm.get("nonexistent") is None
        assert sm.get("nonexistent", "fallback") == "fallback"

    def test_set_and_get_generic(self, temp_settings_dir):
        """set 通用值后 get 返回保存的值。"""
        from utils.settings_manager import SettingsManager

        sm = SettingsManager()
        sm.set("custom_key", {"nested": "value"})
        assert sm.get("custom_key") == {"nested": "value"}

    def test_persist_across_instances(self, temp_settings_dir):
        """设置在不同 SettingsManager 实例间持久化。"""
        from utils.settings_manager import SettingsManager

        sm1 = SettingsManager()
        sm1.set_theme("pink")
        sm1.set("custom_key", 42)

        sm2 = SettingsManager()
        assert sm2.get_theme() == "pink"
        assert sm2.get("custom_key") == 42

    def test_json_file_is_valid_json(self, temp_settings_dir):
        """保存后文件应为合法 JSON。"""
        from utils.settings_manager import SettingsManager

        sm = SettingsManager()
        sm.set_theme("blue")
        sm.set_showcase_config(ShowcaseConfig())

        with open(temp_settings_dir, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data, dict)
        assert "theme" in data
        assert "showcase" in data
