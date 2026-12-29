"""矢量图标绘制模块：无外部依赖，在高分屏 (DPI) 下保持清晰锐利。"""
from __future__ import annotations

import math
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def make_icon(name: str, color: str = "#334155", size: int = 24) -> QIcon:
    """绘制 2x 高清矢量图标并返回 QIcon。"""
    scale = 2
    px = size * scale
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(scale)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    fg = QColor(color)
    pen = QPen(fg, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    # 统一在 24x24 坐标系内绘制
    if size != 24:
        factor = size / 24.0
        p.scale(factor, factor)

    if name == "pen":
        path = QPainterPath()
        path.moveTo(16.5, 3.5)
        path.lineTo(20.5, 7.5)
        path.lineTo(8.5, 19.5)
        path.lineTo(3.5, 20.5)
        path.lineTo(4.5, 15.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(14.0, 6.0), QPointF(18.0, 10.0))

    elif name == "pencil":
        # 细铅笔轮廓 + 笔尖
        path = QPainterPath()
        path.moveTo(17.5, 3.5)
        path.lineTo(20.5, 6.5)
        path.lineTo(9.0, 18.0)
        path.lineTo(4.0, 20.0)
        path.lineTo(6.0, 15.0)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(6.0, 15.0), QPointF(9.0, 18.0))
        p.setBrush(QBrush(fg))
        p.drawEllipse(QPointF(4.4, 19.6), 0.9, 0.9)

    elif name == "highlighter":
        # 荧光笔斜头
        path = QPainterPath()
        path.moveTo(15.5, 3.0)
        path.lineTo(21.0, 8.5)
        path.lineTo(12.0, 17.5)
        path.lineTo(6.5, 12.0)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(6.5, 12.0), QPointF(4.0, 17.5))
        p.drawLine(QPointF(12.0, 17.5), QPointF(7.5, 19.5))
        p.drawLine(QPointF(4.0, 17.5), QPointF(7.5, 19.5))
        # 下方荧光横条
        accent = QPen(fg, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(accent)
        p.drawLine(QPointF(3.5, 21.0), QPointF(20.5, 21.0))

    elif name == "airbrush":
        # 喷枪柔点簇
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(fg))
        dots = [
            (12.0, 12.0, 2.5),
            (7.5, 8.5, 1.5),
            (16.5, 8.0, 1.4),
            (8.0, 16.0, 1.4),
            (16.5, 16.0, 1.6),
            (12.0, 5.5, 1.2),
            (12.0, 18.5, 1.2),
            (5.5, 12.0, 1.1),
            (18.5, 12.0, 1.1),
            (14.8, 11.2, 1.0),
            (9.2, 13.0, 1.0),
        ]
        for x, y, r in dots:
            p.drawEllipse(QPointF(x, y), r, r)

    elif name == "eraser":
        path = QPainterPath()
        path.moveTo(14.5, 4.5)
        path.lineTo(20.5, 10.5)
        path.lineTo(11.5, 19.5)
        path.lineTo(6.5, 19.5)
        path.lineTo(3.5, 16.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(9.0, 10.0), QPointF(15.0, 16.0))
        p.drawLine(QPointF(11.5, 19.5), QPointF(20.5, 19.5))

    elif name == "line":
        p.drawLine(QPointF(4.5, 19.5), QPointF(19.5, 4.5))
        p.setBrush(QBrush(fg))
        p.drawEllipse(QPointF(4.5, 19.5), 1.6, 1.6)
        p.drawEllipse(QPointF(19.5, 4.5), 1.6, 1.6)

    elif name == "arrow":
        p.drawLine(QPointF(5.0, 19.0), QPointF(19.0, 5.0))
        p.drawLine(QPointF(11.0, 5.0), QPointF(19.0, 5.0))
        p.drawLine(QPointF(19.0, 5.0), QPointF(19.0, 13.0))

    elif name == "rect":
        p.drawRoundedRect(QRectF(4.0, 5.5, 16.0, 13.0), 2.0, 2.0)

    elif name == "ellipse":
        p.drawEllipse(QRectF(3.5, 5.5, 17.0, 13.0))

    elif name == "text":
        p.drawLine(QPointF(5.5, 5.0), QPointF(18.5, 5.0))
        p.drawLine(QPointF(12.0, 5.0), QPointF(12.0, 19.5))
        p.drawLine(QPointF(9.0, 19.5), QPointF(15.0, 19.5))
        p.drawLine(QPointF(5.5, 5.0), QPointF(5.5, 7.5))
        p.drawLine(QPointF(18.5, 5.0), QPointF(18.5, 7.5))

    elif name == "fill":
        # 油漆桶
        path = QPainterPath()
        path.moveTo(11.0, 4.0)
        path.lineTo(18.5, 11.5)
        path.lineTo(11.5, 18.5)
        path.lineTo(4.0, 11.0)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(8.5, 6.5), QPointF(12.5, 2.5))
        # 水滴
        drop = QPainterPath()
        drop.moveTo(19.5, 14.5)
        drop.quadTo(22.0, 18.0, 19.5, 20.0)
        drop.quadTo(17.0, 18.0, 19.5, 14.5)
        p.setBrush(QBrush(fg))
        p.drawPath(drop)

    elif name == "eyedropper":
        p.drawLine(QPointF(15.5, 4.5), QPointF(19.5, 8.5))
        path = QPainterPath()
        path.moveTo(14.0, 6.0)
        path.lineTo(18.0, 10.0)
        path.lineTo(8.5, 19.5)
        path.lineTo(4.5, 19.5)
        path.lineTo(4.5, 15.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(12.0, 4.0), QPointF(20.0, 12.0))

    elif name == "undo":
        path = QPainterPath()
        path.moveTo(9.0, 7.0)
        path.lineTo(4.0, 11.5)
        path.lineTo(9.0, 16.0)
        p.drawPath(path)
        arc = QPainterPath()
        arc.moveTo(4.5, 11.5)
        arc.lineTo(14.5, 11.5)
        arc.cubicTo(19.5, 11.5, 19.5, 18.5, 14.5, 18.5)
        arc.lineTo(11.0, 18.5)
        p.drawPath(arc)

    elif name == "redo":
        path = QPainterPath()
        path.moveTo(15.0, 7.0)
        path.lineTo(20.0, 11.5)
        path.lineTo(15.0, 16.0)
        p.drawPath(path)
        arc = QPainterPath()
        arc.moveTo(19.5, 11.5)
        arc.lineTo(9.5, 11.5)
        arc.cubicTo(4.5, 11.5, 4.5, 18.5, 9.5, 18.5)
        arc.lineTo(13.0, 18.5)
        p.drawPath(arc)

    elif name == "copy":
        p.drawRoundedRect(QRectF(8.5, 8.5, 11.5, 11.5), 2.0, 2.0)
        path = QPainterPath()
        path.moveTo(15.5, 8.5)
        path.lineTo(15.5, 6.0)
        path.quadTo(15.5, 4.0, 13.5, 4.0)
        path.lineTo(6.0, 4.0)
        path.quadTo(4.0, 4.0, 4.0, 6.0)
        path.lineTo(4.0, 13.5)
        path.quadTo(4.0, 15.5, 6.0, 15.5)
        path.lineTo(8.5, 15.5)
        p.drawPath(path)

    elif name == "paste":
        p.drawRoundedRect(QRectF(5.0, 5.5, 14.0, 15.0), 2.2, 2.2)
        p.drawRoundedRect(QRectF(8.5, 3.0, 7.0, 4.0), 1.2, 1.2)
        p.drawLine(QPointF(8.5, 11.5), QPointF(15.5, 11.5))
        p.drawLine(QPointF(8.5, 15.5), QPointF(13.5, 15.5))

    elif name == "save":
        p.drawRoundedRect(QRectF(4.0, 4.0, 16.0, 16.0), 2.0, 2.0)
        p.drawRect(QRectF(7.5, 4.0, 8.5, 5.5))
        p.drawRect(QRectF(7.5, 13.0, 9.0, 7.0))

    elif name == "quick_save":
        # 闪电保存
        path = QPainterPath()
        path.moveTo(13.5, 3.0)
        path.lineTo(5.5, 13.0)
        path.lineTo(11.5, 13.0)
        path.lineTo(10.5, 21.0)
        path.lineTo(18.5, 11.0)
        path.lineTo(12.5, 11.0)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "clear":
        p.drawLine(QPointF(4.5, 6.5), QPointF(19.5, 6.5))
        p.drawLine(QPointF(9.0, 6.5), QPointF(9.5, 4.0))
        p.drawLine(QPointF(9.5, 4.0), QPointF(14.5, 4.0))
        p.drawLine(QPointF(14.5, 4.0), QPointF(15.0, 6.5))
        path = QPainterPath()
        path.moveTo(6.5, 6.5)
        path.lineTo(7.5, 19.5)
        path.lineTo(16.5, 19.5)
        path.lineTo(17.5, 6.5)
        p.drawPath(path)
        p.drawLine(QPointF(10.5, 10.5), QPointF(10.5, 16.0))
        p.drawLine(QPointF(13.5, 10.5), QPointF(13.5, 16.0))

    elif name == "settings":
        # 齿轮/画布设置
        p.drawEllipse(QPointF(12.0, 12.0), 3.3, 3.3)
        for i in range(8):
            angle = i * math.pi / 4.0
            x1 = 12.0 + math.cos(angle) * 6.2
            y1 = 12.0 + math.sin(angle) * 6.2
            x2 = 12.0 + math.cos(angle) * 8.6
            y2 = 12.0 + math.sin(angle) * 8.6
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        p.drawEllipse(QPointF(12.0, 12.0), 6.2, 6.2)

    elif name == "pin":
        path = QPainterPath()
        path.moveTo(14.5, 4.0)
        path.lineTo(20.0, 9.5)
        path.lineTo(16.5, 13.0)
        path.lineTo(16.5, 15.5)
        path.lineTo(8.5, 7.5)
        path.lineTo(11.0, 7.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(11.5, 12.5), QPointF(4.5, 19.5))

    elif name == "zoom_fit":
        p.drawRoundedRect(QRectF(4.0, 4.0, 16.0, 16.0), 2.5, 2.5)
        p.drawLine(QPointF(9.0, 12.0), QPointF(15.0, 12.0))
        p.drawLine(QPointF(12.0, 9.0), QPointF(12.0, 15.0))

    elif name == "folder":
        path = QPainterPath()
        path.moveTo(3.5, 6.5)
        path.lineTo(9.5, 6.5)
        path.lineTo(11.5, 8.5)
        path.lineTo(20.5, 8.5)
        path.lineTo(20.5, 18.5)
        path.lineTo(3.5, 18.5)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "underlay":
        # 叠层/底图图标（上下两个错位图层 + 底部图片轮廓）
        top = QPainterPath()
        top.moveTo(12.0, 4.0)
        top.lineTo(20.5, 8.5)
        top.lineTo(12.0, 13.0)
        top.lineTo(3.5, 8.5)
        top.closeSubpath()
        p.drawPath(top)
        mid = QPainterPath()
        mid.moveTo(3.5, 13.0)
        mid.lineTo(12.0, 17.5)
        mid.lineTo(20.5, 13.0)
        p.drawPath(mid)
        bot = QPainterPath()
        bot.moveTo(3.5, 16.5)
        bot.lineTo(12.0, 21.0)
        bot.lineTo(20.5, 16.5)
        p.drawPath(bot)

    elif name == "eye":
        path = QPainterPath()
        path.moveTo(2.5, 12.0)
        path.quadTo(12.0, 4.5, 21.5, 12.0)
        path.quadTo(12.0, 19.5, 2.5, 12.0)
        p.drawPath(path)
        p.drawEllipse(QPointF(12.0, 12.0), 2.8, 2.8)

    elif name == "eye_off":
        path = QPainterPath()
        path.moveTo(2.5, 12.0)
        path.quadTo(12.0, 4.5, 21.5, 12.0)
        path.quadTo(12.0, 19.5, 2.5, 12.0)
        p.drawPath(path)
        p.drawLine(QPointF(4.0, 4.0), QPointF(20.0, 20.0))

    p.end()
    return QIcon(pm)
