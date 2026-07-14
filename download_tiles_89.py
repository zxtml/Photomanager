"""下载高德地图瓦片 zoom 8-9 中国区域。

瓦片服务器: webrd0{1-4}.is.autonavi.com
中国区域: 经度 73-135°E, 纬度 18-54°N
"""

import math
import os
import time
import urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

TILE_DIR = Path(__file__).parent / "resources" / "web" / "vendor" / "map-tiles"
SUBDOMAINS = ["1", "2", "3", "4"]
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

# 中国区域经纬度
LON_MIN, LON_MAX = 73.0, 135.0
LAT_MIN, LAT_MAX = 18.0, 54.0


def lon_to_x(lon, z):
    return int((lon + 180.0) / 360.0 * (2 ** z))


def lat_to_y(lat, z):
    lat_rad = math.radians(lat)
    return int((1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi) / 2.0 * (2 ** z))


def download_tile(z, x, y, retries=3):
    tile_path = TILE_DIR / str(z) / str(x) / f"{y}.png"
    if tile_path.exists() and tile_path.stat().st_size > 0:
        return True  # 已存在跳过

    tile_path.parent.mkdir(parents=True, exist_ok=True)

    for attempt in range(retries):
        sub = SUBDOMAINS[(x + y) % len(SUBDOMAINS)]
        url = f"https://webrd0{sub}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
            if len(data) > 100:  # 有效瓦片至少 100 字节
                tile_path.write_bytes(data)
                return True
        except Exception:
            time.sleep(0.5)
    return False


def download_zoom(z):
    x_min = lon_to_x(LON_MIN, z)
    x_max = lon_to_x(LON_MAX, z)
    y_min = lat_to_y(LAT_MAX, z)  # 纬度越高 y 越小
    y_max = lat_to_y(LAT_MIN, z)

    total = (x_max - x_min + 1) * (y_max - y_min + 1)
    print(f"zoom {z}: x=[{x_min},{x_max}] y=[{y_min},{y_max}] 共 {total} 张", flush=True)

    tasks = [(z, x, y) for x in range(x_min, x_max + 1) for y in range(y_min, y_max + 1)]
    done = 0
    failed = 0

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(download_tile, z, x, y): (x, y) for z, x, y in tasks}
        for future in as_completed(futures):
            done += 1
            if not future.result():
                failed += 1
            if done % 500 == 0:
                print(f"  进度: {done}/{total} (失败 {failed})", flush=True)

    print(f"zoom {z} 完成: {done - failed}/{total} 成功, {failed} 失败", flush=True)
    return done - failed, total


if __name__ == "__main__":
    import sys
    print("=== 下载高德瓦片 zoom 8-9 (中国区域) ===", flush=True)
    total_ok = 0
    total_all = 0
    for z in [8, 9]:
        ok, all_count = download_zoom(z)
        total_ok += ok
        total_all += all_count

    # 统计最终大小
    total_size = sum(f.stat().st_size for f in TILE_DIR.rglob("*.png") if f.is_file())
    total_count = sum(1 for f in TILE_DIR.rglob("*.png") if f.is_file())
    print(f"\n=== 全部完成 ===")
    print(f"本次下载: {total_ok}/{total_all} 张")
    print(f"瓦片总数: {total_count} 张")
    print(f"总大小: {total_size / 1024 / 1024:.1f} MB")
