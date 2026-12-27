"""现代轻量 Windows 11 风格全局样式表。"""

APP_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #F3F5F9;
    color: #1E293B;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

QWidget#TopBar, QWidget#PropertyBar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
}

QWidget#ToolDock {
    background-color: #FFFFFF;
    border-right: 1px solid #E2E8F0;
}

QWidget#StatusBar {
    background-color: #FFFFFF;
    border-top: 1px solid #E2E8F0;
    color: #64748B;
    font-size: 12px;
}

/* 通用扁平按钮 */
QToolButton, QPushButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 5px 9px;
    color: #334155;
    font-weight: 500;
}

QToolButton:hover, QPushButton:hover {
    background-color: #F1F5F9;
    border-color: #E2E8F0;
}

QToolButton:pressed, QPushButton:pressed {
    background-color: #E2E8F0;
}

QToolButton:checked, QPushButton:checked {
    background-color: #DBEAFE;
    border-color: #93C5FD;
    color: #1D4ED8;
}

QToolButton:disabled, QPushButton:disabled {
    color: #94A3B8;
}

/* 左侧工具按钮 */
QToolButton#DockToolBtn {
    min-width: 36px;
    min-height: 36px;
    max-width: 36px;
    max-height: 36px;
    padding: 4px;
    border-radius: 8px;
}

/* 突出操作按钮（复制到剪贴板） */
QPushButton#PrimaryCopyBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #1D4ED8;
    border-radius: 7px;
    padding: 6px 14px;
    font-weight: 600;
}

QPushButton#PrimaryCopyBtn:hover {
    background-color: #1D4ED8;
}

QPushButton#PrimaryCopyBtn:pressed {
    background-color: #1E40AF;
}

/* 次强调按钮（快速粘贴 / 快速保存） */
QPushButton#SecondaryActionBtn {
    background-color: #F8FAFC;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 5px 11px;
}

QPushButton#SecondaryActionBtn:hover {
    background-color: #EFF6FF;
    border-color: #93C5FD;
    color: #1D4ED8;
}

/* 对话框确定按钮 */
QPushButton#DialogPrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #1D4ED8;
    border-radius: 7px;
    padding: 6px 16px;
    font-weight: 600;
}

QPushButton#DialogPrimaryBtn:hover {
    background-color: #1D4ED8;
}

QPushButton#DialogDangerBtn {
    background-color: #FEF2F2;
    color: #DC2626;
    border: 1px solid #FECACA;
    border-radius: 7px;
    padding: 6px 12px;
}

QPushButton#DialogDangerBtn:hover {
    background-color: #FEE2E2;
}

/* 下拉框 & 输入框 */
QComboBox, QSpinBox, QLineEdit {
    background-color: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 4px 8px;
    color: #1E293B;
    min-height: 22px;
}

QComboBox:hover, QSpinBox:hover, QLineEdit:hover {
    border-color: #94A3B8;
}

QComboBox:focus, QSpinBox:focus, QLineEdit:focus {
    border-color: #2563EB;
    background-color: #FFFFFF;
}

QComboBox::drop-down {
    width: 22px;
}

/* 滑块 */
QSlider::groove:horizontal {
    height: 4px;
    background: #CBD5E1;
    border-radius: 2px;
}

QSlider::sub-page:horizontal {
    background: #2563EB;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    background: #FFFFFF;
    border: 2px solid #2563EB;
    width: 14px;
    height: 14px;
    margin: -6px 0;
    border-radius: 8px;
}

QSlider::handle:horizontal:hover {
    background: #EFF6FF;
}

/* 列表与分组 */
QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    padding: 5px 10px;
    border-radius: 6px;
    margin: 2px 0;
}

QListWidget::item:hover {
    background-color: #F1F5F9;
}

QListWidget::item:selected {
    background-color: #DBEAFE;
    color: #1D4ED8;
    font-weight: 600;
}

QGroupBox {
    font-weight: 600;
    color: #334155;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px 10px 10px 10px;
    background-color: #FFFFFF;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
}

QFrame#VDivider {
    background-color: #E2E8F0;
    max-width: 1px;
    min-width: 1px;
    margin: 4px 4px;
}

QFrame#HDivider {
    background-color: #E2E8F0;
    max-height: 1px;
    min-height: 1px;
    margin: 4px 6px;
}

QLabel#BadgeLabel {
    background-color: #F1F5F9;
    color: #475569;
    border-radius: 5px;
    padding: 2px 8px;
    font-size: 12px;
}

QCheckBox {
    spacing: 6px;
    color: #334155;
}
"""
