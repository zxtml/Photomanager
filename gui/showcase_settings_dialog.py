"""展示图设置对话框模块。

ShowcaseSettingsDialog：单张图片展示图生成配置对话框，
提供画布比例、分辨率、背景类型/颜色/图片、字体、输出格式等配置，
支持底部模式和覆盖模式两种生成方式，底部模式支持 Logo，
覆盖模式支持文字位置和透明度调整，支持自定义字体上传。
支持预览和生成操作。

信号：
    showcase_generated(str): 展示图生成完成（发射输出路径）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from config import (
    OVERLAY_POSITIONS,
    SHOWCASE_ASPECT_RATIOS,
    SHOWCASE_DEFAULT_OVERLAY_POSITION,
    SHOWCASE_RESOLUTIONS,
)
from core.showcase_config import ShowcaseConfig
from core.showcase_generator import ShowcaseGenerator
from database.models import ImageRecord
from utils.logger import get_logger

logger = get_logger(__name__)


class ShowcaseSettingsDialog(QDialog):
    """展示图设置对话框。

    提供单张图片的展示图生成配置界面，包括：
    - 画布比例和分辨率选择
    - 背景类型（纯色/图片）及对应配置
    - 生成模式（底部模式/覆盖模式）
    - 底部模式：品牌 Logo 复选框 + 文件选择
    - 覆盖模式：文字位置下拉框 + 透明度滑块
    - 字体族选择 + 自定义字体上传
    - 输出格式（JPEG/PNG）选择
    - 保存路径选择
    - 预览和生成按钮

    Attributes:
        image: 待生成展示图的图片记录。
        settings_mgr: SettingsManager 实例（用于加载默认配置）。
        generator: ShowcaseGenerator 实例。
    """

    showcase_generated = pyqtSignal(str)

    def __init__(
        self,
        image: ImageRecord,
        settings_mgr: Any = None,
        parent: Any = None,
    ) -> None:
        """初始化展示图设置对话框。

        Args:
            image: 待生成展示图的图片记录。
            settings_mgr: SettingsManager 实例（用于加载默认配置）。
            parent: 父 QWidget。
        """
        super().__init__(parent)
        self.image = image
        self.settings_mgr = settings_mgr
        self.generator = ShowcaseGenerator()
        self._preview_path: str = ""

        self._setup_ui()
        self._load_defaults()

    def _setup_ui(self) -> None:
        """构建对话框 UI。"""
        self.setWindowTitle("展示图设置")
        self.setMinimumSize(560, 600)
        self.resize(560, 700)

        # 主布局
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # 滚动区域包裹所有内容
        from PyQt6.QtWidgets import QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        # 内容容器
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(12)

        # ── 画布配置区 ──
        canvas_group = QGroupBox("画布配置")
        canvas_form = QFormLayout(canvas_group)

        self.aspect_combo = QComboBox()
        self.aspect_combo.addItems(SHOWCASE_ASPECT_RATIOS)
        canvas_form.addRow("画布比例:", self.aspect_combo)

        self.resolution_combo = QComboBox()
        canvas_form.addRow("分辨率:", self.resolution_combo)

        self.aspect_combo.currentTextChanged.connect(self._on_aspect_changed)
        layout.addWidget(canvas_group)

        # ── 生成模式区 ──
        mode_group = QGroupBox("生成模式")
        mode_layout = QHBoxLayout(mode_group)

        self.bottom_mode_radio = QRadioButton("底部模式")
        self.overlay_mode_radio = QRadioButton("覆盖模式")
        self.mode_button_group = QButtonGroup(self)
        self.mode_button_group.addButton(self.bottom_mode_radio)
        self.mode_button_group.addButton(self.overlay_mode_radio)
        self.bottom_mode_radio.setChecked(True)

        mode_layout.addWidget(self.bottom_mode_radio)
        mode_layout.addWidget(self.overlay_mode_radio)
        mode_layout.addStretch()
        layout.addWidget(mode_group)

        # ── 覆盖模式配置区（仅覆盖模式时显示） ──
        self.overlay_group = QGroupBox("覆盖模式设置")
        overlay_form = QFormLayout(self.overlay_group)

        # 文字位置：距底部百分比滑块
        self.overlay_pos_slider = QSlider(Qt.Orientation.Horizontal)
        self.overlay_pos_slider.setRange(0, 100)
        self.overlay_pos_slider.setValue(5)
        self.overlay_pos_label = QLabel("5%")
        self.overlay_pos_slider.valueChanged.connect(
            lambda v: self.overlay_pos_label.setText(f"{v}%")
        )
        pos_row = QHBoxLayout()
        pos_row.addWidget(self.overlay_pos_slider)
        pos_row.addWidget(self.overlay_pos_label)
        pos_widget = QWidget()
        pos_widget.setLayout(pos_row)
        overlay_form.addRow("距底部位置:", pos_widget)

        # 文字大小
        self.overlay_text_size_spin = QSpinBox()
        self.overlay_text_size_spin.setRange(0, 200)
        self.overlay_text_size_spin.setValue(0)
        self.overlay_text_size_spin.setSpecialValueText("自适应")
        self.overlay_text_size_spin.setSuffix(" px")
        overlay_form.addRow("文字大小:", self.overlay_text_size_spin)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(60)
        self.opacity_label = QLabel("60%")
        self.opacity_slider.valueChanged.connect(
            lambda v: self.opacity_label.setText(f"{v}%")
        )
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(self.opacity_slider)
        opacity_row.addWidget(self.opacity_label)
        opacity_widget = QWidget()
        opacity_widget.setLayout(opacity_row)
        overlay_form.addRow("背景透明度:", opacity_widget)

        self.overlay_text_color_combo = QComboBox()
        self.overlay_text_color_combo.addItem("白色", "white")
        self.overlay_text_color_combo.addItem("黑色", "black")
        overlay_form.addRow("文字颜色:", self.overlay_text_color_combo)

        # 参数内容选择
        params_widget = QWidget()
        params_layout = QHBoxLayout(params_widget)
        self.param_checks: dict[str, QCheckBox] = {}
        param_labels = [
            ("iso", "ISO"), ("aperture", "光圈"), ("shutter_speed", "快门"),
            ("focal_length", "焦段"), ("lens_model", "镜头"), ("camera_model", "相机"),
        ]
        for key, label in param_labels:
            cb = QCheckBox(label)
            cb.setChecked(True)
            self.param_checks[key] = cb
            params_layout.addWidget(cb)
        overlay_form.addRow("显示参数:", params_widget)

        self.overlay_group.setVisible(False)
        layout.addWidget(self.overlay_group)

        # ── 底部模式 Logo 配置区（仅底部模式时显示） ──
        self.logo_group = QGroupBox("品牌 Logo")
        logo_layout = QVBoxLayout(self.logo_group)

        self.logo_check = QCheckBox("启用 Logo")
        self.logo_check.toggled.connect(self._on_logo_check_changed)
        logo_layout.addWidget(self.logo_check)

        logo_form = QFormLayout()
        self.logo_path_edit = QLineEdit()
        self.logo_path_edit.setPlaceholderText("选择 Logo 图片文件...")
        self.logo_browse_btn = QPushButton("浏览...")
        self.logo_browse_btn.clicked.connect(self._on_pick_logo)
        logo_row = QHBoxLayout()
        logo_row.addWidget(self.logo_path_edit)
        logo_row.addWidget(self.logo_browse_btn)
        logo_widget = QWidget()
        logo_widget.setLayout(logo_row)
        logo_form.addRow("Logo 文件:", logo_widget)
        logo_layout.addLayout(logo_form)

        self.logo_path_edit.setEnabled(False)
        self.logo_browse_btn.setEnabled(False)
        layout.addWidget(self.logo_group)

        # 模式切换信号
        self.bottom_mode_radio.toggled.connect(self._on_mode_changed)
        self._on_mode_changed()

        # ── 背景配置区 ──
        bg_group = QGroupBox("背景设置")
        bg_layout = QVBoxLayout(bg_group)

        # 背景类型单选
        bg_type_layout = QHBoxLayout()
        self.color_radio = QRadioButton("纯色背景")
        self.image_radio = QRadioButton("图片背景")
        self.bg_button_group = QButtonGroup(self)
        self.bg_button_group.addButton(self.color_radio)
        self.bg_button_group.addButton(self.image_radio)
        self.color_radio.setChecked(True)
        bg_type_layout.addWidget(self.color_radio)
        bg_type_layout.addWidget(self.image_radio)
        bg_type_layout.addStretch()
        bg_layout.addLayout(bg_type_layout)

        # 纯色背景选择
        color_form = QFormLayout()
        self.bg_color_edit = QLineEdit("#f5f0e6")
        self.bg_color_btn = QPushButton("选择颜色")
        self.bg_color_btn.clicked.connect(self._on_pick_color)
        color_row = QHBoxLayout()
        color_row.addWidget(self.bg_color_edit)
        color_row.addWidget(self.bg_color_btn)
        color_widget = QWidget()
        color_widget.setLayout(color_row)
        color_form.addRow("背景颜色:", color_widget)
        bg_layout.addLayout(color_form)

        # 图片背景选择
        image_form = QFormLayout()
        self.bg_image_edit = QLineEdit()
        self.bg_image_btn = QPushButton("浏览...")
        self.bg_image_btn.clicked.connect(self._on_pick_bg_image)
        image_row = QHBoxLayout()
        image_row.addWidget(self.bg_image_edit)
        image_row.addWidget(self.bg_image_btn)
        image_widget = QWidget()
        image_widget.setLayout(image_row)
        image_form.addRow("背景图片:", image_widget)
        bg_layout.addLayout(image_form)

        # 切换时启用/禁用控件
        self.color_radio.toggled.connect(self._on_bg_type_changed)
        self._on_bg_type_changed()

        layout.addWidget(bg_group)

        # ── 字体与格式区 ──
        font_group = QGroupBox("字体与格式")
        font_form = QFormLayout(font_group)

        self.font_combo = QComboBox()
        self.font_combo.addItems(["Microsoft YaHei", "SimHei", "SimSun", "Arial"])
        font_form.addRow("字体:", self.font_combo)

        # 自定义字体上传
        self.font_path_edit = QLineEdit()
        self.font_path_edit.setPlaceholderText("可选：上传自定义字体文件...")
        self.font_browse_btn = QPushButton("上传字体")
        self.font_browse_btn.clicked.connect(self._on_pick_font)
        font_row = QHBoxLayout()
        font_row.addWidget(self.font_path_edit)
        font_row.addWidget(self.font_browse_btn)
        font_widget = QWidget()
        font_widget.setLayout(font_row)
        font_form.addRow("自定义字体:", font_widget)

        self.format_combo = QComboBox()
        self.format_combo.addItems(["JPEG", "PNG"])
        font_form.addRow("输出格式:", self.format_combo)

        layout.addWidget(font_group)

        # ── 输出路径区 ──
        output_group = QGroupBox("输出路径")
        output_layout = QHBoxLayout(output_group)

        self.output_edit = QLineEdit()
        stem = Path(self.image.filename).stem
        self.output_edit.setText(f"showcase_{stem}.jpg")
        output_layout.addWidget(self.output_edit)

        self.browse_btn = QPushButton("浏览...")
        self.browse_btn.clicked.connect(self._on_pick_output)
        output_layout.addWidget(self.browse_btn)

        layout.addWidget(output_group)

        # ── 预览区 ──
        preview_group = QGroupBox("预览")
        preview_layout = QVBoxLayout(preview_group)

        self.preview_label = QLabel()
        self.preview_label.setObjectName("ShowcasePreview")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setMinimumHeight(200)
        self.preview_label.setText("点击「预览」按钮查看效果")
        preview_layout.addWidget(self.preview_label)

        layout.addWidget(preview_group)

        # ── 按钮区 ──
        btn_layout = QHBoxLayout()

        self.preview_btn = QPushButton("预览")
        self.preview_btn.clicked.connect(self._on_preview)
        btn_layout.addWidget(self.preview_btn)

        btn_layout.addStretch()

        self.generate_btn = QPushButton("生成")
        self.generate_btn.clicked.connect(self._on_generate)
        btn_layout.addWidget(self.generate_btn)

        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.cancel_btn)

        layout.addLayout(btn_layout)

        # 将内容容器设为滚动区域的 widget
        scroll.setWidget(content)
        main_layout.addWidget(scroll)

    def _load_defaults(self) -> None:
        """从 SettingsManager 加载默认配置。"""
        if self.settings_mgr is not None:
            try:
                config = self.settings_mgr.get_showcase_config()
                self.aspect_combo.setCurrentText(config.aspect_ratio)
                self._update_resolutions(config.aspect_ratio)
                self.resolution_combo.setCurrentText(config.resolution)
                self.bg_color_edit.setText(config.bg_color)
                self.font_combo.setCurrentText(config.font_family)
                self.format_combo.setCurrentText(config.output_format)

                # 加载新增字段
                if config.mode == "overlay":
                    self.overlay_mode_radio.setChecked(True)
                else:
                    self.bottom_mode_radio.setChecked(True)

                # 距底部位置百分比
                self.overlay_pos_slider.setValue(config.overlay_bottom_percent)

                # 文字大小
                self.overlay_text_size_spin.setValue(config.overlay_text_size)

                self.opacity_slider.setValue(config.overlay_opacity)

                # 文字颜色
                text_color_idx = 0 if config.overlay_text_color == "white" else 1
                self.overlay_text_color_combo.setCurrentIndex(text_color_idx)

                # 参数选择
                for key, cb in self.param_checks.items():
                    cb.setChecked(key in config.overlay_params)

                self.logo_check.setChecked(config.logo_enabled)
                if config.logo_path:
                    self.logo_path_edit.setText(config.logo_path)

                if config.font_path:
                    self.font_path_edit.setText(config.font_path)
            except Exception as exc:
                logger.warning("加载默认配置失败: %s", exc)
                self._update_resolutions(SHOWCASE_ASPECT_RATIOS[0])
        else:
            self._update_resolutions(SHOWCASE_ASPECT_RATIOS[0])

    def _on_aspect_changed(self, aspect: str) -> None:
        """画布比例变更回调。

        Args:
            aspect: 新的画布比例。
        """
        self._update_resolutions(aspect)

    def _update_resolutions(self, aspect: str) -> None:
        """更新分辨率下拉列表。

        Args:
            aspect: 画布比例。
        """
        self.resolution_combo.clear()
        resolutions = SHOWCASE_RESOLUTIONS.get(aspect, [])
        self.resolution_combo.addItems(resolutions)

    def _on_mode_changed(self) -> None:
        """生成模式切换回调，显示/隐藏对应配置区。"""
        is_overlay = self.overlay_mode_radio.isChecked()
        self.overlay_group.setVisible(is_overlay)
        self.logo_group.setVisible(not is_overlay)

    def _on_logo_check_changed(self, checked: bool) -> None:
        """Logo 复选框状态变更回调。

        Args:
            checked: 是否勾选。
        """
        self.logo_path_edit.setEnabled(checked)
        self.logo_browse_btn.setEnabled(checked)

    def _on_bg_type_changed(self) -> None:
        """背景类型切换回调，启用/禁用对应控件。"""
        is_color = self.color_radio.isChecked()
        self.bg_color_edit.setEnabled(is_color)
        self.bg_color_btn.setEnabled(is_color)
        self.bg_image_edit.setEnabled(not is_color)
        self.bg_image_btn.setEnabled(not is_color)

    def _on_pick_logo(self) -> None:
        """选择品牌 Logo 文件。"""
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 Logo 文件", "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp);;所有文件 (*)",
        )
        if path:
            self.logo_path_edit.setText(path)
            self.logo_check.setChecked(True)

    def _on_pick_font(self) -> None:
        """选择自定义字体文件。"""
        path, _ = QFileDialog.getOpenFileName(
            self, "选择字体文件", "",
            "字体文件 (*.ttf *.ttc *.otf);;所有文件 (*)",
        )
        if path:
            self.font_path_edit.setText(path)

    def _on_pick_color(self) -> None:
        """打开颜色选择对话框。"""
        from PyQt6.QtWidgets import QColorDialog

        color = QColorDialog.getColor()
        if color.isValid():
            self.bg_color_edit.setText(color.name())

    def _on_pick_bg_image(self) -> None:
        """选择背景图片文件。"""
        path, _ = QFileDialog.getOpenFileName(
            self, "选择背景图片", "",
            "图片文件 (*.jpg *.jpeg *.png *.bmp *.webp);;所有文件 (*)",
        )
        if path:
            self.bg_image_edit.setText(path)

    def _on_pick_output(self) -> None:
        """选择输出文件路径。"""
        default_name = self.output_edit.text() or "showcase.jpg"
        fmt = self.format_combo.currentText().lower()
        if fmt == "jpeg":
            filter_str = "JPEG 图片 (*.jpg *.jpeg);;所有文件 (*)"
        else:
            filter_str = "PNG 图片 (*.png);;所有文件 (*)"

        path, _ = QFileDialog.getSaveFileName(
            self, "保存展示图", default_name, filter_str,
        )
        if path:
            self.output_edit.setText(path)

    def get_config(self) -> ShowcaseConfig:
        """获取当前对话框配置的 ShowcaseConfig 实例。

        Returns:
            ShowcaseConfig 实例，包含所有新字段。
        """
        bg_type = "color" if self.color_radio.isChecked() else "image"
        bg_image_path = self.bg_image_edit.text().strip() if bg_type == "image" else ""

        # 生成模式
        mode = "overlay" if self.overlay_mode_radio.isChecked() else "bottom"

        # 覆盖模式参数
        overlay_opacity = self.opacity_slider.value()
        overlay_text_color = self.overlay_text_color_combo.currentData()
        overlay_bottom_percent = self.overlay_pos_slider.value()
        overlay_text_size = self.overlay_text_size_spin.value()
        overlay_params = [k for k, cb in self.param_checks.items() if cb.isChecked()]

        # Logo 参数（仅底部模式生效）
        logo_path = self.logo_path_edit.text().strip()
        logo_enabled = (
            self.bottom_mode_radio.isChecked()
            and self.logo_check.isChecked()
            and bool(logo_path)
        )

        # 自定义字体
        font_path = self.font_path_edit.text().strip()

        return ShowcaseConfig(
            aspect_ratio=self.aspect_combo.currentText(),
            resolution=self.resolution_combo.currentText(),
            bg_color=self.bg_color_edit.text().strip() or "#f5f0e6",
            bg_type=bg_type,
            bg_image_path=bg_image_path,
            font_family=self.font_combo.currentText(),
            font_size=0,
            output_format=self.format_combo.currentText(),
            output_path=self.output_edit.text().strip(),
            mode=mode,
            overlay_opacity=overlay_opacity,
            overlay_text_color=overlay_text_color,
            overlay_bottom_percent=overlay_bottom_percent,
            overlay_text_size=overlay_text_size,
            overlay_params=overlay_params,
            logo_path=logo_path,
            logo_enabled=logo_enabled,
            font_path=font_path,
        )

    def _on_preview(self) -> None:
        """预览展示图效果。"""
        if not self.image.path:
            logger.warning("图片路径为空，无法预览")
            return

        config = self.get_config()

        # 生成临时预览文件
        import tempfile
        import os

        temp_dir = tempfile.gettempdir()
        temp_path = os.path.join(temp_dir, "photomanager_preview.jpg")

        try:
            result_path = self.generator.generate(
                self.image, self.image.path, temp_path, config
            )
            if result_path:
                self._preview_path = result_path
                pixmap = QPixmap(result_path)
                if not pixmap.isNull():
                    scaled = pixmap.scaled(
                        480, 360,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    self.preview_label.setPixmap(scaled)
                    logger.info("预览生成成功")
                else:
                    self.preview_label.setText("预览加载失败")
            else:
                self.preview_label.setText("生成预览失败")
        except Exception as exc:
            logger.error("预览生成异常: %s", exc, exc_info=True)
            self.preview_label.setText(f"预览异常: {exc}")

    def _on_generate(self) -> None:
        """生成展示图并关闭对话框。"""
        output_path = self.output_edit.text().strip()
        if not output_path:
            logger.warning("输出路径为空")
            return

        if not self.image.path:
            logger.warning("图片路径为空，无法生成展示图")
            return

        config = self.get_config()
        config.output_path = output_path

        try:
            result_path = self.generator.generate(
                self.image, self.image.path, output_path, config
            )
            if result_path:
                logger.info("展示图生成成功: %s", result_path)
                self.showcase_generated.emit(result_path)
                self.accept()
            else:
                logger.error("展示图生成失败")
        except Exception as exc:
            logger.error("展示图生成异常: %s", exc, exc_info=True)
