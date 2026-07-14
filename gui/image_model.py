"""图片数据模型模块。

ImageModel(QAbstractListModel) 管理所有图片的元数据（ImageRecord 列表），
同时动态管理 QPixmap 缓存 — 仅保留可见区域 + 上下缓冲行范围内的缩略图，
实现虚拟化加载/卸载，解决万级图片下的内存爆炸问题。

核心设计：
1. RowEntry 统一行模型 — 支持扁平模式和分组模式（分组标题行 + 图片行）
2. _pixmap_cache 动态缓存 — 仅缓存可见 + 缓冲范围的 QPixmap
3. _pending_rows 跟踪异步加载中的行，避免重复提交
4. _selected_ids 管理选中状态（不使用 QItemSelectionModel）
5. 对接 ThumbnailAsyncLoader — 回调语义从 cell_index 变为 row_index
"""

from dataclasses import dataclass
from typing import Any, Literal

from PyQt6.QtCore import QAbstractListModel, QModelIndex, Qt
from PyQt6.QtGui import QPixmap

from config import GRID_BUFFER_ROWS, GRID_THUMBNAIL_SIZE, THUMBNAIL_SIZE
from database.models import ImageRecord
from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class RowEntry:
    """Model 行条目 — 统一表示图片行和分组标题行。

    Attributes:
        row_type: 行类型，"image" 为图片行，"header" 为分组标题行。
        record_idx: 图片行时为 _records 列表中的索引；标题行时为 None。
        header_text: 标题行时为显示文本（如 "2024年1月 (15 张)"）；图片行时为 None。
    """

    row_type: Literal["image", "header"]
    record_idx: int | None
    header_text: str | None


class ImageModel(QAbstractListModel):
    """图片数据模型 — 管理元数据 + QPixmap 动态缓存。

    核心职责：
    1. 持有所有 ImageRecord 元数据（不持有所有 QPixmap）
    2. 维护行映射（支持分组标题行）
    3. 动态管理 QPixmap 缓存（仅可见+缓冲范围）
    4. 管理选中状态
    5. 对接 ThumbnailAsyncLoader

    Custom Roles:
        ImageRole = Qt.UserRole + 1       → ImageRecord
        RowTypeRole = Qt.UserRole + 2     → "image" | "header"
        HeaderTextRole = Qt.UserRole + 3  → str | None
        SelectedRole = Qt.UserRole + 4    → bool
        DecorationRole (Qt 内置)          → QPixmap | None
    """

    # ── 自定义数据角色 ──────────────────────────────────────
    ImageRole = Qt.ItemDataRole.UserRole + 1
    RowTypeRole = Qt.ItemDataRole.UserRole + 2
    HeaderTextRole = Qt.ItemDataRole.UserRole + 3
    SelectedRole = Qt.ItemDataRole.UserRole + 4

    def __init__(self, parent: Any = None) -> None:
        """初始化图片数据模型。

        Args:
            parent: 父 QObject。
        """
        super().__init__(parent)
        self._records: list[ImageRecord] = []
        self._row_entries: list[RowEntry] = []
        self._pixmap_cache: dict[int, QPixmap] = {}  # row → QPixmap
        self._pending_rows: set[int] = set()
        self._selected_ids: set[int] = set()
        self._columns: int = 4
        self._thumb_gen: Any = None  # ThumbnailGenerator
        self._async_loader: Any = None  # ThumbnailAsyncLoader
        # 当前缓冲范围（用于 on_thumbnail_ready 检查行是否仍有效）
        self._buffer_first_row: int = 0
        self._buffer_last_row: int = 0

    # ── Qt Model 标准接口 ──────────────────────────────────

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        """返回总行数（含分组标题行）。

        Args:
            parent: 父索引（列表模型中忽略）。

        Returns:
            行总数。
        """
        if parent.isValid():
            return 0
        return len(self._row_entries)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        """返回指定行的数据。

        Args:
            index: 模型索引。
            role: 数据角色。

        Returns:
            对应角色的数据，无效索引或未匹配角色返回 None。
        """
        if not index.isValid():
            return None

        row = index.row()
        if row < 0 or row >= len(self._row_entries):
            return None

        entry = self._row_entries[row]

        if role == Qt.ItemDataRole.DisplayRole:
            if entry.row_type == "image" and entry.record_idx is not None:
                record = self._records[entry.record_idx]
                return record.filename
            elif entry.row_type == "header":
                return entry.header_text
            return None

        elif role == Qt.ItemDataRole.DecorationRole:
            if entry.row_type == "image":
                return self._pixmap_cache.get(row)
            return None

        elif role == self.ImageRole:
            if entry.row_type == "image" and entry.record_idx is not None:
                return self._records[entry.record_idx]
            return None

        elif role == self.RowTypeRole:
            return entry.row_type

        elif role == self.HeaderTextRole:
            return entry.header_text

        elif role == self.SelectedRole:
            if entry.row_type == "image" and entry.record_idx is not None:
                record = self._records[entry.record_idx]
                if record.id is not None:
                    return record.id in self._selected_ids
            return False

        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        """返回行标志 — 图片行可选中可启用；标题行不可选中。

        Args:
            index: 模型索引。

        Returns:
            Qt.ItemFlag 组合。
        """
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags

        row = index.row()
        if row < 0 or row >= len(self._row_entries):
            return Qt.ItemFlag.NoItemFlags

        entry = self._row_entries[row]
        if entry.row_type == "header":
            # 标题行：启用但不可选中
            return Qt.ItemFlag.ItemIsEnabled
        else:
            # 图片行：启用 + 可选中
            return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    # ── 数据设置 ────────────────────────────────────────────

    def set_records(self, records: list[ImageRecord]) -> None:
        """设置扁平图片列表（无分组）。

        所有行均为图片行类型。

        Args:
            records: 图片记录列表。
        """
        self.beginResetModel()
        self._records = list(records)
        self._row_entries = [
            RowEntry(row_type="image", record_idx=idx, header_text=None)
            for idx in range(len(self._records))
        ]
        self._pixmap_cache.clear()
        self._pending_rows.clear()
        self._buffer_first_row = 0
        self._buffer_last_row = 0
        self.endResetModel()

    def set_grouped_records(self, groups: dict[str, list[ImageRecord]]) -> None:
        """设置分组图片列表 — 每组前插入标题行。

        Args:
            groups: 分组字典 {分组名: [ImageRecord, ...]}。
        """
        self.beginResetModel()
        self._records = []
        self._row_entries = []
        for group_name, images in groups.items():
            # 分组标题行
            self._row_entries.append(RowEntry(
                row_type="header",
                record_idx=None,
                header_text=f"  {group_name} ({len(images)} 张)",
            ))
            # 图片行
            for img in images:
                record_idx = len(self._records)
                self._records.append(img)
                self._row_entries.append(RowEntry(
                    row_type="image",
                    record_idx=record_idx,
                    header_text=None,
                ))
        self._pixmap_cache.clear()
        self._pending_rows.clear()
        self._buffer_first_row = 0
        self._buffer_last_row = 0
        self.endResetModel()

    def set_columns(self, columns: int) -> None:
        """设置列数 — 影响缓冲范围计算。

        Args:
            columns: 列数。
        """
        self._columns = max(1, columns)

    # ── 行号 / 索引转换 ─────────────────────────────────────

    def row_to_record_idx(self, row: int) -> int | None:
        """行号 → _records 索引。

        标题行返回 None。

        Args:
            row: Model 行号。

        Returns:
            _records 中的索引，或 None（标题行/无效行）。
        """
        if row < 0 or row >= len(self._row_entries):
            return None
        entry = self._row_entries[row]
        return entry.record_idx

    def record_idx_to_row(self, idx: int) -> int:
        """_records 索引 → 行号。

        Args:
            idx: _records 中的索引。

        Returns:
            对应的 Model 行号，未找到返回 -1。
        """
        for row, entry in enumerate(self._row_entries):
            if entry.record_idx == idx:
                return row
        return -1

    def get_record(self, row: int) -> ImageRecord | None:
        """获取指定行的 ImageRecord。

        Args:
            row: Model 行号。

        Returns:
            ImageRecord 实例，标题行或无效行返回 None。
        """
        record_idx = self.row_to_record_idx(row)
        if record_idx is None or record_idx < 0 or record_idx >= len(self._records):
            return None
        return self._records[record_idx]

    def get_record_by_id(self, image_id: int) -> ImageRecord | None:
        """根据图片 ID 查找 ImageRecord。

        Args:
            image_id: 图片数据库 ID。

        Returns:
            匹配的 ImageRecord，未找到返回 None。
        """
        for record in self._records:
            if record.id == image_id:
                return record
        return None

    # ── 核心：动态缓存管理 ──────────────────────────────────

    def update_visible_range(self, first_row: int, last_row: int) -> None:
        """更新可见范围 — 加载范围内缩略图，卸载范围外缩略图。

        策略：
        1. 扩展缓冲：first_row -= BUFFER_ROWS * columns, last_row += BUFFER_ROWS * columns
        2. 对范围内行：若 cache 未命中且非 pending → 先查磁盘缓存（同步），
           未命中则提交异步加载
        3. 对范围外行：从 cache 中移除 → emit dataChanged → Delegate 重绘为占位图

        Args:
            first_row: 可见区域第一行。
            last_row: 可见区域最后一行。
        """
        if not self._row_entries:
            return

        total_rows = len(self._row_entries)
        first_row = max(0, first_row)
        last_row = min(total_rows - 1, last_row)

        if first_row > last_row:
            return

        # 扩展缓冲范围
        buffer = GRID_BUFFER_ROWS * self._columns
        buf_first = max(0, first_row - buffer)
        buf_last = min(total_rows - 1, last_row + buffer)

        # 更新缓冲范围跟踪
        self._buffer_first_row = buf_first
        self._buffer_last_row = buf_last

        # ── 加载范围内缩略图 ──
        async_items: list[tuple[str, str]] = []
        async_rows: list[int] = []

        for row in range(buf_first, buf_last + 1):
            entry = self._row_entries[row]
            if entry.row_type != "image" or entry.record_idx is None:
                continue

            # 已缓存或正在加载，跳过
            if row in self._pixmap_cache:
                continue
            if row in self._pending_rows:
                continue

            record = self._records[entry.record_idx]

            try:
                if not record.file_hash:
                    # file_hash 为空，直接用 QPixmap 加载原始文件并缩放
                    if record.path:
                        pixmap = QPixmap(record.path)
                        if not pixmap.isNull():
                            self.set_pixmap(row, pixmap)
                        else:
                            logger.warning("无法加载图片文件: %s", record.path)
                    continue

                # 先查磁盘缓存（同步）
                if self._thumb_gen is not None:
                    cache_path = self._thumb_gen.cache.get(record.file_hash)
                    if cache_path:
                        pixmap = QPixmap(cache_path)
                        if not pixmap.isNull():
                            self.set_pixmap(row, pixmap)
                            continue
                        else:
                            # 缓存文件损坏，删除后重新生成
                            logger.warning("缓存文件损坏，删除: %s", cache_path)
                            try:
                                import os
                                if os.path.exists(cache_path):
                                    os.remove(cache_path)
                            except OSError as exc:
                                logger.warning("删除损坏缓存失败: %s, %s", cache_path, exc)

                # 磁盘缓存未命中
                if self._async_loader is not None:
                    async_items.append((record.file_hash, record.path))
                    async_rows.append(row)
                    self._pending_rows.add(row)
                elif self._thumb_gen is not None:
                    # 无异步加载器，同步生成（回退方案）
                    generated_path = self._thumb_gen.get_or_generate(
                        record.file_hash, record.path, THUMBNAIL_SIZE
                    )
                    if generated_path:
                        pixmap = QPixmap(generated_path)
                        if not pixmap.isNull():
                            self.set_pixmap(row, pixmap)
                        else:
                            logger.warning("生成的缩略图无法加载: %s", generated_path)
            except Exception as exc:
                logger.error("加载缩略图异常: %s, %s", record.path, exc)

        # 提交异步加载批次
        if async_items and self._async_loader is not None:
            self._async_loader.submit(async_items, async_rows)
            if not self._async_loader.isRunning():
                self._async_loader.start()

        # ── 卸载范围外缩略图 ──
        rows_to_unload = [
            r for r in list(self._pixmap_cache.keys())
            if r < buf_first or r > buf_last
        ]
        for row in rows_to_unload:
            del self._pixmap_cache[row]
            self._pending_rows.discard(row)
            self.dataChanged.emit(self.index(row), self.index(row))

    def set_pixmap(self, row: int, pixmap: QPixmap) -> None:
        """设置指定行的 QPixmap 并通知视图更新。

        pixmap 会被缩放到 GRID_THUMBNAIL_SIZE 后存入缓存。

        Args:
            row: Model 行号。
            pixmap: 缩略图 QPixmap。
        """
        scaled = pixmap.scaled(
            GRID_THUMBNAIL_SIZE,
            GRID_THUMBNAIL_SIZE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._pixmap_cache[row] = scaled
        self.dataChanged.emit(self.index(row), self.index(row))

    def clear_pixmap(self, row: int) -> None:
        """清除指定行的 QPixmap 并通知视图更新。

        Args:
            row: Model 行号。
        """
        if row in self._pixmap_cache:
            del self._pixmap_cache[row]
        self.dataChanged.emit(self.index(row), self.index(row))

    # ── 选中状态管理 ────────────────────────────────────────

    def set_selected(self, ids: set[int]) -> None:
        """更新选中状态并通知视图重绘。

        Args:
            ids: 选中的图片 ID 集合。
        """
        self._selected_ids = set(ids)
        if self._row_entries:
            self.dataChanged.emit(
                self.index(0),
                self.index(len(self._row_entries) - 1),
            )

    def get_selected(self) -> set[int]:
        """返回当前选中的图片 ID 集合。

        Returns:
            选中 ID 集合的副本。
        """
        return set(self._selected_ids)

    def select_all(self) -> None:
        """选中所有图片。"""
        self._selected_ids.clear()
        for record in self._records:
            if record.id is not None:
                self._selected_ids.add(record.id)
        if self._row_entries:
            self.dataChanged.emit(
                self.index(0),
                self.index(len(self._row_entries) - 1),
            )

    def clear_selection(self) -> None:
        """清除所有选中。"""
        self._selected_ids.clear()
        if self._row_entries:
            self.dataChanged.emit(
                self.index(0),
                self.index(len(self._row_entries) - 1),
            )

    # ── 异步加载回调 ────────────────────────────────────────

    def on_thumbnail_ready(self, row: int, cache_path: str) -> None:
        """异步缩略图就绪回调。

        1. 从 _pending_rows 中移除该 row
        2. 检查该 row 是否仍在缓冲范围内（用户可能已滚走）
        3. 若在范围内 → QPixmap(cache_path) → set_pixmap(row, pixmap)
        4. 若不在范围内 → 丢弃（避免加载已卸载的缩略图）

        Args:
            row: Model 行号。
            cache_path: 缩略图缓存文件路径。
        """
        self._pending_rows.discard(row)

        # 检查 row 是否仍在缓冲范围内
        if not (self._buffer_first_row <= row <= self._buffer_last_row):
            logger.debug("缩略图就绪但行 %d 已超出缓冲范围，丢弃", row)
            return

        # 检查行是否仍有效
        if row < 0 or row >= len(self._row_entries):
            return

        entry = self._row_entries[row]
        if entry.row_type != "image":
            return

        pixmap = QPixmap(cache_path)
        if not pixmap.isNull():
            self.set_pixmap(row, pixmap)
        else:
            logger.warning("异步加载的缩略图无法加载: %s", cache_path)

    # ── 依赖注入 ────────────────────────────────────────────

    def set_thumbnail_generator(self, gen: Any) -> None:
        """设置缩略图生成器。

        Args:
            gen: ThumbnailGenerator 实例。
        """
        self._thumb_gen = gen

    def set_async_loader(self, loader: Any) -> None:
        """设置异步加载器并连接回调信号。

        Args:
            loader: ThumbnailAsyncLoader 实例。
        """
        self._async_loader = loader
        if loader is not None:
            loader.thumbnail_ready.connect(self.on_thumbnail_ready)
            logger.debug("异步缩略图加载器已连接到 ImageModel")
