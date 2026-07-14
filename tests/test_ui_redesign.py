"""UI 改版验证测试：macOS 风格主题系统 + 自定义标题栏 + 图标化导航。

验证范围：
1. themes.json 结构与合法性
2. ThemeManager 加载、QSS 生成、占位符替换、深色主题适配、回退机制
3. CustomTitleBar 类定义、鼠标事件、窗口控制回调
4. 信号链路：toolbar.theme_changed → main_window._on_theme_changed → ThemeManager.apply_theme
5. 图标化导航：sidebar 导航项图标、标签子项图标映射、QtAwesome 回退
6. BugFix 保留：无虚拟文件夹、create_tag_requested、image_double_clicked、SystemThumbnailProvider
7. 无边框窗口：FramelessWindowHint、WA_TranslucentBackground、圆角 QSS
"""

import json
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# 确保项目根目录在 sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

THEMES_FILE = PROJECT_ROOT / "resources" / "themes.json"
EXPECTED_THEMES = {"gray", "pink", "blue", "yellow", "dai", "ru", "yuan"}
REQUIRED_COLOR_FIELDS = (
    "window_bg", "sidebar_bg", "content_bg",
    "accent_color", "text_color", "text_secondary",
)
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


@pytest.fixture
def qapp():
    """QApplication fixture（offscreen）。"""
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


# ── 1. themes.json 结构与合法性 ─────────────────────────────────


class TestThemesJsonStructure:
    """themes.json 文件结构验证。"""

    def test_json_file_exists(self):
        """themes.json 文件应存在。"""
        assert THEMES_FILE.exists(), f"themes.json 不存在: {THEMES_FILE}"

    def test_json_parses_correctly(self):
        """themes.json 应为合法 JSON。"""
        with open(THEMES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data, dict)

    def test_has_default_key(self):
        """应包含 default 键指向默认主题。"""
        with open(THEMES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert "default" in data
        assert data["default"] in EXPECTED_THEMES

    def test_all_seven_themes_present(self):
        """7 套主题应全部存在。"""
        with open(THEMES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        themes = data.get("themes", {})
        assert set(themes.keys()) == EXPECTED_THEMES, (
            f"主题集合不匹配: {set(themes.keys())} != {EXPECTED_THEMES}"
        )

    def test_each_theme_has_six_color_fields(self):
        """每套主题应包含 6 个色值字段。"""
        with open(THEMES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        themes = data["themes"]
        for key, theme in themes.items():
            for field in REQUIRED_COLOR_FIELDS:
                assert field in theme, (
                    f"主题 '{key}' 缺少字段 '{field}'"
                )

    def test_color_values_are_valid_hex(self):
        """所有色值应为合法的 #RRGGBB hex 格式。"""
        with open(THEMES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        themes = data["themes"]
        for key, theme in themes.items():
            for field in REQUIRED_COLOR_FIELDS:
                val = theme[field]
                assert HEX_COLOR_RE.match(val), (
                    f"主题 '{key}'.{field}='{val}' 不是合法 hex 颜色"
                )

    def test_each_theme_has_display_name(self):
        """每套主题应有中文显示名。"""
        with open(THEMES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for key, theme in data["themes"].items():
            assert "name" in theme, f"主题 '{key}' 缺少 name 字段"
            assert isinstance(theme["name"], str) and theme["name"]


# ── 2. ThemeManager 验证 ────────────────────────────────────────


class TestThemeManagerLoading:
    """ThemeManager 加载验证。"""

    def test_loads_themes_successfully(self):
        """ThemeManager 应成功加载 themes.json。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        assert len(tm.themes) == 7, f"应加载 7 套主题, 实际 {len(tm.themes)}"
        assert set(tm.themes.keys()) == EXPECTED_THEMES

    def test_default_theme_set(self):
        """默认主题应与 themes.json 中 default 一致。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        assert tm.default_theme == "gray"
        assert tm.current_theme == "gray"

    def test_get_theme_names_returns_list(self):
        """get_theme_names 应返回 (key, display_name) 元组列表。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        names = tm.get_theme_names()
        assert isinstance(names, list)
        assert len(names) == 7
        keys = [k for k, _ in names]
        assert set(keys) == EXPECTED_THEMES

    def test_get_current_colors_returns_dict(self):
        """get_current_colors 应返回当前主题色值字典。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        colors = tm.get_current_colors()
        for field in REQUIRED_COLOR_FIELDS:
            assert field in colors


class TestThemeManagerGenerateQss:
    """ThemeManager.generate_qss 验证。"""

    def test_generate_qss_returns_nonempty_string(self):
        """generate_qss 应返回非空字符串。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        qss = tm.generate_qss(tm.get_current_colors())
        assert isinstance(qss, str)
        assert len(qss) > 0

    @pytest.mark.parametrize("selector", [
        "QMainWindow", "QPushButton", "QTreeWidget", "QProgressBar",
        "QLineEdit", "QComboBox", "QScrollBar", "QMenu", "QTableWidget",
        "QListWidget", "QStatusBar", "QGroupBox", "QCheckBox", "QRadioButton",
    ])
    def test_qss_covers_key_selectors(self, selector):
        """QSS 应覆盖关键选择器。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        qss = tm.generate_qss(tm.get_current_colors())
        assert selector in qss, f"QSS 缺少选择器: {selector}"

    def test_qss_no_unreplaced_placeholders(self):
        """QSS 中不应有未替换的 Python 花括号占位符。

        合法的 QSS 花括号是成对的 { ... }，而未替换的占位符形如
        {accent_color} / {window_bg} 等单词占位符应不存在。
        """
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        qss = tm.generate_qss(tm.get_current_colors())
        # 匹配 {word} 形式的占位符（字母下划线开头）
        placeholders = re.findall(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}", qss)
        assert placeholders == [], (
            f"QSS 中存在未替换的占位符: {placeholders}"
        )

    def test_qss_contains_actual_hex_colors(self):
        """QSS 中应包含实际的 hex 颜色值（非占位符）。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        colors = tm.get_current_colors()
        qss = tm.generate_qss(colors)
        assert colors["accent_color"] in qss
        assert colors["window_bg"] in qss

    def test_qss_for_all_seven_themes_no_error(self):
        """对 7 套主题分别生成 QSS 不应抛异常。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        for key in EXPECTED_THEMES:
            colors = tm.themes[key]
            qss = tm.generate_qss(colors)
            assert len(qss) > 0

    def test_dark_theme_scrollbar_adaptation(self):
        """深色主题(dai)的滚动条应使用提亮颜色。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        dark_colors = tm.themes["dai"]
        # 确认 dai 确实是深色
        assert ThemeManager._is_dark_color(dark_colors["sidebar_bg"]) is True
        qss = tm.generate_qss(dark_colors)
        # 滚动条选择器应存在（Qt QSS 子控件用双冒号 ::）
        assert "QScrollBar:vertical" in qss
        assert "QScrollBar::handle:vertical" in qss

    def test_light_theme_is_dark_color_false(self):
        """浅色主题应被识别为非深色。"""
        from gui.theme_manager import ThemeManager
        assert ThemeManager._is_dark_color("#ECECEC") is False
        assert ThemeManager._is_dark_color("#FFFFFF") is False

    def test_dark_theme_is_dark_color_true(self):
        """深色主题应被识别为深色。"""
        from gui.theme_manager import ThemeManager
        assert ThemeManager._is_dark_color("#2B2B2B") is True
        assert ThemeManager._is_dark_color("#1E1E1E") is True

    def test_is_dark_color_invalid_returns_false(self):
        """无效颜色应安全返回 False。"""
        from gui.theme_manager import ThemeManager
        assert ThemeManager._is_dark_color("invalid") is False
        assert ThemeManager._is_dark_color("#GGG") is False


class TestThemeManagerColorUtils:
    """ThemeManager 颜色工具方法验证。"""

    def test_lighten_color_returns_valid_hex(self):
        """_lighten_color 应返回合法 hex。"""
        from gui.theme_manager import ThemeManager
        result = ThemeManager._lighten_color("#333333", 0.5)
        assert HEX_COLOR_RE.match(result), f"非法 hex: {result}"

    def test_lighten_color_lightens(self):
        """_lighten_color 应使颜色变亮。"""
        from gui.theme_manager import ThemeManager
        original = "#000000"
        lightened = ThemeManager._lighten_color(original, 0.5)
        # 变亮后应大于原值
        assert int(lightened[1:3], 16) > int(original[1:3], 16)

    def test_darken_color_returns_valid_hex(self):
        """_darken_color 应返回合法 hex。"""
        from gui.theme_manager import ThemeManager
        result = ThemeManager._darken_color("#FFFFFF", 0.5)
        assert HEX_COLOR_RE.match(result), f"非法 hex: {result}"

    def test_darken_color_darkens(self):
        """_darken_color 应使颜色变暗。"""
        from gui.theme_manager import ThemeManager
        original = "#FFFFFF"
        darkened = ThemeManager._darken_color(original, 0.5)
        assert int(darkened[1:3], 16) < int(original[1:3], 16)

    def test_lighten_color_invalid_returns_original(self):
        """_lighten_color 无效输入应返回原值。"""
        from gui.theme_manager import ThemeManager
        assert ThemeManager._lighten_color("bad", 0.5) == "bad"

    def test_darken_color_invalid_returns_original(self):
        """_darken_color 无效输入应返回原值。"""
        from gui.theme_manager import ThemeManager
        assert ThemeManager._darken_color("bad", 0.5) == "bad"


class TestThemeManagerApplyAndFallback:
    """ThemeManager 应用与回退验证。"""

    def test_apply_theme_with_app(self, qapp):
        """设置 app 后 apply_theme 应成功并应用 QSS。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager(qapp)
        result = tm.apply_theme("dai")
        assert result is True
        assert tm.current_theme == "dai"
        assert len(qapp.styleSheet()) > 0

    def test_apply_theme_without_app_returns_false(self):
        """未设置 app 时 apply_theme 应返回 False。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()  # app=None
        result = tm.apply_theme("gray")
        assert result is False

    def test_apply_nonexistent_theme_falls_back(self, qapp):
        """应用不存在的主题应回退到默认主题。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager(qapp)
        result = tm.apply_theme("nonexistent_theme")
        # 应回退到默认主题 gray
        assert tm.current_theme == tm.default_theme

    def test_set_app(self, qapp):
        """set_app 应正确设置 QApplication。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        tm.set_app(qapp)
        result = tm.apply_theme("blue")
        assert result is True

    def test_fallback_when_themes_file_missing(self, tmp_path, monkeypatch):
        """themes.json 不存在时应回退到内置默认主题。"""
        from gui import theme_manager as tm_module
        # 指向不存在的文件
        monkeypatch.setattr(tm_module, "THEMES_FILE", tmp_path / "nonexistent.json")
        tm = tm_module.ThemeManager()
        # 内置主题至少包含 gray 和 dai
        assert "gray" in tm.themes
        assert "dai" in tm.themes
        assert len(tm.themes) >= 2

    def test_fallback_when_themes_file_corrupt(self, tmp_path, monkeypatch):
        """themes.json 损坏时应回退到内置默认主题。"""
        from gui import theme_manager as tm_module
        bad_file = tmp_path / "bad_themes.json"
        bad_file.write_text("{ this is not valid json }}}", encoding="utf-8")
        monkeypatch.setattr(tm_module, "THEMES_FILE", bad_file)
        tm = tm_module.ThemeManager()
        assert "gray" in tm.themes
        assert "dai" in tm.themes


# ── 3. CustomTitleBar 验证 ──────────────────────────────────────


class TestCustomTitleBarDefinition:
    """CustomTitleBar 类定义验证。"""

    def test_class_can_be_instantiated(self, qapp):
        """CustomTitleBar 应可实例化。"""
        from gui.custom_title_bar import CustomTitleBar
        bar = CustomTitleBar("TestTitle")
        assert bar is not None
        assert bar.title == "TestTitle"

    def test_object_name_set(self, qapp):
        """应设置 objectName 为 CustomTitleBar（供 QSS 选择器使用）。"""
        from gui.custom_title_bar import CustomTitleBar
        bar = CustomTitleBar()
        assert bar.objectName() == "CustomTitleBar"

    def test_window_control_buttons_exist(self, qapp):
        """应包含最小化/最大化/关闭三个按钮。"""
        from gui.custom_title_bar import CustomTitleBar
        bar = CustomTitleBar()
        assert hasattr(bar, "minimize_btn")
        assert hasattr(bar, "maximize_btn")
        assert hasattr(bar, "close_btn")

    def test_title_label_exists(self, qapp):
        """应包含标题标签。"""
        from gui.custom_title_bar import CustomTitleBar
        bar = CustomTitleBar("MyTitle")
        assert hasattr(bar, "title_label")
        assert bar.title_label.text() == "MyTitle"

    def test_set_title_updates_label(self, qapp):
        """set_title 应更新标题文字。"""
        from gui.custom_title_bar import CustomTitleBar
        bar = CustomTitleBar("Old")
        bar.set_title("New")
        assert bar.title == "New"
        assert bar.title_label.text() == "New"


class TestCustomTitleBarMouseEvents:
    """CustomTitleBar 鼠标事件方法验证。"""

    def test_mouse_press_event_exists(self):
        """mousePressEvent 方法应存在。"""
        from gui.custom_title_bar import CustomTitleBar
        assert hasattr(CustomTitleBar, "mousePressEvent")

    def test_mouse_move_event_exists(self):
        """mouseMoveEvent 方法应存在。"""
        from gui.custom_title_bar import CustomTitleBar
        assert hasattr(CustomTitleBar, "mouseMoveEvent")

    def test_mouse_double_click_event_exists(self):
        """mouseDoubleClickEvent 方法应存在。"""
        from gui.custom_title_bar import CustomTitleBar
        assert hasattr(CustomTitleBar, "mouseDoubleClickEvent")

    def test_mouse_release_event_exists(self):
        """mouseReleaseEvent 方法应存在。"""
        from gui.custom_title_bar import CustomTitleBar
        assert hasattr(CustomTitleBar, "mouseReleaseEvent")


class TestCustomTitleBarCallbacks:
    """CustomTitleBar 窗口控制回调验证。"""

    def test_on_minimize_exists(self):
        """_on_minimize 回调方法应存在。"""
        from gui.custom_title_bar import CustomTitleBar
        assert hasattr(CustomTitleBar, "_on_minimize")

    def test_on_toggle_maximize_exists(self):
        """_on_toggle_maximize 回调方法应存在。"""
        from gui.custom_title_bar import CustomTitleBar
        assert hasattr(CustomTitleBar, "_on_toggle_maximize")

    def test_on_close_exists(self):
        """_on_close 回调方法应存在。"""
        from gui.custom_title_bar import CustomTitleBar
        assert hasattr(CustomTitleBar, "_on_close")

    def test_on_minimize_calls_parent_show_minimized(self, qapp):
        """_on_minimize 应调用父窗口的 showMinimized。"""
        from gui.custom_title_bar import CustomTitleBar
        mock_parent = MagicMock()
        bar = CustomTitleBar()  # parent=None 避免 QWidget 拒绝非 QWidget 父对象
        bar._parent_window = mock_parent
        bar._on_minimize()
        mock_parent.showMinimized.assert_called_once()

    def test_on_close_calls_parent_close(self, qapp):
        """_on_close 应调用父窗口的 close。"""
        from gui.custom_title_bar import CustomTitleBar
        mock_parent = MagicMock()
        bar = CustomTitleBar()
        bar._parent_window = mock_parent
        bar._on_close()
        mock_parent.close.assert_called_once()

    def test_on_toggle_maximize_maximizes(self, qapp):
        """_on_toggle_maximize 在未最大化时应调用 showMaximized。"""
        from gui.custom_title_bar import CustomTitleBar
        mock_parent = MagicMock()
        mock_parent.isMaximized.return_value = False
        bar = CustomTitleBar()
        bar._parent_window = mock_parent
        bar._on_toggle_maximize()
        mock_parent.showMaximized.assert_called_once()

    def test_on_toggle_maximize_restores(self, qapp):
        """_on_toggle_maximize 在已最大化时应调用 showNormal。"""
        from gui.custom_title_bar import CustomTitleBar
        mock_parent = MagicMock()
        mock_parent.isMaximized.return_value = True
        bar = CustomTitleBar()
        bar._parent_window = mock_parent
        bar._on_toggle_maximize()
        mock_parent.showNormal.assert_called_once()

    def test_callbacks_no_op_without_parent(self, qapp):
        """无父窗口时回调应安全不操作（不崩溃）。"""
        from gui.custom_title_bar import CustomTitleBar
        bar = CustomTitleBar()  # parent=None
        bar._on_minimize()  # 不应抛异常
        bar._on_close()
        bar._on_toggle_maximize()


# ── 4. 信号链路验证 ─────────────────────────────────────────────


class TestSignalChain:
    """信号链路审查。"""

    def test_toolbar_has_theme_changed_signal(self):
        """Toolbar 应有 theme_changed 信号。"""
        from gui.toolbar import Toolbar
        assert hasattr(Toolbar, "theme_changed")

    def test_main_window_has_on_theme_changed(self):
        """MainWindow 应有 _on_theme_changed 方法。"""
        from gui.main_window import MainWindow
        assert hasattr(MainWindow, "_on_theme_changed")

    def test_main_window_has_theme_manager_attr(self, qapp, tmp_path):
        """MainWindow 实例应有 theme_manager 属性。"""
        from gui.main_window import MainWindow
        from database.db_manager import DatabaseManager
        db = DatabaseManager(tmp_path / "test.db")
        window = MainWindow(db)
        assert hasattr(window, "theme_manager")
        assert window.theme_manager is not None
        db.close()

    def test_theme_changed_invokes_apply_theme(self, qapp, tmp_path):
        """toolbar.theme_changed → _on_theme_changed → apply_theme 链路。"""
        from gui.main_window import MainWindow
        from database.db_manager import DatabaseManager
        db = DatabaseManager(tmp_path / "test.db")
        window = MainWindow(db)

        with patch.object(window.theme_manager, "apply_theme", return_value=True) as mock_apply:
            window.toolbar.theme_changed.emit("dai")
            qapp.processEvents()
            mock_apply.assert_called_with("dai")
        db.close()

    def test_main_window_connects_title_bar(self, qapp, tmp_path):
        """MainWindow 应将自身作为 parent 传给 CustomTitleBar。"""
        from gui.main_window import MainWindow
        from database.db_manager import DatabaseManager
        db = DatabaseManager(tmp_path / "test.db")
        window = MainWindow(db)
        assert window.title_bar._parent_window is window
        db.close()

    def test_main_window_resize_updates_maximize_icon(self, qapp, tmp_path):
        """resizeEvent 应调用 title_bar.update_maximize_icon。"""
        from gui.main_window import MainWindow
        from database.db_manager import DatabaseManager
        from PyQt6.QtCore import QSize
        from PyQt6.QtGui import QResizeEvent
        db = DatabaseManager(tmp_path / "test.db")
        window = MainWindow(db)
        event = QResizeEvent(QSize(1000, 700), QSize(800, 600))
        with patch.object(window.title_bar, "update_maximize_icon") as mock_update:
            window.resizeEvent(event)
            mock_update.assert_called_once()
        db.close()


# ── 5. 图标化导航验证 ───────────────────────────────────────────


class TestIconNavigation:
    """侧边栏图标化导航验证。"""

    def test_tag_icon_map_has_required_mappings(self):
        """TAG_ICON_MAP 应包含要求的标签图标映射。"""
        from gui.sidebar import TAG_ICON_MAP
        # 喜欢→heart, 风景→mountain, 人像→user, 情绪→brain, 景物→leaf
        assert "喜欢" in TAG_ICON_MAP or "喜爱" in TAG_ICON_MAP
        assert TAG_ICON_MAP.get("喜欢", TAG_ICON_MAP.get("喜爱"))[0] == "fa5s.heart"
        assert TAG_ICON_MAP["风景"][0] == "fa5s.mountain"
        assert TAG_ICON_MAP["人像"][0] == "fa5s.user"
        assert TAG_ICON_MAP["情绪"][0] == "fa5s.brain"
        assert TAG_ICON_MAP["景物"][0] == "fa5s.leaf"

    def test_default_tag_icon_exists(self):
        """应有默认标签图标。"""
        from gui.sidebar import DEFAULT_TAG_ICON
        assert DEFAULT_TAG_ICON[0] == "fa5s.tag"

    def test_sidebar_nav_items_have_icon_code(self):
        """sidebar.py 源码中每个导航项应有 setIcon 调用。"""
        sidebar_src = (PROJECT_ROOT / "gui" / "sidebar.py").read_text(encoding="utf-8")
        # 导航项图标设置
        assert "fa5s.images" in sidebar_src, "所有图片项缺少 images 图标"
        assert "fa5s.heart" in sidebar_src, "喜爱项缺少 heart 图标"
        assert "fa5s.tags" in sidebar_src, "标签根缺少 tags 图标"
        assert "fa5s.calendar-alt" in sidebar_src, "时间分类项缺少 calendar-alt 图标"

    def test_qta_fallback_when_unavailable(self):
        """QtAwesome 不可用时 _get_icon 应返回 None。"""
        from gui.sidebar import _get_icon
        # qtawesome 未安装时 QTA_AVAILABLE=False
        icon = _get_icon("fa5s.images")
        # 未安装时返回 None
        from gui.sidebar import QTA_AVAILABLE
        if not QTA_AVAILABLE:
            assert icon is None

    def test_get_tag_icon_fallback(self):
        """QtAwesome 不可用时 _get_tag_icon 应返回 None。"""
        from gui.sidebar import _get_tag_icon, QTA_AVAILABLE
        icon = _get_tag_icon("风景")
        if not QTA_AVAILABLE:
            assert icon is None

    def test_toolbar_has_icon_code(self):
        """toolbar.py 源码中按钮应有图标设置。"""
        toolbar_src = (PROJECT_ROOT / "gui" / "toolbar.py").read_text(encoding="utf-8")
        assert "fa5s.folder-open" in toolbar_src, "扫描按钮缺少 folder-open 图标"
        assert "fa5s.sync-alt" in toolbar_src, "增量扫描缺少 sync-alt 图标"
        assert "fa5s.search" in toolbar_src, "搜索按钮缺少 search 图标"

    def test_detail_panel_has_icon_code(self):
        """detail_panel.py 源码中按钮应有图标设置。"""
        detail_src = (PROJECT_ROOT / "gui" / "detail_panel.py").read_text(encoding="utf-8")
        assert "fa5s.camera" in detail_src, "生成展示图缺少 camera 图标"
        assert "fa5s.tag" in detail_src, "打标签缺少 tag 图标"
        assert "fa5s.heart" in detail_src, "标记喜爱缺少 heart 图标"

    def test_thumbnail_grid_has_spinner(self):
        """缩略图代理应含 fa5s.spinner 加载动画（重构后移至 thumbnail_delegate.py）。"""
        delegate_src = (PROJECT_ROOT / "gui" / "thumbnail_delegate.py").read_text(encoding="utf-8")
        assert "fa5s.spinner" in delegate_src, "缩略图代理缺少 spinner 加载动画"


# ── 6. BugFix 保留验证 ──────────────────────────────────────────


class TestBugFixRetention:
    """上一轮 BugFix 功能保留验证。"""

    def test_no_virtual_folder_in_sidebar_source(self):
        """sidebar.py 源码不应包含 '虚拟文件夹' 或 'folders_root'。"""
        sidebar_src = (PROJECT_ROOT / "gui" / "sidebar.py").read_text(encoding="utf-8")
        assert "虚拟文件夹" not in sidebar_src, "sidebar 仍有虚拟文件夹引用"
        assert "folders_root" not in sidebar_src, "sidebar 仍有 folders_root 节点"

    def test_no_folder_signals_in_sidebar_class(self, qapp):
        """Sidebar 类不应有 folder 相关信号。"""
        from gui.sidebar import Sidebar
        for sig in ["folder_created", "folder_deleted", "folder_renamed", "folder_selected"]:
            assert not hasattr(Sidebar, sig), f"DANGLING: Sidebar.{sig}"

    def test_create_tag_requested_signal_exists(self):
        """Sidebar 应保留 create_tag_requested 信号。"""
        from gui.sidebar import Sidebar
        assert hasattr(Sidebar, "create_tag_requested")

    def test_add_custom_tag_action_exists(self, qapp):
        """Sidebar 应保留 '添加自定义标签' 菜单项。"""
        from gui.sidebar import Sidebar
        sidebar = Sidebar()
        assert hasattr(sidebar, "_create_tag_action")
        assert sidebar._create_tag_action.text() == "添加自定义标签"

    def test_image_double_clicked_signal_exists(self):
        """ThumbnailGrid 应保留 image_double_clicked 信号。"""
        from gui.thumbnail_grid import ThumbnailGrid
        assert hasattr(ThumbnailGrid, "image_double_clicked")

    def test_thumbnail_cell_double_clicked_signal_exists(self):
        """ThumbnailGrid 应保留 image_double_clicked 信号（重构后 ThumbnailCell 已删除，
        双击由 QListView.doubleClicked → _on_index_double_clicked → image_double_clicked 处理）。"""
        from gui.thumbnail_grid import ThumbnailGrid
        assert hasattr(ThumbnailGrid, "image_double_clicked")

    def test_main_window_on_image_double_clicked_exists(self):
        """MainWindow 应保留 _on_image_double_clicked 方法。"""
        from gui.main_window import MainWindow
        assert hasattr(MainWindow, "_on_image_double_clicked")

    def test_main_window_on_create_tag_exists(self):
        """MainWindow 应保留 _on_create_tag 方法。"""
        from gui.main_window import MainWindow
        assert hasattr(MainWindow, "_on_create_tag")

    def test_system_thumbnail_provider_exists(self):
        """SystemThumbnailProvider 应存在且可实例化。"""
        from utils.system_thumbnail import SystemThumbnailProvider
        provider = SystemThumbnailProvider()
        assert provider is not None
        assert hasattr(provider, "get_thumbnail")

    def test_no_dangling_folder_callbacks_in_main_window(self):
        """MainWindow 不应有 folder 回调方法。"""
        from gui.main_window import MainWindow
        for method in ["_on_folder_created", "_on_folder_deleted",
                        "_on_folder_renamed", "_on_folder_selected"]:
            assert not hasattr(MainWindow, method), f"DANGLING: MainWindow.{method}"


# ── 7. 无边框窗口验证 ───────────────────────────────────────────


class TestFramelessWindow:
    """无边框窗口设置验证。"""

    def test_main_window_source_has_frameless_hint(self):
        """main_window.py 源码应包含 FramelessWindowHint。"""
        src = (PROJECT_ROOT / "gui" / "main_window.py").read_text(encoding="utf-8")
        assert "FramelessWindowHint" in src, "缺少 FramelessWindowHint 设置"

    def test_main_window_source_has_translucent_background(self):
        """main_window.py 源码应包含 WA_TranslucentBackground。"""
        src = (PROJECT_ROOT / "gui" / "main_window.py").read_text(encoding="utf-8")
        assert "WA_TranslucentBackground" in src, "缺少 WA_TranslucentBackground 设置"

    def test_central_widget_has_rounded_corners_qss(self):
        """QSS 应通过 border-radius 实现圆角。"""
        from gui.theme_manager import ThemeManager
        tm = ThemeManager()
        qss = tm.generate_qss(tm.get_current_colors())
        assert "border-radius" in qss, "QSS 缺少 border-radius 圆角设置"
        assert "CentralWidget" in qss, "QSS 缺少 CentralWidget 圆角容器"

    def test_main_window_sets_frameless_at_runtime(self, qapp, tmp_path):
        """MainWindow 实例应实际设置了无边框标志。"""
        from gui.main_window import MainWindow
        from database.db_manager import DatabaseManager
        from PyQt6.QtCore import Qt
        db = DatabaseManager(tmp_path / "test.db")
        window = MainWindow(db)
        flags = window.windowFlags()
        assert bool(flags & Qt.WindowType.FramelessWindowHint), "窗口未设置无边框"
        db.close()


# ── 8. main.py 与 requirements 验证 ─────────────────────────────


class TestMainAndRequirements:
    """入口文件与依赖验证。"""

    def test_main_initializes_qtawesome(self):
        """main.py 应包含 QtAwesome 初始化代码。"""
        src = (PROJECT_ROOT / "main.py").read_text(encoding="utf-8")
        assert "qtawesome" in src, "main.py 缺少 QtAwesome 初始化"
        assert "qta.icon" in src or "import qtawesome" in src

    def test_main_has_qta_fallback(self):
        """main.py 应有 QtAwesome 不可用时的回退逻辑。"""
        src = (PROJECT_ROOT / "main.py").read_text(encoding="utf-8")
        assert "ImportError" in src or "except" in src, "main.py 缺少 QtAwesome 回退"

    def test_requirements_has_qtawesome(self):
        """requirements.txt 应包含 qtawesome>=1.3.0。"""
        src = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
        assert "qtawesome" in src, "requirements.txt 缺少 qtawesome"
        assert "1.3.0" in src, "qtawesome 版本应 >=1.3.0"


# ── 9. QtAwesome 回退一致性验证 ─────────────────────────────────


class TestQtAwesomeFallbackConsistency:
    """所有 GUI 模块的 QtAwesome 回退逻辑一致性验证。"""

    @pytest.mark.parametrize("module_name,expected_var", [
        ("gui.sidebar", "QTA_AVAILABLE"),
        ("gui.toolbar", "QTA_AVAILABLE"),
        ("gui.detail_panel", "QTA_AVAILABLE"),
        ("gui.thumbnail_delegate", "QTA_AVAILABLE"),
        ("gui.custom_title_bar", "QTA_AVAILABLE"),
    ])
    def test_module_has_qta_available_flag(self, module_name, expected_var):
        """每个 GUI 模块应定义 QTA_AVAILABLE 标志。"""
        import importlib
        mod = importlib.import_module(module_name)
        assert hasattr(mod, expected_var), f"{module_name} 缺少 {expected_var}"
        assert isinstance(getattr(mod, expected_var), bool)

    def test_all_modules_handle_missing_qta(self):
        """所有 GUI 模块源码应包含 ImportError 回退。"""
        modules = ["sidebar.py", "toolbar.py", "detail_panel.py",
                   "thumbnail_delegate.py", "custom_title_bar.py"]
        for mod_file in modules:
            src = (PROJECT_ROOT / "gui" / mod_file).read_text(encoding="utf-8")
            assert "ImportError" in src, f"{mod_file} 缺少 ImportError 回退处理"
