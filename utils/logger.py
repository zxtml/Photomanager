"""日志配置模块。

配置 Python logging 模块，同时输出到文件（RotatingFileHandler，10MB 轮转，保留 5 份）
和控制台。默认 INFO 级别，可通过环境变量 PHOTOMANAGER_LOG_LEVEL 切换。

提供 get_logger(name) 函数获取已配置的 logger 实例。
"""

import logging
from logging.handlers import RotatingFileHandler

from config import LOG_BACKUP_COUNT, LOG_FILE_PATH, LOG_MAX_BYTES, LOG_LEVEL

# 标记是否已初始化根 logger
_logger_initialized: bool = False


def _init_logger() -> None:
    """初始化根 logger 配置（仅执行一次）。

    文件日志目录创建失败时回退到仅控制台输出，不中断程序。
    """
    global _logger_initialized
    if _logger_initialized:
        return

    # 解析日志级别
    level = getattr(logging, LOG_LEVEL.upper(), logging.INFO)

    # 日志格式
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # 配置根 logger
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # 清除已有 handlers（避免重复添加）
    root_logger.handlers.clear()

    # 文件 handler（轮转）— 目录创建失败时跳过文件日志
    try:
        LOG_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            filename=str(LOG_FILE_PATH),
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
    except OSError:
        pass

    # 控制台 handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    _logger_initialized = True
    # 不再输出初始化日志（避免多进程时刷屏）


def get_logger(name: str) -> logging.Logger:
    """获取已配置的 logger 实例。

    Args:
        name: logger 名称，通常使用 __name__。

    Returns:
        配置好的 Logger 实例。
    """
    _init_logger()
    return logging.getLogger(name)
