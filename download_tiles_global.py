"""下载高德地图瓦片 — 全球 zoom 3-8。

瓦片服务器: webrd0{1-4}.is.autonavi.com
全球范围: x=[0, 2^z-1], y=[0, 2^z-1]
已存在的瓦片自动跳过（支持断点续传）。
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
            if len(data) > 100:
                tile_path.write_bytes(data)
                return True
        except Exception:
            time.sleep(0.3)
    return False


def download_zoom(z, workers=16):
    """下载全球指定 zoom 级别的所有瓦片。"""
    n = 2 ** z
    total = n * n
    print(f"zoom {z}: {n}x{n} = {total} 张", flush=True)

    tasks = [(z, x, y) for x in range(n) for y in range(n)]
    done = 0
    ok = 0
    failed = 0
    start_time = time.time()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(download_tile, z, x, y): (x, y) for z, x, y in tasks}
        for future in as_completed(futures):
            done += 1
            if future.result():
                ok += 1
            else:
                failed += 1
            if done % 1000 == 0:
                elapsed = time.time() - start_time
                speed = done / elapsed if elapsed > 0 else 0
                eta = (total - done) / speed if speed > 0 else 0
                print(f"  z{z}: {done}/{total} ok={ok} fail={failed} "
                      f"速度={speed:.0f}/s 预计剩余={eta/60:.1f}分钟", flush=True)

    elapsed = time.time() - start_time
    print(f"zoom {z} 完成: {ok}/{total} 成功, {failed} 失败, 耗时={elapsed/60:.1f}分钟", flush=True)
    return ok, total


if __name__ == "__main__":
    print("=== 下载全球高德瓦片 zoom 3-8 ===", flush=True)
    total_ok = 0
    total_all = 0
    for z in [3, 4, 5, 6, 7, 8]:
        ok, all_count = download_zoom(z)
        total_ok += ok
        total_all += all_count

    # 统计最终大小
    total_size = sum(f.stat().st_size for f in TILE_DIR.rglob("*.png") if f.is_file())
    total_count = sum(1 for f in TILE_DIR.rglob("*.png") if f.is_file())
    print(f"\n=== 全部完成 ===", flush=True)
    print(f"瓦片总数: {total_count} 张", flush=True)
    print(f"总大小: {total_size / 1024 / 1024:.1f} MB", flush=True)
