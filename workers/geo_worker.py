"""地理编码 Worker 模块。

在后台线程解析图片 GPS 并逆地理编码为行政区域。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import pyqtSignal, QThread

from core.geo_parser import GeoParser
from utils.logger import get_logger

logger = get_logger(__name__)


class GeoWorker(QThread):
    """GPS 解析与逆地理编码后台线程。

    Signals:
        progress(int, str): 进度回调。
        finished(dict): 完成回调。
    """

    progress = pyqtSignal(int, str)
    finished = pyqtSignal(dict)

    def __init__(
        self,
        db_manager: Any,
        image_ids: list[int] | None = None,
    ) -> None:
        super().__init__()
        self._db_manager = db_manager
        self._image_ids = image_ids
        self._cancelled = False
        self._geo_parser = GeoParser()

    def run(self) -> None:
        """执行 GPS 解析与逆地理编码。"""
        try:
            if self._image_ids:
                images = [
                    self._db_manager.get_image_by_id(iid)
                    for iid in self._image_ids
                ]
                images = [img for img in images if img is not None]
            else:
                images = self._db_manager.get_all_images()

            total = len(images)
            if total == 0:
                self.finished.emit({"processed": 0, "geo_found": 0, "total": 0})
                return

            # 批量查询已有 geo_location 记录（image_id → 记录信息）
            existing_geo: dict[int, dict] = {}
            try:
                rows = self._db_manager.conn.execute(
                    "SELECT image_id, country, latitude, longitude FROM geo_locations"
                ).fetchall()
                for r in rows:
                    existing_geo[r[0]] = {
                        "country": r[1], "latitude": r[2], "longitude": r[3],
                    }
            except Exception:
                pass

            # 分三类：跳过的、需补全逆地理编码的、需从EXIF解析的
            skip_ids = set()        # 情况1+3：有记录（有country或无坐标）
            re_geocode = []          # 情况2：有坐标但无country
            need_exif = []           # 情况4：无记录

            for img in images:
                if not img.path or not img.id:
                    continue
                existing = existing_geo.get(img.id)
                if existing:
                    if existing.get("country") or existing.get("latitude") is None:
                        skip_ids.add(img.id)
                    else:
                        re_geocode.append((img, existing))
                else:
                    need_exif.append(img)

            skipped = len(skip_ids)
            total_work = len(re_geocode) + len(need_exif)
            processed = skipped
            geo_found = 0

            self.progress.emit(
                int(processed / total * 100) if total else 100,
                f"跳过{skipped}张，待处理{total_work}张"
            )

            # 情况2: 批量逆地理编码（不读EXIF，用已有坐标）
            if re_geocode:
                # 批量调用 reverse_geocoder
                coords = [(e["latitude"], e["longitude"]) for _, e in re_geocode]
                try:
                    import reverse_geocoder as rg
                    rg_results = rg.search(coords)
                except Exception:
                    rg_results = [None] * len(re_geocode)

                batch_updates = []
                for (img, existing), rg_r in zip(re_geocode, rg_results):
                    if self._cancelled:
                        break
                    if rg_r and rg_r.get("cc"):
                        country_map = {
                            "CN": "中国", "US": "美国", "JP": "日本", "KR": "韩国",
                            "GB": "英国", "FR": "法国", "DE": "德国", "TH": "泰国",
                            "VN": "越南", "SG": "新加坡", "MY": "马来西亚",
                            "AU": "澳大利亚", "CA": "加拿大", "NZ": "新西兰",
                            "CH": "瑞士", "IT": "意大利", "ES": "西班牙",
                            "AE": "阿联酋", "HK": "中国香港", "TW": "中国台湾", "MO": "中国澳门",
                        }
                        country = country_map.get(rg_r["cc"], rg_r["cc"])
                        province = rg_r.get("admin1", "") or None
                        city = rg_r.get("name", "") or None
                        batch_updates.append(
                            (img.id, country, province, city, existing["latitude"], existing["longitude"])
                        )
                        geo_found += 1

                    processed += 1
                    if processed % 50 == 0:
                        self.progress.emit(
                            int(processed / total * 100),
                            f"补全逆地理编码: {processed}/{total}"
                        )

                # 一次性批量写入数据库
                if batch_updates:
                    try:
                        with self._db_manager._lock:
                            self._db_manager.conn.executemany(
                                """INSERT INTO geo_locations (image_id, country, province, city, latitude, longitude, is_manual)
                                   VALUES (?, ?, ?, ?, ?, ?, 0)
                                   ON CONFLICT(image_id) DO UPDATE SET
                                       country=excluded.country, province=excluded.province,
                                       city=excluded.city, latitude=excluded.latitude,
                                       longitude=excluded.longitude""",
                                batch_updates,
                            )
                            self._db_manager.conn.commit()
                    except Exception as exc:
                        logger.error("批量更新地理位置失败: %s", exc)

            # 情况4: 从EXIF解析GPS（逐张处理）
            for img in need_exif:
                if self._cancelled:
                    break

                try:
                    gps = self._geo_parser.parse_gps_from_exif(img.path)
                    if gps:
                        geo_info = self._geo_parser.reverse_geocode(
                            gps["latitude"], gps["longitude"]
                        )
                        self._db_manager.upsert_geo_location(
                            img.id,
                            geo_info.get("country"),
                            geo_info.get("province"),
                            geo_info.get("city"),
                            gps["latitude"],
                            gps["longitude"],
                            is_manual=False,
                        )
                        geo_found += 1
                    else:
                        self._db_manager.upsert_geo_location(
                            img.id, None, None, None, None, None, is_manual=False,
                        )
                except Exception as exc:
                    logger.debug("GPS 解析失败: %s, %s", img.filename, exc)

                processed += 1
                if processed % 10 == 0:
                    self.progress.emit(
                        int(processed / total * 100),
                        f"GPS解析: {processed}/{total} (已找到{geo_found})"
                    )

            self.progress.emit(100, f"完成: 处理{processed}, 找到{geo_found}, 跳过{skipped}")

            self.finished.emit({
                "processed": processed,
                "geo_found": geo_found,
                "skipped": skipped,
                "total": total,
            })
        except Exception as exc:
            logger.error("GPS 解析异常: %s", exc, exc_info=True)
            self.finished.emit({"error": str(exc)})

    def cancel(self) -> None:
        self._cancelled = True
