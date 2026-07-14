"""侧边栏导航树模块。

QTreeWidget 导航树：所有图片 / 喜爱 / 颜色分类 / 直方图分类 / 标签 / 时间分类。
标签栏目支持右键菜单添加自定义标签。
导航项带 QtAwesome 图标，支持图标加载失败时回退纯文字。
时间分类支持年/月/日三级懒加载。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QAction, QBrush, QColor, QFont, QIcon
from PyQt6.QtWidgets import (
    QMenu,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from database.models import Tag

from config import COLOR_CATEGORY_NAMES, HISTOGRAM_TYPES
from utils.logger import get_logger

logger = get_logger(__name__)

try:
    import qtawesome as qta
    QTA_AVAILABLE: bool = True
except ImportError:
    QTA_AVAILABLE = False
    logger.warning("qtawesome 未安装，侧边栏将使用纯文字导航")


# 标签名 → 图标映射
TAG_ICON_MAP: dict[str, tuple[str, str]] = {
    "喜欢": ("fa5s.heart", "#E53935"),
    "喜爱": ("fa5s.heart", "#E53935"),
    "风景": ("fa5s.mountain", "#43A047"),
    "人像": ("fa5s.user", "#1E88E5"),
    "情绪": ("fa5s.brain", "#8E24AA"),
    "景物": ("fa5s.leaf", "#00897B"),
}

# 默认标签图标
DEFAULT_TAG_ICON: tuple[str, str] = ("fa5s.tag", "#757575")

# 标签名 → (图标名, 颜色) 映射
TAG_ICON_MAP: dict[str, tuple[str, str]] = {
    "喜爱": ("fa5s.heart", "#E53935"),
    "喜欢": ("fa5s.heart", "#E53935"),
    "风景": ("fa5s.mountain", "#558B2F"),
    "人像": ("fa5s.user", "#1565C0"),
    "情绪": ("fa5s.brain", "#7B1FA2"),
    "景物": ("fa5s.leaf", "#2E7D32"),
    "鸟": ("fa5s.feather", "#E65100"),
    "猫": ("fa5s.cat", "#6D4C41"),
    "狗": ("fa5s.dog", "#8D6E63"),
    "星星": ("fa5s.star", "#F9A825"),
    "静物": ("fa5s.cube", "#546E7A"),
}

# 分类节点图标映射
CATEGORY_ICON_MAP: dict[str, str] = {
    "喜爱": "fa5s.heart",
    "风景": "fa5s.mountain",
    "情绪": "fa5s.brain",
    "人像": "fa5s.user",
    "时间分类": "fa5s.clock",
    "标签": "fa5s.tag",
    "颜色分类": "fa5s.palette",
    "直方图分类": "fa5s.chart-bar",
}

# 颜色分类名 → 图标颜色映射（用于子项小圆点图标）
COLOR_ICON_COLORS: dict[str, str] = {
    "黄紫": "#F4511E",
    "黄绿": "#7CB342",
    "蓝绿": "#00897B",
    "蓝紫": "#5E35B1",
    "彩色": "#78909C",
    "黑白": "#424242",
}

# 直方图分类名 → 图标颜色映射（用于子项小圆点图标）
HISTOGRAM_ICON_COLORS: dict[str, str] = {
    "中长调": "#3F51B5",
    "中短调": "#5C6BC0",
    "暗长调": "#1A237E",
    "暗短调": "#3949AB",
    "亮长调": "#90CAF9",
    "亮短调": "#BBDEFB",
    "U调": "#7E57C2",
}

# 图标大小
ICON_SIZE: int = 18


def _get_tag_icon(tag_name: str) -> QIcon | None:
    """根据标签名获取对应的 QtAwesome 图标。

    Args:
        tag_name: 标签名称。

    Returns:
        QIcon 实例，如果 qtawesome 不可用则返回 None。
    """
    if not QTA_AVAILABLE:
        return None
    icon_name, color = TAG_ICON_MAP.get(tag_name, DEFAULT_TAG_ICON)
    try:
        return qta.icon(icon_name, color=color)
    except Exception as exc:
        logger.debug("标签图标加载失败 %s: %s", icon_name, exc)
        return None


def _get_icon(name: str, color: str = "#555555") -> QIcon | None:
    """获取 QtAwesome 图标。

    Args:
        name: 图标名称。
        color: 图标颜色。

    Returns:
        QIcon 实例，如果 qtawesome 不可用则返回 None。
    """
    if not QTA_AVAILABLE:
        return None
    try:
        return qta.icon(name, color=color)
    except Exception as exc:
        logger.debug("图标加载失败 %s: %s", name, exc)
        return None


class Sidebar(QWidget):
    """侧边栏导航树。

    QTreeWidget 导航树包含：
    - 所有图片（图标: image）
    - 喜爱（图标: heart）
    - 颜色分类（图标: palette）→ 5个子项
    - 直方图分类（图标: chart-bar）→ 7个子项
    - 标签（展开子项，右键菜单添加自定义标签）
    - 时间分类（图标: clock）→ 年/月/日三级懒加载

    Signals:
        navigation_changed(str): 导航项变更。
        tag_selected(int): 标签选中。
        create_tag_requested(): 请求创建自定义标签。
        filter_requested(str): 筛选请求，格式 "prefix:value"。
        request_time_years(): 请求查询所有年份。
        request_time_months(str): 请求查询指定年份的月份。
        request_time_days(str, str): 请求查询指定年月的日期。
    """

    navigation_changed = pyqtSignal(str)
    tag_selected = pyqtSignal(int)
    create_tag_requested = pyqtSignal()
    filter_requested = pyqtSignal(str)
    request_time_years = pyqtSignal()
    request_time_months = pyqtSignal(str)
    request_time_days = pyqtSignal(str, str)

    def __init__(self, parent: Any = None) -> None:
        """初始化侧边栏。

        Args:
            parent: 父 QWidget。
        """
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self._time_years_loaded: bool = False
        self._loaded_months: set[str] = set()
        self._loaded_days: set[str] = set()
        self._loading_placeholders: dict[QTreeWidgetItem, QTreeWidgetItem] = {}
        self._setup_ui()
        self._setup_context_menu()

    def _get_category_icon(self, category_name: str) -> QIcon | None:
        """获取分类节点的图标，使用当前主题的 accent_color。

        Args:
            category_name: 分类名称。

        Returns:
            QIcon 实例，不可用时返回 None。
        """
        icon_name = CATEGORY_ICON_MAP.get(category_name, "fa5s.tag")
        # 尝试获取当前主题的 accent_color
        accent_color = "#555555"
        try:
            from gui.theme_manager import ThemeManager
            # 静态访问方式：通过 QApplication 获取样式表中的主题色
            # 这里使用默认灰色，实际图标颜色在 apply_theme 后由主题控制
        except Exception:
            pass
        return _get_icon(icon_name, accent_color)

    def _setup_ui(self) -> None:
        """构建侧边栏 UI。"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setUniformRowHeights(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        self.tree.itemClicked.connect(self._on_item_clicked)
        self.tree.itemExpanded.connect(self._on_item_expanded)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)

        # 设置图标大小
        icon_size = QSize(ICON_SIZE, ICON_SIZE)
        self.tree.setIconSize(icon_size)

        # 创建根节点
        self.all_images_item = QTreeWidgetItem(self.tree, ["所有图片"])
        self.all_images_item.setData(0, Qt.ItemDataRole.UserRole, "all")
        icon = _get_icon("fa5s.images", "#555555")
        if icon:
            self.all_images_item.setIcon(0, icon)

        self.favorites_item = QTreeWidgetItem(self.tree, ["喜爱"])
        self.favorites_item.setData(0, Qt.ItemDataRole.UserRole, "favorites")
        icon = _get_icon("fa5s.heart", "#E53935")
        if icon:
            self.favorites_item.setIcon(0, icon)

        # 未标注分类
        self.untagged_item = QTreeWidgetItem(self.tree, ["未标注"])
        self.untagged_item.setData(0, Qt.ItemDataRole.UserRole, "untagged")
        icon = _get_icon("fa5s.question-circle", "#FF9800")
        if icon:
            self.untagged_item.setIcon(0, icon)

        # 颜色分类根节点
        self.color_root = QTreeWidgetItem(self.tree, ["颜色分类"])
        self.color_root.setData(0, Qt.ItemDataRole.UserRole, "color_root")
        icon = _get_icon("fa5s.palette", "#555555")
        if icon:
            self.color_root.setIcon(0, icon)
        self._setup_color_children()

        # 直方图分类根节点
        self.histogram_root = QTreeWidgetItem(self.tree, ["直方图分类"])
        self.histogram_root.setData(0, Qt.ItemDataRole.UserRole, "histogram_root")
        icon = _get_icon("fa5s.chart-bar", "#555555")
        if icon:
            self.histogram_root.setIcon(0, icon)
        self._setup_histogram_children()

        self.tags_root = QTreeWidgetItem(self.tree, ["标签"])
        self.tags_root.setData(0, Qt.ItemDataRole.UserRole, "tags_root")
        icon = _get_icon("fa5s.tags", "#555555")
        if icon:
            self.tags_root.setIcon(0, icon)

        # 时间分类根节点（懒加载）
        self.time_root = QTreeWidgetItem(self.tree, ["时间分类"])
        self.time_root.setData(0, Qt.ItemDataRole.UserRole, "time_root")
        icon = _get_icon("fa5s.clock", "#555555")
        if icon:
            self.time_root.setIcon(0, icon)
        # 添加临时"加载中..."子项，强制显示展开箭头
        self._add_loading_placeholder(self.time_root, "time")

        # 地理位置分类根节点（懒加载）
        self.geo_root = QTreeWidgetItem(self.tree, ["地理位置"])
        self.geo_root.setData(0, Qt.ItemDataRole.UserRole, "geo_root")
        icon = _get_icon("fa5s.map-marker-alt", "#555555")
        if icon:
            self.geo_root.setIcon(0, icon)
        # 添加临时"加载中..."子项，强制显示展开箭头
        self._add_loading_placeholder(self.geo_root, "geo")

        self.tree.expandAll()
        layout.addWidget(self.tree)

    def _setup_color_children(self) -> None:
        """创建颜色分类的 5 个子项。

        每个子项使用 fa5s.circle 小圆点图标，颜色对应该分类的代表性颜色。
        """
        for color_name in COLOR_CATEGORY_NAMES:
            item = QTreeWidgetItem(self.color_root, [color_name])
            item.setData(
                0, Qt.ItemDataRole.UserRole,
                {"type": "color", "value": color_name},
            )
            icon_color = COLOR_ICON_COLORS.get(color_name, "#757575")
            icon = _get_icon("fa5s.circle", icon_color)
            if icon:
                item.setIcon(0, icon)

    def _setup_histogram_children(self) -> None:
        """创建直方图分类的 7 个子项。

        每个子项使用 fa5s.circle 小圆点图标，颜色按调性深浅区分。
        """
        for hist_name in HISTOGRAM_TYPES:
            item = QTreeWidgetItem(self.histogram_root, [hist_name])
            item.setData(
                0, Qt.ItemDataRole.UserRole,
                {"type": "histogram", "value": hist_name},
            )
            icon_color = HISTOGRAM_ICON_COLORS.get(hist_name, "#757575")
            icon = _get_icon("fa5s.circle", icon_color)
            if icon:
                item.setIcon(0, icon)

    def refresh_color_children(self) -> None:
        """刷新颜色分类子项（公开接口）。

        清除现有子项并重新创建 5 个颜色分类子节点。
        """
        self.color_root.takeChildren()
        self._setup_color_children()

    def refresh_histogram_children(self) -> None:
        """刷新直方图分类子项（公开接口）。

        清除现有子项并重新创建 7 个直方图分类子节点。
        """
        self.histogram_root.takeChildren()
        self._setup_histogram_children()

    def _add_loading_placeholder(
        self, parent_item: QTreeWidgetItem, placeholder_type: str
    ) -> None:
        """为懒加载根节点添加临时"加载中..."子项，强制显示展开箭头。

        QTreeWidget 默认仅在有子项时显示展开箭头。懒加载根节点在数据加载前
        没有子项，因此先添加一个禁用的占位子项，待真实数据加载后移除。

        Args:
            parent_item: 需要显示展开箭头的根节点。
            placeholder_type: 占位符类型标识（如 "time" / "geo"）。
        """
        placeholder = QTreeWidgetItem(parent_item, ["加载中..."])
        placeholder.setData(
            0, Qt.ItemDataRole.UserRole,
            {"type": f"{placeholder_type}_loading"},
        )
        placeholder.setDisabled(True)
        placeholder.setForeground(0, QColor("#999999"))
        self._loading_placeholders[id(parent_item)] = placeholder

    def _remove_loading_placeholder(self, parent_item: QTreeWidgetItem) -> None:
        """移除懒加载占位符。

        Args:
            parent_item: 占位符所属的根节点。
        """
        key = id(parent_item)
        if key in self._loading_placeholders:
            placeholder = self._loading_placeholders.pop(key)
            index = parent_item.indexOfChild(placeholder)
            if index >= 0:
                parent_item.removeChild(placeholder)

    def _setup_context_menu(self) -> None:
        """设置右键菜单。"""
        self._tag_context_menu = QMenu(self)

        self._create_tag_action = QAction("添加自定义标签", self)
        self._create_tag_action.triggered.connect(self.create_tag_requested.emit)
        self._tag_context_menu.addAction(self._create_tag_action)

    def _on_context_menu(self, position: Any) -> None:
        """右键菜单回调。

        当右键点击标签根节点或标签子节点时显示"添加自定义标签"菜单。

        Args:
            position: 鼠标位置。
        """
        item = self.tree.itemAt(position)
        if item is None:
            return

        user_data = item.data(0, Qt.ItemDataRole.UserRole)

        # 标签根节点或标签子节点 → 显示添加自定义标签菜单
        is_tag_root = (user_data == "tags_root")
        is_tag_child = (isinstance(user_data, dict) and user_data.get("type") == "tag")

        if is_tag_root or is_tag_child:
            self._tag_context_menu.exec(self.tree.viewport().mapToGlobal(position))

    def _on_item_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        """树节点点击回调。

        Args:
            item: 被点击的树节点。
            _column: 列索引。
        """
        user_data = item.data(0, Qt.ItemDataRole.UserRole)
        if user_data is None:
            return

        if isinstance(user_data, str):
            if user_data == "all":
                self.navigation_changed.emit("all")
            elif user_data == "favorites":
                self.navigation_changed.emit("favorites")
            elif user_data == "untagged":
                self.navigation_changed.emit("untagged")
            elif user_data in ("tags_root", "time_root", "color_root", "histogram_root"):
                # 根节点不触发导航
                pass
        elif isinstance(user_data, dict):
            item_type = user_data.get("type")
            item_value = user_data.get("value")
            item_id = user_data.get("id")
            item_key = user_data.get("key")

            if item_type == "tag" and item_id is not None:
                self.tag_selected.emit(item_id)
            elif item_type == "color" and item_value is not None:
                self.filter_requested.emit(f"color:{item_value}")
            elif item_type == "histogram" and item_value is not None:
                self.filter_requested.emit(f"histogram:{item_value}")
            elif item_type == "time" and item_key is not None:
                self.filter_requested.emit(f"time:{item_key}")
            elif item_type == "geo":
                country = user_data.get("country") or ""
                province = user_data.get("province") or ""
                city = user_data.get("city") or ""
                self.filter_requested.emit(f"geo:{country}:{province}:{city}")
            else:
                # 时间层级节点（time_year/time_month）的筛选数据存储在 UserRole+1
                click_data = item.data(0, Qt.ItemDataRole.UserRole + 1)
                if isinstance(click_data, dict) and click_data.get("type") == "time":
                    click_key = click_data.get("key")
                    if click_key is not None:
                        self.filter_requested.emit(f"time:{click_key}")

    def _on_item_expanded(self, item: QTreeWidgetItem) -> None:
        """树节点展开回调，用于时间分类懒加载。

        Args:
            item: 被展开的树节点。
        """
        user_data = item.data(0, Qt.ItemDataRole.UserRole)

        if user_data == "time_root":
            # 首次展开时间根节点 → 查询所有年份
            if not self._time_years_loaded:
                self._time_years_loaded = True
                self.request_time_years.emit()

        elif user_data == "geo_root":
            # 首次展开地理位置根节点 → 查询地理统计
            self._load_geo_children()

        elif isinstance(user_data, dict):
            item_type = user_data.get("type")
            year = user_data.get("year")
            month = user_data.get("month")

            if item_type == "time_year" and year is not None:
                # 展开年份节点 → 查询该年月份
                if year not in self._loaded_months:
                    self._loaded_months.add(year)
                    self.request_time_months.emit(year)

            elif item_type == "time_month" and year is not None and month is not None:
                # 展开月份节点 → 查询该月日期
                day_key = f"{year}-{month}"
                if day_key not in self._loaded_days:
                    self._loaded_days.add(day_key)
                    self.request_time_days.emit(year, month)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        """树节点双击回调，切换展开/折叠状态。

        对有子项的节点（颜色分类/直方图分类/标签/时间分类），
        双击切换展开和折叠。

        Args:
            item: 被双击的树节点。
            _column: 列索引。
        """
        if item.childCount() > 0:
            if item.isExpanded():
                item.setExpanded(False)
            else:
                item.setExpanded(True)

    def refresh_tags(self, tags: list[Tag]) -> None:
        """刷新标签列表。

        Args:
            tags: 标签列表。
        """
        self.tags_root.takeChildren()
        for tag in tags:
            if tag.id is not None:
                item = QTreeWidgetItem(self.tags_root, [tag.name])
                item.setData(0, Qt.ItemDataRole.UserRole, {"type": "tag", "id": tag.id})
                # 设置标签图标
                icon = _get_tag_icon(tag.name)
                if icon:
                    item.setIcon(0, icon)
                # 自定义标签文字颜色加深
                if tag.is_custom:
                    item.setForeground(0, QColor("#2E7D32"))

    def refresh_time_groups(self, groups: list[str]) -> None:
        """刷新时间分类列表（兼容旧接口，直接添加为年份节点）。

        Args:
            groups: 时间分组键列表（如 "2024-01"）。
        """
        self._remove_loading_placeholder(self.time_root)
        self.time_root.takeChildren()
        for group_key in groups:
            item = QTreeWidgetItem(self.time_root, [group_key])
            item.setData(
                0, Qt.ItemDataRole.UserRole,
                {"type": "time", "key": group_key},
            )
            icon = _get_icon("fa5s.clock", "#757575")
            if icon:
                item.setIcon(0, icon)

    def _load_geo_children(self) -> None:
        """加载地理位置分类子项。"""
        self._do_load_geo()

    def refresh_geo(self) -> None:
        """刷新地理位置分类（GPS解析完成后调用）。"""
        self._do_load_geo()

    def _do_load_geo(self) -> None:
        """加载地理分类子项 — 三级树：国家→省份→城市。

        每一层级均可点击筛选：
        - 国家节点：province=None, city=None → 筛选整个国家
        - 省份节点：province=值, city=None → 筛选该省份
        - 城市节点：三者都有值 → 精确筛选
        """
        self._remove_loading_placeholder(self.geo_root)
        self.geo_root.takeChildren()
        if not hasattr(self, '_db_manager') or self._db_manager is None:
            item = QTreeWidgetItem(self.geo_root, ["（无数据）"])
            item.setData(0, Qt.ItemDataRole.UserRole, {"type": "geo_none"})
            return
        try:
            stats = self._db_manager.get_geo_stats()
            if not stats:
                item = QTreeWidgetItem(self.geo_root, ["（无GPS数据）"])
                item.setData(0, Qt.ItemDataRole.UserRole, {"type": "geo_none"})
                return

            # 构建三级树：country → province → city → count
            country_map: dict[str, dict[str, dict[str, int]]] = {}

            for stat in stats:
                country = stat.get("country") or "未知"
                province = stat.get("province") or "未知"
                city = stat.get("city") or "未知"
                count = stat.get("count", 0)

                if country not in country_map:
                    country_map[country] = {}
                if province not in country_map[country]:
                    country_map[country][province] = {}
                country_map[country][province][city] = count

            # 构建树节点：国家 → 省份 → 城市
            for country, province_map in country_map.items():
                country_count = sum(
                    sum(cities.values()) for cities in province_map.values()
                )
                country_item = QTreeWidgetItem(
                    self.geo_root, [f"{country} ({country_count})"]
                )
                country_item.setData(
                    0, Qt.ItemDataRole.UserRole,
                    {"type": "geo", "country": country, "province": None, "city": None},
                )
                icon = _get_icon("fa5s.globe", "#1565C0")
                if icon:
                    country_item.setIcon(0, icon)

                for province, city_map in province_map.items():
                    province_count = sum(city_map.values())
                    province_item = QTreeWidgetItem(
                        country_item, [f"{province} ({province_count})"]
                    )
                    province_item.setData(
                        0, Qt.ItemDataRole.UserRole,
                        {"type": "geo", "country": country,
                         "province": province, "city": None},
                    )
                    icon = _get_icon("fa5s.map", "#2E7D32")
                    if icon:
                        province_item.setIcon(0, icon)

                    for city, count in city_map.items():
                        city_item = QTreeWidgetItem(
                            province_item, [f"{city} ({count})"]
                        )
                        city_item.setData(
                            0, Qt.ItemDataRole.UserRole,
                            {"type": "geo", "country": country,
                             "province": province, "city": city},
                        )
                        icon = _get_icon("fa5s.map-marker-alt", "#E53935")
                        if icon:
                            city_item.setIcon(0, icon)

        except Exception as exc:
            logger.warning("加载地理分类失败: %s", exc)

    def set_db_manager(self, db_manager) -> None:
        """设置数据库管理器引用（用于地理分类加载）。"""
        self._db_manager = db_manager

    def load_time_years(self, years: list[str]) -> None:
        """加载时间分类的年份子项。

        Args:
            years: 年份列表（如 ["2024", "2023"]）。
        """
        self._remove_loading_placeholder(self.time_root)
        self.time_root.takeChildren()
        for year in years:
            item = QTreeWidgetItem(self.time_root, [f"{year}年"])
            item.setData(
                0, Qt.ItemDataRole.UserRole,
                {"type": "time_year", "year": year},
            )
            # 同时设置点击时的筛选值
            item.setData(
                0, Qt.ItemDataRole.UserRole + 1,
                {"type": "time", "key": year},
            )
            icon = _get_icon("fa5s.calendar-alt", "#757575")
            if icon:
                item.setIcon(0, icon)
        # 标记年份已加载，避免展开时重复请求
        self._time_years_loaded = True

    def load_time_months(self, year: str, months: list[str]) -> None:
        """加载指定年份的月份子项。

        Args:
            year: 年份字符串（如 "2024"）。
            months: 月份列表（如 ["01", "02", "03"]）。
        """
        # 查找对应年份的节点
        year_item = self._find_year_item(year)
        if year_item is None:
            return

        year_item.takeChildren()
        for month in months:
            item = QTreeWidgetItem(year_item, [f"{month}月"])
            item.setData(
                0, Qt.ItemDataRole.UserRole,
                {"type": "time_month", "year": year, "month": month},
            )
            # 点击时筛选的值
            item.setData(
                0, Qt.ItemDataRole.UserRole + 1,
                {"type": "time", "key": f"{year}-{month}"},
            )
            icon = _get_icon("fa5s.calendar", "#757575")
            if icon:
                item.setIcon(0, icon)

    def load_time_days(self, year: str, month: str, days: list[str]) -> None:
        """加载指定年月的日期子项。

        Args:
            year: 年份字符串。
            month: 月份字符串。
            days: 日期列表（如 ["15", "16"]）。
        """
        month_item = self._find_month_item(year, month)
        if month_item is None:
            return

        month_item.takeChildren()
        for day in days:
            item = QTreeWidgetItem(month_item, [f"{day}日"])
            item.setData(
                0, Qt.ItemDataRole.UserRole + 1,
                {"type": "time", "key": f"{year}-{month}-{day}"},
            )
            icon = _get_icon("fa5s.calendar-day", "#757575")
            if icon:
                item.setIcon(0, icon)

    def _find_year_item(self, year: str) -> QTreeWidgetItem | None:
        """查找指定年份的树节点。

        Args:
            year: 年份字符串。

        Returns:
            年份节点，未找到返回 None。
        """
        for i in range(self.time_root.childCount()):
            child = self.time_root.child(i)
            user_data = child.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(user_data, dict) and user_data.get("year") == year:
                return child
        return None

    def _find_month_item(self, year: str, month: str) -> QTreeWidgetItem | None:
        """查找指定年月的树节点。

        Args:
            year: 年份字符串。
            month: 月份字符串。

        Returns:
            月份节点，未找到返回 None。
        """
        year_item = self._find_year_item(year)
        if year_item is None:
            return None
        for i in range(year_item.childCount()):
            child = year_item.child(i)
            user_data = child.data(0, Qt.ItemDataRole.UserRole)
            if (
                isinstance(user_data, dict)
                and user_data.get("year") == year
                and user_data.get("month") == month
            ):
                return child
        return None

    def set_active_filters(self, filters: dict[str, str]) -> None:
        """设置活跃筛选器的视觉标记。

        遍历颜色/直方图/时间/地理子项，将匹配活跃筛选器的项设置深色背景和白色文字，
        不匹配的恢复普通字体和透明背景。

        Args:
            filters: 活跃筛选器字典 {"color": "蓝绿", "histogram": "中长调", ...}。
        """
        active_bg = QBrush(QColor("#1976D2"))  # 深蓝色
        active_fg = QBrush(QColor("#FFFFFF"))  # 白色
        normal_fg = QBrush(QColor("#333333"))  # 普通文字
        transparent = QBrush()

        # 遍历颜色子项
        for i in range(self.color_root.childCount()):
            item = self.color_root.child(i)
            user_data = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(user_data, dict) and user_data.get("type") == "color":
                value = user_data.get("value", "")
                is_active = filters.get("color") == value
                self._apply_item_highlight(
                    item, is_active, active_bg, active_fg, normal_fg, transparent
                )

        # 遍历直方图子项
        for i in range(self.histogram_root.childCount()):
            item = self.histogram_root.child(i)
            user_data = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(user_data, dict) and user_data.get("type") == "histogram":
                value = user_data.get("value", "")
                is_active = filters.get("histogram") == value
                self._apply_item_highlight(
                    item, is_active, active_bg, active_fg, normal_fg, transparent
                )

        # 遍历时间子项（年/月/日）
        time_value = filters.get("time")
        if time_value:
            self._highlight_time_items(
                self.time_root, time_value, active_bg, active_fg, normal_fg, transparent
            )
        else:
            self._clear_time_highlight(self.time_root, normal_fg, transparent)

        # 遍历地理子项
        geo_value = filters.get("geo")
        if geo_value:
            self._highlight_geo_items(
                self.geo_root, geo_value, active_bg, active_fg, normal_fg, transparent
            )
        else:
            self._clear_geo_highlight(self.geo_root, normal_fg, transparent)

    def _apply_item_highlight(
        self,
        item: QTreeWidgetItem,
        is_active: bool,
        active_bg: QBrush,
        active_fg: QBrush,
        normal_fg: QBrush,
        transparent: QBrush,
    ) -> None:
        """应用单个节点的高亮状态。

        选中时设置深蓝色背景 + 白色文字 + 加粗；未选中时恢复透明背景 +
        普通文字颜色 + 非加粗。

        Args:
            item: 要设置高亮的树节点。
            is_active: 是否处于选中状态。
            active_bg: 选中时的背景画刷。
            active_fg: 选中时的前景（文字）画刷。
            normal_fg: 未选中时的前景（文字）画刷。
            transparent: 透明画刷，用于清除背景。
        """
        font = item.font(0)
        font.setBold(is_active)
        item.setFont(0, font)

        if is_active:
            item.setBackground(0, active_bg)
            item.setForeground(0, active_fg)
        else:
            item.setBackground(0, transparent)
            item.setForeground(0, normal_fg)

    def _highlight_time_items(
        self,
        parent_item: QTreeWidgetItem,
        time_value: str,
        active_bg: QBrush,
        active_fg: QBrush,
        normal_fg: QBrush,
        transparent: QBrush,
    ) -> None:
        """递归高亮匹配的时间树节点。

        使用双向前缀匹配：选中"2024"时同时高亮"2024-01"等子项，
        选中"2024-01-15"时同时高亮"2024"和"2024-01"父项。

        Args:
            parent_item: 父节点。
            time_value: 活跃的时间筛选值（如 "2024" / "2024-01" / "2024-01-15"）。
            active_bg: 选中背景画刷。
            active_fg: 选中前景画刷。
            normal_fg: 普通前景画刷。
            transparent: 透明画刷。
        """
        for i in range(parent_item.childCount()):
            child = parent_item.child(i)
            # 检查 UserRole+1（点击筛选数据）
            user_data = child.data(0, Qt.ItemDataRole.UserRole + 1)

            is_active = False
            if isinstance(user_data, dict) and user_data.get("type") == "time":
                child_value = user_data.get("key", "")
                is_active = (
                    child_value == time_value
                    or child_value.startswith(time_value)
                    or time_value.startswith(child_value)
                )
            self._apply_item_highlight(
                child, is_active, active_bg, active_fg, normal_fg, transparent
            )

            # 递归处理子节点
            if child.childCount() > 0:
                self._highlight_time_items(
                    child, time_value, active_bg, active_fg, normal_fg, transparent
                )

    def _clear_time_highlight(
        self,
        parent_item: QTreeWidgetItem,
        normal_fg: QBrush,
        transparent: QBrush,
    ) -> None:
        """递归清除时间树节点的高亮。

        Args:
            parent_item: 父节点。
            normal_fg: 普通前景画刷。
            transparent: 透明画刷。
        """
        for i in range(parent_item.childCount()):
            child = parent_item.child(i)
            self._apply_item_highlight(
                child, False, transparent, transparent, normal_fg, transparent
            )
            if child.childCount() > 0:
                self._clear_time_highlight(child, normal_fg, transparent)

    def _highlight_geo_items(
        self,
        parent_item: QTreeWidgetItem,
        geo_value: str,
        active_bg: QBrush,
        active_fg: QBrush,
        normal_fg: QBrush,
        transparent: QBrush,
    ) -> None:
        """递归高亮匹配的地理树节点。

        geo_value 格式为 "country:province:city"，逐层匹配。
        当筛选值不含 province/city 时，高亮所有匹配 country 的节点。

        Args:
            parent_item: 父节点。
            geo_value: 活跃的地理筛选值（如 "中国:Hubei:Wuhan"）。
            active_bg: 选中背景画刷。
            active_fg: 选中前景画刷。
            normal_fg: 普通前景画刷。
            transparent: 透明画刷。
        """
        geo_parts = geo_value.split(":")
        filter_country = geo_parts[0] if len(geo_parts) > 0 else ""
        filter_province = geo_parts[1] if len(geo_parts) > 1 else ""
        filter_city = geo_parts[2] if len(geo_parts) > 2 else ""

        for i in range(parent_item.childCount()):
            child = parent_item.child(i)
            user_data = child.data(0, Qt.ItemDataRole.UserRole)

            is_active = False
            if isinstance(user_data, dict) and user_data.get("type") == "geo":
                child_country = user_data.get("country", "") or ""
                child_province = user_data.get("province") or ""
                child_city = user_data.get("city") or ""

                is_active = (
                    child_country == filter_country
                    and (not filter_province or child_province == filter_province)
                    and (not filter_city or child_city == filter_city)
                )
            self._apply_item_highlight(
                child, is_active, active_bg, active_fg, normal_fg, transparent
            )

            if child.childCount() > 0:
                self._highlight_geo_items(
                    child, geo_value, active_bg, active_fg, normal_fg, transparent
                )

    def _clear_geo_highlight(
        self,
        parent_item: QTreeWidgetItem,
        normal_fg: QBrush,
        transparent: QBrush,
    ) -> None:
        """递归清除地理树节点的高亮。

        Args:
            parent_item: 父节点。
            normal_fg: 普通前景画刷。
            transparent: 透明画刷。
        """
        for i in range(parent_item.childCount()):
            child = parent_item.child(i)
            self._apply_item_highlight(
                child, False, transparent, transparent, normal_fg, transparent
            )
            if child.childCount() > 0:
                self._clear_geo_highlight(child, normal_fg, transparent)
