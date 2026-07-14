"""PhotoManager 应用入口。

创建 QApplication，初始化 DatabaseManager，加载预设标签，
初始化 QtAwesome 图标库，创建并显示 MainWindow，执行启动时文件重链检查。
"""

import sys
import os

# PyInstaller GUI 模式（console=False）下 sys.stderr/sys.stdout 会被设为 None
# 先恢复它们以便 faulthandler 和 logging 能正常工作
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")

# 启用 faulthandler，段错误时打印 Python 堆栈（诊断 C 扩展崩溃）
import faulthandler
faulthandler.enable()

# 必须在 PyQt6 之前导入 torch，避免 Windows DLL 冲突
try:
    import torch  # noqa: F401
except ImportError:
    pass

from config import APP_NAME, DB_PATH, ensure_app_data_dir
from database.db_manager import DatabaseManager
from utils.logger import get_logger

logger = get_logger(__name__)


def main() -> int:
    """应用主入口函数。

    启动流程：
    1. 确保应用数据目录存在（~/.photomanager/）
    2. 初始化 DatabaseManager（~/.photomanager/photomanager.db）
    3. 初始化预设标签（TagManager.init_preset_tags）
    4. 创建 QApplication
    5. 初始化 QtAwesome 图标库（失败则回退纯文字）
    6. 创建并显示 MainWindow（内部初始化 ThumbnailCache + WorkersHub + ThemeManager）
    7. 启动事件循环
    8. MainWindow 构造时自动触发 RelinkWorker

    Returns:
        应用退出码。
    """
    logger.info("=== %s 启动 ===", APP_NAME)

    # 1. 确保应用数据目录存在
    ensure_app_data_dir()

    # 2. 初始化数据库
    db_manager = DatabaseManager(DB_PATH)

    # 3. 初始化预设标签
    from core.tag_manager import TagManager

    tag_manager = TagManager(db_manager)
    tag_manager.init_preset_tags()

    # 4. 创建 Qt 应用
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt

    # WebEngine 需要在 QApplication 创建前设置共享 OpenGL 上下文
    try:
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)

    # 5. 初始化 QtAwesome 图标库（失败则回退纯文字导航）
    try:
        import qtawesome as qta
        qta.icon("fa5s.image")  # 预加载测试
        logger.info("QtAwesome 图标库初始化成功")
    except ImportError:
        logger.warning("QtAwesome 未安装，将使用纯文字导航和按钮")
    except Exception as exc:
        logger.warning("QtAwesome 初始化失败: %s，将使用纯文字导航", exc)

    # 6. 创建主窗口（内部初始化 ThumbnailCache + WorkersHub + ThemeManager，并自动触发 RelinkWorker）
    from gui.main_window import MainWindow

    window = MainWindow(db_manager=db_manager)
    window.show()

    # 7. 启动事件循环
    exit_code = app.exec()

    # 8. 清理
    db_manager.close()
    logger.info("=== %s 退出 (code=%d) ===", APP_NAME, exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
