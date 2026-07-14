"""数据模型定义。

使用 @dataclass 定义所有数据模型，与数据库表结构一一映射。
包括 ImageRecord, Tag, VirtualFolder, ScanHistory, EXIFData, ScanResult, RelinkResult。
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ImageRecord:
    """图片记录，对应 images 表。

    Attributes:
        id: 数据库主键，新增时为 None。
        path: 文件绝对路径。
        filename: 文件名（不含路径）。
        file_size: 文件大小（字节）。
        file_hash: blake2b 哈希值（十六进制字符串），用于去重。
        modified_time: 文件最后修改时间（ISO 8601 格式字符串）。
        iso: ISO 感光度。
        aperture: 光圈值（如 f/2.8）。
        shutter_speed: 快门速度（如 1/250s）。
        focal_length: 焦距（如 50mm）。
        lens_model: 镜头型号。
        camera_model: 相机型号。
        shoot_time: 拍摄时间（ISO 8601 格式字符串）。
        width: 图片宽度（像素）。
        height: 图片高度（像素）。
        dominant_color: 主色调（HEX 格式，如 #FF5733）。
        histogram_type: 直方图类型（暗调/亮调/高对比度/低对比度/正常曝光）。
        is_favorite: 是否标记为喜爱。
    """

    id: int | None = None
    path: str = ""
    filename: str = ""
    file_size: int = 0
    file_hash: str | None = None
    modified_time: str | None = None
    iso: str | None = None
    aperture: str | None = None
    shutter_speed: str | None = None
    focal_length: str | None = None
    lens_model: str | None = None
    camera_model: str | None = None
    shoot_time: str | None = None
    width: int | None = None
    height: int | None = None
    dominant_color: str | None = None
    histogram_type: str | None = None
    mean_saturation: float | None = None
    is_favorite: bool = False


@dataclass
class Tag:
    """标签记录，对应 tags 表。

    Attributes:
        id: 数据库主键。
        name: 标签名称（唯一）。
        is_custom: 是否为用户自定义标签（False 表示预设标签）。
    """

    id: int | None = None
    name: str = ""
    is_custom: bool = False


@dataclass
class VirtualFolder:
    """虚拟文件夹，对应 virtual_folders 表。

    Attributes:
        id: 数据库主键。
        name: 文件夹名称。
        type: 文件夹类型（如 "custom"）。
    """

    id: int | None = None
    name: str = ""
    type: str = "custom"


@dataclass
class ScanHistory:
    """扫描历史记录，对应 scan_history 表。

    Attributes:
        id: 数据库主键。
        path: 扫描的根路径。
        scan_time: 扫描时间（ISO 8601 格式字符串）。
        status: 扫描状态（如 "completed", "interrupted"）。
        file_count: 扫描到的文件数量。
    """

    id: int | None = None
    path: str = ""
    scan_time: str | None = None
    status: str = ""
    file_count: int = 0


@dataclass
class EXIFData:
    """EXIF 元数据提取结果（非持久化）。

    用于在 EXIFParser 与 Scanner/Worker 之间传递 EXIF 信息。

    Attributes:
        iso: ISO 感光度。
        aperture: 光圈值。
        shutter_speed: 快门速度。
        focal_length: 焦距。
        lens_model: 镜头型号。
        camera_model: 相机型号。
        shoot_time: 拍摄时间（ISO 8601 格式字符串）。
    """

    iso: str | None = None
    aperture: str | None = None
    shutter_speed: str | None = None
    focal_length: str | None = None
    lens_model: str | None = None
    camera_model: str | None = None
    shoot_time: str | None = None


@dataclass
class ScanResult:
    """扫描结果汇总（非持久化）。

    Attributes:
        total_files: 扫描到的文件总数。
        new_files: 新增入库的文件数。
        updated_files: 更新（路径变更或哈希命中）的文件数。
        skipped_files: 跳过（未变更）的文件数。
        errors: 处理过程中遇到的错误信息列表。
    """

    total_files: int = 0
    new_files: int = 0
    updated_files: int = 0
    skipped_files: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class RelinkResult:
    """文件重链结果汇总（非持久化）。

    Attributes:
        total_checked: 检查的文件总数。
        fixed: 成功重链（找到新路径并更新）的文件数。
        still_missing: 仍缺失（未找到匹配文件）的文件数。
        errors: 处理过程中遇到的错误信息列表。
        fixed_records: 成功重链的记录详情列表（含旧路径和新路径）。
        missing_records: 仍缺失的记录列表。
    """

    total_checked: int = 0
    fixed: int = 0
    still_missing: int = 0
    errors: list[str] = field(default_factory=list)
    fixed_records: list[dict[str, Any]] = field(default_factory=list)
    missing_records: list[dict[str, Any]] = field(default_factory=list)
