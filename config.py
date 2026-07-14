"""PhotoManager 全局配置常量。

定义支持的图片格式、缩略图尺寸、数据库/缓存路径、预设标签、
直方图分类类型、大小分类区间、颜色分类桶、批量入库大小等常量。
"""

import os
from pathlib import Path

# ── 应用信息 ──────────────────────────────────────────────
APP_NAME: str = "PhotoManager"
APP_VERSION: str = "3.1.0"

# ── 用户数据目录 ──────────────────────────────────────────
APP_DATA_DIR: Path = Path.home() / ".photomanager"

def ensure_app_data_dir() -> Path:
    """确保应用数据目录存在（延迟创建，避免导入时副作用）。

    Returns:
        应用数据目录路径。
    """
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    return APP_DATA_DIR

# ── 数据库配置 ────────────────────────────────────────────
DB_NAME: str = "photomanager.db"
DB_PATH: Path = APP_DATA_DIR / DB_NAME

# ── 日志配置 ──────────────────────────────────────────────
LOG_FILE_NAME: str = "photomanager.log"
LOG_FILE_PATH: Path = APP_DATA_DIR / LOG_FILE_NAME
LOG_MAX_BYTES: int = 10 * 1024 * 1024  # 10 MB
LOG_BACKUP_COUNT: int = 5
LOG_LEVEL: str = os.environ.get("PHOTOMANAGER_LOG_LEVEL", "INFO")

# ── 缩略图配置 ────────────────────────────────────────────
THUMBNAIL_SIZE: tuple[int, int] = (200, 200)
THUMBNAIL_DIR_NAME: str = "thumbnails"
THUMBNAIL_DIR: Path = APP_DATA_DIR / THUMBNAIL_DIR_NAME
THUMBNAIL_QUALITY: int = 85
THUMBNAIL_JPEG_EXT: str = ".jpg"

# ── 支持的图片格式（普通格式，全小写） ──────────────────────
SUPPORTED_FORMATS: set[str] = {
    "jpg", "jpeg", "png", "bmp", "gif", "tiff", "tif", "webp",
}

# ── RAW 格式（全小写） ───────────────────────────────────
RAW_FORMATS: set[str] = {
    "cr2", "cr3", "nef", "arw", "dng", "raf", "orf", "rw2",
}

# ── HEIC 格式 ────────────────────────────────────────────
HEIC_FORMATS: set[str] = {"heic", "heif"}

# ── 所有受支持格式（普通 + RAW + HEIC） ───────────────────
ALL_SUPPORTED_FORMATS: set[str] = SUPPORTED_FORMATS | RAW_FORMATS | HEIC_FORMATS

# ── 预设标签 ─────────────────────────────────────────────
PRESET_TAGS: list[str] = ["风景", "人像", "情绪", "景物"]

# ── 直方图分类类型（7 调分类） ────────────────────────────
HISTOGRAM_TYPES: list[str] = [
    "中长调", "中短调", "暗长调", "暗短调", "亮长调", "亮短调", "U调",
]

# ── 直方图分类阈值 ────────────────────────────────────────
HISTOGRAM_MEAN_DARK: int = 60       # 均值低于此值判定为暗
HISTOGRAM_MEAN_BRIGHT: int = 200    # 均值高于此值判定为亮
HISTOGRAM_STD_LONG: int = 50        # 标准差高于此值判定为长调

# ── 大小分类区间（名称 → (最小字节, 最大字节)，None 表示无界） ──
SIZE_BUCKETS: list[tuple[str, int | None, int | None]] = [
    ("<1MB", 0, 1 * 1024 * 1024),
    ("1-5MB", 1 * 1024 * 1024, 5 * 1024 * 1024),
    ("5-10MB", 5 * 1024 * 1024, 10 * 1024 * 1024),
    ("10-50MB", 10 * 1024 * 1024, 50 * 1024 * 1024),
    (">50MB", 50 * 1024 * 1024, None),
]

# ── 颜色分类（6 组分类，基于 HSV 色相分段） ────────────────
# 色相环分组（角度 0-360）：
#   黄紫: 315°-45° (红/橙/品红/洋红，暖色系，环绕 0°)
#   黄绿: 45°-135° (黄/黄绿/绿)
#   蓝绿: 135°-225° (绿/青/蓝)
#   蓝紫: 225°-315° (蓝/紫/品红)
#   彩色: 低饱和度但有明显色调（色温不明显但非纯灰）
#   黑白: 极低饱和度且极低/极高明度（纯黑/白/灰）
COLOR_CATEGORY_NAMES: list[str] = [
    "黄紫", "黄绿", "蓝绿", "蓝紫", "彩色", "黑白",
]

# 颜色分类阈值（百分比，0-100）
COLOR_SATURATION_THRESHOLD: int = 8    # 饱和度低于此值 → 黑白或彩色
COLOR_COLORFUL_SATURATION: int = 8     # 饱和度在 8-15 之间 → 彩色
COLOR_COLORFUL_SATURATION_MAX: int = 15  # 饱和度低于此值且高于 COLORFUL_SATURATION → 彩色
COLOR_VALUE_THRESHOLD: int = 15        # 明度低于此值 → 黑白

# ── 扫描配置 ─────────────────────────────────────────────
SCAN_BATCH_SIZE: int = 100

# ── 哈希计算配置 ──────────────────────────────────────────
HASH_CHUNK_SIZE: int = 64 * 1024  # 64 KB
HASH_ALGORITHM: str = "blake2b"

# ── 缩略图网格配置 ────────────────────────────────────────
GRID_THUMBNAIL_SIZE: int = 180
GRID_SPACING: int = 8
GRID_BUFFER_ROWS: int = 20  # 可见区域上下缓冲行数（虚拟化动态加载/卸载）

# ── WebUI 缩略图预加载配置 ────────────────────────────────
WEB_THUMB_PRELOAD_PAGES: int = 2  # WebUI 上下预加载页数

# ── 展示图配置 ────────────────────────────────────────────
SHOWCASE_BAR_HEIGHT_RATIO: float = 0.08  # 底部信息条占图片高度比例
SHOWCASE_FONT_SIZE_RATIO: float = 0.04   # 字体大小占图片高度比例
SHOWCASE_BG_ALPHA: int = 180              # 半透明背景透明度 (0-255)

# ── 展示图画布与输出配置 ──────────────────────────────────
SHOWCASE_ASPECT_RATIOS: list[str] = ["16:9", "4:3", "3:2", "1:1", "9:16"]
SHOWCASE_RESOLUTIONS: dict[str, list[str]] = {
    "16:9": ["3840x2160", "2560x1440", "1920x1080", "1280x720"],
    "4:3":  ["2880x2160", "2048x1536", "1600x1200", "1024x768"],
    "3:2":  ["3000x2000", "2400x1600", "1500x1000"],
    "1:1":  ["2160x2160", "1440x1440", "1080x1080", "720x720"],
    "9:16": ["2160x3840", "1440x2560", "1080x1920", "720x1280"],
}
SHOWCASE_DEFAULT_BG_COLOR: str = "#f5f0e6"
SHOWCASE_DEFAULT_FONT: str = "Microsoft YaHei"
SHOWCASE_DEFAULT_FORMAT: str = "JPEG"
SHOWCASE_DEFAULT_ASPECT_RATIO: str = "16:9"
SHOWCASE_DEFAULT_RESOLUTION: str = "3840x2160"
SHOWCASE_JPEG_QUALITY: int = 95

# ── 展示图覆盖模式配置 ──────────────────────────────────
OVERLAY_POSITIONS: list[str] = ["bottom", "top_left", "bottom_right", "center"]
SHOWCASE_DEFAULT_MODE: str = "bottom"
SHOWCASE_DEFAULT_OVERLAY_POSITION: str = "bottom"
SHOWCASE_DEFAULT_OVERLAY_OPACITY: int = 60
