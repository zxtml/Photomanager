"""缩略图网格模块。

QListView + ImageModel + ThumbnailDelegate 架构，实现真正的控件级虚拟化。
仅创建可见区域的控件，QPixmap 动态加载/卸载，解决万级图片内存爆炸问题。

对外接口与信号签名完全保持不变，MainWindow 无需修改信号连接。
内部实现从 QScrollArea + QGridLayout + ThumbnailCell 重构为 QListView 架构。
"""

from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QModelIndex, QPoint
from PyQt6.QtWidgets import (
    QApplication,
    QListView,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from config import GRID_SPACING, GRID_THUMBNAIL_SIZE
from database.models import ImageRecord
from gui.image_model import ImageModel
from gui.thumbnail_delegate import ThumbnailDelegate
from utils.logger import get_logger

logger = get_logger(__name__)


class ThumbnailGrid(QWidget):
    """缩略图网格 — QListView + ImageModel + ThumbnailDelegate。

    对外接口与信号签名完全保持不变，MainWindow 无需修改信号连接。
    内部实现从 QScrollArea + QGridLayout + ThumbnailCell 重构为 QListView 架构。

    Signals:
        image_selected(int): 单张图片选中（图片 ID）。
        images_selected(list): 多张图片选中（图片 ID 列表）。
        image_double_clicked(str): 图片双击（文件路径）。
        showcase_context_requested(int): 生成展示图（图片 ID）。
        tag_context_requested(int): 编辑标签（图片 ID）。
        delete_index_requested(int): 删除索引（图片 ID）。
        batch_tag_requested(list): 批量标签（图片 ID 列表）。
        batch_delete_requested(list): 批量删除（图片 ID 列表）。
        open_folder_requested(str): 打开文件夹（文件路径）。
        open_with_requested(str): 其他程序打开（文件路径）。
        view_histogram_requested(int): 查看直方图（图片 ID）。
        view_color_requested(int): 查看颜色分类（图片 ID）。
    """

    # ── 信号（签名不变）────────────────────────────────────
    image_selected = pyqtSignal(int)
    images_selected = pyqtSignal(list)
    image_double_clicked = pyqtSignal(str)
    showcase_context_requested = pyqtSignal(int)
    tag_context_requested = pyqtSignal(int)
    delete_index_requested = pyqtSignal(int)
    batch_tag_requested = pyqtSignal(list)
    batch_delete_requested = pyqtSignal(list)
    open_folder_requested = pyqtSignal(str)
    open_with_requested = pyqtSignal(str)
    view_histogram_requested = pyqtSignal(int)
    view_color_requested = pyqtSignal(int)

    def __init__(self, parent: Any = None) -> None:
        """初始化缩略图网格。

        Args:
            parent: 父 QWidget。
        """
        super().__init__(parent)
        self._model = ImageModel(self)
        self._delegate: ThumbnailDelegate | None = None  # Created in _setup_ui
        self._list_view: QListView | None = None
        self._anchor_row: int = -1  # Shift 范围选择的锚点行号
        self._setup_ui()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def _setup_ui(self) -> None:
        """构建 UI — QListView + Model + Delegate。"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._list_view = QListView(self)
        self._list_view.setViewMode(QListView.ViewMode.IconMode)
        # 混合行类型（图片行+标题行）sizeHint 不同，必须设 False
        self._list_view.setUniformItemSizes(False)
        self._list_view.setResizeMode(QListView.ResizeMode.Adjust)
        self._list_view.setWrapping(True)
        self._list_view.setSpacing(GRID_SPACING)
        self._list_view.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._list_view.setMovement(QListView.Movement.Static)
        self._list_view.setModel(self._model)
        # Delegate 的 parent 设为 QListView，使 _update_loading_angle 能触发 viewport().update()
        self._delegate = ThumbnailDelegate(self._list_view)
        self._list_view.setItemDelegate(self._delegate)
        # 启用右键菜单
        self._list_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        layout.addWidget(self._list_view)

        # 滚动事件 → 触发懒加载/卸载
        self._list_view.verticalScrollBar().valueChanged.connect(
            self._on_scroll_changed
        )

        # 点击 / 双击事件
        self._list_view.clicked.connect(self._on_index_clicked)
        self._list_view.doubleClicked.connect(self._on_index_double_clicked)

        # 右键菜单
        self._list_view.customContextMenuRequested.connect(self._on_context_menu)

    # ── 公共接口 ────────────────────────────────────────────

    def load_images(self, image_records: list[ImageRecord]) -> None:
        """加载图片记录列表（扁平展示）。

        Args:
            image_records: 图片记录列表。
        """
        self._model.set_records(image_records)
        self._model.clear_selection()
        self._anchor_row = -1
        # 延迟触发可见范围加载（等待 QListView 完成布局）
        QTimer.singleShot(100, self._on_scroll_changed)

    def load_grouped_images(
        self, groups: dict[str, list[ImageRecord]]
    ) -> None:
        """按分组加载图片（分组标题 + 缩略图区域）。

        Args:
            groups: 分组字典 {分组键: [ImageRecord, ...]}。
        """
        self._model.set_grouped_records(groups)
        self._model.clear_selection()
        self._anchor_row = -1
        # 延迟触发可见范围加载
        QTimer.singleShot(100, self._on_scroll_changed)

    def clear(self) -> None:
        """清空网格。"""
        self._model.set_records([])
        self._anchor_row = -1

    def select_all(self) -> None:
        """选中当前所有图片。"""
        self._model.select_all()
        selected = self._model.get_selected()
        if len(selected) > 0:
            self.images_selected.emit(list(selected))

    def set_thumbnail_generator(self, thumb_gen: Any) -> None:
        """设置缩略图生成器 — 注入到 Model。

        Args:
            thumb_gen: ThumbnailGenerator 实例。
        """
        self._model.set_thumbnail_generator(thumb_gen)

    def set_thumbnail_async_loader(self, loader: Any) -> None:
        """设置异步缩略图加载器 — 注入到 Model，连接回调。

        thumbnail_ready 信号连接到 Model.on_thumbnail_ready；
        batch_finished 信号连接到本类的 _on_batch_finished。

        Args:
            loader: ThumbnailAsyncLoader 实例。
        """
        self._model.set_async_loader(loader)
        if loader is not None:
            loader.batch_finished.connect(self._on_batch_finished)

    # ── 内部回调 ────────────────────────────────────────────

    def _on_scroll_changed(self, _value: int = 0) -> None:
        """滚动回调 — 计算可见范围并更新缓存。

        从 QListView 获取可见行范围（indexAt(0,0) 到 indexAt(0,h-1)），
        调用 model.update_visible_range() 加载/卸载缩略图。
        """
        if self._list_view is None:
            return

        viewport = self._list_view.viewport()
        viewport_height = viewport.height()
        if viewport_height == 0:
            return

        first_index = self._list_view.indexAt(QPoint(0, 0))
        last_index = self._list_view.indexAt(QPoint(0, viewport_height - 1))

        if first_index.isValid():
            first_row = first_index.row()
        else:
            first_row = 0

        if last_index.isValid():
            last_row = last_index.row()
        else:
            # indexAt 返回无效索引表示该位置无 item（可能是空白区域）
            last_row = self._model.rowCount() - 1

        if first_row >= self._model.rowCount():
            return

        self._model.update_visible_range(first_row, last_row)

    def _on_index_clicked(self, index: QModelIndex) -> None:
        """单元格点击 — 支持 Ctrl/Shift 多选。

        Args:
            index: 点击的模型索引。
        """
        if not index.isValid():
            return

        record = self._model.data(index, ImageModel.ImageRole)
        if record is None or record.id is None:
            return

        image_id = record.id
        current_row = index.row()

        modifiers = QApplication.keyboardModifiers()
        selected = self._model.get_selected()

        if modifiers & Qt.KeyboardModifier.ControlModifier:
            # Ctrl 多选：toggle
            if image_id in selected:
                selected.discard(image_id)
            else:
                selected.add(image_id)
            self._anchor_row = current_row

        elif modifiers & Qt.KeyboardModifier.ShiftModifier:
            # Shift 范围选：从锚点到当前
            if self._anchor_row >= 0:
                start_row = min(self._anchor_row, current_row)
                end_row = max(self._anchor_row, current_row)
                for row in range(start_row, end_row + 1):
                    rec = self._model.get_record(row)
                    if rec is not None and rec.id is not None:
                        selected.add(rec.id)
            else:
                selected.clear()
                selected.add(image_id)
                self._anchor_row = current_row

        else:
            # 单选
            selected.clear()
            selected.add(image_id)
            self._anchor_row = current_row

        self._model.set_selected(selected)

        # 发射信号
        if len(selected) == 1:
            self.image_selected.emit(image_id)
        elif len(selected) > 1:
            self.images_selected.emit(list(selected))

    def _on_index_double_clicked(self, index: QModelIndex) -> None:
        """单元格双击 — 发射 image_double_clicked。

        Args:
            index: 双击的模型索引。
        """
        if not index.isValid():
            return

        record = self._model.data(index, ImageModel.ImageRole)
        if record is None:
            return

        file_path = record.path or ""
        if file_path:
            self.image_double_clicked.emit(file_path)

    def _on_context_menu(self, pos: Any) -> None:
        """右键菜单 — 单项/批量操作。

        Args:
            pos: 右键点击位置（相对于 viewport）。
        """
        if self._list_view is None:
            return

        index = self._list_view.indexAt(pos)
        if not index.isValid():
            return

        record = self._model.data(index, ImageModel.ImageRole)
        if record is None or record.id is None:
            return

        image_id = record.id
        file_path = record.path or ""

        selected = self._model.get_selected()

        # 如果右键的图片不在选中集中，先选中它
        if image_id not in selected:
            selected = set()
            selected.add(image_id)
            self._model.set_selected(selected)
            self._anchor_row = index.row()

        global_pos = self._list_view.viewport().mapToGlobal(pos)
        self._show_context_menu(image_id, file_path, global_pos, selected)

    def _show_context_menu(
        self,
        image_id: int,
        file_path: str,
        global_pos: Any,
        selected: set[int],
    ) -> None:
        """构建并显示右键菜单。

        单选时显示单项操作；多选时显示批量操作。

        Args:
            image_id: 右键图片 ID。
            file_path: 右键图片文件路径。
            global_pos: 全局位置（QPoint）。
            selected: 当前选中的 ID 集合。
        """
        menu = QMenu(self)
        selected_list = list(selected)

        if len(selected_list) == 1:
            # ── 单项操作 ──
            tag_action = menu.addAction("编辑标签")
            tag_action.triggered.connect(
                lambda checked, iid=image_id: self.tag_context_requested.emit(iid)
            )

            showcase_action = menu.addAction("生成展示图")
            showcase_action.triggered.connect(
                lambda checked, iid=image_id: self.showcase_context_requested.emit(iid)
            )

            menu.addSeparator()

            open_folder_action = menu.addAction("打开所在文件夹")
            open_folder_action.triggered.connect(
                lambda checked, fp=file_path: self.open_folder_requested.emit(fp)
            )

            open_with_action = menu.addAction("用其他程序打开...")
            open_with_action.triggered.connect(
                lambda checked, fp=file_path: self.open_with_requested.emit(fp)
            )

            menu.addSeparator()

            view_hist_action = menu.addAction("查看直方图分类")
            view_hist_action.triggered.connect(
                lambda checked, iid=image_id: self.view_histogram_requested.emit(iid)
            )

            view_color_action = menu.addAction("查看颜色分类")
            view_color_action.triggered.connect(
                lambda checked, iid=image_id: self.view_color_requested.emit(iid)
            )

            menu.addSeparator()

            delete_action = menu.addAction("删除索引（不删文件）")
            delete_action.triggered.connect(
                lambda checked, iid=image_id: self.delete_index_requested.emit(iid)
            )
        else:
            # ── 批量操作 ──
            batch_tag_action = menu.addAction(
                f"批量编辑标签 ({len(selected_list)} 张)"
            )
            batch_tag_action.triggered.connect(
                lambda checked: self.batch_tag_requested.emit(selected_list)
            )

            menu.addSeparator()

            batch_delete_action = menu.addAction(
                f"批量删除索引 ({len(selected_list)} 张)"
            )
            batch_delete_action.triggered.connect(
                lambda checked: self.batch_delete_requested.emit(selected_list)
            )

        menu.exec(global_pos)

    def _on_batch_finished(self) -> None:
        """异步批量加载完成 — 重新扫描可见区域。

        可能在批量加载期间用户已滚动，需重新检查可见范围，
        加载新进入范围的缩略图。
        """
        self._on_scroll_changed()

    def _recalculate_columns(self) -> None:
        """窗口大小变化时重新计算列数。

        QListView IconMode 自身处理视觉布局，此方法仅更新 Model 的
        _columns 属性，用于缓冲范围计算（buffer = BUFFER_ROWS * columns）。
        """
        if self._list_view is None:
            return

        viewport_width = self._list_view.viewport().width()
        cell_width = GRID_THUMBNAIL_SIZE + GRID_SPACING + 4
        new_columns = max(1, viewport_width // cell_width)

        if new_columns != self._model._columns:
            self._model.set_columns(new_columns)
            # 列数变化后重新评估可见范围
            self._on_scroll_changed()

    def keyPressEvent(self, event: Any) -> None:
        """键盘快捷键处理 — Ctrl+A 全选。

        Args:
            event: 键盘事件。
        """
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.key() == Qt.Key.Key_A:
                self.select_all()
                event.accept()
                return
        super().keyPressEvent(event)

    def resizeEvent(self, event: Any) -> None:
        """窗口大小变化时重新计算列数。

        Args:
            event: 重绘事件。
        """
        super().resizeEvent(event)
        self._recalculate_columns()
