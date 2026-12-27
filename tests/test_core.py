"""便携式画板核心功能自动化测试（支持无界面 offscreen 模式）。"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from app.canvas import DrawingCanvas
from app.main_window import MainWindow
from app.models import BackgroundStyle, CanvasPreset, ToolType
from app.storage import ConfigStore


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_default_white_canvas_and_presets() -> None:
    _ensure_app()
    with tempfile.TemporaryDirectory() as tmp:
        store = ConfigStore(base_dir=Path(tmp))
        cfg = store.load()
        assert cfg.default_preset_id == "white_hd"
        default_preset = next(p for p in cfg.presets if p.id == cfg.default_preset_id)
        assert default_preset.bg_color.upper() == "#FFFFFF"
        assert default_preset.width == 1280
        assert default_preset.height == 720

        # 添加自定义预设并持久化验证
        custom = CanvasPreset(
            id="my_custom",
            name="我的竖版便签",
            width=600,
            height=900,
            bg_color="#FFFBEB",
            bg_style=BackgroundStyle.GRID.value,
            grid_size=24,
            default_pen_color="#0F172A",
        )
        cfg.presets.append(custom)
        cfg.default_preset_id = custom.id
        store.save(cfg)

        reloaded = store.load()
        assert reloaded.default_preset_id == "my_custom"
        found = next(p for p in reloaded.presets if p.id == "my_custom")
        assert (found.width, found.height) == (600, 900)
        assert found.bg_style == BackgroundStyle.GRID.value


def test_brushes_eraser_layer_separation_and_undo() -> None:
    _ensure_app()
    canvas = DrawingCanvas()
    assert canvas.bg_color == QColor("#FFFFFF")
    assert canvas.canvas_width == 1280 and canvas.canvas_height == 720

    # 用红色钢笔在 (100, 100) -> (200, 100) 绘制
    canvas.set_tool(ToolType.PEN)
    canvas.set_pen_color(QColor("#EF4444"))
    canvas.set_brush_size(10)
    canvas._push_undo()
    canvas._draw_freehand_segment(canvas._drawing_layer, [QPointF(100, 100), QPointF(200, 100)])

    comp = canvas.render_composite()
    c_mid = comp.pixelColor(150, 100)
    assert c_mid.red() > 200 and c_mid.green() < 100, f"预期红线像素，实际: {c_mid.name()}"

    # 切换背景色为护眼绿，原有红线应完整保留
    canvas.set_background(color=QColor("#1E352F"), style=BackgroundStyle.GRID)
    comp2 = canvas.render_composite()
    assert comp2.pixelColor(150, 100).red() > 200
    assert comp2.pixelColor(10, 10) == QColor("#1E352F")

    # 用橡皮擦擦除 (150, 100)，应露出背景色而非白色
    canvas.set_tool(ToolType.ERASER)
    canvas.set_brush_size(16)
    canvas._push_undo()
    canvas._draw_freehand_segment(canvas._drawing_layer, [QPointF(145, 100), QPointF(155, 100)])
    comp3 = canvas.render_composite()
    assert comp3.pixelColor(150, 100) == QColor("#1E352F")

    # 撤销橡皮擦 -> 红线恢复
    canvas.undo()
    assert canvas.render_composite().pixelColor(150, 100).red() > 200
    # 重做橡皮擦 -> 再次擦除
    canvas.redo()
    assert canvas.render_composite().pixelColor(150, 100) == QColor("#1E352F")

    # 测试其他笔刷（铅笔、荧光笔、喷枪）均不报错且有效写入像素
    for tool, y in [(ToolType.PENCIL, 200), (ToolType.HIGHLIGHTER, 250), (ToolType.AIRBRUSH, 300)]:
        canvas.set_tool(tool)
        canvas.set_pen_color(QColor("#2563EB"))
        canvas._draw_freehand_segment(canvas._drawing_layer, [QPointF(100, y), QPointF(180, y)])
        assert canvas._drawing_layer.pixelColor(140, y).alpha() > 0


def test_flood_fill_and_shapes() -> None:
    _ensure_app()
    canvas = DrawingCanvas()
    canvas.resize_canvas(300, 300)

    # 绘制一个封闭矩形框并用油漆桶填蓝
    canvas.set_pen_color(QColor("#000000"))
    canvas.set_brush_size(4)
    p = QPainter(canvas._drawing_layer)
    canvas._draw_shape(p, ToolType.RECT, QPointF(50, 50), QPointF(150, 150))
    canvas._draw_shape(p, ToolType.ARROW, QPointF(180, 50), QPointF(260, 150))
    p.end()

    canvas.set_pen_color(QColor("#2563EB"))
    canvas._flood_fill_at(QPointF(100, 100))

    comp = canvas.render_composite()
    assert comp.pixelColor(100, 100) == QColor("#2563EB"), "矩形内部应被填充为蓝色"
    assert comp.pixelColor(10, 10) == QColor("#FFFFFF"), "矩形外部应保持白色"


def test_clipboard_paste_and_local_save() -> None:
    _ensure_app()
    canvas = DrawingCanvas()
    canvas.resize_canvas(400, 300)

    # 准备一张蓝色测试图作为粘贴源
    src = QImage(120, 80, QImage.Format.Format_ARGB32_Premultiplied)
    src.fill(QColor("#10B981"))

    assert canvas.start_paste_image(src)
    assert canvas.has_pasted_image()

    # 测试画布一键适配图片尺寸
    canvas.fit_canvas_to_pasted_image()
    assert (canvas.canvas_width, canvas.canvas_height) == (120, 80)
    assert not canvas.has_pasted_image()
    assert canvas.render_composite().pixelColor(60, 40) == QColor("#10B981")

    # 测试复制到剪贴板（不报错）
    assert canvas.copy_to_clipboard(transparent_only=False)
    assert canvas.copy_to_clipboard(transparent_only=True)

    # 测试保存到本地 PNG 与 JPG
    with tempfile.TemporaryDirectory() as tmp:
        png_path = Path(tmp) / "out.png"
        jpg_path = Path(tmp) / "out.jpg"
        assert canvas.save_to_file(png_path)
        assert canvas.save_to_file(jpg_path)
        assert png_path.exists() and png_path.stat().st_size > 100
        assert jpg_path.exists() and jpg_path.stat().st_size > 100

        loaded = QImage(str(png_path))
        assert (loaded.width(), loaded.height()) == (120, 80)
        assert loaded.pixelColor(60, 40) == QColor("#10B981")


def test_main_window_smoke() -> None:
    _ensure_app()
    with tempfile.TemporaryDirectory() as tmp:
        store = ConfigStore(base_dir=Path(tmp))
        win = MainWindow(store=store)
        assert win.canvas.bg_color == QColor("#FFFFFF")
        assert win.canvas.canvas_width == 1280
        assert win.canvas.canvas_height == 720

        # 测试一键快存
        win._quick_save()
        saved_files = list((Path(tmp) / "exports").glob("*.png"))
        assert len(saved_files) == 1
        win.close()


if __name__ == "__main__":
    tests = [
        test_default_white_canvas_and_presets,
        test_brushes_eraser_layer_separation_and_undo,
        test_flood_fill_and_shapes,
        test_clipboard_paste_and_local_save,
        test_main_window_smoke,
    ]
    for fn in tests:
        fn()
        print(f"[PASS] {fn.__name__}")
    # 清理 offscreen QPA 剪贴板内存对象，确保解释器干净退出
    app = QApplication.instance()
    if app is not None and app.clipboard() is not None:
        app.clipboard().clear()
    print(f"All {len(tests)} tests passed!")
