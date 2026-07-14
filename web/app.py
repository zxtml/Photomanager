"""Flask 应用工厂模块。

创建 Flask 应用，注册所有 API 蓝图，配置静态资源。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import Flask, send_from_directory

from web.errors import register_error_handlers
from web.services.service_hub import ServiceHub
from web.tasks.task_manager import TaskManager
from utils.logger import get_logger

logger = get_logger(__name__)


def create_app(
    service_hub: ServiceHub | None = None,
    task_manager: TaskManager | None = None,
) -> Flask:
    """创建 Flask 应用。

    Args:
        service_hub: 服务注册中心。None 时自动创建。
        task_manager: 任务管理器。None 时自动创建。

    Returns:
        Flask 应用实例。
    """
    # 静态资源目录（Web 前端）
    web_static = str(Path(__file__).parent.parent / "resources" / "web")

    app = Flask(__name__, static_folder=web_static, static_url_path="/static")

    # 注入服务
    if service_hub is None:
        service_hub = ServiceHub()
    if task_manager is None:
        task_manager = TaskManager(service_hub)

    app.config["service_hub"] = service_hub
    app.config["task_manager"] = task_manager

    # 注册 API 蓝图
    from web.api.images import bp as images_bp
    from web.api.tags import bp as tags_bp
    from web.api.folders import bp as folders_bp
    from web.api.scan import bp as scan_bp
    from web.api.classify import bp as classify_bp
    from web.api.showcase import bp as showcase_bp
    from web.api.thumbnails import bp as thumbnails_bp
    from web.api.timeline import bp as timeline_bp
    from web.api.tasks import bp as tasks_bp
    from web.api.settings import bp as settings_bp
    from web.api.geo import bp as geo_bp

    for blueprint in [
        images_bp, tags_bp, folders_bp, scan_bp, classify_bp,
        showcase_bp, thumbnails_bp, timeline_bp, tasks_bp, settings_bp,
        geo_bp,
    ]:
        app.register_blueprint(blueprint)

    # 注册错误处理器
    register_error_handlers(app)

    # 根路由 → 返回 index.html
    @app.route("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    logger.info("Flask 应用创建完成 (static=%s)", web_static)
    return app
