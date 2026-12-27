"""自定义组件：颜色色块、悬浮轻提示 Toast、画布尺寸/背景预设管理对话框。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import QUrl

from app.models import (
    AppConfig,
    BACKGROUND_STYLE_LABELS,
    BackgroundStyle,
    CanvasPreset,
)
from app.storage import ConfigStore


class ColorSwatchButton(QPushButton):
    """圆润色块按钮，支持选中高亮外环。"""

    colorClicked = Signal(QColor)

    def __init__(self, color: str | QColor, diameter: int = 22, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = QColor(color)
        self._diameter = diameter
        self._selected = False
        self.setFixedSize(diameter + 6, diameter + 6)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setToolTip(self._color.name().upper())
        self.clicked.connect(lambda: self.colorClicked.emit(QColor(self._color)))

    @property
    def color(self) -> QColor:
        return QColor(self._color)

    def set_color(self, color: str | QColor) -> None:
        self._color = QColor(color)
        self.setToolTip(self._color.name().upper())
        self.update()

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        r = self._diameter / 2.0 - 1.0

        if self._selected:
            p.setPen(QPen(QColor("#2563EB"), 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(int(cx - r - 2), int(cy - r - 2), int((r + 2) * 2), int((r + 2) * 2))

        border = QColor("#94A3B8") if self._color.lightness() > 220 else QColor(0, 0, 0, 35)
        p.setPen(QPen(border, 1.0))
        p.setBrush(self._color)
        p.drawEllipse(int(cx - r), int(cy - r), int(r * 2), int(r * 2))
        p.end()


class ToastNotification(QLabel):
    """底部悬浮轻提示条（复制/保存成功等即时反馈）。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            """
            QLabel {
                background-color: rgba(15, 23, 42, 228);
                color: #F8FAFC;
                border-radius: 17px;
                padding: 8px 18px;
                font-size: 13px;
                font-weight: 500;
            }
            """
        )
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, duration_ms: int = 2200) -> None:
        self.setText(text)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(duration_ms)

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        x = (parent.width() - self.width()) // 2
        y = parent.height() - self.height() - 48
        self.move(max(12, x), max(12, y))


class PresetDialog(QDialog):
    """画布设置与预设管理对话框：自定义尺寸、背景色、背景纹理、默认画笔色及保存预设。"""

    QUICK_SIZES = [
        ("800×600", 800, 600),
        ("800×800", 800, 800),
        ("1280×720", 1280, 720),
        ("1920×1080", 1920, 1080),
        ("1080×1920", 1080, 1920),
        ("A4 竖版", 1240, 1754),
    ]

    QUICK_BG_COLORS = [
        ("纯白", "#FFFFFF"),
        ("暖纸", "#FAF8F2"),
        ("浅灰", "#F1F5F9"),
        ("护眼绿", "#ECFDF5"),
        ("浅蓝", "#EFF6FF"),
        ("黑板绿", "#1E352F"),
        ("暗夜灰", "#1E293B"),
        ("纯黑", "#0F172A"),
    ]

    def __init__(
        self,
        config: AppConfig,
        current_width: int,
        current_height: int,
        current_bg_color: QColor,
        current_bg_style: BackgroundStyle,
        current_grid_size: int,
        current_pen_color: QColor,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("画布设置与预设管理")
        self.setMinimumSize(760, 520)

        self.config = config
        self.result_preset: CanvasPreset | None = None
        self.result_clear_canvas: bool = False
        self.result_scale_content: bool = False
        self._bg_color = QColor(current_bg_color)
        self._pen_color = QColor(current_pen_color)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        body = QHBoxLayout()
        body.setSpacing(14)

        # ---- 左侧：预设列表 ----
        left_box = QVBoxLayout()
        left_box.setSpacing(8)
        lbl_list = QLabel("已保存的画板预设")
        lbl_list.setStyleSheet("font-weight: 600; color: #334155;")
        left_box.addWidget(lbl_list)

        self.preset_list = QListWidget()
        self.preset_list.setMinimumWidth(250)
        self.preset_list.setWordWrap(True)
        self.preset_list.currentRowChanged.connect(self._on_preset_selected)
        left_box.addWidget(self.preset_list, 1)

        list_actions = QHBoxLayout()
        list_actions.setSpacing(6)
        self.btn_set_default = QPushButton("设为启动默认")
        self.btn_set_default.setObjectName("SecondaryActionBtn")
        self.btn_set_default.clicked.connect(self._on_set_default)
        self.btn_delete_preset = QPushButton("删除")
        self.btn_delete_preset.setObjectName("DialogDangerBtn")
        self.btn_delete_preset.clicked.connect(self._on_delete_preset)
        list_actions.addWidget(self.btn_set_default, 1)
        list_actions.addWidget(self.btn_delete_preset)
        left_box.addLayout(list_actions)

        body.addLayout(left_box, 1)

        # ---- 右侧：参数编辑器 ----
        right_box = QVBoxLayout()
        right_box.setSpacing(10)

        # 1) 尺寸与名称分组
        grp_size = QGroupBox("画布尺寸与名称")
        size_layout = QFormLayout(grp_size)
        size_layout.setSpacing(8)

        self.edit_name = QLineEdit()
        self.edit_name.setPlaceholderText("例如：我的草稿白板")
        size_layout.addRow("预设名称:", self.edit_name)

        dim_row = QHBoxLayout()
        dim_row.setSpacing(6)
        self.spin_w = QSpinBox()
        self.spin_w.setRange(64, 8192)
        self.spin_w.setSuffix(" px")
        self.spin_w.setValue(current_width)

        lbl_x = QLabel("×")
        lbl_x.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.spin_h = QSpinBox()
        self.spin_h.setRange(64, 8192)
        self.spin_h.setSuffix(" px")
        self.spin_h.setValue(current_height)

        btn_swap = QPushButton("⇄ 互换")
        btn_swap.setObjectName("SecondaryActionBtn")
        btn_swap.setToolTip("互换宽度与高度")
        btn_swap.clicked.connect(self._swap_dimensions)

        dim_row.addWidget(self.spin_w, 1)
        dim_row.addWidget(lbl_x)
        dim_row.addWidget(self.spin_h, 1)
        dim_row.addWidget(btn_swap)
        size_layout.addRow("宽度 × 高度:", dim_row)

        # 快捷尺寸按钮行
        quick_dim_row = QGridLayout()
        quick_dim_row.setSpacing(5)
        for idx, (label, w, h) in enumerate(self.QUICK_SIZES):
            btn = QPushButton(label)
            btn.setObjectName("SecondaryActionBtn")
            btn.setStyleSheet("padding: 3px 6px; font-size: 12px;")
            btn.clicked.connect(lambda _=False, ww=w, hh=h: self._set_dims(ww, hh))
            quick_dim_row.addWidget(btn, idx // 3, idx % 3)
        size_layout.addRow("常用尺寸:", quick_dim_row)

        self.chk_scale_content = QCheckBox("修改尺寸时等比缩放已有绘制内容（取消则扩展/裁剪画布）")
        size_layout.addRow("", self.chk_scale_content)
        right_box.addWidget(grp_size)

        # 2) 背景与默认颜色分组
        grp_bg = QGroupBox("背景样式与默认颜色（默认纯白）")
        bg_layout = QFormLayout(grp_bg)
        bg_layout.setSpacing(8)

        style_row = QHBoxLayout()
        style_row.setSpacing(8)
        self.combo_bg_style = QComboBox()
        for st, label in BACKGROUND_STYLE_LABELS.items():
            self.combo_bg_style.addItem(label, st.value)
        idx_st = self.combo_bg_style.findData(current_bg_style.value)
        if idx_st >= 0:
            self.combo_bg_style.setCurrentIndex(idx_st)

        self.spin_grid = QSpinBox()
        self.spin_grid.setRange(8, 128)
        self.spin_grid.setSuffix(" px")
        self.spin_grid.setValue(current_grid_size)
        self.spin_grid.setToolTip("网格 / 点阵 / 横线间距")

        style_row.addWidget(self.combo_bg_style, 1)
        style_row.addWidget(QLabel("间距:"))
        style_row.addWidget(self.spin_grid)
        bg_layout.addRow("背景样式:", style_row)

        # 背景色选择
        bg_color_row = QHBoxLayout()
        bg_color_row.setSpacing(5)
        for name, hex_c in self.QUICK_BG_COLORS:
            sw = ColorSwatchButton(hex_c, diameter=20)
            sw.setToolTip(f"{name} ({hex_c})")
            sw.colorClicked.connect(self._set_bg_color)
            bg_color_row.addWidget(sw)

        self.btn_pick_bg = QPushButton()
        self.btn_pick_bg.setObjectName("SecondaryActionBtn")
        self.btn_pick_bg.clicked.connect(self._choose_bg_color)
        bg_color_row.addWidget(self.btn_pick_bg)
        bg_color_row.addStretch()
        bg_layout.addRow("背景颜色:", bg_color_row)

        # 默认画笔颜色
        pen_color_row = QHBoxLayout()
        pen_color_row.setSpacing(8)
        self.btn_pick_pen = QPushButton()
        self.btn_pick_pen.setObjectName("SecondaryActionBtn")
        self.btn_pick_pen.clicked.connect(self._choose_pen_color)
        pen_color_row.addWidget(self.btn_pick_pen)
        pen_color_row.addWidget(QLabel("切换此预设时自动推荐的画笔颜色"))
        pen_color_row.addStretch()
        bg_layout.addRow("默认画笔色:", pen_color_row)

        right_box.addWidget(grp_bg)

        # 3) 快速保存路径
        grp_save = QGroupBox("一键快存目录")
        save_row = QHBoxLayout(grp_save)
        save_row.setSpacing(6)
        self.edit_save_dir = QLineEdit(self.config.quick_save_dir)
        btn_browse = QPushButton("选择目录")
        btn_browse.setObjectName("SecondaryActionBtn")
        btn_browse.clicked.connect(self._browse_save_dir)
        btn_open_dir = QPushButton("打开")
        btn_open_dir.setObjectName("SecondaryActionBtn")
        btn_open_dir.clicked.connect(self._open_save_dir)
        save_row.addWidget(self.edit_save_dir, 1)
        save_row.addWidget(btn_browse)
        save_row.addWidget(btn_open_dir)
        right_box.addWidget(grp_save)

        body.addLayout(right_box, 2)
        root.addLayout(body, 1)

        # ---- 底部操作栏 ----
        footer = QHBoxLayout()
        footer.setSpacing(8)

        self.btn_save_preset = QPushButton("保存为新预设")
        self.btn_save_preset.setObjectName("SecondaryActionBtn")
        self.btn_save_preset.clicked.connect(self._on_save_as_preset)
        footer.addWidget(self.btn_save_preset)

        footer.addStretch()

        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)

        btn_new_blank = QPushButton("应用并清空画布")
        btn_new_blank.setObjectName("SecondaryActionBtn")
        btn_new_blank.clicked.connect(lambda: self._accept_with(clear_canvas=True))

        btn_apply = QPushButton("应用到当前画布")
        btn_apply.setObjectName("DialogPrimaryBtn")
        btn_apply.clicked.connect(lambda: self._accept_with(clear_canvas=False))

        footer.addWidget(btn_cancel)
        footer.addWidget(btn_new_blank)
        footer.addWidget(btn_apply)
        root.addLayout(footer)

        self._refresh_color_buttons()
        self._populate_preset_list()

    def _populate_preset_list(self, select_id: str | None = None) -> None:
        self.preset_list.blockSignals(True)
        self.preset_list.clear()
        target_row = -1
        for idx, p in enumerate(self.config.presets):
            star = "★ " if p.id == self.config.default_preset_id else ""
            style_label = BACKGROUND_STYLE_LABELS.get(
                BackgroundStyle(p.bg_style) if p.bg_style in [s.value for s in BackgroundStyle] else BackgroundStyle.SOLID,
                "纯色",
            )
            item = QListWidgetItem(f"{star}{p.name}\n{p.width}×{p.height} · {style_label}")
            item.setData(Qt.ItemDataRole.UserRole, p.id)
            item.setSizeHint(QSize(220, 50))
            self.preset_list.addItem(item)
            if select_id and p.id == select_id:
                target_row = idx
        self.preset_list.blockSignals(False)
        if target_row >= 0:
            self.preset_list.setCurrentRow(target_row)

    def _on_preset_selected(self, row: int) -> None:
        if row < 0 or row >= len(self.config.presets):
            return
        p = self.config.presets[row]
        self.edit_name.setText(p.name)
        self.spin_w.setValue(p.width)
        self.spin_h.setValue(p.height)
        idx = self.combo_bg_style.findData(p.bg_style)
        if idx >= 0:
            self.combo_bg_style.setCurrentIndex(idx)
        self.spin_grid.setValue(p.grid_size)
        self._bg_color = QColor(p.bg_color)
        self._pen_color = QColor(p.default_pen_color)
        self._refresh_color_buttons()

    def _set_dims(self, w: int, h: int) -> None:
        self.spin_w.setValue(w)
        self.spin_h.setValue(h)

    def _swap_dimensions(self) -> None:
        w, h = self.spin_w.value(), self.spin_h.value()
        self.spin_w.setValue(h)
        self.spin_h.setValue(w)

    def _set_bg_color(self, color: QColor) -> None:
        self._bg_color = QColor(color)
        # 深色背景自动建议浅色画笔，浅色背景自动建议深色画笔
        lum = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
        if lum < 110 and self._pen_color.lightness() < 120:
            self._pen_color = QColor("#F8FAFC")
        elif lum >= 110 and self._pen_color.lightness() > 200:
            self._pen_color = QColor("#1E293B")
        self._refresh_color_buttons()

    def _choose_bg_color(self) -> None:
        c = QColorDialog.getColor(self._bg_color, self, "选择画板背景颜色")
        if c.isValid():
            self._set_bg_color(c)

    def _choose_pen_color(self) -> None:
        c = QColorDialog.getColor(self._pen_color, self, "选择预设默认画笔颜色")
        if c.isValid():
            self._pen_color = c
            self._refresh_color_buttons()

    def _refresh_color_buttons(self) -> None:
        bg_hex = self._bg_color.name().upper()
        bg_fg = "#FFFFFF" if self._bg_color.lightness() < 130 else "#1E293B"
        self.btn_pick_bg.setText(f"自定义 {bg_hex}")
        self.btn_pick_bg.setStyleSheet(
            f"background-color: {bg_hex}; color: {bg_fg}; border: 1px solid #94A3B8; border-radius: 6px; padding: 4px 10px;"
        )

        pen_hex = self._pen_color.name().upper()
        pen_fg = "#FFFFFF" if self._pen_color.lightness() < 130 else "#1E293B"
        self.btn_pick_pen.setText(f"画笔色 {pen_hex}")
        self.btn_pick_pen.setStyleSheet(
            f"background-color: {pen_hex}; color: {pen_fg}; border: 1px solid #94A3B8; border-radius: 6px; padding: 4px 10px;"
        )

    def _build_preset_from_form(self, preset_id: str | None = None) -> CanvasPreset:
        name = self.edit_name.text().strip() or f"自定义 ({self.spin_w.value()}×{self.spin_h.value()})"
        return CanvasPreset(
            id=preset_id or ConfigStore.new_preset_id(),
            name=name,
            width=self.spin_w.value(),
            height=self.spin_h.value(),
            bg_color=self._bg_color.name().upper(),
            bg_style=str(self.combo_bg_style.currentData()),
            grid_size=self.spin_grid.value(),
            default_pen_color=self._pen_color.name().upper(),
            is_builtin=False,
        )

    def _on_save_as_preset(self) -> None:
        preset = self._build_preset_from_form()
        self.config.presets.append(preset)
        self._populate_preset_list(select_id=preset.id)

    def _on_set_default(self) -> None:
        row = self.preset_list.currentRow()
        if row < 0 or row >= len(self.config.presets):
            return
        chosen = self.config.presets[row]
        self.config.default_preset_id = chosen.id
        self._populate_preset_list(select_id=chosen.id)

    def _on_delete_preset(self) -> None:
        row = self.preset_list.currentRow()
        if row < 0 or row >= len(self.config.presets):
            return
        if len(self.config.presets) <= 1:
            QMessageBox.information(self, "提示", "至少需要保留一个画板预设。")
            return
        target = self.config.presets[row]
        self.config.presets.pop(row)
        if self.config.default_preset_id == target.id:
            self.config.default_preset_id = self.config.presets[0].id
        self._populate_preset_list()

    def _browse_save_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择一键快存目录", self.edit_save_dir.text())
        if folder:
            self.edit_save_dir.setText(folder)

    def _open_save_dir(self) -> None:
        path = Path(self.edit_save_dir.text().strip() or ".")
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _accept_with(self, clear_canvas: bool) -> None:
        self.config.quick_save_dir = self.edit_save_dir.text().strip() or self.config.quick_save_dir
        self.result_preset = self._build_preset_from_form(preset_id="active")
        self.result_clear_canvas = clear_canvas
        self.result_scale_content = self.chk_scale_content.isChecked()
        self.accept()
