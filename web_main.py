"""PhotoManager Web 版入口。

为无 GUI 的 Linux NAS 设备提供基于 Flask 的 Web 管理界面。
不导入任何 PyQt6 模块。

用法:
    python web_main.py                          # 默认 0.0.0.0:8000
    python web_main.py --host 0.0.0.0 --port 8000
    python web_main.py --debug                  # 开发模式
    python web_main.py --data-dir /opt/pm-data  # 自定义数据目录
"""

from __future__ import annotations

# 必须在所有其他导入之前加载 torch DLL，避免 Windows DLL 冲突
try:
    import torch  # noqa: F401
except ImportError:
    pass

import argparse
import os
import signal
import sys
from pathlib import Path

# 确保项目根目录在 sys.path 中
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import APP_NAME, APP_DATA_DIR, DB_PATH, ensure_app_data_dir
from utils.logger import get_logger

logger = get_logger(__name__)


def main() -> int:
    """Web 版主入口函数。"""
    parser = argparse.ArgumentParser(description=f"{APP_NAME} Web 服务")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址（默认 0.0.0.0）")
    parser.add_argument("--port", type=int, default=8000, help="监听端口（默认 8000）")
    parser.add_argument("--debug", action="store_true", help="开发调试模式")
    parser.add_argument("--data-dir", default=None, help="自定义数据目录")
    parser.add_argument("--open-browser", action="store_true", help="启动后打开浏览器")
    args = parser.parse_args()

    # 自定义数据目录
    if args.data_dir:
        import config
        config.APP_DATA_DIR = Path(args.data_dir)
        config.DB_PATH = config.APP_DATA_DIR / config.DB_NAME
        config.THUMBNAIL_DIR = config.APP_DATA_DIR / config.THUMBNAIL_DIR_NAME
        config.LOG_FILE_PATH = config.APP_DATA_DIR / config.LOG_FILE_NAME

    logger.info("=== %s Web 服务启动 ===", APP_NAME)

    # 确保数据目录
    ensure_app_data_dir()

    # 创建 Flask 应用
    from web.app import create_app
    from web.services.service_hub import ServiceHub
    from web.tasks.task_manager import TaskManager

    service_hub = ServiceHub()
    task_manager = TaskManager(service_hub)
    app = create_app(service_hub, task_manager)

    # 信号处理：优雅关闭
    def shutdown(signum, frame):
        logger.info("收到关闭信号，正在清理...")
        task_manager.shutdown()
        service_hub.close()
        logger.info("=== %s Web 服务已停止 ===", APP_NAME)
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    # 打印启动信息
    image_count = service_hub.db_manager.get_image_count()
    cache_count = service_hub.thumb_cache.get_cache_count()
    print(f"\n{'=' * 50}")
    print(f"  {APP_NAME} Web 服务 v3.1")
    print(f"  作者: ZXTML")
    print(f"{'=' * 50}")
    print(f"  访问地址: http://{args.host}:{args.port}")
    print(f"  数据目录: {APP_DATA_DIR}")
    print(f"  图片数量: {image_count}")
    print(f"  缩略图缓存: {cache_count} 张")
    print(f"  调试模式: {'是' if args.debug else '否'}")
    print(f"{'=' * 50}\n")

    # 可选：打开浏览器
    if args.open_browser:
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{args.port}")

    # 启动服务
    if args.debug:
        app.run(host=args.host, port=args.port, debug=True)
    else:
        try:
            from waitress import serve
            logger.info("使用 waitress 生产服务器")
            serve(app, host=args.host, port=args.port, threads=8)
        except ImportError:
            logger.warning("waitress 未安装，使用 Flask 开发服务器")
            app.run(host=args.host, port=args.port, debug=False)

    return 0


if __name__ == "__main__":
    sys.exit(main())
