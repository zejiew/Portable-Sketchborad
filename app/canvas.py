"""高性能画板引擎：双层渲染、贝塞尔平滑笔刷、快速填充、剪贴板粘贴浮层、缩放与撤销栈。"""
from __future__ import annotations

import math
import random
from collections import deque
from io import BytesIO
from pathlib import Path

from PySide6.QtCore import (
    QBuffer,
    QIODevice,
    QMimeData,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QLineEdit, QWidget

from app.models import BackgroundStyle, CanvasPreset, ToolType

try:
    from PIL import Image, ImageDraw
    HAS_PIL = True
except Exception:
    HAS_PIL = False


def _qimage_to_rgba_bytes(img: QImage) -> tuple[bytes, int, int]:
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = rgba.width(), rgba.height()
    bpl = rgba.bytesPerLine()
    ptr = rgba.constBits()
    raw = bytes(ptr[: bpl * h])
    if bpl == w * 4:
        return raw, w, h
    # 去除行对齐填充字节
    rows = [raw[y * bpl : y * bpl + w * 4] for y in range(h)]
    return b"".join(rows), w, h


def _rgba_bytes_to_qimage(raw: bytes, w: int, h: int) -> QImage:
    img = QImage(raw, w, h, w * 4, QImage.Format.Format_RGBA8888)
    return img.copy().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


class DrawingCanvas(QWidget):
    """核心交互画板控件。"""

    historyChanged = Signal(bool, bool)      # can_undo, can_redo
    zoomChanged = Signal(float)              # zoom factor (1.0 = 100%)
    canvasSizeChanged = Signal(int, int)     # width, height
    colorPicked = Signal(QColor)             # 吸管取色
    cursorPosChanged = Signal(int, int)      # 画布坐标 (-1, -1 表示离开)
    pasteStateChanged = Signal(bool)         # 是否正处于粘贴图片调整状态
    underlayStateChanged = Signal(bool)      # 是否存在描边底图
    underlayEditingChanged = Signal(bool)    # 是否正处于底图位置/缩放调整模式
    toastRequested = Signal(str)             # 提示消息

    MAX_HISTORY = 50
    HANDLE_RADIUS = 5.5

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(True)

        # 画布属性（默认纯白 1280x720）
        self.canvas_width = 1280
        self.canvas_height = 720
        self.bg_color = QColor("#FFFFFF")
        self.bg_style = BackgroundStyle.SOLID
        self.grid_size = 32

        # 图层：背景缓存 + 透明绘制层 + 荧光笔/临时笔迹层
        self._bg_cache = QImage()
        self._drawing_layer = self._create_blank_layer(self.canvas_width, self.canvas_height)
        self._active_stroke_layer: QImage | None = None

        # 工具参数
        self.current_tool = ToolType.PEN
        self.pen_color = QColor("#1E293B")
        self.brush_size = 4
        self.brush_opacity = 1.0
        self.shape_filled = False
        self.text_font_family = "Microsoft YaHei UI"

        # 视图缩放与平移
        self.zoom = 1.0
        self.pan_offset = QPointF(0.0, 0.0)
        self._auto_fitted = False

        # 绘制交互状态
        self._is_drawing = False
        self._is_panning = False
        self._space_pressed = False
        self._pan_start_widget = QPointF()
        self._pan_start_offset = QPointF()
        self._stroke_points: list[QPointF] = []
        self._last_canvas_pos = QPointF()
        self._shape_start = QPointF()
        self._shape_end = QPointF()
        self._hover_widget_pos: QPointF | None = None
        self._hover_canvas_pos: QPointF | None = None

        # 粘贴图片浮动层
        self._pasted_image: QImage | None = None
        self._pasted_rect = QRectF()
        self._paste_drag_mode: str | None = None  # "move" | handle key
        self._paste_drag_start = QPointF()
        self._paste_orig_rect = QRectF()

        # 描边参考底图层（位于背景之上、绘制层之下）
        self._underlay_image: QImage | None = None
        self._underlay_rect = QRectF()
        self._underlay_opacity: float = 0.35
        self._underlay_visible: bool = True
        self._underlay_editing: bool = False
        self._underlay_export: bool = False
        self._underlay_drag_mode: str | None = None
        self._underlay_drag_start = QPointF()
        self._underlay_orig_rect = QRectF()

        # 行内文字输入框
        self._text_editor: QLineEdit | None = None
        self._text_canvas_pos = QPointF()

        # 撤销 / 重做栈
        self._undo_stack: deque[QImage] = deque(maxlen=self.MAX_HISTORY)
        self._redo_stack: list[QImage] = []

        self._rebuild_background_cache()

    # ------------------------------------------------------------------
    # 图层与背景管理
    # ------------------------------------------------------------------
    @staticmethod
    def _create_blank_layer(width: int, height: int) -> QImage:
        img = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        return img

    def _rebuild_background_cache(self) -> None:
        w, h = self.canvas_width, self.canvas_height
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)

        if self.bg_style == BackgroundStyle.TRANSPARENT:
            img.fill(Qt.GlobalColor.transparent)
            self._bg_cache = img
            self.update()
            return

        img.fill(self.bg_color)

        if self.bg_style != BackgroundStyle.SOLID:
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            # 根据背景明暗自动选择合适的线条对比色
            lum = (
                0.299 * self.bg_color.red()
                + 0.587 * self.bg_color.green()
                + 0.114 * self.bg_color.blue()
            )
            line_color = QColor(255, 255, 255, 42) if lum < 128 else QColor(148, 163, 184, 72)
            dot_color = QColor(255, 255, 255, 85) if lum < 128 else QColor(148, 163, 184, 130)
            step = max(8, self.grid_size)

            if self.bg_style == BackgroundStyle.GRID:
                p.setPen(QPen(line_color, 1))
                for x in range(step, w, step):
                    p.drawLine(x, 0, x, h)
                for y in range(step, h, step):
                    p.drawLine(0, y, w, y)
            elif self.bg_style == BackgroundStyle.RULED:
                p.setPen(QPen(line_color, 1))
                for y in range(step, h, step):
                    p.drawLine(0, y, w, y)
                # 左侧淡淡的边距参考线
                margin_x = min(72, max(36, w // 14))
                margin_color = QColor(239, 68, 68, 55) if lum >= 128 else QColor(248, 113, 113, 60)
                p.setPen(QPen(margin_color, 1))
                p.drawLine(margin_x, 0, margin_x, h)
            elif self.bg_style == BackgroundStyle.DOTS:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(dot_color))
                for y in range(step, h, step):
                    for x in range(step, w, step):
                        p.drawEllipse(QPointF(x, y), 1.3, 1.3)
            p.end()

        self._bg_cache = img
        self.update()

    def apply_preset(self, preset: CanvasPreset, clear_drawing: bool = False) -> None:
        """应用画板预设（尺寸、背景色、背景样式、默认网格）。"""
        self.commit_text_editor()
        self.commit_pasted_image()

        size_changed = (preset.width != self.canvas_width) or (preset.height != self.canvas_height)
        if clear_drawing:
            self._push_undo()
            self.canvas_width = preset.width
            self.canvas_height = preset.height
            self._drawing_layer = self._create_blank_layer(self.canvas_width, self.canvas_height)
        elif size_changed:
            self.resize_canvas(preset.width, preset.height, scale_content=False)

        self.bg_color = QColor(preset.bg_color)
        try:
            self.bg_style = BackgroundStyle(preset.bg_style)
        except ValueError:
            self.bg_style = BackgroundStyle.SOLID
        self.grid_size = preset.grid_size
        self._rebuild_background_cache()
        self.canvasSizeChanged.emit(self.canvas_width, self.canvas_height)
        self.fit_to_view()

    def set_background(
        self,
        color: QColor | None = None,
        style: BackgroundStyle | None = None,
        grid_size: int | None = None,
    ) -> None:
        if color is not None:
            self.bg_color = QColor(color)
        if style is not None:
            self.bg_style = style
        if grid_size is not None:
            self.grid_size = max(8, min(128, grid_size))
        self._rebuild_background_cache()

    def resize_canvas(self, new_w: int, new_h: int, scale_content: bool = False) -> None:
        """调整画布尺寸，支持等比缩放已有内容或扩展/裁剪画布。"""
        new_w = max(64, min(8192, int(new_w)))
        new_h = max(64, min(8192, int(new_h)))
        if new_w == self.canvas_width and new_h == self.canvas_height:
            return

        self.commit_text_editor()
        self.commit_pasted_image()
        self._push_undo()

        new_layer = self._create_blank_layer(new_w, new_h)
        p = QPainter(new_layer)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if scale_content:
            p.drawImage(QRect(0, 0, new_w, new_h), self._drawing_layer)
        else:
            p.drawImage(0, 0, self._drawing_layer)
        p.end()

        self.canvas_width = new_w
        self.canvas_height = new_h
        self._drawing_layer = new_layer
        self._rebuild_background_cache()
        self.canvasSizeChanged.emit(self.canvas_width, self.canvas_height)
        self.fit_to_view()

    def clear_canvas(self) -> None:
        """清空绘制层（可撤销）。"""
        self.commit_text_editor()
        self.cancel_pasted_image()
        self._push_undo()
        self._drawing_layer.fill(Qt.GlobalColor.transparent)
        self.update()

    # ------------------------------------------------------------------
    # 工具属性设置
    # ------------------------------------------------------------------
    def set_tool(self, tool: ToolType) -> None:
        if tool != self.current_tool:
            self.commit_text_editor()
            self.commit_pasted_image()
            self.set_underlay_editing(False)
            self.current_tool = tool
            self._update_cursor()
            self.update()

    def set_pen_color(self, color: QColor) -> None:
        self.pen_color = QColor(color)
        if self._text_editor is not None:
            self._style_text_editor()
        self.update()

    def set_brush_size(self, size: int) -> None:
        self.brush_size = max(1, min(120, int(size)))
        if self._text_editor is not None:
            self._style_text_editor()
        self.update()

    def set_brush_opacity(self, opacity: float) -> None:
        self.brush_opacity = max(0.05, min(1.0, float(opacity)))

    def set_shape_filled(self, filled: bool) -> None:
        self.shape_filled = bool(filled)

    def _update_cursor(self) -> None:
        if self._is_panning or self._space_pressed:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif self.current_tool == ToolType.TEXT:
            self.setCursor(Qt.CursorShape.IBeamCursor)
        elif self.current_tool in (ToolType.EYEDROPPER, ToolType.FILL):
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif self.current_tool in (
            ToolType.PEN,
            ToolType.PENCIL,
            ToolType.HIGHLIGHTER,
            ToolType.AIRBRUSH,
            ToolType.ERASER,
        ):
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    # ------------------------------------------------------------------
    # 撤销 / 重做
    # ------------------------------------------------------------------
    def _push_undo(self) -> None:
        self._undo_stack.append(self._drawing_layer.copy())
        self._redo_stack.clear()
        self.historyChanged.emit(len(self._undo_stack) > 0, False)

    def can_undo(self) -> bool:
        return len(self._undo_stack) > 0

    def can_redo(self) -> bool:
        return len(self._redo_stack) > 0

    def undo(self) -> None:
        self.commit_text_editor()
        if self._pasted_image is not None:
            self.cancel_pasted_image()
            return
        if not self._undo_stack:
            return
        self._redo_stack.append(self._drawing_layer.copy())
        prev = self._undo_stack.pop()
        self._drawing_layer = prev
        if prev.width() != self.canvas_width or prev.height() != self.canvas_height:
            self.canvas_width = prev.width()
            self.canvas_height = prev.height()
            self._rebuild_background_cache()
            self.canvasSizeChanged.emit(self.canvas_width, self.canvas_height)
        self.historyChanged.emit(len(self._undo_stack) > 0, len(self._redo_stack) > 0)
        self.update()

    def redo(self) -> None:
        self.commit_text_editor()
        self.commit_pasted_image()
        if not self._redo_stack:
            return
        self._undo_stack.append(self._drawing_layer.copy())
        nxt = self._redo_stack.pop()
        self._drawing_layer = nxt
        if nxt.width() != self.canvas_width or nxt.height() != self.canvas_height:
            self.canvas_width = nxt.width()
            self.canvas_height = nxt.height()
            self._rebuild_background_cache()
            self.canvasSizeChanged.emit(self.canvas_width, self.canvas_height)
        self.historyChanged.emit(len(self._undo_stack) > 0, len(self._redo_stack) > 0)
        self.update()

    # ------------------------------------------------------------------
    # 坐标映射与缩放
    # ------------------------------------------------------------------
    def _canvas_origin_widget(self) -> QPointF:
        cx = (self.width() - self.canvas_width * self.zoom) / 2.0 + self.pan_offset.x()
        cy = (self.height() - self.canvas_height * self.zoom) / 2.0 + self.pan_offset.y()
        return QPointF(cx, cy)

    def _canvas_rect_widget(self) -> QRectF:
        origin = self._canvas_origin_widget()
        return QRectF(origin.x(), origin.y(), self.canvas_width * self.zoom, self.canvas_height * self.zoom)

    def widget_to_canvas(self, pt: QPointF) -> QPointF:
        origin = self._canvas_origin_widget()
        return QPointF((pt.x() - origin.x()) / self.zoom, (pt.y() - origin.y()) / self.zoom)

    def canvas_to_widget(self, pt: QPointF) -> QPointF:
        origin = self._canvas_origin_widget()
        return QPointF(origin.x() + pt.x() * self.zoom, origin.y() + pt.y() * self.zoom)

    def set_zoom(self, new_zoom: float, anchor_widget: QPointF | None = None) -> None:
        new_zoom = max(0.2, min(6.0, float(new_zoom)))
        if abs(new_zoom - self.zoom) < 1e-4:
            return
        if anchor_widget is not None:
            before_canvas = self.widget_to_canvas(anchor_widget)
            self.zoom = new_zoom
            after_widget = self.canvas_to_widget(before_canvas)
            self.pan_offset += anchor_widget - after_widget
        else:
            self.zoom = new_zoom
        self.zoomChanged.emit(self.zoom)
        self.update()

    def reset_zoom(self) -> None:
        self.zoom = 1.0
        self.pan_offset = QPointF(0.0, 0.0)
        self.zoomChanged.emit(self.zoom)
        self.update()

    def fit_to_view(self, padding: int = 36) -> None:
        avail_w = max(100, self.width() - padding * 2)
        avail_h = max(100, self.height() - padding * 2)
        scale = min(avail_w / self.canvas_width, avail_h / self.canvas_height, 1.0)
        self.zoom = max(0.2, min(4.0, round(scale, 3)))
        self.pan_offset = QPointF(0.0, 0.0)
        self.zoomChanged.emit(self.zoom)
        self.update()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if not self._auto_fitted and self.width() > 50 and self.height() > 50:
            self._auto_fitted = True
            self.fit_to_view()

    # ------------------------------------------------------------------
    # 导出、本地保存与剪贴板交互
    # ------------------------------------------------------------------
    def render_composite(
        self,
        force_opaque_bg: QColor | None = None,
        include_underlay: bool | None = None,
    ) -> QImage:
        """合成最终图像（背景层 + [可选底图层] + 绘制层 + 未落定的粘贴浮层）。"""
        out = QImage(self.canvas_width, self.canvas_height, QImage.Format.Format_ARGB32_Premultiplied)
        if force_opaque_bg is not None:
            out.fill(force_opaque_bg)
        elif self.bg_style == BackgroundStyle.TRANSPARENT:
            out.fill(Qt.GlobalColor.transparent)
        else:
            out.fill(self.bg_color)

        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if self.bg_style != BackgroundStyle.TRANSPARENT:
            p.drawImage(0, 0, self._bg_cache)

        show_underlay = self._underlay_export if include_underlay is None else include_underlay
        if (
            show_underlay
            and self._underlay_image is not None
            and self._underlay_visible
            and self._underlay_opacity > 0.0
        ):
            p.save()
            p.setOpacity(self._underlay_opacity)
            p.drawImage(self._underlay_rect, self._underlay_image)
            p.restore()

        p.drawImage(0, 0, self._drawing_layer)
        if self._pasted_image is not None:
            p.drawImage(self._pasted_rect, self._pasted_image)
        p.end()
        return out

    def copy_to_clipboard(self, transparent_only: bool = False) -> bool:
        """将当前画布一键复制到系统剪贴板（兼容微信/QQ/Word/PS 等全部软件）。"""
        self.commit_text_editor()
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return False

        mime = QMimeData()

        if transparent_only or self.bg_style == BackgroundStyle.TRANSPARENT:
            # 1) 提供带真透明通道的 image/png（供 PS、Figma、浏览器等读取）
            if transparent_only:
                trans_img = self._drawing_layer.copy()
                if self._pasted_image is not None:
                    p = QPainter(trans_img)
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                    p.drawImage(self._pasted_rect, self._pasted_image)
                    p.end()
            else:
                trans_img = self.render_composite()

            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            trans_img.save(buf, "PNG")
            mime.setData("image/png", buf.data())
            buf.close()

            # 2) 提供白底兼容位图，防止微信/画图粘贴透明图时出现黑底
            compat_img = self.render_composite(force_opaque_bg=QColor("#FFFFFF"))
            mime.setImageData(compat_img)
        else:
            img = self.render_composite()
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            img.save(buf, "PNG")
            mime.setData("image/png", buf.data())
            buf.close()
            mime.setImageData(img)

        clipboard.setMimeData(mime)
        return True

    def save_to_file(self, file_path: str | Path) -> bool:
        """保存画布到本地文件（支持 PNG / JPG / WebP / BMP）。"""
        self.commit_text_editor()
        path = Path(file_path)
        ext = path.suffix.lower()
        if ext in (".jpg", ".jpeg", ".bmp"):
            # JPG/BMP 不支持透明通道，透明背景自动铺白底
            img = self.render_composite(
                force_opaque_bg=QColor("#FFFFFF") if self.bg_style == BackgroundStyle.TRANSPARENT else None
            )
        else:
            img = self.render_composite()
        path.parent.mkdir(parents=True, exist_ok=True)
        return img.save(str(path))

    def _load_clipboard_image(self) -> QImage:
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return QImage()

        mime = clipboard.mimeData()
        img = QImage()
        if mime is not None:
            if mime.hasFormat("image/png"):
                img.loadFromData(mime.data("image/png"), "PNG")
            if img.isNull() and mime.hasImage():
                img = clipboard.image()
            if img.isNull() and mime.hasUrls():
                for url in mime.urls():
                    if url.isLocalFile():
                        candidate = QImage(url.toLocalFile())
                        if not candidate.isNull():
                            img = candidate
                            break
        else:
            img = clipboard.image()
        return img

    def paste_from_clipboard(self) -> bool:
        """从系统剪贴板快速粘贴图片到画板（支持拖动位置和缩放大小）。"""
        self.commit_text_editor()
        img = self._load_clipboard_image()
        if img.isNull():
            return False

        return self.start_paste_image(img)

    def start_paste_image(self, image: QImage) -> bool:
        """将任意 QImage 放置为可自由拖动/缩放的粘贴浮层。"""
        if image.isNull():
            return False
        self.commit_pasted_image()
        self.set_underlay_editing(False)
        img = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        self._pasted_image = img
        self._pasted_rect = self._calc_centered_fit_rect(img)
        self.pasteStateChanged.emit(True)
        self.update()
        return True

    def _calc_centered_fit_rect(self, img: QImage) -> QRectF:
        """计算图片居中放置在画布内（超出时等比缩放到 92% 以内）的矩形区域。"""
        w, h = float(img.width()), float(img.height())
        max_w = self.canvas_width * 0.92
        max_h = self.canvas_height * 0.92
        if w > max_w or h > max_h:
            ratio = min(max_w / w, max_h / h)
            w *= ratio
            h *= ratio
        x = (self.canvas_width - w) / 2.0
        y = (self.canvas_height - h) / 2.0
        return QRectF(x, y, w, h)

    def has_pasted_image(self) -> bool:
        return self._pasted_image is not None

    def fit_canvas_to_pasted_image(self) -> None:
        """一键将画布调整为粘贴图片的原始尺寸，并贴合画布（截图标注神器）。"""
        if self._pasted_image is None:
            return
        img = self._pasted_image
        self._pasted_image = None
        self.pasteStateChanged.emit(False)

        self._push_undo()
        self.canvas_width = max(64, min(8192, img.width()))
        self.canvas_height = max(64, min(8192, img.height()))
        self._drawing_layer = self._create_blank_layer(self.canvas_width, self.canvas_height)
        p = QPainter(self._drawing_layer)
        p.drawImage(0, 0, img)
        p.end()
        self._rebuild_background_cache()
        self.canvasSizeChanged.emit(self.canvas_width, self.canvas_height)
        self.fit_to_view()
        self.toastRequested.emit(f"画布已适配图片尺寸 ({self.canvas_width}×{self.canvas_height})")

    def commit_pasted_image(self) -> None:
        """将粘贴浮层落定合并到绘制层。"""
        if self._pasted_image is None:
            return
        self._push_undo()
        p = QPainter(self._drawing_layer)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawImage(self._pasted_rect, self._pasted_image)
        p.end()
        self._pasted_image = None
        self._paste_drag_mode = None
        self.pasteStateChanged.emit(False)
        self.update()

    def cancel_pasted_image(self) -> None:
        if self._pasted_image is None:
            return
        self._pasted_image = None
        self._paste_drag_mode = None
        self.pasteStateChanged.emit(False)
        self.update()

    # ------------------------------------------------------------------
    # 描边参考底图管理
    # ------------------------------------------------------------------
    def has_underlay(self) -> bool:
        return self._underlay_image is not None

    @property
    def underlay_opacity(self) -> float:
        return self._underlay_opacity

    @property
    def underlay_visible(self) -> bool:
        return self._underlay_visible

    @property
    def underlay_editing(self) -> bool:
        return self._underlay_editing

    @property
    def underlay_export(self) -> bool:
        return self._underlay_export

    def set_underlay_image(self, image: QImage, rect: QRectF | None = None) -> bool:
        """设置描边参考底图（位于绘制层下方，默认锁定位置可直接描边）。"""
        if image.isNull():
            return False
        self.commit_text_editor()
        img = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        self._underlay_image = img
        self._underlay_rect = QRectF(rect) if rect is not None else self._calc_centered_fit_rect(img)
        self._underlay_visible = True
        self._underlay_editing = False
        self._underlay_drag_mode = None
        self.underlayStateChanged.emit(True)
        self.underlayEditingChanged.emit(False)
        self.update()
        return True

    def set_underlay_from_file(self, file_path: str | Path) -> bool:
        img = QImage(str(file_path))
        if img.isNull():
            return False
        return self.set_underlay_image(img)

    def set_underlay_from_clipboard(self) -> bool:
        self.commit_text_editor()
        img = self._load_clipboard_image()
        if img.isNull():
            return False
        return self.set_underlay_image(img)

    def convert_pasted_to_underlay(self) -> bool:
        """将当前粘贴浮层直接转为下方描边底图。"""
        if self._pasted_image is None:
            return False
        img = self._pasted_image
        rect = QRectF(self._pasted_rect)
        self._pasted_image = None
        self._paste_drag_mode = None
        self.pasteStateChanged.emit(False)
        return self.set_underlay_image(img, rect=rect)

    def clear_underlay(self) -> None:
        if self._underlay_image is None:
            return
        self._underlay_image = None
        self._underlay_editing = False
        self._underlay_drag_mode = None
        self.underlayEditingChanged.emit(False)
        self.underlayStateChanged.emit(False)
        self._update_cursor()
        self.update()

    def set_underlay_opacity(self, opacity: float) -> None:
        self._underlay_opacity = max(0.0, min(1.0, float(opacity)))
        self.update()

    def set_underlay_visible(self, visible: bool) -> None:
        self._underlay_visible = bool(visible)
        if not self._underlay_visible and self._underlay_editing:
            self._underlay_editing = False
            self._underlay_drag_mode = None
            self.underlayEditingChanged.emit(False)
            self._update_cursor()
        self.update()

    def set_underlay_editing(self, editing: bool) -> None:
        target = bool(editing) and self._underlay_image is not None
        if target:
            self.commit_text_editor()
            self.commit_pasted_image()
            self._underlay_visible = True
        if target != self._underlay_editing:
            self._underlay_editing = target
            self._underlay_drag_mode = None
            self.underlayEditingChanged.emit(target)
            self._update_cursor()
            self.update()

    def set_underlay_export(self, include: bool) -> None:
        self._underlay_export = bool(include)

    def fit_canvas_to_underlay(self) -> None:
        """将画布尺寸调整为底图原始分辨率，并将底图铺满画布。"""
        if self._underlay_image is None:
            return
        w = max(64, min(8192, self._underlay_image.width()))
        h = max(64, min(8192, self._underlay_image.height()))
        self.resize_canvas(w, h, scale_content=False)
        self._underlay_rect = QRectF(0.0, 0.0, float(w), float(h))
        self.set_underlay_editing(False)
        self.update()
        self.toastRequested.emit(f"画布已适配底图尺寸 ({w}×{h})")

    def reset_underlay_position(self) -> None:
        """将底图重新居中适配到当前画布。"""
        if self._underlay_image is None:
            return
        self._underlay_rect = self._calc_centered_fit_rect(self._underlay_image)
        self.update()

    # ------------------------------------------------------------------
    # 矩形浮层控制点命中检测与缩放计算（粘贴浮层 & 底图调整共用）
    # ------------------------------------------------------------------
    def _rect_handles_widget(self, canvas_rect: QRectF) -> dict[str, QPointF]:
        tl = self.canvas_to_widget(canvas_rect.topLeft())
        br = self.canvas_to_widget(canvas_rect.bottomRight())
        tr = QPointF(br.x(), tl.y())
        bl = QPointF(tl.x(), br.y())
        mx = (tl.x() + br.x()) / 2.0
        my = (tl.y() + br.y()) / 2.0
        return {
            "tl": tl,
            "tr": tr,
            "bl": bl,
            "br": br,
            "t": QPointF(mx, tl.y()),
            "b": QPointF(mx, br.y()),
            "l": QPointF(tl.x(), my),
            "r": QPointF(br.x(), my),
        }

    def _hit_test_rect(self, canvas_rect: QRectF, widget_pos: QPointF) -> str | None:
        for key, pt in self._rect_handles_widget(canvas_rect).items():
            if math.hypot(widget_pos.x() - pt.x(), widget_pos.y() - pt.y()) <= self.HANDLE_RADIUS + 4:
                return key
        tl = self.canvas_to_widget(canvas_rect.topLeft())
        br = self.canvas_to_widget(canvas_rect.bottomRight())
        if QRectF(tl, br).normalized().contains(widget_pos):
            return "move"
        return None

    @staticmethod
    def _compute_resized_rect(orig: QRectF, mode: str, dx: float, dy: float, free_aspect: bool) -> QRectF:
        if mode == "move":
            return orig.translated(dx, dy)
        r = QRectF(orig)
        aspect = orig.width() / max(1.0, orig.height())
        if "l" in mode:
            r.setLeft(min(r.right() - 16, orig.left() + dx))
        if "r" in mode:
            r.setRight(max(r.left() + 16, orig.right() + dx))
        if "t" in mode:
            r.setTop(min(r.bottom() - 16, orig.top() + dy))
        if "b" in mode:
            r.setBottom(max(r.top() + 16, orig.bottom() + dy))

        if len(mode) == 2 and not free_aspect:
            new_w = r.width()
            new_h = max(16.0, new_w / aspect)
            if "t" in mode:
                r.setTop(r.bottom() - new_h)
            else:
                r.setBottom(r.top() + new_h)
        return r

    def _paste_handles_widget(self) -> dict[str, QPointF]:
        return self._rect_handles_widget(self._pasted_rect)

    def _hit_test_paste(self, widget_pos: QPointF) -> str | None:
        if self._pasted_image is None:
            return None
        return self._hit_test_rect(self._pasted_rect, widget_pos)

    # ------------------------------------------------------------------
    # 笔刷绘制核心实现
    # ------------------------------------------------------------------
    def _effective_stroke_color(self) -> QColor:
        c = QColor(self.pen_color)
        if self.current_tool == ToolType.HIGHLIGHTER:
            c.setAlphaF(min(1.0, self.brush_opacity * 0.36))
        elif self.current_tool == ToolType.PENCIL:
            c.setAlphaF(min(1.0, self.brush_opacity * 0.85))
        else:
            c.setAlphaF(self.brush_opacity)
        return c

    def _draw_freehand_segment(self, target: QImage, pts: list[QPointF]) -> None:
        """根据当前画笔类型绘制最新一段平滑笔迹。"""
        if not pts:
            return

        p = QPainter(target)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.current_tool == ToolType.ERASER:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            pen = QPen(
                Qt.GlobalColor.transparent,
                max(2, self.brush_size * 1.5),
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            p.setPen(pen)
            self._stroke_smooth_path(p, pts)
            p.end()
            return

        if self.current_tool == ToolType.PEN:
            pen = QPen(
                self._effective_stroke_color(),
                self.brush_size,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            p.setPen(pen)
            self._stroke_smooth_path(p, pts)
            p.end()
            return

        if self.current_tool == ToolType.HIGHLIGHTER:
            # 荧光笔绘制在独立临时层上，使用 Source 模式避免路径内部叠加变深
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            width = max(12, self.brush_size * 3.0)
            pen = QPen(
                self._effective_stroke_color(),
                width,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.FlatCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            p.setPen(pen)
            self._stroke_smooth_path(p, pts)
            p.end()
            return

        if self.current_tool == ToolType.PENCIL:
            # 铅笔：细核心线 + 轻颗粒石墨质感
            base = self._effective_stroke_color()
            core_color = QColor(base)
            core_color.setAlphaF(base.alphaF() * 0.65)
            p.setPen(
                QPen(
                    core_color,
                    max(1.0, self.brush_size * 0.72),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            if len(pts) == 1:
                p.drawPoint(pts[0])
            else:
                p.drawLine(pts[-2], pts[-1])

            # 纹理颗粒
            grain_color = QColor(base)
            grain_color.setAlphaF(base.alphaF() * 0.35)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(grain_color))

            p0 = pts[-2] if len(pts) >= 2 else pts[-1]
            p1 = pts[-1]
            dist = math.hypot(p1.x() - p0.x(), p1.y() - p0.y())
            steps = max(1, int(dist / 1.5))
            spread = max(1.0, self.brush_size * 0.6)
            for i in range(steps + 1):
                t = i / max(1, steps)
                cx = p0.x() + (p1.x() - p0.x()) * t
                cy = p0.y() + (p1.y() - p0.y()) * t
                for _ in range(max(2, int(self.brush_size * 0.9))):
                    ox = random.uniform(-spread, spread)
                    oy = random.uniform(-spread, spread)
                    if ox * ox + oy * oy <= spread * spread:
                        p.drawRect(QRectF(cx + ox, cy + oy, 1.1, 1.1))
            p.end()
            return

        if self.current_tool == ToolType.AIRBRUSH:
            # 喷枪 / 柔边画笔：径向渐变圆点沿路径平滑印章
            p0 = pts[-2] if len(pts) >= 2 else pts[-1]
            p1 = pts[-1]
            radius = max(6.0, self.brush_size * 2.2)
            dist = math.hypot(p1.x() - p0.x(), p1.y() - p0.y())
            spacing = max(1.5, radius * 0.22)
            steps = max(1, int(dist / spacing))

            center_color = QColor(self.pen_color)
            center_color.setAlphaF(min(0.45, self.brush_opacity * 0.22))
            edge_color = QColor(self.pen_color)
            edge_color.setAlpha(0)

            p.setPen(Qt.PenStyle.NoPen)
            for i in range(steps + 1):
                t = i / max(1, steps)
                cx = p0.x() + (p1.x() - p0.x()) * t
                cy = p0.y() + (p1.y() - p0.y()) * t
                grad = QRadialGradient(cx, cy, radius)
                grad.setColorAt(0.0, center_color)
                grad.setColorAt(0.55, QColor(center_color.red(), center_color.green(), center_color.blue(), int(center_color.alpha() * 0.45)))
                grad.setColorAt(1.0, edge_color)
                p.setBrush(QBrush(grad))
                p.drawEllipse(QPointF(cx, cy), radius, radius)
            p.end()
            return

        p.end()

    @staticmethod
    def _stroke_smooth_path(p: QPainter, pts: list[QPointF]) -> None:
        """使用二次贝塞尔中点插值绘制丝滑曲线。"""
        n = len(pts)
        if n == 1:
            p.drawPoint(pts[0])
        elif n == 2:
            p.drawLine(pts[0], pts[1])
        else:
            p0, p1, p2 = pts[-3], pts[-2], pts[-1]
            mid1 = QPointF((p0.x() + p1.x()) / 2.0, (p0.y() + p1.y()) / 2.0)
            mid2 = QPointF((p1.x() + p2.x()) / 2.0, (p1.y() + p2.y()) / 2.0)
            path = QPainterPath()
            path.moveTo(mid1)
            path.quadTo(p1, mid2)
            p.drawPath(path)

    def _draw_shape(
        self,
        painter: QPainter,
        tool: ToolType,
        start: QPointF,
        end: QPointF,
        constrain: bool = False,
    ) -> None:
        """在指定 QPainter 上绘制直线、箭头、矩形或椭圆。"""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        s = QPointF(start)
        e = QPointF(end)
        if constrain:
            dx = e.x() - s.x()
            dy = e.y() - s.y()
            if tool in (ToolType.LINE, ToolType.ARROW):
                angle = math.atan2(dy, dx)
                snapped = round(angle / (math.pi / 4.0)) * (math.pi / 4.0)
                length = math.hypot(dx, dy)
                e = QPointF(s.x() + math.cos(snapped) * length, s.y() + math.sin(snapped) * length)
            else:
                side = max(abs(dx), abs(dy))
                e = QPointF(s.x() + math.copysign(side, dx or 1), s.y() + math.copysign(side, dy or 1))

        color = self._effective_stroke_color()
        pen = QPen(
            color,
            self.brush_size,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)

        if tool == ToolType.LINE:
            painter.drawLine(s, e)
        elif tool == ToolType.ARROW:
            painter.drawLine(s, e)
            dx = e.x() - s.x()
            dy = e.y() - s.y()
            length = math.hypot(dx, dy)
            if length > 2.0:
                angle = math.atan2(dy, dx)
                head_len = max(12.0, min(42.0, self.brush_size * 3.8 + 8.0))
                spread = math.radians(27)
                p1 = QPointF(
                    e.x() - head_len * math.cos(angle - spread),
                    e.y() - head_len * math.sin(angle - spread),
                )
                p2 = QPointF(
                    e.x() - head_len * math.cos(angle + spread),
                    e.y() - head_len * math.sin(angle + spread),
                )
                arrow_head = QPainterPath()
                arrow_head.moveTo(e)
                arrow_head.lineTo(p1)
                arrow_head.lineTo(p2)
                arrow_head.closeSubpath()
                painter.setBrush(QBrush(color))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawPath(arrow_head)
        elif tool == ToolType.RECT:
            rect = QRectF(s, e).normalized()
            painter.setBrush(QBrush(color) if self.shape_filled else Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)
        elif tool == ToolType.ELLIPSE:
            rect = QRectF(s, e).normalized()
            painter.setBrush(QBrush(color) if self.shape_filled else Qt.BrushStyle.NoBrush)
            painter.drawEllipse(rect)

        painter.restore()

    # ------------------------------------------------------------------
    # 快速油漆桶填充（基于 Pillow C 实现，兼顾抗锯齿边缘容差）
    # ------------------------------------------------------------------
    def _flood_fill_at(self, canvas_pt: QPointF) -> None:
        x, y = int(canvas_pt.x()), int(canvas_pt.y())
        if not (0 <= x < self.canvas_width and 0 <= y < self.canvas_height):
            return

        fill_color = self._effective_stroke_color()
        comp = self.render_composite(
            force_opaque_bg=QColor("#FFFFFF") if self.bg_style == BackgroundStyle.TRANSPARENT else None,
            include_underlay=False,
        )
        target_qcolor = comp.pixelColor(x, y)
        if (
            abs(target_qcolor.red() - fill_color.red()) <= 2
            and abs(target_qcolor.green() - fill_color.green()) <= 2
            and abs(target_qcolor.blue() - fill_color.blue()) <= 2
            and self._drawing_layer.pixelColor(x, y).alpha() >= fill_color.alpha() - 2
        ):
            return

        self._push_undo()

        if HAS_PIL:
            comp_raw, w, h = _qimage_to_rgba_bytes(comp)
            pil_comp = Image.frombytes("RGBA", (w, h), comp_raw)
            # 用独特标记在副本上执行 C 级 floodfill，计算变更掩码，精准写入绘制层
            sentinel = (255, 0, 255, 1) if target_qcolor.getRgb()[:3] != (255, 0, 255) else (0, 255, 255, 1)
            work = pil_comp.copy()
            ImageDraw.floodfill(work, (x, y), sentinel, thresh=28)

            # alpha == 1 的位置即被填充区域（原合成图均为 alpha 255）
            alpha_channel = work.getchannel("A")
            mask = alpha_channel.point(lambda a: 255 if a == 1 else 0)

            draw_raw, _, _ = _qimage_to_rgba_bytes(self._drawing_layer)
            pil_draw = Image.frombytes("RGBA", (w, h), draw_raw)
            fill_rgba = (fill_color.red(), fill_color.green(), fill_color.blue(), fill_color.alpha())
            overlay = Image.new("RGBA", (w, h), fill_rgba)
            pil_draw.paste(overlay, (0, 0), mask)
            self._drawing_layer = _rgba_bytes_to_qimage(pil_draw.tobytes(), w, h)
        else:
            # 纯 Qt 扫描线回退实现
            target_rgb = comp.pixel(x, y)
            w, h = self.canvas_width, self.canvas_height
            visited = bytearray(w * h)
            stack = [(x, y)]
            fill_rgba_val = fill_color.rgba()
            while stack:
                cx, cy = stack.pop()
                if cx < 0 or cx >= w or cy < 0 or cy >= h:
                    continue
                idx = cy * w + cx
                if visited[idx]:
                    continue
                if comp.pixel(cx, cy) != target_rgb:
                    continue
                visited[idx] = 1
                self._drawing_layer.setPixel(cx, cy, fill_rgba_val)
                stack.extend([(cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)])

        self.update()

    # ------------------------------------------------------------------
    # 行内文字工具
    # ------------------------------------------------------------------
    def _open_text_editor(self, canvas_pt: QPointF) -> None:
        self.commit_text_editor()
        self._text_canvas_pos = QPointF(canvas_pt)
        editor = QLineEdit(self)
        editor.setPlaceholderText("输入文字，回车确认...")
        editor.returnPressed.connect(self.commit_text_editor)
        self._text_editor = editor
        self._style_text_editor()

        wpos = self.canvas_to_widget(canvas_pt)
        editor.move(int(wpos.x()), int(wpos.y() - editor.height() / 2))
        editor.show()
        editor.setFocus()

    def _style_text_editor(self) -> None:
        if self._text_editor is None:
            return
        font_px = max(14, int((self.brush_size * 2.2 + 12) * self.zoom))
        font = QFont(self.text_font_family)
        font.setPixelSize(font_px)
        self._text_editor.setFont(font)
        self._text_editor.setStyleSheet(
            f"""
            QLineEdit {{
                background: rgba(255, 255, 255, 220);
                color: {self.pen_color.name()};
                border: 1.5px dashed #2563EB;
                border-radius: 4px;
                padding: 2px 6px;
            }}
            """
        )
        self._text_editor.setMinimumWidth(max(180, font_px * 8))
        self._text_editor.adjustSize()

    def commit_text_editor(self) -> None:
        if self._text_editor is None:
            return
        editor = self._text_editor
        self._text_editor = None
        text = editor.text()
        editor.deleteLater()

        if not text.strip():
            return

        self._push_undo()
        p = QPainter(self._drawing_layer)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        font = QFont(self.text_font_family)
        font_px = max(14, int(self.brush_size * 2.2 + 12))
        font.setPixelSize(font_px)
        p.setFont(font)
        p.setPen(QPen(self._effective_stroke_color()))
        fm = QFontMetrics(font)
        baseline_y = self._text_canvas_pos.y() + fm.ascent() * 0.35
        p.drawText(QPointF(self._text_canvas_pos.x(), baseline_y), text)
        p.end()
        self.update()

    def cancel_text_editor(self) -> None:
        if self._text_editor is not None:
            self._text_editor.deleteLater()
            self._text_editor = None

    # ------------------------------------------------------------------
    # 吸管取色
    # ------------------------------------------------------------------
    def _pick_color_at(self, canvas_pt: QPointF) -> None:
        x, y = int(canvas_pt.x()), int(canvas_pt.y())
        if not (0 <= x < self.canvas_width and 0 <= y < self.canvas_height):
            return
        comp = self.render_composite(
            force_opaque_bg=QColor("#FFFFFF") if self.bg_style == BackgroundStyle.TRANSPARENT else None,
            include_underlay=True,
        )
        color = comp.pixelColor(x, y)
        color.setAlpha(255)
        self.pen_color = color
        self.colorPicked.emit(color)
        self.toastRequested.emit(f"已吸取颜色 {color.name().upper()}")

    # ------------------------------------------------------------------
    # 鼠标 / 键盘 / 滚轮 / 拖放事件
    # ------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus()
        wpos = event.position()
        cpos = self.widget_to_canvas(wpos)

        # 中键 或 空格+左键 -> 平移画布
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._space_pressed
        ):
            self._is_panning = True
            self._pan_start_widget = wpos
            self._pan_start_offset = QPointF(self.pan_offset)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        # 若正有文字编辑框打开，点击外部则确认落定
        if self._text_editor is not None:
            self.commit_text_editor()

        # 若存在粘贴浮层，优先处理浮层的拖动/缩放/点击外部落定
        if self._pasted_image is not None:
            hit = self._hit_test_paste(wpos)
            if hit is not None:
                self._paste_drag_mode = hit
                self._paste_drag_start = cpos
                self._paste_orig_rect = QRectF(self._pasted_rect)
                return
            else:
                self.commit_pasted_image()

        # 若处于底图位置/大小调整模式，允许自由拖拽与缩放底图
        if self._underlay_image is not None and self._underlay_editing:
            hit = self._hit_test_rect(self._underlay_rect, wpos)
            if hit is not None:
                self._underlay_drag_mode = hit
                self._underlay_drag_start = cpos
                self._underlay_orig_rect = QRectF(self._underlay_rect)
                return
            else:
                self.set_underlay_editing(False)
                return

        # Alt + 左键：任意工具下快速吸色
        if event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self._pick_color_at(cpos)
            return

        if self.current_tool == ToolType.EYEDROPPER:
            self._pick_color_at(cpos)
            return

        if self.current_tool == ToolType.FILL:
            self._flood_fill_at(cpos)
            return

        if self.current_tool == ToolType.TEXT:
            if 0 <= cpos.x() <= self.canvas_width and 0 <= cpos.y() <= self.canvas_height:
                self._open_text_editor(cpos)
            return

        # 自由绘制工具
        if self.current_tool in (
            ToolType.PEN,
            ToolType.PENCIL,
            ToolType.HIGHLIGHTER,
            ToolType.AIRBRUSH,
            ToolType.ERASER,
        ):
            self._push_undo()
            self._is_drawing = True
            self._stroke_points = [cpos]
            self._last_canvas_pos = cpos

            if self.current_tool == ToolType.HIGHLIGHTER:
                self._active_stroke_layer = self._create_blank_layer(self.canvas_width, self.canvas_height)
                self._draw_freehand_segment(self._active_stroke_layer, self._stroke_points)
            else:
                self._active_stroke_layer = None
                self._draw_freehand_segment(self._drawing_layer, self._stroke_points)
            self.update()
            return

        # 几何图形工具
        if self.current_tool in (ToolType.LINE, ToolType.ARROW, ToolType.RECT, ToolType.ELLIPSE):
            self._is_drawing = True
            self._shape_start = cpos
            self._shape_end = cpos
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        wpos = event.position()
        cpos = self.widget_to_canvas(wpos)
        self._hover_widget_pos = wpos
        self._hover_canvas_pos = cpos

        if 0 <= cpos.x() < self.canvas_width and 0 <= cpos.y() < self.canvas_height:
            self.cursorPosChanged.emit(int(cpos.x()), int(cpos.y()))
        else:
            self.cursorPosChanged.emit(-1, -1)

        if self._is_panning:
            delta = wpos - self._pan_start_widget
            self.pan_offset = self._pan_start_offset + delta
            self.update()
            return

        # 处理粘贴浮层拖动与缩放
        if self._pasted_image is not None and self._paste_drag_mode is not None:
            dx = cpos.x() - self._paste_drag_start.x()
            dy = cpos.y() - self._paste_drag_start.y()
            free_aspect = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._pasted_rect = self._compute_resized_rect(
                self._paste_orig_rect, self._paste_drag_mode, dx, dy, free_aspect
            )
            self.update()
            return

        # 处理底图位置与缩放调整
        if self._underlay_image is not None and self._underlay_editing and self._underlay_drag_mode is not None:
            dx = cpos.x() - self._underlay_drag_start.x()
            dy = cpos.y() - self._underlay_drag_start.y()
            free_aspect = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._underlay_rect = self._compute_resized_rect(
                self._underlay_orig_rect, self._underlay_drag_mode, dx, dy, free_aspect
            )
            self.update()
            return

        # 粘贴浮层 / 底图调整模式悬停光标提示
        if (self._pasted_image is not None or (self._underlay_image is not None and self._underlay_editing)) and not self._is_drawing:
            hit = (
                self._hit_test_paste(wpos)
                if self._pasted_image is not None
                else self._hit_test_rect(self._underlay_rect, wpos)
            )
            cursor_map = {
                "move": Qt.CursorShape.SizeAllCursor,
                "tl": Qt.CursorShape.SizeFDiagCursor,
                "br": Qt.CursorShape.SizeFDiagCursor,
                "tr": Qt.CursorShape.SizeBDiagCursor,
                "bl": Qt.CursorShape.SizeBDiagCursor,
                "t": Qt.CursorShape.SizeVerCursor,
                "b": Qt.CursorShape.SizeVerCursor,
                "l": Qt.CursorShape.SizeHorCursor,
                "r": Qt.CursorShape.SizeHorCursor,
            }
            if hit in cursor_map:
                self.setCursor(cursor_map[hit])
            else:
                self._update_cursor()

        if not self._is_drawing:
            self.update()
            return

        if self.current_tool in (
            ToolType.PEN,
            ToolType.PENCIL,
            ToolType.HIGHLIGHTER,
            ToolType.AIRBRUSH,
            ToolType.ERASER,
        ):
            if math.hypot(cpos.x() - self._last_canvas_pos.x(), cpos.y() - self._last_canvas_pos.y()) < 0.7:
                return
            self._stroke_points.append(cpos)
            self._last_canvas_pos = cpos
            target = self._active_stroke_layer if self._active_stroke_layer is not None else self._drawing_layer
            self._draw_freehand_segment(target, self._stroke_points)
            self.update()
            return

        if self.current_tool in (ToolType.LINE, ToolType.ARROW, ToolType.RECT, ToolType.ELLIPSE):
            self._shape_end = cpos
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._is_panning and event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton):
            self._is_panning = False
            self._update_cursor()
            return

        if self._paste_drag_mode is not None:
            self._paste_drag_mode = None
            return

        if self._underlay_drag_mode is not None:
            self._underlay_drag_mode = None
            return

        if not self._is_drawing:
            return

        self._is_drawing = False
        if self._active_stroke_layer is not None:
            # 将均匀半透明的荧光笔笔迹一次性合并到绘制层
            p = QPainter(self._drawing_layer)
            p.drawImage(0, 0, self._active_stroke_layer)
            p.end()
            self._active_stroke_layer = None
            self.update()
            return

        if self.current_tool in (ToolType.LINE, ToolType.ARROW, ToolType.RECT, ToolType.ELLIPSE):
            if math.hypot(
                self._shape_end.x() - self._shape_start.x(),
                self._shape_end.y() - self._shape_start.y(),
            ) >= 1.5:
                self._push_undo()
                p = QPainter(self._drawing_layer)
                constrain = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                self._draw_shape(p, self.current_tool, self._shape_start, self._shape_end, constrain=constrain)
                p.end()
            self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self._pasted_image is not None:
            self.commit_pasted_image()
            return
        if self._underlay_editing:
            self.set_underlay_editing(False)
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if delta > 0 else 1.0 / 1.15
            self.set_zoom(self.zoom * factor, anchor_widget=event.position())
        else:
            # 无 Ctrl 时上下滚动平移画布，按 Shift 左右平移
            step = 40.0 if delta > 0 else -40.0
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.pan_offset += QPointF(step, 0.0)
            else:
                self.pan_offset += QPointF(0.0, step)
            self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = True
            self._update_cursor()
            return
        if event.key() == Qt.Key.Key_Escape:
            if self._text_editor is not None:
                self.cancel_text_editor()
                return
            if self._pasted_image is not None:
                self.cancel_pasted_image()
                return
            if self._underlay_editing:
                self.set_underlay_editing(False)
                return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._pasted_image is not None:
                self.commit_pasted_image()
                return
            if self._underlay_editing:
                self.set_underlay_editing(False)
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = False
            self._update_cursor()
            return
        super().keyReleaseEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_widget_pos = None
        self._hover_canvas_pos = None
        self.cursorPosChanged.emit(-1, -1)
        self.update()
        super().leaveEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime.hasImage() or (
            mime.hasUrls()
            and any(
                u.toLocalFile().lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp"))
                for u in mime.urls()
                if u.isLocalFile()
            )
        ):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        mime = event.mimeData()
        if mime.hasUrls():
            for u in mime.urls():
                if u.isLocalFile():
                    img = QImage(u.toLocalFile())
                    if not img.isNull():
                        self.start_paste_image(img)
                        self.toastRequested.emit("已拖入图片，拖动调整后按回车确认")
                        event.acceptProposedAction()
                        return
        elif mime.hasImage():
            img = QImage(mime.imageData())
            if not img.isNull():
                self.start_paste_image(img)
                event.acceptProposedAction()

    # ------------------------------------------------------------------
    # 主渲染管线
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.zoom < 2.0)

        # 1. 工作区柔和背景
        p.fillRect(self.rect(), QColor("#E6EAF0"))

        canvas_rect = self._canvas_rect_widget()

        # 2. 画布外阴影与细边框
        shadow_rect = canvas_rect.translated(0, 3).adjusted(-1, -1, 1, 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(15, 23, 42, 24))
        p.drawRoundedRect(shadow_rect, 4, 4)

        # 3. 透明背景棋盘格预览 OR 背景缓存
        if self.bg_style == BackgroundStyle.TRANSPARENT:
            self._paint_checkerboard(p, canvas_rect)
        else:
            p.drawImage(canvas_rect, self._bg_cache)

        # 3.5 描边参考底图（位于背景之上、绘制层之下，可调不透明度）
        if self._underlay_image is not None and self._underlay_visible and self._underlay_opacity > 0.0:
            p.save()
            p.setClipRect(canvas_rect)
            p.setOpacity(self._underlay_opacity)
            tl = self.canvas_to_widget(self._underlay_rect.topLeft())
            br = self.canvas_to_widget(self._underlay_rect.bottomRight())
            p.drawImage(QRectF(tl, br), self._underlay_image)
            p.restore()

        # 4. 绘制层
        p.drawImage(canvas_rect, self._drawing_layer)

        # 5. 当前荧光笔活跃笔迹层
        if self._active_stroke_layer is not None:
            p.drawImage(canvas_rect, self._active_stroke_layer)

        # 6. 图形工具实时预览
        if self._is_drawing and self.current_tool in (
            ToolType.LINE,
            ToolType.ARROW,
            ToolType.RECT,
            ToolType.ELLIPSE,
        ):
            p.save()
            p.setClipRect(canvas_rect)
            origin = self._canvas_origin_widget()
            p.translate(origin)
            p.scale(self.zoom, self.zoom)
            constrain = bool(QGuiApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._draw_shape(p, self.current_tool, self._shape_start, self._shape_end, constrain=constrain)
            p.restore()

        # 7. 粘贴图片浮层与控制框
        if self._pasted_image is not None:
            p.save()
            p.setClipRect(canvas_rect)
            tl = self.canvas_to_widget(self._pasted_rect.topLeft())
            br = self.canvas_to_widget(self._pasted_rect.bottomRight())
            target_rect = QRectF(tl, br)
            p.drawImage(target_rect, self._pasted_image)
            p.restore()

            # 蓝色虚线框与 8 个拖拽手柄
            tl = self.canvas_to_widget(self._pasted_rect.topLeft())
            br = self.canvas_to_widget(self._pasted_rect.bottomRight())
            box = QRectF(tl, br).normalized()
            dash_pen = QPen(QColor("#2563EB"), 1.6, Qt.PenStyle.DashLine)
            p.setPen(dash_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(box)

            p.setPen(QPen(QColor("#2563EB"), 1.5))
            p.setBrush(QBrush(QColor("#FFFFFF")))
            for pt in self._paste_handles_widget().values():
                p.drawEllipse(pt, self.HANDLE_RADIUS, self.HANDLE_RADIUS)

        # 7.5 底图调整控制框（紫色虚线框 + 8 个拖拽手柄）
        if self._underlay_image is not None and self._underlay_editing:
            tl = self.canvas_to_widget(self._underlay_rect.topLeft())
            br = self.canvas_to_widget(self._underlay_rect.bottomRight())
            box = QRectF(tl, br).normalized()
            dash_pen = QPen(QColor("#7C3AED"), 1.6, Qt.PenStyle.DashLine)
            p.setPen(dash_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(box)

            p.setPen(QPen(QColor("#7C3AED"), 1.5))
            p.setBrush(QBrush(QColor("#FFFFFF")))
            for pt in self._rect_handles_widget(self._underlay_rect).values():
                p.drawEllipse(pt, self.HANDLE_RADIUS, self.HANDLE_RADIUS)

        # 8. 画布 Crisp 边框
        p.setPen(QPen(QColor("#CBD5E1"), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(canvas_rect)

        # 9. 画笔/橡皮擦实时大小光标预览环
        if (
            self._hover_widget_pos is not None
            and not self._is_panning
            and self._pasted_image is None
            and not self._underlay_editing
            and canvas_rect.contains(self._hover_widget_pos)
            and self.current_tool
            in (ToolType.PEN, ToolType.PENCIL, ToolType.HIGHLIGHTER, ToolType.AIRBRUSH, ToolType.ERASER)
        ):
            if self.current_tool == ToolType.ERASER:
                diameter = max(4.0, self.brush_size * 1.5 * self.zoom)
            elif self.current_tool == ToolType.HIGHLIGHTER:
                diameter = max(12.0, self.brush_size * 3.0 * self.zoom)
            elif self.current_tool == ToolType.AIRBRUSH:
                diameter = max(12.0, self.brush_size * 4.4 * self.zoom)
            else:
                diameter = max(3.0, self.brush_size * self.zoom)
            r = diameter / 2.0
            p.setPen(QPen(QColor(255, 255, 255, 210), 2.0))
            p.drawEllipse(self._hover_widget_pos, r, r)
            p.setPen(QPen(QColor(30, 41, 59, 190), 1.0))
            p.drawEllipse(self._hover_widget_pos, r, r)

        p.end()

    @staticmethod
    def _paint_checkerboard(p: QPainter, rect: QRectF, tile: int = 12) -> None:
        p.save()
        p.setClipRect(rect)
        p.fillRect(rect, QColor("#FFFFFF"))
        light = QColor("#E2E8F0")
        x0, y0 = int(rect.left()), int(rect.top())
        x1, y1 = int(rect.right()) + 1, int(rect.bottom()) + 1
        for row, y in enumerate(range(y0, y1, tile)):
            for col, x in enumerate(range(x0, x1, tile)):
                if (row + col) % 2 == 1:
                    p.fillRect(QRectF(x, y, tile, tile), light)
        p.restore()
