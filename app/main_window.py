"""主窗口：整合画板、工具栏、属性栏、快捷粘贴/复制、本地保存与预设切换。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QKeySequence, QResizeEvent, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.canvas import DrawingCanvas
from app.icons import make_icon
from app.models import (
    BACKGROUND_STYLE_LABELS,
    BackgroundStyle,
    CanvasPreset,
    ToolType,
)
from app.storage import ConfigStore, get_resource_path
from app.widgets import ColorSwatchButton, PresetDialog, ToastNotification


CURATED_COLORS = [
    ("#1E293B", "墨黑"),
    ("#FFFFFF", "纯白"),
    ("#EF4444", "朱红"),
    ("#F97316", "活力橙"),
    ("#EAB308", "明黄"),
    ("#22C55E", "翠绿"),
    ("#06B6D4", "青色"),
    ("#2563EB", "钴蓝"),
    ("#8B5CF6", "紫罗兰"),
    ("#EC4899", "玫红"),
]

TOOL_SPECS: list[tuple[ToolType, str, str, str]] = [
    (ToolType.PEN, "pen", "钢笔 (B)", "平滑抗锯齿圆笔"),
    (ToolType.PENCIL, "pencil", "铅笔 (P)", "自然石墨颗粒笔触"),
    (ToolType.HIGHLIGHTER, "highlighter", "荧光笔 (H)", "均匀半透明高亮标记"),
    (ToolType.AIRBRUSH, "airbrush", "喷枪 (S)", "柔边渐变喷涂"),
    (ToolType.ERASER, "eraser", "橡皮擦 (E)", "擦除笔迹并保留背景"),
    (ToolType.LINE, "line", "直线 (L)", "按住 Shift 锁定 45° 角度"),
    (ToolType.ARROW, "arrow", "箭头 (A)", "快速标注方向，Shift 锁定角度"),
    (ToolType.RECT, "rect", "矩形 (R)", "按住 Shift 绘制正方形"),
    (ToolType.ELLIPSE, "ellipse", "椭圆 (O)", "按住 Shift 绘制正圆"),
    (ToolType.TEXT, "text", "文字 (T)", "点击画布直接输入文字"),
    (ToolType.FILL, "fill", "油漆桶 (G)", "快速填充封闭区域"),
    (ToolType.EYEDROPPER, "eyedropper", "吸管 (I)", "吸取画布任意颜色（任意工具按 Alt+点击也可）"),
]


class MainWindow(QMainWindow):
    """便携式画板主窗口。"""

    def __init__(self, store: ConfigStore | None = None) -> None:
        super().__init__()
        self.store = store or ConfigStore()
        self.config = self.store.load()
        self._last_saved_path: Path | None = None

        self.setWindowTitle("便携式画板 · Portable Sketchboard")
        ico_path = get_resource_path("assets/app.ico")
        if ico_path.exists():
            self.setWindowIcon(QIcon(str(ico_path)))
        else:
            self.setWindowIcon(make_icon("pen", "#2563EB", 32))
        self.resize(self.config.window_width, self.config.window_height)
        self.setMinimumSize(860, 560)

        self.canvas = DrawingCanvas(self)
        self._tool_buttons: dict[ToolType, QToolButton] = {}
        self._color_swatches: list[ColorSwatchButton] = []

        self._build_ui()
        self._connect_signals()
        self._register_shortcuts()

        # 启动时加载用户默认预设（初始为纯白 1280×720）
        self._apply_startup_preset()
        if self.config.always_on_top:
            self.btn_pin.setChecked(True)
            self._toggle_always_on_top(True)

    # ------------------------------------------------------------------
    # 构建界面
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. 顶部主操作栏
        main_layout.addWidget(self._build_top_bar())
        # 2. 画笔与颜色属性栏
        main_layout.addWidget(self._build_property_bar())
        # 3. 粘贴浮层上下文操作条（仅粘贴图片时出现）
        self.paste_banner = self._build_paste_banner()
        self.paste_banner.hide()
        main_layout.addWidget(self.paste_banner)

        # 3.5 描边底图控制条（仅存在底图时出现）
        self.underlay_banner = self._build_underlay_banner()
        self.underlay_banner.hide()
        main_layout.addWidget(self.underlay_banner)

        # 4. 中间区域：左侧工具栏 + 主画布
        center_row = QHBoxLayout()
        center_row.setContentsMargins(0, 0, 0, 0)
        center_row.setSpacing(0)
        center_row.addWidget(self._build_tool_dock())
        center_row.addWidget(self.canvas, 1)
        main_layout.addLayout(center_row, 1)

        # 5. 底部状态与缩放栏
        main_layout.addWidget(self._build_status_bar())

        # 6. 悬浮 Toast 提示
        self.toast = ToastNotification(self)

    def _vdivider(self) -> QFrame:
        d = QFrame()
        d.setObjectName("VDivider")
        d.setFixedHeight(22)
        return d

    def _build_top_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(48)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)

        # 预设快速切换
        lbl_preset = QLabel("预设:")
        lbl_preset.setStyleSheet("color: #64748B; font-weight: 500;")
        layout.addWidget(lbl_preset)

        self.combo_preset = QComboBox()
        self.combo_preset.setMinimumWidth(175)
        self.combo_preset.setToolTip("快速切换画板预设（尺寸、背景色、纸张样式）")
        self._refresh_preset_combo()
        layout.addWidget(self.combo_preset)

        self.btn_preset_settings = QPushButton("画布设置")
        self.btn_preset_settings.setIcon(make_icon("settings", "#334155", 18))
        self.btn_preset_settings.setToolTip("自定义尺寸、背景颜色/网格，管理与保存个人预设")
        layout.addWidget(self.btn_preset_settings)

        layout.addWidget(self._vdivider())

        # 撤销 / 重做 / 清空
        self.btn_undo = QToolButton()
        self.btn_undo.setIcon(make_icon("undo", "#334155", 19))
        self.btn_undo.setToolTip("撤销 (Ctrl+Z)")
        self.btn_undo.setEnabled(False)
        layout.addWidget(self.btn_undo)

        self.btn_redo = QToolButton()
        self.btn_redo.setIcon(make_icon("redo", "#334155", 19))
        self.btn_redo.setToolTip("重做 (Ctrl+Y)")
        self.btn_redo.setEnabled(False)
        layout.addWidget(self.btn_redo)

        self.btn_clear = QToolButton()
        self.btn_clear.setIcon(make_icon("clear", "#334155", 19))
        self.btn_clear.setToolTip("清空画布 (Ctrl+Delete)")
        layout.addWidget(self.btn_clear)

        layout.addWidget(self._vdivider())

        # 快速粘贴 & 描边底图 & 一键复制到剪贴板（核心高频功能）
        self.btn_paste = QPushButton("粘贴图片")
        self.btn_paste.setObjectName("SecondaryActionBtn")
        self.btn_paste.setIcon(make_icon("paste", "#1E293B", 18))
        self.btn_paste.setToolTip("从剪贴板快速粘贴图片到画板 (Ctrl+V)")
        layout.addWidget(self.btn_paste)

        self.btn_underlay = QPushButton("底图")
        self.btn_underlay.setObjectName("SecondaryActionBtn")
        self.btn_underlay.setIcon(make_icon("underlay", "#7C3AED", 18))
        self.btn_underlay.setToolTip("放置参考底图在画布下方，调节不透明度进行描边")
        layout.addWidget(self.btn_underlay)

        self.btn_copy = QPushButton("复制到剪贴板")
        self.btn_copy.setObjectName("PrimaryCopyBtn")
        self.btn_copy.setIcon(make_icon("copy", "#FFFFFF", 18))
        self.btn_copy.setToolTip("将当前画板一键复制到剪贴板，去聊天/文档直接 Ctrl+V (Ctrl+C)")
        layout.addWidget(self.btn_copy)

        layout.addWidget(self._vdivider())

        # 一键快存 & 保存到本地
        self.btn_quick_save = QPushButton("一键快存")
        self.btn_quick_save.setObjectName("SecondaryActionBtn")
        self.btn_quick_save.setIcon(make_icon("quick_save", "#2563EB", 18))
        self.btn_quick_save.setToolTip("自动按时间命名保存到导出目录，免弹窗 (Ctrl+Alt+S)")
        layout.addWidget(self.btn_quick_save)

        self.btn_save = QPushButton("保存")
        self.btn_save.setIcon(make_icon("save", "#334155", 18))
        self.btn_save.setToolTip("保存到本地 (Ctrl+S / 另存为 Ctrl+Shift+S)")
        layout.addWidget(self.btn_save)

        layout.addStretch(1)

        self.lbl_signature = QLabel("构建by星汐&zejiew")
        self.lbl_signature.setStyleSheet(
            "color: #94A3B8; font-size: 12px; padding: 0 6px; letter-spacing: 0.3px;"
        )
        layout.addWidget(self.lbl_signature)

        # 窗口置顶
        self.btn_pin = QToolButton()
        self.btn_pin.setCheckable(True)
        self.btn_pin.setIcon(make_icon("pin", "#334155", 19))
        self.btn_pin.setToolTip("窗口置顶（边看资料边随手涂鸦）")
        layout.addWidget(self.btn_pin)

        return bar

    def _build_property_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("PropertyBar")
        bar.setFixedHeight(44)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(8)

        # 1) 画笔粗细
        lbl_size = QLabel("粗细:")
        lbl_size.setStyleSheet("color: #64748B;")
        layout.addWidget(lbl_size)

        for sz, dot_px in ((2, 8), (5, 11), (12, 15), (24, 20)):
            dot_btn = QToolButton()
            dot_btn.setFixedSize(26, 26)
            dot_btn.setToolTip(f"快捷粗细 {sz}px")
            dot_btn.setText("●")
            dot_btn.setStyleSheet(f"font-size: {dot_px}px; padding: 0px; color: #334155;")
            dot_btn.clicked.connect(lambda _=False, s=sz: self._set_brush_size(s))
            layout.addWidget(dot_btn)

        self.slider_size = QSlider(Qt.Orientation.Horizontal)
        self.slider_size.setRange(1, 80)
        self.slider_size.setValue(self.config.default_brush_size)
        self.slider_size.setFixedWidth(96)
        layout.addWidget(self.slider_size)

        self.lbl_size_val = QLabel(f"{self.config.default_brush_size} px")
        self.lbl_size_val.setObjectName("BadgeLabel")
        self.lbl_size_val.setFixedWidth(48)
        self.lbl_size_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_size_val)

        # 2) 不透明度
        lbl_op = QLabel("透明度:")
        lbl_op.setStyleSheet("color: #64748B;")
        layout.addWidget(lbl_op)

        self.slider_opacity = QSlider(Qt.Orientation.Horizontal)
        self.slider_opacity.setRange(10, 100)
        self.slider_opacity.setValue(100)
        self.slider_opacity.setFixedWidth(74)
        layout.addWidget(self.slider_opacity)

        self.lbl_op_val = QLabel("100%")
        self.lbl_op_val.setObjectName("BadgeLabel")
        self.lbl_op_val.setFixedWidth(46)
        self.lbl_op_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_op_val)

        # 3) 形状填充开关（矩形/椭圆时启用）
        self.chk_fill_shape = QCheckBox("填充图形")
        self.chk_fill_shape.setVisible(False)
        layout.addWidget(self.chk_fill_shape)

        layout.addWidget(self._vdivider())

        # 4) 画笔颜色面板
        self.btn_custom_color = ColorSwatchButton("#1E293B", diameter=24)
        self.btn_custom_color.setToolTip("当前颜色（点击打开自定义取色器）")
        self.btn_custom_color.set_selected(True)
        layout.addWidget(self.btn_custom_color)

        for hex_c, name in CURATED_COLORS:
            sw = ColorSwatchButton(hex_c, diameter=20)
            sw.setToolTip(f"{name} ({hex_c})")
            sw.colorClicked.connect(self._set_pen_color)
            self._color_swatches.append(sw)
            layout.addWidget(sw)

        layout.addStretch(1)

        # 5) 快捷背景颜色 & 背景样式切换
        lbl_bg = QLabel("背景:")
        lbl_bg.setStyleSheet("color: #64748B;")
        layout.addWidget(lbl_bg)

        self.btn_bg_color = ColorSwatchButton("#FFFFFF", diameter=20)
        self.btn_bg_color.setToolTip("快速更改画板背景颜色（默认纯白）")
        layout.addWidget(self.btn_bg_color)

        self.combo_bg_style = QComboBox()
        self.combo_bg_style.setFixedWidth(96)
        for st, label in BACKGROUND_STYLE_LABELS.items():
            self.combo_bg_style.addItem(label, st.value)
        self.combo_bg_style.setToolTip("切换画板纸张样式（纯色 / 方格 / 点阵 / 横线 / 透明）")
        layout.addWidget(self.combo_bg_style)

        return bar

    def _build_paste_banner(self) -> QWidget:
        banner = QWidget()
        banner.setStyleSheet(
            "background-color: #EFF6FF; border-bottom: 1px solid #BFDBFE; color: #1E40AF;"
        )
        banner.setFixedHeight(38)
        layout = QHBoxLayout(banner)
        layout.setContentsMargins(14, 4, 14, 4)
        layout.setSpacing(8)

        lbl = QLabel("粘贴调整中：拖动图片移动，拖拽四角等比缩放（按 Shift 自由缩放），双击或回车确认")
        lbl.setStyleSheet("font-weight: 500;")
        layout.addWidget(lbl)
        layout.addStretch()

        btn_to_underlay = QPushButton("设为描边底图")
        btn_to_underlay.setObjectName("SecondaryActionBtn")
        btn_to_underlay.setToolTip("将当前图片放到绘制层下方作为半透明底图进行描边")
        btn_to_underlay.clicked.connect(self._convert_pasted_to_underlay)
        layout.addWidget(btn_to_underlay)

        btn_fit = QPushButton("画布适配图片尺寸")
        btn_fit.setObjectName("SecondaryActionBtn")
        btn_fit.clicked.connect(self.canvas.fit_canvas_to_pasted_image)
        layout.addWidget(btn_fit)

        btn_ok = QPushButton("确认粘贴 (Enter)")
        btn_ok.setObjectName("PrimaryCopyBtn")
        btn_ok.clicked.connect(self.canvas.commit_pasted_image)
        layout.addWidget(btn_ok)

        btn_cancel = QPushButton("取消 (Esc)")
        btn_cancel.clicked.connect(self.canvas.cancel_pasted_image)
        layout.addWidget(btn_cancel)
        return banner

    def _build_underlay_banner(self) -> QWidget:
        banner = QWidget()
        banner.setStyleSheet(
            "background-color: #F5F3FF; border-bottom: 1px solid #DDD6FE; color: #5B21B6;"
        )
        banner.setFixedHeight(38)
        layout = QHBoxLayout(banner)
        layout.setContentsMargins(14, 4, 14, 4)
        layout.setSpacing(8)

        lbl_title = QLabel("描边底图")
        lbl_title.setStyleSheet("font-weight: 600; color: #5B21B6;")
        layout.addWidget(lbl_title)

        self.btn_underlay_visible = QToolButton()
        self.btn_underlay_visible.setCheckable(True)
        self.btn_underlay_visible.setChecked(True)
        self.btn_underlay_visible.setIcon(make_icon("eye", "#5B21B6", 17))
        self.btn_underlay_visible.setToolTip("显示 / 隐藏参考底图")
        layout.addWidget(self.btn_underlay_visible)

        lbl_op = QLabel("不透明度:")
        lbl_op.setStyleSheet("color: #6D28D9;")
        layout.addWidget(lbl_op)

        self.slider_underlay_opacity = QSlider(Qt.Orientation.Horizontal)
        self.slider_underlay_opacity.setRange(0, 100)
        self.slider_underlay_opacity.setValue(int(round(self.canvas.underlay_opacity * 100)))
        self.slider_underlay_opacity.setFixedWidth(116)
        self.slider_underlay_opacity.setToolTip("调整底图不透明度，方便对照描边")
        layout.addWidget(self.slider_underlay_opacity)

        self.lbl_underlay_opacity = QLabel(f"{int(round(self.canvas.underlay_opacity * 100))}%")
        self.lbl_underlay_opacity.setObjectName("BadgeLabel")
        self.lbl_underlay_opacity.setFixedWidth(44)
        self.lbl_underlay_opacity.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_underlay_opacity)

        self.btn_underlay_edit = QPushButton("调整位置")
        self.btn_underlay_edit.setCheckable(True)
        self.btn_underlay_edit.setObjectName("SecondaryActionBtn")
        self.btn_underlay_edit.setToolTip("开启后可在画布上拖动与缩放底图，完成后再次点击或按回车锁定")
        layout.addWidget(self.btn_underlay_edit)

        self.btn_underlay_fit = QPushButton("适配尺寸")
        self.btn_underlay_fit.setObjectName("SecondaryActionBtn")
        self.btn_underlay_fit.setToolTip("将画布尺寸调整为底图原始分辨率")
        layout.addWidget(self.btn_underlay_fit)

        self.btn_underlay_replace = QPushButton("更换底图")
        self.btn_underlay_replace.setObjectName("SecondaryActionBtn")
        layout.addWidget(self.btn_underlay_replace)

        self.chk_underlay_export = QCheckBox("导出含底图")
        self.chk_underlay_export.setChecked(False)
        self.chk_underlay_export.setToolTip("勾选后复制或保存时保留底图；默认不勾选，仅导出描边作品")
        layout.addWidget(self.chk_underlay_export)

        layout.addStretch(1)

        self.btn_underlay_remove = QPushButton("移除")
        self.btn_underlay_remove.setStyleSheet("color: #DC2626;")
        self.btn_underlay_remove.setToolTip("移除当前参考底图（不影响已绘制笔迹）")
        layout.addWidget(self.btn_underlay_remove)

        return banner

    def _build_tool_dock(self) -> QWidget:
        dock = QWidget()
        dock.setObjectName("ToolDock")
        dock.setFixedWidth(52)
        layout = QVBoxLayout(dock)
        layout.setContentsMargins(7, 10, 7, 10)
        layout.setSpacing(4)

        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)

        for idx, (tool, icon_name, title, desc) in enumerate(TOOL_SPECS):
            if idx == 5:
                div = QFrame()
                div.setObjectName("HDivider")
                div.setFixedHeight(1)
                layout.addWidget(div)

            btn = QToolButton()
            btn.setObjectName("DockToolBtn")
            btn.setCheckable(True)
            btn.setIcon(make_icon(icon_name, "#334155", 20))
            btn.setIconSize(QSize(20, 20))
            btn.setToolTip(f"{title}\n{desc}")
            btn.clicked.connect(lambda _=False, t=tool: self._select_tool(t))
            self.tool_group.addButton(btn)
            self._tool_buttons[tool] = btn
            layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch(1)
        self._tool_buttons[ToolType.PEN].setChecked(True)
        return dock

    def _build_status_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("StatusBar")
        bar.setFixedHeight(30)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(10)

        self.lbl_hint = QLabel(
            "快捷键：Ctrl+C 一键复制图片 · Ctrl+V 粘贴图片 · Space+拖动平移 · Ctrl+滚轮缩放 · [ / ] 调粗细"
        )
        layout.addWidget(self.lbl_hint, 1)

        self.lbl_cursor = QLabel("")
        self.lbl_cursor.setFixedWidth(96)
        self.lbl_cursor.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.lbl_cursor)

        self.btn_size_badge = QPushButton("1280 × 720 px")
        self.btn_size_badge.setStyleSheet(
            "padding: 1px 8px; font-size: 12px; color: #475569; background: #F1F5F9; border-radius: 4px;"
        )
        self.btn_size_badge.setToolTip("点击修改画布尺寸与预设")
        self.btn_size_badge.clicked.connect(self._open_preset_dialog)
        layout.addWidget(self.btn_size_badge)

        btn_zoom_out = QToolButton()
        btn_zoom_out.setText("−")
        btn_zoom_out.setFixedSize(24, 24)
        btn_zoom_out.setStyleSheet("padding: 0px; font-size: 14px; font-weight: 600;")
        btn_zoom_out.setToolTip("缩小")
        btn_zoom_out.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom / 1.2))
        layout.addWidget(btn_zoom_out)

        self.btn_zoom_val = QPushButton("100%")
        self.btn_zoom_val.setStyleSheet("padding: 1px 6px; font-size: 12px; min-width: 46px;")
        self.btn_zoom_val.setToolTip("点击重置为 100% 原始尺寸 (Ctrl+1)")
        self.btn_zoom_val.clicked.connect(self.canvas.reset_zoom)
        layout.addWidget(self.btn_zoom_val)

        btn_zoom_in = QToolButton()
        btn_zoom_in.setText("+")
        btn_zoom_in.setFixedSize(24, 24)
        btn_zoom_in.setStyleSheet("padding: 0px; font-size: 14px; font-weight: 600;")
        btn_zoom_in.setToolTip("放大")
        btn_zoom_in.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom * 1.2))
        layout.addWidget(btn_zoom_in)

        btn_fit = QPushButton("适应窗口")
        btn_fit.setStyleSheet("padding: 1px 7px; font-size: 12px;")
        btn_fit.setToolTip("缩放画布以完整显示 (Ctrl+0)")
        btn_fit.clicked.connect(self.canvas.fit_to_view)
        layout.addWidget(btn_fit)

        return bar

    # ------------------------------------------------------------------
    # 信号绑定与快捷键
    # ------------------------------------------------------------------
    def _connect_signals(self) -> None:
        self.combo_preset.activated.connect(self._on_quick_preset_changed)
        self.btn_preset_settings.clicked.connect(self._open_preset_dialog)
        self.btn_undo.clicked.connect(self.canvas.undo)
        self.btn_redo.clicked.connect(self.canvas.redo)
        self.btn_clear.clicked.connect(self._clear_canvas)
        self.btn_paste.clicked.connect(self._paste_from_clipboard)
        self.btn_underlay.clicked.connect(self._open_underlay_menu)
        self.btn_copy.clicked.connect(lambda: self._copy_to_clipboard(transparent_only=False))
        self.btn_quick_save.clicked.connect(self._quick_save)
        self.btn_save.clicked.connect(lambda: self._save_file(save_as=False))
        self.btn_pin.toggled.connect(self._toggle_always_on_top)

        self.slider_size.valueChanged.connect(self._on_size_slider_changed)
        self.slider_opacity.valueChanged.connect(self._on_opacity_changed)
        self.chk_fill_shape.toggled.connect(self.canvas.set_shape_filled)
        self.btn_custom_color.clicked.connect(self._open_pen_color_picker)
        self.btn_bg_color.clicked.connect(self._open_bg_color_picker)
        self.combo_bg_style.activated.connect(self._on_quick_bg_style_changed)

        self.canvas.historyChanged.connect(self._on_history_changed)
        self.canvas.zoomChanged.connect(lambda z: self.btn_zoom_val.setText(f"{int(round(z * 100))}%"))
        self.canvas.canvasSizeChanged.connect(
            lambda w, h: self.btn_size_badge.setText(f"{w} × {h} px")
        )
        self.canvas.colorPicked.connect(self._on_eyedropper_picked)
        self.canvas.cursorPosChanged.connect(self._on_cursor_moved)
        self.canvas.pasteStateChanged.connect(self.paste_banner.setVisible)
        self.canvas.underlayStateChanged.connect(self._on_underlay_state_changed)
        self.canvas.underlayEditingChanged.connect(self._on_underlay_editing_changed)
        self.canvas.toastRequested.connect(self.toast.show_message)

        self.btn_underlay_visible.toggled.connect(self._on_underlay_visible_toggled)
        self.slider_underlay_opacity.valueChanged.connect(self._on_underlay_opacity_changed)
        self.btn_underlay_edit.toggled.connect(self._on_underlay_edit_toggled)
        self.btn_underlay_fit.clicked.connect(self.canvas.fit_canvas_to_underlay)
        self.btn_underlay_replace.clicked.connect(self._import_underlay_from_file)
        self.chk_underlay_export.toggled.connect(self.canvas.set_underlay_export)
        self.btn_underlay_remove.clicked.connect(self._remove_underlay)

    def _register_shortcuts(self) -> None:
        bindings = [
            ("Ctrl+Z", self.canvas.undo),
            ("Ctrl+Y", self.canvas.redo),
            ("Ctrl+Shift+Z", self.canvas.redo),
            ("Ctrl+C", lambda: self._copy_to_clipboard(transparent_only=False)),
            ("Ctrl+Shift+C", lambda: self._copy_to_clipboard(transparent_only=True)),
            ("Ctrl+V", self._paste_from_clipboard),
            ("Ctrl+S", lambda: self._save_file(save_as=False)),
            ("Ctrl+Shift+S", lambda: self._save_file(save_as=True)),
            ("Ctrl+Alt+S", self._quick_save),
            ("Ctrl+Delete", self._clear_canvas),
            ("Ctrl+0", self.canvas.fit_to_view),
            ("Ctrl+1", self.canvas.reset_zoom),
            ("[", lambda: self._set_brush_size(max(1, self.canvas.brush_size - 2))),
            ("]", lambda: self._set_brush_size(min(80, self.canvas.brush_size + 2))),
            ("B", lambda: self._select_tool(ToolType.PEN)),
            ("P", lambda: self._select_tool(ToolType.PENCIL)),
            ("H", lambda: self._select_tool(ToolType.HIGHLIGHTER)),
            ("S", lambda: self._select_tool(ToolType.AIRBRUSH)),
            ("E", lambda: self._select_tool(ToolType.ERASER)),
            ("L", lambda: self._select_tool(ToolType.LINE)),
            ("A", lambda: self._select_tool(ToolType.ARROW)),
            ("R", lambda: self._select_tool(ToolType.RECT)),
            ("O", lambda: self._select_tool(ToolType.ELLIPSE)),
            ("T", lambda: self._select_tool(ToolType.TEXT)),
            ("G", lambda: self._select_tool(ToolType.FILL)),
            ("I", lambda: self._select_tool(ToolType.EYEDROPPER)),
        ]
        self._shortcuts: list[QShortcut] = []
        for seq, handler in bindings:
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(self._wrap_shortcut(handler, seq))
            self._shortcuts.append(sc)

    def _wrap_shortcut(self, fn, seq: str):
        # 当行内文字输入框处于焦点时，忽略单键工具快捷键，以免打断输入
        is_single_key = "+" not in seq
        def _run():
            if is_single_key and self.canvas._text_editor is not None:
                return
            fn()
        return _run

    # ------------------------------------------------------------------
    # 预设与画布操作
    # ------------------------------------------------------------------
    def _refresh_preset_combo(self, active_id: str | None = None) -> None:
        self.combo_preset.blockSignals(True)
        self.combo_preset.clear()
        selected_idx = 0
        for idx, p in enumerate(self.config.presets):
            label = f"★ {p.name}" if p.id == self.config.default_preset_id else p.name
            self.combo_preset.addItem(label, p.id)
            if active_id and p.id == active_id:
                selected_idx = idx
        self.combo_preset.setCurrentIndex(selected_idx)
        self.combo_preset.blockSignals(False)

    def _apply_startup_preset(self) -> None:
        preset = next(
            (p for p in self.config.presets if p.id == self.config.default_preset_id),
            self.config.presets[0],
        )
        self._apply_preset_to_ui(preset, clear_drawing=False)
        self._refresh_preset_combo(active_id=preset.id)

    def _apply_preset_to_ui(self, preset: CanvasPreset, clear_drawing: bool = False) -> None:
        self.canvas.apply_preset(preset, clear_drawing=clear_drawing)
        self._set_pen_color(QColor(preset.default_pen_color))
        self.btn_bg_color.set_color(preset.bg_color)
        idx = self.combo_bg_style.findData(preset.bg_style)
        if idx >= 0:
            self.combo_bg_style.blockSignals(True)
            self.combo_bg_style.setCurrentIndex(idx)
            self.combo_bg_style.blockSignals(False)
        self.btn_size_badge.setText(f"{preset.width} × {preset.height} px")

    def _on_quick_preset_changed(self, index: int) -> None:
        if index < 0 or index >= len(self.config.presets):
            return
        preset = self.config.presets[index]
        self._apply_preset_to_ui(preset, clear_drawing=False)
        self.toast.show_message(f"已切换预设：{preset.name}")

    def _open_preset_dialog(self) -> None:
        dlg = PresetDialog(
            config=self.config,
            current_width=self.canvas.canvas_width,
            current_height=self.canvas.canvas_height,
            current_bg_color=self.canvas.bg_color,
            current_bg_style=self.canvas.bg_style,
            current_grid_size=self.canvas.grid_size,
            current_pen_color=self.canvas.pen_color,
            parent=self,
        )
        if dlg.exec() == PresetDialog.DialogCode.Accepted and dlg.result_preset is not None:
            preset = dlg.result_preset
            if dlg.result_clear_canvas:
                self._apply_preset_to_ui(preset, clear_drawing=True)
            else:
                self.canvas.resize_canvas(preset.width, preset.height, scale_content=dlg.result_scale_content)
                self.canvas.set_background(
                    color=QColor(preset.bg_color),
                    style=BackgroundStyle(preset.bg_style),
                    grid_size=preset.grid_size,
                )
                self._set_pen_color(QColor(preset.default_pen_color))
                self.btn_bg_color.set_color(preset.bg_color)
                idx = self.combo_bg_style.findData(preset.bg_style)
                if idx >= 0:
                    self.combo_bg_style.setCurrentIndex(idx)
            self.store.save(self.config)
            self._refresh_preset_combo(active_id=self.config.default_preset_id)
            self.toast.show_message(f"画布已更新：{preset.width}×{preset.height}")
        else:
            # 即使取消，若用户在弹窗里增删或设为默认了预设，也刷新下拉列表并持久化
            self.store.save(self.config)
            self._refresh_preset_combo()

    # ------------------------------------------------------------------
    # 工具、颜色与背景操作
    # ------------------------------------------------------------------
    def _select_tool(self, tool: ToolType) -> None:
        self.canvas.set_tool(tool)
        if tool in self._tool_buttons:
            self._tool_buttons[tool].setChecked(True)
        self.chk_fill_shape.setVisible(tool in (ToolType.RECT, ToolType.ELLIPSE))

    def _set_brush_size(self, size: int) -> None:
        size = max(1, min(80, int(size)))
        self.slider_size.setValue(size)
        self.canvas.set_brush_size(size)
        self.lbl_size_val.setText(f"{size} px")
        self.config.default_brush_size = size

    def _on_size_slider_changed(self, value: int) -> None:
        self.canvas.set_brush_size(value)
        self.lbl_size_val.setText(f"{value} px")
        self.config.default_brush_size = value

    def _on_opacity_changed(self, value: int) -> None:
        self.canvas.set_brush_opacity(value / 100.0)
        self.lbl_op_val.setText(f"{value}%")

    def _set_pen_color(self, color: QColor) -> None:
        self.canvas.set_pen_color(color)
        self.btn_custom_color.set_color(color)
        target_hex = color.name().upper()
        for sw in self._color_swatches:
            sw.set_selected(sw.color.name().upper() == target_hex)

    def _open_pen_color_picker(self) -> None:
        c = QColorDialog.getColor(self.canvas.pen_color, self, "选择画笔颜色")
        if c.isValid():
            self._set_pen_color(c)

    def _open_bg_color_picker(self) -> None:
        c = QColorDialog.getColor(self.canvas.bg_color, self, "选择画板背景颜色")
        if c.isValid():
            self.canvas.set_background(color=c)
            self.btn_bg_color.set_color(c)
            if self.canvas.bg_style == BackgroundStyle.TRANSPARENT:
                self.canvas.set_background(style=BackgroundStyle.SOLID)
                self.combo_bg_style.setCurrentIndex(0)
            self.toast.show_message(f"背景颜色已设为 {c.name().upper()}")

    def _on_quick_bg_style_changed(self, index: int) -> None:
        style_val = self.combo_bg_style.itemData(index)
        if style_val:
            st = BackgroundStyle(style_val)
            self.canvas.set_background(style=st)
            self.toast.show_message(f"背景样式：{BACKGROUND_STYLE_LABELS[st]}")

    def _on_eyedropper_picked(self, color: QColor) -> None:
        self._set_pen_color(color)
        # 吸取颜色后自动切回钢笔，方便继续绘制
        if self.canvas.current_tool == ToolType.EYEDROPPER:
            self._select_tool(ToolType.PEN)

    def _on_history_changed(self, can_undo: bool, can_redo: bool) -> None:
        self.btn_undo.setEnabled(can_undo)
        self.btn_redo.setEnabled(can_redo)

    def _on_cursor_moved(self, x: int, y: int) -> None:
        if x < 0 or y < 0:
            self.lbl_cursor.setText("")
        else:
            self.lbl_cursor.setText(f"{x}, {y} px")

    def _clear_canvas(self) -> None:
        self.canvas.clear_canvas()
        self.toast.show_message("画布已清空（按 Ctrl+Z 可撤销）")

    # ------------------------------------------------------------------
    # 剪贴板复制 / 粘贴 & 本地保存
    # ------------------------------------------------------------------
    def _copy_to_clipboard(self, transparent_only: bool = False) -> None:
        ok = self.canvas.copy_to_clipboard(transparent_only=transparent_only)
        if ok:
            if transparent_only:
                self.toast.show_message("已复制透明底 PNG 到剪贴板！")
            else:
                self.toast.show_message("已复制到剪贴板！去微信/文档中直接 Ctrl+V 粘贴")
        else:
            self.toast.show_message("复制到剪贴板失败")

    def _paste_from_clipboard(self) -> None:
        ok = self.canvas.paste_from_clipboard()
        if ok:
            self.toast.show_message("已从剪贴板粘贴图片，拖动调整位置后回车确认")
        else:
            self.toast.show_message("剪贴板中没有检测到图片")

    # ------------------------------------------------------------------
    # 描边参考底图操作
    # ------------------------------------------------------------------
    def _open_underlay_menu(self) -> None:
        menu = QMenu(self)
        act_file = menu.addAction("从本地选择底图...")
        act_clip = menu.addAction("从剪贴板设为底图")
        act_toggle_bar = None
        act_remove = None
        if self.canvas.has_underlay():
            menu.addSeparator()
            bar_label = "隐藏底图控制条" if self.underlay_banner.isVisible() else "显示底图控制条"
            act_toggle_bar = menu.addAction(bar_label)
            act_remove = menu.addAction("移除当前底图")

        chosen = menu.exec(self.btn_underlay.mapToGlobal(self.btn_underlay.rect().bottomLeft()))
        if chosen is None:
            return
        if chosen == act_file:
            self._import_underlay_from_file()
        elif chosen == act_clip:
            self._import_underlay_from_clipboard()
        elif act_toggle_bar is not None and chosen == act_toggle_bar:
            self.underlay_banner.setVisible(not self.underlay_banner.isVisible())
        elif act_remove is not None and chosen == act_remove:
            self._remove_underlay()

    def _import_underlay_from_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择描边底图",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.webp *.bmp);;所有文件 (*.*)",
        )
        if not file_path:
            return
        if self.canvas.set_underlay_from_file(file_path):
            pct = int(round(self.canvas.underlay_opacity * 100))
            self.toast.show_message(f"已放置底图（不透明度 {pct}%），可直接开始描边")
        else:
            self.toast.show_message("无法加载该图片文件")

    def _import_underlay_from_clipboard(self) -> None:
        if self.canvas.set_underlay_from_clipboard():
            pct = int(round(self.canvas.underlay_opacity * 100))
            self.toast.show_message(f"已将剪贴板图片设为底图（不透明度 {pct}%）")
        else:
            self.toast.show_message("剪贴板中没有检测到图片")

    def _convert_pasted_to_underlay(self) -> None:
        if self.canvas.convert_pasted_to_underlay():
            pct = int(round(self.canvas.underlay_opacity * 100))
            self.toast.show_message(f"已转为描边底图（不透明度 {pct}%），可直接开始描边")

    def _remove_underlay(self) -> None:
        self.canvas.clear_underlay()
        self.toast.show_message("已移除参考底图")

    def _on_underlay_state_changed(self, has_underlay: bool) -> None:
        self.underlay_banner.setVisible(has_underlay)
        if has_underlay:
            self.btn_underlay_visible.blockSignals(True)
            self.btn_underlay_visible.setChecked(self.canvas.underlay_visible)
            self.btn_underlay_visible.setIcon(
                make_icon("eye" if self.canvas.underlay_visible else "eye_off", "#5B21B6", 17)
            )
            self.btn_underlay_visible.blockSignals(False)

            pct = int(round(self.canvas.underlay_opacity * 100))
            self.slider_underlay_opacity.blockSignals(True)
            self.slider_underlay_opacity.setValue(pct)
            self.slider_underlay_opacity.blockSignals(False)
            self.lbl_underlay_opacity.setText(f"{pct}%")

    def _on_underlay_visible_toggled(self, visible: bool) -> None:
        self.canvas.set_underlay_visible(visible)
        self.btn_underlay_visible.setIcon(
            make_icon("eye" if visible else "eye_off", "#5B21B6", 17)
        )

    def _on_underlay_opacity_changed(self, value: int) -> None:
        self.canvas.set_underlay_opacity(value / 100.0)
        self.lbl_underlay_opacity.setText(f"{value}%")

    def _on_underlay_edit_toggled(self, editing: bool) -> None:
        self.canvas.set_underlay_editing(editing)
        if editing:
            self.toast.show_message("底图调整模式：拖动移动，拖拽四角等比缩放，双击或回车锁定")

    def _on_underlay_editing_changed(self, editing: bool) -> None:
        self.btn_underlay_edit.blockSignals(True)
        self.btn_underlay_edit.setChecked(editing)
        self.btn_underlay_edit.setText("锁定底图" if editing else "调整位置")
        self.btn_underlay_edit.blockSignals(False)

    def _quick_save(self) -> None:
        save_dir = Path(self.config.quick_save_dir or self.store.default_export_dir)
        save_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = save_dir / f"画板_{stamp}.png"
        if self.canvas.save_to_file(target):
            self._last_saved_path = target
            self.toast.show_message(f"已快存：{target.name}（位于 {save_dir.name}）")
        else:
            self.toast.show_message("保存失败，请检查导出目录权限")

    def _save_file(self, save_as: bool = False) -> None:
        if not save_as and self._last_saved_path is not None and self._last_saved_path.parent.exists():
            if self.canvas.save_to_file(self._last_saved_path):
                self.toast.show_message(f"已保存：{self._last_saved_path.name}")
                return

        default_dir = Path(self.config.quick_save_dir or self.store.default_export_dir)
        default_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        initial = str(default_dir / f"画板_{stamp}.png")
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "保存画板图片",
            initial,
            "PNG 图片 (*.png);;JPEG 图片 (*.jpg *.jpeg);;WebP 图片 (*.webp);;BMP 位图 (*.bmp)",
        )
        if not file_path:
            return
        target = Path(file_path)
        if self.canvas.save_to_file(target):
            self._last_saved_path = target
            self.toast.show_message(f"已保存到本地：{target.name}")
        else:
            self.toast.show_message("保存失败，请重试")

    def _toggle_always_on_top(self, checked: bool) -> None:
        self.config.always_on_top = checked
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        self.show()
        self.toast.show_message("窗口已置顶" if checked else "已取消窗口置顶")

    # ------------------------------------------------------------------
    # 窗口事件
    # ------------------------------------------------------------------
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.toast.reposition()

    def closeEvent(self, event) -> None:
        self.config.window_width = self.width()
        self.config.window_height = self.height()
        self.store.save(self.config)
        super().closeEvent(event)
