# PRD: 缩略图内存优化 — 虚拟化与动态加载/卸载

| 项目信息 | |
|---|---|
| **项目名称** | `photomanager_thumbnail_memory_optimization` |
| **语言** | 简体中文 |
| **技术栈 (GUI)** | PyQt6 |
| **技术栈 (WebUI)** | 原生 JS + Flask |
| **版本** | v2.9.0 |
| **PRD 类型** | 简单 PRD |
| **创建日期** | 2026-07-13 |

---

## 1. 原始需求复述

> **GUI 端**：重新构建 QAbstractItemModel，创建 `ImageModel` 负责管理所有图片的元数据（路径等非图形数据信息），但不直接持有所有缩略图 (QPixmap)。只保存当前可见区域以及上下 20 行范围内的缩略图数据，以免内存爆炸。
>
> **WebUI 端**：与 GUI 类似，内存加载所有图片的元数据（路径等非图形内容），不直接将所有缩略图放入内存，只保存当前页面以及上下 2 页范围内的缩略图数据。

---

## 2. 产品目标

| # | 目标 | 衡量标准 |
|---|---|---|
| G1 | 解决大图库（万级图片，≥10,000 张）下 GUI 内存爆炸问题 | 10,000 张图片时 GUI 常驻内存峰值 < 500 MB（当前预估 > 2 GB） |
| G2 | GUI 重构为 `QAbstractListModel` + `QListView` + `QStyledItemDelegate` 架构，实现真正的控件级虚拟化 | 万级图片时仅创建可见区域 QWidget，QWidget 数量恒定（~列数 × (可见行数+缓冲行数)） |
| G3 | WebUI 实现缩略图预加载与清理机制，翻页体验流畅 | 翻页时上下页缩略图已预加载，用户感知延迟 < 200ms；离开范围 3 页以上的缩略图从 DOM/内存释放 |

---

## 3. 用户故事

| # | 角色 | 故事 |
|---|---|---|
| US1 | 用户 | 作为用户，当我浏览万级图片库时，GUI 不应因内存不足而卡顿或崩溃 |
| US2 | 用户 | 作为用户，当我在 WebUI 翻页时，上下页的缩略图应已预加载好，翻页体验流畅 |
| US3 | 用户 | 作为用户，当我滚动远离某些图片后，它们的缩略图应从内存中释放，不影响后续浏览 |
| US4 | 用户 | 作为用户，重构后的 GUI 应保留所有现有功能（选中、Ctrl+A、右键菜单、双击预览、分组显示），我不应感知到功能退化 |

---

## 4. 当前架构现状分析

### 4.1 GUI 端（现状）

**核心文件**：`gui/thumbnail_grid.py`（726 行）、`gui/main_window.py`（~1640 行）

**当前架构**：`QScrollArea` + `QGridLayout` + `ThumbnailCell(QWidget)`

| 问题编号 | 问题描述 | 代码位置 | 影响 |
|---|---|---|---|
| GUI-P1 | **所有 ThumbnailCell 控件一次性全部创建**。`_rebuild_grid()` 遍历全部 `_image_records`，为每张图片创建 `ThumbnailCell(QWidget)` | `thumbnail_grid.py` L396-413 | 万级图片时 QWidget 本身占大量内存（每个 cell 含 QVBoxLayout + 2×QLabel + QTimer），约 200KB/cell × 10,000 = ~2GB |
| GUI-P2 | **缓冲行数不足**。`GRID_BUFFER_ROWS = 2`（config.py L110），用户要求 20 行 | `config.py` L110 | 快速滚动时缩略图来不及加载，出现白屏闪烁 |
| GUI-P3 | **无缩略图卸载机制**。`_thumbnail_loaded` 标记一旦为 True 永不回退，已加载的 QPixmap 永久留在 QLabel 中 | `thumbnail_grid.py` L64, L134 | 滚动浏览全部图片后，所有 QPixmap 都留在内存中，内存只增不减 |
| GUI-P4 | **无 QAbstractItemModel**。数据与视图耦合在 ThumbnailGrid 中，无法利用 Qt 原生虚拟化能力 | 整个 `thumbnail_grid.py` | 架构层面无法实现真正的虚拟化 |

**现有功能清单（必须保留）**：

| 功能 | 实现位置 | 说明 |
|---|---|---|
| 单击选中 | `_on_cell_clicked()` | 发射 `image_selected(int)` / `images_selected(list)` |
| Ctrl 多选 | `_on_cell_clicked()` | toggle 选中状态 |
| Shift 范围选 | `_on_cell_clicked()` | 从锚点到当前 |
| Ctrl+A 全选 | `keyPressEvent()` | `select_all()` |
| 右键菜单 | `_on_cell_context_menu()` | 单项操作 + 批量操作 |
| 双击预览 | `mouseDoubleClickEvent()` | 发射 `image_double_clicked(str)` |
| 分组显示 | `load_grouped_images()` | 分组标题 + 缩略图区域 |
| 选中状态高亮 | `set_selected()` | 蓝色边框 |
| 加载动画 | `_start_loading_animation()` | 旋转 spinner |
| 异步缩略图加载 | `ThumbnailAsyncLoader` | 后台线程生成，信号回调 |
| 列数自适应 | `resizeEvent()` | 根据视口宽度计算列数 |

### 4.2 WebUI 端（现状）

**核心文件**：`resources/web/js/app.js`（340 行）、`web/api/images.py`（288 行）

**当前架构**：服务端 Python 切片分页 + 浏览器原生 `loading="lazy"`

| 问题编号 | 问题描述 | 代码位置 | 影响 |
|---|---|---|---|
| WEB-P1 | **无预加载**。翻页时所有缩略图重新下载 | `app.js` L164-168 `renderGrid()` | 翻页体验差，需等待 60 张缩略图逐一下载 |
| WEB-P2 | **无虚拟滚动**。当前页 60 张全部插入 DOM | `app.js` L164 `innerHTML` | 大量 DOM 节点（虽 60 张影响较小，但搜索结果不分页时可能更大） |
| WEB-P3 | **搜索结果不分页**。`doSearch()` 直接渲染全量结果 | `app.js` L244 | 搜索匹配大量图片时 DOM 爆炸 |
| WEB-P4 | **后端全量加载再切片**。`list_images()` 先 `get_all_images()` 全量取出，再 Python 列表切片 | `images.py` L67, L79-82 | 万级图片时每次请求都全量加载到内存，浪费 CPU 和内存 |
| WEB-P5 | **离开页面后无主动清理**。旧 DOM 被 `innerHTML` 替换清除，但浏览器 HTTP 缓存可能保留大量已下载缩略图 | `app.js` L164 | 长时间浏览大量页面后浏览器内存持续增长 |

---

## 5. 技术规范

### 5.1 需求池

#### P0 — 必须实现（Must Have）

| ID | 端 | 需求描述 | 验收标准 |
|---|---|---|---|
| P0-1 | GUI | 创建 `ImageModel(QAbstractListModel)`，管理所有图片元数据（`ImageRecord` 列表），提供 `data()` / `rowCount()` 接口 | Model 仅持有 `list[ImageRecord]`（元数据），不持有任何 QPixmap；`rowCount()` 返回总图片数 |
| P0-2 | GUI | 缩略图 QPixmap 只缓存可见区域 + 上下 20 行范围 | 缓冲行数从 `GRID_BUFFER_ROWS=2` 改为 `20`；内存中同时存在的 QPixmap 数量 ≤ 列数 × (可见行数 + 40) |
| P0-3 | GUI | 不可见范围（超出缓冲区）的缩略图自动从内存卸载 | 滚动离开缓冲区后，对应 QPixmap 被释放（`_thumbnail_loaded` 回退为 False，QLabel 清空）；内存占用随滚动方向动态变化 |
| P0-4 | GUI | 保留现有全部功能：选中、Ctrl+A、右键菜单、双击预览、分组显示 | 重构后所有现有交互行为不变；通过手动测试验证全部功能正常 |
| P0-5 | WebUI | 缩略图只保留当前页 + 上下 2 页范围 | 实现 JS 端缩略图范围管理器；离开 3 页以上范围的 `<img>` src 被清除或替换为占位符 |
| P0-6 | WebUI | 离开范围的缩略图从 DOM/内存中清理 | 离开范围后 `<img>` 的 `src` 被移除（设为占位 data URI），允许浏览器回收内存；重新进入范围时恢复 src |

#### P1 — 应该实现（Should Have）

| ID | 端 | 需求描述 | 验收标准 |
|---|---|---|---|
| P1-1 | GUI | 使用 `QListView` + `QStyledItemDelegate` 替代 `QGridLayout` + `ThumbnailCell` | 不再为每张图片创建独立 QWidget；Delegate 负责绘制缩略图和文件名 |
| P1-2 | GUI | 滚动时平滑加载，不闪烁 | 滚动过程中缩略图加载无明显白屏；加载中显示占位图而非空白 |
| P1-3 | GUI | Model 支持动态更新（增删图片后自动刷新视图） | 调用 `beginInsertRows`/`endInsertRows` 等标准 Model API；扫描/删除后网格自动更新 |
| P1-4 | WebUI | 翻页时预加载上下 2 页缩略图 | 翻页前已预加载相邻页缩略图；用户感知翻页延迟 < 200ms |

#### P2 — 可以实现（Nice to Have）

| ID | 端 | 需求描述 | 验收标准 |
|---|---|---|---|
| P2-1 | WebUI | 搜索结果也支持分页 | `doSearch()` 使用与 `loadPage()` 相同的分页逻辑 |
| P2-2 | WebUI | 后端分页下推到 SQL `LIMIT/OFFSET` | `db_manager` 新增 `get_images_paginated(page, page_size, sort, filters)` 方法；避免全量加载 |
| P2-3 | GUI | 缩略图缓存 LRU 内存管理 | 内存中 QPixmap 缓存设上限（如 200 张），超限时按 LRU 淘汰 |

### 5.2 UI 设计草案

#### GUI 端重构架构

```
MainWindow
  └─ ThumbnailGrid (QWidget)
       ├─ ImageModel (QAbstractListModel)     ← 新增：管理所有 ImageRecord 元数据
       │    ├─ _records: list[ImageRecord]     ← 仅元数据，无 QPixmap
       │    ├─ _pixmap_cache: dict[int, QPixmap]  ← 动态缓存，仅可见+缓冲范围
       │    └─ data(role) → 返回元数据/QPixmap/选中状态
       ├─ ThumbnailDelegate (QStyledItemDelegate)  ← 新增：负责绘制
       │    ├─ paint() → 绘制缩略图 + 文件名 + 选中边框 + 加载占位
       │    └─ sizeHint() → 返回 cell 尺寸
       ├─ QListView (替代 QScrollArea + QGridLayout)
       │    ├─ setViewMode(IconMode)
       │    ├─ setUniformItemSizes(True)
       │    └─ setModel(image_model)
       └─ ThumbnailAsyncLoader (保留) ← 异步生成缩略图
            └─ thumbnail_ready → model.update_pixmap(index, pixmap)
```

**滚动事件流**：
1. QListView 滚动 → `scrollBar.valueChanged`
2. 计算当前可见行范围 + 上下 20 行缓冲
3. 对范围内的 index：若 pixmap_cache 未命中 → 提交异步加载
4. 对范围外的 index：从 pixmap_cache 中移除 → 释放 QPixmap → `dataChanged` 通知重绘

#### WebUI 端架构

```
app.js
  ├─ ThumbRangeManager (新增)           ← 缩略图范围管理器
  │    ├─ currentPage / pageSize
  │    ├─ preloadRange = 2              ← 上下预加载页数
  │    ├─ activeThumbIds: Set           ← 当前活跃的缩略图 ID
  │    ├─ preloadNext() / preloadPrev() ← 预加载相邻页
  │    └─ cleanup()                     ← 清理超出范围的 <img> src
  ├─ renderGrid(images)                 ← 修改：渲染时注册到 RangeManager
  ├─ loadPage()                         ← 修改：渲染后触发预加载
  └─ search()                           ← P2: 分页化
```

### 5.3 约束条件

| # | 约束 | 说明 |
|---|---|---|
| C1 | 不能破坏现有功能 | 分类、标签、地图、搜索、分组显示、右键菜单、双击预览等全部功能必须保留 |
| C2 | GUI 技术栈不变 | 继续使用 PyQt6，不引入新框架 |
| C3 | WebUI 技术栈不变 | 继续使用原生 JS + Flask，不引入 Vue/React 等框架 |
| C4 | 同时适配 GUI 和 WebUI | 两端独立实现但设计理念一致：元数据全量 + 缩略图动态加载/卸载 |
| C5 | 异步缩略图加载器保留 | `ThumbnailAsyncLoader` 架构不变，仅调整回调目标（从 cell 改为 model） |
| C6 | 缩略图磁盘缓存机制不变 | `ThumbnailCache` 基于文件哈希的磁盘缓存不变，内存优化仅针对运行时 QPixmap/`<img>` |

---

## 6. 待确认问题

| # | 问题 | 影响范围 | 建议 |
|---|---|---|---|
| Q1 | GUI 端 `QListView` 的 `IconMode` 是否能完全替代当前 `QGridLayout` 的分组标题显示功能？`load_grouped_images()` 中的分组标题行如何在 `QListView` 中呈现？ | GUI 分组显示 | 方案 A：使用自定义 Delegate 绘制分组标题行（Model 中插入特殊行）；方案 B：保留 QScrollArea 架构但仅虚拟化缩略图区域。需与用户确认偏好。 |
| Q2 | GUI 端缓冲行数从 2 行改为 20 行后，按每行 4 列、每张缩略图 ~150KB（180×180 QPixmap）计算，20 行缓冲约占用 4×20×150KB ≈ 12MB，加上可见区域约 4×8×150KB ≈ 5MB，总计约 17MB。是否可接受？或是否需要将缓冲行数设为可配置？ | GUI 内存预算 | 建议将 `GRID_BUFFER_ROWS` 改为用户可配置项（设置对话框），默认 20 |
| Q3 | WebUI 端当前后端 `list_images()` 先全量加载再 Python 切片（P2-2）。P0 阶段是否需要同时修复后端分页？还是仅做前端层面的缩略图范围管理？ | WebUI 后端 | P0 仅做前端缩略图范围管理；后端 SQL 分页下推列为 P2。但需确认万级图片时后端全量加载的性能是否在可接受范围内。 |
| Q4 | GUI 端重构涉及 `ThumbnailGrid` 和 `MainWindow` 的大量信号路由变更（约 10 个信号）。是否需要提供向后兼容的信号接口，还是允许直接修改 `MainWindow` 中的连接代码？ | GUI 重构范围 | 建议直接修改 `MainWindow` 连接代码，因为 ThumbnailGrid 的信号签名可以保持不变（仍发射 image_id），只是内部实现从 cell 查找改为 model 索引查找。 |
| Q5 | WebUI 端缩略图清理策略：是清除 `<img>` 的 `src` 属性（设为占位 data URI），还是直接从 DOM 中移除整个 `.thumb-card` 元素？前者保留 DOM 结构但释放图片内存，后者更彻底但需要重新渲染。 | WebUI 清理策略 | 建议清除 `src` 属性（设为 1×1 透明 GIF data URI），保留 DOM 结构以便快速恢复。需确认浏览器是否会在 `src` 被移除后释放图片解码内存。 |
| Q6 | GUI 端 `ThumbnailAsyncLoader` 的回调当前使用 `cell_index`（单元格在 `_cells` 列表中的索引）。重构为 Model 后，索引语义变更为 Model 行号。在分组显示模式下，Model 行号与图片列表索引可能不一致（因分组标题行）。是否需要在 Model 中维护行号→ImageRecord 的映射？ | GUI Model 索引 | 建议在 Model 中维护 `_row_to_record` 映射，支持分组标题行作为特殊行类型。 |

---

## 7. 风险与缓解

| 风险 | 概率 | 影响 | 缓解措施 |
|---|---|---|---|
| QListView + QStyledItemDelegate 重构引入大量回归 Bug | 高 | 高 | 分阶段实施：先实现 Model + pixmap 动态加载/卸载（保留 QGridLayout），再迁移到 QListView；每阶段独立测试 |
| 分组显示在 QListView 中实现复杂 | 中 | 中 | 若 QListView 方案过于复杂，退回到保留 QScrollArea + 仅虚拟化缩略图缓存的方案（P1-1 降级为 P2） |
| 缩略图频繁加载/卸载导致滚动卡顿 | 中 | 中 | 使用 debounce/throttle 控制加载频率；保持磁盘缓存命中率（已生成的缩略图从磁盘加载很快） |
| WebUI 预加载增加带宽消耗 | 低 | 低 | 仅预加载上下 1-2 页（最多 120 张缩略图），利用浏览器 HTTP 缓存避免重复下载 |

---

## 8. 实施建议（非强制，供架构师参考）

### 8.1 GUI 端实施顺序

```
Phase 1 (P0): Model + 动态缓存
  ├─ 创建 ImageModel(QAbstractListModel)
  ├─ ThumbnailGrid 改为持有 ImageModel，不再持有 _cells 列表
  ├─ 实现 pixmap_cache 动态加载/卸载逻辑（缓冲 20 行）
  ├─ 保留 QGridLayout + ThumbnailCell 渲染（从 Model 取数据）
  └─ 适配 ThumbnailAsyncLoader 回调到 Model

Phase 2 (P1): QListView 迁移
  ├─ 创建 ThumbnailDelegate(QStyledItemDelegate)
  ├─ QListView 替代 QScrollArea + QGridLayout
  ├─ 选中、右键菜单等交互迁移到 QListView 事件
  └─ 分组显示适配
```

### 8.2 WebUI 端实施顺序

```
Phase 1 (P0): 缩略图范围管理
  ├─ 创建 ThumbRangeManager
  ├─ renderGrid() 渲染后注册活跃缩略图
  ├─ loadPage() 后触发预加载上下 2 页
  └─ cleanup() 清理超出范围的 <img> src

Phase 2 (P2): 分页优化
  ├─ search() 分页化
  └─ 后端 SQL LIMIT/OFFSET 下推
```

---

*本 PRD 基于 PhotoManager v2.8.0 代码库分析编写。关键文件：`gui/thumbnail_grid.py`、`gui/main_window.py`、`resources/web/js/app.js`、`web/api/images.py`、`config.py`、`database/models.py`、`workers/thumbnail_async_loader.py`、`utils/thumbnail_cache.py`。*
