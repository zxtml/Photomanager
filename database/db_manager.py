"""DatabaseManager：SQLite 数据库连接管理与全部 CRUD 操作。

线程安全策略：
- check_same_thread=False 允许跨线程使用连接
- 所有写操作使用 threading.Lock 串行化
- 启用 WAL 模式支持并发读
- 批量插入使用事务
"""

import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from database.models import (
    EXIFData,
    ImageRecord,
    ScanHistory,
    Tag,
    VirtualFolder,
)
from utils.logger import get_logger

logger = get_logger(__name__)


class DatabaseManager:
    """SQLite 数据库管理器，提供全部 CRUD 操作。

    所有数据库访问都通过此类进行。连接创建时设置 check_same_thread=False，
    写操作使用 threading.Lock 串行化，启用 WAL 模式支持并发读。

    Attributes:
        db_path: 数据库文件路径。
        conn: SQLite 连接对象。
        _lock: 写操作锁。
    """

    def __init__(self, db_path: str | Path) -> None:
        """初始化数据库管理器。

        Args:
            db_path: 数据库文件路径。
        """
        self.db_path: str = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock: threading.Lock = threading.Lock()
        self.conn: sqlite3.Connection = sqlite3.connect(
            self.db_path,
            check_same_thread=False,
        )
        self.conn.row_factory = sqlite3.Row
        self._enable_wal()
        self.init_schema()
        logger.info("DatabaseManager 初始化完成: %s", self.db_path)

    def _enable_wal(self) -> None:
        """启用 WAL 模式和 NORMAL 同步级别。"""
        with self._lock:
            self.conn.execute("PRAGMA journal_mode=WAL;")
            self.conn.execute("PRAGMA synchronous=NORMAL;")
            self.conn.execute("PRAGMA busy_timeout=10000;")  # 锁等待10秒

    def init_schema(self) -> None:
        """初始化数据库 Schema，创建所有表和索引。"""
        with self._lock:
            cursor = self.conn.cursor()
            cursor.executescript(
                """
                CREATE TABLE IF NOT EXISTS images (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    file_size INTEGER,
                    file_hash TEXT UNIQUE,
                    modified_time TEXT,
                    iso TEXT,
                    aperture TEXT,
                    shutter_speed TEXT,
                    focal_length TEXT,
                    lens_model TEXT,
                    camera_model TEXT,
                    shoot_time TEXT,
                    width INTEGER,
                    height INTEGER,
                    dominant_color TEXT,
                    histogram_type TEXT,
                    mean_saturation REAL,
                    is_favorite BOOLEAN DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS tags (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    is_custom BOOLEAN DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS image_tags (
                    image_id INTEGER NOT NULL,
                    tag_id INTEGER NOT NULL,
                    PRIMARY KEY (image_id, tag_id),
                    FOREIGN KEY (image_id) REFERENCES images(id) ON DELETE CASCADE,
                    FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS virtual_folders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    type TEXT DEFAULT 'custom'
                );

                CREATE TABLE IF NOT EXISTS folder_images (
                    folder_id INTEGER NOT NULL,
                    image_id INTEGER NOT NULL,
                    PRIMARY KEY (folder_id, image_id),
                    FOREIGN KEY (folder_id) REFERENCES virtual_folders(id) ON DELETE CASCADE,
                    FOREIGN KEY (image_id) REFERENCES images(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS scan_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT,
                    scan_time TEXT,
                    status TEXT,
                    file_count INTEGER
                );

                CREATE TABLE IF NOT EXISTS geo_locations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    image_id INTEGER UNIQUE,
                    country TEXT,
                    province TEXT,
                    city TEXT,
                    latitude REAL,
                    longitude REAL,
                    is_manual INTEGER DEFAULT 0,
                    FOREIGN KEY (image_id) REFERENCES images(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS auto_tag_candidates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    image_id INTEGER NOT NULL,
                    label TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    is_final INTEGER DEFAULT 0,
                    is_rejected INTEGER DEFAULT 0,
                    source TEXT,
                    reasoning TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (image_id) REFERENCES images(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_images_path ON images(path);
                CREATE INDEX IF NOT EXISTS idx_images_shoot_time ON images(shoot_time);
                CREATE INDEX IF NOT EXISTS idx_images_file_size ON images(file_size);
                CREATE INDEX IF NOT EXISTS idx_images_dominant_color ON images(dominant_color);
                CREATE INDEX IF NOT EXISTS idx_images_histogram_type ON images(histogram_type);
                CREATE INDEX IF NOT EXISTS idx_images_is_favorite ON images(is_favorite);
                CREATE INDEX IF NOT EXISTS idx_geo_locations_image_id ON geo_locations(image_id);
                CREATE INDEX IF NOT EXISTS idx_geo_locations_country ON geo_locations(country);
                CREATE INDEX IF NOT EXISTS idx_geo_locations_province ON geo_locations(province);
                CREATE INDEX IF NOT EXISTS idx_image_tags_tag_id ON image_tags(tag_id);
                CREATE INDEX IF NOT EXISTS idx_folder_images_folder_id ON folder_images(folder_id);
                """
            )
            self.conn.commit()

            # 兼容旧数据库：添加 mean_saturation 列（如果不存在）
            try:
                self.conn.execute("SELECT mean_saturation FROM images LIMIT 1")
            except sqlite3.OperationalError:
                self.conn.execute("ALTER TABLE images ADD COLUMN mean_saturation REAL")
                self.conn.commit()
                logger.info("已添加 mean_saturation 列到 images 表")

            logger.info("数据库 Schema 初始化完成")

    # ── 图片 CRUD ──────────────────────────────────────────

    def insert_image(self, record: ImageRecord) -> int | None:
        """插入一条图片记录。

        Args:
            record: 图片记录对象。

        Returns:
            新插入记录的 ID，失败返回 None。
        """
        with self._lock:
            try:
                cursor = self.conn.execute(
                    """
                    INSERT INTO images (
                        path, filename, file_size, file_hash, modified_time,
                        iso, aperture, shutter_speed, focal_length,
                        lens_model, camera_model, shoot_time,
                        width, height, dominant_color, histogram_type, is_favorite
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.path, record.filename, record.file_size,
                        record.file_hash, record.modified_time,
                        record.iso, record.aperture, record.shutter_speed,
                        record.focal_length, record.lens_model, record.camera_model,
                        record.shoot_time, record.width, record.height,
                        record.dominant_color, record.histogram_type,
                        1 if record.is_favorite else 0,
                    ),
                )
                self.conn.commit()
                record_id: int | None = cursor.lastrowid
                logger.debug("插入图片记录: id=%s, path=%s", record_id, record.path)
                return record_id
            except sqlite3.IntegrityError as exc:
                logger.warning("插入图片记录失败(唯一约束冲突): %s, path=%s", exc, record.path)
                return None
            except sqlite3.Error as exc:
                logger.error("插入图片记录异常: %s", exc)
                return None

    def update_image_path(self, image_id: int, new_path: str) -> bool:
        """更新图片记录的路径。

        Args:
            image_id: 图片记录 ID。
            new_path: 新的文件路径。

        Returns:
            是否更新成功。
        """
        with self._lock:
            try:
                filename = Path(new_path).name
                self.conn.execute(
                    "UPDATE images SET path = ?, filename = ? WHERE id = ?",
                    (new_path, filename, image_id),
                )
                self.conn.commit()
                logger.debug("更新图片路径: id=%d, new_path=%s", image_id, new_path)
                return True
            except sqlite3.Error as exc:
                logger.error("更新图片路径异常: %s", exc)
                return False

    def update_image_fields(self, image_id: int, fields: dict[str, Any]) -> bool:
        """更新图片记录的指定字段。

        用于回写 dominant_color、histogram_type 等后台计算结果。

        Args:
            image_id: 图片记录 ID。
            fields: 要更新的字段名与值的字典。

        Returns:
            是否更新成功。
        """
        if not fields:
            return True
        set_clauses: list[str] = []
        values: list[Any] = []
        for key, value in fields.items():
            set_clauses.append(f"{key} = ?")
            values.append(value)
        values.append(image_id)
        sql = f"UPDATE images SET {', '.join(set_clauses)} WHERE id = ?"
        with self._lock:
            try:
                self.conn.execute(sql, values)
                self.conn.commit()
                logger.debug("更新图片字段: id=%d, fields=%s", image_id, list(fields.keys()))
                return True
            except sqlite3.Error as exc:
                logger.error("更新图片字段异常: %s", exc)
                return False

    def get_image_by_hash(self, file_hash: str) -> ImageRecord | None:
        """根据 blake2b 哈希值查询图片记录。

        Args:
            file_hash: blake2b 哈希值。

        Returns:
            图片记录对象，不存在返回 None。
        """
        try:
            cursor = self.conn.execute(
                "SELECT * FROM images WHERE file_hash = ?", (file_hash,)
            )
            row = cursor.fetchone()
            if row is None:
                return None
            return self._row_to_image_record(row)
        except sqlite3.Error as exc:
            logger.error("按哈希查询图片异常: %s", exc)
            return None

    def get_images_with_null_shoot_time(self) -> list[ImageRecord]:
        """获取所有拍摄时间为空的图片记录。

        用于修复旧数据中 shoot_time 为 NULL 或空字符串的记录，
        重新提取 EXIF 或回退文件修改时间。

        Returns:
            图片记录列表。
        """
        try:
            cursor = self.conn.execute(
                "SELECT * FROM images WHERE shoot_time IS NULL OR shoot_time = ''"
            )
            rows = cursor.fetchall()
            return [self._row_to_image_record(row) for row in rows]
        except sqlite3.Error as exc:
            logger.error("查询缺失时间的图片异常: %s", exc)
            return None

    def get_image_by_id(self, image_id: int) -> ImageRecord | None:
        """根据 ID 查询图片记录。"""
        with self._lock:
            try:
                cursor = self.conn.execute(
                    "SELECT * FROM images WHERE id = ?", (image_id,)
                )
                row = cursor.fetchone()
                if row is None:
                    return None
                return self._row_to_image_record(row)
            except sqlite3.Error as exc:
                logger.error("按ID查询图片异常: %s", exc)
                return None

    def get_image_by_path(self, path: str) -> ImageRecord | None:
        """根据路径查询图片记录。

        Args:
            path: 文件路径。

        Returns:
            图片记录对象，不存在返回 None。
        """
        try:
            cursor = self.conn.execute(
                "SELECT * FROM images WHERE path = ?", (path,)
            )
            row = cursor.fetchone()
            if row is None:
                return None
            return self._row_to_image_record(row)
        except sqlite3.Error as exc:
            logger.error("按路径查询图片异常: %s", exc)
            return None

    def get_all_images(self) -> list[ImageRecord]:
        """获取所有图片记录。

        Returns:
            图片记录列表。
        """
        try:
            cursor = self.conn.execute("SELECT * FROM images ORDER BY id")
            rows = cursor.fetchall()
            return [self._row_to_image_record(row) for row in rows]
        except sqlite3.Error as exc:
            logger.error("获取所有图片异常: %s", exc)
            return []

    def get_images_by_paths(self, paths: list[str]) -> dict[str, ImageRecord]:
        """根据路径列表批量查询已索引的图片记录。

        Args:
            paths: 文件路径列表。

        Returns:
            路径到图片记录的映射字典。
        """
        if not paths:
            return {}
        result: dict[str, ImageRecord] = {}
        # 分批查询避免 SQL 参数过多
        batch_size = 500
        for i in range(0, len(paths), batch_size):
            batch = paths[i : i + batch_size]
            placeholders = ",".join("?" * len(batch))
            try:
                cursor = self.conn.execute(
                    f"SELECT * FROM images WHERE path IN ({placeholders})", batch
                )
                for row in cursor.fetchall():
                    record = self._row_to_image_record(row)
                    result[record.path] = record
            except sqlite3.Error as exc:
                logger.error("批量查询图片异常: %s", exc)
        return result

    def get_favorite_images(self) -> list[ImageRecord]:
        """获取所有标记为喜爱的图片。

        Returns:
            图片记录列表。
        """
        try:
            cursor = self.conn.execute(
                "SELECT * FROM images WHERE is_favorite = 1 ORDER BY id"
            )
            rows = cursor.fetchall()
            return [self._row_to_image_record(row) for row in rows]
        except sqlite3.Error as exc:
            logger.error("获取喜爱图片异常: %s", exc)
            return []

    def set_favorite(self, image_id: int, is_favorite: bool) -> bool:
        """设置图片的喜爱标记。

        Args:
            image_id: 图片记录 ID。
            is_favorite: 是否标记为喜爱。

        Returns:
            是否设置成功。
        """
        return self.update_image_fields(
            image_id, {"is_favorite": 1 if is_favorite else 0}
        )

    def search_images(self, keyword: str) -> list[ImageRecord]:
        """按文件名模糊搜索图片。

        Args:
            keyword: 搜索关键词。

        Returns:
            匹配的图片记录列表。
        """
        try:
            cursor = self.conn.execute(
                "SELECT * FROM images WHERE filename LIKE ? ORDER BY id",
                (f"%{keyword}%",),
            )
            rows = cursor.fetchall()
            return [self._row_to_image_record(row) for row in rows]
        except sqlite3.Error as exc:
            logger.error("搜索图片异常: %s", exc)
            return []

    def get_image_count(self) -> int:
        """获取图片总数。

        Returns:
            图片记录总数。
        """
        try:
            cursor = self.conn.execute("SELECT COUNT(*) FROM images")
            return cursor.fetchone()[0]
        except sqlite3.Error as exc:
            logger.error("获取图片总数异常: %s", exc)
            return 0

    def delete_image(self, image_id: int) -> bool:
        """删除图片记录（级联删除关联的标签和文件夹关联）。

        Args:
            image_id: 图片记录 ID。

        Returns:
            是否删除成功。
        """
        with self._lock:
            try:
                # 清理标签关联
                self.conn.execute(
                    "DELETE FROM image_tags WHERE image_id = ?", (image_id,)
                )
                # 清理文件夹关联
                self.conn.execute(
                    "DELETE FROM folder_images WHERE image_id = ?", (image_id,)
                )
                # 清理地理位置关联
                self.conn.execute(
                    "DELETE FROM geo_locations WHERE image_id = ?", (image_id,)
                )
                # 清理自动打标候选
                self.conn.execute(
                    "DELETE FROM auto_tag_candidates WHERE image_id = ?", (image_id,)
                )
                # 删除图片记录
                self.conn.execute("DELETE FROM images WHERE id = ?", (image_id,))
                self.conn.commit()
                logger.debug("删除图片记录: id=%d", image_id)
                return True
            except sqlite3.Error as exc:
                logger.error("删除图片异常: %s", exc)
                return False

    def delete_images_batch(self, image_ids: list[int]) -> int:
        """批量删除图片索引（带级联清理）。

        逐条调用 delete_image 确保级联清理一致性。
        使用单次事务提升性能。

        Args:
            image_ids: 图片 ID 列表。

        Returns:
            实际删除的数量。
        """
        if not image_ids:
            return 0

        deleted = 0
        with self._lock:
            try:
                self.conn.execute("BEGIN")
                for image_id in image_ids:
                    try:
                        # 清理标签关联
                        self.conn.execute(
                            "DELETE FROM image_tags WHERE image_id = ?",
                            (image_id,),
                        )
                        # 清理文件夹关联
                        self.conn.execute(
                            "DELETE FROM folder_images WHERE image_id = ?",
                            (image_id,),
                        )
                        # 清理地理位置关联
                        self.conn.execute(
                            "DELETE FROM geo_locations WHERE image_id = ?",
                            (image_id,),
                        )
                        # 清理自动打标候选
                        self.conn.execute(
                            "DELETE FROM auto_tag_candidates WHERE image_id = ?",
                            (image_id,),
                        )
                        # 删除图片记录
                        cursor = self.conn.execute(
                            "DELETE FROM images WHERE id = ?", (image_id,)
                        )
                        if cursor.rowcount > 0:
                            deleted += 1
                    except sqlite3.Error as exc:
                        logger.warning("批量删除单条失败: id=%d, %s", image_id, exc)
                self.conn.execute("COMMIT")
                logger.info("批量删除完成: %d/%d", deleted, len(image_ids))
            except sqlite3.Error as exc:
                self.conn.execute("ROLLBACK")
                logger.error("批量删除异常: %s", exc)
        return deleted

    # ── 地理位置方法 ────────────────────────────────────────

    def upsert_geo_location(
        self,
        image_id: int,
        country: str | None,
        province: str | None,
        city: str | None,
        latitude: float | None,
        longitude: float | None,
        is_manual: bool = False,
    ) -> bool:
        """插入或更新图片的地理位置信息。

        Args:
            image_id: 图片 ID。
            country: 国家。
            province: 省/州。
            city: 城市。
            latitude: 纬度。
            longitude: 经度。
            is_manual: 是否用户手动设置。

        Returns:
            是否成功。
        """
        with self._lock:
            try:
                self.conn.execute(
                    """INSERT INTO geo_locations (image_id, country, province, city, latitude, longitude, is_manual)
                       VALUES (?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(image_id) DO UPDATE SET
                           country=excluded.country,
                           province=excluded.province,
                           city=excluded.city,
                           latitude=excluded.latitude,
                           longitude=excluded.longitude,
                           is_manual=excluded.is_manual""",
                    (image_id, country, province, city, latitude, longitude, 1 if is_manual else 0),
                )
                self.conn.commit()
                return True
            except sqlite3.Error as exc:
                logger.error("保存地理位置异常: %s", exc)
                return False

    def get_geo_location(self, image_id: int) -> dict[str, Any] | None:
        """获取图片的地理位置信息。

        Args:
            image_id: 图片 ID。

        Returns:
            地理位置字典，不存在返回 None。
        """
        with self._lock:
            try:
                cursor = self.conn.execute(
                    "SELECT * FROM geo_locations WHERE image_id = ?",
                    (image_id,),
                )
                row = cursor.fetchone()
                if row is None:
                    return None
                keys = ["id", "image_id", "country", "province", "city", "latitude", "longitude", "is_manual"]
                return dict(zip(keys, row))
            except sqlite3.Error as exc:
                logger.error("查询地理位置异常: %s", exc)
                return None

    def get_all_geo_locations(self) -> list[dict[str, Any]]:
        """获取所有地理位置记录。

        Returns:
            地理位置字典列表。
        """
        try:
            cursor = self.conn.execute("SELECT * FROM geo_locations")
            rows = cursor.fetchall()
            keys = ["id", "image_id", "country", "province", "city", "latitude", "longitude", "is_manual"]
            return [dict(zip(keys, row)) for row in rows]
        except sqlite3.Error as exc:
            logger.error("查询所有地理位置异常: %s", exc)
            return []

    def get_geo_stats(self) -> list[dict[str, Any]]:
        """获取地理位置统计（按国家+省份+城市分组，含图片数量）。"""
        with self._lock:
            try:
                cursor = self.conn.execute(
                    """SELECT country, province, city,
                              COUNT(*) as cnt,
                              AVG(latitude) as avg_lat,
                              AVG(longitude) as avg_lon
                       FROM geo_locations
                       WHERE latitude IS NOT NULL AND longitude IS NOT NULL
                       GROUP BY country, province, city
                       ORDER BY cnt DESC"""
                )
                rows = cursor.fetchall()
                return [
                    {"country": r[0] or "未知", "province": r[1] or "未知",
                     "city": r[2] or "未知", "count": r[3],
                     "latitude": r[4], "longitude": r[5]}
                    for r in rows
                ]
            except sqlite3.Error as exc:
                logger.error("查询地理位置统计异常: %s", exc)
                return []

    def delete_geo_location(self, image_id: int) -> bool:
        """删除图片的地理位置信息。

        Args:
            image_id: 图片 ID。

        Returns:
            是否成功。
        """
        with self._lock:
            try:
                self.conn.execute(
                    "DELETE FROM geo_locations WHERE image_id = ?", (image_id,)
                )
                self.conn.commit()
                return True
            except sqlite3.Error as exc:
                logger.error("删除地理位置异常: %s", exc)
                return False

    # ── 自动打标候选方法 ────────────────────────────────────

    def save_tag_candidates(self, image_id: int, candidates: list[dict]) -> None:
        """保存自动打标候选结果。

        Args:
            image_id: 图片 ID。
            candidates: 候选列表 [{label, confidence, source, reasoning, is_final}, ...]
        """
        with self._lock:
            try:
                self.conn.execute(
                    "DELETE FROM auto_tag_candidates WHERE image_id = ?", (image_id,)
                )
                for c in candidates:
                    self.conn.execute(
                        """INSERT INTO auto_tag_candidates
                           (image_id, label, confidence, is_final, is_rejected, source, reasoning)
                           VALUES (?, ?, ?, ?, 0, ?, ?)""",
                        (image_id, c.get("label"), c.get("confidence", 0),
                         1 if c.get("is_final") else 0,
                         c.get("source", ""), c.get("reasoning", "")),
                    )
                self.conn.commit()
            except sqlite3.Error as exc:
                logger.error("保存打标候选异常: %s", exc)

    def get_tag_candidates(self, image_id: int) -> list[dict]:
        """获取图片的打标候选。"""
        with self._lock:
            try:
                cursor = self.conn.execute(
                    "SELECT * FROM auto_tag_candidates WHERE image_id = ? ORDER BY confidence DESC",
                    (image_id,),
                )
                rows = cursor.fetchall()
                keys = ["id", "image_id", "label", "confidence", "is_final", "is_rejected", "source", "reasoning", "created_at"]
                return [dict(zip(keys, row)) for row in rows]
            except sqlite3.Error as exc:
                logger.error("查询打标候选异常: %s", exc)
                return []
            return []

    def confirm_tag_candidate(self, candidate_id: int) -> bool:
        """确认候选标签（转为正式）。"""
        with self._lock:
            try:
                self.conn.execute(
                    "UPDATE auto_tag_candidates SET is_final = 1 WHERE id = ?", (candidate_id,)
                )
                self.conn.commit()
                return True
            except sqlite3.Error:
                return False

    def reject_tag_candidate(self, candidate_id: int) -> bool:
        """拒绝候选标签。"""
        with self._lock:
            try:
                self.conn.execute(
                    "UPDATE auto_tag_candidates SET is_rejected = 1 WHERE id = ?", (candidate_id,)
                )
                self.conn.commit()
                return True
            except sqlite3.Error:
                return False

    def get_images_by_geo(self, country: str | None, province: str | None, city: str | None) -> list[ImageRecord]:
        """按地理位置筛选图片。"""
        with self._lock:
            try:
                sql = """SELECT i.* FROM images i
                         INNER JOIN geo_locations g ON i.id = g.image_id
                         WHERE 1=1"""
                params: list = []
                if country and country != "未知":
                    sql += " AND g.country = ?"
                    params.append(country)
                if province and province != "未知":
                    sql += " AND g.province = ?"
                    params.append(province)
                if city and city != "未知":
                    sql += " AND g.city = ?"
                    params.append(city)
                sql += " ORDER BY i.shoot_time DESC"
                cursor = self.conn.execute(sql, params)
                rows = cursor.fetchall()
                return [self._row_to_image_record(row) for row in rows]
            except sqlite3.Error as exc:
                logger.error("按地理位置筛选异常: %s", exc)
                return []

    def get_missing_path_images(self) -> list[ImageRecord]:
        """获取所有路径缺失的图片记录。

        Returns:
            路径不存在的图片记录列表。
        """
        import os

        all_images = self.get_all_images()
        return [img for img in all_images if not os.path.exists(img.path)]

    # ── 时间分类查询（懒加载） ──────────────────────────────

    def get_distinct_years(self) -> list[str]:
        """获取所有不同的拍摄年份。

        从 shoot_time 字段提取年份（ISO 格式前4位）。

        Returns:
            年份字符串列表（如 ["2024", "2023"]），降序排列。
        """
        try:
            cursor = self.conn.execute(
                "SELECT DISTINCT substr(shoot_time, 1, 4) AS year "
                "FROM images WHERE shoot_time IS NOT NULL "
                "AND length(shoot_time) >= 4 "
                "ORDER BY year DESC"
            )
            rows = cursor.fetchall()
            return [row[0] for row in rows if row[0]]
        except sqlite3.Error as exc:
            logger.error("获取不同年份异常: %s", exc)
            return []

    def get_distinct_months(self, year: str) -> list[str]:
        """获取指定年份的所有不同月份。

        从 shoot_time 字段提取月份（ISO 格式第6-7位）。

        Args:
            year: 年份字符串（如 "2024"）。

        Returns:
            月份字符串列表（如 ["01", "02", "03"]），升序排列。
        """
        try:
            cursor = self.conn.execute(
                "SELECT DISTINCT substr(shoot_time, 6, 2) AS month "
                "FROM images WHERE shoot_time IS NOT NULL "
                "AND substr(shoot_time, 1, 4) = ? "
                "AND length(shoot_time) >= 7 "
                "ORDER BY month ASC",
                (year,),
            )
            rows = cursor.fetchall()
            return [row[0] for row in rows if row[0]]
        except sqlite3.Error as exc:
            logger.error("获取不同月份异常: %s", exc)
            return []

    def get_distinct_days(self, year: str, month: str) -> list[str]:
        """获取指定年月的所有不同日期。

        从 shoot_time 字段提取日期（ISO 格式第9-10位）。

        Args:
            year: 年份字符串。
            month: 月份字符串（如 "01"）。

        Returns:
            日期字符串列表（如 ["15", "16"]），升序排列。
        """
        try:
            cursor = self.conn.execute(
                "SELECT DISTINCT substr(shoot_time, 9, 2) AS day "
                "FROM images WHERE shoot_time IS NOT NULL "
                "AND substr(shoot_time, 1, 4) = ? "
                "AND substr(shoot_time, 6, 2) = ? "
                "AND length(shoot_time) >= 10 "
                "ORDER BY day ASC",
                (year, month),
            )
            rows = cursor.fetchall()
            return [row[0] for row in rows if row[0]]
        except sqlite3.Error as exc:
            logger.error("获取不同日期异常: %s", exc)
            return []

    # ── 筛选查询（颜色/直方图/时间） ────────────────────────

    def get_images_by_color_category(self, category: str) -> list[ImageRecord]:
        """按颜色分类获取图片。

        由于 dominant_color 存储为 HEX 色值，需要在 Python 中计算分类。
        先取出所有有 dominant_color 的图片，再用 Classifier 逻辑分类。

        Args:
            category: 颜色分类名称（如 "蓝绿"、"黄紫"）。

        Returns:
            匹配的图片记录列表。
        """
        from core.classifier import Classifier

        classifier = Classifier()
        try:
            cursor = self.conn.execute(
                "SELECT * FROM images WHERE dominant_color IS NOT NULL ORDER BY id"
            )
            rows = cursor.fetchall()
            all_images = [self._row_to_image_record(row) for row in rows]
            filtered = [
                img for img in all_images
                if classifier._color_to_category_smart(img) == category
            ]
            return filtered
        except sqlite3.Error as exc:
            logger.error("按颜色分类查询图片异常: %s", exc)
            return []

    def get_images_by_histogram_type(self, hist_type: str) -> list[ImageRecord]:
        """按直方图类型获取图片。

        Args:
            hist_type: 直方图类型名称（如 "中长调"）。

        Returns:
            匹配的图片记录列表。
        """
        try:
            cursor = self.conn.execute(
                "SELECT * FROM images WHERE histogram_type = ? ORDER BY id",
                (hist_type,),
            )
            rows = cursor.fetchall()
            return [self._row_to_image_record(row) for row in rows]
        except sqlite3.Error as exc:
            logger.error("按直方图类型查询图片异常: %s", exc)
            return []

    def get_images_by_time_prefix(self, time_prefix: str) -> list[ImageRecord]:
        """按时间前缀筛选图片。

        支持年（"2024"）、月（"2024-01"）、日（"2024-01-15"）前缀。

        Args:
            time_prefix: 时间前缀字符串。

        Returns:
            匹配的图片记录列表。
        """
        try:
            cursor = self.conn.execute(
                "SELECT * FROM images WHERE shoot_time LIKE ? ORDER BY id",
                (f"{time_prefix}%",),
            )
            rows = cursor.fetchall()
            return [self._row_to_image_record(row) for row in rows]
        except sqlite3.Error as exc:
            logger.error("按时间前缀查询图片异常: %s", exc)
            return []

    # ── 标签 CRUD ──────────────────────────────────────────

    def insert_tag(self, name: str, is_custom: bool = True) -> int | None:
        """插入标签。

        Args:
            name: 标签名称。
            is_custom: 是否为自定义标签。

        Returns:
            标签 ID，失败返回 None。
        """
        with self._lock:
            try:
                cursor = self.conn.execute(
                    "INSERT OR IGNORE INTO tags (name, is_custom) VALUES (?, ?)",
                    (name, 1 if is_custom else 0),
                )
                self.conn.commit()
                if cursor.lastrowid:
                    logger.debug("插入标签: id=%s, name=%s", cursor.lastrowid, name)
                    return cursor.lastrowid
                # 标签已存在，查询返回 ID
                cursor2 = self.conn.execute(
                    "SELECT id FROM tags WHERE name = ?", (name,)
                )
                row = cursor2.fetchone()
                return row[0] if row else None
            except sqlite3.Error as exc:
                logger.error("插入标签异常: %s", exc)
                return None

    def get_all_tags(self) -> list[Tag]:
        """获取所有标签。

        Returns:
            标签列表。
        """
        try:
            cursor = self.conn.execute("SELECT * FROM tags ORDER BY id")
            rows = cursor.fetchall()
            return [
                Tag(id=row["id"], name=row["name"], is_custom=bool(row["is_custom"]))
                for row in rows
            ]
        except sqlite3.Error as exc:
            logger.error("获取所有标签异常: %s", exc)
            return []

    def add_image_tag(self, image_id: int, tag_id: int) -> bool:
        """为图片添加标签关联。

        Args:
            image_id: 图片 ID。
            tag_id: 标签 ID。

        Returns:
            是否成功。
        """
        with self._lock:
            try:
                self.conn.execute(
                    "INSERT OR IGNORE INTO image_tags (image_id, tag_id) VALUES (?, ?)",
                    (image_id, tag_id),
                )
                self.conn.commit()
                return True
            except sqlite3.Error as exc:
                logger.error("添加图片标签异常: %s", exc)
                return False

    def remove_image_tag(self, image_id: int, tag_id: int) -> bool:
        """移除图片的标签关联。

        Args:
            image_id: 图片 ID。
            tag_id: 标签 ID。

        Returns:
            是否成功。
        """
        with self._lock:
            try:
                self.conn.execute(
                    "DELETE FROM image_tags WHERE image_id = ? AND tag_id = ?",
                    (image_id, tag_id),
                )
                self.conn.commit()
                return True
            except sqlite3.Error as exc:
                logger.error("移除图片标签异常: %s", exc)
                return False

    def get_image_tags(self, image_id: int) -> list[Tag]:
        """获取图片关联的所有标签。"""
        with self._lock:
            try:
                cursor = self.conn.execute(
                    """
                    SELECT t.* FROM tags t
                    INNER JOIN image_tags it ON t.id = it.tag_id
                    WHERE it.image_id = ?
                    ORDER BY t.id
                    """,
                    (image_id,),
                )
                rows = cursor.fetchall()
                return [
                    Tag(id=row["id"], name=row["name"], is_custom=bool(row["is_custom"]))
                    for row in rows
                ]
            except sqlite3.Error as exc:
                logger.error("获取图片标签异常: %s", exc)
                return []
            return []

    def get_images_by_tag(self, tag_id: int) -> list[ImageRecord]:
        """获取带有指定标签的所有图片。

        Args:
            tag_id: 标签 ID。

        Returns:
            图片记录列表。
        """
        try:
            cursor = self.conn.execute(
                """
                SELECT i.* FROM images i
                INNER JOIN image_tags it ON i.id = it.image_id
                WHERE it.tag_id = ?
                ORDER BY i.id
                """,
                (tag_id,),
            )
            rows = cursor.fetchall()
            return [self._row_to_image_record(row) for row in rows]
        except sqlite3.Error as exc:
            logger.error("按标签查询图片异常: %s", exc)
            return []

    def delete_tag(self, tag_id: int) -> bool:
        """删除标签（级联删除关联）。

        Args:
            tag_id: 标签 ID。

        Returns:
            是否成功。
        """
        with self._lock:
            try:
                self.conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
                self.conn.commit()
                logger.debug("删除标签: id=%d", tag_id)
                return True
            except sqlite3.Error as exc:
                logger.error("删除标签异常: %s", exc)
                return False

    # ── 虚拟文件夹 CRUD ────────────────────────────────────

    def insert_virtual_folder(self, name: str, folder_type: str = "custom") -> int | None:
        """创建虚拟文件夹。

        Args:
            name: 文件夹名称。
            folder_type: 文件夹类型。

        Returns:
            文件夹 ID，失败返回 None。
        """
        with self._lock:
            try:
                cursor = self.conn.execute(
                    "INSERT INTO virtual_folders (name, type) VALUES (?, ?)",
                    (name, folder_type),
                )
                self.conn.commit()
                folder_id: int | None = cursor.lastrowid
                logger.debug("创建虚拟文件夹: id=%s, name=%s", folder_id, name)
                return folder_id
            except sqlite3.Error as exc:
                logger.error("创建虚拟文件夹异常: %s", exc)
                return None

    def rename_virtual_folder(self, folder_id: int, new_name: str) -> bool:
        """重命名虚拟文件夹。

        Args:
            folder_id: 文件夹 ID。
            new_name: 新名称。

        Returns:
            是否成功。
        """
        with self._lock:
            try:
                self.conn.execute(
                    "UPDATE virtual_folders SET name = ? WHERE id = ?",
                    (new_name, folder_id),
                )
                self.conn.commit()
                return True
            except sqlite3.Error as exc:
                logger.error("重命名虚拟文件夹异常: %s", exc)
                return False

    def delete_virtual_folder(self, folder_id: int) -> bool:
        """删除虚拟文件夹（仅删关联不删图片文件）。

        Args:
            folder_id: 文件夹 ID。

        Returns:
            是否成功。
        """
        with self._lock:
            try:
                self.conn.execute(
                    "DELETE FROM virtual_folders WHERE id = ?", (folder_id,)
                )
                self.conn.commit()
                logger.debug("删除虚拟文件夹: id=%d", folder_id)
                return True
            except sqlite3.Error as exc:
                logger.error("删除虚拟文件夹异常: %s", exc)
                return False

    def get_all_folders(self) -> list[VirtualFolder]:
        """获取所有虚拟文件夹。

        Returns:
            虚拟文件夹列表。
        """
        try:
            cursor = self.conn.execute(
                "SELECT * FROM virtual_folders ORDER BY id"
            )
            rows = cursor.fetchall()
            return [
                VirtualFolder(id=row["id"], name=row["name"], type=row["type"])
                for row in rows
            ]
        except sqlite3.Error as exc:
            logger.error("获取所有虚拟文件夹异常: %s", exc)
            return []

    def add_image_to_folder(self, folder_id: int, image_id: int) -> bool:
        """将图片添加到虚拟文件夹。

        Args:
            folder_id: 文件夹 ID。
            image_id: 图片 ID。

        Returns:
            是否成功。
        """
        with self._lock:
            try:
                self.conn.execute(
                    "INSERT OR IGNORE INTO folder_images (folder_id, image_id) VALUES (?, ?)",
                    (folder_id, image_id),
                )
                self.conn.commit()
                return True
            except sqlite3.Error as exc:
                logger.error("添加图片到虚拟文件夹异常: %s", exc)
                return False

    def remove_image_from_folder(self, folder_id: int, image_id: int) -> bool:
        """从虚拟文件夹移除图片。

        Args:
            folder_id: 文件夹 ID。
            image_id: 图片 ID。

        Returns:
            是否成功。
        """
        with self._lock:
            try:
                self.conn.execute(
                    "DELETE FROM folder_images WHERE folder_id = ? AND image_id = ?",
                    (folder_id, image_id),
                )
                self.conn.commit()
                return True
            except sqlite3.Error as exc:
                logger.error("从虚拟文件夹移除图片异常: %s", exc)
                return False

    def get_folder_images(self, folder_id: int) -> list[ImageRecord]:
        """获取虚拟文件夹中的所有图片。

        Args:
            folder_id: 文件夹 ID。

        Returns:
            图片记录列表。
        """
        try:
            cursor = self.conn.execute(
                """
                SELECT i.* FROM images i
                INNER JOIN folder_images fi ON i.id = fi.image_id
                WHERE fi.folder_id = ?
                ORDER BY i.id
                """,
                (folder_id,),
            )
            rows = cursor.fetchall()
            return [self._row_to_image_record(row) for row in rows]
        except sqlite3.Error as exc:
            logger.error("获取虚拟文件夹图片异常: %s", exc)
            return []

    # ── 扫描历史 ────────────────────────────────────────────

    def insert_scan_history(
        self, path: str, status: str, file_count: int
    ) -> int | None:
        """插入扫描历史记录。

        Args:
            path: 扫描根路径。
            status: 扫描状态。
            file_count: 文件数量。

        Returns:
            记录 ID，失败返回 None。
        """
        scan_time = datetime.now().isoformat()
        with self._lock:
            try:
                cursor = self.conn.execute(
                    "INSERT INTO scan_history (path, scan_time, status, file_count) VALUES (?, ?, ?, ?)",
                    (path, scan_time, status, file_count),
                )
                self.conn.commit()
                return cursor.lastrowid
            except sqlite3.Error as exc:
                logger.error("插入扫描历史异常: %s", exc)
                return None

    def get_scan_history(self, limit: int = 50) -> list[ScanHistory]:
        """获取扫描历史记录。

        Args:
            limit: 返回记录数量上限。

        Returns:
            扫描历史列表。
        """
        try:
            cursor = self.conn.execute(
                "SELECT * FROM scan_history ORDER BY id DESC LIMIT ?", (limit,)
            )
            rows = cursor.fetchall()
            return [
                ScanHistory(
                    id=row["id"],
                    path=row["path"],
                    scan_time=row["scan_time"],
                    status=row["status"],
                    file_count=row["file_count"],
                )
                for row in rows
            ]
        except sqlite3.Error as exc:
            logger.error("获取扫描历史异常: %s", exc)
            return []

    # ── 批量操作 ────────────────────────────────────────────

    def batch_insert_images(self, records: list[ImageRecord]) -> int:
        """批量插入图片记录（使用事务提升性能）。

        Args:
            records: 图片记录列表。

        Returns:
            成功插入的记录数。
        """
        if not records:
            return 0
        inserted = 0
        with self._lock:
            try:
                self.conn.execute("BEGIN")
                for record in records:
                    try:
                        self.conn.execute(
                            """
                            INSERT INTO images (
                                path, filename, file_size, file_hash, modified_time,
                                iso, aperture, shutter_speed, focal_length,
                                lens_model, camera_model, shoot_time,
                                width, height, dominant_color, histogram_type, is_favorite
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                record.path, record.filename, record.file_size,
                                record.file_hash, record.modified_time,
                                record.iso, record.aperture, record.shutter_speed,
                                record.focal_length, record.lens_model,
                                record.camera_model, record.shoot_time,
                                record.width, record.height,
                                record.dominant_color, record.histogram_type,
                                1 if record.is_favorite else 0,
                            ),
                        )
                        inserted += 1
                    except sqlite3.IntegrityError:
                        logger.debug("批量插入跳过(重复): path=%s", record.path)
                self.conn.execute("COMMIT")
                logger.info("批量插入完成: %d/%d", inserted, len(records))
            except sqlite3.Error as exc:
                self.conn.execute("ROLLBACK")
                logger.error("批量插入异常: %s", exc)
        return inserted

    # ── 辅助方法 ────────────────────────────────────────────

    def _row_to_image_record(self, row: sqlite3.Row) -> ImageRecord:
        """将数据库行转换为 ImageRecord 对象。

        Args:
            row: 数据库行。

        Returns:
            ImageRecord 对象。
        """
        return ImageRecord(
            id=row["id"],
            path=row["path"],
            filename=row["filename"],
            file_size=row["file_size"] or 0,
            file_hash=row["file_hash"],
            modified_time=row["modified_time"],
            iso=row["iso"],
            aperture=row["aperture"],
            shutter_speed=row["shutter_speed"],
            focal_length=row["focal_length"],
            lens_model=row["lens_model"],
            camera_model=row["camera_model"],
            shoot_time=row["shoot_time"],
            width=row["width"],
            height=row["height"],
            dominant_color=row["dominant_color"],
            histogram_type=row["histogram_type"],
            mean_saturation=row["mean_saturation"] if "mean_saturation" in row.keys() else None,
            is_favorite=bool(row["is_favorite"]),
        )

    def close(self) -> None:
        """关闭数据库连接。"""
        with self._lock:
            try:
                self.conn.close()
                logger.info("数据库连接已关闭")
            except sqlite3.Error as exc:
                logger.error("关闭数据库连接异常: %s", exc)
