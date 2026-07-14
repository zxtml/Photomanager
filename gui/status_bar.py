"""状态栏模块。

文件计数 + 进度条 + 任务状态。
"""

from typing import Any

from PyQt6.QtWidgets import QLabel, QProgressBar, QStatusBar


class StatusBar(QStatusBar):
    """状态栏。

    左侧显示文件总数/已加载数，右侧显示进度条和任务状态。
    """

    def __init__(self, parent: Any = None) -> None:
        """初始化状态栏。

        Args:
            parent: 父 QWidget。
        """
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建状态栏 UI。"""
        # 左侧计数标签
        self.count_label = QLabel("图片: 0")
        self.addWidget(self.count_label)

        # 右侧进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumWidth(200)
        self.progress_bar.setVisible(False)
        self.progress_bar.setTextVisible(True)
        self.addPermanentWidget(self.progress_bar)

        # 右侧状态标签
        self.status_label = QLabel("就绪")
        self.addPermanentWidget(self.status_label)

    def update_progress(self, percent: int, text: str) -> None:
        """更新进度条和状态文字。

        Args:
            percent: 进度百分比 (0-100)。
            text: 状态描述文字。
        """
        if percent < 100:
            self.progress_bar.setVisible(True)
            self.progress_bar.setValue(percent)
        else:
            self.progress_bar.setVisible(False)
        self.status_label.setText(text)

    def update_count(self, total: int, loaded: int = 0) -> None:
        """更新文件计数。

        Args:
            total: 文件总数。
            loaded: 已加载数。
        """
        if loaded > 0:
            self.count_label.setText(f"图片: {loaded}/{total}")
        else:
            self.count_label.setText(f"图片: {total}")

    def set_ready(self) -> None:
        """设置为就绪状态。"""
        self.progress_bar.setVisible(False)
        self.status_label.setText("就绪")
