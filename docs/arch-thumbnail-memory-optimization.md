# 架构设计：缩略图内存优化 — 虚拟化与动态加载/卸载

| 项目信息 | |
|---|---|
| **项目名称** | `photomanager_thumbnail_memory_optimization` |
| **架构师** | Bob |
| **版本** | v1.0 |
| **日期** | 2026-07-13 |
| **关联 PRD** | `docs/prd-thumbnail-memory-optimization.md` |
| **技术栈 (GUI)** | PyQt6 |
| **技术栈 (WebUI)** | 原生 JS + Flask |

---

## 目录

- [Part A: 系统设计](#part-a-系统设计)
  - [1. 实现方案](#1-实现方案)
  - [2. 文件列表](#2-文件列表)
  - [3. 数据结构和接口（类图）](#3-数据结构和接口类图)
  - [4. 程序调用流程（时序图）](#4-程序调用流程时序图)
  - [5. 待明确事项](#5-待明确事项)
- [Part B: 任务分解](#part-b-任务分解)
  - [6. 依赖包列表](#6-依赖包列表)
  - [7. 任务列表](#7-任务列表)
  - [8. 共享知识](#8-共享知识)
  - [9. 任务依赖图](#9-任务依赖图)

---

# Part A: 系统设计

## 1. 实现方案

### 1.1 核心技术挑战

| # | 挑战 | 说明 |
|---|---|---|
| CH1 | **QWidget 数量爆炸** | 当前 `_rebuild_grid()` 为每张图片创建 `ThumbnailCell(QWidget)`，万级图片 = 万个 QWidget（含 QVBoxLayout + 2×QLabel + QTimer），约 2GB 内存 |
| CH2 | **QPixmap 永不释放** | `_thumbnail_loaded` 一旦为 True 永不回退，所有已加载的 QPixmap 永久留在 QLabel 中，内存只增不减 |
| CH3 | **分组显示兼容** | `load_grouped_images()` 需要在 QListView 的统一行模型中插入分组标题行，Delegate 需区分标题行与图片行 |
| CH4 | **信号路由保持兼容** | ThumbnailGrid 对外暴露 10+ 信号，MainWindow 已连接全部信号。重构内部实现时信号签名必须不变 |
| CH5 | **WebUI DOM 清理时机** | 翻页后旧页 DOM 被 `innerHTML` 替换清除，但浏览器 HTTP 缓存仍保留已下载缩略图，长时间浏览导致内存持续增长 |
| CH6 | **异步加载器索引语义变更** | `ThumbnailAsyncLoader` 回调使用 `cell_index`（`_cells` 列表索引），重构后需改为 Model 行号，且分组模式下行号与图片索引不一致 |

### 1.2 GUI 端实现方案：QListView + QAbstractListModel + QStyledItemDelegate

**采用一步到位策略**（不分阶段），理由：

1. 分阶段先做 Model + QGridLayout 再迁移 QListView 会导致两次大规模改写 `thumbnail_grid.py`，工作量翻倍
2. QListView + Model + Delegate 是 Qt 原生虚拟化方案，控件数量恒定（Qt 内部只创建可见区域的 editor/painter），从根本上解决 CH1
3. Model 与 Delegate 解耦清晰，可独立开发和测试

**架构总览**：

```
MainWindow
  └─ ThumbnailGrid (QWidget) — 外壳保持不变，信号签名不变
       ├─ ImageModel (QAbstractListModel) — 管理 ImageRecord 元数据 + QPixmap 动态缓存
       │    ├─ _records: list[ImageRecord]           — 仅元数据，无 QPixmap
       │    ├─ _row_entries: list[RowEntry]           — 行映射（普通行/标题行）
       │    ├─ _pixmap_cache: dict[int, QPixmap]      — 动态缓存，仅可见+缓冲范围
       │    ├─ _pending_rows: set[int]                — 正在异步加载的行号
       │    └─ data(role) → 元数据 / QPixmap / 选中状态 / 行类型
       ├─ ThumbnailDelegate (QStyledItemDelegate) — 负责绘制
       │    ├─ paint() → 绘制缩略图 + 文件名 + 选中边框 + 加载占位 + 分组标题
       │    ├─ sizeHint() → 返回 cell 尺寸
       │    └─ editorEvent() → 鼠标事件路由（点击/双击/右键）
       ├─ QListView (替代 QScrollArea + QGridLayout)
       │    ├─ setViewMode(IconMode)
       │    ├─ setUniformItemSizes(True)
       │    ├─ setModel(image_model)
       │    └─ setItemDelegate(delegate)
       └─ ThumbnailAsyncLoader (保留，回调适配) — row_index 替代 cell_index
```

**关键设计决策**：

#### D1: RowEntry 统一行模型（解决 CH3 分组显示）

Model 不直接暴露 `list[ImageRecord]`，而是维护 `list[RowEntry]`。每行要么是图片行，要么是分组标题行：

```python
@dataclass
class RowEntry:
    """Model 行条目 — 统一表示图片行和分组标题行。"""
    row_type: Literal["image", "header"]
    record_idx: int | None    # 图片行 → _records 索引；标题行 → None
    header_text: str | None   # 标题行 → "2024年1月 (15 张)"；图片行 → None
```

- 扁平模式：所有 RowEntry 的 `row_type == "image"`
- 分组模式：每个分组前插入一个 `row_type == "header"` 的 RowEntry
- `data()` 根据 `row_type` 返回不同数据
- Delegate 的 `paint()` 根据 `row_type` 选择绘制逻辑

#### D2: QPixmap 动态缓存与卸载（解决 CH2）

```
滚动事件 → _on_scroll_changed()
         → _update_visible_range()
            ├─ 计算可见行范围 [first_row, last_row]
            ├─ 扩展缓冲范围 [first_row - BUFFER_ROWS*columns, last_row + BUFFER_ROWS*columns]
            ├─ 对范围内行：若 _pixmap_cache 未命中且非 pending → 请求异步加载
            └─ 对范围外行：从 _pixmap_cache 中移除 → emit dataChanged → Delegate 重绘为占位图
```

- `_pixmap_cache: dict[int, QPixmap]` — key 是 Model 行号
- 卸载时直接 `del self._pixmap_cache[row]`，QPixmap 被 Python GC 回收
- `data(DecorationRole)` 返回 cache 中的 QPixmap 或 None（Delegate 绘制占位图）

#### D3: 信号路由保持兼容（解决 CH4）

ThumbnailGrid 的 10+ 信号签名完全保持不变。内部实现变更：
- 旧：`ThumbnailCell.clicked → _on_cell_clicked → 遍历 _cells 查找 → 发射信号`
- 新：`Delegate.editorEvent → _on_index_clicked(model_index) → model.row_to_record_idx → 发射信号`

MainWindow 中的信号连接代码**不需要修改**（信号名和参数类型不变）。

#### D4: AsyncLoader 回调适配（解决 CH6）

`ThumbnailAsyncLoader` 的信号签名从 `thumbnail_ready(int, str)` 改为 `thumbnail_ready(int, str)` — **签名不变**，但语义从 `cell_index` 变为 `row_index`。ImageModel 接收回调后：
1. 检查该 row 是否仍在缓冲范围内（用户可能已滚走）
2. 若在范围内 → 加载 QPixmap 到 `_pixmap_cache` → `emit dataChanged`
3. 若不在范围内 → 丢弃（避免加载已卸载的缩略图）

### 1.3 WebUI 端实现方案：ThumbRangeManager

**架构总览**：

```
app.js
  ├─ ThumbRangeManager (新增) — 缩略图范围管理器
  │    ├─ currentPage: number
  │    ├─ preloadRange: 2 (上下预加载页数)
  │    ├─ activeThumbIds: Set<number> — 当前活跃缩略图 ID（当前页±2页）
  │    ├─ PLACEHOLDER_GIF: string — 1×1 透明 GIF data URI
  │    ├─ registerPage(page, imageIds) — 注册当前页缩略图
  │    ├─ preloadAdjacent() — 预加载上下2页（通过 Image() 对象预取）
  │    └─ cleanup() — 清理超出3页范围的 <img> src
  ├─ renderGrid(images) — 修改：渲染后注册到 RangeManager
  ├─ loadPage() — 修改：渲染后触发预加载 + 清理
  └─ doSearch() — P2: 分页化（暂不实现）
```

**关键设计决策**：

#### D5: src 清除策略（Q5 决策）

清除 `<img>` 的 `src` 属性，设为 1×1 透明 GIF data URI：

```javascript
const PLACEHOLDER_GIF = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';

cleanup() {
    // 遍历 DOM 中所有 .thumb-img
    document.querySelectorAll('.thumb-img').forEach(img => {
        const id = parseInt(img.closest('.thumb-card').dataset.id);
        if (!this.activeThumbIds.has(id)) {
            img.src = PLACEHOLDER_GIF;  // 清除真实缩略图，释放解码内存
        }
    });
}
```

保留 DOM 结构（`.thumb-card` 元素不删除），仅清除图片数据。重新进入范围时恢复 `src`。

#### D6: 预加载策略（P1-4）

使用 `Image()` 对象预取上下 2 页缩略图，利用浏览器 HTTP 缓存：

```javascript
preloadAdjacent() {
    for (const offset of [-2, -1, 1, 2]) {
        const page = this.currentPage + offset;
        if (page < 1 || page > this.totalPages) continue;
        const imageIds = this.pageImageIds.get(page);
        if (!imageIds) continue;
        imageIds.forEach(id => {
            const img = new Image();
            img.src = API.thumbUrl(id);  // 预取到浏览器缓存
        });
    }
}
```

翻页时 `renderGrid()` 渲染的 `<img src>` 直接命中浏览器 HTTP 缓存，无需重新网络请求。

### 1.4 是否需要分阶段实施

**结论：一步到位**，不分阶段。

| 考量 | 分阶段 | 一步到位 |
|------|--------|----------|
| 工作量 | Phase 1 改 Model+QGridLayout，Phase 2 迁 QListView，thumbnail_grid.py 改两次 | 一次改完 |
| 回归风险 | 每个 Phase 独立测试，风险分散 | 一次性回归测试 |
| 代码质量 | Phase 1 的临时代码在 Phase 2 被丢弃 | 无临时代码 |

选择一步到位：thumbnail_grid.py 的改动量在两种方案下相近（核心逻辑都要重写），分阶段反而引入临时适配代码。通过完善的任务分解和测试覆盖来控制回归风险。

---

## 2. 文件列表

### 2.1 新建文件

| 文件路径 | 说明 |
|----------|------|
| `gui/image_model.py` | `ImageModel(QAbstractListModel)` — 管理元数据 + QPixmap 动态缓存 + 行映射 |
| `gui/thumbnail_delegate.py` | `ThumbnailDelegate(QStyledItemDelegate)` — 绘制缩略图/文件名/选中边框/分组标题/加载占位 |
| `resources/web/js/thumb_range_manager.js` | `ThumbRangeManager` — WebUI 缩略图范围管理器 |

### 2.2 修改文件

| 文件路径 | 修改范围 | 说明 |
|----------|----------|------|
| `config.py` | L108-110 区域 | `GRID_BUFFER_ROWS`: 2 → 20；新增 `WEB_THUMB_PRELOAD_PAGES = 2` |
| `workers/thumbnail_async_loader.py` | L26, L46, L60-62 | 回调语义从 `cell_index` → `row_index`；文档注释更新；`submit()` 参数名从 `cell_indices` → `row_indices` |
| `gui/thumbnail_grid.py` | **完全重写**（726行→~400行） | 从 `QScrollArea + QGridLayout + ThumbnailCell` 重构为 `QListView + ImageModel + ThumbnailDelegate`；删除 `ThumbnailCell` 类；信号签名保持不变 |
| `gui/main_window.py` | L124-132, L337-366 | 适配新 ThumbnailGrid：注入 Model/Delegate；`set_thumbnail_generator` / `set_thumbnail_async_loader` 改为注入到 Model；信号连接代码不变 |
| `resources/web/js/app.js` | L31-38, L152-170, L180-181 | 引入 ThumbRangeManager；`renderGrid()` 渲染后注册活跃缩略图；`loadPage()` 后触发预加载+清理 |
| `resources/web/index.html` | `<head>` 区域 | 新增 `<script src="/static/js/thumb_range_manager.js"></script>` |

### 2.3 不修改的文件（确认不受影响）

| 文件路径 | 理由 |
|----------|------|
| `database/models.py` | `ImageRecord` dataclass 不变，Model 引用它 |
| `utils/thumbnail_cache.py` | 磁盘缓存机制不变 |
| `core/thumbnail_generator.py` | 三级回退生成不变 |
| `web/api/images.py` | P0 不改后端分页；`get_thumbnail()` 接口不变 |
| `web/services/dto.py` | DTO 不变 |

---

## 3. 数据结构和接口（类图）

```mermaid
classDiagram
    direction TB

    %% ── 数据结构 ──
    class RowEntry {
        +row_type: Literal["image", "header"]
        +record_idx: int | None
        +header_text: str | None
    }

    class ImageRecord {
        +id: int | None
        +path: str
        +filename: str
        +file_hash: str | None
        +file_size: int
        +shoot_time: str | None
        +dominant_color: str | None
        +histogram_type: str | None
        +is_favorite: bool
    }

    %% ── GUI Model ──
    class ImageModel {
        -_records: list[ImageRecord]
        -_row_entries: list[RowEntry]
        -_pixmap_cache: dict[int, QPixmap]
        -_pending_rows: set[int]
        -_selected_ids: set[int]
        -_columns: int
        -_thumb_gen: ThumbnailGenerator
        -_async_loader: ThumbnailAsyncLoader

        +rowCount(parent) int
        +data(index, role) Any
        +flags(index) Qt.ItemFlags
        +set_records(records: list[ImageRecord]) void
        +set_grouped_records(groups: dict[str, list[ImageRecord]]) void
        +set_columns(columns: int) void
        +set_thumbnail_generator(gen) void
        +set_async_loader(loader) void
        +row_to_record_idx(row: int) int | None
        +record_idx_to_row(idx: int) int
        +get_record(row: int) ImageRecord | None
        +update_visible_range(first_row: int, last_row: int) void
        +set_pixmap(row: int, pixmap: QPixmap) void
        +clear_pixmap(row: int) void
        +set_selected(ids: set[int]) void
        +get_selected() set[int]
        +select_all() void
        +clear_selection() void
        +on_thumbnail_ready(row: int, cache_path: str) void
    }

    %% ── GUI Delegate ──
    class ThumbnailDelegate {
        -_loading_angle: int
        -_loading_timer: QTimer

        +paint(painter, option, index) void
        +sizeHint(option, index) QSize
        +editorEvent(event, model, option, index) bool
        -_paint_image(painter, option, index) void
        -_paint_header(painter, option, index) void
        -_paint_placeholder(painter, option) void
        -_paint_selection(painter, option) void
    }

    %% ── GUI ThumbnailGrid (重构后) ──
    class ThumbnailGrid {
        +image_selected: pyqtSignal(int)
        +images_selected: pyqtSignal(list)
        +image_double_clicked: pyqtSignal(str)
        +showcase_context_requested: pyqtSignal(int)
        +tag_context_requested: pyqtSignal(int)
        +delete_index_requested: pyqtSignal(int)
        +batch_tag_requested: pyqtSignal(list)
        +batch_delete_requested: pyqtSignal(list)
        +open_folder_requested: pyqtSignal(str)
        +open_with_requested: pyqtSignal(str)
        +view_histogram_requested: pyqtSignal(int)
        +view_color_requested: pyqtSignal(int)

        -_model: ImageModel
        -_delegate: ThumbnailDelegate
        -_list_view: QListView
        -_anchor_row: int

        +load_images(records: list[ImageRecord]) void
        +load_grouped_images(groups: dict[str, list[ImageRecord]]) void
        +clear() void
        +select_all() void
        +set_thumbnail_generator(gen) void
        +set_thumbnail_async_loader(loader) void
        -_setup_ui() void
        -_on_scroll_changed() void
        -_on_index_clicked(index) void
        -_on_index_double_clicked(index) void
        -_on_context_menu(global_pos) void
        -_on_thumbnail_ready(row, cache_path) void
        -_on_batch_finished() void
        -_recalculate_columns() void
        -_show_context_menu(image_id, global_pos) void
    }

    %% ── AsyncLoader (微调) ──
    class ThumbnailAsyncLoader {
        +thumbnail_ready: pyqtSignal(int, str)
        +batch_finished: pyqtSignal()
        -_items: list[tuple[int, str, str]]
        -_is_cancelled: bool

        +submit(items: list, row_indices: list) void
        +run() void
        +cancel() void
    }

    %% ── WebUI ThumbRangeManager ──
    class ThumbRangeManager {
        +currentPage: number
        +pageSize: number
        +preloadRange: number
        +totalPages: number
        -_pageImageIds: Map<number, number[]>
        -_activeThumbIds: Set<number>
        +PLACEHOLDER_GIF: string

        +init(pageSize, preloadRange) void
        +registerPage(page, imageIds) void
        +setTotalPages(total) void
        +setCurrentPage(page) void
        +getActiveThumbIds() Set<number>
        +preloadAdjacent() void
        +cleanup() void
        +restoreSrc(imgElement, imageId) void
    }

    %% ── 关系 ──
    ImageModel --> RowEntry : 持有 list[RowEntry]
    RowEntry --> ImageRecord : record_idx 索引
    ImageModel --> ThumbnailAsyncLoader : 持有引用，接收回调
    ThumbnailGrid --> ImageModel : 持有
    ThumbnailGrid --> ThumbnailDelegate : 持有
    ThumbnailGrid --> ThumbnailAsyncLoader : 通过 Model 间接持有
    ThumbnailDelegate --> ImageModel : 通过 index 读取 data()
```

### 3.1 ImageModel 详细接口

```python
class ImageModel(QAbstractListModel):
    """图片数据模型 — 管理元数据 + QPixmap 动态缓存。

    核心职责：
    1. 持有所有 ImageRecord 元数据（不持有所有 QPixmap）
    2. 维护行映射（支持分组标题行）
    3. 动态管理 QPixmap 缓存（仅可见+缓冲范围）
    4. 管理选中状态
    5. 对接 ThumbnailAsyncLoader

    Custom Roles:
        ImageRole = Qt.UserRole + 1    → ImageRecord
        RowTypeRole = Qt.UserRole + 2  → "image" | "header"
        HeaderTextRole = Qt.UserRole + 3 → str | None
        SelectedRole = Qt.UserRole + 4 → bool
        ThumbnailRole = Qt.DecorationRole → QPixmap | None
    """

    # 自定义数据角色
    ImageRole = Qt.ItemDataRole.UserRole + 1
    RowTypeRole = Qt.ItemDataRole.UserRole + 2
    HeaderTextRole = Qt.ItemDataRole.UserRole + 3
    SelectedRole = Qt.ItemDataRole.UserRole + 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self._records: list[ImageRecord] = []
        self._row_entries: list[RowEntry] = []
        self._pixmap_cache: dict[int, QPixmap] = {}  # row → QPixmap
        self._pending_rows: set[int] = set()
        self._selected_ids: set[int] = set()
        self._columns: int = 4
        self._thumb_gen = None
        self._async_loader = None

    def rowCount(self, parent=QModelIndex()) -> int:
        """返回总行数（含分组标题行）。"""
        return len(self._row_entries)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        """返回指定行的数据。

        - DisplayRole → 文件名（图片行）或标题文本（标题行）
        - DecorationRole → QPixmap（缓存命中时）或 None
        - ImageRole → ImageRecord
        - RowTypeRole → "image" | "header"
        - HeaderTextRole → 标题文本（仅标题行）
        - SelectedRole → 是否选中
        """

    def flags(self, index) -> Qt.ItemFlag:
        """返回行标志 — 图片行可选中可启用；标题行不可选中。"""

    def set_records(self, records: list[ImageRecord]) -> None:
        """设置扁平图片列表（无分组）。"""

    def set_grouped_records(self, groups: dict[str, list[ImageRecord]]) -> None:
        """设置分组图片列表 — 每组前插入标题行。"""

    def set_columns(self, columns: int) -> None:
        """设置列数 — 影响缓冲范围计算。"""

    def row_to_record_idx(self, row: int) -> int | None:
        """行号 → _records 索引（标题行返回 None）。"""

    def record_idx_to_row(self, idx: int) -> int:
        """_records 索引 → 行号（用于定位特定图片）。"""

    def get_record(self, row: int) -> ImageRecord | None:
        """获取指定行的 ImageRecord（标题行返回 None）。"""

    def update_visible_range(self, first_row: int, last_row: int) -> None:
        """更新可见范围 — 加载范围内缩略图，卸载范围外缩略图。

        1. 扩展缓冲：first_row -= BUFFER_ROWS * columns, last_row += BUFFER_ROWS * columns
        2. 对范围内行：若 cache 未命中且非 pending → 请求异步加载
        3. 对范围外行：从 cache 中移除 → emit dataChanged
        """

    def set_pixmap(self, row: int, pixmap: QPixmap) -> None:
        """设置指定行的 QPixmap 并通知视图更新。"""

    def clear_pixmap(self, row: int) -> None:
        """清除指定行的 QPixmap 并通知视图更新。"""

    def set_selected(self, ids: set[int]) -> None:
        """更新选中状态并通知视图重绘。"""

    def get_selected(self) -> set[int]:
        """返回当前选中的图片 ID 集合。"""

    def select_all(self) -> None:
        """选中所有图片。"""

    def clear_selection(self) -> None:
        """清除所有选中。"""

    def on_thumbnail_ready(self, row: int, cache_path: str) -> None:
        """异步缩略图就绪回调。

        1. 从 _pending_rows 中移除该 row
        2. 检查该 row 是否仍在缓冲范围内（用户可能已滚走）
        3. 若在范围内 → QPixmap(cache_path) → set_pixmap(row, pixmap)
        4. 若不在范围内 → 丢弃（避免加载已卸载的缩略图）
        """
```

### 3.2 ThumbnailDelegate 详细接口

```python
class ThumbnailDelegate(QStyledItemDelegate):
    """缩略图绘制代理 — 负责绘制缩略图、文件名、选中边框、分组标题、加载占位。

    根据 Model data() 返回的 RowTypeRole 决定绘制方式：
    - "image" → 绘制缩略图（或加载占位）+ 文件名 + 选中边框
    - "header" → 绘制分组标题文本
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading_angle = 0
        self._loading_timer = QTimer(parent)
        self._loading_timer.timeout.connect(self._update_loading_angle)
        self._loading_timer.start(80)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex) -> None:
        """绘制单元格。

        1. 读取 index.data(RowTypeRole)
        2. 若 "header" → _paint_header()
        3. 若 "image" → _paint_image()
        """

    def sizeHint(self, option: QStyleOptionViewItem,
                 index: QModelIndex) -> QSize:
        """返回单元格尺寸。

        - 图片行：GRID_THUMBNAIL_SIZE × (GRID_THUMBNAIL_SIZE + 40) + margin
        - 标题行：全宽 × 30px
        """

    def editorEvent(self, event: QEvent, model: QAbstractItemModel,
                    option: QStyleOptionViewItem,
                    index: QModelIndex) -> bool:
        """处理鼠标事件 — 路由到 ThumbnailGrid 的信号。

        - MouseButtonPress (Left) → 发射 clicked 信号
        - MouseButtonDblClick (Left) → 发射 double_clicked 信号
        - MouseButtonPress (Right) → 发射 context_menu 信号

        返回 True 表示事件已处理。
        """

    def _paint_image(self, painter, option, index) -> None:
        """绘制图片行：缩略图（或加载占位）+ 文件名 + 选中边框。"""

    def _paint_header(self, painter, option, index) -> None:
        """绘制分组标题行：粗体文本 + 背景色。"""

    def _paint_placeholder(self, painter, rect) -> None:
        """绘制加载占位图 — 旋转 spinner 或 "加载中..." 文本。"""

    def _paint_selection(self, painter, rect, selected: bool) -> None:
        """绘制选中状态边框。"""

    def _update_loading_angle(self) -> None:
        """更新加载动画角度并触发视图重绘。"""
```

### 3.3 ThumbnailGrid 重构后接口

```python
class ThumbnailGrid(QWidget):
    """缩略图网格 — QListView + ImageModel + ThumbnailDelegate。

    对外接口与信号签名完全保持不变，MainWindow 无需修改信号连接。
    内部实现从 QScrollArea + QGridLayout + ThumbnailCell 重构为 QListView 架构。
    """

    # ── 信号（签名不变）──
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

    def __init__(self, parent=None):
        super().__init__(parent)
        self._model = ImageModel(self)
        self._delegate = ThumbnailDelegate(self)
        self._anchor_row = -1
        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建 UI — QListView + Model + Delegate。"""
        # QListView 配置
        # setViewMode(IconMode), setUniformItemSizes(True)
        # setResizeMode(Adjust)
        # setModel(self._model)
        # setItemDelegate(self._delegate)
        # verticalScrollBar().valueChanged → _on_scroll_changed

    def load_images(self, records: list[ImageRecord]) -> None:
        """加载图片（扁平模式）。"""
        self._model.set_records(records)
        self._model.clear_selection()
        # 延迟触发可见范围加载

    def load_grouped_images(self, groups: dict[str, list[ImageRecord]]) -> None:
        """按分组加载图片。"""
        self._model.set_grouped_records(groups)
        self._model.clear_selection()

    def clear(self) -> None:
        """清空网格。"""
        self._model.set_records([])

    def select_all(self) -> None:
        """选中所有图片。"""
        self._model.select_all()

    def set_thumbnail_generator(self, gen) -> None:
        """设置缩略图生成器 — 注入到 Model。"""
        self._model.set_thumbnail_generator(gen)

    def set_thumbnail_async_loader(self, loader) -> None:
        """设置异步加载器 — 注入到 Model，连接回调。"""
        self._model.set_async_loader(loader)

    def _on_scroll_changed(self) -> None:
        """滚动回调 — 计算可见范围并更新缓存。"""
        # 从 QListView 获取可见行范围
        # 调用 model.update_visible_range(first_row, last_row)

    def _on_index_clicked(self, index: QModelIndex) -> None:
        """单元格点击 — 支持 Ctrl/Shift 多选。"""
        # 读取 model data(ImageRole) 获取 ImageRecord
        # 处理选中逻辑
        # 发射 image_selected / images_selected

    def _on_index_double_clicked(self, index: QModelIndex) -> None:
        """单元格双击 — 发射 image_double_clicked。"""

    def _on_context_menu(self, pos: QPoint) -> None:
        """右键菜单 — 与原实现逻辑一致。"""

    def _on_thumbnail_ready(self, row: int, cache_path: str) -> None:
        """异步缩略图就绪 — 转发到 Model。"""
        self._model.on_thumbnail_ready(row, cache_path)

    def _on_batch_finished(self) -> None:
        """异步批量加载完成 — 重新扫描可见区域。"""
        self._on_scroll_changed()

    def _recalculate_columns(self) -> None:
        """窗口大小变化时重新计算列数。"""

    def keyPressEvent(self, event) -> None:
        """键盘快捷键 — Ctrl+A 全选。"""
```

### 3.4 ThumbRangeManager 详细接口

```javascript
/**
 * 缩略图范围管理器 — 管理当前页±preloadRange 页的缩略图生命周期。
 *
 * 核心策略：
 * 1. 翻页后注册当前页缩略图 ID 到 activeThumbIds
 * 2. 预加载上下 preloadRange 页的缩略图（通过 Image() 预取到浏览器缓存）
 * 3. 清理超出 (currentPage ± preloadRange) 范围的 <img> src（设为占位 GIF）
 * 4. 重新进入范围时从浏览器缓存恢复 src
 */
class ThumbRangeManager {
    constructor() {
        this.currentPage = 1;
        this.pageSize = 60;
        this.preloadRange = 2;
        this.totalPages = 0;
        this._pageImageIds = new Map();    // page → imageIds[]
        this._activeThumbIds = new Set();  // 当前活跃的缩略图 ID
        this.PLACEHOLDER_GIF = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
    }

    init(pageSize, preloadRange) { ... }

    registerPage(page, imageIds) {
        // 存储该页的图片 ID 列表
        // 更新 activeThumbIds = 当前页 ± preloadRange 范围内所有 ID
        // 调用 cleanup() 清理范围外缩略图
    }

    setTotalPages(total) { ... }
    setCurrentPage(page) { ... }

    getActiveThumbIds() {
        return this._activeThumbIds;
    }

    preloadAdjacent() {
        // 对 currentPage ± preloadRange 页的每个 imageId
        // 创建 new Image() 并设置 src，预取到浏览器 HTTP 缓存
    }

    cleanup() {
        // 遍历 DOM 中所有 .thumb-img
        // 若其 imageId 不在 activeThumbIds 中 → 设 src = PLACEHOLDER_GIF
    }

    restoreSrc(imgElement, imageId) {
        // 恢复单个 <img> 的 src（从浏览器缓存加载，无网络请求）
        imgElement.src = API.thumbUrl(imageId);
    }

    onPageChanged(page) {
        // 翻页后调用：
        // 1. setCurrentPage(page)
        // 2. registerPage(page, imageIds)
        // 3. preloadAdjacent()
        // 4. cleanup()
    }
}
```

---

## 4. 程序调用流程（时序图）

### 4.1 GUI 滚动加载/卸载缩略图

```mermaid
sequenceDiagram
    participant User as 用户
    participant ListView as QListView
    participant Grid as ThumbnailGrid
    participant Model as ImageModel
    participant Loader as ThumbnailAsyncLoader
    participant Gen as ThumbnailGenerator
    participant Delegate as ThumbnailDelegate

    Note over User,Delegate: ── 初始加载 ──
    User->>Grid: load_images(records)
    Grid->>Model: set_records(records)
    Model->>Model: beginResetModel() / endResetModel()
    Grid->>Grid: _on_scroll_changed()

    Note over Grid,Model: ── 计算可见范围 ──
    Grid->>ListView: 获取可见行范围
    ListView-->>Grid: [first_row, last_row]
    Grid->>Model: update_visible_range(first_row, last_row)
    Model->>Model: 扩展缓冲: first -= 20*cols, last += 20*cols

    loop 对范围内每个 row
        Model->>Model: _pixmap_cache[row] 未命中?
        Model->>Gen: cache.get(file_hash)
        alt 缓存命中
            Gen-->>Model: cache_path
            Model->>Model: QPixmap(cache_path) → _pixmap_cache[row]
            Model->>Delegate: dataChanged(row) 通知重绘
        else 缓存未命中
            Model->>Model: _pending_rows.add(row)
            Model->>Loader: submit([(file_hash, path)], [row])
        end
    end

    Note over Model,Delegate: ── 异步加载完成 ──
    Loader->>Loader: run() — 后台生成缩略图
    Loader->>Model: thumbnail_ready(row, cache_path)
    Model->>Model: _pending_rows.discard(row)
    Model->>Model: row 仍在缓冲范围内?
    alt 是
        Model->>Model: QPixmap(cache_path) → _pixmap_cache[row]
        Model->>Delegate: dataChanged(row) → paint() 绘制缩略图
    else 否（用户已滚走）
        Model-->>Loader: 丢弃，不加載
    end

    Note over User,Delegate: ── 用户滚动 ──
    User->>ListView: 滚动鼠标滚轮
    ListView->>Grid: scrollBar.valueChanged
    Grid->>Model: update_visible_range(new_first, new_last)

    Note over Model: 卸载范围外缩略图
    loop 对超出缓冲范围的 row
        Model->>Model: del _pixmap_cache[row] (QPixmap 被 GC)
        Model->>Delegate: dataChanged(row) → paint() 绘制占位图
    end

    Note over Model: 加载新进入范围的缩略图
    loop 对新进入缓冲范围的 row
        Model->>Loader: submit([(file_hash, path)], [row])
    end
```

### 4.2 GUI 点击选中 + 右键菜单

```mermaid
sequenceDiagram
    participant User as 用户
    participant ListView as QListView
    participant Delegate as ThumbnailDelegate
    participant Grid as ThumbnailGrid
    participant Model as ImageModel
    participant MainWindow as MainWindow

    Note over User,MainWindow: ── 单击选中 ──
    User->>ListView: 左键点击单元格
    ListView->>Delegate: editorEvent(MouseButtonPress)
    Delegate->>Grid: _on_index_clicked(model_index)
    Grid->>Model: data(index, ImageRole) → ImageRecord
    Model-->>Grid: ImageRecord(id=42)

    Grid->>Grid: 处理 Ctrl/Shift 修饰键
    alt 普通点击
        Grid->>Model: set_selected({42})
    else Ctrl 多选
        Grid->>Grid: toggle 42 in _selected_ids
        Grid->>Model: set_selected(updated_ids)
    end

    Model->>Delegate: dataChanged → 重绘选中边框
    Grid->>MainWindow: image_selected.emit(42)
    MainWindow->>MainWindow: _on_image_selected(42) → 加载详情

    Note over User,MainWindow: ── 右键菜单 ──
    User->>ListView: 右键点击单元格
    ListView->>Grid: customContextMenuRequested(pos)
    Grid->>Grid: _on_context_menu(pos)
    Grid->>Model: 获取选中图片列表
    Model-->>Grid: selected_ids = {42, 43, 44}
    Grid->>Grid: 构建右键菜单 QMenu
    Grid->>MainWindow: batch_tag_requested.emit([42, 43, 44])
    MainWindow->>MainWindow: _on_batch_tag([42, 43, 44])

    Note over User,MainWindow: ── 双击预览 ──
    User->>ListView: 双击单元格
    ListView->>Grid: doubleClicked(index)
    Grid->>Model: data(index, ImageRole) → ImageRecord
    Model-->>Grid: ImageRecord(path="/photos/test.jpg")
    Grid->>MainWindow: image_double_clicked.emit("/photos/test.jpg")
    MainWindow->>MainWindow: _on_image_double_clicked(path) → 打开预览
```

### 4.3 WebUI 翻页预加载/清理

```mermaid
sequenceDiagram
    participant User as 用户
    participant App as app.js
    participant TRM as ThumbRangeManager
    participant Browser as 浏览器
    participant Server as Flask 后端

    Note over User,Server: ── 初始加载第 1 页 ──
    User->>App: 打开页面
    App->>Server: GET /api/v1/images?page=1&page_size=60
    Server-->>App: {images: [...60张], total: 10000, total_pages: 167}
    App->>TRM: setTotalPages(167)
    App->>TRM: registerPage(1, [id1...id60])
    TRM->>TRM: activeThumbIds = {id1...id60} ∪ {第-1,0,2,3页} (仅2,3页有效)
    App->>App: renderGrid(images) → 生成 60 个 .thumb-card
    App->>TRM: preloadAdjacent()
    TRM->>Browser: new Image().src = thumbUrl(id61)...thumbUrl(id180)
    Browser->>Server: GET /api/v1/images/61/thumbnail ... /180/thumbnail
    Server-->>Browser: 返回 JPEG (缓存到浏览器 HTTP 缓存)

    Note over User,Server: ── 用户翻到第 2 页 ──
    User->>App: 点击"下一页"
    App->>Server: GET /api/v1/images?page=2&page_size=60
    Server-->>App: {images: [...60张]}
    App->>TRM: onPageChanged(2)
    TRM->>TRM: currentPage = 2
    TRM->>TRM: activeThumbIds = 第0,1,3,4页范围内 ID (实际1,3,4页)
    TRM->>TRM: cleanup()
    loop 遍历 DOM 中 .thumb-img
        alt imageId 在 activeThumbIds 中
            Note over TRM: 保留 src
        else imageId 不在范围
            TRM->>Browser: img.src = PLACEHOLDER_GIF (释放解码内存)
        end
    end
    App->>App: renderGrid(images) → 生成第 2 页 60 个 .thumb-card
    Note over Browser: <img src> 命中 HTTP 缓存，无网络请求，延迟 < 50ms
    App->>TRM: preloadAdjacent()
    TRM->>Browser: new Image().src = thumbUrl(id181)...thumbUrl(id240) (预取第3,4页)

    Note over User,Server: ── 用户翻到第 5 页（第 1 页缩略图被清理）──
    User->>App: 连续翻页到第 5 页
    App->>TRM: onPageChanged(5)
    TRM->>TRM: activeThumbIds = 第3,4,6,7页 ID
    TRM->>TRM: cleanup()
    Note over TRM: 第 1,2 页的 <img> src 被设为 PLACEHOLDER_GIF
    Note over Browser: 第 1,2 页缩略图解码内存被释放
```

---

## 5. 待明确事项

| # | 事项 | 当前假设 | 影响范围 | 建议处理方式 |
|---|------|----------|----------|-------------|
| U1 | QListView 的 `IconMode` 在分组标题行（跨列全宽）下的渲染效果是否满足视觉要求？ | 假设 Delegate 绘制标题行时使用 `option.rect.width()` 全宽绘制 | GUI 分组显示 | 实现后需视觉验证；若不满足，可退回到 `ListMode` + 自定义 Delegate 手动计算列布局 |
| U2 | QListView 在 `IconMode` + `setUniformItemSizes(True)` 下，标题行的 `sizeHint` 返回不同尺寸是否会导致布局错乱？ | 假设 QListView 支持 `UniformItemSizes=False` 时混合尺寸行 | GUI 分组显示 | 若 `UniformItemSizes` 必须为 True，则标题行也返回与图片行相同的 sizeHint，Delegate 在 paint 中手动扩展绘制区域 |
| U3 | `QListView` 的 `scrollBar.valueChanged` 频率较高，是否需要 debounce/throttle？ | 假设 Model 的 `update_visible_range` 足够轻量（仅 set 操作 + dataChanged），不需要 throttle | GUI 性能 | 若实测发现卡顿，在 `_on_scroll_changed` 中加 16ms QTimer.singleShot debounce |
| U4 | WebUI 搜索结果（`doSearch`）不分页时，ThumbRangeManager 如何处理？ | P0 阶段搜索结果不接入 ThumbRangeManager，保持原有 `innerHTML` 渲染 | WebUI 搜索 | P2 阶段将搜索结果也分页化并接入 ThumbRangeManager |
| U5 | `ThumbnailAsyncLoader` 的 `submit()` 方法当前会覆盖上一批未完成的 items。重构后是否需要队列机制？ | 保持现有行为：新提交覆盖旧批次，旧批次通过 `_is_cancelled` 标志停止 | GUI 异步加载 | 保持现有行为，`batch_finished` 回调中会重新扫描可见区域补加载 |
| U6 | QListView 的选中状态是否使用 `QItemSelectionModel`？还是仍由 ImageModel 管理？ | 由 ImageModel 管理（`_selected_ids` + `SelectedRole`），不使用 `QItemSelectionModel`，以保持与现有信号逻辑一致 | GUI 选中逻辑 | 若后续需要更标准的选中行为，可迁移到 `QItemSelectionModel` |

---

# Part B: 任务分解

## 6. 依赖包列表

**无需新增任何 pip 依赖。**

所有使用的类均来自已有的 PyQt6（`QAbstractListModel`、`QStyledItemDelegate`、`QListView`、`QStyleOptionViewItem`）和标准库。

| 包 | 版本 | 用途 | 状态 |
|---|---|---|---|
| PyQt6 | 现有 | `QAbstractListModel`, `QStyledItemDelegate`, `QListView`, `QStyle` | 已安装 ✓ |
| qtawesome | 现有 | Delegate 中的加载旋转图标 | 已安装 ✓ |

WebUI 端使用原生 JavaScript，无新增 npm 依赖。

---

## 7. 任务列表

### T01: 配置基础 + ImageModel + AsyncLoader 适配

| 属性 | 值 |
|------|-----|
| **任务 ID** | T01 |
| **任务名称** | 配置基础 + ImageModel + AsyncLoader 适配 |
| **优先级** | P0 |
| **预计复杂度** | 高 |
| **依赖任务** | 无 |

**涉及文件**：
- `config.py`（修改：`GRID_BUFFER_ROWS` 2→20，新增 `WEB_THUMB_PRELOAD_PAGES`）
- `gui/image_model.py`（新建：`ImageModel` + `RowEntry` 完整实现）
- `workers/thumbnail_async_loader.py`（修改：回调语义 `cell_index`→`row_index`，参数名更新，文档注释更新）

**任务描述**：

1. **`config.py`**：
   - 将 `GRID_BUFFER_ROWS` 从 `2` 改为 `20`
   - 在缩略图网格配置区域新增 `WEB_THUMB_PRELOAD_PAGES: int = 2`

2. **`gui/image_model.py`**（新建）：
   - 实现 `RowEntry` dataclass（`row_type`, `record_idx`, `header_text`）
   - 实现 `ImageModel(QAbstractListModel)`：
     - `_records`, `_row_entries`, `_pixmap_cache`, `_pending_rows`, `_selected_ids`, `_columns`
     - `rowCount()`, `data()`, `flags()`
     - `set_records()` — 扁平模式，所有 RowEntry 为 image 类型
     - `set_grouped_records()` — 分组模式，每组前插入 header RowEntry
     - `row_to_record_idx()`, `record_idx_to_row()`, `get_record()`
     - `update_visible_range(first_row, last_row)` — 核心缓存管理逻辑
     - `set_pixmap()`, `clear_pixmap()` — 带 `dataChanged` 通知
     - `set_selected()`, `get_selected()`, `select_all()`, `clear_selection()`
     - `on_thumbnail_ready(row, cache_path)` — 异步回调，检查范围有效性
     - `set_thumbnail_generator()`, `set_async_loader()`
   - 定义自定义数据角色常量：`ImageRole`, `RowTypeRole`, `HeaderTextRole`, `SelectedRole`

3. **`workers/thumbnail_async_loader.py`**（修改）：
   - 信号 `thumbnail_ready(int, str)` 签名不变，但文档注释从 `(cell_index, cache_path)` 更新为 `(row_index, cache_path)`
   - `submit()` 方法参数名从 `cell_indices` 改为 `row_indices`
   - 内部 `_items` 注释从 `(cell_index, file_hash, file_path)` 改为 `(row_index, file_hash, file_path)`

---

### T02: GUI Delegate + ThumbnailGrid 重构

| 属性 | 值 |
|------|-----|
| **任务 ID** | T02 |
| **任务名称** | GUI Delegate + ThumbnailGrid 重构 |
| **优先级** | P0 |
| **预计复杂度** | 高 |
| **依赖任务** | T01 |

**涉及文件**：
- `gui/thumbnail_delegate.py`（新建：`ThumbnailDelegate` 完整实现）
- `gui/thumbnail_grid.py`（完全重写：删除 `ThumbnailCell`，重构为 `QListView + ImageModel + ThumbnailDelegate`）
- `gui/main_window.py`（修改：L124-132 注入逻辑适配，L337-366 信号连接确认不变）

**任务描述**：

1. **`gui/thumbnail_delegate.py`**（新建）：
   - 实现 `ThumbnailDelegate(QStyledItemDelegate)`：
     - `paint()` — 根据 `RowTypeRole` 分发到 `_paint_image()` 或 `_paint_header()`
     - `_paint_image()` — 绘制缩略图（DecorationRole 有值时）或加载占位（spinner/文字），绘制文件名，绘制选中边框
     - `_paint_header()` — 绘制粗体分组标题文本 + 浅色背景
     - `_paint_placeholder()` — 旋转 spinner 动画（使用 qtawesome）
     - `_paint_selection()` — 蓝色边框（`#4A90D9`，2px）
     - `sizeHint()` — 图片行返回 `(GRID_THUMBNAIL_SIZE+4, GRID_THUMBNAIL_SIZE+44)`；标题行返回 `(-1, 30)`
     - `editorEvent()` — 路由鼠标事件（左键点击/双击/右键）返回 True
     - 加载动画 QTimer（80ms 间隔，30° 步进）

2. **`gui/thumbnail_grid.py`**（完全重写）：
   - 删除 `ThumbnailCell` 类
   - `ThumbnailGrid` 内部从 `QScrollArea + QGridLayout` 改为 `QListView`
   - 持有 `_model: ImageModel`, `_delegate: ThumbnailDelegate`, `_list_view: QListView`
   - `_setup_ui()` — 配置 QListView：`setViewMode(IconMode)`, `setUniformItemSizes(True)`, `setResizeMode(Adjust)`, `setModel()`, `setItemDelegate()`，连接 `scrollBar.valueChanged` 和 `customContextMenuRequested`
   - `load_images()` / `load_grouped_images()` — 调用 Model 对应方法
   - `_on_scroll_changed()` — 从 QListView 获取可见行范围，调用 `model.update_visible_range()`
   - `_on_index_clicked()` — Ctrl/Shift 多选逻辑，发射 `image_selected` / `images_selected`
   - `_on_index_double_clicked()` — 发射 `image_double_clicked`
   - `_on_context_menu()` — 构建右键菜单（单项/批量），发射对应信号
   - `select_all()` — 调用 `model.select_all()`
   - `keyPressEvent()` — Ctrl+A 全选
   - `set_thumbnail_generator()` / `set_thumbnail_async_loader()` — 注入到 Model
   - `_recalculate_columns()` — 窗口 resize 时更新列数
   - **信号签名完全保持不变**（10+ 信号）

3. **`gui/main_window.py`**（修改）：
   - L124-132：`set_thumbnail_generator()` / `set_thumbnail_async_loader()` 调用不变（方法签名不变，内部改为注入到 Model）
   - L337-366：信号连接代码**无需修改**（信号名和参数类型不变）
   - 验证 `_on_classify_finished()` 中 `load_grouped_images()` 调用正常

---

### T03: WebUI 缩略图范围管理

| 属性 | 值 |
|------|-----|
| **任务 ID** | T03 |
| **任务名称** | WebUI 缩略图范围管理 |
| **优先级** | P0 |
| **预计复杂度** | 中 |
| **依赖任务** | T01（共享 `WEB_THUMB_PRELOAD_PAGES` 常量概念） |

**涉及文件**：
- `resources/web/js/thumb_range_manager.js`（新建：`ThumbRangeManager` 类）
- `resources/web/js/app.js`（修改：集成 ThumbRangeManager，`renderGrid()` / `loadPage()` / `prevPage()` / `nextPage()` 适配）
- `resources/web/index.html`（修改：引入 `thumb_range_manager.js`）

**任务描述**：

1. **`resources/web/js/thumb_range_manager.js`**（新建）：
   - 实现 `ThumbRangeManager` 类：
     - 属性：`currentPage`, `pageSize`, `preloadRange`, `totalPages`, `_pageImageIds`, `_activeThumbIds`, `PLACEHOLDER_GIF`
     - `init(pageSize, preloadRange)` — 初始化配置
     - `registerPage(page, imageIds)` — 存储页图片 ID，更新 activeThumbIds（当前页 ± preloadRange），调用 `cleanup()`
     - `setTotalPages(total)` / `setCurrentPage(page)`
     - `preloadAdjacent()` — 对上下 preloadRange 页创建 `new Image()` 预取
     - `cleanup()` — 遍历 DOM `.thumb-img`，范围外设 `src = PLACEHOLDER_GIF`
     - `restoreSrc(imgEl, imageId)` — 恢复单个 img 的 src
     - `onPageChanged(page)` — 翻页入口：setCurrentPage → registerPage → preloadAdjacent → cleanup

2. **`resources/web/js/app.js`**（修改）：
   - 在 `app` 对象中新增 `thumbRangeManager` 实例
   - `init()` 中初始化 ThumbRangeManager
   - `loadPage()` — 获取数据后调用 `thumbRangeManager.registerPage(page, imageIds)` 和 `thumbRangeManager.preloadAdjacent()`
   - `renderGrid()` — 渲染后检查每个 `<img>` 是否在 activeThumbIds 中，若在则 `restoreSrc()`，若不在则设为占位符
   - `prevPage()` / `nextPage()` — 调用 `thumbRangeManager.onPageChanged(page)` 后 `loadPage()`
   - `cardClick()` 中重新渲染时，使用 `restoreSrc()` 恢复 src 而非重新设置

3. **`resources/web/index.html`**（修改）：
   - 在 `<head>` 中 `app.js` 之前新增 `<script src="/static/js/thumb_range_manager.js"></script>`

---

### T04: 集成验证与回归测试

| 属性 | 值 |
|------|-----|
| **任务 ID** | T04 |
| **任务名称** | 集成验证与回归测试 |
| **优先级** | P0 |
| **预计复杂度** | 中 |
| **依赖任务** | T02, T03 |

**涉及文件**：
- `gui/thumbnail_grid.py`（回归修复）
- `gui/main_window.py`（回归修复）
- `resources/web/js/app.js`（回归修复）

**任务描述**：

1. **GUI 端回归测试**（全部功能验证）：
   - [ ] 扁平模式加载 10000+ 图片，内存峰值 < 500MB
   - [ ] 滚动浏览，缩略图动态加载/卸载正常（无白屏、无卡顿）
   - [ ] 单击选中 → 发射 `image_selected`，详情面板更新
   - [ ] Ctrl 多选 → 发射 `images_selected`
   - [ ] Shift 范围选 → 从锚点到当前
   - [ ] Ctrl+A 全选
   - [ ] 右键菜单 — 单项操作（编辑标签、生成展示图、打开文件夹、删除索引等）
   - [ ] 右键菜单 — 批量操作（批量标签、批量删除）
   - [ ] 双击预览 → 发射 `image_double_clicked`
   - [ ] 分组显示（按时间/大小/颜色/直方图分类）→ 分组标题正确显示
   - [ ] 列数自适应 — 窗口 resize 后列数更新
   - [ ] 加载动画 — 未加载缩略图时显示旋转 spinner

2. **WebUI 端回归测试**：
   - [ ] 翻页体验流畅，上下页缩略图已预加载（延迟 < 200ms）
   - [ ] 翻页后旧页缩略图 src 被清除（DOM 检查 src = placeholder GIF）
   - [ ] 重新翻回已访问页，缩略图从浏览器缓存恢复（无网络请求）
   - [ ] 搜索功能正常（P0 不分页，保持原有行为）
   - [ ] 选中/多选/批量操作正常
   - [ ] 详情面板、标签编辑、展示图等功能正常

3. **内存占用验证**：
   - GUI：使用任务管理器/Process Explorer 监控 Python 进程内存，10000 张图片滚动浏览后内存稳定在 < 500MB
   - WebUI：使用 Chrome DevTools Memory 面板，连续翻页 50+ 次后浏览器内存稳定

4. **修复回归问题** — 在上述文件中修复发现的问题

---

## 8. 共享知识

### 8.1 常量定义位置

| 常量 | 位置 | 值 | 说明 |
|------|------|-----|------|
| `GRID_BUFFER_ROWS` | `config.py` L110 | `20` | GUI 缓冲行数（从 2 改为 20） |
| `GRID_THUMBNAIL_SIZE` | `config.py` L108 | `180` | 缩略图显示尺寸（不变） |
| `GRID_SPACING` | `config.py` L109 | `8` | 网格间距（不变） |
| `THUMBNAIL_SIZE` | `config.py` L38 | `(200, 200)` | 缩略图生成尺寸（不变） |
| `WEB_THUMB_PRELOAD_PAGES` | `config.py`（新增） | `2` | WebUI 上下预加载页数 |
| `ImageModel.ImageRole` | `gui/image_model.py` | `UserRole + 1` | 自定义数据角色：返回 ImageRecord |
| `ImageModel.RowTypeRole` | `gui/image_model.py` | `UserRole + 2` | 自定义数据角色：返回 "image"/"header" |
| `ImageModel.HeaderTextRole` | `gui/image_model.py` | `UserRole + 3` | 自定义数据角色：返回标题文本 |
| `ImageModel.SelectedRole` | `gui/image_model.py` | `UserRole + 4` | 自定义数据角色：返回选中状态 |
| `ThumbRangeManager.PLACEHOLDER_GIF` | `resources/web/js/thumb_range_manager.js` | `data:image/gif;base64,...` | 1×1 透明 GIF data URI |
| `SELECTED_BORDER_COLOR` | `gui/thumbnail_delegate.py` | `#4A90D9` | 选中边框颜色（与原实现一致） |

### 8.2 信号命名约定

**GUI 端 ThumbnailGrid 信号**（保持不变）：

| 信号名 | 参数类型 | 说明 |
|--------|----------|------|
| `image_selected` | `int` | 单张图片选中（图片 ID） |
| `images_selected` | `list` | 多张图片选中（图片 ID 列表） |
| `image_double_clicked` | `str` | 图片双击（文件路径） |
| `showcase_context_requested` | `int` | 生成展示图（图片 ID） |
| `tag_context_requested` | `int` | 编辑标签（图片 ID） |
| `delete_index_requested` | `int` | 删除索引（图片 ID） |
| `batch_tag_requested` | `list` | 批量标签（图片 ID 列表） |
| `batch_delete_requested` | `list` | 批量删除（图片 ID 列表） |
| `open_folder_requested` | `str` | 打开文件夹（文件路径） |
| `open_with_requested` | `str` | 其他程序打开（文件路径） |
| `view_histogram_requested` | `int` | 查看直方图（图片 ID） |
| `view_color_requested` | `int` | 查看颜色分类（图片 ID） |

**ThumbnailAsyncLoader 信号**（签名不变，语义变更）：

| 信号名 | 参数 | 旧语义 | 新语义 |
|--------|------|--------|--------|
| `thumbnail_ready` | `(int, str)` | `(cell_index, cache_path)` | `(row_index, cache_path)` |
| `batch_finished` | `()` | 批量完成 | 批量完成（不变） |

### 8.3 缓存键约定

| 缓存类型 | 键 | 值 | 生命周期 | 位置 |
|----------|-----|-----|----------|------|
| GUI QPixmap 内存缓存 | Model 行号 (`int`) | `QPixmap` | 动态（可见+缓冲范围） | `ImageModel._pixmap_cache` |
| GUI 异步加载待处理集 | Model 行号 (`int`) | — (Set) | 请求提交后到回调返回 | `ImageModel._pending_rows` |
| GUI 选中状态集 | 图片 ID (`int`) | — (Set) | 用户操作时更新 | `ImageModel._selected_ids` |
| 磁盘缩略图缓存 | `file_hash` (`str`) | JPEG 文件路径 | 持久化（LRU 清理） | `ThumbnailCache` |
| WebUI 活跃缩略图集 | 图片 ID (`number`) | — (Set) | 当前页±preloadRange | `ThumbRangeManager._activeThumbIds` |
| WebUI 页图片 ID 映射 | 页码 (`number`) | `number[]` | 会话期间 | `ThumbRangeManager._pageImageIds` |

### 8.4 跨文件约定

1. **ImageModel 是唯一的数据源**：ThumbnailGrid 不再直接持有 `_image_records` 或 `_cells`，所有数据通过 Model 访问
2. **Delegate 不持有状态**：ThumbnailDelegate 的 `paint()` 是无状态的，所有数据从 `index.data(role)` 获取
3. **AsyncLoader 回调目标变更**：从 `ThumbnailGrid._on_thumbnail_ready` 改为 `ImageModel.on_thumbnail_ready`（ThumbnailGrid 仍保留转发方法以保持注入接口）
4. **行号 vs 图片索引**：Model 行号是 `RowEntry` 在 `_row_entries` 中的位置（含标题行）；图片索引是 `ImageRecord` 在 `_records` 中的位置（不含标题行）。两者通过 `row_to_record_idx()` / `record_idx_to_row()` 转换
5. **WebUI 缩略图 URL 不变**：`/api/v1/images/{id}/thumbnail`，ThumbRangeManager 仅控制 `<img>` 的 `src` 属性
6. **所有日志使用 `get_logger(__name__)`**：GUI 端通过 `utils.logger` 获取 logger

---

## 9. 任务依赖图

```mermaid
graph TD
    T01[T01: 配置基础 + ImageModel + AsyncLoader 适配]
    T02[T02: GUI Delegate + ThumbnailGrid 重构]
    T03[T03: WebUI 缩略图范围管理]
    T04[T04: 集成验证与回归测试]

    T01 --> T02
    T01 -.->|共享常量概念| T03
    T02 --> T04
    T03 --> T04

    style T01 fill:#4A90D9,color:#fff
    style T02 fill:#4A90D9,color:#fff
    style T03 fill:#7CB342,color:#fff
    style T04 fill:#FF9800,color:#fff
```

**依赖说明**：
- **T01 → T02**（硬依赖）：T02 的 ThumbnailGrid 和 Delegate 依赖 T01 的 ImageModel
- **T01 ⇢ T03**（弱依赖）：T03 仅概念上共享 `WEB_THUMB_PRELOAD_PAGES` 常量，WebUI 端实际在 JS 中硬编码 `preloadRange = 2`，可并行开发
- **T02 → T04**（硬依赖）：T04 的 GUI 回归测试依赖 T02 完成
- **T03 → T04**（硬依赖）：T04 的 WebUI 回归测试依赖 T03 完成
- **T02 与 T03 可并行**：GUI 和 WebUI 是独立模块，可同时开发
