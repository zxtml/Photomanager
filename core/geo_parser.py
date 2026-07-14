"""GPS 地理位置解析与逆地理编码模块。

从 EXIF 中提取 GPS 坐标，并使用离线 reverse_geocoder 库
将坐标转换为行政区域（国家/省/市）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from utils.logger import get_logger

logger = get_logger(__name__)

# 离线逆地理编码器（延迟初始化）
_rg = None


def _get_reverse_geocoder():
    """延迟初始化 reverse_geocoder（首次调用加载~50MB数据库）。"""
    global _rg
    if _rg is None:
        try:
            import reverse_geocoder as rg_mod
            # 预加载数据库（触发一次搜索来初始化）
            rg_mod.search((0.0, 0.0))
            _rg = rg_mod
            logger.info("reverse_geocoder 离线数据库已加载")
        except ImportError:
            logger.warning("reverse_geocoder 未安装，逆地理编码不可用")
            return None
        except Exception as exc:
            logger.warning("reverse_geocoder 初始化失败: %s", exc)
            return None
    return _rg


class GeoParser:
    """GPS 解析与逆地理编码器。"""

    def parse_gps_from_exif(self, file_path: str | Path) -> dict[str, Any] | None:
        """从图片 EXIF 中提取 GPS 坐标。

        Args:
            file_path: 图片文件路径。

        Returns:
            {"latitude": float, "longitude": float} 或 None。
        """
        path_str = str(file_path)

        # 优先用 ExifRead
        result = self._parse_with_exifread(path_str)
        if result:
            return result

        # 回退 Pillow
        return self._parse_with_pillow(path_str)

    def _parse_with_exifread(self, path: str) -> dict[str, Any] | None:
        """使用 ExifRead 提取 GPS。"""
        try:
            import exifread

            with open(path, "rb") as f:
                tags = exifread.process_file(f, details=False, strict=False)

            lat = self._get_gps_coord(tags, "GPS GPSLatitude", "GPS GPSLatitudeRef")
            lon = self._get_gps_coord(tags, "GPS GPSLongitude", "GPS GPSLongitudeRef")

            if lat is not None and lon is not None:
                return {"latitude": lat, "longitude": lon}
        except ImportError:
            pass
        except Exception as exc:
            logger.debug("ExifRead GPS 解析失败: %s, %s", path, exc)

        return None

    def _parse_with_pillow(self, path: str) -> dict[str, Any] | None:
        """使用 Pillow getexif() 提取 GPS。"""
        try:
            from PIL import Image
            from PIL.ExifTags import GPSTAGS

            with Image.open(path) as img:
                exif = img.getexif()
                if not exif:
                    return None

                gps_ifd = exif.get_ifd(0x8825)  # GPS IFD tag
                if not gps_ifd:
                    return None

                # 转换 tag ID → 名称
                gps_data = {}
                for tag_id, value in gps_ifd.items():
                    name = GPSTAGS.get(tag_id, str(tag_id))
                    gps_data[name] = value

                lat = self._convert_to_degrees(
                    gps_data.get("GPSLatitude"),
                    gps_data.get("GPSLatitudeRef"),
                )
                lon = self._convert_to_degrees(
                    gps_data.get("GPSLongitude"),
                    gps_data.get("GPSLongitudeRef"),
                )

                if lat is not None and lon is not None:
                    return {"latitude": lat, "longitude": lon}
        except Exception as exc:
            logger.debug("Pillow GPS 解析失败: %s, %s", path, exc)

        return None

    def _get_gps_coord(
        self, tags: dict, coord_key: str, ref_key: str
    ) -> float | None:
        """从 ExifRead 标签中解析 GPS 坐标。"""
        if coord_key not in tags:
            return None

        try:
            coord_str = str(tags[coord_key])
            # 格式: [D, M, S] 如 "[30, 15, 1234567890/100000000]"
            parts = coord_str.strip("[]").split(",")
            if len(parts) != 3:
                return None

            degrees = float(parts[0].strip())
            minutes = float(parts[1].strip())

            # 秒可能是分数
            sec_str = parts[2].strip()
            if "/" in sec_str:
                num, den = sec_str.split("/")
                seconds = float(num) / float(den) if float(den) != 0 else 0
            else:
                seconds = float(sec_str)

            decimal = degrees + minutes / 60 + seconds / 3600

            # 方向参考
            ref = str(tags.get(ref_key, "N")).strip()
            if ref in ("S", "W"):
                decimal = -decimal

            return decimal
        except (ValueError, ZeroDivisionError, IndexError):
            return None

    def _convert_to_degrees(self, value: Any, ref: Any) -> float | None:
        """将 Pillow GPS 坐标元组转换为十进制度数。"""
        if value is None:
            return None
        try:
            if isinstance(value, tuple) and len(value) == 3:
                d = float(value[0])
                m = float(value[1])
                s = float(value[2])
                decimal = d + m / 60 + s / 3600
            else:
                decimal = float(value)

            if ref and str(ref).strip() in ("S", "W"):
                decimal = -decimal

            return decimal
        except (ValueError, TypeError, ZeroDivisionError):
            return None

    def reverse_geocode(self, lat: float, lon: float) -> dict[str, str | None]:
        """离线逆地理编码。

        将经纬度转换为国家/省/城市。

        Args:
            lat: 纬度。
            lon: 经度。

        Returns:
            {"country": ..., "province": ..., "city": ...}
        """
        rg = _get_reverse_geocoder()
        if rg is None:
            return {"country": None, "province": None, "city": None}

        try:
            result = rg.search((lat, lon))
            if result and len(result) > 0:
                r = result[0]
                # reverse_geocoder 返回字段: name, admin1, admin2, cc
                country_code = r.get("cc", "")
                province = r.get("admin1", "")
                city = r.get("name", "")

                # 国家代码 → 中文名（常见国家）
                country_map = {
                    "CN": "中国", "US": "美国", "JP": "日本", "KR": "韩国",
                    "GB": "英国", "FR": "法国", "DE": "德国", "IT": "意大利",
                    "ES": "西班牙", "CA": "加拿大", "AU": "澳大利亚", "RU": "俄罗斯",
                    "IN": "印度", "TH": "泰国", "VN": "越南", "SG": "新加坡",
                    "MY": "马来西亚", "ID": "印度尼西亚", "PH": "菲律宾",
                    "NZ": "新西兰", "CH": "瑞士", "NL": "荷兰", "BE": "比利时",
                    "AT": "奥地利", "SE": "瑞典", "NO": "挪威", "DK": "丹麦",
                    "FI": "芬兰", "PL": "波兰", "TR": "土耳其", "EG": "埃及",
                    "BR": "巴西", "AR": "阿根廷", "MX": "墨西哥", "ZA": "南非",
                    "AE": "阿联酋", "SA": "沙特", "HK": "中国香港", "TW": "中国台湾",
                    "MO": "中国澳门",
                }
                country = country_map.get(country_code, country_code or None)

                return {
                    "country": country,
                    "province": province or None,
                    "city": city or None,
                }
        except Exception as exc:
            logger.debug("逆地理编码失败: %s, %s, %s", lat, lon, exc)

        return {"country": None, "province": None, "city": None}

    def geocode_by_name(self, place_name: str) -> dict[str, Any] | None:
        """通过地名搜索经纬度（在线 Nominatim API）。

        Args:
            place_name: 地名（如"北京市"）。

        Returns:
            {"latitude": float, "longitude": float, "country": ..., "province": ..., "city": ...}
            或 None。
        """
        try:
            import json
            import urllib.parse
            import urllib.request

            url = (
                "https://nominatim.openstreetmap.org/search?"
                + urllib.parse.urlencode({
                    "q": place_name,
                    "format": "json",
                    "limit": 1,
                    "addressdetails": 1,
                })
            )
            req = urllib.request.Request(url, headers={"User-Agent": "PhotoManager/1.4"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())

            if data and len(data) > 0:
                item = data[0]
                lat = float(item["lat"])
                lon = float(item["lon"])
                addr = item.get("address", {})

                country = addr.get("country", None)
                province = (
                    addr.get("state", "")
                    or addr.get("region", "")
                    or addr.get("province", "")
                    or None
                )
                city = (
                    addr.get("city", "")
                    or addr.get("town", "")
                    or addr.get("county", "")
                    or addr.get("village", "")
                    or None
                )

                return {
                    "latitude": lat,
                    "longitude": lon,
                    "country": country,
                    "province": province,
                    "city": city,
                }
        except Exception as exc:
            logger.warning("地名搜索失败: %s, %s", place_name, exc)

        return None
