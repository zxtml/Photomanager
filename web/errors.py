"""统一错误处理模块。

提供 JSON 格式的错误响应和异常处理器。
"""

from __future__ import annotations

from typing import Any

from flask import Flask, jsonify


class APIError(Exception):
    """API 错误异常。

    Attributes:
        code: 错误码（非 0）。
        message: 错误描述。
        status_code: HTTP 状态码。
    """

    def __init__(
        self,
        message: str,
        code: int = 1,
        status_code: int = 400,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def ok(data: Any = None, message: str = "ok") -> tuple:
    """成功响应。

    Args:
        data: 响应数据。
        message: 响应消息。

    Returns:
        JSON 响应元组。
    """
    return jsonify({"code": 0, "data": data, "message": message}), 200


def error(message: str, code: int = 1, status_code: int = 400) -> tuple:
    """错误响应。

    Args:
        message: 错误描述。
        code: 错误码。
        status_code: HTTP 状态码。

    Returns:
        JSON 错误响应元组。
    """
    return jsonify({"code": code, "data": None, "message": message}), status_code


def register_error_handlers(app: Flask) -> None:
    """注册全局错误处理器。

    Args:
        app: Flask 应用实例。
    """

    @app.errorhandler(APIError)
    def handle_api_error(e: APIError):
        return jsonify({"code": e.code, "data": None, "message": e.message}), e.status_code

    @app.errorhandler(404)
    def handle_not_found(e):
        return jsonify({"code": 404, "data": None, "message": "资源不存在"}), 404

    @app.errorhandler(500)
    def handle_internal_error(e):
        return jsonify({"code": 500, "data": None, "message": f"服务器内部错误: {e}"}), 500

    @app.errorhandler(Exception)
    def handle_unexpected(e: Exception):
        from utils.logger import get_logger
        logger = get_logger(__name__)
        logger.error("未处理的异常: %s", e, exc_info=True)
        return jsonify({"code": 500, "data": None, "message": f"服务器内部错误: {e}"}), 500
