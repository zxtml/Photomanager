"""对话框集合模块。

包含：
- ScanFolderDialog: 文件夹选择对话框
- TagEditorDialog: 标签编辑对话框
- VirtualFolderDialog: 创建/重命名虚拟文件夹对话框
- RelinkReportDialog: 重链报告对话框
- ShowcaseExportDialog: 展示图导出对话框
"""

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.models import Tag


class ScanFolderDialog:
    """文件夹选择对话框（静态封装）。"""

    @staticmethod
    def get_folder(parent: QWidget | None = None) -> str | None:
        """打开文件夹选择对话框。

        Args:
            parent: 父窗口。

        Returns:
            选中的文件夹路径，取消返回 None。
        """
        folder = QFileDialog.getExistingDirectory(
            parent,
            "选择要扫描的文件夹",
            "",
            QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks,
        )
        return folder if folder else None

    @staticmethod
    def get_save_path(
        parent: QWidget | None = None,
        caption: str = "保存文件",
        default_name: str = "showcase.jpg",
    ) -> str | None:
        """打开文件保存对话框。

        Args:
            parent: 父窗口。
            caption: 对话框标题。
            default_name: 默认文件名。

        Returns:
            选中的保存路径，取消返回 None。
        """
        path, _ = QFileDialog.getSaveFileName(
            parent, caption, default_name,
            "JPEG 图片 (*.jpg);;PNG 图片 (*.png);;所有文件 (*)",
        )
        return path if path else None


class TagEditorDialog(QDialog):
    """标签编辑对话框。

    显示所有标签列表（多选），支持新建自定义标签。
    """

    def __init__(
        self,
        all_tags: list[Tag],
        selected_tag_ids: list[int] | None = None,
        parent: Any = None,
    ) -> None:
        """初始化标签编辑对话框。

        Args:
            all_tags: 所有标签列表。
            selected_tag_ids: 当前已选中的标签 ID 列表。
            parent: 父窗口。
        """
        super().__init__(parent)
        self.setWindowTitle("编辑标签")
        self.setMinimumWidth(350)
        self._all_tags = all_tags
        self._selected_tag_ids = set(selected_tag_ids or [])
        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建对话框 UI。"""
        layout = QVBoxLayout(self)

        # 标签列表（复选框模式，直观地勾选/取消）
        layout.addWidget(QLabel("勾选标签（取消勾选即可移除）:"))
        self.tag_list = QListWidget()
        for tag in self._all_tags:
            if tag.id is not None:
                item = QListWidgetItem(tag.name)
                item.setData(Qt.ItemDataRole.UserRole, tag.id)
                item.setCheckState(
                    Qt.CheckState.Checked if tag.id in self._selected_tag_ids
                    else Qt.CheckState.Unchecked
                )
                self.tag_list.addItem(item)
        layout.addWidget(self.tag_list)

        # 新建标签
        new_tag_layout = QHBoxLayout()
        new_tag_layout.addWidget(QLabel("新建标签:"))
        self.new_tag_input = QLineEdit()
        self.new_tag_input.setPlaceholderText("输入新标签名称...")
        new_tag_layout.addWidget(self.new_tag_input)
        layout.addLayout(new_tag_layout)

        # 按钮
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_selected_tag_ids(self) -> list[int]:
        """获取勾选的标签 ID 列表。

        Returns:
            勾选的标签 ID 列表。
        """
        ids: list[int] = []
        for i in range(self.tag_list.count()):
            item = self.tag_list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                tag_id = item.data(Qt.ItemDataRole.UserRole)
                if tag_id is not None:
                    ids.append(tag_id)
        return ids

    def get_new_tag_name(self) -> str:
        """获取新建标签名称。

        Returns:
            新标签名称（可能为空字符串）。
        """
        return self.new_tag_input.text().strip()


class VirtualFolderDialog(QDialog):
    """虚拟文件夹创建/重命名对话框。"""

    def __init__(
        self,
        title: str = "创建虚拟文件夹",
        default_name: str = "",
        parent: Any = None,
    ) -> None:
        """初始化虚拟文件夹对话框。

        Args:
            title: 对话框标题。
            default_name: 默认名称。
            parent: 父窗口。
        """
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(300)
        self._setup_ui(default_name)

    def _setup_ui(self, default_name: str) -> None:
        """构建对话框 UI。"""
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("文件夹名称:"))
        self.name_input = QLineEdit(default_name)
        self.name_input.setPlaceholderText("输入虚拟文件夹名称...")
        layout.addWidget(self.name_input)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_name(self) -> str:
        """获取文件夹名称。

        Returns:
            文件夹名称。
        """
        return self.name_input.text().strip()


class RelinkReportDialog(QDialog):
    """重链报告对话框。

    显示文件重链检测结果：已修复/仍缺失/总数，以及详细记录。
    """

    def __init__(
        self,
        total_checked: int,
        fixed: int,
        still_missing: int,
        errors: list[str],
        fixed_records: list[dict],
        missing_records: list[dict],
        parent: Any = None,
    ) -> None:
        """初始化重链报告对话框。

        Args:
            total_checked: 检查总数。
            fixed: 已修复数。
            still_missing: 仍缺失数。
            errors: 错误信息列表。
            fixed_records: 已修复记录列表。
            missing_records: 仍缺失记录列表。
            parent: 父窗口。
        """
        super().__init__(parent)
        self.setWindowTitle("文件重链报告")
        self.setMinimumSize(600, 400)
        self._setup_ui(
            total_checked, fixed, still_missing, errors,
            fixed_records, missing_records,
        )

    def _setup_ui(
        self,
        total_checked: int,
        fixed: int,
        still_missing: int,
        errors: list[str],
        fixed_records: list[dict],
        missing_records: list[dict],
    ) -> None:
        """构建对话框 UI。"""
        layout = QVBoxLayout(self)

        # 汇总信息
        summary = QLabel(
            f"<b>重链检测结果</b><br><br>"
            f"检查总数: {total_checked}<br>"
            f"<span style='color: green;'>已修复: {fixed}</span><br>"
            f"<span style='color: red;'>仍缺失: {still_missing}</span><br>"
            f"错误: {len(errors)}"
        )
        layout.addWidget(summary)

        # 仍缺失的文件列表
        if missing_records:
            layout.addWidget(QLabel("仍缺失的文件:"))
            missing_table = QTableWidget(len(missing_records), 2)
            missing_table.setHorizontalHeaderLabels(["文件名", "原路径"])
            missing_table.horizontalHeader().setStretchLastSection(True)
            for i, record in enumerate(missing_records):
                path = record.get("path", "")
                filename = path.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
                missing_table.setItem(i, 0, QTableWidgetItem(filename))
                missing_table.setItem(i, 1, QTableWidgetItem(path))
            missing_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            layout.addWidget(missing_table)

        # 错误信息
        if errors:
            layout.addWidget(QLabel("错误信息:"))
            error_text = "\n".join(errors[:20])
            if len(errors) > 20:
                error_text += f"\n... (共 {len(errors)} 条错误)"
            error_label = QLabel(error_text)
            error_label.setWordWrap(True)
            layout.addWidget(error_label)

        # 关闭按钮
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class ShowcaseExportDialog(QDialog):
    """展示图导出对话框。

    选择导出路径和格式选项。
    """

    def __init__(self, image_count: int = 1, parent: Any = None) -> None:
        """初始化展示图导出对话框。

        Args:
            image_count: 要导出的图片数量。
            parent: 父窗口。
        """
        super().__init__(parent)
        self.setWindowTitle("导出展示图")
        self.setMinimumWidth(400)
        self._image_count = image_count
        self._output_dir: str = ""
        self._setup_ui()

    def _setup_ui(self) -> None:
        """构建对话框 UI。"""
        layout = QVBoxLayout(self)

        info_label = QLabel(f"将为 {self._image_count} 张图片生成参数展示图")
        layout.addWidget(info_label)

        # 输出目录选择
        dir_layout = QHBoxLayout()
        dir_layout.addWidget(QLabel("输出目录:"))
        self.dir_input = QLineEdit()
        self.dir_input.setPlaceholderText("选择输出目录...")
        dir_layout.addWidget(self.dir_input)
        browse_btn = QPushButton("浏览...")
        browse_btn.clicked.connect(self._browse_dir)
        dir_layout.addWidget(browse_btn)
        layout.addLayout(dir_layout)

        # 格式选项
        format_group = QWidget()
        format_layout = QVBoxLayout(format_group)
        format_layout.addWidget(QLabel("输出格式:"))
        self.jpeg_radio = QRadioButton("JPEG (推荐)")
        self.jpeg_radio.setChecked(True)
        format_layout.addWidget(self.jpeg_radio)
        self.png_radio = QRadioButton("PNG")
        format_layout.addWidget(self.png_radio)
        layout.addWidget(format_group)

        # 按钮
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_dir(self) -> None:
        """浏览目录选择。"""
        dir_path = QFileDialog.getExistingDirectory(
            self, "选择输出目录", "",
            QFileDialog.Option.ShowDirsOnly,
        )
        if dir_path:
            self.dir_input.setText(dir_path)

    def _on_accept(self) -> None:
        """确认按钮回调。"""
        self._output_dir = self.dir_input.text().strip()
        if not self._output_dir:
            QMessageBox.warning(self, "警告", "请选择输出目录")
            return
        self.accept()

    def get_output_dir(self) -> str:
        """获取输出目录。

        Returns:
            输出目录路径。
        """
        return self._output_dir

    def get_format(self) -> str:
        """获取输出格式。

        Returns:
            格式字符串 ("JPEG" 或 "PNG")。
        """
        return "JPEG" if self.jpeg_radio.isChecked() else "PNG"
