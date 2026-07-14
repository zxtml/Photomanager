"""高德瓦片下载诊断脚本 — 区分网络问题 vs 瓦片源问题。

测试不同区域的瓦片是否可下载，输出详细的错误类型。
"""

import math
import time
import urllib.request
import urllib.error
from pathlib import Path

TILE_DIR = Path(__file__).parent / "resources" / "web" / "vendor" / "map-tiles"
SUBDOMAINS = ["1", "2", "3", "4"]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def lon_to_x(lon, z):
    return int((lon + 180.0) / 360.0 * (2 ** z))

def lat_to_y(lat, z):
    lr = math.radians(lat)
    return int((1.0 - math.log(math.tan(lr) + 1.0 / math.cos(lr)) / math.pi) / 2.0 * (2 ** z))


def diagnose_tile(z, x, y):
    """诊断单个瓦片下载，返回 (状态, 大小, 错误类型)。"""
    url = f"https://webrd01.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read()
            if len(data) > 100:
                return ("OK", len(data), None)
            else:
                return ("EMPTY", len(data), f"响应过小: {len(data)}字节")
    except urllib.error.HTTPError as e:
        return ("HTTP_ERROR", 0, f"HTTP {e.code} {e.reason}")
    except urllib.error.URLError as e:
        reason = str(e.reason)
        if "getaddrinfo" in reason:
            return ("DNS_FAIL", 0, "DNS解析失败（网络不通）")
        elif "timed out" in reason.lower() or "timeout" in reason.lower():
            return ("TIMEOUT", 0, "连接超时（服务器限速或网络慢）")
        elif "Connection refused" in reason:
            return ("REFUSED", 0, "连接被拒（服务器不可达）")
        else:
            return ("URL_ERROR", 0, reason)
    except Exception as e:
        return ("ERROR", 0, str(e))


def download_tile(z, x, y, retries=2):
    """下载单个瓦片，返回是否成功。"""
    p = TILE_DIR / str(z) / str(x) / f"{y}.png"
    if p.exists() and p.stat().st_size > 0:
        return True
    p.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(retries):
        sub = SUBDOMAINS[(x + y) % 4]
        url = f"https://webrd0{sub}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
            if len(data) > 100:
                p.write_bytes(data)
                return True
        except:
            time.sleep(0.3)
    return False


def run_diagnosis():
    """运行诊断测试。"""
    print("=" * 60, flush=True)
    print("高德瓦片下载诊断", flush=True)
    print("=" * 60, flush=True)

    # 测试不同区域的瓦片
    test_points = [
        ("中国-北京", 8, lon_to_x(116.0, 8), lat_to_y(40.0, 8)),
        ("中国-上海", 8, lon_to_x(121.0, 8), lat_to_y(31.0, 8)),
        ("中国-武汉", 8, lon_to_x(114.0, 8), lat_to_y(30.0, 8)),
        ("中国-乌鲁木齐", 8, lon_to_x(87.0, 8), lat_to_y(43.0, 8)),
        ("中国-海口", 8, lon_to_x(110.0, 8), lat_to_y(20.0, 8)),
        ("欧洲-巴黎", 8, lon_to_x(2.0, 8), lat_to_y(48.0, 8)),
        ("美国-纽约", 8, lon_to_x(-74.0, 8), lat_to_y(40.0, 8)),
        ("日本-东京", 8, lon_to_x(139.0, 8), lat_to_y(35.0, 8)),
        ("澳洲-悉尼", 8, lon_to_x(151.0, 8), lat_to_y(-33.0, 8)),
    ]

    print("\n--- 区域覆盖测试 (zoom 8) ---", flush=True)
    for name, z, x, y in test_points:
        status, size, err = diagnose_tile(z, x, y)
        if status == "OK":
            print(f"  {name:12s} z={z} x={x:3d} y={y:3d} → ✅ {size}字节", flush=True)
        else:
            print(f"  {name:12s} z={z} x={x:3d} y={y:3d} → ❌ {status}: {err}", flush=True)
        time.sleep(0.2)

    # 测试不同子域名
    print("\n--- 子域名测试 (中国-北京 zoom 8) ---", flush=True)
    x, y = lon_to_x(116.0, 8), lat_to_y(40.0, 8)
    for sub in SUBDOMAINS:
        url = f"https://webrd0{sub}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z=8"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = resp.read()
            print(f"  webrd0{sub}: ✅ {len(data)}字节", flush=True)
        except Exception as e:
            print(f"  webrd0{sub}: ❌ {e}", flush=True)
        time.sleep(0.2)

    # 诊断结论
    print("\n--- 诊断结论 ---", flush=True)
    china_ok = all(diagnose_tile(8, lon_to_x(lon, 8), lat_to_y(lat, 8))[0] == "OK"
                   for lon, lat in [(116, 40), (121, 31), (114, 30)])
    if china_ok:
        print("  ✅ 中国区域瓦片可正常下载", flush=True)
        print("  → 可运行 download_tiles_89.py 下载中国区域 zoom 8-9", flush=True)
    else:
        # 检查是否是 DNS 问题
        beijing_status = diagnose_tile(8, lon_to_x(116.0, 8), lat_to_y(40.0, 8))
        if beijing_status[0] == "DNS_FAIL":
            print("  ❌ DNS解析失败 — 网络不通，检查网络连接或代理设置", flush=True)
        elif beijing_status[0] == "TIMEOUT":
            print("  ❌ 连接超时 — 高德服务器限速或网络不稳定", flush=True)
        elif beijing_status[0] == "HTTP_ERROR":
            print(f"  ❌ HTTP错误 — 高德瓦片源问题: {beijing_status[2]}", flush=True)
        else:
            print(f"  ❌ 下载失败 — {beijing_status[0]}: {beijing_status[2]}", flush=True)


def download_china_zoom(z):
    """下载中国区域指定 zoom 级别。"""
    LON_MIN, LON_MAX = 73.0, 135.0
    LAT_MIN, LAT_MAX = 18.0, 54.0

    x_min, x_max = lon_to_x(LON_MIN, z), lon_to_x(LON_MAX, z)
    y_min, y_max = lat_to_y(LAT_MAX, z), lat_to_y(LAT_MIN, z)
    total = (x_max - x_min + 1) * (y_max - y_min + 1)

    print(f"\n下载中国区域 zoom {z}: x=[{x_min},{x_max}] y=[{y_min},{y_max}] 共 {total} 张", flush=True)

    done, ok, fail = 0, 0, 0
    for x in range(x_min, x_max + 1):
        for y in range(y_min, y_max + 1):
            if download_tile(z, x, y):
                ok += 1
            else:
                fail += 1
            done += 1
            if done % 200 == 0:
                print(f"  z{z}: {done}/{total} ok={ok} fail={fail}", flush=True)

    print(f"zoom {z} 完成: {ok}/{total} 成功, {fail} 失败", flush=True)
    return ok, total


if __name__ == "__main__":
    # 第一步：诊断
    run_diagnosis()

    # 第二步：如果中国区域可下载，开始下载 zoom 8-9
    print("\n" + "=" * 60, flush=True)
    print("开始下载中国区域 zoom 8-9...", flush=True)
    print("=" * 60, flush=True)

    for z in [8, 9]:
        download_china_zoom(z)

    # 统计
    total_count = sum(1 for f in TILE_DIR.rglob("*.png") if f.is_file())
    total_size = sum(f.stat().st_size for f in TILE_DIR.rglob("*.png") if f.is_file())
    print(f"\n=== 完成 ===", flush=True)
    print(f"瓦片总数: {total_count} 张", flush=True)
    print(f"总大小: {total_size / 1024 / 1024:.1f} MB", flush=True)
