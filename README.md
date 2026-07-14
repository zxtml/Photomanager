# PhotoManager v3.1

跨平台智能图片管理软件 — 五层多模型自动打标 + GPS 地图 + 重复检测 + Web 管理

---

## 功能特性

### 智能打标
- **五层自动打标** — YOLOv8 + CLIP + MediaPipe + SEP + 规则引擎，多模型融合决策
- **置信度分级** — 高置信度自动打标，低置信度进入候选表待人工确认
- **模型依赖检测** — 首次启动自动检测并提示安装所需模型
- **崩溃防护** — faulthandler 诊断 + HOG 检测禁用 + 模型延迟初始化（后台线程内加载）

### 地图与地理
- **GPS 地理分类** — EXIF GPS 解析 + 离线逆地理编码（reverse_geocoder，无需在线 API）
- **三级树分类** — 国家/地区 → 省份 → 城市层级树，每级显示照片数量
- **交互式地图** — Leaflet + 高德地图瓦片，点击标记跳转到对应照片分类
- **离线瓦片缓存** — 内置 zoom 3-9 离线瓦片（支持全球下载），无网络也能浏览地图

### 缩略图内存优化
- **QAbstractItemModel 虚拟化** — QListView + ImageModel + Delegate 架构，万级图片不卡顿
- **动态加载/卸载** — 仅缓存可见区域 + 上下 20 行的 QPixmap，滚动时自动回收
- **WebUI 范围管理** — 缩略图只保留当前页 + 上下 2 页，离开范围自动清理

### 分类管理
- **颜色分类** — 基于 HSV 平均饱和度（mean_saturation）精确区分黑白/彩色
- **直方图分类** — 七调分类（暗长/暗短/中长/中短/亮长/亮短/U调）
- **时间分类** — 年/月/日三级懒加载树 + 横向时间轴滑轨 + 三组件联动
- **地理分类** — 国家 → 省份 → 城市三级树，选中深色高亮
- **虚拟文件夹** — 不移动文件的逻辑分类
- **未标注分类** — 快速找到没有标签的照片

### 重复检测与文件管理
- **重复照片检测** — 磁盘扫描 + blake2b 哈希分组，文件大小预筛选加速
- **未链接图片处理** — 检测路径失效的图片，支持删除索引或重新扫描连接
- **批量删除** — 事务级联清理（图片标签 + 文件夹关联 + 地理位置 + 候选标签）

### 体验与部署
- **缩略图缓存** — BLAKE2b 哈希 + 按需生成
- **键盘快捷键** — Ctrl+A 一键全选当前分类下所有照片
- **主题系统** — 8 套主题（灰/粉/蓝/黄/黛/乳/原/白），含 WorkBuddy 配色"白"主题
- **Web 管理** — Flask REST API + 前端单页应用（NAS 友好）

---

## 快速开始

### 安装依赖

```bash
# 1. 先装 CPU 版 torch（避免 CUDA DLL 冲突）
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu

# 2. 装其他依赖（国内镜像加速）
pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/
```

> **提示**：CLIP 需单独安装：`pip install git+https://github.com/openai/CLIP.git`

### 运行

```bash
# GUI 版
python main.py

# Web 版
python web_main.py --host 0.0.0.0 --port 8000
```

---

## 自动打标

### 五层架构

| 层 | 功能 | 模型 | 回退 |
|----|------|------|------|
| L1 快速候选 | EXIF + 像素统计 | — | 无需 |
| L2 目标检测 | 鸟/猫/狗/人 | YOLOv8 | Haar 级联 |
| L3 CLIP 分类 | 零样本相似度 | OpenAI CLIP | 跳过 |
| L4 专用后处理 | 人脸/星点/纹理/天空 | MediaPipe / SEP / GLCM | OpenCV |
| L5 决策融合 | 动态权重归一化 | — | — |

> **v3.1 变更**：HOG 人体检测已禁用（OpenCV HOG `detectMultiScale` 在某些图片上触发堆损坏导致闪退）。YOLOv8 已覆盖 person 检测，HOG 仅作为回退方案，禁用后影响极小。

**L5 融合权重**（默认，按可用模型动态重新归一化）：

```
最终置信度 = 0.30 × 检测 + 0.25 × CLIP + 0.20 × 规则 + 0.25 × 专用后处理
```

### 置信度规则

- **≥ 70%** → 自动打标
- **40% ~ 70%** → 疑似（存入候选表，不自动打标）
- **< 40%** → 不打标

### 支持的标签

`鸟` `猫` `狗` `人像` `风景` `静物` `星星` `黑白` `彩色`

> 前七个为模型自动识别标签，`黑白` / `彩色` 由颜色分类逻辑判定。

---

## GPS 地理与地图

### 批量解析优化

- 使用 **reverse_geocoder** 离线逆地理编码，批量传入坐标列表一次查询（替代逐条查询）
- 已解析过的图片自动跳过，避免重复计算
- 实测 **1159 张图片仅需数秒**（旧方案约 30s/张）
- 数据库启用 **WAL 模式 + busy_timeout=10000ms**，解决并发写锁问题

### 离线瓦片

- 瓦片源：**高德地图瓦片**（`webrd0{1-4}.is.autonavi.com`）替代被墙的 OpenStreetMap
- 内置 **zoom 3-9 离线瓦片**，存放于 `resources/web/vendor/map-tiles/`
- 低缩放级别（3-9）优先加载本地离线瓦片，高缩放级别（10+）回退在线高德瓦片
- 支持全球下载：`python download_tiles_global.py`（zoom 3-8，约 500MB）

### 地理分类三级树

- **国家/地区 → 省份 → 城市** 层级树结构
- 每级节点显示该层级下照片总数
- 选中时深蓝色背景高亮（#1976D2）
- 点击任意层级可筛选（国家级/省级/市级）

### 地图交互

- **技术栈**：Vanilla JS + Leaflet 1.9.4（本地化，非 CDN）
- **GUI**：通过 QWebEngineView 加载本地 HTML 文件
- **WebUI**：通过 `/api/v1/geo/map` 端点获取地图 HTML 页面（引用本地 Leaflet 静态文件，无 CDN 依赖）
- 点击地图标记，通过 **titleChanged 信号 + base64 编码** 传递中文地名数据，跳转到对应照片分类
- 标记按照片数量分级着色（1-100 / 101-500 / 501-3000 / >3000）

---

## 缩略图内存优化

### GUI 端（QAbstractItemModel 虚拟化）

- **ImageModel(QAbstractListModel)** 持有所有 `ImageRecord` 元数据，不持有所有 QPixmap
- **动态缓存** — `_pixmap_cache` 仅保存可见区域 + 上下 20 行的 QPixmap
- **自动卸载** — 滚动离开缓冲范围的 QPixmap 被 GC 回收，内存只增不减 → 动态回收
- **ThumbnailDelegate** — QStyledItemDelegate 负责绘制缩略图/文件名/选中边框/分组标题/加载占位

### WebUI 端（ThumbRangeManager）

- 缩略图只保留当前页 + 上下 2 页范围
- 离开范围的 `<img>` src 被清除（设为 1×1 透明 GIF），释放浏览器解码内存
- 翻页时预加载上下 2 页缩略图到浏览器 HTTP 缓存，翻页延迟 < 200ms

---

## 颜色与直方图分类

### mean_saturation 黑白判定

`mean_saturation` 字段（全图平均饱和度，HSV 色彩空间 S 通道均值，范围 0-100）：

| mean_saturation | 判定 | 说明 |
|-----------------|------|------|
| `< 5.0` | 黑白 | 真正的黑白照片，饱和度接近 0 |
| `5.0 ~ 15.0` | 彩色 | 低饱和度但有轻微色调 |
| `≥ 15.0` 或无值 | 回退主色调 | 按 dominant_color 的 HSV 饱和度分类 |

> **改进原因**：旧方案用单一主色调（dominant_color）饱和度判断，主色调容易误判（如彩色照片的主色调恰好是灰色）。改用全图平均饱和度更稳定可靠。

数据库 `images` 表新增 `mean_saturation REAL` 列（旧库自动迁移）。

### 颜色 6 组分类

黄紫 / 黄绿 / 蓝绿 / 蓝紫 / 彩色 / 黑白（基于 HSV 色相分段）

### 直方图 7 调分类

暗长调 / 暗短调 / 中长调 / 中短调 / 亮长调 / 亮短调 / U调（基于灰度均值与标准差）

---

## 时间轴与联动

### 三组件联动

| 组件 | 说明 |
|------|------|
| **横向滑轨** | QSlider 滑轨，刻度显示年月，拖动选择时间段 |
| **纵向时间轴面板** | 柱状图，点击柱状选择时间 |
| **侧边栏时间分类树** | 年/月/日三级懒加载 |

任一组件选中时间后，其他两个自动同步高亮/定位。选中项深蓝色高亮，联动项橙色高亮。

---

## 重复照片检测

- **磁盘扫描** — 递归扫描指定目录，按文件大小预分组（仅对同大小文件计算哈希）
- **blake2b 哈希分组** — 相同哈希的文件归为一组
- **GUI 对话框** — 每组重复照片一排横向展示缩略图，支持删除索引/删除文件
- **WebUI** — `GET /api/v1/images/duplicates` 端点 + 前端分组展示

---

## 快捷键

| 快捷键 | 功能 |
|--------|------|
| `Ctrl + A` | 全选当前分类下的所有照片 |

缩略图网格支持键盘快捷键操作，聚焦网格后按 Ctrl+A 即可全选当前视图内所有图片。

---

## 主题系统

8 套内置主题：

| 主题 | 风格 |
|------|------|
| 灰 | 默认灰色系 |
| 粉 | 温暖粉色系 |
| 蓝 | 清爽蓝色系 |
| 黄 | 明亮黄色系 |
| 黛 | 深色灰色系 |
| 乳 | 柔和乳色系 |
| 原 | 复古棕色系 |
| **白** | WorkBuddy 配色（纯白 + 绿色强调） |

---

## 构建打包

### Windows

```bash
# GUI
python -m PyInstaller PhotoManager.spec --noconfirm --distpath dist_v31 --workpath build_v31

# Web
PHOTOMANAGER_BUILD_MODE=web python -m PyInstaller PhotoManager.spec --noconfirm --distpath dist_web_v31 --workpath build_web_v31
```

### Linux

```bash
./build_linux_gui.sh
```

### macOS

```bash
./build_macos_gui.sh
```

### NAS（Web 版）

```bash
./build_nas.sh
```

> 所有构建脚本已固定使用国内镜像 `https://mirrors.aliyun.com/pypi/simple/` 加速依赖安装。

---

## 技术栈

| 类别 | 技术 |
|------|------|
| **GUI** | PyQt6 + PyQt6-WebEngine + qtawesome |
| **Web** | Flask + waitress |
| **图像处理** | OpenCV + Pillow + rawpy + ExifRead + pillow-heif + colorthief |
| **AI 模型** | PyTorch + YOLOv8 (ultralytics) + OpenAI CLIP + MediaPipe + SEP |
| **地理编码** | reverse_geocoder（离线逆地理编码，无需在线 API） |
| **地图** | Leaflet 1.9.4（本地化）+ 高德地图瓦片 + 离线瓦片缓存 |
| **数据库** | SQLite（WAL 模式） |
| **打包** | PyInstaller |

---

## 数据库表结构

| 表名 | 说明 |
|------|------|
| `images` | 图片记录（路径、EXIF、主色调、直方图、mean_saturation 等） |
| `tags` | 标签（预设 + 用户自定义） |
| `image_tags` | 图片-标签关联 |
| `virtual_folders` | 虚拟文件夹 |
| `folder_images` | 文件夹-图片关联 |
| `scan_history` | 扫描历史记录 |
| `geo_locations` | 地理位置（国家/省/市/经纬度） |
| `auto_tag_candidates` | 自动打标候选（置信度 40%-70% 的疑似标签） |

---

## 开源库致谢

本项目基于以下优秀的开源项目构建：

PyQt6 · PyQt6-WebEngine · qtawesome · OpenCV · Pillow · rawpy · ExifRead · pillow-heif · colorthief · PyTorch · YOLOv8 (ultralytics) · OpenAI CLIP · MediaPipe · SEP · Flask · waitress · reverse_geocoder · Leaflet · 高德地图 · watchdog · PyInstaller

---

## 作者

ZXTML

## AI 协作

本项目使用 [WorkBuddy](https://workbuddy.com)（AI 软件开发团队）协助开发，包括代码编写、Bug 修复、文档生成与质量验证。
