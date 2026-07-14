"""模型依赖安装对话框。

检测缺失的自动打标模型依赖，提供一键安装功能。
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QLabel, QMessageBox,
    QProgressBar, QPushButton, QTextEdit, QVBoxLayout,
)
from utils.logger import get_logger

logger = get_logger(__name__)

# 依赖包列表: (包名, 安装命令, 说明, 是否必须)
# 所有 pip install 命令使用国内镜像（阿里云）
_PIP_MIRROR = "-i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com"
import os as _os
_clip_path = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "clip-main")
MODEL_DEPENDENCIES = [
    ("torch", f"pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu",
     "PyTorch CPU版（YOLOv8+CLIP 依赖）", True),
    ("ultralytics", f"pip install ultralytics {_PIP_MIRROR}",
     "YOLOv8 目标检测", True),
    ("clip", f"pip install \"{_clip_path}\" {_PIP_MIRROR}" if _os.path.exists(_clip_path) else f"pip install git+https://github.com/openai/CLIP.git {_PIP_MIRROR}",
     "OpenAI CLIP 零样本分类（可选，缺失不影响其他打标层）", False),
    ("mediapipe", f"pip install mediapipe {_PIP_MIRROR}",
     "MediaPipe 人脸检测", False),
    ("sep", f"pip install sep {_PIP_MIRROR}",
     "SEP 天文星点提取", False),
]


def check_missing_dependencies() -> list[tuple[str, str, str, bool]]:
    """检查缺失的依赖包。

    实际导入检查，但 DLL 错误不重复弹窗（已安装但加载失败的不再要求安装）。

    Returns:
        缺失包列表 [(包名, 安装命令, 说明, 是否必须), ...]
    """
    import importlib.util
    missing = []
    for pkg_name, cmd, desc, required in MODEL_DEPENDENCIES:
        spec = importlib.util.find_spec(pkg_name)
        if spec is None:
            # 包完全没安装
            missing.append((pkg_name, cmd, desc, required))
        # 包已安装（find_spec 找到了），即使 DLL 加载失败也不重复弹窗
    return missing


class InstallWorker(QThread):
    """后台安装 Worker。"""
    progress = pyqtSignal(str)
    finished_install = pyqtSignal(bool, str)

    def __init__(self, commands: list[str]) -> None:
        super().__init__()
        self._commands = commands
        self._cancelled = False

    def run(self) -> None:
        all_output = ""
        success = True
        for i, cmd in enumerate(self._commands):
            if self._cancelled:
                break
            pkg_name = cmd.split("install")[-1].split("--")[0].strip().split()[0] if "install" in cmd else cmd
            self.progress.emit(f"[{i+1}/{len(self._commands)}] 正在安装: {pkg_name}...")
            try:
                result = subprocess.run(
                    cmd, shell=True, capture_output=True, text=True, timeout=600
                )
                output = result.stdout + result.stderr
                all_output += output
                if result.returncode != 0:
                    success = False
                    self.progress.emit(f"  安装失败: {pkg_name}\n{output[-200:]}")
                else:
                    self.progress.emit(f"  {pkg_name} 安装成功")
            except subprocess.TimeoutExpired:
                success = False
                self.progress.emit(f"  安装超时: {pkg_name}")
            except Exception as exc:
                success = False
                self.progress.emit(f"  安装异常: {exc}")

        if not self._cancelled:
            msg = "全部安装完成" if success else "部分安装失败，请查看日志"
            self.finished_install.emit(success, msg)

    def cancel(self) -> None:
        self._cancelled = True


class ModelInstallDialog(QDialog):
    """模型依赖安装对话框。"""

    def __init__(self, missing: list[tuple[str, str, str, bool]], parent: Any = None) -> None:
        super().__init__(parent)
        self._missing = missing
        self._worker = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        self.setWindowTitle("自动打标模型依赖安装")
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)

        # 说明
        has_required = any(m[3] for m in self._missing)
        label_text = "自动打标功能需要以下模型依赖库。\n"
        if has_required:
            label_text += "标注 * 的为必须安装，否则自动打标无法工作。\n"
        label_text += "\n是否现在安装？"
        layout.addWidget(QLabel(label_text))

        # 依赖列表
        for pkg_name, cmd, desc, required in self._missing:
            mark = " *" if required else ""
            cb = QCheckBox(f"{desc}{mark}  ({pkg_name})")
            cb.setChecked(True)
            cb.setProperty("cmd", cmd)
            layout.addWidget(cb)

        # 进度条
        self._progress_bar = QProgressBar()
        self._progress_bar.setVisible(False)
        layout.addWidget(self._progress_bar)

        # 日志输出
        self._log_output = QTextEdit()
        self._log_output.setReadOnly(True)
        self._log_output.setMaximumHeight(150)
        self._log_output.setVisible(False)
        layout.addWidget(self._log_output)

        # 按钮
        self._install_btn = QPushButton("立即安装")
        self._install_btn.clicked.connect(self._on_install)
        layout.addWidget(self._install_btn)

        self._cancel_btn = QPushButton("跳过（自动打标将降级运行）")
        self._cancel_btn.clicked.connect(self.reject)
        layout.addWidget(self._cancel_btn)

    def _on_install(self) -> None:
        """开始安装。"""
        commands = []
        for i in range(self.layout().count()):
            widget = self.layout().itemAt(i).widget()
            if isinstance(widget, QCheckBox) and widget.isChecked():
                cmd = widget.property("cmd")
                if cmd:
                    commands.append(cmd)

        if not commands:
            self.reject()
            return

        # 切换到安装中状态
        self._install_btn.setEnabled(False)
        self._progress_bar.setVisible(True)
        self._progress_bar.setRange(0, len(commands))
        self._progress_bar.setValue(0)
        self._log_output.setVisible(True)
        self._cancel_btn.setText("取消安装")

        self._worker = InstallWorker(commands)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_install.connect(self._on_finished)
        self._worker.start()

    def _on_progress(self, msg: str) -> None:
        """安装进度回调。"""
        self._log_output.append(msg)
        val = self._progress_bar.value()
        if "安装成功" in msg or "安装失败" in msg or "安装超时" in msg or "安装异常" in msg:
            self._progress_bar.setValue(val + 1)

    def _on_finished(self, success: bool, msg: str) -> None:
        """安装完成回调。"""
        self._log_output.append(f"\n{msg}")
        self._progress_bar.setValue(self._progress_bar.maximum())
        self._cancel_btn.setText("关闭")

        if success:
            QMessageBox.information(
                self, "安装完成",
                "模型依赖安装完成！\n请重启程序使模型生效。"
            )
            self.accept()
        else:
            QMessageBox.warning(
                self, "安装结果",
                f"{msg}\n\n部分依赖可能未安装成功。\n自动打标将以降级模式运行。"
            )
            self.accept()
